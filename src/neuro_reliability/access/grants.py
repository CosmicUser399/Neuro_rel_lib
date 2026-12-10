"""Реестр допуска экземпляра.

Подтверждённая запись одна. Новая проверка отзывает
прежнюю. Выход извлечения без своей записи наследует
оригинал и может только сузить разрешения.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal
from typing import Self

from pydantic import Field
from pydantic import model_validator

from neuro_reliability.models.base import Instant
from neuro_reliability.models.base import NonEmptyStr
from neuro_reliability.models.base import UndmModel
from neuro_reliability.models.base import new_id
from neuro_reliability.models.schema_export import canonical_json

GrantStatus = Literal["confirmed", "unconfirmed", "revoked"]
_FLAGS = (
    "allow_storage",
    "allow_extraction",
    "send_to_provider",
    "allow_indexing",
    "show_fragment",
)


class AccessGrant(UndmModel):
    """Запись проверки допуска одного экземпляра."""

    grant_id: NonEmptyStr
    artifact_id: NonEmptyStr
    basis: NonEmptyStr
    allow_storage: bool
    allow_extraction: bool
    send_to_provider: bool
    allow_indexing: bool
    show_fragment: bool
    audience_keys: list[NonEmptyStr] = Field(min_length=1)
    status: GrantStatus
    reviewed_at: Instant

    @model_validator(mode="after")
    def _audience(self) -> Self:
        if len(set(self.audience_keys)) != len(self.audience_keys):
            raise ValueError("audience_keys содержит повтор")
        return self


class GrantRegistry:
    """Файл записей допуска корпуса."""

    def __init__(self, root: Path) -> None:
        self.path = root / "registry" / "grants.json"

    def load(self) -> list[AccessGrant]:
        if not self.path.is_file():
            return []
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        rows = payload.get("grants", [])
        if not isinstance(rows, list):
            raise ValueError("реестр допуска повреждён")
        return [AccessGrant.model_validate(item) for item in rows]

    def save(self, grants: list[AccessGrant]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        body = {
            "grants": [item.model_dump(mode="json") for item in grants],
        }
        self.path.write_bytes(canonical_json(body))

    def record(self, fields: dict[str, object]) -> AccessGrant:
        """Добавить проверку и отозвать прежнее подтверждение."""
        grants = self.load()
        artifact_id = str(fields["artifact_id"])
        status = str(fields["status"])
        if status == "confirmed":
            grants = [_revoke(item, artifact_id) for item in grants]
        grant = AccessGrant.model_validate(
            {"grant_id": new_id(), **fields}
        )
        grants.append(grant)
        self.save(grants)
        return grant

    def confirmed(self, artifact_id: str) -> AccessGrant | None:
        """Единственная действующая запись экземпляра."""
        found = [
            item
            for item in self.load()
            if item.artifact_id == artifact_id and item.status == "confirmed"
        ]
        if not found:
            return None
        return found[-1]


def narrow(parent: AccessGrant, child: AccessGrant) -> AccessGrant:
    """Сузить допуск потомка разрешениями оригинала."""
    audience = [
        key for key in child.audience_keys if key in parent.audience_keys
    ]
    if not audience:
        raise ValueError("круг пользователей пуст после сужения")
    payload = child.model_dump(mode="json")
    for name in _FLAGS:
        payload[name] = bool(getattr(parent, name) and getattr(child, name))
    payload["audience_keys"] = audience
    return AccessGrant.model_validate(payload)


def _revoke(grant: AccessGrant, artifact_id: str) -> AccessGrant:
    if grant.artifact_id != artifact_id or grant.status != "confirmed":
        return grant
    payload = grant.model_dump(mode="json")
    payload["status"] = "revoked"
    return AccessGrant.model_validate(payload)
