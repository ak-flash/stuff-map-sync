"""Validate before parsing multipart/JSON or dispatching a mutation."""
from tempfile import SpooledTemporaryFile

import anyio
from starlette.datastructures import Headers
from starlette.responses import JSONResponse

from .archive import restore_pending
from .config import settings, token_matches


class RequestGuard:
    def __init__(self, app):
        self.app = app
        self.gate = anyio.Lock()

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope)

        async def reject(status, detail):
            await JSONResponse({'detail': detail}, status_code=status)(scope, receive, send)

        authority = headers.get('host', '').lower()
        host, sep, port = authority.rpartition(':')
        host = host if sep and port.isdecimal() else authority
        if host not in settings.allowed_hosts:
            return await reject(400, 'Недопустимый Host')
        origin = headers.get('origin')
        if origin and origin != f"{scope['scheme']}://{authority}" and origin not in settings.cors_origins:
            return await reject(403, 'Недопустимый Origin')
        length = headers.get('content-length')
        importing = scope['method'] == 'POST' and scope['path'] in {'/api/admin/import', '/api/v1/admin/import'}
        if importing and not token_matches(headers.get('authorization')):
            return await reject(401, 'Неверный токен доступа')
        limit = (settings.max_archive_upload_mb if importing else settings.max_body_mb) * 1024**2
        if length is not None and (len(length) > 20 or not length.isascii() or not length.isdecimal()):
            return await reject(400, 'Некорректный Content-Length')
        if length and int(length) > limit:
            return await reject(413, 'Запрос слишком большой')

        async def dispatch(reader):
            if not scope['path'].startswith('/api/'):
                return await self.app(scope, reader, send)
            # One worker per volume. Keep streaming responses inside the gate too:
            # restore, GC and snapshots must observe the same DB/files as a download.
            async with self.gate:
                if restore_pending():
                    return await reject(503, 'Восстановление не завершено; требуется перезапуск сервиса')
                await self.app(scope, reader, send)

        if scope['method'] not in {'POST', 'PUT', 'PATCH'}:
            return await dispatch(receive)
        with SpooledTemporaryFile(max_size=1024**2) as spool:
            while True:
                msg = await receive()
                if msg['type'] == 'http.disconnect':
                    return
                chunk = msg.get('body', b'')
                if spool.tell() + len(chunk) > limit:
                    return await reject(413, 'Запрос слишком большой')
                spool.write(chunk)
                if not msg.get('more_body'):
                    break
            size = spool.tell()
            spool.seek(0)
            async def replay():
                data = spool.read(65536)
                return {'type': 'http.request', 'body': data, 'more_body': spool.tell() < size}
            await dispatch(replay)
