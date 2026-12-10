"""Реестр документов и отпечатков доставки."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from neuro_reliability.models.schema_export import canonical_json


class CorpusState:
    """Стабильные идентификаторы и идемпотентность публикации."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def document(self, document_key: str) -> dict[str, Any] | None:
        rows = _read(self.root / "registry" / "documents.json")
        value = rows.get(document_key)
        if isinstance(value, dict):
            return value
        return None

    def remember_document(
        self,
        document_key: str,
        *,
        document_id: str,
        created_at: str,
        edition_key: str,
        version_id: str,
    ) -> None:
        path = self.root / "registry" / "documents.json"
        rows = _read(path)
        current = rows.get(document_key)
        if not isinstance(current, dict):
            current = {
                "document_id": document_id,
                "created_at": created_at,
                "editions": {},
            }
        editions = current.get("editions")
        if not isinstance(editions, dict):
            editions = {}
        editions[edition_key] = version_id
        current["editions"] = editions
        rows[document_key] = current
        _write(path, rows)

    def edition_id(
        self,
        document_key: str,
        edition_key: str,
    ) -> str | None:
        record = self.document(document_key)
        if record is None:
            return None
        editions = record.get("editions")
        if not isinstance(editions, dict):
            return None
        value = editions.get(edition_key)
        if isinstance(value, str) and value != "":
            return value
        return None

    def delivery(self, fingerprint: str) -> dict[str, Any] | None:
        rows = _read(self.root / "registry" / "deliveries.json")
        value = rows.get(fingerprint)
        if isinstance(value, dict):
            return value
        return None

    def remember_delivery(
        self,
        fingerprint: str,
        payload: dict[str, Any],
    ) -> None:
        path = self.root / "registry" / "deliveries.json"
        rows = _read(path)
        rows[fingerprint] = payload
        _write(path, rows)


def _read(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(payload, dict):
        return payload
    raise ValueError("реестр корпуса повреждён")


def _write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(canonical_json(payload))
