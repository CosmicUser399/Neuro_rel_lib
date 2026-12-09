"""Схема операторского манифеста и контрольных вопросов."""

from __future__ import annotations

from typing import Literal
from typing import Self

from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from pydantic import model_validator

_STATUS = Literal[
    "draft",
    "adopted",
    "not_yet_effective",
    "in_force",
    "suspended",
    "withdrawn",
    "superseded",
    "expired",
    "unknown",
]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Profile(_Model):
    profile_id: str
    profile_version: str


class Extraction(_Model):
    extractor: str
    extractor_version: str
    configuration_file: str
    configuration_sha256: str


class Localized(_Model):
    language: str
    text: str
    locator: str


class ClassCode(_Model):
    classification_system: str
    code: str
    locator: str


class Passport(_Model):
    titles: list[Localized]
    abstracts: list[Localized]
    scope: list[Localized]
    classification_codes: list[ClassCode] = Field(
        default_factory=list,
    )


class Selector(_Model):
    kind: Literal["text", "pdf"]
    page_index: int | None = None
    printed_label: str | None = None

    @model_validator(mode="after")
    def _pdf_page(self) -> Self:
        if self.kind == "pdf" and self.page_index is None:
            raise ValueError("pdf-локатор требует page_index")
        if self.kind == "text" and (
            self.page_index is not None
            or self.printed_label is not None
        ):
            raise ValueError("text-локатор не задаёт страницу")
        return self


class Locator(_Model):
    locator_id: str
    artifact: str
    selector: Selector
    quote: str


class Artifact(_Model):
    path: str
    kind: Literal["original", "extraction_output"]
    derivation_role: Literal["primary", "cross_check"] | None = None
    format: Literal["pdf", "md", "txt"]
    media_type: str
    encoding: Literal["utf-8", "utf-8-sig", "windows-1251"] | None = (
        None
    )
    sha256: str
    byte_size: int
    registered_at: str


class Operation(_Model):
    order_index: int
    effective_date: dict[str, int] | None = None
    applicability_date: dict[str, int] | None = None
    applicability_conditions: str | None = None
    effective_locator: str | None = None
    applicability_locator: str | None = None
    operation_type: str | None = None


class ChangeNote(_Model):
    locator: str
    general_effective_date: dict[str, int] | None = None
    operations: list[Operation] = Field(default_factory=list)
    applicability_date: dict[str, int] | None = None
    applicability_conditions: str | None = None


class StatusAssertion(_Model):
    status: _STATUS
    jurisdiction: str
    as_of_date: dict[str, int]
    observed_at: str
    locator: str


class NegativeFixture(_Model):
    path: str
    purpose: str
    expect: str
    sha256: str
    byte_size: int


class Access(_Model):
    basis: str
    allow_storage: bool
    allow_extraction: bool
    send_to_provider: bool
    allow_indexing: bool
    show_fragment: bool
    audience_keys: list[str] = Field(min_length=1)
    status: Literal["confirmed", "unconfirmed", "revoked"]
    reviewed_at: str


class Manifest(_Model):
    schema_version: Literal["operator-manifest-v1"]
    document_key: str
    document_type: str
    original_designation: str
    identity_authority: str
    registry_identifier: str
    edition_key: str
    edition_label: str
    predecessor_edition_key: str | None = None
    language: str
    parser_profile: Profile
    extraction: Extraction
    passport: Passport
    dates: dict[str, dict[str, int]]
    date_evidence: dict[str, str]
    edition_evidence: list[str] = Field(min_length=1)
    page_map: str | None = None
    change_notes: list[ChangeNote] = Field(default_factory=list)
    status_assertions: list[StatusAssertion]
    locators: list[Locator] = Field(min_length=1)
    artifacts: list[Artifact] = Field(min_length=1)
    negative_fixtures: list[NegativeFixture] = Field(
        default_factory=list,
    )
    access: Access


class ConfirmedPage(_Model):
    quote: str
    page_index: int
    printed_label: str


class UnmappedQuote(_Model):
    quote: str


class PageMap(_Model):
    schema_version: Literal["page-map-v1"]
    confirmed: list[ConfirmedPage] = Field(min_length=1)
    unmapped: list[UnmappedQuote] = Field(min_length=1)


class Selection(_Model):
    designation: str
    edition_labels: list[str] = Field(min_length=1)


class Subquery(_Model):
    covered: bool
    designation: str | None = None
    edition_label: str | None = None
    printed_path: str | None = None
    topic: str | None = None
    date_role: str | None = None


class Provision(_Model):
    designation: str
    edition_label: str
    printed_path: str
    source: str
    quote: str
    status: str | None = None
    jurisdiction: str | None = None
    as_of: dict[str, int] | None = None
    resolution_status: str | None = None
    target_designation: str | None = None


class Gap(_Model):
    reason: str
    topic: str | None = None
    suggest_expand_selection: bool | None = None
    designation: str | None = None
    source: str | None = None
    quote: str | None = None
    jurisdiction: str | None = None
    as_of: dict[str, int] | None = None
    target_designation: str | None = None


class UserCondition(_Model):
    text: str
    source_message_id: str


class ExpectedDate(_Model):
    role: str
    year: int
    month: int
    day: int
    quote: str


class NormRef(_Model):
    designation: str
    edition_label: str
    printed_path: str
    source_message_id: str


class Parameter(_Model):
    name: str
    value: str
    source_message_id: str


class ContextCard(_Model):
    norms: list[NormRef]
    parameters: list[Parameter]


class Pair(_Model):
    question: str
    answer: str
    question_message_id: str
    answer_message_id: str


class CondenserComparison(_Model):
    without_condenser_misses: list[str] = Field(min_length=1)
    with_condenser_finds: list[str] = Field(min_length=1)


class Question(_Model):
    id: str
    category: str
    question: str
    selection: list[Selection] = Field(min_length=1)
    expected_status: Literal[
        "complete",
        "partial",
        "abstained",
        "clarification",
    ]
    expected_provisions: list[Provision]
    expected_gaps: list[Gap]
    expected_conditions: list[str | UserCondition]
    expected_exceptions: list[str]
    expected_subqueries: list[Subquery] | None = None
    lexical_terms: list[str] | None = None
    must_not_use: list[Provision] | None = None
    preceding_pairs: list[Pair] | None = None
    expected_context_card: ContextCard | None = None
    condensed_question_must_contain: list[str] | None = None
    condensed_question_must_not_contain: list[str] | None = None
    search_must_not_contain: list[str] | None = None
    condenser_comparison: CondenserComparison | None = None
    evidence_from_new_search_only: bool | None = None
    recent_pairs_limit: int | None = None
    answered_in_history: str | None = None
    expected_dates: list[ExpectedDate] | None = None
    as_of: dict[str, int] | None = None
    active_roles: list[str] | None = None
    inactive_roles: list[str] | None = None
    derivation: str | None = None
    reformulation_drops_prior_topic: bool | None = None


class QuestionFile(_Model):
    schema_version: Literal["golden-questions-v1"]
    questions: list[Question] = Field(min_length=17)
