"""Неизменяемые байты и ключ идемпотентности импорта."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from neuro_reliability.models.base import new_id
from neuro_reliability.models.block_a import SourceArtifact
from neuro_reliability.models.schema_export import canonical_json


class BlobRejected(ValueError):
    """Путь или ключ хранения нельзя принять."""


def import_key(
    digest: str,
    *,
    kind: str,
    role: str | None,
    encoding: str | None,
) -> str:
    """Ключ повторной регистрации одних и тех же байтов."""
    return "|".join((digest, kind, role or "-", encoding or "-"))


def storage_key_for(digest: str) -> str:
    """Переносимый ключ байтов внутри корня корпуса."""
    return f"blobs/{digest}"


def reject_escape(relative: str) -> str:
    """Отклонить абсолютный путь и выход из корня."""
    parts = relative.split("/")
    portable = (
        relative != ""
        and not relative.startswith("/")
        and "\\" not in relative
        and ":" not in relative
        and all(part not in {"", ".", ".."} for part in parts)
    )
    if not portable:
        raise BlobRejected(
            "путь выходит из корня или не переносится"
        )
    return relative


class BlobStore:
    """Каталог байтов и реестр уже выданных artifact_id."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.path = root / "registry" / "artifacts.json"

    def register(
        self,
        raw: bytes,
        *,
        kind: str,
        fmt: str,
        media_type: str,
        registered_at: str,
        idempotency_key: str,
        role: str | None = None,
        encoding: str | None = None,
        extraction_run_id: str | None = None,
        source_uri: str | None = None,
    ) -> SourceArtifact:
        """Записать байты. Повтор ключа сохраняет artifact_id."""
        found = self._stored().get(idempotency_key)
        if found is not None:
            return found
        digest = hashlib.sha256(raw).hexdigest()
        key = storage_key_for(digest)
        reject_escape(key)
        self._write_blob(key, raw)
        payload: dict[str, object] = {
            "artifact_id": _new_artifact_id(self._stored()),
            "kind": kind,
            "format": fmt,
            "media_type": media_type,
            "storage_key": key,
            "sha256": digest,
            "byte_size": len(raw),
            "registered_at": registered_at,
        }
        if role is not None:
            payload["derivation_role"] = role
        if encoding is not None:
            payload["encoding"] = encoding
        if extraction_run_id is not None:
            payload["extraction_run_id"] = extraction_run_id
        if source_uri is not None:
            payload["source_uri"] = source_uri
        artifact = SourceArtifact.model_validate(payload)
        self._remember(idempotency_key, artifact)
        return artifact

    def read(self, artifact: SourceArtifact) -> bytes:
        """Прочитать байты и сверить хеш и размер."""
        path = self.root / artifact.storage_key
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if digest != artifact.sha256 or len(raw) != artifact.byte_size:
            raise BlobRejected("хеш или размер байтов не совпал")
        return raw

    def refuse_new_key(self, artifact_id: str, storage_key: str) -> None:
        """Не менять storage_key уже зарегистрированного артефакта."""
        for artifact in self._stored().values():
            if artifact.artifact_id != artifact_id:
                continue
            if artifact.storage_key != storage_key:
                raise BlobRejected(
                    "storage_key существующего артефакта неизменяем"
                )
            return
        raise BlobRejected("артефакт не зарегистрирован")

    def _write_blob(self, key: str, raw: bytes) -> None:
        path = self.root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_file():
            if path.read_bytes() != raw:
                raise BlobRejected("файл ключа уже занят другими байтами")
            return
        path.write_bytes(raw)

    def _stored(self) -> dict[str, SourceArtifact]:
        if not self.path.is_file():
            return {}
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        rows = payload.get("items", [])
        if not isinstance(rows, list):
            raise BlobRejected("реестр артефактов повреждён")
        found: dict[str, SourceArtifact] = {}
        for item in rows:
            if not isinstance(item, dict):
                continue
            key = str(item["idempotency_key"])
            found[key] = SourceArtifact.model_validate(item["artifact"])
        return found

    def _remember(self, key: str, artifact: SourceArtifact) -> None:
        rows = [
            {
                "idempotency_key": name,
                "artifact": item.model_dump(mode="json"),
            }
            for name, item in self._stored().items()
        ]
        rows.append(
            {
                "idempotency_key": key,
                "artifact": artifact.model_dump(mode="json"),
            }
        )
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_bytes(canonical_json({"items": rows}))


def _new_artifact_id(stored: dict[str, SourceArtifact]) -> str:
    occupied = {item.artifact_id for item in stored.values()}
    while True:
        identifier = new_id()
        if identifier not in occupied:
            return identifier
