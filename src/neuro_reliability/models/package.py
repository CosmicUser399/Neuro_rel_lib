"""Логический JSON-пакет снимка одной редакции.

Каталог на диске и миграции относятся к хранилищу
снимков. Здесь только канонические байты и чтение.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from neuro_reliability.models.base import UndmModel
from neuro_reliability.models.block_a import Document
from neuro_reliability.models.block_a import DocumentMetadata
from neuro_reliability.models.block_a import DocumentVersion
from neuro_reliability.models.block_a import ExtractionRun
from neuro_reliability.models.block_a import Organization
from neuro_reliability.models.block_a import ParsingRun
from neuro_reliability.models.block_a import SourceArtifact
from neuro_reliability.models.block_a import SourceLocation
from neuro_reliability.models.block_a import VersionArtifact
from neuro_reliability.models.block_b import StructuralElement
from neuro_reliability.models.block_d import Annotation
from neuro_reliability.models.block_d import DocumentAmendment
from neuro_reliability.models.block_d import DocumentReference
from neuro_reliability.models.block_e import EmbeddingConfiguration
from neuro_reliability.models.block_e import IndexManifest
from neuro_reliability.models.block_e import ParserProfile
from neuro_reliability.models.block_e import RetrievalChunk
from neuro_reliability.models.block_e import RetrievalConfiguration
from neuro_reliability.models.block_e import RetrievalHit
from neuro_reliability.models.block_e import RetrievalTrace
from neuro_reliability.models.block_e import ValidationReport
from neuro_reliability.models.schema_export import canonical_json
from neuro_reliability.models.schema_export import schema_checksum
from neuro_reliability.models.snapshot import SnapshotManifest
from neuro_reliability.models.version import SCHEMA_VERSION

COLLECTION_MODELS: dict[str, type[UndmModel]] = {
    "annotations": Annotation,
    "document_amendments": DocumentAmendment,
    "document_metadata": DocumentMetadata,
    "document_references": DocumentReference,
    "document_versions": DocumentVersion,
    "documents": Document,
    "embedding_configurations": EmbeddingConfiguration,
    "extraction_runs": ExtractionRun,
    "index_manifests": IndexManifest,
    "organizations": Organization,
    "parser_profiles": ParserProfile,
    "parsing_runs": ParsingRun,
    "retrieval_chunks": RetrievalChunk,
    "retrieval_configurations": RetrievalConfiguration,
    "retrieval_hits": RetrievalHit,
    "retrieval_traces": RetrievalTrace,
    "source_artifacts": SourceArtifact,
    "source_locations": SourceLocation,
    "structural_elements": StructuralElement,
    "validation_reports": ValidationReport,
    "version_artifacts": VersionArtifact,
}


@dataclass(frozen=True, slots=True)
class LoadedPackage:
    """Пакет, прошедший проверку манифеста и коллекций."""

    manifest: SnapshotManifest
    collections: dict[str, tuple[UndmModel, ...]]


def _as_object(value: object, message: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(message)
    return value


def _as_array(value: object, message: str) -> list[Any]:
    if not isinstance(value, list):
        raise ValueError(message)
    return value


def _dumped(
    name: str,
    records: Sequence[UndmModel],
) -> list[dict[str, Any]]:
    model = COLLECTION_MODELS.get(name)
    if model is None:
        message = f"неизвестная коллекция {name}"
        raise ValueError(message)
    dumped: list[dict[str, Any]] = []
    for record in records:
        if type(record) is not model:
            message = f"коллекция {name} принимает {model.__name__}"
            raise ValueError(message)
        payload = record.model_dump(mode="json")
        if not isinstance(payload, dict):
            message = f"запись коллекции {name} не объект"
            raise ValueError(message)
        dumped.append(payload)
    return dumped


def build_package(
    *,
    snapshot_id: str,
    version_id: str,
    parsing_run_id: str,
    published_at: str,
    collections: Mapping[str, Sequence[UndmModel]],
    chunking_version: str | None = None,
    parent_snapshot_id: str | None = None,
) -> bytes:
    """Собрать канонические байты пакета снимка.

    chunking_version обязателен, когда в пакете есть чанки,
    и отсутствует, когда их нет. Порядок записей в коллекции
    входит в её контрольную сумму.
    """
    chunks = collections.get("retrieval_chunks", ())
    has_chunks = len(chunks) > 0
    if has_chunks and chunking_version is None:
        raise ValueError(
            "chunking_version обязателен, если в снимок входят чанки"
        )
    if not has_chunks and chunking_version is not None:
        raise ValueError(
            "chunking_version задаётся только вместе с чанками"
        )
    dumped: dict[str, list[dict[str, Any]]] = {}
    checksums: dict[str, str] = {}
    for name in sorted(collections):
        rows = _dumped(name, collections[name])
        dumped[name] = rows
        checksums[name] = hashlib.sha256(
            canonical_json(rows)
        ).hexdigest()
    manifest_payload: dict[str, Any] = {
        "snapshot_id": snapshot_id,
        "version_id": version_id,
        "schema_version": SCHEMA_VERSION,
        "schema_checksum": schema_checksum(),
        "parsing_run_id": parsing_run_id,
        "collection_checksums": checksums,
        "published_at": published_at,
    }
    if chunking_version is not None:
        manifest_payload["chunking_version"] = chunking_version
    if parent_snapshot_id is not None:
        manifest_payload["parent_snapshot_id"] = parent_snapshot_id
    manifest = SnapshotManifest.model_validate(manifest_payload)
    document = {
        "collections": dumped,
        "manifest": manifest.model_dump(mode="json"),
    }
    return canonical_json(document)


def package_bytes(loaded: LoadedPackage) -> bytes:
    """Повторно собрать байты прочитанного пакета."""
    collections = {
        name: list(records)
        for name, records in loaded.collections.items()
    }
    return build_package(
        snapshot_id=loaded.manifest.snapshot_id,
        version_id=loaded.manifest.version_id,
        parsing_run_id=loaded.manifest.parsing_run_id,
        published_at=loaded.manifest.published_at,
        collections=collections,
        chunking_version=loaded.manifest.chunking_version,
        parent_snapshot_id=loaded.manifest.parent_snapshot_id,
    )


def _check_schema(manifest: SnapshotManifest) -> None:
    if manifest.schema_version != SCHEMA_VERSION:
        raise ValueError(
            "schema_version пакета не равна версии схемы"
        )
    if manifest.schema_checksum != schema_checksum():
        raise ValueError(
            "schema_checksum пакета не равен сумме схемы"
        )


def _load_collections(
    raw_collections: dict[str, Any],
    manifest: SnapshotManifest,
) -> dict[str, tuple[UndmModel, ...]]:
    if set(raw_collections) != set(manifest.collection_checksums):
        raise ValueError(
            "набор коллекций не совпадает с манифестом"
        )
    loaded: dict[str, tuple[UndmModel, ...]] = {}
    for name, raw_rows in raw_collections.items():
        model = COLLECTION_MODELS.get(name)
        if model is None:
            message = f"неизвестная коллекция {name}"
            raise ValueError(message)
        rows = _as_array(raw_rows, f"коллекция {name} — массив")
        digest = hashlib.sha256(canonical_json(rows)).hexdigest()
        if digest != manifest.collection_checksums[name]:
            message = f"контрольная сумма коллекции {name}"
            raise ValueError(message)
        records: list[UndmModel] = []
        for row in rows:
            if not isinstance(row, dict):
                message = f"запись коллекции {name} не объект"
                raise ValueError(message)
            records.append(model.model_validate(row))
        loaded[name] = tuple(records)
    return loaded


def read_package(payload: bytes) -> LoadedPackage:
    """Прочитать пакет и сверить суммы схемы и коллекций."""
    try:
        parsed = json.loads(payload)
    except json.JSONDecodeError as exc:
        message = "пакет не JSON"
        raise ValueError(message) from exc
    document = _as_object(parsed, "пакет — объект JSON")
    if set(document) != {"manifest", "collections"}:
        raise ValueError("пакет содержит manifest и collections")
    manifest = SnapshotManifest.model_validate(document["manifest"])
    _check_schema(manifest)
    raw_collections = _as_object(
        document["collections"],
        "collections — объект",
    )
    return LoadedPackage(
        manifest=manifest,
        collections=_load_collections(raw_collections, manifest),
    )
