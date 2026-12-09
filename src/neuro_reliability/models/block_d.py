"""Предварительные модели блока D: аннотации и изменения."""

from __future__ import annotations

from typing import Any
from typing import Literal
from typing import Self

from pydantic import ConfigDict
from pydantic import Field
from pydantic import model_validator

from neuro_reliability.models.base import AbsoluteUri
from neuro_reliability.models.base import NonEmptyStr
from neuro_reliability.models.base import ProvisionalModel
from neuro_reliability.models.base import ValidationStatus
from neuro_reliability.models.base import _ensure_unique
from neuro_reliability.models.partial_date import PartialDate

AnnotationType = Literal[
    "editorial_note",
    "amendment_note",
    "addition_note",
    "repeal_note",
    "effective_date_note",
    "applicability_note",
    "previous_revision_note",
    "clarification",
    "publisher_commentary",
    "expert_commentary",
    "ai_commentary",
    "unknown",
]
AnnotationTarget = Literal[
    "version",
    "element",
    "paragraph",
    "object",
    "term",
]
AnnotationOrigin = Literal[
    "official",
    "editorial",
    "publisher",
    "expert",
    "ai",
    "unknown",
]
ResolutionStatus = Literal["resolved", "unresolved", "ambiguous"]
ReferenceSource = Literal[
    "version",
    "element",
    "object",
    "term",
    "annotation",
    "amendment",
]
ReferenceTarget = Literal[
    "document",
    "version",
    "element",
    "object",
    "term",
]
ReferenceType = Literal[
    "normative_reference",
    "bibliographic_reference",
    "internal_reference",
    "references_object",
    "defines",
    "replaces",
    "amends",
    "supersedes",
    "related_to",
]
AmendmentType = Literal[
    "addition",
    "modification",
    "replacement",
    "deletion",
    "repeal",
    "correction",
    "renumbering",
    "applicability_change",
    "effective_date_change",
    "mixed",
    "unknown",
]
OperationType = Literal[
    "addition",
    "modification",
    "replacement",
    "deletion",
    "repeal",
    "correction",
    "renumbering",
    "applicability_change",
    "effective_date_change",
    "unknown",
]
OperationTarget = Literal[
    "paragraph",
    "element",
    "object",
    "term",
    "document",
]


def _mark_candidate(
    schema: dict[str, Any],
    model: type[Any],
) -> None:
    """Пометить операцию как явного кандидата v3."""
    del model
    schema["x-undm-status"] = "provisional"
    schema["x-undm-role"] = "candidate"


def _confirmed_target(status: str, target_id: str | None) -> None:
    if status == "resolved" and target_id is None:
        raise ValueError("resolved требует target_entity_id")
    if status != "resolved" and target_id is not None:
        raise ValueError("без resolved нет target_entity_id")


class Annotation(ProvisionalModel):
    """Дословная аннотация одной редакции.

    effective_date и applicability_date независимы
    и заполняются только из явного текста.
    """

    annotation_id: NonEmptyStr
    version_id: NonEmptyStr
    target_entity_type: AnnotationTarget
    resolution_status: ResolutionStatus
    annotation_type: AnnotationType
    original_text: NonEmptyStr
    annotation_origin: AnnotationOrigin
    source_locations: list[NonEmptyStr] = Field(min_length=1)
    order_index: int = Field(ge=0)
    validation_status: ValidationStatus
    target_entity_id: NonEmptyStr | None = None
    target_locator: NonEmptyStr | None = None
    annotation_tags: list[NonEmptyStr] = Field(default_factory=list)
    effective_date: PartialDate | None = None
    applicability_date: PartialDate | None = None
    applicability_conditions: NonEmptyStr | None = None
    related_reference_ids: list[NonEmptyStr] = Field(
        default_factory=list,
    )

    @model_validator(mode="after")
    def _target(self) -> Self:
        _confirmed_target(
            self.resolution_status,
            self.target_entity_id,
        )
        _ensure_unique(
            self.related_reference_ids,
            "related_reference_ids",
        )
        _ensure_unique(self.source_locations, "source_locations")
        return self


class DocumentReference(ProvisionalModel):
    """Ссылка с исходной формулировкой и статусом цели.

    У resolved есть тип и идентификатор цели.
    У unresolved и ambiguous подтверждённой цели нет.
    """

    reference_id: NonEmptyStr
    version_id: NonEmptyStr
    source_entity_id: NonEmptyStr
    source_entity_type: ReferenceSource
    reference_type: ReferenceType
    original_reference_text: NonEmptyStr
    resolution_status: ResolutionStatus
    source_locations: list[NonEmptyStr] = Field(min_length=1)
    target_entity_type: ReferenceTarget | None = None
    target_entity_id: NonEmptyStr | None = None
    target_version_id: NonEmptyStr | None = None
    target_designation: NonEmptyStr | None = None
    target_number: NonEmptyStr | None = None

    @model_validator(mode="after")
    def _target(self) -> Self:
        _confirmed_target(
            self.resolution_status,
            self.target_entity_id,
        )
        resolved = self.resolution_status == "resolved"
        if resolved and self.target_entity_type is None:
            raise ValueError(
                "resolved требует target_entity_type"
            )
        if not resolved and self.target_version_id is not None:
            raise ValueError("без resolved нет target_version_id")
        _ensure_unique(self.source_locations, "source_locations")
        return self


class AmendmentOperation(ProvisionalModel):
    """Операция изменения как явный кандидат.

    В v3 операция не применяется при импорте.
    Тип mixed принадлежит только записи DocumentAmendment.
    В JSON Schema у модели стоит роль candidate.
    """

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        json_schema_extra=_mark_candidate,
    )

    operation_id: NonEmptyStr
    order_index: int = Field(ge=0)
    operation_type: OperationType
    target_entity_type: OperationTarget
    original_text: NonEmptyStr
    source_locations: list[NonEmptyStr] = Field(min_length=1)
    resolution_status: ResolutionStatus
    validation_status: ValidationStatus
    target_entity_id: NonEmptyStr | None = None
    target_locator: NonEmptyStr | None = None
    source_version_id: NonEmptyStr | None = None
    resulting_version_id: NonEmptyStr | None = None
    before_text: NonEmptyStr | None = None
    after_text: NonEmptyStr | None = None
    effective_date: PartialDate | None = None
    effective_date_conditions: NonEmptyStr | None = None
    applicability_date: PartialDate | None = None
    applicability_conditions: NonEmptyStr | None = None

    @model_validator(mode="after")
    def _target(self) -> Self:
        _confirmed_target(
            self.resolution_status,
            self.target_entity_id,
        )
        _ensure_unique(self.source_locations, "source_locations")
        return self


class DocumentAmendment(ProvisionalModel):
    """Запись об изменении без автоматического применения.

    Даты записи и дат операций не копируются друг в друга.
    mixed допустим только вместе с несколькими операциями.
    """

    amendment_id: NonEmptyStr
    target_document_id: NonEmptyStr
    amendment_type: AmendmentType
    original_text: NonEmptyStr
    source_locations: list[NonEmptyStr] = Field(min_length=1)
    validation_status: ValidationStatus
    target_version_id: NonEmptyStr | None = None
    amending_document_id: NonEmptyStr | None = None
    amending_document_designation: NonEmptyStr | None = None
    amending_document_date: PartialDate | None = None
    publication_source: NonEmptyStr | None = None
    publication_date: PartialDate | None = None
    publication_identifier: NonEmptyStr | None = None
    publication_url: AbsoluteUri | None = None
    effective_date: PartialDate | None = None
    effective_date_conditions: NonEmptyStr | None = None
    applicability_date: PartialDate | None = None
    applicability_conditions: NonEmptyStr | None = None
    affected_element_ids: list[NonEmptyStr] = Field(
        default_factory=list,
    )
    annotation_ids: list[NonEmptyStr] = Field(default_factory=list)
    history_entry_ids: list[NonEmptyStr] = Field(
        default_factory=list,
    )
    related_reference_ids: list[NonEmptyStr] = Field(
        default_factory=list,
    )
    operations: list[AmendmentOperation] = Field(
        default_factory=list,
    )

    @model_validator(mode="after")
    def _operations(self) -> Self:
        orders = [item.order_index for item in self.operations]
        if len(orders) != len(set(orders)):
            raise ValueError("order_index операций повторяется")
        if self.amendment_type == "mixed" and len(self.operations) < 2:
            raise ValueError(
                "mixed допустим при нескольких операциях"
            )
        _ensure_unique(
            self.affected_element_ids,
            "affected_element_ids",
        )
        _ensure_unique(self.annotation_ids, "annotation_ids")
        _ensure_unique(
            self.history_entry_ids,
            "history_entry_ids",
        )
        _ensure_unique(
            self.related_reference_ids,
            "related_reference_ids",
        )
        _ensure_unique(self.source_locations, "source_locations")
        return self
