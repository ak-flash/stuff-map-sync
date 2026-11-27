"""SQLite backup helpers. Called under the service's single-worker request gate."""
import os
import shutil
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from .config import settings
from .migrations import verify_schema_version
from .schema import TABLES_BY_NAME


def backup_path(suffix):
    directory = settings.data_dir / 'backups'
    directory.mkdir(parents=True, exist_ok=True)
    return directory / f'stuffmap-{time.time_ns()}{suffix}'


def copy_database(src, dest):
    with closing(sqlite3.connect(src.as_uri() + '?mode=ro', uri=True)) as source, closing(sqlite3.connect(dest)) as out:
        source.backup(out)
        out.execute('PRAGMA wal_checkpoint(TRUNCATE)')


def durable(path):
    flags = os.O_RDONLY if Path(path).is_dir() else os.O_RDWR
    try:
        fd = os.open(path, flags)
    except PermissionError:
        # Windows does not allow opening directories for fsync; file contents
        # have already been flushed before this directory durability hint.
        if Path(path).is_dir():
            return
        raise
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def publish(temp, dest):
    durable(temp)
    for attempt in range(20):
        try:
            temp.replace(dest)
            break
        except PermissionError:
            # Windows releases a closed SQLite handle with a short delay, so the
            # rename is retried before falling back to a non-atomic overwrite.
            if attempt == 19:
                shutil.copyfile(temp, dest)
                temp.unlink()
            else:
                time.sleep(0.05)
    durable(dest.parent)


def create_backup():
    target = backup_path('.db')
    temporary = target.with_suffix('.tmp')
    try:
        copy_database(settings.database_path, temporary)
        publish(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def list_backups(suffix='.db'):
    return sorted((settings.data_dir / 'backups').glob('stuffmap-*' + suffix), key=lambda p: p.stat().st_mtime_ns, reverse=True)


def prune_backups(keep=10, suffix='.db'):
    for old in list_backups(suffix)[keep:]:
        old.unlink(missing_ok=True)


def validate_backup(path: Path):
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        db.execute('PRAGMA trusted_schema=OFF')
        if db.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
            raise ValueError('Резервная копия SQLite повреждена')
        required = {*TABLES_BY_NAME, 'sync_meta', 'sync_changes', 'sync_client_operations', 'sync_client_cursors'}
        actual = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if required != actual - {'sqlite_sequence'} or db.execute("SELECT 1 FROM sqlite_master WHERE type IN ('view','trigger') LIMIT 1").fetchone():
            raise ValueError('Резервная копия содержит несовместимую схему')
        version = verify_schema_version(db)
        if version >= 2:
            for table, spec in TABLES_BY_NAME.items():
                if {c[1] for c in db.execute(f'PRAGMA table_info({table})')} != {*spec.columns, 'rev', 'deleted_at'}:
                    raise ValueError('В резервной копии отсутствуют поля таблицы')
            if db.execute("SELECT COUNT(*) FROM sync_meta WHERE key IN ('database_id','generation') AND length(value)=32").fetchone()[0] != 2:
                raise ValueError('Резервная копия не содержит идентификаторы базы')
            for table, columns in (
                ('sync_changes', {'rev', 'table_name', 'row_key', 'origin', 'created_at', 'payload', 'deleted'}),
                ('sync_client_operations', {'operation_id', 'device_id', 'created_at', 'revision', 'fingerprint'}),
            ):
                if {c[1] for c in db.execute(f'PRAGMA table_info({table})')} != columns:
                    raise ValueError('Резервная копия не содержит журнал обмена')
            if db.execute("SELECT 1 FROM sync_changes WHERE payload IS NULL OR NOT json_valid(payload) LIMIT 1").fetchone():
                raise ValueError('Журнал обмена в резервной копии повреждён')


def install_database(staged):
    target = settings.database_path
    if target.exists():
        with closing(sqlite3.connect(target)) as db:
            if db.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()[0] != 0:
                raise OSError('База используется другим процессом')
    for suffix in ('-wal', '-shm'):
        sidecar = target.with_name(target.name + suffix)
        try:
            sidecar.unlink(missing_ok=True)
        except PermissionError:
            # A read-only connection may keep SQLite's WAL sidecar open on
            # Windows; the checkpoint above has already flushed its content.
            pass
    publish(staged, target)


def restore_backup(path):
    # DB-only restore is the same transaction as ZIP restore, using existing blobs.
    from .archive import restore_database_only
    return restore_database_only(path)
