"""Sequential, transactional upgrades. v1 logged keys, not row versions."""
import json
import sqlite3
import uuid
from pathlib import Path

from .config import settings
from .photos import store_image, PhotoError
from .schema import SCHEMA_VERSION, TABLES, TABLES_BY_NAME, TRASH_TABLES, containers_in_order, create_table_sql


def verify_schema_version(connection):
    row = connection.execute("SELECT value FROM sync_meta WHERE key='schema_version'").fetchone()
    if not row or not 1 <= int(row[0]) <= SCHEMA_VERSION:
        raise ValueError('Несовместимая версия схемы сервера')
    return int(row[0])


def rotate_generation(db):
    db.execute("INSERT OR REPLACE INTO sync_meta VALUES ('generation', ?)", (uuid.uuid4().hex,))
    db.execute('DELETE FROM sync_client_cursors')


def _v2(db: sqlite3.Connection):
    db.execute("INSERT INTO sync_meta VALUES ('database_id', ?)", (uuid.uuid4().hex,))
    rotate_generation(db)
    db.execute('ALTER TABLE sync_changes ADD COLUMN payload TEXT')
    db.execute('ALTER TABLE sync_changes ADD COLUMN deleted INTEGER NOT NULL DEFAULT 0')
    db.execute('ALTER TABLE sync_client_operations ADD COLUMN revision INTEGER NOT NULL DEFAULT 0')
    db.execute('ALTER TABLE sync_client_operations ADD COLUMN fingerprint TEXT')
    for table in ('tags', 'custom_fields'):
        if any(r[1] == 'color' and r[3] for r in db.execute(f'PRAGMA table_info({table})')):
            spec = TABLES_BY_NAME[table]
            db.execute(f'ALTER TABLE {table} RENAME TO {table}_v1')
            db.execute(create_table_sql(spec))
            db.execute(f'INSERT INTO {table} SELECT * FROM {table}_v1')
            db.execute(f'DROP TABLE {table}_v1')
    if 'is_favorite' not in {r[1] for r in db.execute('PRAGMA table_info(zones)')}:
        db.execute('ALTER TABLE zones ADD COLUMN is_favorite INTEGER NOT NULL DEFAULT 0')
    for table in sorted(TRASH_TABLES):
        if 'delete_batch_id' not in {r[1] for r in db.execute(f'PRAGMA table_info({table})')}:
            db.execute(f'ALTER TABLE {table} ADD COLUMN delete_batch_id TEXT')
    if 'blob_id' not in {r[1] for r in db.execute('PRAGMA table_info(photos)')}:
        db.execute('ALTER TABLE photos ADD COLUMN blob_id TEXT')
        for photo in db.execute('SELECT id, uri FROM photos').fetchall():
            # Only inspect flat files in our volume, never a URI supplied by a phone.
            for name in (Path(photo['uri'] or '').name, *(photo['id'] + ext for ext in ('.jpg', '.jpeg', '.png', '.webp', '.heic', '.heif'))):
                path = settings.photos_dir / Path(name).name
                if path.is_file() and not path.is_symlink():
                    try:
                        with path.open('rb') as stream:
                            blob = store_image(stream, name, photos_dir=settings.photos_dir)['id']
                        db.execute('UPDATE photos SET blob_id=? WHERE id=?', (blob, photo['id']))
                        break
                    except PhotoError:
                        continue
        db.execute('ALTER TABLE photos DROP COLUMN uri')
    db.execute('UPDATE regions SET deleted_at=unixepoch() WHERE deleted_at IS NULL AND photo_id IN (SELECT id FROM photos WHERE blob_id IS NULL)')
    db.execute('UPDATE photos SET deleted_at=unixepoch() WHERE deleted_at IS NULL AND blob_id IS NULL')
    # Old history has no snapshots. Emit a dependency-ordered baseline above the
    # old high-water mark, so even an unversioned consumer can catch up.
    db.execute('DELETE FROM sync_changes')
    for spec in TABLES:
        rows = db.execute(f'SELECT * FROM {spec.name}').fetchall()
        for row in containers_in_order(rows) if spec.name == 'containers' else rows:
            data = {c: row[c] for c in spec.columns}
            data['deleted_at'] = row['deleted_at']
            key = '|'.join(str(data[c]) for c in spec.primary_key)
            rev = db.execute('INSERT INTO sync_changes(table_name,row_key,payload,deleted) VALUES(?,?,?,?)',
                             (spec.name, key, json.dumps(data), row['deleted_at'] is not None)).lastrowid
            where = ' AND '.join(c + '=?' for c in spec.primary_key)
            db.execute(f'UPDATE {spec.name} SET rev=? WHERE {where}', [rev, *(data[c] for c in spec.primary_key)])


MIGRATIONS = {2: _v2}


def migrate(db):
    for version in range(verify_schema_version(db) + 1, SCHEMA_VERSION + 1):
        MIGRATIONS[version](db)
        db.execute("UPDATE sync_meta SET value=? WHERE key='schema_version'", (str(version),))
