"""Предварительные модели блока E для подмножества v3."""

from __future__ import annotations

import hashlib
import math
from typing import Annotated
from typing import Literal
from typing import Self

from pydantic import AfterValidator
from pydantic import Field
from pydantic import model_validator

from neuro_reliability.models.base import Instant
from neuro_reliability.models.base import JsonPointer
from neuro_reliability.models.base import Language
from neuro_reliability.models.base import NonEmptyStr
from neuro_reliability.models.base import ProvisionalModel
from neuro_reliability.models.base import Sha256
from neuro_reliability.models.base import _as_datetime
from neuro_reliability.models.base import _ensure_unique
from neuro_reliability.models.block_a import DocumentType
from neuro_reliability.models.selectors import ArtifactFormatName

ProfileStatus = Literal[
    "draft",
    "validated",
    "approved",
    "retired",
]
ValidationOutcome = Literal["pass", "review", "fail"]
IssueSeverity = Literal["error", "warning", "info"]
ChunkType = Literal[
    "structural_element",
    "parent_context",
    "object",
    "term",
    "compound",
]
IndexBackend = Literal["qdrant", "postgres", "neo4j"]
IndexState = Literal["building", "ready", "failed", "retired"]
DistanceMetric = Literal["cosine", "dot", "euclidean"]
RetrievalChannel = Literal["dense", "bm25", "exact", "graph"]
AnchorType = Literal["chunk", "element", "object", "term"]
TraceOutcome = Literal[
    "complete",
    "partial",
    "abstained",
    "clarification",
]
_NonNegativeInt = Annotated[int, Field(ge=0)]


def _finite(value: int | float) -> int | float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError("ожидалось конечное число")
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("ожидалось конечное число")
    return value


FiniteNumber = Annotated[int | float, AfterValidator(_finite)]


def content_sha256_for(text: str) -> str:
    """SHA-256 точных UTF-8 байтов поискового текста."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class ProfileParent(ProvisionalModel):
    """Ссылка на родительскую ревизию профиля."""

    profile_id: NonEmptyStr
    profile_version: NonEmptyStr


class ParserProfile(ProvisionalModel):
    """Декларативный профиль разбора.

    Публикационный разбор выбирает статус approved.
    У профиля BASE родителя нет. Контракт DSL открыт.
    """

    profile_id: NonEmptyStr
    profile_version: NonEmptyStr
    family: NonEmptyStr
    document_types: list[DocumentType] = Field(min_length=1)
    supported_formats: list[ArtifactFormatName] = Field(
        min_length=1,
    )
    configuration_key: NonEmptyStr
    configuration_sha256: Sha256
    resolved_configuration_key: NonEmptyStr
    resolved_sha256: Sha256
    status: ProfileStatus
    provenance: NonEmptyStr
    parent_profile: ProfileParent | None = None

    @model_validator(mode="after")
    def _parent(self) -> Self:
        if (
            self.profile_id == "BASE"
            and self.parent_profile is not None
        ):
            raise ValueError("у профиля BASE нет родителя")
        parent = self.parent_profile
        if parent is None:
            return self
        same = (
            parent.profile_id == self.profile_id
            and parent.profile_version == self.profile_version
        )
        if same:
            raise ValueError("профиль не наследует сам себя")
        return self


class ValidationIssue(ProvisionalModel):
    """Одно нарушение проверки."""

    issue_id: NonEmptyStr
    rule_id: NonEmptyStr
    severity: IssueSeverity
    message: NonEmptyStr
    entity_id: NonEmptyStr | None = None
    field_path: JsonPointer | None = None
    source_locations: list[NonEmptyStr] = Field(
        default_factory=list,
    )

    @model_validator(mode="after")
    def _locations(self) -> Self:
        _ensure_unique(self.source_locations, "source_locations")
        return self


class ValidationReport(ProvisionalModel):
    """Итог проверки одного запуска разбора."""

    report_id: NonEmptyStr
    parsing_run_id: NonEmptyStr
    ruleset_version: NonEmptyStr
    completed_at: Instant
    outcome: ValidationOutcome
    issues: list[ValidationIssue]
    metrics: dict[NonEmptyStr, FiniteNumber]


class RetrievalChunk(ProvisionalModel):
    """Поисковый чанк. text не является нормативной цитатой.

    content_sha256 — SHA-256 UTF-8 байтов text.
    Минимум один якорь: элемент или объект.
    """

    chunk_id: NonEmptyStr
    version_id: NonEmptyStr
    parsing_run_id: NonEmptyStr
    document_id: NonEmptyStr
    source_element_ids: list[NonEmptyStr]
    source_object_ids: list[NonEmptyStr]
    chunk_type: ChunkType
    text: NonEmptyStr
    hierarchy_path: list[NonEmptyStr] = Field(min_length=1)
    token_count: _NonNegativeInt
    chunking_strategy: NonEmptyStr
    chunking_version: NonEmptyStr
    source_locations: list[NonEmptyStr] = Field(min_length=1)
    snapshot_id: NonEmptyStr
    content_sha256: Sha256
    parent_id: NonEmptyStr | None = None
    language: Language | None = None
    search_text: NonEmptyStr | None = None

    @model_validator(mode="after")
    def _anchors(self) -> Self:
        if not self.source_element_ids and not self.source_object_ids:
            raise ValueError("у чанка минимум один якорь")
        _ensure_unique(
            self.source_element_ids,
            "source_element_ids",
        )
        _ensure_unique(
            self.source_object_ids,
            "source_object_ids",
        )
        _ensure_unique(self.hierarchy_path, "hierarchy_path")
        _ensure_unique(self.source_locations, "source_locations")
        if (
            self.search_text is not None
            and self.search_text != self.text
        ):
            raise ValueError("search_text совпадает с text")
        if self.content_sha256 != content_sha256_for(self.text):
            raise ValueError(
                "content_sha256 — SHA-256 UTF-8 текста чанка"
            )
        return self


class IndexManifest(ProvisionalModel):
    """Манифест одной поисковой проекции снимка."""

    manifest_id: NonEmptyStr
    snapshot_id: NonEmptyStr
    generation_id: NonEmptyStr
    backend: IndexBackend
    state: IndexState
    settings_revision: NonEmptyStr
    item_count: _NonNegativeInt
    created_at: Instant
    source_checksum: Sha256
    embedding_configuration_id: NonEmptyStr | None = None


class EmbeddingConfiguration(ProvisionalModel):
    """Провайдер, модель и метрика dense-векторов."""

    embedding_configuration_id: NonEmptyStr
    provider: NonEmptyStr
    model: NonEmptyStr
    model_revision: NonEmptyStr
    dimensions: int = Field(ge=1)
    distance: DistanceMetric
    preprocessing_revision: NonEmptyStr


class RetrievalConfiguration(ProvisionalModel):
    """Параметры канала поиска. Числа в примере синтетические."""

    retrieval_configuration_id: NonEmptyStr
    revision: NonEmptyStr
    channels: list[RetrievalChannel] = Field(min_length=1)
    candidate_limits: dict[NonEmptyStr, _NonNegativeInt]
    expansion_limits: dict[NonEmptyStr, _NonNegativeInt]
    deadline_ms: _NonNegativeInt
    verification_retries: _NonNegativeInt
    rrf_k: _NonNegativeInt | None = None
    reranker: NonEmptyStr | None = None
    lexical_revision: NonEmptyStr | None = None


class RetrievalHit(ProvisionalModel):
    """Попадание одного канала. rank начинается с 1."""

    hit_id: NonEmptyStr
    subquery_id: NonEmptyStr
    snapshot_id: NonEmptyStr
    version_id: NonEmptyStr
    anchor_type: AnchorType
    anchor_id: NonEmptyStr
    channel: RetrievalChannel
    rank: int = Field(ge=1)
    generation_id: NonEmptyStr
    score: FiniteNumber | None = None
    expanded_from_hit_id: NonEmptyStr | None = None


class RetrievalTrace(ProvisionalModel):
    """Трасса запроса. Текст запроса здесь не хранится."""

    trace_id: NonEmptyStr
    snapshot_id: NonEmptyStr
    configuration_id: NonEmptyStr
    subquery_ids: list[NonEmptyStr]
    hit_ids: list[NonEmptyStr]
    selected_version_ids: list[NonEmptyStr]
    route_events: list[NonEmptyStr]
    outcome: TraceOutcome
    started_at: Instant
    completed_at: Instant

    @model_validator(mode="after")
    def _interval(self) -> Self:
        started = _as_datetime(self.started_at)
        completed = _as_datetime(self.completed_at)
        if completed < started:
            raise ValueError("completed_at раньше started_at")
        return self
