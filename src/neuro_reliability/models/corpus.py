"""Набор опубликованных снимков редакций.

Запись не входит в JSON Schema пакета редакции:
её проверяет отдельный тест схемы.
"""

from __future__ import annotations

from typing import Self

from pydantic import Field
from pydantic import model_validator

from neuro_reliability.models.base import Instant
from neuro_reliability.models.base import NonEmptyStr
from neuro_reliability.models.base import UndmModel


class CorpusSnapshot(UndmModel):
    """Набор снимков, с которым работает один запрос.

    generation_id есть только у готового поколения
    индекса. Состояние building в набор не входит.
    """

    corpus_snapshot_id: NonEmptyStr
    snapshot_ids: list[NonEmptyStr] = Field(min_length=1)
    published_at: Instant
    generation_id: NonEmptyStr | None = None
    parent_corpus_snapshot_id: NonEmptyStr | None = None

    @model_validator(mode="after")
    def _ids(self) -> Self:
        if len(set(self.snapshot_ids)) != len(self.snapshot_ids):
            raise ValueError("snapshot_ids содержит повтор")
        parent = self.parent_corpus_snapshot_id
        if parent is not None and parent == self.corpus_snapshot_id:
            raise ValueError("набор не ссылается на себя")
        return self
