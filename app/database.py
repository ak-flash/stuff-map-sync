"""Подключение к SQLite и инициализация схемы."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from typing import Iterator

from .config import settings
from .migrations import migrate
from .schema import (
    CHANGES_TABLE_SQL,
    CLIENT_OPERATIONS_TABLE_SQL,
    CLIENT_CURSORS_TABLE_SQL,
    META_TABLE_SQL,
    SCHEMA_VERSION_SQL,
    TABLES,
    create_index_sql,
    create_table_sql,
)


def connect(path=None) -> sqlite3.Connection:
    connection = sqlite3.connect(
        path if path is not None else settings.database_path,
        timeout=30,
        isolation_level=None,  # явное управление транзакциями
        check_same_thread=False,
    )
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute("PRAGMA synchronous = FULL")
    connection.execute("PRAGMA busy_timeout = 30000")
    return connection


@contextmanager
def transaction() -> Iterator[sqlite3.Connection]:
    connection = connect()
    try:
        connection.execute("BEGIN IMMEDIATE")
        yield connection
        connection.execute("COMMIT")
    except Exception:
        try:
            connection.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        connection.close()


def initialize_schema(connection) -> None:
    connection.execute(META_TABLE_SQL)
    connection.execute(SCHEMA_VERSION_SQL)
    connection.execute(CHANGES_TABLE_SQL)
    connection.execute(CLIENT_OPERATIONS_TABLE_SQL)
    connection.execute(CLIENT_CURSORS_TABLE_SQL)
    for spec in TABLES:
        connection.execute(create_table_sql(spec))
    migrate(connection)
    for spec in TABLES:
        for statement in create_index_sql(spec):
            connection.execute(statement)


def init_database() -> None:
    settings.photos_dir.mkdir(parents=True, exist_ok=True)
    with transaction() as connection:
        initialize_schema(connection)
