"""Хранилище векторов: память для проверок и общий контракт."""

from __future__ import annotations

import math
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from neuro_reliability.retrieval.constants import SPARSE_VECTOR_NAME


class VectorStoreError(Exception):
    """Сбой проекции. Текст чанка в сообщение не входит."""


@dataclass(frozen=True, slots=True)
class Point:
    """Одна точка поколения. Вектор только dense."""

    point_id: str
    vector: tuple[float, ...]
    payload: Mapping[str, object]


@dataclass(frozen=True, slots=True)
class ScoredPoint:
    """Точка, найденная поиском. Больший score ближе."""

    point_id: str
    score: float
    payload: Mapping[str, object]


@dataclass(frozen=True, slots=True)
class SearchFilter:
    """Ограничение dense-поиска. Пустой набор ничего не пропускает.

    None означает, что поле не ограничивает выборку.
    """

    document_ids: frozenset[str] | None = None
    version_ids: frozenset[str] | None = None
    snapshot_ids: frozenset[str] | None = None
    access_tag: str = ""

    def matches(self, payload: Mapping[str, object]) -> bool:
        """Подходит ли полезная нагрузка точки под фильтр."""
        if not _allowed(payload.get("document_id"), self.document_ids):
            return False
        if not _allowed(payload.get("version_id"), self.version_ids):
            return False
        if not _allowed(payload.get("snapshot_id"), self.snapshot_ids):
            return False
        if not self.access_tag:
            return True
        tags = payload.get("access_tags")
        if not isinstance(tags, list):
            return False
        return self.access_tag in tags


def cosine_similarity(
    left: Sequence[float],
    right: Sequence[float],
) -> float:
    """Косинус. Нулевая норма даёт 0."""
    if len(left) != len(right) or not left:
        return 0.0
    dot = 0.0
    left_norm = 0.0
    right_norm = 0.0
    for first, second in zip(left, right, strict=True):
        dot += first * second
        left_norm += first * first
        right_norm += second * second
    if left_norm == 0.0 or right_norm == 0.0:
        return 0.0
    return dot / math.sqrt(left_norm * right_norm)


def _allowed(value: object, choices: frozenset[str] | None) -> bool:
    if choices is None:
        return True
    return isinstance(value, str) and value in choices


@dataclass(slots=True)
class CollectionInfo:
    """Схема коллекции. Sparse-имя зарезервировано и пусто."""

    size: int
    distance: str
    sparse_name: str
    points: dict[str, Point]


class VectorStore(Protocol):
    """Коллекция на поколение и алиас читателя."""

    def create_collection(
        self,
        name: str,
        *,
        size: int,
        distance: str,
    ) -> None:
        """Создать пустую коллекцию поколения."""

    def upsert(self, name: str, points: Sequence[Point]) -> None:
        """Записать точки. Повторный id заменяет точку."""

    def switch_alias(self, alias: str, collection: str) -> None:
        """Атомарно направить алиас на коллекцию."""

    def alias_target(self, alias: str) -> str | None:
        """Коллекция алиаса или пусто, если алиаса нет."""

    def delete_collection(self, name: str) -> None:
        """Удалить коллекцию поколения."""

    def search(
        self,
        name: str,
        vector: Sequence[float],
        *,
        limit: int,
        query_filter: SearchFilter,
    ) -> Sequence[ScoredPoint]:
        """Ближайшие точки коллекции. Ранг задаёт вызывающий код."""


class MemoryVectorStore:
    """Память процесса. Повторяет правила алиаса и схемы."""

    def __init__(self) -> None:
        self._collections: dict[str, CollectionInfo] = {}
        self._aliases: dict[str, str] = {}

    def create_collection(
        self,
        name: str,
        *,
        size: int,
        distance: str,
    ) -> None:
        """Создать коллекцию с зарезервированным sparse-именем."""
        if name in self._collections:
            raise VectorStoreError("коллекция уже есть")
        self._collections[name] = CollectionInfo(
            size=size,
            distance=distance,
            sparse_name=SPARSE_VECTOR_NAME,
            points={},
        )

    def upsert(self, name: str, points: Sequence[Point]) -> None:
        """Записать точки в существующую коллекцию."""
        info = self._require(name)
        for point in points:
            if len(point.vector) != info.size:
                raise VectorStoreError("размерность вектора не совпала")
            info.points[point.point_id] = point

    def switch_alias(self, alias: str, collection: str) -> None:
        """Переключить алиас одним присваиванием."""
        self._require(collection)
        self._aliases[alias] = collection

    def alias_target(self, alias: str) -> str | None:
        """Текущая цель алиаса."""
        return self._aliases.get(alias)

    def search(
        self,
        name: str,
        vector: Sequence[float],
        *,
        limit: int,
        query_filter: SearchFilter,
    ) -> list[ScoredPoint]:
        """Косинус по точкам, прошедшим фильтр."""
        info = self._require(name)
        if len(tuple(vector)) != info.size:
            raise VectorStoreError("размерность вектора не совпала")
        if limit < 1:
            raise VectorStoreError("limit поиска положителен")
        scored: list[tuple[float, Point]] = []
        for point in info.points.values():
            if not query_filter.matches(point.payload):
                continue
            scored.append(
                (cosine_similarity(vector, point.vector), point)
            )
        scored.sort(key=lambda item: (-item[0], item[1].point_id))
        return [
            ScoredPoint(point.point_id, score, dict(point.payload))
            for score, point in scored[:limit]
        ]

    def delete_collection(self, name: str) -> None:
        """Удалить коллекцию и отвязать алиасы."""
        self._collections.pop(name, None)
        stale = [
            alias
            for alias, target in self._aliases.items()
            if target == name
        ]
        for alias in stale:
            self._aliases.pop(alias, None)

    def info(self, name: str) -> CollectionInfo:
        """Схема и точки коллекции."""
        return self._require(name)

    def _require(self, name: str) -> CollectionInfo:
        info = self._collections.get(name)
        if info is None:
            raise VectorStoreError("коллекция не создана")
        return info
