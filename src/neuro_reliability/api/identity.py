"""Пользователи dev-режима из конфигурации."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Self

import yaml
from pydantic import Field
from pydantic import model_validator

from neuro_reliability.api.errors import ApiError
from neuro_reliability.models.base import NonEmptyStr
from neuro_reliability.models.base import StrictModel
from neuro_reliability.models.base import _ensure_unique


class DevUser(StrictModel):
    """Один пользователь конфигурации v3."""

    user_id: NonEmptyStr
    display_name: NonEmptyStr


class DevIdentityFile(StrictModel):
    """Список пользователей dev-режима."""

    users: list[DevUser] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique(self) -> Self:
        _ensure_unique(
            [item.user_id for item in self.users],
            "users",
        )
        return self


class IdentityDirectory:
    """Каталог пользователей. Неизвестный не отличается от пустого."""

    def __init__(self, users: Mapping[str, str]) -> None:
        if not users:
            raise ValueError("нужен хотя бы один пользователь")
        self._users = dict(users)

    def require(self, user_id: str | None) -> str:
        """Вернуть user_id либо 401."""
        if user_id is None or user_id not in self._users:
            raise ApiError(
                401,
                "unauthenticated",
                "Пользователь не опознан",
                retryable=False,
            )
        return user_id

    def user_ids(self) -> tuple[str, ...]:
        """Идентификаторы в порядке конфигурации."""
        return tuple(self._users)


def default_identity_path() -> Path:
    """Путь config/identity/v3-dev.yaml от корня репозитория."""
    here = Path(__file__).resolve()
    for parent in here.parents:
        candidate = parent / "config" / "identity" / "v3-dev.yaml"
        if candidate.is_file():
            return candidate
    return Path("config/identity/v3-dev.yaml")


def load_dev_identity(path: Path) -> IdentityDirectory:
    """Прочитать пользователей dev-режима."""
    if not path.is_file():
        raise FileNotFoundError(f"нет файла идентификации: {path}")
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    parsed = DevIdentityFile.model_validate(raw)
    users = {
        item.user_id: item.display_name for item in parsed.users
    }
    return IdentityDirectory(users)
