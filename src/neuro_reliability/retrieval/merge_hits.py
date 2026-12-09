"""Объединение попаданий нескольких аспектов.

Правило прототипов v1 и v2: один и тот же фрагмент хранит
лучший ранг и список аспектов, которые его нашли. Меньший
ранг лучше. Пороги оценки FAISS сюда не переносятся.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class MergedHit:
    """Фрагмент после склейки аспектов."""

    chunk_id: str
    rank: int
    matched_queries: tuple[str, ...]


@dataclass
class _Bucket:
    rank: int
    queries: list[str]


def merge_by_best_rank(
    hits: Sequence[tuple[str, str, int]],
) -> list[MergedHit]:
    """Склеить попадания по идентификатору фрагмента.

    Каждый элемент ``hits`` — это ``(chunk_id, query, rank)``.
    При равном ранге остаётся более раннее попадание. Порядок
    аспектов — порядок первого появления.
    """
    found: dict[str, _Bucket] = {}
    for chunk_id, query, rank in hits:
        bucket = found.get(chunk_id)
        if bucket is None:
            found[chunk_id] = _Bucket(rank, [query])
            continue
        if rank < bucket.rank:
            bucket.rank = rank
        if query not in bucket.queries:
            bucket.queries.append(query)
    merged = [
        MergedHit(
            chunk_id=chunk_id,
            rank=bucket.rank,
            matched_queries=tuple(bucket.queries),
        )
        for chunk_id, bucket in found.items()
    ]
    return sorted(merged, key=lambda item: item.rank)
