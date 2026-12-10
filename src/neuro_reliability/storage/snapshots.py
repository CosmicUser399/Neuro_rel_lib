"""Неизменяемые каталоги снимков и атомарная публикация."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import uuid
from dataclasses import replace
from pathlib import Path

from neuro_reliability.models.block_e import IndexManifest
from neuro_reliability.models.block_e import ValidationReport
from neuro_reliability.models.corpus import CorpusSnapshot
from neuro_reliability.models.package import LoadedPackage
from neuro_reliability.models.schema_export import canonical_json
from neuro_reliability.models.schema_export import schema_bytes
from neuro_reliability.models.version import SCHEMA_VERSION
from neuro_reliability.storage.migrations import TARGET_VERSION
from neuro_reliability.storage.migrations import apply_0_1_1
from neuro_reliability.storage.migrations import load_package_bytes
from neuro_reliability.storage.migrations import synthetic_schema_bytes
from neuro_reliability.validators.context import ValidationContext
from neuro_reliability.validators.engine import validate_records
from neuro_reliability.validators.issues import blocks_publication

logger = logging.getLogger(__name__)


class PublicationBlocked(Exception):
    """Проверка запретила сменить указатель."""

    def __init__(self, report: ValidationReport) -> None:
        self.report = report
        super().__init__("публикация заблокирована проверкой")


class PublicationInterrupted(Exception):
    """Сбой на названном шаге. Указатель не переключается."""

    def __init__(self, step: str) -> None:
        self.step = step
        super().__init__(step)


class SnapshotStore:
    """Каталог снимков с указателем текущей публикации.

    Публикация пишет временный каталог, проверяет пакет и
    только потом переключает указатель. Сбой до переключения
    оставляет прежний снимок.
    """

    def __init__(self, root: Path) -> None:
        self.root = root

    def publish(
        self,
        package: bytes,
        *,
        context: ValidationContext | None = None,
        fail_at: str | None = None,
    ) -> str:
        """Опубликовать снимок 0.1.0 и сменить указатель."""
        facts = replace(
            context if context is not None else ValidationContext(),
            require_snapshots=True,
        )
        staged = self.root / ".staging" / uuid.uuid4().hex
        committed = False
        snapshot_id = ""
        try:
            staged.mkdir(parents=True)
            (staged / "package.json").write_bytes(package)
            (staged / "schema.json").write_bytes(schema_bytes())
            self._fail(fail_at, "staged")
            loaded = load_package_bytes((staged / "package.json").read_bytes())
            snapshot_id = loaded.manifest.snapshot_id
            if loaded.manifest.schema_version != SCHEMA_VERSION:
                raise ValueError("публикация принимает схему 0.1.0")
            final = self.root / "snapshots" / snapshot_id
            if final.exists():
                raise FileExistsError(snapshot_id)
            report = validate_records(
                loaded.collections,
                report_id=f"VR-{snapshot_id}",
                parsing_run_id=loaded.manifest.parsing_run_id,
                completed_at=loaded.manifest.published_at,
                context=facts,
                manifest=loaded.manifest,
            )
            if blocks_publication(report):
                logger.warning(
                    "публикация снимка %s заблокирована",
                    snapshot_id,
                )
                raise PublicationBlocked(report)
            self._fail(fail_at, "validated")
            final.parent.mkdir(parents=True, exist_ok=True)
            staged.rename(final)
            committed = True
            self._fail(fail_at, "committed")
            self._write_json(
                self.root / "pointers" / "edition.json",
                {"snapshot_id": snapshot_id},
            )
        except Exception:
            if not committed and staged.exists():
                shutil.rmtree(staged)
            raise
        logger.info("опубликован снимок %s", snapshot_id)
        return snapshot_id

    def current_snapshot_id(self) -> str | None:
        """Идентификатор снимка, на который указывает указатель."""
        return _pointer_value(
            self.root / "pointers" / "edition.json",
            "snapshot_id",
        )

    def read_snapshot(self, snapshot_id: str) -> LoadedPackage:
        """Прочитать снимок и сверить байты схемы."""
        folder = self.root / "snapshots" / snapshot_id
        payload = (folder / "package.json").read_bytes()
        schema = (folder / "schema.json").read_bytes()
        loaded = load_package_bytes(payload)
        digest = hashlib.sha256(schema).hexdigest()
        if digest != loaded.manifest.schema_checksum:
            raise ValueError("schema.json не совпал с манифестом")
        return loaded

    def migrate(
        self,
        snapshot_id: str,
        *,
        new_snapshot_id: str,
        published_at: str,
        context: ValidationContext | None = None,
    ) -> str:
        """Создать снимок 0.1.1, не изменяя каталог источника."""
        source = self.root / "snapshots" / snapshot_id / "package.json"
        original = source.read_bytes()
        parsed = json.loads(original)
        if not isinstance(parsed, dict):
            raise ValueError("пакет — объект JSON")
        migrated = apply_0_1_1(
            parsed,
            new_snapshot_id=new_snapshot_id,
            published_at=published_at,
        )
        payload = canonical_json(migrated)
        loaded = load_package_bytes(payload)
        facts = replace(
            context if context is not None else ValidationContext(),
            require_snapshots=True,
        )
        report = validate_records(
            loaded.collections,
            report_id=f"VR-{new_snapshot_id}",
            parsing_run_id=loaded.manifest.parsing_run_id,
            completed_at=published_at,
            context=facts,
            manifest=loaded.manifest,
        )
        if blocks_publication(report):
            raise PublicationBlocked(report)
        final = self.root / "snapshots" / new_snapshot_id
        if final.exists():
            raise FileExistsError(new_snapshot_id)
        staging = self.root / ".staging" / uuid.uuid4().hex
        staging.mkdir(parents=True)
        try:
            (staging / "package.json").write_bytes(payload)
            (staging / "schema.json").write_bytes(synthetic_schema_bytes())
            final.parent.mkdir(parents=True, exist_ok=True)
            staging.rename(final)
        except Exception:
            if staging.exists():
                shutil.rmtree(staging)
            raise
        if source.read_bytes() != original:
            raise ValueError("миграция изменила исходный снимок")
        if loaded.manifest.schema_version != TARGET_VERSION:
            raise ValueError("миграция не подняла schema_version")
        logger.info(
            "снимок %s мигрирован в %s",
            snapshot_id,
            new_snapshot_id,
        )
        return new_snapshot_id

    def publish_corpus(
        self,
        *,
        corpus_snapshot_id: str,
        snapshot_ids: list[str],
        published_at: str,
        generation_id: str | None = None,
        parent_corpus_snapshot_id: str | None = None,
    ) -> CorpusSnapshot:
        """Опубликовать набор снимков и сменить указатель корпуса."""
        payload: dict[str, object] = {
            "corpus_snapshot_id": corpus_snapshot_id,
            "snapshot_ids": snapshot_ids,
            "published_at": published_at,
        }
        if generation_id is not None:
            payload["generation_id"] = generation_id
        if parent_corpus_snapshot_id is not None:
            payload["parent_corpus_snapshot_id"] = parent_corpus_snapshot_id
        record = CorpusSnapshot.model_validate(payload)
        self._check_corpus(record)
        path = self.root / "corpus" / f"{corpus_snapshot_id}.json"
        if path.exists():
            raise FileExistsError(corpus_snapshot_id)
        self._write_json(path, record.model_dump(mode="json"))
        self._write_json(
            self.root / "pointers" / "corpus.json",
            {"corpus_snapshot_id": corpus_snapshot_id},
        )
        return record

    def current_corpus_id(self) -> str | None:
        """Идентификатор текущего набора корпуса."""
        return _pointer_value(
            self.root / "pointers" / "corpus.json",
            "corpus_snapshot_id",
        )

    def read_corpus(self, corpus_snapshot_id: str) -> CorpusSnapshot:
        """Прочитать неизменяемый набор."""
        path = self.root / "corpus" / f"{corpus_snapshot_id}.json"
        return CorpusSnapshot.model_validate(
            json.loads(path.read_text(encoding="utf-8"))
        )

    def _check_corpus(self, record: CorpusSnapshot) -> None:
        for snapshot_id in record.snapshot_ids:
            folder = self.root / "snapshots" / snapshot_id
            if not folder.is_dir():
                raise ValueError(f"снимок {snapshot_id} не опубликован")
        parent_id = record.parent_corpus_snapshot_id
        seen: set[str] = {record.corpus_snapshot_id}
        while parent_id is not None:
            if parent_id in seen:
                raise ValueError("цикл наборов корпуса")
            seen.add(parent_id)
            parent_path = self.root / "corpus" / f"{parent_id}.json"
            if not parent_path.is_file():
                raise ValueError("родительский набор не найден")
            parent = CorpusSnapshot.model_validate(
                json.loads(parent_path.read_text(encoding="utf-8"))
            )
            parent_id = parent.parent_corpus_snapshot_id
        if record.generation_id is None:
            return
        for snapshot_id in record.snapshot_ids:
            if not self._generation_ready(
                snapshot_id,
                record.generation_id,
            ):
                raise ValueError(
                    "поколение индекса не готово для всех снимков"
                )

    def _generation_ready(self, snapshot_id: str, generation_id: str) -> bool:
        loaded = self.read_snapshot(snapshot_id)
        manifests = loaded.collections.get("index_manifests", ())
        for item in manifests:
            if not isinstance(item, IndexManifest):
                continue
            ready = (
                item.snapshot_id == snapshot_id
                and item.generation_id == generation_id
                and item.state == "ready"
            )
            if ready:
                return True
        return False

    def _fail(self, fail_at: str | None, step: str) -> None:
        if fail_at == step:
            raise PublicationInterrupted(step)

    def _write_json(self, path: Path, payload: dict[str, object]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_bytes(canonical_json(payload))
        os.replace(temporary, path)


def _pointer_value(path: Path, key: str) -> str | None:
    if not path.is_file():
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        return None
    value = payload.get(key)
    if not isinstance(value, str) or value == "":
        return None
    return value
