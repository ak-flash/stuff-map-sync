"""The legacy and versioned HTTP routes share the same handlers."""
import logging
import shutil
import sqlite3
import tempfile
import zipfile
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, Depends, FastAPI, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from . import sync_store
from .archive import recover_interrupted_restore, create_archive, restore_archive, validate_archive
from .backup import create_backup, list_backups, prune_backups, restore_backup, validate_backup
from .config import SERVICE_VERSION, settings, token_matches
from .database import init_database, transaction
from .http_guard import RequestGuard
from .models import HealthResponse, PhotoUploadResponse, PullResponse, CursorRequest, CursorResponse, PurgeRequest, PurgeResponse, PushRequest, PushResponse
from .photos import BLOB, PhotoError, collect_unused, store_image
from .rate_limit import read_limiter, request_key, write_limiter


STATIC_DIR = Path(__file__).parent / 'static'
DIST = STATIC_DIR / 'dist'
logger = logging.getLogger('stuffmap.sync')


@asynccontextmanager
async def lifespan(_app):
    recover_interrupted_restore()
    init_database()
    yield  # Uvicorn drains active requests before finishing the lifespan.


app = FastAPI(title='StuffMap Sync', version='1.0.0', openapi_url=None, lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=['GET', 'POST'],
                   allow_headers=['Authorization','Content-Type','X-StuffMap-Device','X-StuffMap-Protocol','X-StuffMap-Database','X-StuffMap-Generation'])
app.add_middleware(RequestGuard)
api = APIRouter()


@app.exception_handler(RequestValidationError)
async def invalid_request(_request, _error):
    return JSONResponse({'detail': 'Некорректный формат запроса'}, status_code=422)


def require_token(request: Request, authorization: str | None = Header(default=None)):
    read_limiter.check(request_key(request))
    if not token_matches(authorization):
        raise HTTPException(401, 'Неверный токен доступа')


def client_identity(request: Request, db):
    protocol = request.headers.get('X-StuffMap-Protocol')
    if protocol is None: return False  # old /api clients retain their contract
    if protocol != '1': raise HTTPException(426, 'Несовместимая версия клиента синхронизации')
    live = sync_store.identity(db)
    if request.headers.get('X-StuffMap-Database') != live['database_id'] or request.headers.get('X-StuffMap-Generation') != live['generation']:
        raise HTTPException(409, 'База сервера сменилась или восстановлена')
    return True


def _file(name):
    directory = (settings.data_dir / 'backups').resolve()
    path = (directory / name).resolve()
    if path.parent != directory or not path.is_file() or path.name != name:
        raise HTTPException(404, 'Копия не найдена')
    return path


def _restore(action, file):
    try:
        rollback = action(file)
        return {'restored':file.name, 'rollback':rollback.name}
    except (OSError, sqlite3.Error, ValueError, zipfile.BadZipFile) as error:
        logger.warning('Archive restore failed (%s)', type(error).__name__)
        raise HTTPException(422, 'Не удалось восстановить архив: проверьте его формат и содержимое') from error


@api.get('/health', response_model=HealthResponse)
def health():
    with transaction() as db:
        return HealthResponse(status='ok', rev=sync_store.current_revision(db), max_push_operations=settings.max_push_operations, **sync_store.identity(db))


@api.post('/sync/push', response_model=PushResponse, dependencies=[Depends(require_token)])
def push(request: Request, batch: PushRequest):
    write_limiter.check(request_key(request))
    if len(batch.changes) > settings.max_push_operations:
        raise HTTPException(413, 'Слишком много изменений в батче')
    ids = [change.operation_id for change in batch.changes if change.operation_id]
    if len(ids) != len(set(ids)):
        raise HTTPException(422, 'В батче повторяется operation_id')
    try:
        with transaction() as db:
            if client_identity(request, db) and any(c.base_revision is None or not c.operation_id for c in batch.changes):
                raise HTTPException(422, 'Для записи нужны operation_id и base_revision')
            if batch.atomic:
                db.execute('SAVEPOINT push_group')
            rev, applied, skipped, conflicts, accepted = sync_store.apply_changes(db, batch.changes, batch.device_id)
            if batch.atomic:
                if conflicts:
                    db.execute('ROLLBACK TO push_group')
                    rev, applied, skipped, accepted = sync_store.current_revision(db), 0, 0, {}
                db.execute('RELEASE push_group')
    except (ValueError, sqlite3.IntegrityError) as error:
        detail = str(error) if isinstance(error, ValueError) else 'Нарушены ограничения записи'
        raise HTTPException(400, detail) from error
    return PushResponse(rev=rev, applied=applied, skipped=skipped, conflicts=conflicts, accepted=accepted)


@api.get('/sync/pull', response_model=PullResponse, dependencies=[Depends(require_token)])
def pull(request: Request, since: int = Query(0, ge=0), limit: int = Query(1000, ge=1, le=5000)):
    with transaction() as db:
        client_identity(request, db)
        try:
            rev, more, rows, ack = sync_store.pull_changes(db, since, limit, request.headers.get('X-StuffMap-Device'))
        except sync_store.SyncError as error:
            raise HTTPException(409, str(error)) from error
    return PullResponse(rev=rev, page_rev=rows[-1].rev if rows else rev, has_more=more, changes=rows, acknowledged_rev=ack)


@api.post('/sync/cursor', response_model=CursorResponse, dependencies=[Depends(require_token)])
def cursor(request: Request, body: CursorRequest):
    with transaction() as db:
        client_identity(request, db)
        try:
            rev = sync_store.acknowledge_cursor(db, body.device_id, body.revision)
        except sync_store.SyncError as error:
            raise HTTPException(409, str(error)) from error
    return CursorResponse(device_id=body.device_id, acknowledged_rev=rev)


@api.post('/trash/purge', response_model=PurgeResponse, dependencies=[Depends(require_token)])
def purge_trash(request: Request, body: PurgeRequest):
    write_limiter.check(request_key(request))
    try:
        with transaction() as db:
            client_identity(request, db)
            return PurgeResponse(**sync_store.purge_trash(db, body.rows, body.all))
    except ValueError as error:
        raise HTTPException(400, str(error)) from error


@api.get('/snapshot', dependencies=[Depends(require_token)])
def snapshot(include_deleted: bool = False):
    return sync_store.snapshot(include_deleted)


@api.get('/search', dependencies=[Depends(require_token)])
def search(q: str = Query('', max_length=200), limit: int = Query(50, ge=1, le=200)):
    return sync_store.search(q, limit)


@api.post('/photos', response_model=PhotoUploadResponse, dependencies=[Depends(require_token)])
def upload_photo(request: Request, file: UploadFile = File(...)):
    write_limiter.check(request_key(request))
    with transaction() as db:
        client_identity(request, db)
    try:
        return store_image(file.file, file.filename or '', file.content_type)
    except PhotoError as error:
        raise HTTPException(error.status, str(error)) from error


@api.get('/photos/{photo_id}', dependencies=[Depends(require_token)])
def get_photo(request: Request, photo_id: str):
    with transaction() as db:
        client_identity(request, db)
        if not BLOB.fullmatch(photo_id):
            row = db.execute('SELECT blob_id FROM photos WHERE id=? AND deleted_at IS NULL', (photo_id,)).fetchone()
            photo_id = row[0] if row else None
    if not photo_id or not BLOB.fullmatch(photo_id) or not (settings.photos_dir / photo_id).is_file():
        raise HTTPException(404, 'Фото не найдено')
    return FileResponse(settings.photos_dir / photo_id, headers={'Cache-Control':'private, no-cache', 'X-Content-Type-Options':'nosniff'})


@api.post('/admin/photos/prune', dependencies=[Depends(require_token)])
def prune_photos():
    with transaction() as db:
        return {'removed':collect_unused(db)}


@api.post('/admin/backup', dependencies=[Depends(require_token)])
def backup_database():
    path = create_backup()
    prune_backups()
    return {'name':path.name, 'path':str(path.relative_to(settings.data_dir))}


@api.post('/admin/archive', dependencies=[Depends(require_token)])
def archive_database():
    path = create_archive()
    prune_backups(suffix='.zip')
    return {'name':path.name, 'path':str(path.relative_to(settings.data_dir))}


@api.post('/admin/export', dependencies=[Depends(require_token)])
def export_archive():
    path = create_archive()
    prune_backups(suffix='.zip')
    return FileResponse(path, filename=path.name, media_type='application/zip')


@api.post('/admin/import', dependencies=[Depends(require_token)])
def import_archive(file: UploadFile = File(...)):
    with tempfile.TemporaryDirectory(dir=settings.data_dir) as root:
        path = Path(root) / 'import.zip'
        with path.open('wb') as dest:
            shutil.copyfileobj(file.file, dest)
        response = _restore(lambda archive: restore_archive(archive, allow_mobile=True), path)
        prune_backups(suffix='.zip')
        return response


@api.get('/admin/backups', dependencies=[Depends(require_token)])
def backups():
    return {'backups':[p.name for p in list_backups()], 'archives':[p.name for p in list_backups('.zip')]}


@api.post('/admin/restore-archive/{name}', dependencies=[Depends(require_token)])
def restore_archive_endpoint(name: str):
    response = _restore(restore_archive, _file(name))
    prune_backups(suffix='.zip')
    return response


@api.post('/admin/restore/{name}', dependencies=[Depends(require_token)])
def restore_db_endpoint(name: str):
    response = _restore(restore_backup, _file(name))
    prune_backups(suffix='.zip')
    return response


def _validate(action, name):
    try:
        action(_file(name))
    except (OSError, sqlite3.Error, ValueError, zipfile.BadZipFile) as error:
        raise HTTPException(422, 'Резервная копия не прошла проверку') from error
    return {'name':name, 'status':'ok'}


@api.post('/admin/validate-backup/{name}', dependencies=[Depends(require_token)])
def validate_db_endpoint(name: str):
    return _validate(validate_backup, name)


@api.post('/admin/validate-archive/{name}', dependencies=[Depends(require_token)])
def validate_archive_endpoint(name: str):
    return _validate(validate_archive, name)


app.include_router(api, prefix='/api/v1')
app.include_router(api, prefix='/api')


@app.get('/')
def index():
    page = DIST / 'index.html'
    if not page.is_file():
        return PlainTextResponse('Build the web editor with npm ci && npm run build in web/.', status_code=503)
    return FileResponse(page, headers={'Cache-Control':'no-cache','Referrer-Policy':'no-referrer'})


if DIST.is_dir():
    app.mount('/static/dist', StaticFiles(directory=DIST), name='static')
