"""Операторский манифест редакции."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from neuro_reliability.storage.blobs import reject_escape

_SCHEMA = "operator-manifest-v1"


class IngestError(ValueError):
    """Манифест или вход конвейера нельзя принять."""


@dataclass(frozen=True)
class OperatorManifest:
    """Прочитанный манифест и каталог его файлов."""

    path: Path
    data: dict[str, Any]
    file_bytes: bytes

    @property
    def directory(self) -> Path:
        return self.path.parent

    def text(self, name: str) -> str:
        value = self.data.get(name)
        if not isinstance(value, str) or value == "":
            raise IngestError(f"в манифесте нет {name}")
        return value

    def mapping(self, name: str) -> dict[str, Any]:
        value = self.data.get(name)
        if not isinstance(value, dict):
            raise IngestError(f"в манифесте нет объекта {name}")
        return value

    def sequence(self, name: str) -> list[Any]:
        value = self.data.get(name, [])
        if not isinstance(value, list):
            raise IngestError(f"{name} должен быть списком")
        return value

    def resolve(self, relative: str) -> Path:
        """Найти файл манифеста, не выходя из корня через .."""
        reject_escape(relative)
        local = self.directory / relative
        if local.is_file():
            return local
        for base in _search_roots():
            candidate = base / relative
            if candidate.is_file():
                return candidate
        raise IngestError(f"файл не найден: {relative}")


def load_manifest(path: Path) -> OperatorManifest:
    """Прочитать operator-manifest-v1."""
    file_bytes = path.read_bytes()
    loaded = yaml.safe_load(file_bytes.decode("utf-8"))
    if not isinstance(loaded, dict):
        raise IngestError("манифест должен быть объектом")
    if loaded.get("schema_version") != _SCHEMA:
        raise IngestError("ожидается operator-manifest-v1")
    for item in loaded.get("artifacts", []):
        if isinstance(item, dict) and isinstance(item.get("path"), str):
            reject_escape(item["path"])
    return OperatorManifest(path=path, data=loaded, file_bytes=file_bytes)


def _search_roots() -> list[Path]:
    roots = [Path.cwd()]
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "pyproject.toml").is_file():
            roots.append(parent)
            break
    return roots
