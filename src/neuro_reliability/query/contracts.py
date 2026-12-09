"""Контракты запроса, доказательств и ответа.

Модели не входят в пакет UNDM. Явный null и неизвестные
ключи запрещены. Проверка цитаты по тексту элемента — Q03
и выполняется отдельно, когда рядом есть снимок.
"""

from __future__ import annotations

from typing import Literal
from typing import Self
from typing import get_args

from pydantic import Field
from pydantic import model_validator

from neuro_reliability.chat.context_card import ContextCard
from neuro_reliability.models.base import Language
from neuro_reliability.models.base import NonEmptyStr
from neuro_reliability.models.base import StrictModel
from neuro_reliability.models.base import _ensure_unique

ScopeMode = Literal["documents", "all_available"]
VersionBasis = Literal[
    "explicit_edition",
    "explicit_date",
    "ambiguous",
    "unknown",
    "historical_comparison",
]
EvidenceRole = Literal[
    "primary_requirement",
    "method",
    "definition",
    "limitation",
    "exclusion",
    "normative_reference",
    "explanatory_material",
]
ClaimKind = Literal["direct_requirement", "analytical_inference"]
GapReason = Literal[
    "no_evidence",
    "outside_selection",
    "version_uncertain",
    "access_denied",
    "invalid_citation",
    "object_unverified",
]
SectionKind = Literal[
    "summary",
    "requirements",
    "elaboration",
    "methods",
    "formulas",
    "tables_and_values",
    "limitations",
    "comparison",
    "edition_changes",
    "sources",
]
AnswerStatus = Literal[
    "complete",
    "partial",
    "abstained",
    "clarification",
    "failed",
]
_SECTION_INDEX = {
    kind: index for index, kind in enumerate(get_args(SectionKind))
}


class EmptyAdmission(Exception):
    """В области нет допущенных документов, запрос не исполняется."""


class QueryScope(StrictModel):
    """Область, которую сервер зафиксировал для одного запроса.

    documents — явный выбор. all_available — каталог допуска,
    requested_document_ids при этом пуст.
    """

    mode: ScopeMode
    requested_document_ids: list[NonEmptyStr]
    admitted_document_ids: list[NonEmptyStr]
    corpus_snapshot_id: NonEmptyStr
    user_id: NonEmptyStr
    recent_pair_message_ids: list[NonEmptyStr] = Field(
        default_factory=list,
        max_length=4,
    )
    context_card_revision: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _scope(self) -> Self:
        _ensure_unique(
            self.requested_document_ids,
            "requested_document_ids",
        )
        _ensure_unique(
            self.admitted_document_ids,
            "admitted_document_ids",
        )
        _ensure_unique(
            self.recent_pair_message_ids,
            "recent_pair_message_ids",
        )
        if len(self.recent_pair_message_ids) % 2 != 0:
            raise ValueError(
                "recent_pair_message_ids содержит пары идентификаторов"
            )
        if self.mode == "all_available" and self.requested_document_ids:
            raise ValueError(
                "при all_available requested_document_ids пуст"
            )
        if self.mode != "documents":
            return self
        requested = set(self.requested_document_ids)
        outside = [
            item
            for item in self.admitted_document_ids
            if item not in requested
        ]
        if outside:
            raise ValueError("admitted_document_ids вне выбора")
        return self


class RecentPair(StrictModel):
    """Подтверждённая пара основного чата.

    В запрос входят не больше двух таких пар.
    """

    question_message_id: NonEmptyStr
    answer_message_id: NonEmptyStr
    question_text: NonEmptyStr
    answer_text: NonEmptyStr


class SubQuery(StrictModel):
    """Один поисковый аспект конденсатора."""

    subquery_id: NonEmptyStr
    order_index: int = Field(ge=0)
    aspect: NonEmptyStr
    semantic_query: NonEmptyStr
    lexical_terms: list[NonEmptyStr] = Field(default_factory=list)


class CondensedQuery(StrictModel):
    """Самостоятельная формулировка вопроса и 1–5 аспектов.

    lexical_terms пишутся в трассу. В поиск BM25 они идут с v4.
    """

    condensed_question: NonEmptyStr
    subqueries: list[SubQuery] = Field(min_length=1, max_length=5)
    answered_in_history: NonEmptyStr | None = None

    @model_validator(mode="after")
    def _aspects(self) -> Self:
        _ensure_unique(
            [item.subquery_id for item in self.subqueries],
            "subqueries",
        )
        indexes = [item.order_index for item in self.subqueries]
        if sorted(indexes) != list(range(len(indexes))):
            raise ValueError(
                "order_index подвопросов — 0..n-1 без пропусков"
            )
        return self


class VersionMember(StrictModel):
    """Редакция документа внутри группы применимости."""

    document_id: NonEmptyStr
    version_id: NonEmptyStr


class VersionGroup(StrictModel):
    """Группа редакций одного основания применимости."""

    group_id: NonEmptyStr
    label: NonEmptyStr
    basis: VersionBasis
    members: list[VersionMember]

    @model_validator(mode="after")
    def _one_edition(self) -> Self:
        _ensure_unique(
            [item.document_id for item in self.members],
            "members",
        )
        return self


class VersionScope(StrictModel):
    """Группы редакций ответа.

    «Последняя загруженная» редакция группой не выбирается.
    """

    scope_id: NonEmptyStr
    groups: list[VersionGroup] = Field(min_length=1)
    warnings: list[NonEmptyStr] = Field(default_factory=list)

    @model_validator(mode="after")
    def _groups(self) -> Self:
        _ensure_unique(
            [item.group_id for item in self.groups],
            "groups",
        )
        return self


class QuoteSpan(StrictModel):
    """Полуоткрытый срез цитаты внутри одного сегмента."""

    segment_index: int = Field(ge=0)
    start: int = Field(ge=0)
    end: int = Field(ge=1)

    @model_validator(mode="after")
    def _range(self) -> Self:
        if self.end <= self.start:
            raise ValueError("срез цитаты полуоткрытый и непустой")
        return self


class Evidence(StrictModel):
    """Доказательство этого запроса.

    quote — подстрока текста элемента, не чанка.
    """

    evidence_id: NonEmptyStr
    subquery_id: NonEmptyStr
    document_id: NonEmptyStr
    version_id: NonEmptyStr
    snapshot_id: NonEmptyStr
    language: Language
    element_id: NonEmptyStr
    source_locations: list[NonEmptyStr] = Field(min_length=1)
    quote: NonEmptyStr
    spans: list[QuoteSpan] = Field(min_length=1)
    role: EvidenceRole
    object_id: NonEmptyStr | None = None
    term_id: NonEmptyStr | None = None

    @model_validator(mode="after")
    def _locations(self) -> Self:
        _ensure_unique(self.source_locations, "source_locations")
        return self


class Claim(StrictModel):
    """Проверяемое утверждение с опорой на Evidence этого запроса."""

    claim_id: NonEmptyStr
    subquery_id: NonEmptyStr
    statement: NonEmptyStr
    claim_kind: ClaimKind
    supporting_evidence_ids: list[NonEmptyStr] = Field(min_length=1)
    conflicting_evidence_ids: list[NonEmptyStr] = Field(
        default_factory=list,
    )
    conditions: NonEmptyStr | None = None

    @model_validator(mode="after")
    def _evidence_roles(self) -> Self:
        _ensure_unique(
            self.supporting_evidence_ids,
            "supporting_evidence_ids",
        )
        _ensure_unique(
            self.conflicting_evidence_ids,
            "conflicting_evidence_ids",
        )
        overlap = set(self.supporting_evidence_ids) & set(
            self.conflicting_evidence_ids
        )
        if overlap:
            raise ValueError(
                "доказательство не может быть и опорой, и конфликтом"
            )
        return self


class Citation(StrictModel):
    """Карточка источника. evidence_id принадлежит тому же ответу."""

    citation_id: NonEmptyStr
    evidence_id: NonEmptyStr
    designation: NonEmptyStr
    printed_path: NonEmptyStr
    locator_label: NonEmptyStr
    edition_label: NonEmptyStr | None = None


class Gap(StrictModel):
    """Явный пробел ответа. Норма по нему не достраивается."""

    gap_id: NonEmptyStr
    reason: GapReason
    description: NonEmptyStr
    subquery_id: NonEmptyStr | None = None


class AnswerSection(StrictModel):
    """Непустой раздел шаблона ответа."""

    kind: SectionKind
    text: NonEmptyStr
    claim_ids: list[NonEmptyStr] = Field(default_factory=list)


class AnswerPayload(StrictModel):
    """Ответ сервиса запросов.

    Хранит формулировку, по которой шёл поиск.

    clarification зарезервирован до v9 и в сообщение чата не пишется.
    """

    answer_id: NonEmptyStr
    status: AnswerStatus
    condensed_query: CondensedQuery
    version_scope: VersionScope
    corpus_snapshot_id: NonEmptyStr
    evidence: list[Evidence] = Field(default_factory=list)
    claims: list[Claim] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)
    sections: list[AnswerSection] = Field(default_factory=list)
    gaps: list[Gap] = Field(default_factory=list)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        _check_answer(self)
        return self


class QueryRequest(StrictModel):
    """Запрос к сервису нормативных запросов.

    Сервис запросов не читает хранилище чатов: карточку и
    не больше двух пар передаёт сервис чатов.
    """

    request_id: NonEmptyStr
    question: NonEmptyStr
    query_scope: QueryScope
    recent_pairs: list[RecentPair] = Field(
        default_factory=list,
        max_length=2,
    )
    context_card: ContextCard | None = None

    @model_validator(mode="after")
    def _context(self) -> Self:
        ids: list[str] = []
        for pair in self.recent_pairs:
            ids.append(pair.question_message_id)
            ids.append(pair.answer_message_id)
        if ids != self.query_scope.recent_pair_message_ids:
            raise ValueError("recent_pairs не совпадают с query_scope")
        card = self.context_card
        revision = self.query_scope.context_card_revision
        if card is None and revision is not None:
            raise ValueError("ревизия карточки без карточки")
        if card is not None and revision != card.revision:
            raise ValueError(
                "ревизия карточки не совпадает с context_card"
            )
        return self


def ensure_executable(scope: QueryScope) -> None:
    """Отклонить запрос с пустым допуском."""
    if not scope.admitted_document_ids:
        raise EmptyAdmission(
            "пустой admitted_document_ids запрос не исполняет"
        )


def ensure_answer_in_scope(
    scope: QueryScope,
    payload: AnswerPayload,
) -> None:
    """Сверить ответ с допуском и снимком корпуса запроса."""
    if payload.corpus_snapshot_id != scope.corpus_snapshot_id:
        raise ValueError(
            "corpus_snapshot_id ответа не совпадает с запросом"
        )
    admitted = set(scope.admitted_document_ids)
    for item in payload.evidence:
        if item.document_id not in admitted:
            raise ValueError("Evidence вне admitted_document_ids")


def _version_pairs(scope: VersionScope) -> set[tuple[str, str]]:
    pairs: set[tuple[str, str]] = set()
    for group in scope.groups:
        for member in group.members:
            pairs.add((member.document_id, member.version_id))
    return pairs


def _check_sections(
    sections: list[AnswerSection],
    claim_ids: set[str],
) -> None:
    indexes = [_SECTION_INDEX[item.kind] for item in sections]
    if len(indexes) != len(set(indexes)):
        raise ValueError("раздел ответа повторяется")
    if indexes != sorted(indexes):
        raise ValueError("разделы ответа нарушают порядок шаблона")
    for section in sections:
        _ensure_unique(section.claim_ids, "claim_ids")
        unknown = [
            item for item in section.claim_ids if item not in claim_ids
        ]
        if unknown:
            raise ValueError("раздел ссылается на чужой Claim")


def _check_answer(payload: AnswerPayload) -> None:
    _ensure_unique(
        [item.evidence_id for item in payload.evidence],
        "evidence",
    )
    _ensure_unique(
        [item.claim_id for item in payload.claims],
        "claims",
    )
    _ensure_unique(
        [item.citation_id for item in payload.citations],
        "citations",
    )
    _ensure_unique(
        [item.gap_id for item in payload.gaps],
        "gaps",
    )
    aspects = {
        item.subquery_id
        for item in payload.condensed_query.subqueries
    }
    evidence_ids = {item.evidence_id for item in payload.evidence}
    editions = _version_pairs(payload.version_scope)
    for item in payload.evidence:
        if item.subquery_id not in aspects:
            raise ValueError("Evidence ссылается на чужой подвопрос")
        pair = (item.document_id, item.version_id)
        if pair not in editions:
            raise ValueError("редакция Evidence вне VersionScope")
    for claim in payload.claims:
        if claim.subquery_id not in aspects:
            raise ValueError("Claim ссылается на чужой подвопрос")
        linked = (
            claim.supporting_evidence_ids
            + claim.conflicting_evidence_ids
        )
        if any(item not in evidence_ids for item in linked):
            raise ValueError("Claim ссылается на чужое Evidence")
    for citation in payload.citations:
        if citation.evidence_id not in evidence_ids:
            raise ValueError("Citation ссылается на чужое Evidence")
    for gap in payload.gaps:
        if (
            gap.subquery_id is not None
            and gap.subquery_id not in aspects
        ):
            raise ValueError("Gap ссылается на чужой подвопрос")
    claim_ids = {item.claim_id for item in payload.claims}
    _check_sections(payload.sections, claim_ids)
