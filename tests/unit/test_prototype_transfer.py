"""Перенос прототипов v1, v2 и v2_6."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import yaml

from neuro_reliability.llm.parse_query_aspects import parse_query_aspects
from neuro_reliability.parsers.core import TreeNode
from neuro_reliability.parsers.core import node_text
from neuro_reliability.parsers.fz import parse_document
from neuro_reliability.retrieval.merge_hits import merge_by_best_rank

_ROOT = Path(__file__).resolve().parents[2]
_PLAN_IDS = {
    "fz-regex",
    "v2-selfcheck",
    "v1-regressions",
    "v2-6-census",
    "chunk-text-format",
    "decompose-and-fallback",
    "merge-hits",
    "answer-rules",
    "encoding-hint",
    "search-aspects-ui",
    "rq-questions",
    "acceptance-checklist",
}
_BODY = "используются следующие понятия"
_SKIP = frozenset(
    {
        "paragraph",
        "note",
        "unknown",
        "list_item",
        "definition",
        "amendment_history",
        "amendment_entry",
    }
)
_NOTEBOOKS = (
    "notebooks/v1/simple_normative_rag_prototype_v1.ipynb",
    "notebooks/v2/simple_normative_rag_prototype_v2_6.ipynb",
)
_KEPT_OUT = (
    "allow_dangerous_deserialization",
    "normalize_source",
    "google.colab",
    "FAISS.load_local",
)


def _load(path: str) -> object:
    return yaml.safe_load((_ROOT / path).read_text(encoding="utf-8"))


def _git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-c", "core.quotePath=false", *args],
        cwd=_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def test_transfer_map_covers_plan() -> None:
    document = _load("fixtures/prototype/transfer_map.yaml")
    assert isinstance(document, dict)
    items = document["items"]
    assert isinstance(items, list)
    found = {item["id"] for item in items}
    assert _PLAN_IDS <= found
    for item in items:
        for relative in item["recipients"]:
            assert (_ROOT / relative).is_file(), relative


def test_profile_patterns_match_selftest_lines() -> None:
    document = _load("fixtures/prototype/fz_profile_patterns.yaml")
    assert isinstance(document, dict)
    patterns = document["patterns"]
    assert isinstance(patterns, dict)
    chapter = re.compile(patterns["chapter"])
    article = re.compile(patterns["article"])
    appendix = re.compile(patterns["appendix"])
    clause = re.compile(patterns["clause"])
    heading = re.compile(patterns["clause_in_article_heading"])
    assert chapter.match("ГЛАВА II").group(1) == "II"
    assert article.match("СТАТЬЯ 16_1. ПОДСТАТЬЯ").group(1) == "16_1"
    assert appendix.match("Приложение 1").group(1) == "1"
    assert clause.match("2_1. Подпункт.").group(1) == "2_1"
    groups = heading.match("ЗАГОЛОВОК 3. Текст пункта")
    assert groups is not None
    assert groups.group(2) == "3"
    assert document["inline_title_window_lines"] == 8


def test_v2_assertions_are_rewritten() -> None:
    document = _load("fixtures/prototype/expected_tree.yaml")
    assert isinstance(document, dict)
    assertions = document["assertions"]
    assert [item["id"] for item in assertions] == [
        "article_numbers",
        "article_16_clauses_are_siblings",
        "article_16_1_parent_is_chapter",
        "appendix_numbers",
        "clause_2_1_keeps_editorial_note",
    ]
    seen: list[tuple[dict[str, object], dict[str, object] | None]] = []

    def walk(
        nodes: list[dict[str, object]],
        parent: dict[str, object] | None,
    ) -> None:
        for node in nodes:
            seen.append((node, parent))
            children = node.get("children") or []
            assert isinstance(children, list)
            walk(children, node)

    walk(document["tree"], None)
    articles = [
        (node, parent)
        for node, parent in seen
        if node["element_type"] == "article"
    ]
    assert [node["number"] for node, _parent in articles] == [
        "16",
        "16_1",
        "16_2",
    ]
    article_16_1 = articles[1]
    assert article_16_1[1] is not None
    assert article_16_1[1]["element_type"] == "chapter"
    assert article_16_1[1]["number"] == "II"
    clauses = [
        node["number"]
        for node, parent in seen
        if node["element_type"] == "clause" and parent is not None
        if parent["number"] == "16"
    ]
    assert clauses == ["1", "2", "2_1"]
    appendices = [
        node["number"]
        for node, parent in seen
        if node["element_type"] == "appendix" and parent is None
    ]
    assert appendices == ["1", "2"]
    source = (_ROOT / "fixtures/prototype/fz_v2_selftest.txt").read_text(
        encoding="utf-8"
    )
    line = next(
        item for item in source.splitlines() if item.startswith("2_1.")
    )
    assert "Федеральным законом" in line


def test_parse_query_aspects_strips_fence_and_duplicates() -> None:
    raw = '```json\n["Альфа", "альфа", "Бета"]\n```'
    assert parse_query_aspects(raw, "вопрос") == ["Альфа", "Бета"]


def test_parse_query_aspects_finds_array_in_prose() -> None:
    raw = 'Пояснение\n["один", "два"]\nконец'
    assert parse_query_aspects(raw, "вопрос") == ["один", "два"]


def test_parse_query_aspects_falls_back_to_question() -> None:
    assert parse_query_aspects("не json", "исходный") == ["исходный"]
    assert parse_query_aspects('{"a": 1}', "исходный") == ["исходный"]


def test_parse_query_aspects_limits_count() -> None:
    raw = json.dumps([f"q{index}" for index in range(8)])
    found = parse_query_aspects(raw, "вопрос", max_queries=5)
    assert found == [f"q{index}" for index in range(5)]


def test_merge_keeps_best_rank_and_queries() -> None:
    merged = merge_by_best_rank(
        [
            ("b", "q1", 2),
            ("a", "q1", 5),
            ("a", "q2", 1),
            ("a", "q2", 0),
        ]
    )
    assert [item.chunk_id for item in merged] == ["a", "b"]
    assert merged[0].rank == 0
    assert merged[0].matched_queries == ("q1", "q2")
    assert merged[1].matched_queries == ("q1",)
    tied = merge_by_best_rank([("a", "q1", 3), ("a", "q2", 3)])
    assert tied[0].rank == 3
    assert tied[0].matched_queries == ("q1", "q2")


def test_prompts_name_revision_and_v1_rules() -> None:
    condense = (
        _ROOT / "src/neuro_reliability/llm/prompts/condense_v1.txt"
    ).read_text(encoding="utf-8")
    answer = (
        _ROOT / "src/neuro_reliability/llm/prompts/answer_rules_v1.txt"
    ).read_text(encoding="utf-8")
    card = (
        _ROOT
        / "src/neuro_reliability/llm/prompts/context_card_extract_v1.txt"
    ).read_text(encoding="utf-8")
    assert "Ревизия: condense_v1" in condense
    assert "1–5" in condense
    assert "Не отвечай на вопрос." in condense
    assert "lexical_terms" in condense
    assert "Ревизия: answer_rules_v1" in answer
    assert "1. Отвечай только на основании" in answer
    assert "7. Отвечай на русском языке" in answer
    assert "Структурируй ответ заголовками и списками" in answer
    assert "предыдущими репликами" not in answer
    assert "Ревизия: context_card_extract_v1" in card
    assert "source_message_id" in card
    assert "parameters" in card


def test_starting_search_and_embedding_config() -> None:
    retrieval = _load("config/retrieval/v3-initial.yaml")
    embedding = _load("config/embedding/v3-initial.yaml")
    encoding = _load("config/ingestion/encoding_hint.yaml")
    assert isinstance(retrieval, dict)
    assert retrieval["max_subqueries"] == 5
    assert retrieval["k_per_subquery"] == 5
    assert retrieval["max_parent_contexts"] == 6
    assert retrieval["deduplication"]["keep"] == "best_rank"
    assert retrieval["verification_retries"] == 0
    assert retrieval["score_thresholds"] is None
    assert isinstance(embedding, dict)
    assert embedding["model"] == "text-embedding-3-large"
    assert embedding["dimensions"] == 3072
    assert embedding["distance"] == "cosine"
    assert isinstance(encoding, dict)
    assert encoding["try_order"] == ["utf-8-sig", "utf-8", "cp1251"]
    assert encoding["silent_fallback"] is False
    assert encoding["authoritative"] == "manifest"


def test_golden_questions_are_v1_wording() -> None:
    document = _load("fixtures/golden/real_116fz.yaml")
    assert isinstance(document, dict)
    assert document["expert_markup"] == "pending"
    questions = document["questions"]
    assert [item["id"] for item in questions] == [
        "RQ-01",
        "RQ-02",
        "RQ-03",
        "RQ-04",
        "RQ-05",
        "RQ-06",
    ]
    texts = [item["question"] for item in questions]
    assert "подлежат лицензированию" in texts[0]
    assert "перечислены в документе" in texts[1]
    assert "классифицируются" in texts[2]
    assert "эксплуатироваться" in texts[3]
    assert "мероприятия должны проводиться" in texts[4]
    assert "акрилонитрин" in texts[5]
    assert questions[0]["pipeline_expectation"]["status"] == "partial"
    assert questions[5]["locus"]["table"] == "1"
    assert all(item["expected_provisions"] is None for item in questions)


def test_checklist_chunk_format_and_ui_label() -> None:
    checklist = _load("fixtures/prototype/acceptance_checklist_v1.yaml")
    aspects = _load("fixtures/prototype/ui_search_aspects.yaml")
    chunk = (
        _ROOT / "fixtures/prototype/chunk_text_format.txt"
    ).read_text(encoding="utf-8")
    assert isinstance(checklist, dict)
    assert len(checklist["items"]) == 5
    assert isinstance(aspects, dict)
    assert aspects["label"] == "Поисковые аспекты"
    assert "→ Статья" in chunk
    assert "→ Пункт" in chunk


def test_notebooks_keep_code_without_outputs() -> None:
    for relative in _NOTEBOOKS:
        notebook = json.loads((_ROOT / relative).read_text(encoding="utf-8"))
        assert "output_type" not in json.dumps(notebook)
        for cell in notebook["cells"]:
            if cell["cell_type"] == "code":
                assert cell["outputs"] == []
                assert cell["execution_count"] is None
    v1 = (_ROOT / _NOTEBOOKS[0]).read_text(encoding="utf-8")
    v2 = (_ROOT / _NOTEBOOKS[1]).read_text(encoding="utf-8")
    assert "def generate_answer" in v1
    assert "TEST_TEXT" in v2
    assert "def parse_query_aspects" in v2
    assert "sk-" not in v1
    assert "sk-" not in v2


def test_unsafe_prototype_code_is_not_in_package() -> None:
    sources = list((_ROOT / "src").rglob("*.py"))
    package = "\n".join(
        path.read_text(encoding="utf-8") for path in sources
    )
    for needle in _KEPT_OUT:
        assert needle not in package
    notebook = (_ROOT / _NOTEBOOKS[1]).read_text(encoding="utf-8")
    assert "allow_dangerous_deserialization" in notebook


def test_stripped_notebooks_are_not_gitignored() -> None:
    result = _git("check-ignore", "--", *_NOTEBOOKS)
    assert result.returncode == 1
    assert result.stdout.strip() == ""


def test_fixtures_do_not_carry_law_body() -> None:
    paths = [
        _ROOT / "fixtures",
        _ROOT / "config",
        _ROOT / "src/neuro_reliability/llm/prompts",
    ]
    for folder in paths:
        for path in folder.rglob("*"):
            if path.is_file():
                text = path.read_bytes().decode(
                    "utf-8",
                    errors="replace",
                )
                assert _BODY not in text


def test_fz_profile_selfcheck_matches_expected_tree() -> None:
    """Профиль FZ повторяет expected_tree прототипа."""
    source = (
        _ROOT / "fixtures/prototype/fz_v2_selftest.txt"
    ).read_text(encoding="utf-8")
    expected = yaml.safe_load(
        (_ROOT / "fixtures/prototype/expected_tree.yaml").read_text(
            encoding="utf-8",
        )
    )
    parsed = parse_document(source)
    again = parse_document(source)
    assert _outline(parsed.root) == _outline(again.root)
    tree = expected["tree"]
    assert isinstance(tree, list)
    assert _outline(parsed.root)["children"] == [
        _expected_node(item) for item in tree
    ]
    article = _find(parsed.root, "article", "16_1")
    assert article is not None
    parent = _parent(parsed.root, article)
    assert parent is not None
    assert parent.element_type == "chapter"
    assert parent.number == "II"
    clause = _find(parsed.root, "clause", "2_1")
    assert clause is not None
    assert "Федеральным законом" in node_text(clause, source)


def _outline(node: TreeNode) -> dict[str, object]:
    children = [
        _outline(child)
        for child in node.children
        if child.element_type not in _SKIP
    ]
    return {
        "element_type": node.element_type,
        "number": node.number,
        "title": node.title,
        "children": children,
    }


def _expected_node(item: object) -> dict[str, object]:
    assert isinstance(item, dict)
    number = item.get("number")
    children = item.get("children", [])
    assert isinstance(children, list)
    return {
        "element_type": item["element_type"],
        "number": None if number is None else str(number),
        "title": item.get("title"),
        "children": [_expected_node(child) for child in children],
    }


def _find(
    node: TreeNode,
    kind: str,
    number: str,
) -> TreeNode | None:
    if node.element_type == kind and node.number == number:
        return node
    for child in node.children:
        found = _find(child, kind, number)
        if found is not None:
            return found
    return None


def _parent(root: TreeNode, target: TreeNode) -> TreeNode | None:
    for child in root.children:
        if child is target:
            return root
        found = _parent(child, target)
        if found is not None:
            return found
    return None
