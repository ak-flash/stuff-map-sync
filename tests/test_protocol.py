import hashlib
import io
import json
import os
import socket
import tempfile
import threading
import unittest
import zipfile
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from contextlib import ExitStack, closing, contextmanager
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('STUFFMAP_SYNC_TOKEN', 'protocol-test-token-123456')
os.environ.setdefault('STUFFMAP_SYNC_DATA_DIR', tempfile.mkdtemp())

import httpx
import uvicorn
from fastapi.testclient import TestClient
from PIL import Image

from app import archive, backup, config, database, http_guard, main, migrations, photos, sync_store
from app.rate_limit import RateLimiter
from app.schema import (
    CHANGES_TABLE_SQL, CLIENT_CURSORS_TABLE_SQL, CLIENT_OPERATIONS_TABLE_SQL, META_TABLE_SQL,
    SCHEMA_VERSION_SQL, TABLES, create_table_sql,
)


POINTS = '[{"x":0.1,"y":0.2},{"x":0.8,"y":0.3},{"x":0.5,"y":0.9}]'


def png(color='red'):
    image = io.BytesIO()
    Image.new('RGB', (12, 8), color).save(image, 'PNG')
    return image.getvalue()


def change(table, data, operation_id, base_revision=0, op='upsert'):
    return dict(table=table, data=data, operation_id=operation_id, base_revision=base_revision, op=op)


@contextmanager
def sandbox(photo_parent=None, **overrides):
    with ExitStack() as stack:
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        photo_root = Path(stack.enter_context(tempfile.TemporaryDirectory(dir=photo_parent)))
        settings = replace(config.settings, data_dir=root, photo_volume=photo_root, allowed_hosts=['localhost', '127.0.0.1'], **overrides)
        for module in (archive, backup, config, database, http_guard, main, migrations, photos, sync_store):
            stack.enter_context(patch.object(module, 'settings', settings))
        stack.enter_context(patch.object(main, 'read_limiter', RateLimiter(1000, 60)))
        stack.enter_context(patch.object(main, 'write_limiter', RateLimiter(1000, 60)))
        yield settings


def auth():
    return {'Authorization': 'Bearer ' + config.settings.token}


def bound(health):
    return {**auth(), 'X-StuffMap-Protocol': '1', 'X-StuffMap-Database': health['database_id'],
            'X-StuffMap-Generation': health['generation']}


def mobile_zip(photo_bytes, *, damaged=False):
    data = {t.name: [] for t in TABLES}
    data.update(version='1.2.0', locations=[{'id':'house', 'name':'Дом'}],
                zones=[{'id':'zone', 'location_id':'house', 'name':'Гараж'}],
                containers=[{'id':'box-child', 'zone_id':'zone', 'name':'Детали', 'qr_payload':'qr-child', 'parent_container_id':'box'},
                            {'id':'box', 'zone_id':'zone', 'name':'Ящик', 'qr_payload':'qr'}],
                items=[{'id':'item', 'container_id':'box-child', 'name':'Дрель', 'deleted_at':100, 'delete_batch_id':'trash-1'}],
                photos=[{'id':'pic', 'entity_type':'item', 'entity_id':'item', 'uri':'file:///device/Documents/photos/nested/shelf.png'}],
                regions=[{'id':'outline', 'photo_id':'pic', 'entity_type':'container', 'entity_id':'box', 'points':POINTS}])
    raw = json.dumps(data, ensure_ascii=False).encode()
    path = 'photos/nested/shelf.png'
    manifest = {'formatVersion':'2', 'backupId':'phone', 'createdAt':'2026-11-26T00:00:00Z',
                'dataJsonBytes':len(raw), 'dataJsonSha256':hashlib.sha256(raw).hexdigest(),
                'tables':{t.name:len(data[t.name]) for t in TABLES},
                'photos':[{'path':path, 'size':len(photo_bytes), 'sha256':('0' * 64 if damaged else hashlib.sha256(photo_bytes).hexdigest())}]}
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w') as zip:
        zip.writestr('data.json', raw)
        zip.writestr('manifest.json', json.dumps(manifest))
        zip.writestr(path, photo_bytes)
    return stream.getvalue()


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.settings = self.enterContext(sandbox(max_push_operations=1200))
        self.client = self.enterContext(TestClient(main.app, base_url='http://localhost'))
        self.identity = self.client.get('/api/v1/health').json()
        self.headers = bound(self.identity)

    def successful(self, response):
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def push(self, changes, device='phone', atomic=False, headers=None):
        return self.client.post('/api/v1/sync/push', headers=self.headers if headers is None else headers,
                                json={'device_id':device, 'changes':changes, 'atomic':atomic})

    def snapshot(self):
        return self.successful(self.client.get('/api/v1/snapshot?include_deleted=true', headers=auth()))

    def upload(self, content, name='photo.png', mime='image/png'):
        return self.client.post('/api/v1/photos', headers=self.headers, files={'file':(name, content, mime)})

    def test_routes_authorization_and_host_origin_policy(self):
        self.assertEqual(self.client.get('/api/health').json(), self.identity)
        self.assertEqual(self.client.get('/api/v1/health', headers={'Host':'not-configured.local'}).status_code, 400)
        self.assertEqual(self.client.get('/api/v1/snapshot').status_code, 401)
        self.assertEqual(self.client.get('/api/v1/photos/missing').status_code, 401)
        op = change('locations', {'id':'loc', 'name':'Дача'}, 'operation')
        self.assertEqual(self.push([op], headers={**self.headers, 'origin':'http://other.local'}).status_code, 403)
        self.assertEqual(self.snapshot()['rev'], 0)
        self.successful(self.push([op], headers={**self.headers, 'origin':'http://localhost'}))
        self.assertEqual(self.client.get('/api/sync/pull', headers=auth()).json()['page_rev'], 1)
        self.assertEqual(self.push([op], headers={**self.headers,'X-StuffMap-Protocol':'9'}).status_code, 426)
        self.assertEqual(self.push([op], headers={**self.headers,'X-StuffMap-Generation':'stale'}).status_code, 409)
        self.assertEqual(self.push([{**op,'base_revision':None}]).status_code, 422)

    def test_1001_events_page_resume_and_immutable_payload(self):
        changes = [change('locations', {'id':f'l{i}', 'name':f'Name {i}'}, f'op{i}') for i in range(1001)]
        accepted = self.successful(self.push(changes))
        self.assertEqual(len(accepted['accepted']), 1001)
        headers = {**self.headers, 'X-StuffMap-Device':'laptop'}
        first = self.successful(self.client.get('/api/v1/sync/pull', headers=headers))
        self.assertEqual((first['rev'], first['page_rev'], first['has_more']), (1001, 1000, True))
        self.successful(self.push([change('locations', {'id':'l0','name':'New'}, 'update', 1)], 'web'))
        before_ack = self.successful(self.client.get('/api/v1/sync/pull', headers=headers))
        self.assertEqual(before_ack['acknowledged_rev'], 0)
        self.assertEqual(before_ack['changes'], first['changes'])
        self.successful(self.client.post('/api/v1/sync/cursor', headers=headers, json={'device_id':'laptop','revision':1000}))
        remaining = self.successful(self.client.get('/api/v1/sync/pull?since=1000', headers=headers))
        self.assertEqual([e['rev'] for e in remaining['changes']], [1001, 1002])
        self.assertEqual((remaining['page_rev'], remaining['acknowledged_rev'], remaining['has_more']), (1002, 1000, False))
        self.assertEqual(self.push(changes + changes[:200]).status_code, 413)

    def test_partial_receipts_atomic_group_and_delete_vs_edit(self):
        original = change('locations', {'id':'loc', 'name':'Initial'}, 'create')
        rev = self.successful(self.push([original]))['accepted']['create']
        self.assertEqual(self.successful(self.push([original]))['accepted'], {'create':rev})
        self.assertEqual(self.push([{**original, 'data':{'id':'different','name':'other'}}]).status_code, 400)
        web = change('locations', {'id':'loc','name':'Browser'}, 'web', rev)
        web_rev = self.successful(self.push([web], 'web'))['accepted']['web']
        delete = change('locations', {'id':'loc'}, 'delete-stale', rev, 'delete')
        extra = change('locations', {'id':'new','name':'Another'}, 'new')
        grouped = self.successful(self.push([extra, delete], atomic=True))
        self.assertEqual(grouped['accepted'], {})
        self.assertEqual([row['id'] for row in self.snapshot()['tables']['locations']], ['loc'])
        partial = self.successful(self.push([extra, delete]))
        self.assertIn('new', partial['accepted'])
        self.assertFalse(partial['conflicts'][0]['deleted'])
        self.assertEqual(partial['conflicts'][0]['data']['name'], 'Browser')
        removed = self.successful(self.push([change('locations', {'id':'loc','delete_batch_id':'trash-2'}, 'delete', web_rev, 'delete')]))
        stale_edit = self.successful(self.push([change('locations', {'id':'loc','name':'Overwrite'}, 'stale', web_rev)], 'web'))
        self.assertTrue(stale_edit['conflicts'][0]['deleted'])
        self.assertEqual(stale_edit['conflicts'][0]['data']['delete_batch_id'], 'trash-2')
        self.successful(self.push([change('locations', {'id':'loc','name':'Restored'}, 'undo', removed['accepted']['delete'])]))
        restored = next(r for r in self.snapshot()['tables']['locations'] if r['id']=='loc')
        self.assertEqual((restored['deleted_at'], restored['delete_batch_id']), (None, None))

    def test_upload_bytes_order_validation_dependencies_and_gc(self):
        original = png()
        first = self.successful(self.upload(original))
        self.assertEqual(self.successful(self.upload(original, 'second.png')), first)
        self.assertEqual(first['sha256'], hashlib.sha256(original).hexdigest())
        self.assertEqual(self.upload(original[:35]).status_code, 415)
        self.assertEqual(self.upload(original, 'image.jpg', 'image/jpeg').status_code, 415)
        self.assertEqual(self.upload(original, mime='text/plain').status_code, 415)
        self.successful(self.push([
            change('locations', {'id':'home','name':'Дом'}, 'home'),
            change('zones', {'id':'room','location_id':'home','name':'Комната'}, 'room'),
            change('photos', {'id':'photo','entity_type':'zone','entity_id':'room','blob_id':first['id']}, 'photo'),
            change('regions', {'id':'region','photo_id':'photo','entity_type':'zone','entity_id':'room','points':POINTS}, 'region'),
        ]))
        second = self.successful(self.upload(png('blue')))['id']
        self.successful(self.push([change('photos', {'id':'photo','blob_id':second,'sort_order':3}, 'replace', 3)]))
        conflict = self.successful(self.push([change('photos', {'id':'photo'}, 'delete', 5, 'delete')]))['conflicts'][0]
        self.assertEqual(conflict['reason'], 'dependency')
        self.successful(self.push([change('regions', {'id':'region'}, 'delete-region', 4, 'delete'),
                                   change('photos', {'id':'photo'}, 'delete-photo', 5, 'delete')], atomic=True))
        orphan = self.successful(self.upload(png('green')))['id']
        for p in self.settings.photos_dir.iterdir():
            os.utime(p, (1, 1))
        self.assertEqual(self.successful(self.client.post('/api/v1/admin/photos/prune', headers=auth())), {'removed':1})
        self.assertFalse((self.settings.photos_dir / orphan).exists())
        self.assertEqual(self.client.get(f"/api/v1/photos/{first['id']}", headers=self.headers).content, original)
        self.assertEqual(sorted(p.name for p in self.settings.photos_dir.iterdir()), sorted([first['id'],second]))

    def test_deleted_photo_and_new_polygon_conflict_without_blocking_other_rows(self):
        blob = self.successful(self.upload(png()))['id']
        original = self.successful(self.push([
            change('locations', {'id':'home', 'name':'Home'}, 'home'),
            change('zones', {'id':'room', 'location_id':'home', 'name':'Room'}, 'room'),
            change('photos', {'id':'pic', 'entity_type':'zone', 'entity_id':'room', 'blob_id':blob}, 'photo'),
        ]))['accepted']['photo']
        removed = self.successful(self.push([change('photos', {'id':'pic'}, 'delete', original, 'delete')], 'web'))
        edits = self.successful(self.push([
            change('photos', {'id':'pic', 'sort_order':2}, 'stale-photo', original),
            change('regions', {'id':'outline', 'photo_id':'pic', 'entity_type':'zone', 'entity_id':'room', 'points':POINTS}, 'new-region'),
            change('locations', {'id':'other', 'name':'Other'}, 'independent'),
        ]))
        self.assertEqual(set(edits['accepted']), {'independent'})
        self.assertEqual([(c['operation_id'], c['reason'], c['actual_revision'], c['deleted']) for c in edits['conflicts']], [
            ('stale-photo', 'revision', removed['accepted']['delete'], True),
            ('new-region', 'dependency', 0, True),
        ])
        self.assertEqual(self.snapshot()['tables']['regions'], [])

    def test_import_validates_mobile_archive_and_rotates_generation(self):
        original = png()
        damaged = self.client.post('/api/v1/admin/import', headers=auth(), files={'file':('damaged.zip',mobile_zip(original, damaged=True))})
        self.assertEqual(damaged.status_code, 422, damaged.text)
        self.assertEqual(self.snapshot()['rev'], 0)
        self.assertEqual(list(self.settings.photos_dir.iterdir()), [])
        result = self.successful(self.client.post('/api/v1/admin/import', headers=auth(), files={'file':('phone.zip',mobile_zip(original))}))
        self.assertTrue((self.settings.data_dir / 'backups' / result['rollback']).is_file())
        data = self.snapshot()
        self.assertNotEqual(data['database_id'], self.identity['database_id'])
        self.assertEqual(self.client.get('/api/v1/sync/pull', headers=self.headers).status_code, 409)
        self.assertEqual(data['tables']['items'][0]['deleted_at'], 100)
        self.assertEqual(data['tables']['regions'][0]['points'], POINTS)
        photo = data['tables']['photos'][0]
        self.assertNotIn('uri', photo)
        self.assertEqual(self.client.get('/api/v1/photos/' + photo['id'], headers=bound(data)).content, original)

    def test_export_and_restore_on_other_volume(self):
        self.successful(self.client.post('/api/v1/admin/import', headers=auth(), files={'file':('phone.zip',mobile_zip(png()))}))
        original = self.snapshot()
        exported = self.client.post('/api/v1/admin/export', headers=auth())
        self.assertEqual(exported.status_code, 200)
        photo_parent = '/dev/shm' if Path('/dev/shm').is_dir() and os.access('/dev/shm', os.W_OK) else None
        with sandbox(photo_parent=photo_parent) as destination, TestClient(main.app, base_url='http://localhost') as second:
            if photo_parent:
                self.assertNotEqual(destination.data_dir.stat().st_dev, destination.photos_dir.stat().st_dev)
            empty = second.get('/api/health').json()
            self.assertNotEqual(empty['database_id'], original['database_id'])
            restored = second.post('/api/v1/admin/import', headers=auth(), files={'file':('portable.zip',exported.content)})
            self.assertEqual(restored.status_code, 200, restored.text)
            regained = second.get('/api/v1/snapshot?include_deleted=true', headers=auth()).json()
            self.assertEqual(regained['database_id'], original['database_id'])
            self.assertNotEqual(regained['generation'], original['generation'])
            self.assertEqual(regained['tables'], original['tables'])
            blob = regained['tables']['photos'][0]['blob_id']
            self.assertEqual(hashlib.sha256((destination.photos_dir / blob).read_bytes()).hexdigest(), blob.split('.')[0])

    def test_restart_recovers_interrupted_restore_before_accepting_requests(self):
        self.successful(self.client.post('/api/v1/admin/import', headers=auth(), files={'file':('phone.zip',mobile_zip(png()))}))
        original = self.snapshot()
        rollback = archive.create_archive()
        blob = original['tables']['photos'][0]['blob_id']
        # The process stopped after installing a different SQLite file, but
        # before installing that file's photos or clearing the rollback marker.
        with sandbox() as empty:
            database.init_database()
            other = empty.database_path.read_bytes()
        archive._marker().write_text(json.dumps(rollback.name))
        (self.settings.photos_dir / blob).unlink()
        self.settings.database_path.write_bytes(other)
        self.assertEqual(self.client.get('/api/v1/snapshot', headers=auth()).status_code, 503)
        with TestClient(main.app, base_url='http://localhost') as restarted:
            self.assertEqual(restarted.get('/api/v1/snapshot?include_deleted=true', headers=auth()).json(), original)
        self.assertEqual((self.settings.photos_dir / blob).read_bytes(), png())
        self.assertFalse(archive.restore_pending())

    def test_restore_excludes_concurrent_push_pull_and_upload(self):
        self.successful(self.push([change('locations', {'id':'home', 'name':'Home'}, 'home')]))
        saved = self.successful(self.client.post('/api/v1/admin/archive', headers=auth()))['name']
        installing = threading.Event()
        release = threading.Event()
        install_photos = archive._install_photos

        def pause_after_database_replace(staged):
            installing.set()
            if not release.wait(5):
                raise RuntimeError('Test did not release restore')
            install_photos(staged)

        with patch.object(archive, '_install_photos', pause_after_database_replace), ThreadPoolExecutor(4) as pool:
            restore = pool.submit(self.client.post, f'/api/v1/admin/restore-archive/{saved}', headers=auth())
            try:
                self.assertTrue(installing.wait(5))
                pending = [
                    pool.submit(self.push, [change('locations', {'id':'new', 'name':'Waiting'}, 'waiting')]),
                    pool.submit(self.client.get, '/api/v1/sync/pull', headers=self.headers),
                    pool.submit(self.upload, png()),
                ]
                for request in pending:
                    with self.assertRaises(TimeoutError):
                        request.result(timeout=0.1)
            finally:
                release.set()
            self.successful(restore.result(timeout=5))
            self.assertEqual([request.result(timeout=5).status_code for request in pending], [409, 409, 409])
        self.assertEqual(self.snapshot()['rev'], 1)
        self.assertEqual(list(self.settings.photos_dir.iterdir()), [])


class DatabaseMigrationTests(unittest.TestCase):
    def test_v1_migrates_real_photos_and_preserves_monotonic_history(self):
        with sandbox() as settings:
            settings.photos_dir.mkdir(exist_ok=True)
            (settings.photos_dir / 'legacy.png').write_bytes(png())
            with closing(database.connect()) as db:
                for sql in (META_TABLE_SQL, SCHEMA_VERSION_SQL, CHANGES_TABLE_SQL, CLIENT_OPERATIONS_TABLE_SQL, CLIENT_CURSORS_TABLE_SQL):
                    db.execute(sql)
                for spec in TABLES:
                    columns = tuple('uri' if c=='blob_id' else c for c in spec.columns if c!='delete_batch_id' and not (spec.name=='zones' and c=='is_favorite'))
                    db.execute(create_table_sql(replace(spec, columns=columns)))
                db.execute("INSERT INTO locations(id,name,rev) VALUES('loc','Home',5)")
                db.execute("INSERT INTO zones(id,name,location_id,rev) VALUES('z','Zone','loc',6)")
                db.execute("INSERT INTO photos(id,entity_type,entity_id,uri,rev) VALUES('p','zone','z','photos/legacy.png',7)")
                db.execute("INSERT INTO sync_changes(rev,table_name,row_key) VALUES(7,'photos','p')")
            with TestClient(main.app, base_url='http://localhost') as client:
                pulled = client.get('/api/sync/pull?since=7', headers=auth()).json()
                self.assertEqual([c['table'] for c in pulled['changes']], ['locations','zones','photos'])
                self.assertEqual(pulled['changes'][1]['data']['is_favorite'], 0)
                self.assertEqual(client.get('/api/photos/p', headers=auth()).content, png())
            with closing(database.connect()) as db:
                self.assertEqual(db.execute("SELECT value FROM sync_meta WHERE key='schema_version'").fetchone()[0], '2')


class WireTests(unittest.TestCase):
    def test_chunked_json_multipart_and_interrupted_body_publish_nothing(self):
        with sandbox(max_body_mb=1) as settings, socket.socket() as listener:
            listener.bind(('127.0.0.1',0))
            listener.listen()
            port = listener.getsockname()[1]
            started = threading.Event()

            class Server(uvicorn.Server):
                async def startup(self, sockets=None):
                    await super().startup(sockets)
                    started.set()

            server = Server(uvicorn.Config(main.app, log_level='error', access_log=False))
            thread = threading.Thread(target=server.run, kwargs={'sockets':[listener]}, daemon=True)
            thread.start()
            try:
                self.assertTrue(started.wait(5))
                with httpx.Client(base_url=f'http://127.0.0.1:{port}', trust_env=False) as client:
                    headers = {**auth(), 'Content-Type':'application/json'}
                    push_url = '/api/v1/sync/push'
                    over = b'x' * (600 * 1024)
                    self.assertEqual(client.post(push_url, headers=headers, content=over * 2).status_code, 413)
                    self.assertEqual(client.post(push_url, headers=headers, content=iter([b'{"device_id":"wire",', over, over])).status_code, 413)
                    boundary = 'test-boundary'
                    header = f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="x.png"\r\nContent-Type: image/png\r\n\r\n'.encode()
                    headers = {**auth(), 'Content-Type':f'multipart/form-data; boundary={boundary}'}
                    self.assertEqual(client.post('/api/v1/photos', headers=headers, content=iter([header, over, over])).status_code, 413)
                    with socket.create_connection(('127.0.0.1',port)) as dropped:
                        raw = ('POST /api/v1/photos HTTP/1.1\r\nHost: localhost\r\nTransfer-Encoding: chunked\r\n' + ''.join(f'{k}: {v}\r\n' for k,v in headers.items()) + '\r\n').encode()
                        body = header + png()[:30]
                        dropped.sendall(raw + f'{len(body):x}\r\n'.encode() + body + b'\r\n')
                    self.assertEqual(client.get('/api/health').json()['rev'], 0)
                    self.assertEqual(list(settings.photos_dir.iterdir()), [])
                    valid = client.post('/api/v1/photos', headers=auth(), files={'file':('x.png',png(),'image/png')})
                    self.assertEqual(valid.status_code, 200, valid.text)
                    self.assertEqual(list(settings.photos_dir.iterdir()), [settings.photos_dir / valid.json()['id']])
            finally:
                server.should_exit = True
                thread.join(5)
                self.assertFalse(thread.is_alive())
