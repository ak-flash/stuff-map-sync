# StuffMap Sync Service

Сервер синхронизации для приложения **StuffMap / КартаВещей** — визуального
учёта вещей в местах хранения. Приложение работает офлайн и хранит данные на
телефоне; этот сервис нужен, чтобы обмениваться ими между устройствами и
делать резервные копии в доверенной домашней сети — без облака, регистрации
и внешних сервисов.

Внутри — один контейнер: HTTP API (FastAPI), встроенный веб-редактор, SQLite
и фотографии. Доступ по общему токену, данные лежат в Docker-томах и остаются
у вас.

- Обмен запускается вручную: приложение отправляет только изменения и не
  требует постоянной связи.
- Быстрый старт: готовый образ `ak33flash/stuff-map-sync` из Docker Hub.
- Для домашней сети: порт не стоит публиковать в интернет.

## Скриншоты

Встроенный веб-редактор — инвентарь, метки, поиск и резервные копии:

| Инвентарь | Метки |
|---|---|
| ![Инвентарь](docs/screenshots/inventory.png) | ![Метки](docs/screenshots/tags.png) |

| Поиск | Резервные копии |
|---|---|
| ![Поиск](docs/screenshots/search.png) | ![Резервные копии](docs/screenshots/backups.png) |

## О приложении

**StuffMap / КартаВещей** — учёт вещей по местам хранения: кладовка, гараж,
шкаф, склад, дача, офис. Фото пространства → зоны → контейнеры → вещи: нужная
вещь находится за пару касаний.

Скачать приложение: <https://www.rustore.ru/catalog/app/com.stuffmap.app> (RuStore)


## Запуск

### Готовый образ из Docker Hub

Публичный образ: [`ak33flash/stuff-map-sync`](https://hub.docker.com/r/ak33flash/stuff-map-sync)
(`linux/amd64`), теги `latest` и версии (например, `1.0.0`). Ничего собирать не
нужно.

```bash
TOKEN=$(openssl rand -hex 32)
echo "$TOKEN"   # сохраните: этот же токен вводится в приложении

docker run -d --name stuffmap-sync \
  --restart unless-stopped \
  --stop-timeout 120 \
  -p 8090:8090 \
  -e STUFFMAP_SYNC_TOKEN="$TOKEN" \
  -e STUFFMAP_SYNC_ALLOWED_HOSTS="localhost,127.0.0.1,192.168.1.10" \
  -v stuffmap-sync-data:/data \
  -v stuffmap-sync-photos:/photos \
  ak33flash/stuff-map-sync:1.0.0

docker ps --filter name=stuffmap-sync
curl -fsS http://192.168.1.10:8090/api/v1/health
```

Замените `192.168.1.10` на LAN-адрес Docker-хоста, а `1.0.0` — на нужный тег.
Данные лежат в именованных томах `stuffmap-sync-data` и `stuffmap-sync-photos`,
они переживают пересоздание контейнера.

В Dokploy и подобных PaaS выберите источник **Docker Image**
`ak33flash/stuff-map-sync:1.0.0`, порт `8090`, тома на `/data` и `/photos` и
переменную `STUFFMAP_SYNC_TOKEN`. Healthcheck уже встроен в образ.

Образ собран только под `amd64`. Для ARM-хоста (Raspberry Pi, ARM-VPS)
соберите свой:

```bash
docker buildx build --platform linux/arm64 \
  -t <ваш-аккаунт>/stuff-map-sync:1.0.0 --push .
```

### Сборка из исходников

```bash
cp .env.example .env
openssl rand -hex 32
```

Запишите сгенерированный токен и фактический LAN-адрес Docker-хоста в `.env`:

```env
STUFFMAP_SYNC_TOKEN=длинный-случайный-секрет
STUFFMAP_SYNC_ALLOWED_HOSTS=localhost,127.0.0.1,192.168.1.10
# Необязательно: ограничить публикацию порта одним интерфейсом хоста.
# STUFFMAP_SYNC_BIND_IP=192.168.1.10
# STUFFMAP_SYNC_PORT=8090
```

```bash
docker compose up -d --build
docker compose ps
curl -fsS http://192.168.1.10:8090/api/v1/health
```

Откройте тот же адрес без `/api/v1/health` в браузере и введите токен. На
телефоне: **Настройки → Синхронизация в локальной сети → Подключиться →
Синхронизировать**. Первый обмен предлагает локальные записи серверу, затем
отправляются только правки. Если IP хоста изменился, обновите список Host и
адрес на телефоне: прежний курсор сохраняется, если база та же.

Оставьте `127.0.0.1` в списке Host для внутренней проверки контейнера. Для
встроенного редактора `STUFFMAP_SYNC_CORS_ORIGINS` не нужен. Если браузерный
клиент находится на другом origin, перечислите точные origin со схемой и портом.
Обычный HTTP не шифрует ни данные, ни токен: не публикуйте порт в интернет и не
используйте сервис в недоверенной сети. Держите `.env` и `data/` вне Git.

## Хранение и обновление

| На хосте | В контейнере | Содержимое |
|---|---|---|
| `./data` | `/data` | `stuffmap-sync.db`, журнал и `backups/` |
| `./data/photos` | `/photos` | Файлы фото; путь на хосте сохранён при переходе с v1 |

Один экземпляр сервиса и один Uvicorn worker на эту пару томов. Перед
обновлением скачайте полный ZIP и сохраните его вне `./data`. Затем на новой
версии запустите `docker compose up -d --build` и дождитесь healthcheck. Схема
сервера мигрирует с v1 на v2 при старте. Доступные старые файлы фото переносятся
в хранилище по хешу; локальный URI телефона не поможет, если файла на сервере
нет. Для обмена v1 по новому контракту обновите мобильное приложение до сборки
с миграцией v35 SQLite.

## Резервная копия и восстановление

1. В веб-редакторе откройте **Резервные копии → Скачать полный ZIP**. Архив
   содержит согласованную копию SQLite и фото, включая файлы, нужные для повтора
   истории. Отдельная `.db`-копия не переносит фото.
2. Для переноса откройте тот же раздел на новом сервере, выберите ZIP и нажмите
   **Восстановить ZIP**. Поддерживаются серверные ZIP и ZIP из актуального
   мобильного экспорта (`data.json`, `manifest.json`, фото). Импорт **заменяет**
   данные сервера, а не объединяет две базы.
3. До замены сервер создаёт rollback ZIP; имя возвращается в `rollback`.
   Операция исключает параллельный доступ API к базе и фото. Если процесс
   завершится посередине, при старте сервер вернёт старую пару SQLite/фото.
4. После восстановления телефон остановит обмен до явного переподключения.
   Сначала сохраните локальный ZIP телефона. **Переподключиться** не заменяет
   его базу серверным ZIP: локальные строки предлагаются заново, различия с тем
   же ключом требуют выбора версии. Если нужно только просмотреть восстановленную
   базу, не переподключайте телефон со старой копией: используйте браузер.

Автоматически хранятся последние 10 копий каждого типа (`.zip`, `.db`).
Для ручного экспорта или импорта через API задайте `BASE` и возьмите токен из `.env`:

```bash
BASE=http://192.168.1.10:8090
curl -fsS -X POST -H "Authorization: Bearer $STUFFMAP_SYNC_TOKEN" \
  "$BASE/api/v1/admin/export" -o stuffmap-backup.zip
curl -fsS -F 'file=@stuffmap-backup.zip' -H "Authorization: Bearer $STUFFMAP_SYNC_TOKEN" \
  "$BASE/api/v1/admin/import"
```

Лимиты сервера по умолчанию (МиБ для размера тела/файла):

```env
STUFFMAP_SYNC_MAX_UPLOAD_MB=40
STUFFMAP_SYNC_MAX_BODY_MB=50
STUFFMAP_SYNC_MAX_ARCHIVE_UPLOAD_MB=1024
STUFFMAP_SYNC_MAX_PUSH_OPERATIONS=2000
STUFFMAP_SYNC_PULL_PAGE_SIZE=1000
```

## API v1

Все маршруты `/api/v1/...` доступны также по прежнему префиксу `/api/...`.
Кроме health, требуется `Authorization: Bearer <token>`. Для нового клиента
`GET /health` возвращает `rev`, `database_id`, `generation`, `protocol_version`
и `max_push_operations`. Передавайте `X-StuffMap-Protocol: 1`,
`X-StuffMap-Database: <database_id>` и `X-StuffMap-Generation: <generation>` в
push, pull, cursor и запросах фото. На восстановление или замену базы сервер
отвечает `409`; не сбрасывайте курсор и не перепривязывайте устройство автоматически.

```text
GET  /api/v1/health
POST /api/v1/sync/push
GET  /api/v1/sync/pull?since=0&limit=1000
POST /api/v1/sync/cursor
GET  /api/v1/snapshot?include_deleted=false
POST /api/v1/photos                        multipart file
GET  /api/v1/photos/{blob_id_or_photo_uuid}
POST /api/v1/admin/photos/prune
GET  /api/v1/admin/backups
POST /api/v1/admin/backup                  создать .db
POST /api/v1/admin/validate-backup/{name}
POST /api/v1/admin/restore/{name}           восстановить .db, используя существующие фото
POST /api/v1/admin/archive                 создать ZIP на сервере
POST /api/v1/admin/validate-archive/{name}
POST /api/v1/admin/restore-archive/{name}
POST /api/v1/admin/export                  создать и скачать ZIP
POST /api/v1/admin/import                  восстановить ZIP из multipart file
```

### Push и частичный конфликт

```json
{
  "device_id": "phone-1",
  "changes": [
    {"operation_id":"add-garage", "base_revision":0, "table":"locations", "op":"upsert", "data":{"id":"garage","name":"Гараж"}},
    {"operation_id":"delete-home", "base_revision":10, "table":"locations", "op":"delete", "data":{"id":"home"}}
  ]
}
```

Если `home` уже изменён на сервере в ревизии 12, сервер возвращает `200`:

```json
{
  "rev": 13,
  "applied": 1,
  "skipped": 0,
  "accepted": {"add-garage": 13},
  "conflicts": [{
    "operation_id":"delete-home", "table":"locations", "row_key":"home",
    "expected_revision":10, "actual_revision":12, "deleted":false, "reason":"revision",
    "data":{"id":"home","name":"Дом","description":null,"sort_order":0,"created_at":1795651200,"updated_at":1795654800,"deleted_at":null,"delete_batch_id":null}
  }]
}
```

Удаляйте из клиентского журнала только операции из `accepted`. Повтор той же
операции с тем же `device_id`, ID и содержимым возвращает прежнюю квитанцию,
даже если запись позже изменилась. `base_revision: 0` означает ещё неизвестную
серверную запись. Для `atomic: true` при конфликте весь батч откатывается и
`accepted` пуст. `row_key` строится из колонок ключа в порядке `item_id|tag_id`,
`item_id|custom_field_id` или `item_a_id|item_b_id`; символ `|` внутри компонента
запрещён. У остальных таблиц ключ — `id`.

### Pull и подтверждение

Пример для `GET /sync/pull?since=11&limit=1` с `X-StuffMap-Device: phone-1`:

```json
{
  "rev": 13,
  "page_rev": 12,
  "has_more": true,
  "acknowledged_rev": 11,
  "changes": [{"table":"locations","rev":12,"deleted":false,"data":{"id":"home","name":"Дом","description":null,"sort_order":0,"created_at":1795651200,"updated_at":1795654800,"deleted_at":null,"delete_batch_id":null}}]
}
```

`rev` — общая ревизия базы; `page_rev` — курсор **применённой страницы**.
Сохраните его в одной транзакции SQLite с данными, затем отправьте
`POST /sync/cursor` с `{"device_id":"phone-1","revision":12}`. При `has_more`
следующее значение `since` — `12`, а не `13`. Серверные события неизменяемы;
`acknowledged_rev` отражает последний ACK, но не смещает `since`.

### Фото и ошибки

Сначала загрузите multipart-поле `file`. `id` ответа — `blob_id` формата
`<sha256>.<ext>`, а не UUID записи фото. Повтор передачи тех же байтов вернёт
тот же `blob_id`. Запишите его в `photos` через push, затем отправьте `regions`
с UUID записи фото и нормализованными координатами. `/admin/photos/prune`
удаляет только оставшиеся без ссылки файлы старше суток, не файлы из истории.

Пример ошибки `409`: `{"detail":"База сервера сменилась или восстановлена"}`.
Другие статусы: `400` — Host или данные не прошли проверку, `401` — токен,
`403` — Origin, `413` — превышен лимит, `415` — неверный файл фото, `422` —
формат запроса или архива, `426` — версия протокола, `429` — лимит запросов.
