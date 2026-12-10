"""Манифесты поколений рядом со снимком, не внутри него."""

from __future__ import annotations

import os
from pathlib import Path

from neuro_reliability.models.block_e import IndexManifest
from neuro_reliability.models.schema_export import canonical_json


class ManifestStore:
    """Файлы ``indexes/<snapshot>/<generation>.json``."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def save(self, manifest: IndexManifest) -> None:
        """Атомарно записать манифест поколения."""
        path = self.path(manifest.snapshot_id, manifest.generation_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".json.tmp")
        temporary.write_bytes(
            canonical_json(manifest.model_dump(mode="json"))
        )
        os.replace(temporary, path)

    def load(self, snapshot_id: str, generation_id: str) -> IndexManifest:
        """Прочитать один манифест."""
        path = self.path(snapshot_id, generation_id)
        return IndexManifest.model_validate_json(
            path.read_text(encoding="utf-8")
        )

    def list_for(self, snapshot_id: str) -> list[IndexManifest]:
        """Все поколения одного снимка."""
        folder = self.root / "indexes" / snapshot_id
        if not folder.is_dir():
            return []
        found: list[IndexManifest] = []
        for path in sorted(folder.glob("*.json")):
            found.append(
                IndexManifest.model_validate_json(
                    path.read_text(encoding="utf-8")
                )
            )
        return found

    def path(self, snapshot_id: str, generation_id: str) -> Path:
        """Путь файла манифеста."""
        return (
            self.root / "indexes" / snapshot_id / f"{generation_id}.json"
        )
