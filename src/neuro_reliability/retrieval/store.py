"""Хранилище векторов: память для проверок и общий контракт."""

from __future__ import annotations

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
