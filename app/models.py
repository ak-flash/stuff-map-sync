"""Pydantic-модели API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

ChangeOp = Literal["upsert", "delete"]


class Change(BaseModel):
    """Одно изменение сущности от клиента."""

    operation_id: str | None = Field(default=None, max_length=128)
    base_revision: int | None = Field(default=None, ge=0)

    # ``data`` — полная строка в snake_case, как в схеме приложения.
    # Для delete достаточно ключевых колонок.

    table: str
    op: ChangeOp = "upsert"
    data: dict[str, Any] = Field(default_factory=dict)


class PushRequest(BaseModel):
    device_id: str = Field(min_length=1, max_length=128)
    changes: list[Change] = Field(default_factory=list)
    atomic: bool = False


class Conflict(BaseModel):
    operation_id: str | None
    table: str
    row_key: str
    expected_revision: int | None
    actual_revision: int
    data: dict[str, Any]
    deleted: bool
    reason: Literal['revision', 'dependency'] = 'revision'


class PushResponse(BaseModel):
    rev: int
    applied: int
    skipped: int
    accepted: dict[str, int] = Field(default_factory=dict)
    conflicts: list[Conflict] = Field(default_factory=list)


class TrashRow(BaseModel):
    """Ссылка на строку корзины: таблица и первичный ключ."""

    table: str
    id: str = Field(min_length=1, max_length=128)


class PurgeRequest(BaseModel):
    """Очистка корзины: либо выбранные строки, либо все сразу."""

    rows: list[TrashRow] = Field(default_factory=list)
    all: bool = False


class PurgeResponse(BaseModel):
    removed: int


class ChangedRow(BaseModel):
    table: str
    rev: int
    deleted: bool
    data: dict[str, Any]


class PullResponse(BaseModel):
    rev: int
    page_rev: int
    has_more: bool
    changes: list[ChangedRow]
    acknowledged_rev: int


class CursorRequest(BaseModel):
    device_id: str = Field(min_length=1, max_length=128)
    revision: int = Field(ge=0)


class CursorResponse(BaseModel):
    device_id: str
    acknowledged_rev: int


class HealthResponse(BaseModel):
    status: str
    rev: int
    database_id: str
    generation: str
    protocol_version: int = 1
    max_push_operations: int


class PhotoUploadResponse(BaseModel):
    id: str
    name: str
    size: int
    sha256: str
