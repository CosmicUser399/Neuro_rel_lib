"""JSON Schema 0.1.0, контрольная сумма и пакет снимка."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from neuro_reliability.models import PROVISIONAL_MODELS
from neuro_reliability.models import SCHEMA_FILENAME
from neuro_reliability.models import SCHEMA_VERSION
from neuro_reliability.models import Document
from neuro_reliability.models import DocumentAmendment
from neuro_reliability.models import ParserProfile
from neuro_reliability.models import SnapshotManifest
from neuro_reliability.models import StructuralElement
from neuro_reliability.models import build_package
from neuro_reliability.models import package_bytes
from neuro_reliability.models import read_package
from neuro_reliability.models import schema_bytes
from neuro_reliability.models import schema_checksum
from neuro_reliability.models import schema_document
from neuro_reliability.models.package import COLLECTION_MODELS

_ROOT = Path(__file__).resolve().parents[2]
_SHA = (
    # SHA-256("abc"), пример формата из словаря.
    "ba7816bf8f01cfea414140de5dae2223"  # pragma: allowlist secret
    "b00361a396177a9cb410ff61f20015ad"  # pragma: allowlist secret
)
_PUBLISHED = "2026-12-08T09:04:00Z"


def _element() -> StructuralElement:
    text = "1а.\u00a0Текст <u>ссылка</u> \\"
    return StructuralElement.model_validate(
        {
            "element_id": "E1",
            "version_id": "V1",
            "parsing_run_id": "P1",
            "parent_id": "E0",
            "element_type": "article",
            "number": "16_1",
            "title": "Контроль",
            "text": text,
            "level": 1,
            "order_index": 0,
            "hierarchy_path": ["E0", "E1"],
            "content_role": "normative",
            "source_locations": ["L1"],
            "segments": [
                {
                    "order_index": 0,
                    "text": text,
                    "source_location_id": "L1",
                }
            ],
            "annotation_ids": [],
            "validation_status": "verified",
        }
    )


def _amendment() -> DocumentAmendment:
    return DocumentAmendment.model_validate(
        {
            "amendment_id": "AM1",
            "target_document_id": "D1",
            "amendment_type": "addition",
            "original_text": "дословная запись",
            "source_locations": ["L6"],
            "validation_status": "needs_review",
            "effective_date": {"year": 2032, "month": 3, "day": 1},
            "operations": [
                {
                    "operation_id": "OP1",
                    "order_index": 0,
                    "operation_type": "addition",
                    "target_entity_type": "paragraph",
                    "target_locator": "абзац 2",
                    "original_text": "добавить абзац",
                    "source_locations": ["L6"],
                    "resolution_status": "unresolved",
                    "validation_status": "needs_review",
                    "effective_date": {
                        "year": 2032,
                        "month": 4,
                        "day": 1,
                    },
                }
            ],
        }
    )


def _profile() -> ParserProfile:
    return ParserProfile.model_validate(
        {
            "profile_id": "GOST_R",
            "profile_version": "1",
            "family": "GOST",
            "parent_profile": {
                "profile_id": "BASE",
                "profile_version": "1",
            },
            "document_types": ["GOST_R"],
            "supported_formats": ["md", "txt"],
            "configuration_key": "gost-r-declared",
            "configuration_sha256": _SHA,
            "resolved_configuration_key": "gost-r-resolved",
            "resolved_sha256": _SHA,
            "status": "draft",
            "provenance": "синтетическое основание",
        }
    )


def _document() -> Document:
    return Document.model_validate(
        {
            "document_id": "D1",
            "document_type": "FZ",
            "created_at": "2026-12-08T09:00:00Z",
            "updated_at": "2026-12-08T09:30:00Z",
        }
    )


def _enum_values(name: str, field: str) -> list[str]:
    schema = schema_document()["$defs"][name]["properties"][field]
    if "enum" in schema:
        return list(schema["enum"])
    for option in schema.get("anyOf", []):
        if isinstance(option, dict) and "enum" in option:
            return list(option["enum"])
    message = f"нет enum у {name}.{field}"
    raise AssertionError(message)


def _allows_null(node: object) -> bool:
    if not isinstance(node, dict):
        return False
    if node.get("type") == "null":
        return True
    raw_type = node.get("type")
    if isinstance(raw_type, list) and "null" in raw_type:
        return True
    for key in ("anyOf", "oneOf"):
        options = node.get(key)
        if isinstance(options, list) and any(
            _allows_null(item) for item in options
        ):
            return True
    return False


def test_schema_version_placeholder_is_stable() -> None:
    assert SCHEMA_VERSION == "0.1.0"
    first = schema_bytes()
    second = schema_bytes()
    assert first == second
    digest = schema_checksum()
    assert digest == schema_checksum()
    assert len(digest) == 64
    document = schema_document()
    assert document["x-undm-schema-version"] == "0.1.0"
    assert digest == hashlib.sha256(first).hexdigest()


def test_checked_in_schema_matches_export() -> None:
    path = _ROOT / "schemas" / SCHEMA_FILENAME
    assert path.read_bytes() == schema_bytes()


def test_provisional_mark_covers_v3_subset_only() -> None:
    defs = schema_document()["$defs"]
    for model in PROVISIONAL_MODELS:
        assert defs[model.__name__]["x-undm-status"] == "provisional"
    assert "x-undm-status" not in defs["Document"]
    assert "x-undm-status" not in defs["SnapshotManifest"]
    operation = defs["AmendmentOperation"]
    assert operation["x-undm-role"] == "candidate"
    absent = {
        "GraphProjection",
        "DocumentObject",
        "TermDefinition",
        "ObjectRepresentation",
        "CorpusSnapshot",
        "AccessGrant",
    }
    assert absent.isdisjoint(defs)
    assert "unknown" in _enum_values("StructuralElement", "element_type")
    assert "widget" not in _enum_values(
        "StructuralElement",
        "element_type",
    )
    parent = defs["StructuralElement"]["properties"]["parent_id"]
    assert not _allows_null(parent)
    assert defs["Document"]["additionalProperties"] is False


def test_snapshot_manifest_dictionary_example() -> None:
    manifest = SnapshotManifest.model_validate(
        {
            "snapshot_id": "S1",
            "version_id": "V1",
            "schema_version": "0.1.0",
            "schema_checksum": _SHA,
            "parsing_run_id": "P1",
            "chunking_version": "1.0.0",
            "collection_checksums": {"structural_elements": _SHA},
            "published_at": _PUBLISHED,
            "parent_snapshot_id": "S0",
        }
    )
    assert manifest.schema_version == "0.1.0"
    assert manifest.parent_snapshot_id == "S0"


def test_snapshot_rejects_self_parent_and_bad_version() -> None:
    payload: dict[str, object] = {
        "snapshot_id": "S1",
        "version_id": "V1",
        "schema_version": "0.1.0",
        "schema_checksum": _SHA,
        "parsing_run_id": "P1",
        "collection_checksums": {},
        "published_at": _PUBLISHED,
        "parent_snapshot_id": "S1",
    }
    with pytest.raises(ValidationError, match="ссылается"):
        SnapshotManifest.model_validate(payload)
    payload["parent_snapshot_id"] = "S0"
    payload["schema_version"] = "0.1"
    with pytest.raises(ValidationError, match="schema_version"):
        SnapshotManifest.model_validate(payload)


def test_package_round_trip_matches_bytes() -> None:
    element = _element()
    amendment = _amendment()
    profile = _profile()
    raw = build_package(
        snapshot_id="S1",
        version_id="V1",
        parsing_run_id="P1",
        published_at=_PUBLISHED,
        parent_snapshot_id="S0",
        collections={
            "documents": [_document()],
            "structural_elements": [element],
            "document_amendments": [amendment],
            "parser_profiles": [profile],
        },
    )
    loaded = read_package(raw)
    assert package_bytes(loaded) == raw
    assert loaded.manifest.schema_version == SCHEMA_VERSION
    assert loaded.manifest.schema_checksum == schema_checksum()
    assert loaded.manifest.chunking_version is None
    assert loaded.collections["documents"][0] == _document()
    assert loaded.collections["structural_elements"][0] == element
    assert "structural_elements" in COLLECTION_MODELS
    assert "graph_projections" not in COLLECTION_MODELS


def test_package_rejects_tampered_collection_checksum() -> None:
    raw = build_package(
        snapshot_id="S1",
        version_id="V1",
        parsing_run_id="P1",
        published_at=_PUBLISHED,
        collections={"documents": [_document()]},
    )
    parsed = json.loads(raw)
    parsed["manifest"]["collection_checksums"]["documents"] = "0" * 64
    tampered = json.dumps(parsed).encode("utf-8")
    with pytest.raises(ValueError, match="контрольная сумма"):
        read_package(tampered)


def test_chunking_version_follows_chunks() -> None:
    with pytest.raises(ValueError, match="chunking_version"):
        build_package(
            snapshot_id="S1",
            version_id="V1",
            parsing_run_id="P1",
            published_at=_PUBLISHED,
            chunking_version="1.0.0",
            collections={"documents": [_document()]},
        )
