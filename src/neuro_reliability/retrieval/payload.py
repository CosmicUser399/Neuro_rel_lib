"""Полезная нагрузка точки Qdrant. Статуса документа в ней нет."""

from __future__ import annotations

from collections.abc import Sequence

from neuro_reliability.models.block_e import RetrievalChunk


def point_payload(
    chunk: RetrievalChunk,
    *,
    document_type: str,
    number: str | None,
    access_tags: Sequence[str],
) -> dict[str, object]:
    """Поля фильтра точки. ``status`` сюда не входит."""
    payload: dict[str, object] = {
        "access_tags": list(access_tags),
        "chunk_id": chunk.chunk_id,
        "chunk_type": chunk.chunk_type,
        "document_id": chunk.document_id,
        "document_type": document_type,
        "element_id": chunk.source_element_ids[0],
        "parsing_run_id": chunk.parsing_run_id,
        "snapshot_id": chunk.snapshot_id,
        "version_id": chunk.version_id,
    }
    if chunk.language is not None:
        payload["language"] = chunk.language
    if number is not None:
        payload["number"] = number
    return payload
