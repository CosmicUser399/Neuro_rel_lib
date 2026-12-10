"""Проекция чанков в поколение Qdrant.

Читатель видит только поколение со состоянием ready.
Обрыв записи оставляет кандидата в состоянии building.
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass

from neuro_reliability.llm.embeddings import EmbeddingConfiguration
from neuro_reliability.llm.embeddings import EmbeddingError
from neuro_reliability.llm.embeddings import EmbeddingProvider
from neuro_reliability.llm.gateway import CoverageReport
from neuro_reliability.llm.gateway import DocumentTransfer
from neuro_reliability.llm.gateway import TransferGateway
from neuro_reliability.models.block_e import IndexManifest
from neuro_reliability.models.block_e import RetrievalChunk
from neuro_reliability.models.package import LoadedPackage
from neuro_reliability.models.schema_export import canonical_json
from neuro_reliability.retrieval.chunking import CHUNK_NAMESPACE
from neuro_reliability.retrieval.chunking import chunks_from_package
from neuro_reliability.retrieval.chunking import printed_numbers
from neuro_reliability.retrieval.chunking import snapshot_document
from neuro_reliability.retrieval.constants import CHUNKING_VERSION
from neuro_reliability.retrieval.manifests import ManifestStore
from neuro_reliability.retrieval.payload import point_payload
from neuro_reliability.retrieval.qdrant import qdrant_distance
from neuro_reliability.retrieval.store import Point
from neuro_reliability.retrieval.store import VectorStore
from neuro_reliability.retrieval.store import VectorStoreError

logger = logging.getLogger(__name__)

_EMPTY = CoverageReport(0, 0, ())


@dataclass(frozen=True, slots=True)
class RebuildOutcome:
    """Итог сборки одного поколения."""

    manifest: IndexManifest
    coverage: CoverageReport
    switched: bool
    reader_generation_id: str | None


def projection_checksum(loaded: LoadedPackage) -> str:
    """SHA-256 согласованного входа проекции."""
    checksums = loaded.manifest.collection_checksums
    payload = {
        "chunking_version": CHUNKING_VERSION,
        "collection_checksums": {
            key: checksums[key] for key in sorted(checksums)
        },
        "snapshot_id": loaded.manifest.snapshot_id,
    }
    return hashlib.sha256(canonical_json(payload)).hexdigest()


def reader_generation(
    store: VectorStore,
    manifest_store: ManifestStore,
    snapshot_id: str,
    alias: str,
) -> str | None:
    """Поколение читателя: алиас, если он ready, иначе прежнее ready."""
    manifests = manifest_store.list_for(snapshot_id)
    by_id = {item.generation_id: item for item in manifests}
    target = store.alias_target(alias)
    if target is not None:
        current = by_id.get(target)
        if current is not None and current.state == "ready":
            return target
    ready = [item for item in manifests if item.state == "ready"]
    if not ready:
        return None
    ready.sort(key=lambda item: (item.created_at, item.generation_id))
    return ready[-1].generation_id


def rebuild_snapshot(
    loaded: LoadedPackage,
    *,
    store: VectorStore,
    embedder: EmbeddingProvider,
    transfers: Mapping[str, DocumentTransfer],
    embedding: EmbeddingConfiguration,
    manifest_store: ManifestStore,
    generation_id: str,
    alias: str,
    created_at: str,
    interrupt_after: int | None = None,
) -> RebuildOutcome:
    """Пересобрать проекцию снимка. Идентификаторы чанков стабильны."""
    document_id, document_type = snapshot_document(loaded)
    return project_generation(
        chunks_from_package(loaded),
        store=store,
        embedder=embedder,
        transfers=transfers,
        embedding=embedding,
        manifest_store=manifest_store,
        snapshot_id=loaded.manifest.snapshot_id,
        generation_id=generation_id,
        alias=alias,
        source_checksum=projection_checksum(loaded),
        created_at=created_at,
        document_types={document_id: document_type},
        numbers=printed_numbers(loaded),
        interrupt_after=interrupt_after,
    )


def project_generation(
    chunks: Sequence[RetrievalChunk],
    *,
    store: VectorStore,
    embedder: EmbeddingProvider,
    transfers: Mapping[str, DocumentTransfer],
    embedding: EmbeddingConfiguration,
    manifest_store: ManifestStore,
    snapshot_id: str,
    generation_id: str,
    alias: str,
    source_checksum: str,
    created_at: str,
    document_types: Mapping[str, str],
    numbers: Mapping[str, str],
    settings_revision: str | None = None,
    interrupt_after: int | None = None,
) -> RebuildOutcome:
    """Записать поколение и переключить алиас после полной записи."""
    if _unsafe_id(generation_id):
        raise ValueError("недопустимый идентификатор поколения")
    revision = settings_revision or (
        f"{embedding.embedding_configuration_id}:{CHUNKING_VERSION}"
    )
    building = _manifest(
        snapshot_id=snapshot_id,
        generation_id=generation_id,
        state="building",
        item_count=0,
        created_at=created_at,
        source_checksum=source_checksum,
        settings_revision=revision,
        embedding_configuration_id=embedding.embedding_configuration_id,
    )
    manifest_store.save(building)
    try:
        vectors, coverage = TransferGateway(embedder).embed_allowed(
            chunks,
            transfers,
        )
    except EmbeddingError:
        logger.warning("поколение %s осталось building", generation_id)
        return _outcome(building, _EMPTY, False, store, manifest_store, alias)
    points = _points(
        chunks,
        vectors,
        transfers=transfers,
        document_types=document_types,
        numbers=numbers,
    )
    if not points and coverage.omitted_count:
        failed = _replace(building, state="failed", item_count=0)
        manifest_store.save(failed)
        logger.warning("%s", coverage.note())
        return _outcome(
            failed,
            coverage,
            False,
            store,
            manifest_store,
            alias,
        )
    try:
        store.create_collection(
            generation_id,
            size=embedding.dimensions,
            distance=qdrant_distance(embedding.distance),
        )
    except VectorStoreError:
        logger.warning("поколение %s осталось building", generation_id)
        return _outcome(
            building,
            coverage,
            False,
            store,
            manifest_store,
            alias,
        )
    written, failed_write = _write(
        store,
        generation_id,
        points,
        interrupt_after,
    )
    if failed_write or written < len(points):
        partial = _replace(
            building,
            state="building",
            item_count=written,
        )
        manifest_store.save(partial)
        logger.warning("поколение %s осталось building", generation_id)
        return _outcome(
            partial,
            coverage,
            False,
            store,
            manifest_store,
            alias,
        )
    try:
        store.switch_alias(alias, generation_id)
    except VectorStoreError:
        partial = _replace(
            building,
            state="building",
            item_count=written,
        )
        manifest_store.save(partial)
        logger.warning("поколение %s осталось building", generation_id)
        return _outcome(
            partial,
            coverage,
            False,
            store,
            manifest_store,
            alias,
        )
    ready = _replace(building, state="ready", item_count=written)
    manifest_store.save(ready)
    logger.info(
        "поколение %s готово, точек %s, %s",
        generation_id,
        written,
        coverage.note(),
    )
    return _outcome(ready, coverage, True, store, manifest_store, alias)


def _write(
    store: VectorStore,
    generation_id: str,
    points: Sequence[Point],
    interrupt_after: int | None,
) -> tuple[int, bool]:
    written = 0
    try:
        for point in points:
            if interrupt_after is not None and written >= interrupt_after:
                return written, False
            store.upsert(generation_id, [point])
            written += 1
    except VectorStoreError:
        return written, True
    return written, False


def _points(
    chunks: Sequence[RetrievalChunk],
    vectors: Sequence[list[float] | None],
    *,
    transfers: Mapping[str, DocumentTransfer],
    document_types: Mapping[str, str],
    numbers: Mapping[str, str],
) -> list[Point]:
    points: list[Point] = []
    for chunk, vector in zip(chunks, vectors, strict=True):
        if vector is None:
            continue
        policy = transfers[chunk.document_id]
        element_id = chunk.source_element_ids[0]
        points.append(
            Point(
                point_id=chunk.chunk_id,
                vector=tuple(vector),
                payload=point_payload(
                    chunk,
                    document_type=document_types[chunk.document_id],
                    number=numbers.get(element_id),
                    access_tags=policy.access_tags,
                ),
            )
        )
    return points


def _outcome(
    manifest: IndexManifest,
    coverage: CoverageReport,
    switched: bool,
    store: VectorStore,
    manifest_store: ManifestStore,
    alias: str,
) -> RebuildOutcome:
    return RebuildOutcome(
        manifest=manifest,
        coverage=coverage,
        switched=switched,
        reader_generation_id=reader_generation(
            store,
            manifest_store,
            manifest.snapshot_id,
            alias,
        ),
    )


def _replace(
    manifest: IndexManifest,
    *,
    state: str,
    item_count: int,
) -> IndexManifest:
    payload = manifest.model_dump(mode="json")
    payload["state"] = state
    payload["item_count"] = item_count
    return IndexManifest.model_validate(payload)


def _manifest(
    *,
    snapshot_id: str,
    generation_id: str,
    state: str,
    item_count: int,
    created_at: str,
    source_checksum: str,
    settings_revision: str,
    embedding_configuration_id: str,
) -> IndexManifest:
    return IndexManifest.model_validate(
        {
            "manifest_id": _manifest_id(snapshot_id, generation_id),
            "snapshot_id": snapshot_id,
            "generation_id": generation_id,
            "backend": "qdrant",
            "state": state,
            "settings_revision": settings_revision,
            "embedding_configuration_id": embedding_configuration_id,
            "item_count": item_count,
            "created_at": created_at,
            "source_checksum": source_checksum,
        }
    )


def _unsafe_id(generation_id: str) -> bool:
    if generation_id in {"", ".", ".."}:
        return True
    return any(char in generation_id for char in "/\\")


def _manifest_id(snapshot_id: str, generation_id: str) -> str:
    key = f"manifest:{snapshot_id}:{generation_id}"
    return str(uuid.uuid5(CHUNK_NAMESPACE, key))
