"""Optimistic row writes, durable receipts and immutable, ordered pull pages."""
import hashlib
import json
import math
import time

from .config import SERVICE_VERSION, settings
from .database import transaction
from .models import ChangedRow, Conflict
from .photos import check_blob
from .schema import TABLES_BY_NAME, TRASH_TABLES


class SyncError(ValueError):
    pass


class MissingParent(SyncError):
    pass


def _row_key(spec, data):
    parts = [data.get(c) for c in spec.primary_key]
    if not all(isinstance(p, str) and 0 < len(p) <= 128 and '|' not in p for p in parts):
        raise SyncError(f'{spec.name}: недопустимый ключ')
    return '|'.join(parts)


def current_revision(db):
    return db.execute('SELECT COALESCE(MAX(rev),0) FROM sync_changes').fetchone()[0]


def identity(db):
    return dict(db.execute("SELECT key,value FROM sync_meta WHERE key IN ('database_id','generation')"))


TEXT_REQUIRED = {'name', 'qr_payload', 'color', 'role_a', 'role_b', 'value'}
INT_FIELDS = {'sort_order', 'created_at', 'updated_at', 'width', 'height', 'expiry_date', 'notify_days_before', 'is_favorite', 'is_default', 'deleted_at'}
INT_REQUIRED = {'sort_order', 'created_at', 'updated_at', 'is_favorite', 'is_default'}
# Only these three parents are physically removed by mobile clients.
HARD_DEPENDENTS = {'photos': ('regions', 'photo_id'), 'tags': ('item_tags', 'tag_id'), 'custom_fields': ('item_custom_fields', 'custom_field_id')}


def _validate_values(table, data):
    for field, value in data.items():
        if field in INT_FIELDS:
            valid = (value is None and field not in INT_REQUIRED) or (type(value) is int and abs(value) <= 2**53 - 1)
            if field in ('is_default', 'is_favorite'):
                valid = valid and value in (0, 1)
        else:
            valid = isinstance(value, str) or (value is None and (field not in TEXT_REQUIRED or field == 'color' and table != 'zones'))
        if not valid:
            raise SyncError(f'{table}.{field}: некорректный тип значения')


def _validate(db, table, data, photos_dir, *, tombstone=False):
    if 'name' in TABLES_BY_NAME[table].columns and not isinstance(data.get('name'), str):
        raise SyncError(f'{table}: требуется название')
    refs = {'zones': {'location_id':'locations'}, 'containers': {'zone_id':'zones'},
            'item_tags': {'item_id':'items', 'tag_id':'tags'}, 'item_custom_fields': {'item_id':'items', 'custom_field_id':'custom_fields'},
            'item_relations': {'item_a_id':'items', 'item_b_id':'items'}, 'regions': {'photo_id':'photos'}}.get(table, {}).copy()
    if table == 'items':
        if data.get('container_id') is not None: refs['container_id'] = 'containers'
        if data.get('location_id') is not None: refs['location_id'] = 'locations'
        if data.get('expiry_type') not in (None, 'expiration', 'warranty'): raise SyncError('Неверный тип срока')
    if table == 'containers' and data.get('parent_container_id'):
        refs['parent_container_id'] = 'containers'
        ancestors = db.execute('WITH RECURSIVE a(id) AS (SELECT ? UNION SELECT c.parent_container_id FROM containers c JOIN a ON c.id=a.id) SELECT 1 FROM a WHERE id=?', (data['parent_container_id'], data['id'])).fetchone()
        if ancestors: raise SyncError('Цикл вложенных контейнеров')
    if table in ('tags', 'custom_fields', 'containers') and not tombstone:
        field = 'qr_payload' if table == 'containers' else 'name'
        if db.execute(f'SELECT 1 FROM {table} WHERE {field}=? AND id!=? AND deleted_at IS NULL', (data.get(field), data['id'])).fetchone():
            raise SyncError(f'{field}: значение уже занято')
    if table in ('photos', 'regions'):
        kind = data.get('entity_type')
        allowed = ('location', 'zone', 'container', 'item') if table == 'photos' else ('zone', 'container')
        if kind not in allowed: raise SyncError('Неверный тип объекта')
        refs['entity_id'] = kind + 's'
    if table == 'photos':
        check_blob(data.get('blob_id'), photos_dir)
        if data.get('processing_preset') not in (None,'compact','balanced','detailed'): raise SyncError('Неверный пресет')
    if table == 'regions':
        try:
            points = json.loads(data['points'])
            if not isinstance(points, list) or not 3 <= len(points) <= 20_000 or not all(
                isinstance(p, dict) and all(type(p[a]) in (int, float) and 0 <= p[a] <= 1 and math.isfinite(p[a]) for a in ('x','y')) for p in points
            ):
                raise ValueError()
        except (ValueError, KeyError, TypeError):
            raise SyncError('Полигон: нужны минимум три точки с координатами 0…1') from None
    if table == 'item_relations' and data['item_a_id'] >= data['item_b_id']: raise SyncError('Неверный порядок связи')
    for field, parent in refs.items():
        active = ' AND deleted_at IS NULL' if parent in HARD_DEPENDENTS else ''
        if not isinstance(data.get(field), str):
            raise SyncError(f'{table}.{field}: требуется ключ родителя')
        if not db.execute(f'SELECT 1 FROM {parent} WHERE id=?' + active, (data[field],)).fetchone():
            raise MissingParent(f'{table}.{field}: родитель не найден')


def _conflict(spec, change, key, row, rev, reason):
    return Conflict(operation_id=change.operation_id, table=spec.name, row_key=key,
        expected_revision=change.base_revision, actual_revision=rev, deleted=not row or row['deleted_at'] is not None,
        data={c: row[c] for c in (*spec.columns, 'deleted_at')} if row else {c: change.data[c] for c in spec.primary_key},
        reason=reason)


def apply_changes(db, changes, origin, *, photos_dir=None):
    photos_dir = settings.photos_dir if photos_dir is None else photos_dir
    applied = skipped = 0
    conflicts, accepted = [], {}
    for change in changes:
        spec = TABLES_BY_NAME.get(change.table)
        if not spec: raise SyncError('Неизвестная таблица')
        key = _row_key(spec, change.data)
        op_id = change.operation_id
        where = ' AND '.join(c + '=?' for c in spec.primary_key)
        pk = [change.data[c] for c in spec.primary_key]
        deleted = change.op == 'delete'
        data = {c: change.data[c] for c in spec.columns if c in change.data}
        has_batch = spec.name in TRASH_TABLES
        if not deleted and has_batch:
            data['delete_batch_id'] = None
        _validate_values(spec.name, data)
        deleted_at = change.data.get('deleted_at') if deleted and has_batch else None
        if deleted_at is not None:
            _validate_values(spec.name, {'deleted_at': deleted_at})
        if op_id:
            fingerprint = hashlib.sha256(json.dumps([spec.name, change.op, change.base_revision, data, deleted_at], sort_keys=True).encode()).hexdigest()
            seen = db.execute('SELECT revision,device_id,fingerprint FROM sync_client_operations WHERE operation_id=?', (op_id,)).fetchone()
            if seen:
                if seen['device_id'] != origin or (seen['fingerprint'] is not None and seen['fingerprint'] != fingerprint):
                    raise SyncError('operation_id уже использован для другой операции')
                accepted[op_id] = seen['revision']
                skipped += 1
                continue
        row = db.execute(f'SELECT * FROM {spec.name} WHERE {where}', pk).fetchone()
        rev = row['rev'] if row else 0
        # The phone updates locations.updated_at through local child triggers;
        # recency alone is not a concurrent change to the location itself.
        identical = row and (row['deleted_at'] is not None) == deleted and (
            deleted or all(row[c] == v for c, v in data.items() if (spec.name, c) != ('locations', 'updated_at'))
        )
        dependency = False
        if deleted and row and spec.name in HARD_DEPENDENTS:
            child, column = HARD_DEPENDENTS[spec.name]
            dependency = bool(db.execute(f'SELECT 1 FROM {child} WHERE {column}=? AND deleted_at IS NULL LIMIT 1', pk).fetchone())
        if dependency or (change.base_revision is not None and rev != change.base_revision and not identical):
            conflicts.append(_conflict(spec, change, key, row, rev, 'dependency' if dependency else 'revision'))
            continue
        if not deleted:
            if spec.name == 'containers' and not data.get('qr_payload') and not row: data['qr_payload'] = 'stuffmap://container/' + key
            try:
                _validate(db, spec.name, {**(dict(row) if row else {}), **data}, photos_dir)
            except MissingParent:
                # A concurrent delete or a rejected parent in the same batch
                # must not roll back other valid journal entries. Unversioned
                # calls (including mobile ZIP staging) still validate strictly.
                if not op_id or change.base_revision is None:
                    raise
                conflicts.append(_conflict(spec, change, key, row, rev, 'dependency'))
                continue
        # Preserve complete soft-deleted rows during first sync. A delete of an
        # already purged row can be acknowledged without creating a fake parent.
        create = not deleted
        if deleted and not row and has_batch and 'name' in data:
            try:
                _validate(db, spec.name, data, photos_dir, tombstone=True)
                create = True
            except SyncError:
                pass
        if (not row and create) or (row and not identical):
            if not row:
                cols = ','.join(data)
                db.execute(f'INSERT INTO {spec.name} ({cols}) VALUES ({",".join("?" for _ in data)})', list(data.values()))
            elif not deleted:
                db.execute(f'UPDATE {spec.name} SET {",".join(c+"=?" for c in data)} WHERE {where}', [*data.values(), *pk])
            deleted_at = (deleted_at if deleted_at is not None else int(time.time())) if deleted else None
            if has_batch and deleted:
                db.execute(f'UPDATE {spec.name} SET delete_batch_id=? WHERE {where}', [data.get('delete_batch_id') or f'{spec.name}:{key}', *pk])
            current = dict(db.execute(f'SELECT {",".join(spec.columns)} FROM {spec.name} WHERE {where}', pk).fetchone())
            current['deleted_at'] = deleted_at
            rev = db.execute('INSERT INTO sync_changes(table_name,row_key,origin,payload,deleted) VALUES(?,?,?,?,?)',
                             (spec.name,key,origin,json.dumps(current,ensure_ascii=False),deleted)).lastrowid
            db.execute(f'UPDATE {spec.name} SET rev=?,deleted_at=? WHERE {where}', [rev, deleted_at, *pk])
        if op_id:
            db.execute('INSERT INTO sync_client_operations(operation_id,device_id,revision,fingerprint) VALUES(?,?,?,?)', (op_id,origin,rev,fingerprint))
            accepted[op_id] = rev
        applied += 1
    return current_revision(db), applied, skipped, conflicts, accepted


def acknowledge_cursor(db, device_id, revision):
    if revision > current_revision(db): raise SyncError('Ревизия ещё не существует')
    db.execute('INSERT INTO sync_client_cursors(device_id,acknowledged_rev) VALUES(?,?) ON CONFLICT(device_id) DO UPDATE SET acknowledged_rev=max(acknowledged_rev,excluded.acknowledged_rev), updated_at=unixepoch()', (device_id,revision))
    return get_cursor(db, device_id)


def get_cursor(db, device_id):
    row = db.execute('SELECT acknowledged_rev FROM sync_client_cursors WHERE device_id=?', (device_id,)).fetchone()
    return row[0] if row else 0


def pull_changes(db, since, limit, device_id=None):
    rev = current_revision(db)
    if since > rev: raise SyncError('Курсор за пределами истории базы')
    rows = [ChangedRow(table=r['table_name'], rev=r['rev'], deleted=bool(r['deleted']), data=json.loads(r['payload']))
            for r in db.execute('SELECT table_name,rev,deleted,payload FROM sync_changes WHERE rev>? ORDER BY rev LIMIT ?', (since, min(limit,settings.pull_page_size)))]
    return rev, bool(rows and rows[-1].rev < rev), rows, get_cursor(db, device_id)


def snapshot(include_deleted=False):
    with transaction() as db:
        tables = {s.name: [dict(r) for r in db.execute(f'SELECT {",".join(s.columns)},rev,deleted_at FROM {s.name} ' + ('' if include_deleted else 'WHERE deleted_at IS NULL'))] for s in TABLES_BY_NAME.values()}
        return {'rev': current_revision(db), **identity(db), 'tables':tables, 'protocol_version':1, 'service_version':SERVICE_VERSION}


def purge_trash(db, rows=(), purge_all=False):
    """Физически удаляет строки корзины и связанные с ними записи.

    Вместе с выбранной строкой удаляются все строки её delete-батча, а также
    фото, полигоны, теги, значения атрибутов и связи этих сущностей. Журнал
    изменений не трогаем: tombstone-изменения остаются доступны клиентам,
    которые ещё не забрали дельту.
    """
    if not purge_all and not rows:
        raise SyncError('Не выбраны элементы корзины')
    targets = {table: set() for table in TRASH_TABLES}
    batches = set()

    def json_ids(table):
        return json.dumps(sorted(targets[table]))

    for row in rows:
        if row.table not in TRASH_TABLES:
            raise SyncError('В корзине нет такой таблицы')
        record = db.execute(f'SELECT id,delete_batch_id,deleted_at FROM {row.table} WHERE id=?', (row.id,)).fetchone()
        if not record or record['deleted_at'] is None:
            raise SyncError('Элемент уже удалён из корзины')
        targets[row.table].add(row.id)
        if record['delete_batch_id']:
            batches.add(record['delete_batch_id'])

    if purge_all:
        for table in TRASH_TABLES:
            targets[table].update(r[0] for r in db.execute(f'SELECT id FROM {table} WHERE deleted_at IS NOT NULL'))
            batches.update(r[0] for r in db.execute(
                f'SELECT DISTINCT delete_batch_id FROM {table} WHERE deleted_at IS NOT NULL AND delete_batch_id IS NOT NULL'))
    if batches:
        marks = ','.join('?' for _ in batches)
        for table in TRASH_TABLES:
            targets[table].update(r[0] for r in db.execute(
                f'SELECT id FROM {table} WHERE delete_batch_id IN ({marks})', tuple(batches)))
    if not any(targets.values()):
        return {'removed': 0}

    for table, entity in (('locations', 'location'), ('zones', 'zone'), ('containers', 'container'), ('items', 'item')):
        if not targets[table]:
            continue
        photos = 'SELECT id FROM photos WHERE entity_type=? AND entity_id IN (SELECT value FROM json_each(?))'
        db.execute(f'DELETE FROM regions WHERE photo_id IN ({photos})', (entity, json_ids(table)))
        db.execute(f'DELETE FROM photos WHERE entity_type=? AND entity_id IN (SELECT value FROM json_each(?))', (entity, json_ids(table)))
        db.execute(f'DELETE FROM regions WHERE entity_type=? AND entity_id IN (SELECT value FROM json_each(?))', (entity, json_ids(table)))
    if targets['items']:
        for table, column in (('item_tags', 'item_id'), ('item_custom_fields', 'item_id'),
                              ('item_relations', 'item_a_id'), ('item_relations', 'item_b_id')):
            db.execute(f'DELETE FROM {table} WHERE {column} IN (SELECT value FROM json_each(?))', (json_ids('items'),))

    removed = 0
    for table in ('items', 'containers', 'zones', 'locations'):
        if targets[table]:
            removed += db.execute(f'DELETE FROM {table} WHERE id IN (SELECT value FROM json_each(?))', (json_ids(table),)).rowcount
    return {'removed': removed}


SEARCH_LIMIT_MAX = 200


def _icontains(value, needle):
    return int(needle in str(value or '').casefold())


def _place(*parts):
    return ' / '.join(part for part in parts if part)


def search(term, limit=50):
    """Поиск контейнеров и вещей на сервере без выгрузки всего снапшота."""
    query = term.strip()
    if not query:
        return {'containers': [], 'items': [], 'has_more': {'containers': False, 'items': False}}
    limit = max(1, min(int(limit), SEARCH_LIMIT_MAX))
    needle = query.casefold()
    with transaction() as db:
        db.create_function('icontains', 2, _icontains, deterministic=True)
        containers = db.execute(
            '''
            SELECT c.id, c.name, p.name AS parent_name, z.name AS zone_name, l.name AS location_name,
                   (SELECT ph.blob_id FROM photos ph WHERE ph.entity_type='container' AND ph.entity_id=c.id AND ph.deleted_at IS NULL ORDER BY ph.sort_order, ph.id LIMIT 1) AS photo_blob_id
            FROM containers c
            LEFT JOIN containers p ON p.id = c.parent_container_id
            LEFT JOIN zones z ON z.id = c.zone_id
            LEFT JOIN locations l ON l.id = z.location_id
            WHERE c.deleted_at IS NULL
              AND (icontains(c.name, ?) OR icontains(c.additional_info, ?) OR icontains(c.qr_payload, ?))
            ORDER BY c.name COLLATE NOCASE, c.id
            LIMIT ?
            ''',
            (needle, needle, needle, limit + 1),
        ).fetchall()
        items = db.execute(
            '''
            SELECT i.id, i.name, i.quantity, ct.name AS container_name, cz.name AS zone_name,
                   COALESCE(czl.name, i_l.name) AS location_name,
                   (SELECT ph.blob_id FROM photos ph WHERE ph.entity_type='item' AND ph.entity_id=i.id AND ph.deleted_at IS NULL ORDER BY ph.sort_order, ph.id LIMIT 1) AS photo_blob_id
            FROM items i
            LEFT JOIN containers ct ON ct.id = i.container_id
            LEFT JOIN zones cz ON cz.id = ct.zone_id
            LEFT JOIN locations czl ON czl.id = cz.location_id
            LEFT JOIN locations i_l ON i_l.id = i.location_id
            WHERE i.deleted_at IS NULL
              AND (
                icontains(i.name, ?) OR icontains(i.description, ?) OR icontains(i.placement_note, ?) OR icontains(i.barcode, ?)
                OR EXISTS (SELECT 1 FROM item_tags it JOIN tags t ON t.id = it.tag_id WHERE it.item_id = i.id AND icontains(t.name, ?))
                OR EXISTS (SELECT 1 FROM item_custom_fields f JOIN custom_fields cf ON cf.id = f.custom_field_id WHERE f.item_id = i.id AND (icontains(cf.name, ?) OR icontains(f.value, ?)))
              )
            ORDER BY i.name COLLATE NOCASE, i.id
            LIMIT ?
            ''',
            (needle, needle, needle, needle, needle, needle, needle, limit + 1),
        ).fetchall()
    container_rows = [
        {'id': r['id'], 'name': r['name'], 'place': _place(r['location_name'], r['zone_name'], r['parent_name']), 'photo_blob_id': r['photo_blob_id']}
        for r in containers
    ]
    item_rows = [
        {'id': r['id'], 'name': r['name'], 'place': _place(r['location_name'], r['zone_name'], r['container_name']), 'quantity': r['quantity']}
        for r in items
    ]
    return {
        'containers': container_rows[:limit],
        'items': item_rows[:limit],
        'has_more': {'containers': len(container_rows) > limit, 'items': len(item_rows) > limit},
    }
