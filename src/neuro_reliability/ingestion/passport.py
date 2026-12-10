"""Паспорт редакции из полей манифеста с доказательством.

Нормативная дата попадает в запись только вместе со
своим локатором. created_at в эти поля не копируется.
"""

from __future__ import annotations

from typing import Any

from neuro_reliability.ingestion.manifest import IngestError
from neuro_reliability.ingestion.manifest import OperatorManifest
from neuro_reliability.models.base import new_id
from neuro_reliability.models.block_a import Document
from neuro_reliability.models.block_a import DocumentMetadata
from neuro_reliability.models.block_a import DocumentVersion
from neuro_reliability.models.block_a import FieldEvidence

_DATE_FIELDS = (
    "creation_date",
    "revision_date",
    "adoption_date",
    "publication_date",
    "effective_date",
    "termination_date",
)


def evidenced_dates(
    dates: dict[str, Any],
    evidence: dict[str, Any],
) -> dict[str, Any]:
    """Оставить даты, для которых манифест назвал локатор."""
    kept: dict[str, Any] = {}
    for name in _DATE_FIELDS:
        if name not in evidence:
            continue
        value = dates.get(name)
        if isinstance(value, dict):
            kept[name] = value
    return kept


def build_passport(
    manifest: OperatorManifest,
    *,
    document_id: str,
    version_id: str,
    created_at: str,
    updated_at: str,
    parsing_run_id: str,
    predecessor_version_id: str | None,
) -> tuple[Document, list[DocumentVersion], DocumentMetadata]:
    """Собрать документ, редакцию и паспорт."""
    anchor = _anchor(manifest)
    document = _document(
        manifest,
        document_id=document_id,
        created_at=created_at,
        updated_at=updated_at,
        parsing_run_id=parsing_run_id,
        anchor=anchor,
    )
    version = _version(
        manifest,
        document_id=document_id,
        version_id=version_id,
        parsing_run_id=parsing_run_id,
        predecessor_version_id=predecessor_version_id,
    )
    versions = [version]
    shell = _predecessor_shell(
        manifest,
        document_id=document_id,
        predecessor_version_id=predecessor_version_id,
    )
    if shell is not None:
        versions.append(shell)
    metadata = _metadata(
        manifest,
        version_id=version_id,
        parsing_run_id=parsing_run_id,
    )
    return document, versions, metadata


def _anchor(manifest: OperatorManifest) -> str:
    primary = _primary_name(manifest)
    for item in manifest.sequence("locators"):
        if not isinstance(item, dict):
            continue
        if item.get("artifact") == primary:
            locator_id = item.get("locator_id")
            if isinstance(locator_id, str):
                return locator_id
    raise IngestError("нет локатора на первичном файле")


def _primary_name(manifest: OperatorManifest) -> str:
    for item in manifest.sequence("artifacts"):
        if not isinstance(item, dict):
            continue
        if item.get("derivation_role") == "primary":
            path = item.get("path")
            if isinstance(path, str):
                return path
    raise IngestError("в манифесте нет primary")


def _document(
    manifest: OperatorManifest,
    *,
    document_id: str,
    created_at: str,
    updated_at: str,
    parsing_run_id: str,
    anchor: str,
) -> Document:
    payload: dict[str, object] = {
        "document_id": document_id,
        "document_type": manifest.text("document_type"),
        "created_at": created_at,
        "updated_at": updated_at,
    }
    provenance = [
        _evidence("/document_type", anchor, parsing_run_id),
    ]
    for name in (
        "original_designation",
        "identity_authority",
        "registry_identifier",
    ):
        value = manifest.data.get(name)
        if isinstance(value, str) and value != "":
            payload[name] = value
            provenance.append(_evidence("/" + name, anchor, parsing_run_id))
    payload["provenance"] = provenance
    return Document.model_validate(payload)


def _version(
    manifest: OperatorManifest,
    *,
    document_id: str,
    version_id: str,
    parsing_run_id: str,
    predecessor_version_id: str | None,
) -> DocumentVersion:
    evidence_ids = [
        item
        for item in manifest.sequence("edition_evidence")
        if isinstance(item, str)
    ]
    dates = manifest.data.get("dates", {})
    date_evidence = manifest.data.get("date_evidence", {})
    if not isinstance(dates, dict):
        dates = {}
    if not isinstance(date_evidence, dict):
        date_evidence = {}
    kept = evidenced_dates(dates, date_evidence)
    payload: dict[str, object] = {
        "version_id": version_id,
        "document_id": document_id,
        "edition_evidence": evidence_ids,
    }
    label = manifest.data.get("edition_label")
    if isinstance(label, str) and label != "":
        payload["edition_label"] = label
    edition_key = manifest.data.get("edition_key")
    if isinstance(edition_key, str) and edition_key != "":
        payload["edition_key"] = edition_key
    if predecessor_version_id is not None:
        payload["predecessor_version_id"] = predecessor_version_id
    provenance: list[FieldEvidence] = []
    if "edition_label" in payload and evidence_ids:
        provenance.append(
            _evidence(
                "/edition_label",
                evidence_ids[0],
                parsing_run_id,
            )
        )
    for name, value in kept.items():
        payload[name] = value
        locator = date_evidence.get(name)
        if not isinstance(locator, str):
            continue
        provenance.append(_evidence("/" + name, locator, parsing_run_id))
    if provenance:
        payload["provenance"] = provenance
    payload["status_assertions"] = _statuses(manifest)
    return DocumentVersion.model_validate(payload)


def _predecessor_shell(
    manifest: OperatorManifest,
    *,
    document_id: str,
    predecessor_version_id: str | None,
) -> DocumentVersion | None:
    if predecessor_version_id is None:
        return None
    evidence_ids = [
        item
        for item in manifest.sequence("edition_evidence")
        if isinstance(item, str)
    ]
    key = manifest.data.get("predecessor_edition_key")
    if not isinstance(key, str) or not evidence_ids:
        return None
    return DocumentVersion.model_validate(
        {
            "version_id": predecessor_version_id,
            "document_id": document_id,
            "edition_key": key,
            "edition_evidence": [evidence_ids[0]],
        }
    )


def _metadata(
    manifest: OperatorManifest,
    *,
    version_id: str,
    parsing_run_id: str,
) -> DocumentMetadata:
    passport = manifest.mapping("passport")
    payload: dict[str, object] = {"version_id": version_id}
    provenance: list[FieldEvidence] = []
    for name in ("titles", "abstracts", "scope"):
        rows = passport.get(name, [])
        if not isinstance(rows, list):
            continue
        values: list[dict[str, str]] = []
        for index, item in enumerate(rows):
            if not isinstance(item, dict):
                continue
            values.append(
                {
                    "language": str(item["language"]),
                    "text": str(item["text"]),
                }
            )
            locator = item.get("locator")
            if isinstance(locator, str):
                provenance.append(
                    _evidence(
                        f"/{name}/{index}",
                        locator,
                        parsing_run_id,
                    )
                )
        payload[name] = values
    codes = passport.get("classification_codes", [])
    prepared: list[dict[str, object]] = []
    if isinstance(codes, list):
        for index, item in enumerate(codes):
            if not isinstance(item, dict):
                continue
            locator = item.get("locator")
            if not isinstance(locator, str):
                raise IngestError("у кода классификации нет локатора")
            prepared.append(
                {
                    "classification_system": item["classification_system"],
                    "code": str(item["code"]),
                    "source_locations": [locator],
                }
            )
            provenance.append(
                _evidence(
                    f"/classification_codes/{index}",
                    locator,
                    parsing_run_id,
                )
            )
    if prepared:
        payload["classification_codes"] = prepared
    if provenance:
        payload["provenance"] = provenance
    return DocumentMetadata.model_validate(payload)


def _statuses(manifest: OperatorManifest) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for item in manifest.sequence("status_assertions"):
        if not isinstance(item, dict):
            continue
        locator = item.get("locator")
        if not isinstance(locator, str):
            raise IngestError("у статуса нет локатора")
        rows.append(
            {
                "status": item["status"],
                "jurisdiction": item["jurisdiction"],
                "as_of_date": item["as_of_date"],
                "observed_at": item["observed_at"],
                "source_locations": [locator],
            }
        )
    return rows


def _evidence(
    path: str,
    location_id: str,
    parsing_run_id: str,
) -> FieldEvidence:
    return FieldEvidence.model_validate(
        {
            "path": path,
            "source_locations": [location_id],
            "method": "verbatim",
            "parsing_run_id": parsing_run_id,
        }
    )


def fresh_version_id() -> str:
    """Новый идентификатор редакции."""
    return new_id()
