"""Межзаписочные проверки блока A."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence

from neuro_reliability.models.block_a import Document
from neuro_reliability.models.block_a import DocumentMetadata
from neuro_reliability.models.block_a import DocumentVersion
from neuro_reliability.models.block_a import FieldEvidence
from neuro_reliability.models.block_a import Organization
from neuro_reliability.models.block_a import ParsingRun
from neuro_reliability.models.block_a import SourceArtifact
from neuro_reliability.models.selectors import ImageSelector
from neuro_reliability.models.selectors import PdfSelector
from neuro_reliability.models.selectors import TextSelector
from neuro_reliability.models.selectors import XlsxSelector
from neuro_reliability.models.snapshot import SnapshotManifest
from neuro_reliability.validators.catalog import Catalog
from neuro_reliability.validators.context import ValidationContext
from neuro_reliability.validators.intervals import chronology
from neuro_reliability.validators.intervals import intersects
from neuro_reliability.validators.intervals import interval_of
from neuro_reliability.validators.issues import IssueLog
from neuro_reliability.validators.pointers import document_paths
from neuro_reliability.validators.pointers import dump_record
from neuro_reliability.validators.pointers import metadata_paths
from neuro_reliability.validators.pointers import organization_paths
from neuro_reliability.validators.pointers import pointer_exists
from neuro_reliability.validators.pointers import version_paths

_DATE_PAIRS = (
    (
        "effective_date",
        "termination_date",
        "вступления и прекращения",
    ),
    (
        "adoption_date",
        "publication_date",
        "принятия и публикации",
    ),
)
_BLOCKING = frozenset({"suspended", "withdrawn", "superseded", "expired"})
_AUTO_METHODS = frozenset({"normalized", "derived"})


def check_references(
    catalog: Catalog,
    manifest: SnapshotManifest | None,
    log: IssueLog,
) -> None:
    """A02: ссылки, уникальность и предшественники."""
    _versions(catalog, log)
    _metadata_refs(catalog, log)
    _locations(catalog, log)
    _runs(catalog, log)
    _elements(catalog, log)
    _annotations(catalog, log)
    _references(catalog, log)
    _amendments(catalog, log)
    _manifest(catalog, manifest, log)
    _cycles(catalog, log)


def check_chronology(catalog: Catalog, log: IssueLog) -> None:
    """A05: конфликт или неустановленный порядок дат."""
    for version in catalog.versions.values():
        for earlier_name, later_name, label in _DATE_PAIRS:
            earlier = getattr(version, earlier_name)
            later = getattr(version, later_name)
            if earlier is None or later is None:
                continue
            order = chronology(earlier, later)
            if order == "established":
                continue
            severity = "error" if order == "conflict" else "warning"
            if order == "conflict":
                text = f"конфликт хронологии {label}"
            else:
                text = f"порядок дат {label} не установлен, обе даты сохранены"
            log.add(
                "A05",
                severity,
                text,
                version.version_id,
                "/" + earlier_name,
            )


def check_status(catalog: Catalog, log: IssueLog) -> None:
    """A06: локаторы статуса и конфликт в одной области."""
    for version in catalog.versions.values():
        for index, assertion in enumerate(version.status_assertions):
            for loc in assertion.source_locations:
                if loc not in catalog.locations:
                    log.add(
                        "A06",
                        "error",
                        "у статуса нет существующего локатора",
                        version.version_id,
                        f"/status_assertions/{index}",
                    )
            if assertion.jurisdiction == "UNKNOWN":
                log.add(
                    "A06",
                    "info",
                    "UNKNOWN не удовлетворяет запросу области",
                    version.version_id,
                    f"/status_assertions/{index}/jurisdiction",
                )
        _status_conflict(version, log)


def check_evidence(catalog: Catalog, log: IssueLog) -> None:
    """A07: указатели и покрытие принятых реквизитов."""
    for document in catalog.documents.values():
        _cover(
            document,
            document.document_id,
            document.provenance,
            document_paths(document),
            catalog,
            log,
        )
    for version in catalog.versions.values():
        _cover(
            version,
            version.version_id,
            version.provenance,
            version_paths(version),
            catalog,
            log,
        )
    for metadata in catalog.metadata.values():
        _cover(
            metadata,
            metadata.version_id,
            metadata.provenance,
            metadata_paths(metadata),
            catalog,
            log,
        )
    for organization in catalog.organizations.values():
        _cover(
            organization,
            organization.organization_id,
            organization.provenance,
            organization_paths(organization),
            catalog,
            log,
        )


def check_files(
    catalog: Catalog,
    context: ValidationContext,
    log: IssueLog,
) -> None:
    """A09, A10, A12–A16: байты, пути, координаты, запуски."""
    _bytes_and_keys(catalog, context, log)
    _edition_keys(catalog, log)
    _coordinates(catalog, context, log)
    _extraction(catalog, log)
    _upstream(catalog, log)


def check_traces(
    catalog: Catalog,
    context: ValidationContext,
    log: IssueLog,
) -> None:
    """A17 и A19: запуски доказательств и снимки настроек."""
    _field_runs(catalog, log)
    _snapshots(catalog, context, log)


def check_admission(
    catalog: Catalog,
    context: ValidationContext,
    log: IssueLog,
) -> None:
    """Допуск: ошибка, если оригинал не подтверждён."""
    admitted = context.admitted_artifact_ids
    if admitted is None:
        return
    for artifact in catalog.artifacts.values():
        if artifact.kind != "original":
            continue
        if artifact.artifact_id in admitted:
            continue
        log.add(
            "ADMISSION",
            "error",
            "нет подтверждённого допуска оригинала",
            artifact.artifact_id,
        )


def _versions(catalog: Catalog, log: IssueLog) -> None:
    for version in catalog.versions.values():
        if version.document_id not in catalog.documents:
            log.add(
                "A02",
                "error",
                "редакция ссылается на неизвестный документ",
                version.version_id,
                "/document_id",
            )
        _missing_locations(
            log,
            version.edition_evidence,
            version.version_id,
            "/edition_evidence",
            catalog,
        )
        predecessor_id = version.predecessor_version_id
        if predecessor_id is None:
            continue
        predecessor = catalog.versions.get(predecessor_id)
        if predecessor is None:
            log.add(
                "A02",
                "error",
                "предшественник не найден",
                version.version_id,
                "/predecessor_version_id",
            )
            continue
        if predecessor.document_id != version.document_id:
            log.add(
                "A02",
                "error",
                "предшественник принадлежит другому документу",
                version.version_id,
                "/predecessor_version_id",
            )


def _cycles(catalog: Catalog, log: IssueLog) -> None:
    reported: set[str] = set()
    for start in catalog.versions:
        seen: list[str] = []
        current: str | None = start
        while current is not None:
            if current in seen:
                anchor = current if current not in reported else start
                if anchor not in reported:
                    log.add(
                        "A02",
                        "error",
                        "цикл предшественников",
                        anchor,
                        "/predecessor_version_id",
                    )
                    reported.add(anchor)
                break
            seen.append(current)
            version = catalog.versions.get(current)
            if version is None:
                break
            current = version.predecessor_version_id


def _metadata_refs(catalog: Catalog, log: IssueLog) -> None:
    for metadata in catalog.metadata.values():
        if metadata.version_id not in catalog.versions:
            log.add(
                "A02",
                "error",
                "паспорт ссылается на неизвестную редакцию",
                metadata.version_id,
                "/version_id",
            )
        for role in metadata.organizations:
            if role.organization_id not in catalog.organizations:
                log.add(
                    "A02",
                    "error",
                    "роль ссылается на неизвестную организацию",
                    metadata.version_id,
                    "/organizations",
                )
        for code in metadata.classification_codes:
            _missing_locations(
                log,
                code.source_locations,
                metadata.version_id,
                "/classification_codes",
                catalog,
            )


def _locations(catalog: Catalog, log: IssueLog) -> None:
    for location in catalog.locations.values():
        if location.artifact_id not in catalog.artifacts:
            log.add(
                "A02",
                "error",
                "локатор ссылается на неизвестный артефакт",
                location.location_id,
                "/artifact_id",
            )
        for upstream_id in location.upstream_location_ids:
            if upstream_id not in catalog.locations:
                log.add(
                    "A02",
                    "error",
                    "upstream указывает на неизвестную позицию",
                    location.location_id,
                    "/upstream_location_ids",
                )


def _runs(catalog: Catalog, log: IssueLog) -> None:
    for extraction in catalog.extraction_runs.values():
        if extraction.input_artifact_id not in catalog.artifacts:
            log.add(
                "A02",
                "error",
                "извлечение ссылается на неизвестный вход",
                extraction.extraction_run_id,
                "/input_artifact_id",
            )
    for parsing in catalog.parsing_runs.values():
        if parsing.version_id not in catalog.versions:
            log.add(
                "A02",
                "error",
                "разбор ссылается на неизвестную редакцию",
                parsing.parsing_run_id,
                "/version_id",
            )
        for artifact_id in parsing.input_artifact_ids:
            if artifact_id not in catalog.artifacts:
                log.add(
                    "A02",
                    "error",
                    "разбор ссылается на неизвестный вход",
                    parsing.parsing_run_id,
                    "/input_artifact_ids",
                )


def _elements(catalog: Catalog, log: IssueLog) -> None:
    for element in catalog.elements.values():
        if element.version_id not in catalog.versions:
            log.add(
                "A02",
                "error",
                "элемент ссылается на неизвестную редакцию",
                element.element_id,
                "/version_id",
            )
        if element.parsing_run_id not in catalog.parsing_runs:
            log.add(
                "A02",
                "error",
                "элемент ссылается на неизвестный запуск",
                element.element_id,
                "/parsing_run_id",
            )
        _missing_locations(
            log,
            element.source_locations,
            element.element_id,
            "/source_locations",
            catalog,
        )
        for annotation_id in element.annotation_ids:
            if annotation_id not in catalog.annotations:
                log.add(
                    "A02",
                    "error",
                    "элемент ссылается на неизвестную аннотацию",
                    element.element_id,
                    "/annotation_ids",
                )


def _annotations(catalog: Catalog, log: IssueLog) -> None:
    for annotation in catalog.annotations.values():
        if annotation.version_id not in catalog.versions:
            log.add(
                "A02",
                "error",
                "аннотация ссылается на неизвестную редакцию",
                annotation.annotation_id,
                "/version_id",
            )
        _missing_locations(
            log,
            annotation.source_locations,
            annotation.annotation_id,
            "/source_locations",
            catalog,
        )
        for reference_id in annotation.related_reference_ids:
            if reference_id not in catalog.references:
                log.add(
                    "A02",
                    "error",
                    "аннотация ссылается на неизвестную ссылку",
                    annotation.annotation_id,
                    "/related_reference_ids",
                )


def _references(catalog: Catalog, log: IssueLog) -> None:
    for reference in catalog.references.values():
        if reference.version_id not in catalog.versions:
            log.add(
                "A02",
                "error",
                "ссылка принадлежит неизвестной редакции",
                reference.reference_id,
                "/version_id",
            )
        if not _source_exists(
            catalog,
            reference.source_entity_type,
            reference.source_entity_id,
        ):
            log.add(
                "A02",
                "error",
                "источник ссылки не найден",
                reference.reference_id,
                "/source_entity_id",
            )
        _missing_locations(
            log,
            reference.source_locations,
            reference.reference_id,
            "/source_locations",
            catalog,
        )


def _amendments(catalog: Catalog, log: IssueLog) -> None:
    for amendment in catalog.amendments.values():
        if amendment.target_document_id not in catalog.documents:
            log.add(
                "A02",
                "error",
                "изменение ссылается на неизвестный документ",
                amendment.amendment_id,
                "/target_document_id",
            )
        _missing_locations(
            log,
            amendment.source_locations,
            amendment.amendment_id,
            "/source_locations",
            catalog,
        )
        for element_id in amendment.affected_element_ids:
            if element_id not in catalog.elements:
                log.add(
                    "A02",
                    "error",
                    "изменение ссылается на неизвестный элемент",
                    amendment.amendment_id,
                    "/affected_element_ids",
                )
        for annotation_id in amendment.annotation_ids:
            if annotation_id not in catalog.annotations:
                log.add(
                    "A02",
                    "error",
                    "изменение ссылается на неизвестную аннотацию",
                    amendment.amendment_id,
                    "/annotation_ids",
                )


def _manifest(
    catalog: Catalog,
    manifest: SnapshotManifest | None,
    log: IssueLog,
) -> None:
    if manifest is None:
        return
    if manifest.version_id not in catalog.versions:
        log.add(
            "A02",
            "error",
            "снимок ссылается на неизвестную редакцию",
            manifest.snapshot_id,
            "/version_id",
        )
    run = catalog.parsing_runs.get(manifest.parsing_run_id)
    if run is None:
        log.add(
            "A02",
            "error",
            "снимок ссылается на неизвестный запуск",
            manifest.snapshot_id,
            "/parsing_run_id",
        )
        return
    if run.version_id != manifest.version_id:
        log.add(
            "A02",
            "error",
            "запуск снимка относится к другой редакции",
            manifest.snapshot_id,
            "/parsing_run_id",
        )


def _status_conflict(version: DocumentVersion, log: IssueLog) -> None:
    assertions = version.status_assertions
    for index, left in enumerate(assertions):
        for right in assertions[index + 1 :]:
            if left.jurisdiction != right.jurisdiction:
                continue
            if left.jurisdiction == "UNKNOWN":
                continue
            pair = {left.status, right.status}
            blocked = "in_force" in pair and bool(pair & _BLOCKING)
            if not blocked:
                continue
            left_span = interval_of(left.as_of_date)
            right_span = interval_of(right.as_of_date)
            if not intersects(left_span, right_span):
                continue
            log.add(
                "A06",
                "warning",
                "однозначный статус заблокирован, оба сохранены",
                version.version_id,
                "/status_assertions",
            )
            return


def _cover(
    record: Document | DocumentVersion | DocumentMetadata | Organization,
    entity_id: str,
    provenance: Sequence[FieldEvidence],
    required: list[str],
    catalog: Catalog,
    log: IssueLog,
) -> None:
    dump = dump_record(record)
    covered = {item.path for item in provenance}
    for path in required:
        if path in covered:
            continue
        log.add(
            "A07",
            "error",
            "принятый реквизит без доказательства",
            entity_id,
            path,
        )
    for item in provenance:
        if not pointer_exists(dump, item.path):
            log.add(
                "A07",
                "error",
                "JSON Pointer не разрешается",
                entity_id,
                item.path,
            )
        _missing_locations(
            log,
            item.source_locations,
            entity_id,
            item.path,
            catalog,
            rule_id="A07",
            message="доказательство ссылается на неизвестную позицию",
        )


def _bytes_and_keys(
    catalog: Catalog,
    context: ValidationContext,
    log: IssueLog,
) -> None:
    for artifact in catalog.artifacts.values():
        raw = context.artifact_bytes.get(artifact.artifact_id)
        if raw is not None:
            digest = hashlib.sha256(raw).hexdigest()
            if digest != artifact.sha256 or len(raw) != artifact.byte_size:
                log.add(
                    "A09",
                    "error",
                    "хеш или размер байтов не совпал",
                    artifact.artifact_id,
                    "/sha256",
                )
        previous = context.registered_storage_keys.get(artifact.artifact_id)
        if previous is not None and previous != artifact.storage_key:
            log.add(
                "A09",
                "error",
                "storage_key существующего артефакта неизменяем",
                artifact.artifact_id,
                "/storage_key",
            )


def _edition_keys(catalog: Catalog, log: IssueLog) -> None:
    seen: dict[tuple[str, str], str] = {}
    for version in catalog.versions.values():
        if version.edition_key is None:
            continue
        key = (version.document_id, version.edition_key)
        if key in seen:
            log.add(
                "A10",
                "error",
                "повтор подтверждённого edition_key",
                version.version_id,
                "/edition_key",
            )
            continue
        seen[key] = version.version_id


def _coordinates(
    catalog: Catalog,
    context: ValidationContext,
    log: IssueLog,
) -> None:
    for location in catalog.locations.values():
        artifact = catalog.artifacts.get(location.artifact_id)
        if artifact is None:
            continue
        selector = location.selector
        if isinstance(selector, TextSelector):
            _text_range(
                catalog,
                context,
                log,
                location.location_id,
                artifact,
                selector,
            )
        elif isinstance(selector, PdfSelector):
            _pdf_box(
                context,
                log,
                location.location_id,
                artifact,
                selector,
            )
        elif isinstance(selector, XlsxSelector) and artifact.format == "xlsx":
            _xlsx_sheet(
                context,
                log,
                location.location_id,
                artifact,
                selector,
            )
        elif (
            isinstance(selector, ImageSelector) and artifact.format == "image"
        ):
            _image_box(
                context,
                log,
                location.location_id,
                artifact,
                selector,
            )


def _text_range(
    catalog: Catalog,
    context: ValidationContext,
    log: IssueLog,
    location_id: str,
    artifact: SourceArtifact,
    selector: TextSelector,
) -> None:
    raw = context.artifact_bytes.get(artifact.artifact_id)
    if raw is None:
        return
    text = _decode(artifact, raw)
    if text is None:
        log.add(
            "A12",
            "error",
            "текст артефакта не декодируется",
            location_id,
        )
        return
    if selector.end > len(text):
        log.add(
            "A12",
            "error",
            "конец диапазона за концом текста",
            location_id,
            "/selector/end",
        )
        return
    snippet = text[selector.start : selector.end]
    for element in catalog.elements.values():
        for segment in element.segments:
            if segment.source_location_id != location_id:
                continue
            if segment.text != snippet:
                log.add(
                    "A12",
                    "error",
                    "срез не равен дословному тексту",
                    element.element_id,
                    "/text",
                    [location_id],
                )


def _pdf_box(
    context: ValidationContext,
    log: IssueLog,
    location_id: str,
    artifact: SourceArtifact,
    selector: PdfSelector,
) -> None:
    geometry = context.pdf_geometry.get(artifact.artifact_id)
    if geometry is None:
        return
    if selector.page_index >= len(geometry.pages):
        log.add(
            "A13",
            "error",
            "page_index вне числа страниц",
            location_id,
            "/selector/page_index",
        )
        return
    if selector.box is None:
        return
    page = geometry.pages[selector.page_index]
    x0, y0, x1, y1 = selector.box
    inside = 0 <= x0 and 0 <= y0 and x1 <= page.width and y1 <= page.height
    if not inside:
        log.add(
            "A13",
            "error",
            "box вне CropBox",
            location_id,
            "/selector/box",
        )


def _xlsx_sheet(
    context: ValidationContext,
    log: IssueLog,
    location_id: str,
    artifact: SourceArtifact,
    selector: XlsxSelector,
) -> None:
    geometry = context.xlsx_geometry.get(artifact.artifact_id)
    if geometry is None:
        return
    names = geometry.sheet_names
    if selector.sheet_index >= len(names):
        log.add(
            "A14",
            "error",
            "sheet_index вне книги",
            location_id,
            "/selector/sheet_index",
        )
        return
    if names[selector.sheet_index] != selector.sheet_name:
        log.add(
            "A14",
            "error",
            "имя листа не совпало с индексом",
            location_id,
            "/selector/sheet_name",
        )


def _image_box(
    context: ValidationContext,
    log: IssueLog,
    location_id: str,
    artifact: SourceArtifact,
    selector: ImageSelector,
) -> None:
    geometry = context.image_geometry.get(artifact.artifact_id)
    if geometry is None or selector.box is None:
        return
    _x0, _y0, x1, y1 = selector.box
    if x1 > geometry.width or y1 > geometry.height:
        log.add(
            "A14",
            "error",
            "box вне растра",
            location_id,
            "/selector/box",
        )


def _extraction(catalog: Catalog, log: IssueLog) -> None:
    for extraction in catalog.extraction_runs.values():
        artifact = catalog.artifacts.get(extraction.input_artifact_id)
        if artifact is not None and artifact.kind != "original":
            log.add(
                "A15",
                "error",
                "вход ExtractionRun — оригинал",
                extraction.extraction_run_id,
                "/input_artifact_id",
            )
    for link in catalog.version_artifacts:
        artifact = catalog.artifacts.get(link.artifact_id)
        if artifact is not None and artifact.kind != "original":
            log.add(
                "A15",
                "error",
                "с редакцией связывается оригинал",
                link.version_id,
                "/artifact_id",
            )
        if link.version_id not in catalog.versions:
            log.add(
                "A02",
                "error",
                "связь ссылается на неизвестную редакцию",
                link.version_id,
            )
        if link.artifact_id not in catalog.artifacts:
            log.add(
                "A02",
                "error",
                "связь ссылается на неизвестный артефакт",
                link.artifact_id,
            )
        _missing_locations(
            log,
            link.association_evidence,
            link.version_id,
            "/association_evidence",
            catalog,
        )
    primaries: dict[str, list[str]] = {}
    outputs: dict[str, list[SourceArtifact]] = {}
    for artifact in catalog.artifacts.values():
        for version_id in _output_versions(artifact, catalog):
            outputs.setdefault(version_id, []).append(artifact)
            if artifact.derivation_role == "primary":
                primaries.setdefault(version_id, []).append(
                    artifact.artifact_id
                )
    for version_id, tied in outputs.items():
        primary_ids = [
            item.artifact_id
            for item in tied
            if item.derivation_role == "primary"
        ]
        if len(primary_ids) != 1:
            log.add(
                "A15",
                "error",
                "у редакции ровно один primary",
                version_id,
            )
    for parsing in catalog.parsing_runs.values():
        originals = _linked_originals(parsing.version_id, catalog)
        for artifact_id in parsing.input_artifact_ids:
            artifact = catalog.artifacts.get(artifact_id)
            if artifact is None:
                continue
            if not _input_belongs(artifact, originals, catalog):
                log.add(
                    "A15",
                    "error",
                    "вход разбора не принадлежит редакции запуска",
                    parsing.parsing_run_id,
                    "/input_artifact_ids",
                )
        owned = primaries.get(parsing.version_id, [])
        if len(owned) != 1:
            continue
        if owned[0] in parsing.input_artifact_ids:
            continue
        log.add(
            "A15",
            "error",
            "парсер читает primary",
            parsing.parsing_run_id,
            "/input_artifact_ids",
        )


def _upstream(catalog: Catalog, log: IssueLog) -> None:
    for location in catalog.locations.values():
        if not location.upstream_location_ids:
            continue
        artifact = catalog.artifacts.get(location.artifact_id)
        if artifact is None:
            continue
        if artifact.kind != "extraction_output":
            log.add(
                "A16",
                "error",
                "upstream допустим у выхода извлечения",
                location.location_id,
                "/upstream_location_ids",
            )
            continue
        run_id = artifact.extraction_run_id
        run = None if run_id is None else catalog.extraction_runs.get(run_id)
        if run is None:
            continue
        for upstream_id in location.upstream_location_ids:
            upstream = catalog.locations.get(upstream_id)
            if upstream is None:
                continue
            if upstream.artifact_id != run.input_artifact_id:
                log.add(
                    "A16",
                    "error",
                    "upstream ведёт к оригиналу другого запуска",
                    location.location_id,
                    "/upstream_location_ids",
                )
        if _upstream_cycle(location.location_id, catalog):
            log.add(
                "A16",
                "error",
                "цикл upstream",
                location.location_id,
                "/upstream_location_ids",
            )


def _field_runs(catalog: Catalog, log: IssueLog) -> None:
    for version in catalog.versions.values():
        _evidence_runs(
            catalog,
            log,
            version.provenance,
            version.version_id,
            version.version_id,
            None,
        )
    for metadata in catalog.metadata.values():
        _evidence_runs(
            catalog,
            log,
            metadata.provenance,
            metadata.version_id,
            metadata.version_id,
            None,
        )
    for document in catalog.documents.values():
        _evidence_runs(
            catalog,
            log,
            document.provenance,
            document.document_id,
            None,
            document.document_id,
        )


def _snapshots(
    catalog: Catalog,
    context: ValidationContext,
    log: IssueLog,
) -> None:
    check_profiles = (
        context.require_snapshots or context.profile_snapshots is not None
    )
    check_configs = (
        context.require_snapshots
        or context.configuration_snapshots is not None
    )
    profiles = context.profile_snapshots or set()
    configs = context.configuration_snapshots or set()
    if check_profiles:
        for parsing in catalog.parsing_runs.values():
            if parsing.profile_sha256 not in profiles:
                log.add(
                    "A19",
                    "error",
                    "пакет неполон: нет снимка профиля",
                    parsing.parsing_run_id,
                    "/profile_sha256",
                )
            record = catalog.profiles.get(
                (parsing.profile_id, parsing.profile_version)
            )
            hashes_differ = (
                record is not None
                and record.resolved_sha256 != parsing.profile_sha256
            )
            if hashes_differ:
                log.add(
                    "A19",
                    "error",
                    "хеш профиля не совпал с запуском",
                    parsing.parsing_run_id,
                    "/profile_sha256",
                )
    if not check_configs:
        return
    for extraction in catalog.extraction_runs.values():
        if extraction.configuration_sha256 not in configs:
            log.add(
                "A19",
                "error",
                "пакет неполон: нет снимка настроек извлечения",
                extraction.extraction_run_id,
                "/configuration_sha256",
            )


def _evidence_runs(
    catalog: Catalog,
    log: IssueLog,
    provenance: Sequence[FieldEvidence],
    entity_id: str,
    owner_version_id: str | None,
    document_id: str | None,
) -> None:
    for item in provenance:
        if item.method in _AUTO_METHODS and item.parsing_run_id is None:
            log.add(
                "A17",
                "error",
                "автоматический вывод требует parsing_run_id",
                entity_id,
                item.path,
            )
        if item.parsing_run_id is None:
            continue
        run = catalog.parsing_runs.get(item.parsing_run_id)
        if run is None:
            log.add(
                "A17",
                "error",
                "запуск доказательства не найден",
                entity_id,
                item.path,
            )
            continue
        if owner_version_id is not None and run.version_id != owner_version_id:
            log.add(
                "A17",
                "error",
                "запуск доказательства другой редакции",
                entity_id,
                item.path,
            )
        if document_id is not None:
            version = catalog.versions.get(run.version_id)
            wrong = version is None or version.document_id != document_id
            if wrong:
                log.add(
                    "A17",
                    "error",
                    "запуск доказательства другого документа",
                    entity_id,
                    item.path,
                )
        for loc_id in item.source_locations:
            if not _visible_to_run(loc_id, run, catalog):
                log.add(
                    "A17",
                    "error",
                    "позиция доказательства вне входов запуска",
                    entity_id,
                    item.path,
                    [loc_id],
                )


def _source_exists(catalog: Catalog, kind: str, entity_id: str) -> bool:
    if kind == "version":
        return entity_id in catalog.versions
    if kind == "element":
        return entity_id in catalog.elements
    if kind == "annotation":
        return entity_id in catalog.annotations
    if kind == "amendment":
        return entity_id in catalog.amendments
    return False


def _missing_locations(
    log: IssueLog,
    locations: Sequence[str],
    entity_id: str,
    field_path: str,
    catalog: Catalog,
    rule_id: str = "A02",
    message: str = "ссылка на неизвестную позицию",
) -> None:
    for loc_id in locations:
        if loc_id in catalog.locations:
            continue
        log.add(rule_id, "error", message, entity_id, field_path)


def _decode(artifact: SourceArtifact, raw: bytes) -> str | None:
    encoding = artifact.encoding
    if encoding == "utf-8":
        codec = "utf-8"
    elif encoding == "utf-8-sig":
        codec = "utf-8-sig"
    elif encoding == "windows-1251":
        codec = "cp1251"
    else:
        return None
    try:
        return raw.decode(codec)
    except UnicodeDecodeError:
        return None


def _linked_originals(version_id: str, catalog: Catalog) -> set[str]:
    return {
        link.artifact_id
        for link in catalog.version_artifacts
        if link.version_id == version_id
    }


def _output_versions(artifact: SourceArtifact, catalog: Catalog) -> set[str]:
    if artifact.kind != "extraction_output":
        return set()
    if artifact.extraction_run_id is None:
        return set()
    run = catalog.extraction_runs.get(artifact.extraction_run_id)
    if run is None:
        return set()
    found: set[str] = set()
    for link in catalog.version_artifacts:
        if link.artifact_id == run.input_artifact_id:
            found.add(link.version_id)
    return found


def _input_belongs(
    artifact: SourceArtifact,
    originals: set[str],
    catalog: Catalog,
) -> bool:
    if artifact.kind == "original":
        return artifact.artifact_id in originals
    if artifact.extraction_run_id is None:
        return False
    run = catalog.extraction_runs.get(artifact.extraction_run_id)
    if run is None:
        return False
    return run.input_artifact_id in originals


def _upstream_cycle(start: str, catalog: Catalog) -> bool:
    visiting: set[str] = set()
    visited: set[str] = set()

    def walk(node: str) -> bool:
        if node in visiting:
            return True
        if node in visited:
            return False
        visiting.add(node)
        location = catalog.locations.get(node)
        upstreams: tuple[str, ...] = ()
        if location is not None:
            upstreams = tuple(location.upstream_location_ids)
        for nxt in upstreams:
            if walk(nxt):
                return True
        visiting.remove(node)
        visited.add(node)
        return False

    return walk(start)


def _visible_to_run(
    location_id: str,
    run: ParsingRun,
    catalog: Catalog,
) -> bool:
    location = catalog.locations.get(location_id)
    if location is None:
        return False
    if location.artifact_id in run.input_artifact_ids:
        return True
    for other in catalog.locations.values():
        if other.artifact_id not in run.input_artifact_ids:
            continue
        if _reaches(other.location_id, location_id, catalog):
            return True
    return False


def _reaches(start: str, target: str, catalog: Catalog) -> bool:
    seen: set[str] = set()
    stack = [start]
    while stack:
        current = stack.pop()
        if current in seen:
            continue
        seen.add(current)
        location = catalog.locations.get(current)
        if location is None:
            continue
        if target in location.upstream_location_ids:
            return True
        stack.extend(location.upstream_location_ids)
    return False
