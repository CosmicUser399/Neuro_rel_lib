"""Синтетические примеры словаря B–E и локальная форма."""

from __future__ import annotations

from typing import get_args

import pytest
from pydantic import ValidationError

from neuro_reliability.models.block_b import ElementType
from neuro_reliability.models.block_b import StructuralElement
from neuro_reliability.models.block_d import AmendmentOperation
from neuro_reliability.models.block_d import AmendmentType
from neuro_reliability.models.block_d import Annotation
from neuro_reliability.models.block_d import DocumentAmendment
from neuro_reliability.models.block_d import DocumentReference
from neuro_reliability.models.block_d import OperationType
from neuro_reliability.models.block_e import EmbeddingConfiguration
from neuro_reliability.models.block_e import IndexManifest
from neuro_reliability.models.block_e import ParserProfile
from neuro_reliability.models.block_e import ProfileStatus
from neuro_reliability.models.block_e import RetrievalChunk
from neuro_reliability.models.block_e import RetrievalConfiguration
from neuro_reliability.models.block_e import RetrievalHit
from neuro_reliability.models.block_e import RetrievalTrace
from neuro_reliability.models.block_e import ValidationReport
from neuro_reliability.models.block_e import content_sha256_for

_SHA = (
    # SHA-256("abc"), пример формата из словаря.
    "ba7816bf8f01cfea414140de5dae2223"  # pragma: allowlist secret
    "b00361a396177a9cb410ff61f20015ad"  # pragma: allowlist secret
)
_MARKED = "1а.\u00a0Текст <u>ссылка</u> \\"
_SPLIT = "…- См.\nпредыдущую редакцию)"
_CHUNK = "Глава → Статья 16_1. Контроль"


def _round_trip(model: type, payload: dict[str, object]) -> object:
    loaded = model.model_validate(payload)
    again = model.model_validate(loaded.model_dump(mode="json"))
    assert again == loaded
    return loaded


def _article() -> dict[str, object]:
    return {
        "element_id": "E1",
        "version_id": "V1",
        "parsing_run_id": "P1",
        "parent_id": "E0",
        "element_type": "article",
        "original_type": "СТАТЬЯ",
        "number": "16_1",
        "title": "Контроль",
        "subtitle": "Перед пуском",
        "text": _MARKED,
        "level": 2,
        "order_index": 0,
        "hierarchy_path": ["E0", "E1"],
        "language": "ru",
        "content_role": "normative",
        "source_locations": ["L1"],
        "segments": [
            {
                "order_index": 0,
                "text": _MARKED,
                "source_location_id": "L1",
            }
        ],
        "annotation_ids": ["AN1"],
        "validation_status": "verified",
    }


def _root() -> dict[str, object]:
    return {
        "element_id": "E0",
        "version_id": "V1",
        "parsing_run_id": "P1",
        "element_type": "document_root",
        "level": 0,
        "order_index": 0,
        "hierarchy_path": ["E0"],
        "content_role": "administrative",
        "source_locations": [],
        "segments": [],
        "annotation_ids": [],
        "validation_status": "verified",
    }


def _operation(order: int = 0) -> dict[str, object]:
    return {
        "operation_id": f"OP{order + 1}",
        "order_index": order,
        "operation_type": "addition",
        "target_entity_type": "paragraph",
        "target_entity_id": "E17",
        "target_locator": "абзац 2 пункта 2_1",
        "source_version_id": "V0",
        "resulting_version_id": "V1",
        "before_text": "текст до",
        "after_text": "текст после",
        "effective_date": {"year": 2032, "month": 4, "day": 1},
        "effective_date_conditions": "условие вступления в силу",
        "applicability_date": {"year": 2032, "month": 6, "day": 1},
        "applicability_conditions": "категория оборудования",
        "original_text": "добавить абзац 2 пункта 2_1",
        "source_locations": ["L6"],
        "resolution_status": "resolved",
        "validation_status": "needs_review",
    }


def _amendment() -> dict[str, object]:
    return {
        "amendment_id": "AM1",
        "target_document_id": "D1",
        "target_version_id": "V1",
        "amending_document_id": "D2",
        "amending_document_designation": "СИНТ-ИЗМ-02",
        "amending_document_date": {
            "year": 2032,
            "month": 1,
            "day": 12,
        },
        "amendment_type": "addition",
        "publication_source": "Синтетический бюллетень",
        "publication_date": {"year": 2032, "month": 1, "day": 15},
        "publication_identifier": "0000123",
        "publication_url": "https://example.invalid/bulletin/123",
        "effective_date": {"year": 2032, "month": 3, "day": 1},
        "effective_date_conditions": "За исключением операции 2",
        "applicability_date": {"year": 2032, "month": 6, "day": 1},
        "applicability_conditions": "указанная группа",
        "affected_element_ids": ["E17"],
        "annotation_ids": ["AN1"],
        "original_text": "дословная запись истории изменения",
        "source_locations": ["L6"],
        "validation_status": "needs_review",
        "history_entry_ids": ["HE1"],
        "related_reference_ids": ["R1"],
        "operations": [_operation()],
    }


def _profile(status: str = "draft") -> dict[str, object]:
    return {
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
        "status": status,
        "provenance": "синтетическое основание",
    }


def test_structural_element_dictionary_example() -> None:
    element = _round_trip(StructuralElement, _article())
    assert isinstance(element, StructuralElement)
    assert element.number == "16_1"
    assert element.text == _MARKED
    assert element.original_type == "СТАТЬЯ"


def test_root_without_locations() -> None:
    root = _round_trip(StructuralElement, _root())
    assert isinstance(root, StructuralElement)
    assert root.parent_id is None
    assert root.source_locations == []


def test_split_segment_keeps_joiner_and_drops_footer() -> None:
    payload = _article()
    payload["element_id"] = "E2"
    payload["element_type"] = "paragraph"
    payload["text"] = _SPLIT
    payload["hierarchy_path"] = ["E0", "E2"]
    payload["source_locations"] = ["L10", "L11"]
    payload["segments"] = [
        {
            "order_index": 0,
            "text": "…- См.",
            "source_location_id": "L10",
            "joiner_after": "\n",
        },
        {
            "order_index": 1,
            "text": "предыдущую редакцию)",
            "source_location_id": "L11",
        },
    ]
    element = _round_trip(StructuralElement, payload)
    assert isinstance(element, StructuralElement)
    assert element.text == _SPLIT


def test_unknown_element_type_is_allowed() -> None:
    payload = _article()
    payload["element_type"] = "unknown"
    element = StructuralElement.model_validate(payload)
    assert element.element_type == "unknown"


def test_undefined_element_type_is_rejected() -> None:
    payload = _article()
    payload["element_type"] = "widget"
    with pytest.raises(ValidationError):
        StructuralElement.model_validate(payload)


@pytest.mark.parametrize("kind", get_args(ElementType))
def test_listed_element_types(kind: str) -> None:
    if kind == "document_root":
        StructuralElement.model_validate(_root())
        return
    payload = _article()
    payload["element_type"] = kind
    StructuralElement.model_validate(payload)


def test_last_segment_cannot_carry_joiner() -> None:
    payload = _article()
    segments = payload["segments"]
    assert isinstance(segments, list)
    segments[0]["joiner_after"] = "\n"
    with pytest.raises(ValidationError, match="joiner_after"):
        StructuralElement.model_validate(payload)


def test_annotation_keeps_separate_dates() -> None:
    payload: dict[str, object] = {
        "annotation_id": "AN1",
        "version_id": "V1",
        "target_entity_type": "paragraph",
        "target_entity_id": "E17",
        "target_locator": "абз. 2 п. 2_1",
        "resolution_status": "resolved",
        "annotation_type": "amendment_note",
        "annotation_tags": ["effective_date", "previous_revision"],
        "original_text": (
            "примечание об изменении абзаца с 30.03.2023"
        ),
        "annotation_origin": "official",
        "effective_date": {"year": 2023, "month": 3, "day": 30},
        "applicability_date": {"year": 2013, "month": 1, "day": 1},
        "applicability_conditions": "указанные категории объектов",
        "related_reference_ids": ["R1"],
        "source_locations": ["L5"],
        "order_index": 0,
        "validation_status": "verified",
    }
    note = _round_trip(Annotation, payload)
    assert isinstance(note, Annotation)
    assert note.effective_date is not None
    assert note.applicability_date is not None
    assert note.effective_date != note.applicability_date


def test_unresolved_annotation_has_no_target_id() -> None:
    payload: dict[str, object] = {
        "annotation_id": "AN2",
        "version_id": "V1",
        "target_entity_type": "paragraph",
        "target_locator": "абз. 2 п. 2_1",
        "resolution_status": "unresolved",
        "annotation_type": "unknown",
        "original_text": "цель не подтверждена",
        "annotation_origin": "unknown",
        "source_locations": ["L5"],
        "order_index": 1,
        "validation_status": "needs_review",
    }
    note = Annotation.model_validate(payload)
    assert note.target_entity_id is None


def test_resolved_annotation_requires_target_id() -> None:
    payload: dict[str, object] = {
        "annotation_id": "AN3",
        "version_id": "V1",
        "target_entity_type": "element",
        "resolution_status": "resolved",
        "annotation_type": "clarification",
        "original_text": "пояснение",
        "annotation_origin": "editorial",
        "source_locations": ["L5"],
        "order_index": 0,
        "validation_status": "pending",
    }
    with pytest.raises(ValidationError, match="target_entity_id"):
        Annotation.model_validate(payload)


def test_document_reference_dictionary_example() -> None:
    payload: dict[str, object] = {
        "reference_id": "R1",
        "version_id": "V1",
        "source_entity_id": "E17",
        "source_entity_type": "element",
        "target_entity_type": "element",
        "target_entity_id": "E22",
        "reference_type": "internal_reference",
        "original_reference_text": "см. п. 2_1",
        "target_designation": "СИНТ-01",
        "target_number": "2_1",
        "resolution_status": "resolved",
        "source_locations": ["L5"],
    }
    link = _round_trip(DocumentReference, payload)
    assert isinstance(link, DocumentReference)
    assert link.target_number == "2_1"


def test_unresolved_reference_keeps_wording_without_target() -> None:
    payload: dict[str, object] = {
        "reference_id": "R2",
        "version_id": "V1",
        "source_entity_id": "E17",
        "source_entity_type": "element",
        "reference_type": "normative_reference",
        "original_reference_text": "см. отсутствующий акт",
        "target_designation": "СИНТ-НЕТ",
        "resolution_status": "ambiguous",
        "source_locations": ["L5"],
    }
    link = DocumentReference.model_validate(payload)
    assert link.target_entity_id is None
    assert link.original_reference_text == "см. отсутствующий акт"


def test_amendment_keeps_three_dates_apart() -> None:
    record = _round_trip(DocumentAmendment, _amendment())
    assert isinstance(record, DocumentAmendment)
    operation = record.operations[0]
    assert record.effective_date is not None
    assert operation.effective_date is not None
    assert operation.applicability_date is not None
    assert record.effective_date != operation.effective_date
    assert operation.effective_date != operation.applicability_date
    assert record.effective_date.month == 3
    assert operation.effective_date.month == 4
    assert operation.applicability_date.month == 6


def test_operation_type_excludes_mixed() -> None:
    amendment = set(get_args(AmendmentType))
    operation = set(get_args(OperationType))
    assert amendment - operation == {"mixed"}
    payload = _operation()
    payload["operation_type"] = "mixed"
    with pytest.raises(ValidationError):
        AmendmentOperation.model_validate(payload)


@pytest.mark.parametrize("kind", get_args(AmendmentType))
def test_amendment_types(kind: str) -> None:
    payload = _amendment()
    payload["amendment_type"] = kind
    if kind == "mixed":
        payload["operations"] = [_operation(0), _operation(1)]
    DocumentAmendment.model_validate(payload)


def test_mixed_needs_several_operations() -> None:
    payload = _amendment()
    payload["amendment_type"] = "mixed"
    with pytest.raises(ValidationError, match="mixed"):
        DocumentAmendment.model_validate(payload)


@pytest.mark.parametrize("status", get_args(ProfileStatus))
def test_parser_profile_statuses(status: str) -> None:
    profile = _round_trip(ParserProfile, _profile(status))
    assert isinstance(profile, ParserProfile)
    assert profile.status == status
    assert profile.parent_profile is not None
    assert profile.parent_profile.profile_id == "BASE"


def test_base_profile_has_no_parent() -> None:
    payload = _profile("approved")
    payload["profile_id"] = "BASE"
    payload["family"] = "BASE"
    payload["document_types"] = ["UNKNOWN"]
    del payload["parent_profile"]
    ParserProfile.model_validate(payload)
    payload["parent_profile"] = {
        "profile_id": "GOST",
        "profile_version": "1",
    }
    with pytest.raises(ValidationError, match="BASE"):
        ParserProfile.model_validate(payload)


def test_validation_report_dictionary_example() -> None:
    payload: dict[str, object] = {
        "report_id": "VR1",
        "parsing_run_id": "P1",
        "ruleset_version": "design-2",
        "completed_at": "2026-12-08T09:03:00Z",
        "outcome": "review",
        "issues": [
            {
                "issue_id": "VI1",
                "rule_id": "D04",
                "severity": "error",
                "entity_id": "AM1",
                "field_path": "/operations/0/effective_date",
                "message": (
                    "Общая дата подставлена в операцию "
                    "с исключением"
                ),
                "source_locations": ["L6"],
            }
        ],
        "metrics": {"text_coverage": 1},
    }
    report = _round_trip(ValidationReport, payload)
    assert isinstance(report, ValidationReport)
    assert report.issues[0].rule_id == "D04"
    assert report.metrics["text_coverage"] == 1


def test_retrieval_chunk_dictionary_example() -> None:
    payload: dict[str, object] = {
        "chunk_id": "C1",
        "version_id": "V1",
        "parsing_run_id": "P1",
        "document_id": "D1",
        "source_element_ids": ["E1"],
        "source_object_ids": [],
        "parent_id": "C0",
        "chunk_type": "structural_element",
        "text": _CHUNK,
        "hierarchy_path": ["E0", "E1"],
        "token_count": 12,
        "chunking_strategy": "parent-child",
        "chunking_version": "1.0.0",
        "language": "ru",
        "source_locations": ["L1"],
        "snapshot_id": "S1",
        "content_sha256": content_sha256_for(_CHUNK),
    }
    chunk = _round_trip(RetrievalChunk, payload)
    assert isinstance(chunk, RetrievalChunk)
    assert chunk.chunking_strategy == "parent-child"


def test_chunk_without_anchor_is_rejected() -> None:
    payload: dict[str, object] = {
        "chunk_id": "C1",
        "version_id": "V1",
        "parsing_run_id": "P1",
        "document_id": "D1",
        "source_element_ids": [],
        "source_object_ids": [],
        "chunk_type": "compound",
        "text": _CHUNK,
        "hierarchy_path": ["E0"],
        "token_count": 1,
        "chunking_strategy": "parent-child",
        "chunking_version": "1.0.0",
        "source_locations": ["L1"],
        "snapshot_id": "S1",
        "content_sha256": content_sha256_for(_CHUNK),
    }
    with pytest.raises(ValidationError, match="якорь"):
        RetrievalChunk.model_validate(payload)


def test_index_embedding_and_retrieval_examples() -> None:
    index = _round_trip(
        IndexManifest,
        {
            "manifest_id": "IM1",
            "snapshot_id": "S1",
            "generation_id": "GEN1",
            "backend": "qdrant",
            "state": "ready",
            "settings_revision": "cfg-1",
            "embedding_configuration_id": "EC1",
            "item_count": 120,
            "created_at": "2026-12-08T09:00:00Z",
            "source_checksum": _SHA,
        },
    )
    embedding = _round_trip(
        EmbeddingConfiguration,
        {
            "embedding_configuration_id": "EC1",
            "provider": "openai",
            "model": "text-embedding-3-large",
            "model_revision": "rev-1",
            "dimensions": 8,
            "distance": "cosine",
            "preprocessing_revision": "preprocess-1",
        },
    )
    config = _round_trip(
        RetrievalConfiguration,
        {
            "retrieval_configuration_id": "RC1",
            "revision": "1",
            "channels": ["dense", "bm25"],
            "candidate_limits": {"dense": 40},
            "expansion_limits": {"parent": 2, "reference": 5},
            "rrf_k": 60,
            "deadline_ms": 8000,
            "verification_retries": 2,
        },
    )
    hit = _round_trip(
        RetrievalHit,
        {
            "hit_id": "H1",
            "subquery_id": "SQ1",
            "snapshot_id": "S1",
            "version_id": "V1",
            "anchor_type": "chunk",
            "anchor_id": "C1",
            "channel": "bm25",
            "rank": 1,
            "score": 12.0,
            "generation_id": "GEN1",
        },
    )
    trace = _round_trip(
        RetrievalTrace,
        {
            "trace_id": "TR1",
            "snapshot_id": "S1",
            "configuration_id": "RC1",
            "subquery_ids": ["SQ1"],
            "hit_ids": ["H1"],
            "selected_version_ids": ["V1"],
            "route_events": ["bm25 timeout"],
            "outcome": "partial",
            "started_at": "2026-12-08T09:00:00Z",
            "completed_at": "2026-12-08T09:00:01Z",
        },
    )
    assert isinstance(index, IndexManifest)
    assert isinstance(embedding, EmbeddingConfiguration)
    assert isinstance(config, RetrievalConfiguration)
    assert isinstance(hit, RetrievalHit)
    assert hit.score == 12.0
    assert isinstance(trace, RetrievalTrace)


def test_explicit_null_and_extra_field_are_rejected() -> None:
    payload = _root()
    payload["title"] = None
    with pytest.raises(ValidationError, match="null"):
        StructuralElement.model_validate(payload)
    extra = _root()
    extra["unexpected"] = "x"
    with pytest.raises(ValidationError):
        StructuralElement.model_validate(extra)
