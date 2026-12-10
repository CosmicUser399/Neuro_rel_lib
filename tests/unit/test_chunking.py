"""Parent-child чанкинг и запрет цитаты из поискового текста."""

from __future__ import annotations

from neuro_reliability.models.block_b import StructuralElement
from neuro_reliability.models.block_e import content_sha256_for
from neuro_reliability.retrieval.chunking import build_chunks
from neuro_reliability.retrieval.chunking import normative_text
from neuro_reliability.retrieval.constants import CHUNKING_VERSION
from neuro_reliability.retrieval.search_text import linearize_search_text
from neuro_reliability.retrieval.tokenizer import token_count
from tests.unit.package_factory import make_element

_SNAPSHOT = "S1"
_DOC = "D1"


def _title(element: StructuralElement, title: str) -> StructuralElement:
    return element.model_copy(update={"title": title})


def _node(
    element_id: str,
    parent_id: str | None,
    path: list[str],
    element_type: str,
    *,
    number: str | None = None,
    title: str | None = None,
    text: str | None = None,
    order_index: int = 0,
    original_type: str | None = None,
) -> StructuralElement:
    element = make_element(
        element_id,
        parent_id=parent_id,
        path=path,
        element_type=element_type,
        number=number,
        text=text,
        order_index=order_index,
        original_type=original_type,
    )
    if title is None:
        return element
    return _title(element, title)


def _chunks(elements: list[StructuralElement]):
    return build_chunks(
        elements,
        snapshot_id=_SNAPSHOT,
        document_id=_DOC,
        version_id="V1",
        parsing_run_id="P1",
        language="ru",
    )


def _law() -> list[StructuralElement]:
    root = _node("E0", None, ["E0"], "document_root")
    chapter = _node(
        "E1",
        "E0",
        ["E0", "E1"],
        "chapter",
        number="II",
        title="ОСНОВЫ",
        text="ОСНОВЫ",
    )
    article = _node(
        "E2",
        "E1",
        ["E0", "E1", "E2"],
        "article",
        number="2",
        title="Требования",
        text="Требования",
    )
    clause = _node(
        "E3",
        "E2",
        ["E0", "E1", "E2", "E3"],
        "clause",
        number="1",
        text="1. Держать давление.",
    )
    return [root, chapter, article, clause]


def test_clause_search_text_uses_heading_path() -> None:
    chunks = _chunks(_law())
    clause = next(
        item
        for item in chunks
        if item.source_element_ids == ["E3"]
    )
    assert clause.text == (
        "Глава II. ОСНОВЫ → Статья 2. Требования → "
        "Пункт 1. Держать давление."
    )
    assert clause.chunk_type == "structural_element"
    assert clause.document_id == "D1"
    assert clause.version_id == "V1"
    assert clause.parsing_run_id == "P1"
    assert clause.snapshot_id == "S1"
    assert clause.hierarchy_path == ["E0", "E1", "E2", "E3"]
    assert clause.source_element_ids == ["E3"]
    assert clause.source_locations == ["L1"]
    assert clause.chunking_version == CHUNKING_VERSION
    assert clause.chunking_strategy == "parent-child"
    assert clause.content_sha256 == content_sha256_for(clause.text)
    assert clause.token_count == token_count(clause.text)
    parent = next(item for item in chunks if item.chunk_id == clause.parent_id)
    assert parent.chunk_type == "parent_context"
    assert parent.source_element_ids == ["E2"]
    assert parent.version_id == clause.version_id
    assert parent.snapshot_id == clause.snapshot_id


def test_chunk_ids_are_stable() -> None:
    first = _chunks(_law())
    second = _chunks(_law())
    assert [item.chunk_id for item in first] == [
        item.chunk_id for item in second
    ]


def test_article_without_clauses_is_its_own_chunk() -> None:
    elements = [
        _node("E0", None, ["E0"], "document_root"),
        _node(
            "E2",
            "E0",
            ["E0", "E2"],
            "article",
            number="15",
            title="Краткое правило",
            text="Статья 15. Краткое правило\nПравило действует без пунктов.",
        ),
    ]
    structural = [
        item
        for item in _chunks(elements)
        if item.chunk_type == "structural_element"
    ]
    assert len(structural) == 1
    assert structural[0].source_element_ids == ["E2"]
    assert "Правило действует без пунктов." in structural[0].text
    assert "Статья 15. Краткое правило" in structural[0].text
    assert "14_1" not in structural[0].text


def test_article_number_keeps_underscore() -> None:
    elements = [
        _node("E0", None, ["E0"], "document_root"),
        _node(
            "E2",
            "E0",
            ["E0", "E2"],
            "article",
            number="14_1",
            title="Особые",
            text="Статья 14_1. Особые",
        ),
    ]
    chunk = _chunks(elements)[0]
    assert "Статья 14_1. Особые" in chunk.text
    assert "Статья 14." not in chunk.text


def test_preamble_is_separate_from_clauses() -> None:
    elements = [
        _node("E0", None, ["E0"], "document_root"),
        _node(
            "E2",
            "E0",
            ["E0", "E2"],
            "article",
            number="3",
            title="Заголовок",
            text="Заголовок\nПреамбула нормы.",
        ),
        _node(
            "E3",
            "E2",
            ["E0", "E2", "E3"],
            "clause",
            number="1",
            text="1. Пункт нормы.",
            order_index=0,
        ),
    ]
    chunks = _chunks(elements)
    structural = [
        item for item in chunks if item.chunk_type == "structural_element"
    ]
    preamble = next(
        item for item in structural if item.source_element_ids == ["E2"]
    )
    clause = next(
        item for item in structural if item.source_element_ids == ["E3"]
    )
    assert "Преамбула нормы." in preamble.text
    assert "Пункт нормы." not in preamble.text
    assert "Преамбула" not in clause.text
    assert any(
        item.chunk_type == "parent_context"
        and item.source_element_ids == ["E2"]
        for item in chunks
    )


def test_appendix_is_split_by_its_clauses() -> None:
    elements = [
        _node("E0", None, ["E0"], "document_root"),
        _node(
            "EA",
            "E0",
            ["E0", "EA"],
            "appendix",
            number="2",
            title="Классы",
            text="Классы",
        ),
        _node(
            "C1",
            "EA",
            ["E0", "EA", "C1"],
            "clause",
            number="1",
            text="1. ПЕРВЫЙ предел.",
            order_index=0,
        ),
        _node(
            "C2",
            "EA",
            ["E0", "EA", "C2"],
            "clause",
            number="2",
            text="2. ВТОРОЙ предел.",
            order_index=1,
        ),
    ]
    structural = [
        item
        for item in _chunks(elements)
        if item.chunk_type == "structural_element"
    ]
    assert len(structural) == 2
    assert not any(
        "ПЕРВЫЙ" in item.text and "ВТОРОЙ" in item.text
        for item in structural
    )
    assert any("ПЕРВЫЙ" in item.text for item in structural)
    assert any("ВТОРОЙ" in item.text for item in structural)
    assert all(item.source_element_ids != ["EA"] for item in structural)


def test_markup_is_stripped_only_in_search_text() -> None:
    source = "Порог <u>5000</u> и **более**."
    element = _node(
        "E3",
        "E2",
        ["E0", "E2", "E3"],
        "clause",
        number="1",
        text=source,
    )
    elements = [
        _node("E0", None, ["E0"], "document_root"),
        _node(
            "E2",
            "E0",
            ["E0", "E2"],
            "article",
            number="1",
            title="Норма",
            text="Норма",
        ),
        element,
    ]
    chunk = next(
        item
        for item in _chunks(elements)
        if item.source_element_ids == ["E3"]
    )
    assert element.text == source
    assert "<u>" not in chunk.text
    assert "**" not in chunk.text
    assert "5000" in chunk.text
    assert "более" in chunk.text
    quote = "<u>5000</u>"
    assert normative_text(element) == source
    assert quote in (element.text or "")
    assert quote not in chunk.text
    assert "Статья 1." in chunk.text
    assert "Статья 1." not in (element.text or "")


def test_table_is_linearized_in_search_text() -> None:
    table = (
        "<table><tr><th>Вещество</th><th>I класс</th></tr>"
        "<tr><td>Аммиак</td><td>5000 и более</td></tr></table>"
    )
    elements = [
        _node("E0", None, ["E0"], "document_root"),
        _node(
            "ET",
            "E0",
            ["E0", "ET"],
            "unknown",
            text=table,
            original_type="table",
        ),
    ]
    chunk = _chunks(elements)[0]
    assert "Аммиак | I класс: 5000 и более" in chunk.text
    assert "<td" not in chunk.text
    assert "<table" not in chunk.text
    assert linearize_search_text(table).startswith("Аммиак |")
