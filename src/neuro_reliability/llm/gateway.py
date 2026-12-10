"""Шлюз передачи текста провайдеру эмбеддингов.

Текст узла уходит наружу только при разрешении
``send_to_provider``. Иначе документ остаётся
вне индекса, а покрытие уменьшается.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass

from neuro_reliability.llm.embeddings import EmbeddingError
from neuro_reliability.llm.embeddings import EmbeddingProvider
from neuro_reliability.models.block_e import RetrievalChunk
from neuro_reliability.retrieval.constants import CATALOG_INDEXED
from neuro_reliability.retrieval.constants import CATALOG_NOT_INDEXED

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class DocumentTransfer:
    """Решение допуска одного документа."""

    document_id: str
    allowed: bool
    access_tags: tuple[str, ...]
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class DocumentIndexState:
    """Строка каталога о пути индексации."""

    document_id: str
    indexed: bool
    label: str


@dataclass(frozen=True, slots=True)
class CoverageReport:
    """Сколько чанков ушло в эмбеддинг и сколько опущено."""

    indexed_count: int
    omitted_count: int
    documents: tuple[DocumentIndexState, ...]

    def note(self) -> str:
        """Короткая пометка для журнала и отчёта."""
        if self.omitted_count == 0:
            return "покрытие полное"
        return (
            "покрытие уменьшено: документы без "
            "send_to_provider не отправлены провайдеру"
        )


class TransferGateway:
    """Не вызывает провайдер для запрещённых текстов."""

    def __init__(self, provider: EmbeddingProvider) -> None:
        self._provider = provider

    def embed_allowed(
        self,
        chunks: Sequence[RetrievalChunk],
        transfers: Mapping[str, DocumentTransfer],
    ) -> tuple[list[list[float] | None], CoverageReport]:
        """Вектор или пусто в порядке чанков."""
        allowed_at: list[int] = []
        omitted = 0
        seen: dict[str, list[bool]] = {}
        for index, chunk in enumerate(chunks):
            policy = transfers.get(chunk.document_id)
            allowed = policy is not None and policy.allowed
            seen.setdefault(chunk.document_id, []).append(allowed)
            if not allowed:
                omitted += 1
                continue
            allowed_at.append(index)
        for document_id, flags in sorted(seen.items()):
            if not any(flags):
                logger.info(
                    "карантин индексации документа %s",
                    document_id,
                )
        texts = [chunks[index].text for index in allowed_at]
        vectors = _embed(self._provider, texts)
        placed: list[list[float] | None] = [None] * len(chunks)
        for offset, index in enumerate(allowed_at):
            placed[index] = vectors[offset]
        return placed, _coverage(len(allowed_at), omitted, seen)


def _embed(
    provider: EmbeddingProvider,
    texts: Sequence[str],
) -> list[list[float]]:
    if not texts:
        return []
    vectors = [list(item) for item in provider.embed(texts)]
    if len(vectors) != len(texts):
        raise EmbeddingError("провайдер вернул иное число векторов")
    return vectors


def _coverage(
    indexed: int,
    omitted: int,
    seen: Mapping[str, Sequence[bool]],
) -> CoverageReport:
    documents: list[DocumentIndexState] = []
    for document_id in sorted(seen):
        flags = seen[document_id]
        indexed_here = any(flags)
        label = CATALOG_INDEXED if indexed_here else CATALOG_NOT_INDEXED
        documents.append(
            DocumentIndexState(
                document_id=document_id,
                indexed=indexed_here,
                label=label,
            )
        )
    return CoverageReport(
        indexed_count=indexed,
        omitted_count=omitted,
        documents=tuple(documents),
    )
