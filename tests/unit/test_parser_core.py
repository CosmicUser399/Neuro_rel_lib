"""Ядро разбора: профили, служебные строки, дословный текст."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from neuro_reliability.ingestion.encoding import EncodingError
from neuro_reliability.ingestion.encoding import decode_declared
from neuro_reliability.ingestion.encoding import suggest_encoding
from neuro_reliability.parsers.core import TreeNode
from neuro_reliability.parsers.core import node_text
from neuro_reliability.parsers.fz import parse_document
from neuro_reliability.parsers.profiles import ProfileCycleError
from neuro_reliability.parsers.profiles import load_resolved
from neuro_reliability.parsers.profiles import resolve_profile_map

_ROOT = Path(__file__).resolve().parents[2]
_LAW = "116-ФЗ - 2026 - О промышленной безопасности ОПО"
_DIRS = (
    "data/documents/116-FZ/versions/2026/extracted",
    "data/raw",
    "data/extracted",
    "sources",
)


def test_profile_chain_and_stable_hash() -> None:
    """GOST_R наследует GOST и BASE, хеш снимка стабилен."""
    base = load_resolved("BASE", "1")
    gost = load_resolved("GOST", "1")
    gost_r = load_resolved("GOST_R", "1")
    again = load_resolved("GOST_R", "1")
    assert base.parent_id is None
    assert gost.parent_id == "BASE"
    assert gost_r.parent_id == "GOST"
    assert gost_r.resolved_sha256 == again.resolved_sha256
    assert gost_r.status == "approved"


def test_profile_cycle_is_rejected() -> None:
    """Замкнутое наследование не разрешается."""
    documents = {
        ("A", "1"): {
            "parent": {
                "profile_id": "B",
                "profile_version": "1",
            }
        },
        ("B", "1"): {
            "parent": {
                "profile_id": "A",
                "profile_version": "1",
            }
        },
    }
    with pytest.raises(ProfileCycleError):
        resolve_profile_map(documents, "A", "1")


def test_repeat_parse_is_identical() -> None:
    """Повтор того же текста даёт то же дерево."""
    source = (
        _ROOT / "fixtures/synthetic/syn-d2/source.md"
    ).read_text(encoding="utf-8")
    first = _numbered(parse_document(source).root)
    second = _numbered(parse_document(source).root)
    assert first == second


def test_rd25_keeps_suffix_and_drops_service_lines() -> None:
    """14_1 не сливается с 14, колонтитул не входит в текст."""
    source = (
        "ГЛАВА II\n"
        "СТАТЬЯ 14. ПЕРВАЯ\n"
        "1. Текст четырнадцатой.\n"
        "СТАТЬЯ 14_1. ВТОРАЯ\n"
        "1. Текст суффикса.\n"
        "СТАТЬЯ 18. ПОСЛЕДНЯЯ\n"
        "1. Пункт статьи.\n"
        "Приложение 1\n"
        "ОПАСНЫЕ ОБЪЕКТЫ\n"
        "1. Пункт приложения.\n"
        "Документ сохранен с портала ических документов\n"
        "Страница 3\n"
        "## Текст/Редакция документа подготовлены АО Кодекс\n"
    )
    root = parse_document(source).root
    assert _find(root, "article", "14") is not None
    suffix = _find(root, "article", "14_1")
    assert suffix is not None
    parent = _parent_of(root, suffix)
    assert parent is not None
    assert parent.element_type == "chapter"
    article = _find(root, "article", "18")
    assert article is not None
    assert _numbers(article, "clause") == ["1"]
    appendix = _find(root, "appendix", "1")
    assert appendix is not None
    assert _numbers(appendix, "clause") == ["1"]
    assert _parent_of(root, appendix) is root
    blob = _all_text(root, source)
    assert "Кодекс" not in blob
    assert "Страница" not in blob
    assert "Текст/Редакция" not in blob


def test_syn_d2_structure_matches_rd25() -> None:
    """Приложения и суффиксы SYN-D2 не попадают в чужие статьи."""
    path = _ROOT / "fixtures/synthetic/syn-d2/source.md"
    source = path.read_text(encoding="utf-8")
    root = parse_document(source).root
    chapter = _find(root, "chapter", "I")
    assert chapter is not None
    assert chapter.title == "ОБЩИЕ ПОЛОЖЕНИЯ"
    article = _find(root, "article", "1")
    assert article is not None
    assert _numbers(article, "clause") == []
    suffix = _find(root, "article", "16_1")
    assert suffix is not None
    assert suffix.title == "МАРКЕР СРОЧНОСТИ"
    assert _parent_of(root, suffix) == _find(root, "chapter", "II")
    article_18 = _find(root, "article", "18")
    assert article_18 is not None
    assert _numbers(article_18, "clause") == ["1"]
    appendix = _find(root, "appendix", "1")
    assert appendix is not None
    assert "1" in _numbers(appendix, "clause")
    assert _parent_of(root, appendix) is root
    blob = _all_text(root, source)
    assert "Кодекс" not in blob
    assert "Страница" not in blob
    tables = _by_original(root, "table")
    assert tables
    assert "<table" in node_text(tables[0], source)


def test_rd27_preserves_verbatim_characters() -> None:
    """Обратная косая, неразрывный пробел и пустая строка остаются."""
    source = (
        "СТАТЬЯ 1. ЗАГОЛОВОК\n"
        "1. Строка с \\ и\u00a0пробелом.\n"
        "\n"
        "2. Следующая.\n"
    )
    before = source
    parsed = parse_document(source)
    assert source == before
    clause = _find(parsed.root, "clause", "1")
    assert clause is not None
    text = node_text(clause, source)
    assert "\\" in text
    assert "\u00a0" in text
    assert "\n\n" in text


def test_declared_encoding_does_not_guess() -> None:
    """utf-8-sig без BOM отклоняется, подсказка не молчит."""
    plain = "Привет".encode()
    legacy = "Привет".encode("cp1251")
    bom = b"\xef\xbb\xbf" + plain
    with pytest.raises(EncodingError):
        decode_declared(plain, "utf-8-sig")
    assert decode_declared(plain, "utf-8") == "Привет"
    assert decode_declared(legacy, "windows-1251") == "Привет"
    assert decode_declared(bom, "utf-8-sig") == "Привет"
    assert suggest_encoding(plain) == "utf-8"
    assert suggest_encoding(bom) == "utf-8-sig"
    assert suggest_encoding(legacy) == "windows-1251"


@pytest.mark.real_corpus
def test_fz116_md_and_txt_share_outline() -> None:
    """MD и TXT 116-ФЗ дают один состав глав, статей и приложений."""
    pair = _corpus()
    if pair is None:
        pytest.skip("нет локальных MD и TXT 116-ФЗ")
    markdown, plain = pair
    expected = yaml.safe_load(
        (
            _ROOT / "fixtures/prototype/fz116_expectations.yaml"
        ).read_text(encoding="utf-8")
    )
    structure = expected["structure"]
    assert isinstance(structure, dict)
    md_root = parse_document(markdown).root
    txt_root = parse_document(plain).root
    assert _numbers(md_root, "article") == _numbers(txt_root, "article")
    assert _numbers(md_root, "chapter") == _numbers(txt_root, "chapter")
    assert _numbers(md_root, "appendix") == _numbers(
        txt_root,
        "appendix",
    )
    assert _numbers(md_root, "article") == _yaml_numbers(
        structure["articles"]
    )
    assert _numbers(md_root, "chapter") == _yaml_numbers(
        structure["chapters"]
    )
    assert _numbers(md_root, "appendix") == _yaml_numbers(
        structure["appendices"]
    )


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


def _yaml_numbers(value: object) -> list[str]:
    assert isinstance(value, list)
    numbers: list[str] = []
    for item in value:
        assert isinstance(item, dict)
        numbers.append(str(item["number"]))
    return numbers


def _numbered(node: TreeNode) -> list[tuple[str, str | None, str | None]]:
    rows = [(node.element_type, node.number, node.title)]
    for child in node.children:
        rows.extend(_numbered(child))
    return rows


def _numbers(node: TreeNode, kind: str) -> list[str]:
    found: list[str] = []
    if node.element_type == kind and node.number is not None:
        found.append(node.number)
    for child in node.children:
        found.extend(_numbers(child, kind))
    return found


def _find(node: TreeNode, kind: str, number: str) -> TreeNode | None:
    if node.element_type == kind and node.number == number:
        return node
    for child in node.children:
        found = _find(child, kind, number)
        if found is not None:
            return found
    return None


def _parent_of(root: TreeNode, target: TreeNode) -> TreeNode | None:
    for child in root.children:
        if child is target:
            return root
        found = _parent_of(child, target)
        if found is not None:
            return found
    return None


def _all_text(node: TreeNode, source: str) -> str:
    parts = [node.title or "", node_text(node, source)]
    for child in node.children:
        parts.append(_all_text(child, source))
    return "\n".join(parts)


def _by_original(node: TreeNode, original: str) -> list[TreeNode]:
    found: list[TreeNode] = []
    if node.original_type == original:
        found.append(node)
    for child in node.children:
        found.extend(_by_original(child, original))
    return found
