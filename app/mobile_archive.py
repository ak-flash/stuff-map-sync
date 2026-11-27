"""Convert the phone's manifest + data.json ZIP into a staged server backup."""
import hashlib
import json
from contextlib import closing
from pathlib import PurePosixPath

from .database import connect, initialize_schema
from .models import Change
from .photos import store_image
from .schema import TABLES, TABLES_BY_NAME, TRASH_TABLES, containers_in_order
from .sync_store import apply_changes


PHOTO_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp', '.heic', '.heif'}
MAX_JSON_BYTES = 16 * 1024**2
MAX_PHOTO_BYTES = 256 * 1024**2


def _error(detail):
    return ValueError(f'Мобильный архив: {detail}')


def _load_json(archive, entry):
    if entry.file_size > MAX_JSON_BYTES:
        raise _error('слишком большой JSON')
    raw = archive.read(entry)
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise _error('ожидался объект JSON')
    return parsed, raw


def _photo_path(uri, id, names):
    if not isinstance(uri, str) or not uri or not isinstance(id, str):
        raise _error('некорректная ссылка на фото')
    if uri in names:
        return uri
    # Older exports kept the device's absolute URI in data.json. It is only
    # used to match a member of this ZIP, never as a filesystem path.
    path = uri.removeprefix('file://')
    if path.startswith('/'):
        tail = PurePosixPath(path).parts
        own = ['/'.join(tail[i:]) for i, p in enumerate(tail) if p == 'photos' and '/'.join(tail[i:]) in names]
        if len(own) == 1:
            return own[0]
        external = f'external-photos/{id}{PurePosixPath(path).suffix}'
        if not own and external in names:
            return external
    raise _error('не найдены байты фотографии')


def _read_tables(data, manifest):
    if data.get('version') != '1.2.0' or not isinstance(manifest, dict):
        raise _error('неподдерживаемый формат данных')
    expected = set(TABLES_BY_NAME)
    present = set(data) - {'version'}
    if present not in (expected, expected - {'item_relations'}) or set(manifest) != present:
        raise _error('не совпадает состав таблиц')
    for table in present:
        rows = data[table]
        if not isinstance(rows, list) or type(manifest[table]) is not int or manifest[table] != len(rows):
            raise _error('не совпадает число записей')
        keys = set()
        for row in rows:
            if not isinstance(row, dict):
                raise _error('некорректная строка таблицы')
            key = tuple(row.get(c) for c in TABLES_BY_NAME[table].primary_key)
            if not all(isinstance(v, str) and 0 < len(v) <= 128 and '|' not in v for v in key) or key in keys:
                raise _error('неуникальный или некорректный ключ')
            keys.add(key)
    return data


def stage_mobile_archive(archive, entries, destination, photos):
    files = {e.filename: e for e in entries if not e.is_dir()}
    if not {'data.json', 'manifest.json'} <= files.keys():
        raise _error('обязательны data.json и manifest.json')
    manifest, _ = _load_json(archive, files.pop('manifest.json'))
    data, raw = _load_json(archive, files.pop('data.json'))
    version = manifest.get('formatVersion')
    if version not in ('1', '2') or type(manifest.get('dataJsonBytes')) is not int or manifest['dataJsonBytes'] != len(raw):
        raise _error('размер или версия manifest не совпадают')
    checksum = manifest.get('dataJsonSha256')
    if version == '2' and (not isinstance(checksum, str) or checksum.lower() != hashlib.sha256(raw).hexdigest()):
        raise _error('контрольная сумма data.json не совпадает')
    _read_tables(data, manifest.get('tables'))
    listed = manifest.get('photos')
    if not isinstance(listed, list):
        raise _error('manifest не содержит списка файлов')
    blobs = {}
    for entry in listed:
        if not isinstance(entry, dict):
            raise _error('некорректная запись фото')
        name, size, sha = entry.get('path'), entry.get('size'), entry.get('sha256')
        if (not isinstance(name, str) or name not in files or name in blobs or
            not isinstance(sha, str) or type(size) is not int or size != files[name].file_size):
            raise _error('manifest не соответствует каталогу фото')
        with archive.open(files[name]) as stream:
            upload = store_image(stream, name, photos_dir=photos, max_bytes=MAX_PHOTO_BYTES)
        if upload['sha256'] != sha.lower():
            raise _error('контрольная сумма фото не совпадает')
        blobs[name] = upload['id']
    if files.keys() != blobs.keys():
        raise _error('manifest не соответствует каталогу фото')

    deletes = []
    with closing(connect(destination)) as db:
        db.execute('BEGIN IMMEDIATE')
        initialize_schema(db)
        for spec in TABLES:
            rows = data.get(spec.name, [])
            if spec.name == 'containers':
                rows = containers_in_order([{**r, 'parent_container_id': r.get('parent_container_id')} for r in rows])
            for row in rows:
                if spec.name == 'photos':
                    row = {**row, 'blob_id': blobs[_photo_path(row.get('uri'), row['id'], blobs)]}
                if spec.name == 'item_custom_fields' and row.get('value') is None:
                    row = {**row, 'value': ''}
                if spec.name in TRASH_TABLES and row.get('deleted_at') is not None:
                    deletes.append(Change(table=spec.name, op='delete', data=row))
                apply_changes(db, [Change(table=spec.name, data=row)], 'mobile-archive', photos_dir=photos)
        apply_changes(db, list(reversed(deletes)), 'mobile-archive', photos_dir=photos)
        db.execute('COMMIT')
        db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
