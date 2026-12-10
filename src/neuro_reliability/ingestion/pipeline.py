"""Конвейер: регистрация, импорт, разбор, проверка, публикация."""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from dataclasses import replace
from datetime import UTC
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from neuro_reliability.access.grants import GrantRegistry
from neuro_reliability.ingestion.encoding import decode_declared
from neuro_reliability.ingestion.manifest import IngestError
from neuro_reliability.ingestion.manifest import OperatorManifest
from neuro_reliability.ingestion.manifest import load_manifest
from neuro_reliability.ingestion.pages import PageAlignment
from neuro_reliability.ingestion.pages import alignment_configuration
from neuro_reliability.ingestion.pages import attach_confirmed_pages
from neuro_reliability.ingestion.pages import confirm_page_alignment
from neuro_reliability.ingestion.pages import page_map_document
from neuro_reliability.ingestion.passport import build_passport
from neuro_reliability.ingestion.pdf_text import read_pdf_pages
from neuro_reliability.ingestion.quotes import find_quote
from neuro_reliability.ingestion.state import CorpusState
from neuro_reliability.models.base import new_id
from neuro_reliability.models.block_a import ExtractionRun
from neuro_reliability.models.block_a import ParsingRun
from neuro_reliability.models.block_a import SourceArtifact
from neuro_reliability.models.block_a import SourceLocation
from neuro_reliability.models.block_a import VersionArtifact
from neuro_reliability.models.package import build_package
from neuro_reliability.models.schema_export import canonical_json
from neuro_reliability.parsers.core import parse_text
from neuro_reliability.parsers.profiles import PARSER_VERSION
from neuro_reliability.parsers.profiles import load_resolved
from neuro_reliability.parsers.records import build_structure
from neuro_reliability.storage.blobs import BlobStore
from neuro_reliability.storage.blobs import import_key
from neuro_reliability.storage.snapshots import PublicationBlocked
from neuro_reliability.storage.snapshots import PublicationInterrupted
from neuro_reliability.storage.snapshots import SnapshotStore
from neuro_reliability.validators.context import PdfGeometry
from neuro_reliability.validators.context import PdfPageGeometry
from neuro_reliability.validators.context import ServiceSpan
from neuro_reliability.validators.context import TableCrossCheck
from neuro_reliability.validators.context import ValidationContext
from neuro_reliability.validators.engine import validate_records
from neuro_reliability.validators.issues import blocks_publication

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class IngestResult:
    """Итог одного запуска конвейера."""

    snapshot_id: str | None
    parsing_run_id: str | None
    idempotent: bool
    interrupted: bool
    import_status: str
    parse_status: str
    validation_status: str
    publication_status: str
    index_status: str
    issues: tuple[str, ...] = ()
    quarantine_reason: str | None = None

    @property
    def published(self) -> bool:
        return self.publication_status == "Approved"


def ingest(
    manifest_path: Path,
    *,
    root: Path,
    published_at: str | None = None,
    fail_at: str | None = None,
) -> IngestResult:
    """Провести манифест по стадиям до публикации или карантина."""
    try:
        return _ingest_manifest(
            manifest_path,
            root=root,
            published_at=published_at,
            fail_at=fail_at,
        )
    except IngestError as exc:
        return _finish(
            root,
            new_id(),
            _result(
                import_status="Quarantine",
                reason=str(exc),
                index_status="Blocked",
            ),
        )


def _ingest_manifest(
    manifest_path: Path,
    *,
    root: Path,
    published_at: str | None,
    fail_at: str | None,
) -> IngestResult:
    """Стадии конвейера. Ошибки манифеста ловит ingest."""
    moment = published_at or _now()
    manifest = load_manifest(manifest_path)
    job_id = new_id()
    access = manifest.mapping("access")
    if access.get("allow_storage") is not True:
        return _finish(
            root,
            job_id,
            _result(
                import_status="Quarantine",
                reason="нет разрешения хранить байты",
                index_status="Blocked",
            ),
        )
    blobs = BlobStore(root)
    grants = GrantRegistry(root)
    state = CorpusState(root)
    registered = _register_files(manifest, blobs)
    originals = [item for item in registered if item.kind == "original"]
    if not originals:
        return _finish(
            root,
            job_id,
            _result(
                import_status="Imported",
                reason="без PDF-оригинала редакция не публикуется",
                index_status="Blocked",
            ),
        )
    grant_rows = [
        grants.record(_grant_fields(access, item.artifact_id))
        for item in originals
    ]
    if any(item.status != "confirmed" for item in grant_rows):
        return _finish(
            root,
            job_id,
            _result(
                import_status="Quarantine",
                reason="допуск не подтверждён",
                index_status="Blocked",
            ),
        )
    primary = _one_primary(registered)
    texts = {
        item.artifact_id: decode_declared(
            blobs.read(item),
            item.encoding or "utf-8",
        )
        for item in registered
        if item.encoding is not None
    }
    profile = load_resolved(
        str(manifest.mapping("parser_profile")["profile_id"]),
        str(manifest.mapping("parser_profile")["profile_version"]),
    )
    original = originals[0]
    alignment, pdf_geometry = _page_alignment(
        registered,
        texts,
        blobs.read(original),
        primary.artifact_id,
    )
    config_sha = _store_configuration(
        root,
        _configuration_sha(manifest),
        alignment,
    )
    fingerprint = _fingerprint(
        manifest,
        profile_sha=profile.resolved_sha256,
        configuration_sha=config_sha,
    )
    previous = state.delivery(fingerprint)
    if previous is not None:
        logger.info("повторная доставка %s", fingerprint)
        return _result(
            snapshot_id=str(previous["snapshot_id"]),
            parsing_run_id=str(previous.get("parsing_run_id") or ""),
            idempotent=True,
            import_status="Imported",
            parse_status="Parsed",
            validation_status="Validated",
            publication_status="Approved",
            index_status=str(previous.get("index_status") or "Pending"),
        )
    version_id = new_id()
    parsing_run_id = new_id()
    document_key = manifest.text("document_key")
    known = state.document(document_key)
    if known is None:
        document_id = new_id()
        created_at = originals[0].registered_at
    else:
        document_id = str(known["document_id"])
        created_at = str(known["created_at"])
    updated_at = moment if moment >= created_at else created_at
    predecessor = _predecessor_id(manifest, state, document_key)
    run_id = _shared_run_id(registered)
    primary_text = texts[primary.artifact_id]
    parsed = parse_text(primary_text, profile)
    structure = build_structure(
        parsed,
        primary_text,
        version_id=version_id,
        parsing_run_id=parsing_run_id,
        artifact_id=primary.artifact_id,
        document_id=document_id,
        language=str(manifest.data.get("language") or "") or None,
    )
    locations = list(structure.locations)
    locations.extend(
        _declared_locations(
            manifest,
            registered,
            primary,
            original,
            primary_text,
        )
    )
    locations = attach_confirmed_pages(
        locations,
        alignment,
        primary_artifact_id=primary.artifact_id,
        original_artifact_id=original.artifact_id,
    )
    document, versions, metadata = build_passport(
        manifest,
        document_id=document_id,
        version_id=version_id,
        created_at=created_at,
        updated_at=updated_at,
        parsing_run_id=parsing_run_id,
        predecessor_version_id=predecessor,
    )
    collections: dict[str, list[Any]] = {
        "documents": [document],
        "document_versions": versions,
        "document_metadata": [metadata],
        "source_artifacts": registered,
        "source_locations": locations,
        "version_artifacts": [
            _version_link(version_id, item, manifest)
            for item in originals
        ],
        "extraction_runs": [
            ExtractionRun.model_validate(
                {
                    "extraction_run_id": run_id,
                    "input_artifact_id": original.artifact_id,
                    "extractor": str(
                        manifest.mapping("extraction")["extractor"]
                    ),
                    "extractor_version": str(
                        manifest.mapping("extraction").get(
                            "extractor_version",
                            "unknown",
                        )
                    ),
                    "configuration_sha256": config_sha,
                    "completed_at": primary.registered_at,
                }
            )
        ],
        "parsing_runs": [
            ParsingRun.model_validate(
                {
                    "parsing_run_id": parsing_run_id,
                    "version_id": version_id,
                    "input_artifact_ids": [primary.artifact_id],
                    "parser_version": PARSER_VERSION,
                    "profile_id": profile.profile_id,
                    "profile_version": profile.profile_version,
                    "profile_sha256": profile.resolved_sha256,
                    "completed_at": moment,
                }
            )
        ],
        "parser_profiles": list(profile.chain),
        "structural_elements": structure.elements,
    }
    if structure.annotations:
        collections["annotations"] = structure.annotations
    if structure.references:
        collections["document_references"] = structure.references
    if structure.amendments:
        collections["document_amendments"] = structure.amendments
    _write_marks(root, parsing_run_id, parsed.page_marks)
    if alignment.status == "confirmed":
        _write_page_map(root, parsing_run_id, alignment)
    elif alignment.status == "rejected":
        logger.info(
            "файл соответствия страниц отклонён: %s",
            alignment.reason,
        )
    context = _context(
        registered,
        blobs,
        originals,
        primary,
        texts,
        parsed.service_spans,
        profile.resolved_sha256,
        config_sha,
        pdf_geometry=(
            None
            if pdf_geometry is None
            else {original.artifact_id: pdf_geometry}
        ),
    )
    report = validate_records(
        collections,
        report_id=f"VR-{job_id}",
        parsing_run_id=parsing_run_id,
        completed_at=moment,
        context=replace(context, require_snapshots=True),
    )
    issues = tuple(
        f"{item.rule_id}: {item.message}" for item in report.issues
    )
    index_status = _index_status(grant_rows[0], report.outcome)
    if blocks_publication(report):
        logger.warning("проверка запретила публикацию %s", document_key)
        return _finish(
            root,
            job_id,
            _result(
                parsing_run_id=parsing_run_id,
                import_status="Imported",
                parse_status="Parsed",
                validation_status="Failed",
                publication_status="Quarantine",
                index_status="Blocked",
                issues=issues,
                reason="критические ошибки проверки",
            ),
        )
    snapshot_id = new_id()
    package = build_package(
        snapshot_id=snapshot_id,
        version_id=version_id,
        parsing_run_id=parsing_run_id,
        published_at=moment,
        collections=collections,
    )
    store = SnapshotStore(root)
    try:
        store.publish(package, context=context, fail_at=fail_at)
    except PublicationBlocked as exc:
        logger.warning("публикация отклонена: %s", exc)
        return _finish(
            root,
            job_id,
            _result(
                parsing_run_id=parsing_run_id,
                import_status="Imported",
                parse_status="Parsed",
                validation_status="Failed",
                publication_status="Quarantine",
                index_status="Blocked",
                issues=issues,
                reason="публикация заблокирована проверкой",
            ),
        )
    except PublicationInterrupted:
        logger.warning("публикация прервана, прежний снимок сохранён")
        return _finish(
            root,
            job_id,
            _result(
                parsing_run_id=parsing_run_id,
                interrupted=True,
                import_status="Imported",
                parse_status="Parsed",
                validation_status="Validated",
                publication_status="Quarantine",
                index_status="Blocked",
                issues=issues,
                reason="сбой посреди публикации",
            ),
        )
    edition_key = manifest.data.get("edition_key")
    if isinstance(edition_key, str) and edition_key != "":
        state.remember_document(
            document_key,
            document_id=document_id,
            created_at=created_at,
            edition_key=edition_key,
            version_id=version_id,
        )
    state.remember_delivery(
        fingerprint,
        {
            "snapshot_id": snapshot_id,
            "parsing_run_id": parsing_run_id,
            "index_status": index_status,
        },
    )
    logger.info("опубликована редакция %s", document_key)
    return _finish(
        root,
        job_id,
        _result(
            snapshot_id=snapshot_id,
            parsing_run_id=parsing_run_id,
            import_status="Imported",
            parse_status="Parsed",
            validation_status="Validated",
            publication_status="Approved",
            index_status=index_status,
            issues=issues,
        ),
    )


def _register_files(
    manifest: OperatorManifest,
    blobs: BlobStore,
) -> list[SourceArtifact]:
    run_id = new_id()
    stored: list[SourceArtifact] = []
    for item in manifest.sequence("artifacts"):
        if not isinstance(item, dict):
            continue
        path = manifest.resolve(str(item["path"]))
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if digest != item.get("sha256") or len(raw) != item.get("byte_size"):
            raise IngestError(f"хеш или размер не совпал: {item['path']}")
        encoding = item.get("encoding")
        role = item.get("derivation_role")
        artifact = blobs.register(
            raw,
            kind=str(item["kind"]),
            fmt=str(item["format"]),
            media_type=str(item["media_type"]),
            registered_at=str(item["registered_at"]),
            idempotency_key=import_key(
                digest,
                kind=str(item["kind"]),
                role=str(role) if isinstance(role, str) else None,
                encoding=(
                    str(encoding) if isinstance(encoding, str) else None
                ),
            ),
            role=str(role) if isinstance(role, str) else None,
            encoding=str(encoding) if isinstance(encoding, str) else None,
            extraction_run_id=(
                run_id if item.get("kind") == "extraction_output" else None
            ),
        )
        stored.append(artifact)
    return stored


def _one_primary(artifacts: list[SourceArtifact]) -> SourceArtifact:
    primaries = [
        item for item in artifacts if item.derivation_role == "primary"
    ]
    if len(primaries) != 1:
        raise IngestError("у редакции ровно один primary")
    return primaries[0]


def _shared_run_id(artifacts: list[SourceArtifact]) -> str:
    run_ids = {
        item.extraction_run_id
        for item in artifacts
        if item.kind == "extraction_output"
    }
    if len(run_ids) != 1 or None in run_ids:
        raise IngestError("у выходов один ExtractionRun")
    found = next(iter(run_ids))
    if found is None:
        raise IngestError("у выхода нет extraction_run_id")
    return found


def _grant_fields(
    access: dict[str, Any],
    artifact_id: str,
) -> dict[str, object]:
    return {
        "artifact_id": artifact_id,
        "basis": access["basis"],
        "allow_storage": access["allow_storage"],
        "allow_extraction": access["allow_extraction"],
        "send_to_provider": access["send_to_provider"],
        "allow_indexing": access["allow_indexing"],
        "show_fragment": access["show_fragment"],
        "audience_keys": list(access["audience_keys"]),
        "status": access["status"],
        "reviewed_at": access["reviewed_at"],
    }


def _configuration_sha(manifest: OperatorManifest) -> str:
    extraction = manifest.mapping("extraction")
    relative = extraction.get("configuration_file")
    if not isinstance(relative, str):
        raise IngestError("нет файла настроек извлечения")
    raw = manifest.resolve(relative).read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    declared = extraction.get("configuration_sha256")
    if isinstance(declared, str) and declared != digest:
        raise IngestError("configuration_sha256 не совпал с файлом")
    return digest


def _fingerprint(
    manifest: OperatorManifest,
    *,
    profile_sha: str,
    configuration_sha: str,
) -> str:
    payload = {
        "configuration_sha256": configuration_sha,
        "document_key": manifest.text("document_key"),
        "edition_key": manifest.data.get("edition_key"),
        "manifest_sha256": hashlib.sha256(manifest.file_bytes).hexdigest(),
        "parser_version": PARSER_VERSION,
        "profile_sha256": profile_sha,
    }
    return hashlib.sha256(canonical_json(payload)).hexdigest()


def _predecessor_id(
    manifest: OperatorManifest,
    state: CorpusState,
    document_key: str,
) -> str | None:
    key = manifest.data.get("predecessor_edition_key")
    if not isinstance(key, str) or key == "":
        return None
    return state.edition_id(document_key, key) or new_id()


def _version_link(
    version_id: str,
    original: SourceArtifact,
    manifest: OperatorManifest,
) -> VersionArtifact:
    language = manifest.data.get("language")
    return VersionArtifact.model_validate(
        {
            "version_id": version_id,
            "artifact_id": original.artifact_id,
            "language": language if isinstance(language, str) else "und",
            "role": "official_text",
            "association_evidence": ["assoc-original"],
        }
    )


def _declared_locations(
    manifest: OperatorManifest,
    artifacts: list[SourceArtifact],
    primary: SourceArtifact,
    original: SourceArtifact,
    primary_text: str,
) -> list[SourceLocation]:
    by_name = {
        str(item["path"]): artifact
        for item, artifact in zip(
            manifest.sequence("artifacts"),
            artifacts,
            strict=True,
        )
        if isinstance(item, dict)
    }
    confirmed = _confirmed_ranges(manifest, primary_text, original)
    locations = [
        SourceLocation.model_validate(
            {
                "location_id": "assoc-original",
                "artifact_id": original.artifact_id,
                "selector": {"kind": "whole"},
            }
        )
    ]
    for item in manifest.sequence("locators"):
        if not isinstance(item, dict):
            continue
        artifact = by_name.get(str(item.get("artifact")))
        if artifact is None:
            raise IngestError(
                f"локатор ссылается на неизвестный файл: {item}"
            )
        locations.append(
            _locator(item, artifact, primary, primary_text, confirmed)
        )
    locations.extend(confirmed.values())
    return locations


def _locator(
    item: dict[str, Any],
    artifact: SourceArtifact,
    primary: SourceArtifact,
    primary_text: str,
    confirmed: dict[tuple[int, int], SourceLocation],
) -> SourceLocation:
    selector = item.get("selector")
    if not isinstance(selector, dict):
        raise IngestError("у локатора нет селектора")
    payload: dict[str, object] = {
        "location_id": str(item["locator_id"]),
        "artifact_id": artifact.artifact_id,
    }
    kind = selector.get("kind")
    if kind == "pdf":
        pdf_selector: dict[str, object] = {
            "kind": "pdf",
            "page_index": selector["page_index"],
        }
        label = selector.get("printed_label")
        if isinstance(label, str):
            pdf_selector["printed_label"] = label
        payload["selector"] = pdf_selector
        return SourceLocation.model_validate(payload)
    if kind != "text":
        raise IngestError("селектор локатора не поддержан")
    if artifact.artifact_id != primary.artifact_id:
        raise IngestError("текстовый локатор ведёт не на primary")
    quote = item.get("quote")
    if not isinstance(quote, str):
        raise IngestError("у текстового локатора нет цитаты")
    found = find_quote(primary_text, quote)
    if found is None:
        raise IngestError(f"цитата не найдена: {item['locator_id']}")
    payload["selector"] = {
        "kind": "text",
        "start": found[0],
        "end": found[1],
    }
    upstream = confirmed.get(found)
    if upstream is not None:
        payload["upstream_location_ids"] = [upstream.location_id]
    return SourceLocation.model_validate(payload)


def _confirmed_ranges(
    manifest: OperatorManifest,
    primary_text: str,
    original: SourceArtifact,
) -> dict[tuple[int, int], SourceLocation]:
    name = manifest.data.get("page_map")
    if not isinstance(name, str):
        return {}
    loaded = yaml.safe_load(
        manifest.resolve(name).read_text(encoding="utf-8")
    )
    rows: list[Any] = []
    if isinstance(loaded, dict) and isinstance(loaded.get("confirmed"), list):
        rows = loaded["confirmed"]
    found: dict[tuple[int, int], SourceLocation] = {}
    for index, item in enumerate(rows, start=1):
        if not isinstance(item, dict):
            continue
        quote = item.get("quote")
        if not isinstance(quote, str):
            continue
        span = find_quote(primary_text, quote)
        if span is None:
            raise IngestError("цитата файла соответствия не найдена")
        label = item.get("printed_label")
        selector: dict[str, object] = {
            "kind": "pdf",
            "page_index": item["page_index"],
        }
        if isinstance(label, str):
            selector["printed_label"] = label
        found[span] = SourceLocation.model_validate(
            {
                "location_id": f"U{index:04d}",
                "artifact_id": original.artifact_id,
                "selector": selector,
            }
        )
    return found


def _context(
    artifacts: list[SourceArtifact],
    blobs: BlobStore,
    originals: list[SourceArtifact],
    primary: SourceArtifact,
    texts: dict[str, str],
    service_spans: tuple[tuple[int, int], ...],
    profile_sha: str,
    config_sha: str,
    pdf_geometry: dict[str, PdfGeometry] | None = None,
) -> ValidationContext:
    checks: list[TableCrossCheck] = []
    for item in artifacts:
        if item.derivation_role != "cross_check":
            continue
        checks.append(
            TableCrossCheck(
                primary_text=texts[primary.artifact_id],
                cross_text=texts[item.artifact_id],
            )
        )
    return ValidationContext(
        artifact_bytes={
            item.artifact_id: blobs.read(item) for item in artifacts
        },
        profile_snapshots={profile_sha},
        configuration_snapshots={config_sha},
        service_spans=[
            ServiceSpan(primary.artifact_id, start, end)
            for start, end in service_spans
        ],
        table_checks=checks,
        admitted_artifact_ids={item.artifact_id for item in originals},
        pdf_geometry=pdf_geometry or {},
    )


def _index_status(grant: Any, outcome: str) -> str:
    allowed = (
        outcome != "fail"
        and grant.allow_indexing
        and grant.send_to_provider
    )
    if allowed:
        return "Pending"
    return "Blocked"


def _page_alignment(
    artifacts: list[SourceArtifact],
    texts: dict[str, str],
    pdf_bytes: bytes,
    primary_artifact_id: str,
) -> tuple[PageAlignment, PdfGeometry | None]:
    pages = read_pdf_pages(pdf_bytes)
    alignment = confirm_page_alignment(
        texts[primary_artifact_id],
        _cross_check_text(artifacts, texts),
        pages,
    )
    if pages is None:
        return alignment, None
    geometry = PdfGeometry(
        pages=tuple(
            PdfPageGeometry(width=item.width, height=item.height)
            for item in pages
        )
    )
    return alignment, geometry


def _cross_check_text(
    artifacts: list[SourceArtifact],
    texts: dict[str, str],
) -> str | None:
    found = [
        texts[item.artifact_id]
        for item in artifacts
        if item.derivation_role == "cross_check"
        and item.format == "txt"
        and item.artifact_id in texts
    ]
    if len(found) != 1:
        return None
    return found[0]


def _store_configuration(
    root: Path,
    extractor_sha: str,
    alignment: PageAlignment,
) -> str:
    raw = canonical_json(
        alignment_configuration(extractor_sha, alignment)
    )
    digest = hashlib.sha256(raw).hexdigest()
    path = root / "registry" / "configurations" / f"{digest}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return digest


def _write_page_map(
    root: Path,
    parsing_run_id: str,
    alignment: PageAlignment,
) -> None:
    path = root / "registry" / "page_maps" / f"{parsing_run_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        canonical_json(page_map_document(parsing_run_id, alignment))
    )


def _write_marks(root: Path, parsing_run_id: str, marks: Any) -> None:
    path = root / "registry" / "page_marks" / f"{parsing_run_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "parsing_run_id": parsing_run_id,
        "marks": [
            {"number": mark.number, "start": mark.start, "end": mark.end}
            for mark in marks
        ],
    }
    path.write_bytes(canonical_json(payload))


def _result(**kwargs: Any) -> IngestResult:
    defaults: dict[str, Any] = {
        "snapshot_id": None,
        "parsing_run_id": None,
        "idempotent": False,
        "interrupted": False,
        "import_status": "Imported",
        "parse_status": "Failed",
        "validation_status": "Failed",
        "publication_status": "Quarantine",
        "index_status": "Blocked",
        "issues": (),
        "quarantine_reason": kwargs.pop("reason", None),
    }
    defaults.update(kwargs)
    return IngestResult(**defaults)


def _finish(root: Path, job_id: str, result: IngestResult) -> IngestResult:
    payload = {
        "job_id": job_id,
        "snapshot_id": result.snapshot_id,
        "parsing_run_id": result.parsing_run_id,
        "import_status": result.import_status,
        "parse_status": result.parse_status,
        "validation_status": result.validation_status,
        "publication_status": result.publication_status,
        "index_status": result.index_status,
        "issues": list(result.issues),
        "quarantine_reason": result.quarantine_reason,
    }
    jobs = root / "jobs"
    jobs.mkdir(parents=True, exist_ok=True)
    (jobs / f"{job_id}.json").write_bytes(canonical_json(payload))
    if result.publication_status != "Approved":
        folder = root / "quarantine"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{job_id}.json").write_bytes(canonical_json(payload))
    return result


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
