"""Portable SQLite+photo backups and crash-recoverable pair replacement."""
import hashlib
import json
import shutil
import sqlite3
import stat
import tempfile
import zipfile
from contextlib import closing
from pathlib import Path

from .backup import backup_path, copy_database, durable, install_database, publish, validate_backup
from .config import settings
from .migrations import rotate_generation
from .mobile_archive import PHOTO_EXTENSIONS, stage_mobile_archive
from .photos import BLOB


DB_NAME = 'stuffmap-sync.db'
MAX_ARCHIVE_BYTES = 2 * 1024**3
MAX_ENTRIES = 30_000


def _members(archive, *, mobile=False):
    entries = archive.infolist()
    if len(entries) > MAX_ENTRIES or sum(e.file_size for e in entries) > MAX_ARCHIVE_BYTES:
        raise ValueError('Архив слишком большой')
    seen = set()
    for entry in entries:
        name = entry.filename
        parts = (name[:-1] if entry.is_dir() else name).split('/')
        bad_path = (name != entry.orig_filename or name in seen or '\\' in name or ':' in name or
                    any(p in ('', '.', '..') for p in parts) or stat.S_ISLNK(entry.external_attr >> 16))
        if mobile:
            allowed = (name in {'data.json', 'manifest.json'} or parts[0] in {'photos', 'external-photos'} and (
                entry.is_dir() or len(parts) >= 2 and Path(name).suffix.lower() in PHOTO_EXTENSIONS))
        else:
            allowed = name == DB_NAME or len(parts) == 2 and parts[0] == 'photos' and not entry.is_dir() and _photo_name(parts[1])
        if bad_path or not allowed or entry.flag_bits & 1 or entry.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            raise ValueError('Неизвестный или небезопасный путь в архиве')
        seen.add(name)
    if not mobile and DB_NAME not in seen:
        raise ValueError('В архиве нет базы данных')
    return entries


def _photo_name(name):
    # Retain flat legacy files in v1 archives so migration can recover them.
    return bool(name and not name.startswith('.') and Path(name).suffix.lower() in {'.jpg','.jpeg','.png','.webp','.heic','.heif'})


def _verify_references(db_path, photos):
    with closing(sqlite3.connect(db_path)) as db:
        version = db.execute("SELECT value FROM sync_meta WHERE key='schema_version'").fetchone()[0]
        if version == '1': return  # legacy rows used local URI, which v2 migration handles
        for blob, in db.execute("SELECT blob_id FROM photos UNION SELECT json_extract(payload,'$.blob_id') FROM sync_changes WHERE table_name='photos'"):
            if blob is None: continue  # legacy metadata having no uploaded bytes
            if not isinstance(blob, str) or not BLOB.fullmatch(blob) or not (photos / blob).is_file():
                raise ValueError('В архиве отсутствует связанная фотография')
            with (photos / blob).open('rb') as stream:
                if hashlib.file_digest(stream, 'sha256').hexdigest() != blob.split('.')[0]:
                    raise ValueError('Контрольная сумма фотографии не совпадает')


def create_archive():
    target = backup_path('.zip')
    with tempfile.TemporaryDirectory(dir=target.parent) as root:
        temp = Path(root)
        copy_database(settings.database_path, temp / DB_NAME)
        _verify_references(temp / DB_NAME, settings.photos_dir)
        archive_path = temp / 'archive.zip'
        with zipfile.ZipFile(archive_path, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
            archive.write(temp / DB_NAME, DB_NAME)
            for photo in sorted(settings.photos_dir.iterdir()):
                if photo.is_file() and not photo.is_symlink() and _photo_name(photo.name):
                    archive.write(photo, f'photos/{photo.name}')
        publish(archive_path, target)
    return target


def _extract(path, temp, *, allow_mobile=False):
    photos = temp / 'photos'
    photos.mkdir()
    with zipfile.ZipFile(path) as archive:
        if allow_mobile and 'data.json' in archive.namelist():
            stage_mobile_archive(archive, _members(archive, mobile=True), temp / DB_NAME, photos)
        else:
            for member in _members(archive):
                with archive.open(member) as src, (temp / member.filename).open('wb') as out:
                    shutil.copyfileobj(src, out, 256 * 1024)
    validate_backup(temp / DB_NAME)
    _verify_references(temp / DB_NAME, photos)


def validate_archive(path):
    with tempfile.TemporaryDirectory(dir=settings.data_dir) as root:
        _extract(path, Path(root))


def _install_photos(staged):
    photos = settings.photos_dir
    photos.mkdir(parents=True, exist_ok=True)
    # stage on the photo filesystem before replacing each entry (including
    # when SQLite is on another mount). A disk marker makes the pair recoverable.
    with tempfile.TemporaryDirectory(dir=photos, prefix='.restore-') as root:
        temp = Path(root)
        for file in staged.iterdir():
            shutil.copyfile(file, temp / file.name)
        for file in temp.iterdir():
            publish(file, photos / file.name)
        for old in photos.iterdir():
            if _photo_name(old.name) and old.is_file() and not (staged / old.name).exists():
                old.unlink()
    durable(photos)


def _marker():
    return settings.data_dir / '.restore-pending'


def restore_pending():
    return _marker().exists()


def _install_pair(temp):
    install_database(temp / DB_NAME)
    _install_photos(temp / 'photos')


def recover_interrupted_restore():
    marker = _marker()
    if not marker.exists(): return
    name = json.loads(marker.read_text())
    if not isinstance(name, str) or name != Path(name).name or not name.endswith('.zip'):
        raise ValueError('Недопустимое имя rollback-архива')
    with tempfile.TemporaryDirectory(dir=settings.data_dir) as root:
        temp = Path(root)
        _extract(settings.data_dir / 'backups' / name, temp)
        _install_pair(temp)
    marker.unlink()
    durable(marker.parent)


def _finish_restore(temp, replace_photos):
    rollback = create_archive()
    marker = _marker()
    temporary = marker.with_suffix('.tmp')
    temporary.write_text(json.dumps(rollback.name))
    publish(temporary, marker)
    try:
        if replace_photos:
            _install_pair(temp)
        else:
            install_database(temp / DB_NAME)
        # A restore always invalidates the old cursor, even if the restored
        # revision is equal to or greater than a client's last revision.
        from .database import initialize_schema, transaction
        with transaction() as db:
            initialize_schema(db)
            rotate_generation(db)
        # Make the generation durable before releasing the rollback marker.
        with closing(sqlite3.connect(settings.database_path)) as db:
            db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        durable(settings.database_path)
    except Exception:
        recover_interrupted_restore()
        raise
    marker.unlink()
    durable(marker.parent)
    return rollback


def restore_archive(path, *, allow_mobile=False):
    with tempfile.TemporaryDirectory(dir=settings.data_dir) as root:
        temp = Path(root)
        _extract(path, temp, allow_mobile=allow_mobile)
        return _finish_restore(temp, replace_photos=True)


def restore_database_only(path):
    with tempfile.TemporaryDirectory(dir=settings.data_dir) as root:
        temp = Path(root)
        validate_backup(path)
        copy_database(path, temp / DB_NAME)
        _verify_references(temp / DB_NAME, settings.photos_dir)
        return _finish_restore(temp, replace_photos=False)
