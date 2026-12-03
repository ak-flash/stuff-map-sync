"""Конфигурация sync-сервиса.

Все настройки читаются из окружения с префиксом STUFFMAP_SYNC_.
"""

from __future__ import annotations

import hashlib
import hmac
import os
from dataclasses import dataclass, field
from pathlib import Path

SERVICE_VERSION = "1.0.0"


def _env(name: str, default: str = "") -> str:
    return os.environ.get(f"STUFFMAP_SYNC_{name}", default).strip()


def _env_int(name: str, default: int) -> int:
    raw = _env(name)
    if not raw:
        return default
    try:
        value = int(raw)
        if value < 1:
            raise ValueError()
        return value
    except ValueError as error:  # pragma: no cover - конфиг-ошибка
        raise RuntimeError(f"STUFFMAP_SYNC_{name} должен быть числом") from error


@dataclass(frozen=True)
class Settings:
    token: str
    data_dir: Path
    cors_origins: list[str] = field(default_factory=list)
    max_upload_mb: int = 40
    # Лимит на количество записей в одном push-батче.
    max_push_operations: int = 2000
    # Лимит на количество записей в одном ответе pull.
    pull_page_size: int = 1000
    max_body_mb: int = 50
    max_archive_upload_mb: int = 1024
    write_rate_limit: int = 60
    read_rate_limit: int = 300
    allowed_hosts: list[str] = field(default_factory=lambda: ["localhost", "127.0.0.1", "[::1]"])
    photo_volume: Path | None = None

    @property
    def database_path(self) -> Path:
        return self.data_dir / "stuffmap-sync.db"

    @property
    def photos_dir(self) -> Path:
        return self.photo_volume or self.data_dir / "photos"


def load_settings() -> Settings:
    token = _env("TOKEN")
    if len(token) < 16 or token == "change-me-to-a-long-random-string":
        raise RuntimeError(
            "STUFFMAP_SYNC_TOKEN не задан или короче 16 символов. "
            "Задайте длинный случайный секрет (например: openssl rand -hex 32)."
        )
    data_dir = Path(_env("DATA_DIR", "./data")).resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    origins_raw = _env("CORS_ORIGINS")
    origins = [part.strip() for part in origins_raw.split(",") if part.strip()]
    return Settings(
        token=token,
        data_dir=data_dir,
        cors_origins=[origin for origin in origins if origin != "*"],
        max_upload_mb=_env_int("MAX_UPLOAD_MB", 40),
        max_push_operations=_env_int("MAX_PUSH_OPERATIONS", 2000),
        pull_page_size=_env_int("PULL_PAGE_SIZE", 1000),
        max_body_mb=_env_int("MAX_BODY_MB", 50),
        max_archive_upload_mb=_env_int("MAX_ARCHIVE_UPLOAD_MB", 1024),
        write_rate_limit=_env_int("WRITE_RATE_LIMIT", 60),
        read_rate_limit=_env_int("READ_RATE_LIMIT", 300),
        allowed_hosts=[part.strip().lower() for part in _env("ALLOWED_HOSTS").split(",") if part.strip()] or ["localhost", "127.0.0.1", "[::1]"],
        photo_volume=Path(_env("PHOTOS_DIR")).resolve() if _env("PHOTOS_DIR") else None,
    )


settings = load_settings()


def token_matches(authorization):
    scheme, _, token = (authorization or '').partition(' ')
    return scheme.lower() == 'bearer' and hmac.compare_digest(
        hashlib.sha256(token.strip().encode()).digest(), hashlib.sha256(settings.token.encode()).digest(),
    )
