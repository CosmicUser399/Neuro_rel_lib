"""Каталог допуска: SYN-D5 виден только своему пользователю."""

from __future__ import annotations

from pathlib import Path

import yaml

from neuro_reliability.access.grants import AccessGrant
from neuro_reliability.models.package import build_package
from neuro_reliability.query.catalog import CatalogEditionSource
from neuro_reliability.query.catalog import SnapshotCatalog
from neuro_reliability.query.catalog import build_entries
from neuro_reliability.query.catalog import sources_from_packages
from neuro_reliability.storage.migrations import load_package_bytes
from tests.unit.package_factory import closed_world

_ROOT = Path(__file__).resolve().parents[2]
_SYN = _ROOT / "fixtures" / "synthetic"


def test_user_a_does_not_see_personal_document() -> None:
    catalog = SnapshotCatalog("CS1", _manifest_sources())
    visible_a = {item.document_id for item in catalog.entries("user-a")}
    visible_b = {item.document_id for item in catalog.entries("user-b")}
    assert "SYN-D5" not in visible_a
    assert "SYN-D5" in visible_b
    restricted = {
        item.document_id: item
        for item in catalog.entries("user-b")
        if item.restricted
    }
    assert restricted["SYN-D4"].show_fragment is False
    assert "SYN-D4" in visible_a
    own = next(
        item
        for item in catalog.entries("user-b")
        if item.document_id == "SYN-D5"
    )
    assert own.show_fragment is True
    assert own.restricted is False


def test_two_editions_stay_one_document() -> None:
    entries = build_entries(_manifest_sources(), "user-a")
    d1 = next(item for item in entries if item.document_id == "SYN-D1")
    assert len(d1.editions) == 2
    assert {item.edition_label for item in d1.editions} == {
        "редакция V0",
        "редакция V1",
    }


def test_package_grant_hides_document_from_other_user() -> None:
    world = closed_world()
    raw = build_package(
        snapshot_id="S1",
        version_id="V1",
        parsing_run_id="P1",
        published_at=world.published_at,
        collections=world.collections,
    )
    loaded = load_package_bytes(raw)
    grant = AccessGrant.model_validate(
        {
            "grant_id": "G1",
            "artifact_id": "A1",
            "basis": "личный контур",
            "allow_storage": True,
            "allow_extraction": True,
            "send_to_provider": False,
            "allow_indexing": False,
            "show_fragment": False,
            "audience_keys": ["user-b"],
            "status": "confirmed",
            "reviewed_at": "2026-12-08T09:00:00Z",
        }
    )
    sources = sources_from_packages([loaded], [grant])
    assert build_entries(sources, "user-a") == []
    visible = build_entries(sources, "user-b")
    assert len(visible) == 1
    assert visible[0].restricted is True
    assert visible[0].show_fragment is False


def _manifest_sources() -> list[CatalogEditionSource]:
    sources: list[CatalogEditionSource] = []
    paths = sorted(_SYN.rglob("manifest.yaml"))
    for path in paths:
        payload = yaml.safe_load(path.read_text(encoding="utf-8"))
        access = payload["access"]
        title = payload["passport"]["titles"][0]["text"]
        indexed = bool(
            access["allow_indexing"] and access["send_to_provider"]
        )
        sources.append(
            CatalogEditionSource(
                document_id=payload["document_key"],
                designation=payload["original_designation"],
                title=title,
                document_type=payload["document_type"],
                language=payload["language"],
                version_id=str(payload["edition_key"]),
                edition_label=payload.get("edition_label"),
                audience_keys=tuple(access["audience_keys"]),
                show_fragment=bool(access["show_fragment"]),
                indexed=indexed,
            )
        )
    return sources
