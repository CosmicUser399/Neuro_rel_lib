"""Сверка меток «Страница N» и карточка цитаты."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

from neuro_reliability.ingestion.pages import confirm_page_alignment
from neuro_reliability.ingestion.pages import quote_card
from neuro_reliability.ingestion.pdf_text import PdfPageText
from neuro_reliability.ingestion.pdf_text import read_pdf_pages
from neuro_reliability.ingestion.pipeline import ingest
from neuro_reliability.models.block_a import ExtractionRun
from neuro_reliability.models.block_a import SourceArtifact
from neuro_reliability.models.block_a import SourceLocation
from neuro_reliability.models.block_b import StructuralElement
from neuro_reliability.models.package import LoadedPackage
from neuro_reliability.models.selectors import PdfSelector
from neuro_reliability.models.selectors import TextSelector
from neuro_reliability.storage.snapshots import SnapshotStore

_ROOT = Path(__file__).resolve().parents[2]
_D2 = _ROOT / "fixtures" / "synthetic" / "syn-d2"
_WHEN = "2026-12-08T09:04:00Z"
_NEEDLE = "Паспорт стенда ведётся"


def test_syn_d2_labels_confirm_whole_pages() -> None:
    """Совпавшие метки дают страницу целиком, без рамки."""
    md = (_D2 / "source.md").read_text(encoding="utf-8")
    txt = (_D2 / "source.txt").read_text(encoding="utf-8")
    pages = read_pdf_pages((_D2 / "original.pdf").read_bytes())
    assert pages is not None
    alignment = confirm_page_alignment(md, txt, pages)
    assert alignment.status == "confirmed"
    assert alignment.method == "page_label_v1"
    assert alignment.tool == "pypdf"
    assert alignment.tool_version
    assert len(alignment.spans) == 6
    for index, span in enumerate(alignment.spans):
        assert span.page_index == index
        assert span.printed_label == f"Страница {index + 1}"
        assert "Страница" not in md[span.start : span.end]
        assert span.end > span.start


def test_shifted_pdf_rejects_the_whole_file() -> None:
    """Сдвиг на одну страницу отклоняет файл целиком."""
    md = (_D2 / "source.md").read_text(encoding="utf-8")
    txt = (_D2 / "source.txt").read_text(encoding="utf-8")
    pages = read_pdf_pages(
        (_D2 / "original-shifted.pdf").read_bytes()
    )
    alignment = confirm_page_alignment(md, txt, pages)
    assert alignment.status == "rejected"
    assert alignment.spans == ()
    assert alignment.reason == "метка PDF не совпала со страницей"


def test_skip_repeat_and_txt_mismatch_reject() -> None:
    """Пропуск, повтор и расхождение MD с TXT бракуют сверку."""
    pages = (
        PdfPageText("Страница 1\nабзац", 10.0, 10.0),
        PdfPageText("Страница 2\nещё", 10.0, 10.0),
    )
    paired = "Страница 1\nабзац\nСтраница 2\nещё\n"
    assert (
        confirm_page_alignment(paired, paired, pages).status
        == "confirmed"
    )
    skipped = "Страница 1\nабзац\nСтраница 3\n"
    assert (
        confirm_page_alignment(skipped, skipped, pages).status
        == "rejected"
    )
    repeated = "Страница 1\nабзац\nСтраница 1\nещё\n"
    assert (
        confirm_page_alignment(repeated, repeated, pages).status
        == "rejected"
    )
    other = "Страница 1\nабзац\nСтраница 9\n"
    assert (
        confirm_page_alignment(paired, other, pages).status
        == "rejected"
    )
    assert (
        confirm_page_alignment(paired, paired, None).status
        == "rejected"
    )


def test_absent_labels_do_not_invent_a_page() -> None:
    """Без меток страница первоисточника не назначается."""
    pages = (PdfPageText("текст без колонтитула", 10.0, 10.0),)
    alignment = confirm_page_alignment("абзац\n", "абзац\n", pages)
    assert alignment.status == "absent"
    assert alignment.spans == ()


def test_quote_card_rejects_foreign_page() -> None:
    """E07: чужая метка не проходит, локатор MD допустим."""
    text = _text_location()
    page = _page_location("Страница 3", 2)
    shown = quote_card(text, page, artifact_name="source.md")
    assert shown.accepted
    assert shown.pdf_page == 3
    assert shown.locator_label == (
        "PDF, страница целиком, метка «Страница 3»"
    )
    foreign = quote_card(
        text,
        page,
        artifact_name="source.md",
        claimed_printed_label="Страница 1",
    )
    assert not foreign.accepted
    assert foreign.pdf_page is None
    assert foreign.reason == "чужая печатная страница"
    plain = quote_card(text, None, artifact_name="source.md")
    assert plain.accepted
    assert plain.pdf_page is None
    assert "символы [0,4)" in plain.locator_label
    assert "source.md" in plain.locator_label
    assert "не подтверждена" in plain.locator_label
    claimed = quote_card(
        text,
        None,
        artifact_name="source.md",
        claimed_printed_label="Страница 1",
    )
    assert not claimed.accepted
    assert claimed.reason == "страница не подтверждена"


def test_syn_d2_ingest_shows_confirmed_page(tmp_path: Path) -> None:
    """На SYN-D2 карточка показывает подтверждённую страницу."""
    root = tmp_path / "corpus"
    result = ingest(
        _D2 / "manifest.yaml",
        root=root,
        published_at=_WHEN,
    )
    assert result.published
    assert result.validation_status == "Validated"
    assert not any(item.startswith("A13") for item in result.issues)
    assert not any(item.startswith("A16") for item in result.issues)
    package = SnapshotStore(root).read_snapshot(result.snapshot_id or "")
    place, upstream = _segment(package, _NEEDLE)
    assert isinstance(upstream, SourceLocation)
    page = upstream.selector
    assert isinstance(page, PdfSelector)
    assert page.box is None
    assert page.page_index == 2
    assert page.printed_label == "Страница 3"
    card = quote_card(place, upstream, artifact_name="source.md")
    assert card.accepted
    assert card.pdf_page == 3
    assert "целиком" in card.locator_label
    assert "не подтверждена" not in card.locator_label
    foreign = quote_card(
        place,
        upstream,
        artifact_name="source.md",
        claimed_printed_label="Страница 1",
    )
    assert not foreign.accepted
    _assert_same_original(package, upstream)
    _assert_configuration(root, package)
    assert result.parsing_run_id is not None
    path = (
        root
        / "registry"
        / "page_maps"
        / f"{result.parsing_run_id}.json"
    )
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["schema_version"] == "page-alignment-v1"
    assert len(document["pages"]) == 6
    assert "box" not in path.read_text(encoding="utf-8")
    assert isinstance(place.selector, TextSelector)
    span = document["pages"][2]
    assert span["start"] <= place.selector.start
    assert place.selector.end <= span["end"]


def test_shifted_ingest_keeps_md_locator(tmp_path: Path) -> None:
    """Отклонённый PDF оставляет цитату на локаторе MD."""
    folder = tmp_path / "edition"
    shutil.copytree(_D2, folder)
    original = (folder / "original.pdf").read_bytes()
    shifted = (folder / "original-shifted.pdf").read_bytes()
    (folder / "original.pdf").write_bytes(shifted)
    manifest = folder / "manifest.yaml"
    text = manifest.read_text(encoding="utf-8")
    text = text.replace(
        hashlib.sha256(original).hexdigest(),
        hashlib.sha256(shifted).hexdigest(),
        1,
    )
    text = text.replace(
        "byte_size: 3550",
        f"byte_size: {len(shifted)}",
        1,
    )
    manifest.write_text(text, encoding="utf-8")
    root = tmp_path / "corpus"
    result = ingest(manifest, root=root, published_at=_WHEN)
    assert result.published
    assert not any(item.startswith("A13") for item in result.issues)
    assert not any(item.startswith("A16") for item in result.issues)
    package = SnapshotStore(root).read_snapshot(result.snapshot_id or "")
    place, upstream = _segment(package, _NEEDLE)
    assert upstream is None
    card = quote_card(place, None, artifact_name="source.md")
    assert card.accepted
    assert card.pdf_page is None
    assert "source.md" in card.locator_label
    assert "не подтверждена" in card.locator_label
    assert result.parsing_run_id is not None
    assert not (
        root / "registry" / "page_maps" / f"{result.parsing_run_id}.json"
    ).is_file()
    _assert_configuration(root, package)


def _text_location() -> SourceLocation:
    return SourceLocation.model_validate(
        {
            "location_id": "S0001",
            "artifact_id": "A2",
            "selector": {"kind": "text", "start": 0, "end": 4},
        }
    )


def _page_location(label: str, page_index: int) -> SourceLocation:
    return SourceLocation.model_validate(
        {
            "location_id": "PG0001",
            "artifact_id": "A1",
            "selector": {
                "kind": "pdf",
                "page_index": page_index,
                "printed_label": label,
            },
        }
    )


def _segment(
    package: LoadedPackage,
    needle: str,
) -> tuple[SourceLocation, SourceLocation | None]:
    locations = {
        item.location_id: item
        for item in package.collections["source_locations"]
        if isinstance(item, SourceLocation)
    }
    for element in package.collections["structural_elements"]:
        if not isinstance(element, StructuralElement):
            continue
        for segment in element.segments:
            if needle not in segment.text:
                continue
            place = locations[segment.source_location_id]
            upstream = None
            if place.upstream_location_ids:
                upstream = locations[place.upstream_location_ids[0]]
            return place, upstream
    raise AssertionError(needle)


def _assert_same_original(
    package: LoadedPackage,
    upstream: SourceLocation,
) -> None:
    run = package.collections["extraction_runs"][0]
    assert isinstance(run, ExtractionRun)
    assert upstream.artifact_id == run.input_artifact_id
    original = next(
        item
        for item in package.collections["source_artifacts"]
        if isinstance(item, SourceArtifact)
        and item.artifact_id == upstream.artifact_id
    )
    assert original.kind == "original"


def _assert_configuration(root: Path, package: LoadedPackage) -> None:
    run = package.collections["extraction_runs"][0]
    assert isinstance(run, ExtractionRun)
    path = (
        root
        / "registry"
        / "configurations"
        / f"{run.configuration_sha256}.json"
    )
    raw = path.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == run.configuration_sha256
    payload = json.loads(raw)
    recorded = payload["page_alignment"]
    assert recorded["method"] == "page_label_v1"
    assert recorded["tool"] == "pypdf"
    assert recorded["tool_version"]
