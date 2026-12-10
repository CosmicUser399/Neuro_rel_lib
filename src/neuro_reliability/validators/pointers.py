"""JSON Pointer по RFC 6901 и обязательные пути доказательств."""

from __future__ import annotations

from typing import Any

from neuro_reliability.models.block_a import Document
from neuro_reliability.models.block_a import DocumentMetadata
from neuro_reliability.models.block_a import DocumentVersion
from neuro_reliability.models.block_a import Organization

_DATE_FIELDS = (
    "creation_date",
    "revision_date",
    "adoption_date",
    "publication_date",
    "effective_date",
    "termination_date",
)


def decode_token(token: str) -> str:
    """Снять экранирование ~1 и ~0."""
    return token.replace("~1", "/").replace("~0", "~")


def pointer_exists(document: object, pointer: str) -> bool:
    """Путь адресует существующее непустое значение."""
    if not pointer.startswith("/"):
        return False
    current: object = document
    for raw in pointer.split("/")[1:]:
        token = decode_token(raw)
        if isinstance(current, dict):
            if token not in current:
                return False
            current = current[token]
            continue
        if isinstance(current, list):
            if not _array_index(token, len(current)):
                return False
            current = current[int(token)]
            continue
        return False
    return current not in (None, "", [], {})


def _array_index(token: str, length: int) -> bool:
    if token != "0" and (not token.isdigit() or token.startswith("0")):
        return False
    return int(token) < length


def document_paths(record: Document) -> list[str]:
    """Пути реквизитов документа, которым нужно доказательство."""
    paths: list[str] = []
    if record.document_type != "UNKNOWN":
        paths.append("/document_type")
    for name in (
        "original_designation",
        "identity_authority",
        "registry_identifier",
    ):
        if getattr(record, name) is not None:
            paths.append("/" + name)
    return paths


def version_paths(record: DocumentVersion) -> list[str]:
    """Пути подписи редакции и заполненных нормативных дат."""
    paths: list[str] = []
    if record.edition_label is not None:
        paths.append("/edition_label")
    for name in _DATE_FIELDS:
        if getattr(record, name) is not None:
            paths.append("/" + name)
    return paths


def metadata_paths(record: DocumentMetadata) -> list[str]:
    """Путь к каждому принятому значению паспорта."""
    paths: list[str] = []
    for name in ("titles", "abstracts", "scope"):
        values = getattr(record, name)
        for index, _item in enumerate(values):
            paths.append(f"/{name}/{index}")
    for index, code in enumerate(record.classification_codes):
        paths.append(f"/classification_codes/{index}")
        for desc_index, _desc in enumerate(code.description):
            paths.append(
                f"/classification_codes/{index}/description/{desc_index}"
            )
    for index, _role in enumerate(record.organizations):
        paths.append(f"/organizations/{index}")
    if record.publication_reference is not None:
        paths.append("/publication_reference")
    return paths


def organization_paths(record: Organization) -> list[str]:
    """Пути имён и заполненных реестровых реквизитов."""
    paths = [f"/names/{index}" for index, _name in enumerate(record.names)]
    if record.registry_namespace is not None:
        paths.append("/registry_namespace")
    if record.registry_identifier is not None:
        paths.append("/registry_identifier")
    return paths


def dump_record(record: object) -> dict[str, Any]:
    """JSON-вид записи для разрешения указателей."""
    dump = getattr(record, "model_dump", None)
    if dump is None:
        return {}
    payload = dump(mode="json")
    if isinstance(payload, dict):
        return payload
    return {}
