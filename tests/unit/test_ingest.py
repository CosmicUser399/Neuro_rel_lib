"""Регистрация, паспорт, аннотации и публикация конвейера."""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

import pytest

from neuro_reliability.access.grants import GrantRegistry
from neuro_reliability.cli import main
from neuro_reliability.ingestion.passport import evidenced_dates
from neuro_reliability.ingestion.pipeline import ingest
from neuro_reliability.models.block_a import Document
from neuro_reliability.models.block_a import DocumentVersion
from neuro_reliability.models.block_b import StructuralElement
from neuro_reliability.models.block_d import Annotation
from neuro_reliability.models.block_d import DocumentAmendment
from neuro_reliability.models.block_d import DocumentReference
from neuro_reliability.models.package import LoadedPackage
from neuro_reliability.models.partial_date import PartialDate
from neuro_reliability.storage.blobs import BlobRejected
from neuro_reliability.storage.blobs import BlobStore
from neuro_reliability.storage.blobs import import_key
from neuro_reliability.storage.blobs import reject_escape
from neuro_reliability.storage.snapshots import SnapshotStore

_ROOT = Path(__file__).resolve().parents[2]
_WHEN = "2026-12-08T09:04:00Z"
_EDITIONS = (
    "fixtures/synthetic/syn-d1/v0/manifest.yaml",
    "fixtures/synthetic/syn-d1/v1/manifest.yaml",
    "fixtures/synthetic/syn-d2/manifest.yaml",
    "fixtures/synthetic/syn-d3/manifest.yaml",
    "fixtures/synthetic/syn-d4/manifest.yaml",
    "fixtures/synthetic/syn-d5/manifest.yaml",
)


def test_registration_keeps_artifact_id(tmp_path: Path) -> None:
    """Повтор ключа сохраняет artifact_id и не меняет storage_key."""
    raw = b"bytes"
    digest = hashlib.sha256(raw).hexdigest()
    key = import_key(
        digest,
        kind="original",
        role=None,
        encoding=None,
    )
    store = BlobStore(tmp_path)
    fields = {
        "kind": "original",
        "fmt": "pdf",
        "media_type": "application/pdf",
        "registered_at": "2026-12-08T09:00:00Z",
        "idempotency_key": key,
    }
    first = store.register(raw, **fields)
    second = store.register(raw, **fields)
    assert first.artifact_id == second.artifact_id
    assert first.storage_key == f"blobs/{digest}"
    with pytest.raises(BlobRejected):
        reject_escape("../a.pdf")
    with pytest.raises(BlobRejected):
        store.refuse_new_key(first.artifact_id, "blobs/other")


def test_date_without_evidence_is_dropped() -> None:
    """Дата без локатора не попадает в паспорт."""
    empty = evidenced_dates(
        {"publication_date": {"year": 2032, "month": 1, "day": 15}},
        {},
    )
    kept = evidenced_dates(
        {"publication_date": {"year": 2032, "month": 1, "day": 15}},
        {"publication_date": "loc-bulletin"},
    )
    assert empty == {}
    assert "publication_date" in kept
    assert "created_at" not in kept


def test_unconfirmed_grant_quarantines(tmp_path: Path) -> None:
    """Неподтверждённый допуск не публикует снимок."""
    folder = tmp_path / "edition"
    manifest = _copy_edition("fixtures/synthetic/syn-d5", folder)
    _replace(manifest, "status: confirmed", "status: unconfirmed")
    result = _run(manifest, tmp_path / "corpus")
    assert result.publication_status == "Quarantine"
    assert result.index_status == "Blocked"
    assert result.snapshot_id is None
    assert SnapshotStore(tmp_path / "corpus").current_snapshot_id() is None
    grants = GrantRegistry(tmp_path / "corpus").load()
    assert grants
    assert grants[0].status == "unconfirmed"
    assert list((tmp_path / "corpus" / "quarantine").glob("*.json"))


def test_edition_without_pdf_is_not_published(tmp_path: Path) -> None:
    """Без PDF-оригинала редакция остаётся вне снимка."""
    folder = tmp_path / "edition"
    manifest = _copy_edition("fixtures/synthetic/syn-d5", folder)
    text = manifest.read_text(encoding="utf-8")
    start = text.index("  - path: original.pdf")
    end = text.index("  - path: source.md")
    manifest.write_text(text[:start] + text[end:], encoding="utf-8")
    result = _run(manifest, tmp_path / "corpus")
    assert result.publication_status == "Quarantine"
    assert result.quarantine_reason is not None
    assert "PDF" in result.quarantine_reason


def test_synthetic_editions_publish_and_repeat(
    tmp_path: Path,
) -> None:
    """SYN-D1…D5 публикуются, повтор D5 и сбой не портят снимок."""
    root = tmp_path / "corpus"
    results = {
        relative: _run(_ROOT / relative, root) for relative in _EDITIONS
    }
    assert all(item.published for item in results.values())
    limited = results["fixtures/synthetic/syn-d4/manifest.yaml"]
    assert limited.index_status == "Blocked"
    personal = results["fixtures/synthetic/syn-d5/manifest.yaml"]
    assert personal.index_status == "Pending"
    before = _snapshot_names(root)
    second = _run(_ROOT / "fixtures/synthetic/syn-d5/manifest.yaml", root)
    assert second.idempotent
    assert second.snapshot_id == personal.snapshot_id
    assert _snapshot_names(root) == before
    store = SnapshotStore(root)
    assert store.current_snapshot_id() == personal.snapshot_id
    _assert_predecessor(store, results)
    _assert_passport(store, personal.snapshot_id)
    _assert_syn_d2(store, results)
    _assert_gq05(store, results)
    failed = _interrupt(root)
    assert failed.interrupted
    assert failed.publication_status == "Quarantine"
    assert failed.index_status == "Blocked"
    assert store.current_snapshot_id() == personal.snapshot_id
    store.read_snapshot(personal.snapshot_id or "")
    missing = _bad_quote(tmp_path)
    quoted = _run(missing, root)
    assert quoted.publication_status == "Quarantine"
    assert quoted.index_status == "Blocked"
    assert store.current_snapshot_id() == personal.snapshot_id


def test_cli_ingest_exits_zero(tmp_path: Path) -> None:
    """Команда neuro-rel ingest публикует манифест."""
    code = main(
        [
            "ingest",
            "fixtures/synthetic/syn-d5/manifest.yaml",
            "--root",
            str(tmp_path),
            "--published-at",
            _WHEN,
        ]
    )
    assert code == 0
    assert SnapshotStore(tmp_path).current_snapshot_id() is not None


def _run(manifest: Path, root: Path, **kwargs: str) -> object:
    return ingest(
        manifest,
        root=root,
        published_at=kwargs.get("published_at", _WHEN),
        fail_at=kwargs.get("fail_at"),
    )


def _copy_edition(relative: str, dest: Path) -> Path:
    shutil.copytree(_ROOT / relative, dest)
    return dest / "manifest.yaml"


def _replace(path: Path, old: str, new: str) -> None:
    path.write_text(
        path.read_text(encoding="utf-8").replace(old, new, 1),
        encoding="utf-8",
    )


def _snapshot_names(root: Path) -> set[str]:
    folder = root / "snapshots"
    if not folder.is_dir():
        return set()
    return {path.name for path in folder.iterdir()}


def _interrupt(root: Path):
    folder = root.parent / "broken"
    manifest = _copy_edition("fixtures/synthetic/syn-d3", folder)
    _replace(manifest, "document_key: SYN-D3", "document_key: SYN-D3B")
    return ingest(
        manifest,
        root=root,
        published_at=_WHEN,
        fail_at="validated",
    )


def _bad_quote(tmp_path: Path) -> Path:
    manifest = _copy_edition(
        "fixtures/synthetic/syn-d5",
        tmp_path / "bad-quote",
    )
    _replace(
        manifest,
        'quote: "Личный журнал контура"',
        'quote: "НЕТ ТАКОЙ ЦИТАТЫ"',
    )
    return manifest


def _package(store: SnapshotStore, snapshot_id: str | None) -> LoadedPackage:
    assert snapshot_id is not None
    return store.read_snapshot(snapshot_id)


def _assert_predecessor(store: SnapshotStore, results: dict) -> None:
    early = _package(
        store,
        results[
            "fixtures/synthetic/syn-d1/v0/manifest.yaml"
        ].snapshot_id,
    )
    later = _package(
        store,
        results[
            "fixtures/synthetic/syn-d1/v1/manifest.yaml"
        ].snapshot_id,
    )
    v0 = _version(early, "V0")
    v1 = _version(later, "V1")
    assert v1.predecessor_version_id == v0.version_id


def _assert_passport(store: SnapshotStore, snapshot_id: str | None) -> None:
    package = _package(store, snapshot_id)
    document = package.collections["documents"][0]
    assert isinstance(document, Document)
    version = package.collections["document_versions"][0]
    assert isinstance(version, DocumentVersion)
    assert version.publication_date is None
    assert document.created_at == "2026-12-08T09:00:00Z"
    assert document.created_at != document.updated_at


def _assert_syn_d2(store: SnapshotStore, results: dict) -> None:
    package = _package(
        store,
        results["fixtures/synthetic/syn-d2/manifest.yaml"].snapshot_id,
    )
    notes = _annotations(package)
    dual = _note_with(notes, "1 апреля 2032")
    assert "1 июня 2032" in dual.original_text
    assert "предыдущую редакцию" in dual.original_text
    assert dual.effective_date is None
    nodate = _note_with(notes, "Пункт в редакции Синтетического акта")
    assert nodate.effective_date is None
    limited = _note_with(notes, "не применяются до")
    assert _ymd(limited.applicability_date) == (2032, 7, 1)
    split = _note_with(notes, "Абзац в редакции")
    assert "См." in split.original_text
    assert "предыдущую редакцию" in split.original_text
    amendments = _amendments(package)
    mixed = _amendment_with(amendments, "1 апреля 2032")
    assert mixed.amendment_type == "mixed"
    assert mixed.effective_date is None
    assert mixed.validation_status == "needs_review"
    dates = {_ymd(item.effective_date) for item in mixed.operations}
    assert dates == {(2032, 4, 1), (2032, 6, 1)}
    history = _amendment_with(amendments, "вступили в силу")
    assert history.validation_status == "needs_review"
    assert history.amending_document_designation is not None
    assert "СИНТ-ИЗМ-02" in history.amending_document_designation
    for element in package.collections["structural_elements"]:
        assert isinstance(element, StructuralElement)
        if element.element_type == "clause" and element.text:
            assert "не применяются" not in element.text
    references = package.collections["document_references"]
    assert any(
        isinstance(item, DocumentReference)
        and "СИНТ-ИЗМ-02" in item.original_reference_text
        for item in references
    )


def _assert_gq05(store: SnapshotStore, results: dict) -> None:
    package = _package(
        store,
        results[
            "fixtures/synthetic/syn-d1/v1/manifest.yaml"
        ].snapshot_id,
    )
    note = _note_with(_annotations(package), "Изменение № 1")
    assert note.effective_date is None
    assert _ymd(note.applicability_date) == (2032, 6, 1)
    amendment = _amendment_with(_amendments(package), "Изменение № 1")
    assert amendment.effective_date is None
    by_effective = {
        _ymd(item.effective_date): item for item in amendment.operations
    }
    march = by_effective[(2032, 3, 1)]
    april = by_effective[(2032, 4, 1)]
    assert march.applicability_date is None
    assert _ymd(april.applicability_date) == (2032, 6, 1)
    assert _ymd(april.effective_date) != _ymd(march.effective_date)


def _annotations(package: LoadedPackage) -> list[Annotation]:
    return [
        item
        for item in package.collections.get("annotations", ())
        if isinstance(item, Annotation)
    ]


def _amendments(package: LoadedPackage) -> list[DocumentAmendment]:
    return [
        item
        for item in package.collections.get("document_amendments", ())
        if isinstance(item, DocumentAmendment)
    ]


def _note_with(notes: list[Annotation], needle: str) -> Annotation:
    found = [item for item in notes if needle in item.original_text]
    assert len(found) == 1
    return found[0]


def _amendment_with(
    rows: list[DocumentAmendment],
    needle: str,
) -> DocumentAmendment:
    found = [item for item in rows if needle in item.original_text]
    assert len(found) == 1
    return found[0]


def _version(package: LoadedPackage, key: str) -> DocumentVersion:
    for item in package.collections["document_versions"]:
        assert isinstance(item, DocumentVersion)
        if item.edition_key == key:
            return item
    raise AssertionError(key)


def _ymd(
    value: PartialDate | None,
) -> tuple[int, int | None, int | None] | None:
    if value is None:
        return None
    return (value.year, value.month, value.day)
