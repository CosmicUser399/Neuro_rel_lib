"""Клиент Qdrant REST. Sparse-вектор объявлен и не заполняется."""

from __future__ import annotations

from collections.abc import Mapping
from collections.abc import Sequence
from typing import Protocol
from urllib.parse import quote

from neuro_reliability.llm.transport import UrllibTransport
from neuro_reliability.retrieval.constants import DENSE_VECTOR_NAME
from neuro_reliability.retrieval.constants import SPARSE_VECTOR_NAME
from neuro_reliability.retrieval.store import MemoryVectorStore
from neuro_reliability.retrieval.store import Point
from neuro_reliability.retrieval.store import ScoredPoint
from neuro_reliability.retrieval.store import SearchFilter
from neuro_reliability.retrieval.store import VectorStore
from neuro_reliability.retrieval.store import VectorStoreError

_DISTANCES = {
    "cosine": "Cosine",
    "dot": "Dot",
    "euclidean": "Euclid",
}


class QdrantTransport(Protocol):
    """JSON-вызов Qdrant."""

    def request_json(
        self,
        method: str,
        url: str,
        body: Mapping[str, object] | None,
        headers: Mapping[str, str],
    ) -> Mapping[str, object]:
        """Выполнить запрос."""


def qdrant_distance(metric: str) -> str:
    """Имя метрики Qdrant."""
    found = _DISTANCES.get(metric)
    if found is None:
        raise VectorStoreError("неизвестная метрика")
    return found


def collection_schema(*, size: int, distance: str) -> dict[str, object]:
    """Схема коллекции: dense и пустое имя sparse для v4."""
    return {
        "vectors": {
            DENSE_VECTOR_NAME: {
                "size": size,
                "distance": distance,
            }
        },
        "sparse_vectors": {
            SPARSE_VECTOR_NAME: {"modifier": "none"},
        },
    }


def alias_actions(
    alias: str,
    collection: str,
    *,
    replace: bool,
) -> dict[str, object]:
    """Одно действие или атомарная замена алиаса."""
    create = {
        "create_alias": {
            "collection_name": collection,
            "alias_name": alias,
        }
    }
    if not replace:
        return {"actions": [create]}
    delete = {"delete_alias": {"alias_name": alias}}
    return {"actions": [delete, create]}


def point_record(point: Point) -> dict[str, object]:
    """Точка только с dense-вектором."""
    return {
        "id": point.point_id,
        "vector": {DENSE_VECTOR_NAME: list(point.vector)},
        "payload": dict(point.payload),
    }


def parse_aliases(payload: Mapping[str, object]) -> dict[str, str]:
    """Разобрать ответ ``GET /aliases``."""
    result = payload.get("result", payload)
    if not isinstance(result, dict):
        raise VectorStoreError("ответ алиасов не объект")
    rows = result.get("aliases", [])
    if not isinstance(rows, list):
        raise VectorStoreError("ответ алиасов не объект")
    found: dict[str, str] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        alias = row.get("alias_name")
        collection = row.get("collection_name")
        if isinstance(alias, str) and isinstance(collection, str):
            found[alias] = collection
    return found


def qdrant_filter(query_filter: SearchFilter) -> dict[str, object]:
    """Фильтр Qdrant. None-поля в запрос не входят."""
    must: list[dict[str, object]] = []
    fields = (
        ("document_id", query_filter.document_ids),
        ("version_id", query_filter.version_ids),
        ("snapshot_id", query_filter.snapshot_ids),
    )
    for key, values in fields:
        if values is None:
            continue
        must.append({"key": key, "match": {"any": sorted(values)}})
    if query_filter.access_tag:
        must.append(
            {
                "key": "access_tags",
                "match": {"any": [query_filter.access_tag]},
            }
        )
    return {"must": must}


def parse_scored_points(payload: Mapping[str, object]) -> list[ScoredPoint]:
    """Разобрать ответ ``points/search``."""
    rows = payload.get("result")
    if not isinstance(rows, list):
        raise VectorStoreError("ответ поиска не список")
    found: list[ScoredPoint] = []
    for row in rows:
        if not isinstance(row, dict):
            raise VectorStoreError("точка поиска не объект")
        point_id = row.get("id")
        score = row.get("score")
        body = row.get("payload", {})
        if not isinstance(point_id, str) or point_id == "":
            raise VectorStoreError("у точки поиска нет id")
        if isinstance(score, bool) or not isinstance(score, int | float):
            raise VectorStoreError("у точки поиска нет score")
        if not isinstance(body, dict):
            raise VectorStoreError("payload точки поиска не объект")
        found.append(ScoredPoint(point_id, float(score), body))
    return found


def open_vector_store(url: str) -> VectorStore:
    """Qdrant по URL либо память процесса для ``memory``."""
    if url == "memory":
        return MemoryVectorStore()
    return QdrantVectorStore(url, UrllibTransport())


class QdrantVectorStore:
    """Коллекции Qdrant по HTTP."""

    def __init__(
        self,
        base_url: str,
        transport: QdrantTransport,
    ) -> None:
        self._base = base_url.rstrip("/")
        self._transport = transport

    def create_collection(
        self,
        name: str,
        *,
        size: int,
        distance: str,
    ) -> None:
        """Создать коллекцию поколения."""
        self._call(
            "PUT",
            f"/collections/{quote(name, safe='')}",
            collection_schema(size=size, distance=distance),
        )

    def upsert(self, name: str, points: Sequence[Point]) -> None:
        """Записать dense-точки и дождаться подтверждения."""
        body = {"points": [point_record(point) for point in points]}
        path = f"/collections/{quote(name, safe='')}/points?wait=true"
        self._call("PUT", path, body)

    def switch_alias(self, alias: str, collection: str) -> None:
        """Переключить алиас одним запросом."""
        current = self.alias_target(alias)
        self._call(
            "POST",
            "/collections/aliases",
            alias_actions(
                alias,
                collection,
                replace=current is not None,
            ),
        )

    def alias_target(self, alias: str) -> str | None:
        """Коллекция, на которую указывает алиас."""
        payload = self._call("GET", "/aliases", None)
        return parse_aliases(payload).get(alias)

    def delete_collection(self, name: str) -> None:
        """Удалить коллекцию поколения."""
        self._call(
            "DELETE",
            f"/collections/{quote(name, safe='')}",
            None,
        )

    def search(
        self,
        name: str,
        vector: Sequence[float],
        *,
        limit: int,
        query_filter: SearchFilter,
    ) -> list[ScoredPoint]:
        """Dense-поиск по имени вектора. Sparse не заполняется."""
        if limit < 1:
            raise VectorStoreError("limit поиска положителен")
        body = {
            "vector": {
                "name": DENSE_VECTOR_NAME,
                "vector": [float(item) for item in vector],
            },
            "limit": limit,
            "with_payload": True,
            "filter": qdrant_filter(query_filter),
        }
        path = (
            f"/collections/{quote(name, safe='')}/points/search"
        )
        return parse_scored_points(self._call("POST", path, body))

    def _call(
        self,
        method: str,
        path: str,
        body: Mapping[str, object] | None,
    ) -> Mapping[str, object]:
        try:
            return self._transport.request_json(
                method,
                f"{self._base}{path}",
                body,
                {},
            )
        except RuntimeError as exc:
            raise VectorStoreError(str(exc)) from exc
