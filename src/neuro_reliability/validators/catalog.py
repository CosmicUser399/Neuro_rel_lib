"""Индекс записей пакета одной редакции."""

from __future__ import annotations

from collections.abc import Callable
from collections.abc import Sequence
from dataclasses import dataclass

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
from neuro_reliability.models.block_e import ParserProfile
from neuro_reliability.validators.issues import IssueLog


@dataclass
class Catalog:
    """Первые записи по идентификаторам. Повторы — ошибки A02."""

    documents: dict[str, Document]
    versions: dict[str, DocumentVersion]
    metadata: dict[str, DocumentMetadata]
    organizations: dict[str, Organization]
    artifacts: dict[str, SourceArtifact]
    locations: dict[str, SourceLocation]
    version_artifacts: tuple[VersionArtifact, ...]
    extraction_runs: dict[str, ExtractionRun]
    parsing_runs: dict[str, ParsingRun]
    elements: dict[str, StructuralElement]
    annotations: dict[str, Annotation]
    references: dict[str, DocumentReference]
    amendments: dict[str, DocumentAmendment]
    profiles: dict[tuple[str, str], ParserProfile]


def _take[T: UndmModel](
    records: Sequence[UndmModel],
    model: type[T],
    identity: Callable[[T], str],
    label: str,
    log: IssueLog,
) -> dict[str, T]:
    found: dict[str, T] = {}
    for record in records:
        if not isinstance(record, model):
            message = f"коллекция {label} содержит {type(record).__name__}"
            raise TypeError(message)
        key = identity(record)
        if key in found:
            log.add(
                "A02",
                "error",
                f"повтор идентификатора {label}",
                key,
            )
            continue
        found[key] = record
    return found


def build_catalog(
    collections: dict[str, Sequence[UndmModel]],
    log: IssueLog,
) -> Catalog:
    """Разобрать коллекции пакета в индекс."""

    def rows(name: str) -> Sequence[UndmModel]:
        return collections.get(name, ())

    version_rows = rows("version_artifacts")
    version_artifacts: list[VersionArtifact] = []
    seen_links: set[tuple[str, str, str, str]] = set()
    for record in version_rows:
        if not isinstance(record, VersionArtifact):
            raise TypeError("коллекция version_artifacts")
        link = (
            record.version_id,
            record.artifact_id,
            record.language,
            record.role,
        )
        if link in seen_links:
            log.add(
                "A02",
                "error",
                "повтор связи редакции и артефакта",
                record.version_id,
            )
            continue
        seen_links.add(link)
        version_artifacts.append(record)
    return Catalog(
        documents=_take(
            rows("documents"),
            Document,
            lambda item: item.document_id,
            "documents",
            log,
        ),
        versions=_take(
            rows("document_versions"),
            DocumentVersion,
            lambda item: item.version_id,
            "document_versions",
            log,
        ),
        metadata=_take(
            rows("document_metadata"),
            DocumentMetadata,
            lambda item: item.version_id,
            "document_metadata",
            log,
        ),
        organizations=_take(
            rows("organizations"),
            Organization,
            lambda item: item.organization_id,
            "organizations",
            log,
        ),
        artifacts=_take(
            rows("source_artifacts"),
            SourceArtifact,
            lambda item: item.artifact_id,
            "source_artifacts",
            log,
        ),
        locations=_take(
            rows("source_locations"),
            SourceLocation,
            lambda item: item.location_id,
            "source_locations",
            log,
        ),
        version_artifacts=tuple(version_artifacts),
        extraction_runs=_take(
            rows("extraction_runs"),
            ExtractionRun,
            lambda item: item.extraction_run_id,
            "extraction_runs",
            log,
        ),
        parsing_runs=_take(
            rows("parsing_runs"),
            ParsingRun,
            lambda item: item.parsing_run_id,
            "parsing_runs",
            log,
        ),
        elements=_take(
            rows("structural_elements"),
            StructuralElement,
            lambda item: item.element_id,
            "structural_elements",
            log,
        ),
        annotations=_take(
            rows("annotations"),
            Annotation,
            lambda item: item.annotation_id,
            "annotations",
            log,
        ),
        references=_take(
            rows("document_references"),
            DocumentReference,
            lambda item: item.reference_id,
            "document_references",
            log,
        ),
        amendments=_take(
            rows("document_amendments"),
            DocumentAmendment,
            lambda item: item.amendment_id,
            "document_amendments",
            log,
        ),
        profiles=_profiles(rows("parser_profiles"), log),
    )


def _profiles(
    records: Sequence[UndmModel],
    log: IssueLog,
) -> dict[tuple[str, str], ParserProfile]:
    found: dict[tuple[str, str], ParserProfile] = {}
    for record in records:
        if not isinstance(record, ParserProfile):
            raise TypeError("коллекция parser_profiles")
        key = (record.profile_id, record.profile_version)
        if key in found:
            log.add(
                "A02",
                "error",
                "повтор профиля",
                f"{record.profile_id}@{record.profile_version}",
            )
            continue
        found[key] = record
    return found
