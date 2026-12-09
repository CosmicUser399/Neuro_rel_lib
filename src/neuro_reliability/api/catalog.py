"""Каталог документов, видимый пользователю."""

from __future__ import annotations

from typing import Protocol

from pydantic import Field

from neuro_reliability.models.base import Language
from neuro_reliability.models.base import NonEmptyStr
from neuro_reliability.models.base import StrictModel
from neuro_reliability.models.base import _ensure_unique
from neuro_reliability.models.block_a import DocumentType


class CatalogEdition(StrictModel):
    """Редакция в каталоге. Пустая метка значит «не установлена»."""

    version_id: NonEmptyStr
    edition_label: NonEmptyStr | None = None


class CatalogEntry(StrictModel):
    """Документ, у которого есть допущенная опубликованная редакция."""

    document_id: NonEmptyStr
    designation: NonEmptyStr
    title: NonEmptyStr
    document_type: DocumentType
    languages: list[Language] = Field(min_length=1)
    editions: list[CatalogEdition] = Field(min_length=1)
    restricted: bool
    show_fragment: bool


class Catalog(Protocol):
    """Каталог допуска для одного запроса экрана."""

    def corpus_snapshot_id(self) -> str:
        """Набор снимков, закрепляемый новым запросом."""

    def entries(self, user_id: str) -> list[CatalogEntry]:
        """Документы, которые пользователь может выбрать."""


class StaticCatalog:
    """Каталог в памяти. Чужой список пользователя может быть пуст."""

    def __init__(
        self,
        corpus_snapshot_id: str,
        *,
        entries: list[CatalogEntry] | None = None,
        by_user: dict[str, list[CatalogEntry]] | None = None,
    ) -> None:
        if corpus_snapshot_id == "":
            raise ValueError("пустая строка запрещена")
        self._corpus_snapshot_id = corpus_snapshot_id
        self._entries = [] if entries is None else list(entries)
        self._by_user = by_user
        _ensure_unique(
            [item.document_id for item in self._entries],
            "entries",
        )
        if by_user is None:
            return
        for user_id, items in by_user.items():
            _ensure_unique(
                [item.document_id for item in items],
                f"entries:{user_id}",
            )

    def corpus_snapshot_id(self) -> str:
        """Набор снимков каталога."""
        return self._corpus_snapshot_id

    def entries(self, user_id: str) -> list[CatalogEntry]:
        """Документы пользователя."""
        if self._by_user is None:
            return list(self._entries)
        return list(self._by_user.get(user_id, []))
