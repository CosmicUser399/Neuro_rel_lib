"""Записи и вложенные значения блока A."""

from __future__ import annotations

from typing import Literal
from typing import Self

from pydantic import Field
from pydantic import model_validator

from neuro_reliability.models.base import AbsoluteUri
from neuro_reliability.models.base import Instant
from neuro_reliability.models.base import JsonPointer
from neuro_reliability.models.base import Language
from neuro_reliability.models.base import MediaType
from neuro_reliability.models.base import NonEmptyStr
from neuro_reliability.models.base import Sha256
from neuro_reliability.models.base import StorageKey
from neuro_reliability.models.base import UndmModel
from neuro_reliability.models.base import _as_datetime
from neuro_reliability.models.partial_date import PartialDate
from neuro_reliability.models.selectors import ArtifactFormatName
from neuro_reliability.models.selectors import Selector

DocumentType = Literal[
    "GOST",
    "GOST_R",
    "ISO",
    "API",
    "FZ",
    "FNP",
    "MU",
    "PB",
    "RB",
    "SA",
    "OTHER",
    "UNKNOWN",
]
ArtifactKind = Literal["original", "extraction_output"]
DerivationRole = Literal["primary", "cross_check"]
EncodingName = Literal["utf-8", "utf-8-sig", "windows-1251"]
ClassificationSystem = Literal[
    "UDC",
    "OKS",
    "ICS",
    "OKSTU",
    "GROUP",
    "OTHER",
]
OrgRoleName = Literal[
    "issuer",
    "approving_body",
    "developer",
    "publisher",
    "other",
]
DocumentStatus = Literal[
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
EvidenceMethod = Literal[
    "verbatim",
    "normalized",
    "derived",
    "manual_transcription",
]
VersionRole = Literal[
    "official_text",
    "translation",
    "edition_copy",
    "supporting_evidence",
]

_TEXT_FORMATS = frozenset({"md", "txt", "html"})


def verbatim_text(value: str) -> str:
    """Вернуть дословное значение без нормализации.

    Поисковая нормализация и снятие разметки здесь
    не выполняются: их хранит отдельное представление.
    """
    return value


def _unique_languages(items: list[LocalizedText], field_name: str) -> None:
    seen: set[str] = set()
    for item in items:
        key = item.language.casefold()
        if key in seen:
            message = f"дубликат языковой метки в {field_name}"
            raise ValueError(message)
        seen.add(key)


class LocalizedText(UndmModel):
    """Текст с языковой меткой BCP 47."""

    language: Language
    text: NonEmptyStr


class FieldEvidence(UndmModel):
    """Доказательство значения по JSON Pointer."""

    path: JsonPointer
    source_locations: list[NonEmptyStr] = Field(min_length=1)
    method: EvidenceMethod
    parsing_run_id: NonEmptyStr | None = None


class OrganizationRole(UndmModel):
    """Роль организации в паспорте редакции."""

    organization_id: NonEmptyStr
    role: OrgRoleName


class ClassificationCode(UndmModel):
    """Код классификации со строковым значением."""

    classification_system: ClassificationSystem
    code: NonEmptyStr
    original_label: NonEmptyStr | None = None
    description: list[LocalizedText] = Field(default_factory=list)
    source_locations: list[NonEmptyStr] = Field(min_length=1)

    @model_validator(mode="after")
    def _label_and_descriptions(self) -> Self:
        if (
            self.classification_system == "OTHER"
            and self.original_label is None
        ):
            raise ValueError("OTHER требует original_label")
        _unique_languages(self.description, "description")
        return self


class StatusAssertion(UndmModel):
    """Наблюдение о статусе редакции."""

    status: DocumentStatus
    jurisdiction: NonEmptyStr
    as_of_date: PartialDate
    observed_at: Instant
    source_locations: list[NonEmptyStr] = Field(min_length=1)


class Document(UndmModel):
    """Стабильная идентичность нормативного произведения."""

    document_id: NonEmptyStr
    document_type: DocumentType
    original_designation: NonEmptyStr | None = None
    identity_authority: NonEmptyStr | None = None
    registry_identifier: NonEmptyStr | None = None
    created_at: Instant
    updated_at: Instant
    provenance: list[FieldEvidence] = Field(default_factory=list)

    @model_validator(mode="after")
    def _identity_and_time(self) -> Self:
        if (
            self.registry_identifier is not None
            and self.identity_authority is None
        ):
            raise ValueError(
                "registry_identifier требует identity_authority"
            )
        created = _as_datetime(self.created_at)
        updated = _as_datetime(self.updated_at)
        if updated < created:
            raise ValueError("updated_at раньше created_at")
        return self


class DocumentVersion(UndmModel):
    """Установленная редакция одного документа.

    Нормативные даты не копируются из created_at.
    """

    version_id: NonEmptyStr
    document_id: NonEmptyStr
    edition_label: NonEmptyStr | None = None
    edition_key: NonEmptyStr | None = None
    edition_evidence: list[NonEmptyStr]
    predecessor_version_id: NonEmptyStr | None = None
    creation_date: PartialDate | None = None
    revision_date: PartialDate | None = None
    adoption_date: PartialDate | None = None
    publication_date: PartialDate | None = None
    effective_date: PartialDate | None = None
    termination_date: PartialDate | None = None
    status_assertions: list[StatusAssertion] = Field(
        default_factory=list,
    )
    provenance: list[FieldEvidence] = Field(default_factory=list)

    @model_validator(mode="after")
    def _edition_link(self) -> Self:
        linked = (
            self.edition_key is not None
            or self.predecessor_version_id is not None
        )
        if linked and not self.edition_evidence:
            raise ValueError(
                "ключ редакции или предшественник "
                "требуют edition_evidence"
            )
        return self


class DocumentMetadata(UndmModel):
    """Паспорт одной редакции."""

    version_id: NonEmptyStr
    titles: list[LocalizedText] = Field(default_factory=list)
    abstracts: list[LocalizedText] = Field(default_factory=list)
    scope: list[LocalizedText] = Field(default_factory=list)
    classification_codes: list[ClassificationCode] = Field(
        default_factory=list,
    )
    organizations: list[OrganizationRole] = Field(
        default_factory=list,
    )
    publication_reference: NonEmptyStr | None = None
    provenance: list[FieldEvidence] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique_entries(self) -> Self:
        _unique_languages(self.titles, "titles")
        _unique_languages(self.abstracts, "abstracts")
        _unique_languages(self.scope, "scope")
        seen_codes: set[tuple[str, str, str]] = set()
        for code in self.classification_codes:
            if code.classification_system == "OTHER":
                label = code.original_label or ""
                code_key = ("OTHER", label, code.code)
            else:
                code_key = (code.classification_system, "", code.code)
            if code_key in seen_codes:
                raise ValueError("повтор классификационного кода")
            seen_codes.add(code_key)
        seen_roles: set[tuple[str, str]] = set()
        for role in self.organizations:
            role_key = (role.organization_id, role.role)
            if role_key in seen_roles:
                raise ValueError(
                    "повтор организации в той же роли"
                )
            seen_roles.add(role_key)
        return self


class Organization(UndmModel):
    """Организация со стабильным идентификатором."""

    organization_id: NonEmptyStr
    names: list[LocalizedText] = Field(min_length=1)
    registry_namespace: NonEmptyStr | None = None
    registry_identifier: NonEmptyStr | None = None
    provenance: list[FieldEvidence] = Field(min_length=1)

    @model_validator(mode="after")
    def _names_and_registry(self) -> Self:
        _unique_languages(self.names, "names")
        has_namespace = self.registry_namespace is not None
        has_identifier = self.registry_identifier is not None
        if has_namespace != has_identifier:
            raise ValueError(
                "registry_namespace и registry_identifier "
                "задаются вместе"
            )
        return self


class SourceArtifact(UndmModel):
    """Неизменяемая регистрация байтов источника."""

    artifact_id: NonEmptyStr
    kind: ArtifactKind
    derivation_role: DerivationRole | None = None
    format: ArtifactFormatName
    media_type: MediaType
    storage_key: StorageKey
    source_uri: AbsoluteUri | None = None
    sha256: Sha256
    byte_size: int
    encoding: EncodingName | None = None
    registered_at: Instant
    extraction_run_id: NonEmptyStr | None = None

    @model_validator(mode="after")
    def _format_branches(self) -> Self:
        if self.byte_size < 0:
            raise ValueError("byte_size неотрицателен")
        if self.kind == "original":
            if self.derivation_role is not None:
                raise ValueError("у original нет derivation_role")
            if self.extraction_run_id is not None:
                raise ValueError("у original нет extraction_run_id")
        elif self.derivation_role is None:
            raise ValueError(
                "extraction_output требует derivation_role"
            )
        elif self.extraction_run_id is None:
            raise ValueError(
                "extraction_output требует extraction_run_id"
            )
        textual = self.format in _TEXT_FORMATS
        if textual and self.encoding is None:
            raise ValueError("для md, txt и html нужна кодировка")
        if not textual and self.encoding is not None:
            raise ValueError(
                "кодировка задаётся только для md, txt и html"
            )
        return self


class SourceLocation(UndmModel):
    """Координаты внутри одного артефакта."""

    location_id: NonEmptyStr
    artifact_id: NonEmptyStr
    selector: Selector
    upstream_location_ids: list[NonEmptyStr] = Field(
        default_factory=list,
    )


class VersionArtifact(UndmModel):
    """Связь редакции, оригинала, языка и роли."""

    version_id: NonEmptyStr
    artifact_id: NonEmptyStr
    language: Language
    role: VersionRole
    association_evidence: list[NonEmptyStr] = Field(min_length=1)


class ExtractionRun(UndmModel):
    """Запуск конвертера, породивший выход."""

    extraction_run_id: NonEmptyStr
    input_artifact_id: NonEmptyStr
    extractor: NonEmptyStr
    extractor_version: NonEmptyStr
    configuration_sha256: Sha256
    completed_at: Instant


class ParsingRun(UndmModel):
    """Запуск разбора одной редакции."""

    parsing_run_id: NonEmptyStr
    version_id: NonEmptyStr
    input_artifact_ids: list[NonEmptyStr] = Field(min_length=1)
    parser_version: NonEmptyStr
    profile_id: NonEmptyStr
    profile_version: NonEmptyStr
    profile_sha256: Sha256
    completed_at: Instant

    @model_validator(mode="after")
    def _unique_inputs(self) -> Self:
        if len(set(self.input_artifact_ids)) != len(
            self.input_artifact_ids
        ):
            raise ValueError("input_artifact_ids содержит повтор")
        return self
