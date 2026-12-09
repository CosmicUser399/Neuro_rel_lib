"""Детерминированный экспорт JSON Schema UNDM."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from pydantic import TypeAdapter

from neuro_reliability.models.base import UndmModel
from neuro_reliability.models.block_a import ClassificationCode
from neuro_reliability.models.block_a import Document
from neuro_reliability.models.block_a import DocumentMetadata
from neuro_reliability.models.block_a import DocumentVersion
from neuro_reliability.models.block_a import ExtractionRun
from neuro_reliability.models.block_a import FieldEvidence
from neuro_reliability.models.block_a import LocalizedText
from neuro_reliability.models.block_a import Organization
from neuro_reliability.models.block_a import OrganizationRole
from neuro_reliability.models.block_a import ParsingRun
from neuro_reliability.models.block_a import SourceArtifact
from neuro_reliability.models.block_a import SourceLocation
from neuro_reliability.models.block_a import StatusAssertion
from neuro_reliability.models.block_a import VersionArtifact
from neuro_reliability.models.block_b import StructuralElement
from neuro_reliability.models.block_b import TextSegment
from neuro_reliability.models.block_d import AmendmentOperation
from neuro_reliability.models.block_d import Annotation
from neuro_reliability.models.block_d import DocumentAmendment
from neuro_reliability.models.block_d import DocumentReference
from neuro_reliability.models.block_e import EmbeddingConfiguration
from neuro_reliability.models.block_e import IndexManifest
from neuro_reliability.models.block_e import ParserProfile
from neuro_reliability.models.block_e import ProfileParent
from neuro_reliability.models.block_e import RetrievalChunk
from neuro_reliability.models.block_e import RetrievalConfiguration
from neuro_reliability.models.block_e import RetrievalHit
from neuro_reliability.models.block_e import RetrievalTrace
from neuro_reliability.models.block_e import ValidationIssue
from neuro_reliability.models.block_e import ValidationReport
from neuro_reliability.models.partial_date import PartialDate
from neuro_reliability.models.snapshot import SnapshotManifest
from neuro_reliability.models.version import SCHEMA_VERSION

SCHEMA_FILENAME = "undm-0.1.0.json"

_SCHEMA_MODELS: tuple[type[UndmModel], ...] = (
    Document,
    DocumentVersion,
    DocumentMetadata,
    Organization,
    SourceArtifact,
    SourceLocation,
    VersionArtifact,
    ExtractionRun,
    ParsingRun,
    LocalizedText,
    ClassificationCode,
    OrganizationRole,
    StatusAssertion,
    FieldEvidence,
    PartialDate,
    SnapshotManifest,
    StructuralElement,
    TextSegment,
    Annotation,
    DocumentReference,
    DocumentAmendment,
    AmendmentOperation,
    ParserProfile,
    ProfileParent,
    ValidationReport,
    ValidationIssue,
    RetrievalChunk,
    IndexManifest,
    EmbeddingConfiguration,
    RetrievalConfiguration,
    RetrievalHit,
    RetrievalTrace,
)

PROVISIONAL_MODELS: tuple[type[UndmModel], ...] = (
    StructuralElement,
    TextSegment,
    Annotation,
    DocumentReference,
    DocumentAmendment,
    AmendmentOperation,
    ParserProfile,
    ProfileParent,
    ValidationReport,
    ValidationIssue,
    RetrievalChunk,
    IndexManifest,
    EmbeddingConfiguration,
    RetrievalConfiguration,
    RetrievalHit,
    RetrievalTrace,
)


def canonical_json(value: object) -> bytes:
    """Канонические байты JSON.

    UTF-8, ключи по алфавиту, без пробелов и без
    завершающего перевода строки. Эти байты входят
    в schema_checksum и в суммы коллекций.
    """
    text = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return text.encode("utf-8")


def _union_of(models: tuple[type[UndmModel], ...]) -> Any:
    combined: Any = models[0]
    for model in models[1:]:
        combined = combined | model
    return combined


def _strip_null(node: Any) -> Any:
    """Убрать явный null из схемы обмена."""
    if isinstance(node, list):
        return [_strip_null(item) for item in node]
    if not isinstance(node, dict):
        return node
    cleaned: dict[str, Any] = {
        key: _strip_null(value)
        for key, value in node.items()
        if not (key == "default" and value is None)
    }
    raw_type = cleaned.get("type")
    if isinstance(raw_type, list):
        types = [item for item in raw_type if item != "null"]
        if len(types) == 1:
            cleaned["type"] = types[0]
        elif len(types) != len(raw_type):
            cleaned["type"] = types
    options = cleaned.get("anyOf")
    if not isinstance(options, list):
        return cleaned
    kept = [
        item for item in options if item != {"type": "null"}
    ]
    if not kept:
        message = "поле схемы не может быть только null"
        raise RuntimeError(message)
    if len(kept) == len(options):
        return cleaned
    if len(kept) > 1:
        cleaned["anyOf"] = kept
        return cleaned
    branch = kept[0]
    rest = {
        key: value
        for key, value in cleaned.items()
        if key != "anyOf"
    }
    if not isinstance(branch, dict) or not rest:
        return branch
    return {**branch, **rest}


def schema_document() -> dict[str, Any]:
    """Документ JSON Schema UNDM версии SCHEMA_VERSION.

    Модели подмножества v3 помечены provisional.
    AmendmentOperation дополнительно помечена как candidate.
    Явный null из схемы убран: неизвестное поле опускается.
    """
    adapter: TypeAdapter[Any] = TypeAdapter(_union_of(_SCHEMA_MODELS))
    generated = adapter.json_schema(mode="validation")
    document = _strip_null(generated)
    if not isinstance(document, dict):
        message = "схема UNDM должна быть объектом"
        raise RuntimeError(message)
    document["$schema"] = (
        "https://json-schema.org/draft/2020-12/schema"
    )
    document["$id"] = f"urn:undm:schema:{SCHEMA_VERSION}"
    document["x-undm-schema-version"] = SCHEMA_VERSION
    return document


def schema_bytes() -> bytes:
    """Точные байты применённой JSON Schema."""
    return canonical_json(schema_document())


def schema_checksum() -> str:
    """SHA-256 байтов schema_bytes."""
    return hashlib.sha256(schema_bytes()).hexdigest()
