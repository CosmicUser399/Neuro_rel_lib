"""Снимок одной опубликованной редакции."""

from __future__ import annotations

from typing import Self

from pydantic import model_validator

from neuro_reliability.models.base import Instant
from neuro_reliability.models.base import NonEmptyStr
from neuro_reliability.models.base import SchemaVersion
from neuro_reliability.models.base import Sha256
from neuro_reliability.models.base import UndmModel


class SnapshotManifest(UndmModel):
    """Неизменяемый снимок одной опубликованной редакции.

    schema_version — SemVer логической модели. Номер 0.1.0
    в этой поставке — проектный placeholder. Контрольная
    сумма схемы сверяется при чтении пакета, а не здесь:
    пример словаря показывает формат SHA-256.
    """

    snapshot_id: NonEmptyStr
    version_id: NonEmptyStr
    schema_version: SchemaVersion
    schema_checksum: Sha256
    parsing_run_id: NonEmptyStr
    collection_checksums: dict[NonEmptyStr, Sha256]
    published_at: Instant
    chunking_version: NonEmptyStr | None = None
    parent_snapshot_id: NonEmptyStr | None = None

    @model_validator(mode="after")
    def _parent_is_other(self) -> Self:
        if self.parent_snapshot_id == self.snapshot_id:
            raise ValueError("снимок не ссылается на себя")
        return self
