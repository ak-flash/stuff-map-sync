"""Immutable image blobs. The mutable photo UUID lives in the inventory table."""
import hashlib
import os
import re
import sqlite3
import tempfile
import time
from pathlib import Path

from PIL import Image, UnidentifiedImageError
from pillow_heif import register_heif_opener

from .config import settings


register_heif_opener()
FORMATS = {'JPEG': ('jpg', {'image/jpeg'}), 'PNG': ('png', {'image/png'}),
           'WEBP': ('webp', {'image/webp'}), 'HEIF': ('heic', {'image/heic', 'image/heif'})}
EXTENSIONS = {'jpeg': 'jpg', 'heif': 'heic'}
BLOB = re.compile(r'[a-f0-9]{64}\.(?:jpg|png|webp|heic)')


class PhotoError(ValueError):
    def __init__(self, detail, status=415):
        super().__init__(detail)
        self.status = status


def store_image(stream, filename, mime=None, *, photos_dir=None, max_bytes=None):
    photos_dir = settings.photos_dir if photos_dir is None else photos_dir
    max_bytes = settings.max_upload_mb * 1024**2 if max_bytes is None else max_bytes
    suffix = Path(filename).suffix.lower().lstrip('.')
    with tempfile.NamedTemporaryFile(dir=photos_dir, prefix='.upload-', delete=False) as tmp:
        path = Path(tmp.name)
    try:
        digest = hashlib.sha256()
        with path.open('wb') as out:
            while chunk := stream.read(256 * 1024):
                if out.tell() + len(chunk) > max_bytes:
                    raise PhotoError('Файл слишком большой', 413)
                out.write(chunk)
                digest.update(chunk)
            if out.tell() == 0:
                raise PhotoError('Пустой файл фотографии')
            out.flush()
            os.fsync(out.fileno())
        try:
            with Image.open(path) as im:
                ext, expected = FORMATS[im.format]
                if (ext != EXTENSIONS.get(suffix, suffix) or (mime is not None and mime not in expected) or
                        im.width * im.height > 40_000_000):
                    raise PhotoError('Тип, расширение или размеры фото не совпадают')
                im.verify()
            with Image.open(path) as im:
                im.load()  # a header alone is not a complete image
        except (KeyError, OSError, SyntaxError, UnidentifiedImageError, Image.DecompressionBombError, RuntimeError) as error:
            raise PhotoError('Повреждённое или неподдерживаемое изображение') from error
        blob = f'{digest.hexdigest()}.{ext}'
        target = photos_dir / blob
        if not target.exists():
            path.replace(target)
            try:
                fd = os.open(photos_dir, os.O_RDONLY)
            except PermissionError:
                fd = None
            if fd is not None:
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
        else:
            target.touch()  # refresh lease until the metadata push arrives
        return {'id': blob, 'name': blob, 'size': target.stat().st_size, 'sha256': digest.hexdigest()}
    finally:
        path.unlink(missing_ok=True)


def check_blob(blob, photos_dir):
    if not isinstance(blob, str) or not BLOB.fullmatch(blob) or not (photos_dir / blob).is_file():
        raise ValueError('Сначала загрузите файл фотографии')


def collect_unused(db: sqlite3.Connection):
    # History is replayable by devices that have been offline indefinitely.
    # Old versions can only be removed after a history checkpoint.
    used = {r[0] for r in db.execute("SELECT blob_id FROM photos UNION SELECT json_extract(payload,'$.blob_id') FROM sync_changes WHERE table_name='photos'")}
    removed = 0
    for path in settings.photos_dir.iterdir():
        if (BLOB.fullmatch(path.name) or path.name.startswith('.upload-')) and path.name not in used and path.stat().st_mtime < time.time() - 86400:
            path.unlink()
            removed += 1
    return removed
