"""Замкнутый пакет редакции для проверок A/B/D."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from neuro_reliability.models import Document
from neuro_reliability.models import DocumentVersion
from neuro_reliability.models import ExtractionRun
from neuro_reliability.models import ParsingRun
from neuro_reliability.models import SourceArtifact
from neuro_reliability.models import SourceLocation
from neuro_reliability.models import StructuralElement
from neuro_reliability.models import VersionArtifact
from neuro_reliability.models.base import UndmModel
from neuro_reliability.validators import ValidationContext

_CREATED = "2026-12-08T09:00:00Z"
_PUBLISHED = "2026-12-08T09:04:00Z"


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


@dataclass
class ClosedWorld:
    """Пакет, который проходит проверку без замечаний."""

    collections: dict[str, list[UndmModel]]
    context: ValidationContext
    published_at: str = _PUBLISHED


def closed_world() -> ClosedWorld:
    """Собрать редакцию D1/V1 с одним primary и снимками хешей."""
    profile = b"profile-fz-1"
    config = b"extractor-cfg-1"
    profile_sha = _sha(profile)
    config_sha = _sha(config)
    pdf = b"%PDF-1.4\n"
    markdown = b"# T\n"
    document = Document.model_validate(
        {
            "document_id": "D1",
            "document_type": "UNKNOWN",
            "created_at": _CREATED,
            "updated_at": "2026-12-08T09:30:00Z",
        }
    )
    version = DocumentVersion.model_validate(
        {
            "version_id": "V1",
            "document_id": "D1",
            "edition_evidence": [],
        }
    )
    original = _artifact(
        "A1",
        kind="original",
        fmt="pdf",
        media="application/pdf",
        key="blobs/a1.pdf",
        raw=pdf,
    )
    primary = _artifact(
        "A2",
        kind="extraction_output",
        fmt="md",
        media="text/markdown",
        key="blobs/a2.md",
        raw=markdown,
        role="primary",
        encoding="utf-8",
        extraction_run_id="ER1",
    )
    location = SourceLocation.model_validate(
        {
            "location_id": "L1",
            "artifact_id": "A1",
            "selector": {"kind": "whole"},
        }
    )
    link = VersionArtifact.model_validate(
        {
            "version_id": "V1",
            "artifact_id": "A1",
            "language": "ru",
            "role": "official_text",
            "association_evidence": ["L1"],
        }
    )
    extraction = ExtractionRun.model_validate(
        {
            "extraction_run_id": "ER1",
            "input_artifact_id": "A1",
            "extractor": "LlamaParse",
            "extractor_version": "synthetic-build",
            "configuration_sha256": config_sha,
            "completed_at": "2026-12-08T09:01:00Z",
        }
    )
    parsing = ParsingRun.model_validate(
        {
            "parsing_run_id": "P1",
            "version_id": "V1",
            "input_artifact_ids": ["A2"],
            "parser_version": "synthetic-build",
            "profile_id": "FZ",
            "profile_version": "1",
            "profile_sha256": profile_sha,
            "completed_at": "2026-12-08T09:02:00Z",
        }
    )
    collections: dict[str, list[UndmModel]] = {
        "documents": [document],
        "document_versions": [version],
        "source_artifacts": [original, primary],
        "source_locations": [location],
        "version_artifacts": [link],
        "extraction_runs": [extraction],
        "parsing_runs": [parsing],
    }
    context = ValidationContext(
        profile_snapshots={profile_sha},
        configuration_snapshots={config_sha},
    )
    return ClosedWorld(collections=collections, context=context)


def clone(world: ClosedWorld) -> dict[str, list[UndmModel]]:
    """Копия коллекций, чтобы тест мог заменить записи."""
    return {name: list(rows) for name, rows in world.collections.items()}


def make_element(
    element_id: str,
    *,
    parent_id: str | None,
    path: list[str],
    element_type: str = "clause",
    number: str | None = None,
    text: str | None = None,
    version_id: str = "V1",
    order_index: int = 0,
    original_type: str | None = None,
    language: str | None = None,
    location_id: str = "L1",
) -> StructuralElement:
    """Узел с согласованным путём и локатором."""
    payload: dict[str, object] = {
        "element_id": element_id,
        "version_id": version_id,
        "parsing_run_id": "P1",
        "element_type": element_type,
        "level": 0 if parent_id is None else max(len(path) - 1, 0),
        "order_index": order_index,
        "hierarchy_path": path,
        "content_role": "normative",
        "source_locations": (
            [] if element_type == "document_root" else [location_id]
        ),
        "segments": [],
        "annotation_ids": [],
        "validation_status": "verified",
    }
    if parent_id is not None:
        payload["parent_id"] = parent_id
    if number is not None:
        payload["number"] = number
    if original_type is not None:
        payload["original_type"] = original_type
    if language is not None:
        payload["language"] = language
    if text is not None:
        payload["text"] = text
        payload["segments"] = [
            {
                "order_index": 0,
                "text": text,
                "source_location_id": location_id,
            }
        ]
        payload["source_locations"] = [location_id]
    return StructuralElement.model_validate(payload)


def _artifact(
    artifact_id: str,
    *,
    kind: str,
    fmt: str,
    media: str,
    key: str,
    raw: bytes,
    role: str | None = None,
    encoding: str | None = None,
    extraction_run_id: str | None = None,
) -> SourceArtifact:
    payload: dict[str, object] = {
        "artifact_id": artifact_id,
        "kind": kind,
        "format": fmt,
        "media_type": media,
        "storage_key": key,
        "sha256": _sha(raw),
        "byte_size": len(raw),
        "registered_at": _CREATED,
    }
    if role is not None:
        payload["derivation_role"] = role
    if encoding is not None:
        payload["encoding"] = encoding
    if extraction_run_id is not None:
        payload["extraction_run_id"] = extraction_run_id
    return SourceArtifact.model_validate(payload)
