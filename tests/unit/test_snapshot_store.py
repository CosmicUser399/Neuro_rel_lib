"""Атомарная публикация снимка, миграция и набор корпуса."""

from __future__ import annotations

import hashlib
from dataclasses import replace

import pytest

from neuro_reliability.models import IndexManifest
from neuro_reliability.models import build_package
from neuro_reliability.models import read_package
from neuro_reliability.storage import TARGET_VERSION
from neuro_reliability.storage import PublicationBlocked
from neuro_reliability.storage import PublicationInterrupted
from neuro_reliability.storage import SnapshotStore
from neuro_reliability.validators import TableCrossCheck
from tests.unit.package_factory import closed_world

_WHEN = "2026-12-08T09:04:00Z"
_SHA = (
    # SHA-256("abc"), пример формата из словаря.
    "ba7816bf8f01cfea414140de5dae2223"  # pragma: allowlist secret
    "b00361a396177a9cb410ff61f20015ad"  # pragma: allowlist secret
)


def _package(snapshot_id: str, collections=None) -> bytes:
    world = closed_world()
    rows = world.collections
    if collections is not None:
        rows = collections
    return build_package(
        snapshot_id=snapshot_id,
        version_id="V1",
        parsing_run_id="P1",
        published_at=_WHEN,
        collections=rows,
    )


def _index(snapshot_id: str, state: str) -> IndexManifest:
    return IndexManifest.model_validate(
        {
            "manifest_id": f"IM-{snapshot_id}",
            "snapshot_id": snapshot_id,
            "generation_id": "GEN1",
            "backend": "qdrant",
            "state": state,
            "settings_revision": "cfg-1",
            "item_count": 1,
            "created_at": _WHEN,
            "source_checksum": _SHA,
        }
    )


def test_failure_mid_publish_keeps_previous_snapshot(tmp_path) -> None:
    world = closed_world()
    store = SnapshotStore(tmp_path)
    first = _package("S1")
    store.publish(first, context=world.context)
    before = hashlib.sha256(
        (tmp_path / "snapshots" / "S1" / "package.json").read_bytes()
    ).hexdigest()
    second = _package("S2")
    with pytest.raises(PublicationInterrupted) as caught:
        store.publish(second, context=world.context, fail_at="validated")
    assert caught.value.step == "validated"
    assert store.current_snapshot_id() == "S1"
    assert not (tmp_path / "snapshots" / "S2").exists()
    assert (
        hashlib.sha256(
            (tmp_path / "snapshots" / "S1" / "package.json").read_bytes()
        ).hexdigest()
        == before
    )
    loaded = store.read_snapshot("S1")
    assert loaded.manifest.schema_version == "0.1.0"
    with pytest.raises(PublicationInterrupted):
        store.publish(second, context=world.context, fail_at="committed")
    assert store.current_snapshot_id() == "S1"
    assert (tmp_path / "snapshots" / "S2").is_dir()
    assert store.read_snapshot("S1").manifest.snapshot_id == "S1"


def test_validation_failure_does_not_switch_pointer(tmp_path) -> None:
    world = closed_world()
    store = SnapshotStore(tmp_path)
    store.publish(_package("S1"), context=world.context)
    empty = replace(world.context, profile_snapshots=set())
    with pytest.raises(PublicationBlocked):
        store.publish(_package("S2"), context=empty)
    assert store.current_snapshot_id() == "S1"
    assert not (tmp_path / "snapshots" / "S2").exists()


def test_warning_does_not_block_publish(tmp_path) -> None:
    world = closed_world()
    primary = (
        "Страница 2\n"
        "<table><tr><td>250 и более, но менее 250</td></tr></table>\n"
    )
    cross = "Страница 2\n250 и более, но менее 2500\n"
    facts = replace(
        world.context,
        table_checks=[TableCrossCheck(primary_text=primary, cross_text=cross)],
    )
    store = SnapshotStore(tmp_path)
    assert store.publish(_package("S1"), context=facts) == "S1"
    assert store.current_snapshot_id() == "S1"


def test_migration_keeps_old_snapshot_readable(tmp_path) -> None:
    world = closed_world()
    store = SnapshotStore(tmp_path)
    store.publish(_package("S1"), context=world.context)
    original = (tmp_path / "snapshots" / "S1" / "package.json").read_bytes()
    store.migrate(
        "S1",
        new_snapshot_id="S1a",
        published_at="2026-12-08T10:00:00Z",
        context=world.context,
    )
    assert (
        tmp_path / "snapshots" / "S1" / "package.json"
    ).read_bytes() == original
    old = store.read_snapshot("S1")
    new = store.read_snapshot("S1a")
    assert old.manifest.schema_version == "0.1.0"
    assert new.manifest.schema_version == TARGET_VERSION
    assert new.manifest.parent_snapshot_id == "S1"
    assert old.collections["documents"] == new.collections["documents"]
    assert store.current_snapshot_id() == "S1"
    migrated = (tmp_path / "snapshots" / "S1a" / "package.json").read_bytes()
    with pytest.raises(ValueError):
        read_package(migrated)


def test_corpus_generation_and_previous_pointer(tmp_path) -> None:
    world = closed_world()
    store = SnapshotStore(tmp_path)
    ready = clone_with_index("S1", "ready")
    building = clone_with_index("S2", "building")
    store.publish(
        _package("S1", ready),
        context=world.context,
    )
    store.publish(
        _package("S2", building),
        context=world.context,
    )
    store.publish_corpus(
        corpus_snapshot_id="CS0",
        snapshot_ids=["S1"],
        published_at=_WHEN,
    )
    assert store.current_corpus_id() == "CS0"
    with pytest.raises(ValueError, match="не готово"):
        store.publish_corpus(
            corpus_snapshot_id="CS1",
            snapshot_ids=["S1", "S2"],
            published_at=_WHEN,
            generation_id="GEN1",
        )
    assert store.current_corpus_id() == "CS0"
    published = store.publish_corpus(
        corpus_snapshot_id="CS2",
        snapshot_ids=["S1"],
        published_at=_WHEN,
        generation_id="GEN1",
        parent_corpus_snapshot_id="CS0",
    )
    assert published.generation_id == "GEN1"
    assert store.current_corpus_id() == "CS2"
    assert store.read_corpus("CS0").snapshot_ids == ["S1"]


def clone_with_index(snapshot_id: str, state: str):
    world = closed_world()
    collections = {
        name: list(rows) for name, rows in world.collections.items()
    }
    collections["index_manifests"] = [_index(snapshot_id, state)]
    return collections
