"""Схема серверной базы и список синхронизируемых таблиц.

Колонки повторяют схему приложения (src/db/schema.ts) за исключением URI фото.
Проверка связей в sync_store учитывает tombstone и порядок применения.
Каждая таблица получает две служебные колонки:

- ``rev``         — монотонная ревизия сервера, растёт при каждом изменении;
- ``deleted_at``  — tombstone: строка не удаляется физически, чтобы клиенты
                    узнали об удалении.
"""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass


@dataclass(frozen=True)
class TableSpec:
    name: str
    columns: tuple[str, ...]
    primary_key: tuple[str, ...]


# Порядок важен: родители идут раньше детей (используется при валидации связей
# и при слиянии в веб-редакторе).
TABLES: tuple[TableSpec, ...] = (
    TableSpec(
        "locations",
        (
            "id",
            "name",
            "description",
            "sort_order",
            "created_at",
            "updated_at",
            "delete_batch_id",
        ),
        ("id",),
    ),
    TableSpec(
        "zones",
        ("id", "location_id", "name", "color", "sort_order", "created_at", "is_favorite", "delete_batch_id"),
        ("id",),
    ),
    TableSpec(
        "containers",
        (
            "id",
            "zone_id",
            "name",
            "additional_info",
            "qr_payload",
            "is_default",
            "parent_container_id",
            "is_favorite",
            "created_at",
            "updated_at",
            "delete_batch_id",
        ),
        ("id",),
    ),
    TableSpec(
        "items",
        (
            "id",
            "container_id",
            "location_id",
            "name",
            "description",
            "quantity",
            "placement_note",
            "barcode",
            "expiry_date",
            "expiry_type",
            "notify_days_before",
            "is_favorite",
            "created_at",
            "updated_at",
            "delete_batch_id",
        ),
        ("id",),
    ),
    TableSpec(
        "photos",
        (
            "id",
            "entity_type",
            "entity_id",
            "blob_id",
            "sort_order",
            "created_at",
            "width",
            "height",
            "processing_preset",
        ),
        ("id",),
    ),
    TableSpec(
        "regions",
        ("id", "photo_id", "entity_type", "entity_id", "points"),
        ("id",),
    ),
    TableSpec("tags", ("id", "name", "icon", "color"), ("id",)),
    TableSpec("item_tags", ("item_id", "tag_id"), ("item_id", "tag_id")),
    TableSpec("custom_fields", ("id", "name", "icon", "color"), ("id",)),
    TableSpec(
        "item_custom_fields",
        ("item_id", "custom_field_id", "value"),
        ("item_id", "custom_field_id"),
    ),
    TableSpec(
        "item_relations",
        ("item_a_id", "item_b_id", "role_a", "role_b"),
        ("item_a_id", "item_b_id"),
    ),
)

TABLES_BY_NAME: dict[str, TableSpec] = {spec.name: spec for spec in TABLES}
TRASH_TABLES = frozenset(('locations', 'zones', 'containers', 'items'))


def containers_in_order(rows):
    """Parents precede children even when their IDs or insertion order differ."""
    by_id = {row['id']: row for row in rows}
    if len(by_id) != len(rows):
        raise ValueError('Дублирующийся ключ контейнера')
    children = defaultdict(list)
    ready = deque()
    for row in rows:
        parent = row['parent_container_id']
        if parent in by_id:
            children[parent].append(row)
        else:
            ready.append(row)
    count = 0
    while ready:
        row = ready.popleft()
        count += 1
        yield row
        ready.extend(children[row['id']])
    if count != len(rows):
        raise ValueError('Цикл вложенных контейнеров')


def create_table_sql(spec: TableSpec) -> str:
    """DDL для таблицы сущности (без служебных колонок)."""
    column_defs = []
    defaults = {
        "sort_order": "INTEGER NOT NULL DEFAULT 0",
        "created_at": "INTEGER NOT NULL DEFAULT (unixepoch())",
        "updated_at": "INTEGER NOT NULL DEFAULT (unixepoch())",
        "color": "TEXT NOT NULL DEFAULT '#2196F3'",
        "is_default": "INTEGER NOT NULL DEFAULT 0",
        "is_favorite": "INTEGER NOT NULL DEFAULT 0",
        "qr_payload": "TEXT NOT NULL DEFAULT ''",
        "role_a": "TEXT NOT NULL DEFAULT ''",
        "role_b": "TEXT NOT NULL DEFAULT ''",
        "value": "TEXT NOT NULL DEFAULT ''",
    }
    for column in spec.columns:
        if column in spec.primary_key:
            column_defs.append(f'"{column}" TEXT NOT NULL')
        elif column in defaults and not (column == 'color' and spec.name != 'zones'):
            column_defs.append(f'"{column}" {defaults[column]}')
        else:
            column_defs.append(f'"{column}"')
    pk = ", ".join(f'"{column}"' for column in spec.primary_key)
    return (
        f'CREATE TABLE IF NOT EXISTS "{spec.name}" (\n  '
        + ",\n  ".join(column_defs)
        + f",\n  rev INTEGER NOT NULL DEFAULT 0,\n  deleted_at INTEGER,\n  PRIMARY KEY ({pk})\n)"
    )


def create_index_sql(spec: TableSpec) -> list[str]:
    """Индексы по служебным колонкам и внешним ключам, нужные для выборок."""
    statements = [
        f'CREATE INDEX IF NOT EXISTS "idx_{spec.name}_rev" ON "{spec.name}"(rev)',
        f'CREATE INDEX IF NOT EXISTS "idx_{spec.name}_deleted_at" '
        f'ON "{spec.name}"(deleted_at)',
    ]
    for column in spec.columns:
        if column.endswith("_id") and column not in spec.primary_key:
            statements.append(
                f'CREATE INDEX IF NOT EXISTS "idx_{spec.name}_{column}" '
                f'ON "{spec.name}"("{column}")'
            )
    return statements


# Служебные таблицы сервера.
META_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS sync_meta (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
)
"""

SCHEMA_VERSION = 2
SCHEMA_VERSION_SQL = "INSERT OR IGNORE INTO sync_meta (key, value) VALUES ('schema_version', '1')"

# Журнал изменений: одна строка на каждое изменение сущности. Нужен, чтобы
# клиенты могли забирать дельту по ревизии и разрешать конфликты.
CLIENT_CURSORS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS sync_client_cursors (
  device_id TEXT PRIMARY KEY,
  acknowledged_rev INTEGER NOT NULL DEFAULT 0,
  updated_at INTEGER NOT NULL DEFAULT (unixepoch())
)
"""

CLIENT_OPERATIONS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS sync_client_operations (
  operation_id TEXT PRIMARY KEY,
  device_id TEXT NOT NULL,
  created_at INTEGER NOT NULL DEFAULT (unixepoch())
)
"""

CHANGES_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS sync_changes (
  rev INTEGER PRIMARY KEY AUTOINCREMENT,
  table_name TEXT NOT NULL,
  row_key TEXT NOT NULL,
  origin TEXT,
  created_at INTEGER NOT NULL DEFAULT (unixepoch())
)
"""
