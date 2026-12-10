"""Миграция снимка 0.1.0 → 0.1.1.

0.1.1 — синтетическое обратно совместимое расширение:
коллекции не меняются, старый снимок остаётся читаемым.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from neuro_reliability.models.package import COLLECTION_MODELS
from neuro_reliability.models.package import LoadedPackage
from neuro_reliability.models.package import read_package
from neuro_reliability.models.schema_export import canonical_json
from neuro_reliability.models.snapshot import SnapshotManifest
from neuro_reliability.models.version import SCHEMA_VERSION

TARGET_VERSION = "0.1.1"


def synthetic_schema_bytes() -> bytes:
    """Байты схемы синтетической миграции 0.1.1."""
    return canonical_json(
        {
            "note": "расширение без смены смысла записей",
            "x-undm-migration": "synthetic-0.1.0-to-0.1.1",
            "x-undm-schema-version": TARGET_VERSION,
        }
    )


def synthetic_schema_checksum() -> str:
    """SHA-256 байтов схемы 0.1.1."""
    return hashlib.sha256(synthetic_schema_bytes()).hexdigest()


def apply_0_1_1(
    document: dict[str, Any],
    *,
    new_snapshot_id: str,
    published_at: str,
) -> dict[str, Any]:
    """Собрать документ нового снимка, не трогая коллекции."""
    raw_manifest = document.get("manifest")
    if not isinstance(raw_manifest, dict):
        raise ValueError("в пакете нет манифеста")
    manifest = dict(raw_manifest)
    old_id = manifest.get("snapshot_id")
    if not isinstance(old_id, str) or old_id == "":
        raise ValueError("у снимка нет snapshot_id")
    manifest["snapshot_id"] = new_snapshot_id
    manifest["parent_snapshot_id"] = old_id
    manifest["schema_version"] = TARGET_VERSION
    manifest["schema_checksum"] = synthetic_schema_checksum()
    manifest["published_at"] = published_at
    collections = document.get("collections")
    if not isinstance(collections, dict):
        raise ValueError("в пакете нет коллекций")
    return {"collections": collections, "manifest": manifest}


def load_package_bytes(payload: bytes) -> LoadedPackage:
    """Прочитать снимок 0.1.0 или мигрированный 0.1.1."""
    try:
        parsed = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise ValueError("пакет не JSON") from exc
    if not isinstance(parsed, dict):
        raise ValueError("пакет — объект JSON")
    manifest = SnapshotManifest.model_validate(parsed.get("manifest"))
    if manifest.schema_version == SCHEMA_VERSION:
        return read_package(payload)
    if manifest.schema_version != TARGET_VERSION:
        raise ValueError("неподдерживаемая schema_version снимка")
    if manifest.schema_checksum != synthetic_schema_checksum():
        raise ValueError("schema_checksum миграции 0.1.1")
    raw_collections = parsed.get("collections")
    if not isinstance(raw_collections, dict):
        raise ValueError("collections — объект")
    return LoadedPackage(
        manifest=manifest,
        collections=_collections(raw_collections, manifest),
    )


def _collections(
    raw_collections: dict[str, Any],
    manifest: SnapshotManifest,
) -> dict[str, tuple[Any, ...]]:
    if set(raw_collections) != set(manifest.collection_checksums):
        raise ValueError("набор коллекций не совпадает с манифестом")
    loaded: dict[str, tuple[Any, ...]] = {}
    for name, raw_rows in raw_collections.items():
        model = COLLECTION_MODELS.get(name)
        if model is None:
            raise ValueError(f"неизвестная коллекция {name}")
        if not isinstance(raw_rows, list):
            raise ValueError(f"коллекция {name} — массив")
        digest = hashlib.sha256(canonical_json(raw_rows)).hexdigest()
        if digest != manifest.collection_checksums[name]:
            raise ValueError(f"контрольная сумма коллекции {name}")
        records = []
        for row in raw_rows:
            if not isinstance(row, dict):
                raise ValueError(f"запись коллекции {name} не объект")
            records.append(model.model_validate(row))
        loaded[name] = tuple(records)
    return loaded
