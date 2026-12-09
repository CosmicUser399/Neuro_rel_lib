"""Ожидания состава 116-ФЗ без текста закона."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest
import yaml

_ROOT = Path(__file__).resolve().parents[2]
_EXPECTATIONS = _ROOT / "fixtures/prototype/fz116_expectations.yaml"
_LAW = "116-ФЗ - 2026 - О промышленной безопасности ОПО"
_DIRS = (
    "data/documents/116-FZ/versions/2026/extracted",
    "data/raw",
    "data/extracted",
    "sources",
)
_EDITION = "с изменениями на 4 августа 2026 года"


def _census():
    path = Path(__file__).with_name("fz116_census.py")
    spec = importlib.util.spec_from_file_location("fz116_census", path)
    if spec is None or spec.loader is None:
        raise ImportError(str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.census_document


def _expectations() -> dict[str, object]:
    loaded = yaml.safe_load(_EXPECTATIONS.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def _corpus() -> tuple[str, str] | None:
    for relative in _DIRS:
        folder = _ROOT / relative
        markdown = folder / f"{_LAW}.md"
        plain = folder / f"{_LAW}.txt"
        if markdown.is_file() and plain.is_file():
            return (
                markdown.read_text(encoding="utf-8-sig"),
                plain.read_text(encoding="utf-8-sig"),
            )
    return None


def test_expectations_fix_v2_6_truncation() -> None:
    document = _expectations()
    structure = document["structure"]
    assert isinstance(structure, dict)
    articles = structure["articles"]
    assert isinstance(articles, list)
    assert len(articles) == 22
    by_number = {item["number"]: item for item in articles}
    assert document["articles_without_clauses"] == [
        "1",
        "15",
        "16_1",
        "17",
    ]
    for number in ("14_1", "16_1", "16_2", "17_1"):
        assert number in by_number
    assert by_number["16"]["chapter"] == "II"
    assert by_number["16_1"]["chapter"] == "II"
    assert by_number["18"]["chapter"] == "III"
    assert by_number["18"]["clause_numbers"] == ["1", "2"]
    titles = document["prototype_article_titles"]
    assert isinstance(titles, dict)
    for number, truncated in titles.items():
        full = by_number[number]["title"]
        assert full.startswith(truncated)
        assert full != truncated
    chapters = {
        item["number"]: item["title"] for item in structure["chapters"]
    }
    assert chapters == {
        "I": "ОБЩИЕ ПОЛОЖЕНИЯ",
        "II": "ОСНОВЫ ПРОМЫШЛЕННОЙ БЕЗОПАСНОСТИ",
        "III": "ЗАКЛЮЧИТЕЛЬНЫЕ ПОЛОЖЕНИЯ",
    }
    appendices = structure["appendices"]
    assert [item["number"] for item in appendices] == ["1", "2"]
    assert appendices[1]["title"].startswith("КЛАССИФИКАЦИЯ")
    contents = document["appendix_contents"]
    assert isinstance(contents, dict)
    assert contents["2"]["tables"] == ["1", "2"]
    assert contents["1"]["owns_clauses"] is True
    assert contents["2"]["owns_clauses"] is True
    text = _EXPECTATIONS.read_text(encoding="utf-8")
    assert "используются следующие понятия" not in text


@pytest.mark.real_corpus
def test_md_and_txt_match_expectations() -> None:
    corpus = _corpus()
    if corpus is None:
        pytest.skip("нет MD и TXT 116-ФЗ")
    markdown, plain = corpus
    census = _census()
    expected = _expectations()["structure"]
    assert census(markdown) == expected
    assert census(plain) == expected
    assert _EDITION in markdown
    assert _EDITION in plain
    rd32 = _expectations()["rd32"]
    assert isinstance(rd32, dict)
    assert rd32["expected_cell"] == "250 и более, но менее 2500"
    assert re.search(r"но менее 250(?!\d)", markdown)
    assert "2500" in plain
    assert "нитрат аммония" in markdown.lower()
    assert "нитрат аммония" in plain.lower()
