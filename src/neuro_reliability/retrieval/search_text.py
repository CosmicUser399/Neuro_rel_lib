"""Поисковый текст чанка. Нормативный текст не меняется.

Снимаются только ``<u>``, ``**`` и разметка таблиц.
Таблица становится строками «ячейка | шапка: значение».
"""

from __future__ import annotations

import re

from neuro_reliability.models.block_b import StructuralElement

_HEADINGS: dict[str, str] = {
    "part": "Часть",
    "chapter": "Глава",
    "section": "Раздел",
    "subsection": "Подраздел",
    "article": "Статья",
    "appendix": "Приложение",
    "annex": "Приложение",
    "clause": "Пункт",
    "subclause": "Подпункт",
    "paragraph": "Абзац",
    "list_item": "Перечисление",
    "note": "Примечание",
    "definition": "Определение",
}
_WITH_TITLE = frozenset(
    {
        "part",
        "chapter",
        "section",
        "subsection",
        "article",
        "appendix",
        "annex",
    }
)
_TABLE = re.compile(r"<table\b[^>]*>.*?</table>", re.IGNORECASE | re.DOTALL)
_ROW = re.compile(r"<tr\b[^>]*>.*?</tr>", re.IGNORECASE | re.DOTALL)
_CELL = re.compile(
    r"<(th|td)\b[^>]*>(.*?)</\1>",
    re.IGNORECASE | re.DOTALL,
)
_TAG = re.compile(r"<[^>]+>")
_UNDERLINE = re.compile(r"</?u\b[^>]*>", re.IGNORECASE)
_BREAK = re.compile(r"<br\s*/?>", re.IGNORECASE)
_ALIGN = re.compile(r"^:?-+:?$")


def format_heading(element: StructuralElement) -> str | None:
    """Заголовок узла в поисковом пути."""
    label = _HEADINGS.get(element.element_type)
    if label is None:
        return None
    number = element.number
    title = element.title
    if element.element_type in _WITH_TITLE:
        if number is not None and title is not None:
            return f"{label} {number}. {title}"
        if number is not None:
            return f"{label} {number}"
        if title is not None:
            return f"{label}. {title}"
        return None
    if number is None:
        return None
    return f"{label} {number}."


def linearize_search_text(text: str) -> str:
    """Снять разметку, оставив слова и линеаризованные таблицы."""
    without_tables = _TABLE.sub(_html_table, text)
    without_pipes = _replace_pipe_tables(without_tables)
    plain = _UNDERLINE.sub("", without_pipes).replace("**", "")
    return plain


def search_body(element: StructuralElement) -> str:
    """Собственный текст узла без строки заголовка и номера."""
    raw = linearize_search_text(element.text or "").strip()
    lines = [line.strip() for line in raw.splitlines() if line.strip()]
    if not lines:
        return ""
    tail = _after_heading(lines[0], element)
    rest = "\n".join(lines[1:])
    if tail is None:
        return _strip_number("\n".join(lines), element.number)
    parts = [part for part in (tail, rest) if part]
    return "\n".join(parts)


def render_search_text(
    element: StructuralElement,
    ancestors: tuple[StructuralElement, ...],
) -> str:
    """Путь «Глава → Статья → Пункт» и собственный текст узла."""
    headings: list[str] = []
    for node in (*ancestors, element):
        if node.element_type == "document_root":
            continue
        heading = format_heading(node)
        if heading is not None:
            headings.append(heading)
    body = search_body(element)
    path = " → ".join(headings)
    if path and body:
        return f"{path} {body}"
    return path or body


def _after_heading(
    first: str,
    element: StructuralElement,
) -> str | None:
    heading = format_heading(element)
    if heading is not None and _has_prefix(first, heading):
        return first[len(heading) :].strip(" \t.")
    title = element.title
    if title is not None and first == title:
        return ""
    label = _HEADINGS.get(element.element_type)
    number = element.number
    if label is None or number is None:
        return None
    prefix = f"{label} {number}"
    if _has_prefix(first, prefix):
        return first[len(prefix) :].strip(" \t.")
    return None


def _has_prefix(text: str, prefix: str) -> bool:
    if not text.startswith(prefix):
        return False
    if len(text) == len(prefix):
        return True
    return text[len(prefix)] in " \t."


def _strip_number(text: str, number: str | None) -> str:
    if number is None:
        return text
    for prefix in (f"{number}.", f"{number})"):
        if _has_prefix(text, prefix[:-1]) and text.startswith(prefix):
            return text[len(prefix) :].lstrip()
    return text


def _html_table(match: re.Match[str]) -> str:
    rows: list[list[tuple[str, str]]] = []
    for row in _ROW.findall(match.group(0)):
        cells = [
            (tag.lower(), _cell_text(body))
            for tag, body in _CELL.findall(row)
        ]
        if cells:
            rows.append(cells)
    return _format_rows(rows)


def _cell_text(body: str) -> str:
    broken = _BREAK.sub(" ", body)
    plain = _TAG.sub("", broken)
    plain = _UNDERLINE.sub("", plain).replace("**", "")
    plain = (
        plain.replace("&nbsp;", " ")
        .replace("&quot;", '"')
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&amp;", "&")
    )
    return " ".join(plain.split())


def _replace_pipe_tables(text: str) -> str:
    lines = text.splitlines()
    output: list[str] = []
    index = 0
    while index < len(lines):
        if not _pipe_line(lines[index]):
            output.append(lines[index])
            index += 1
            continue
        block: list[str] = []
        while index < len(lines) and _pipe_line(lines[index]):
            block.append(lines[index])
            index += 1
        output.append(_format_rows(_pipe_rows(block)))
    return "\n".join(output)


def _pipe_line(line: str) -> bool:
    stripped = line.strip()
    return stripped.startswith("|") and stripped.count("|") >= 2


def _pipe_rows(block: list[str]) -> list[list[tuple[str, str]]]:
    rows: list[list[tuple[str, str]]] = []
    for line in block:
        raw = line.strip().strip("|").split("|")
        cells = [_pipe_cell(item) for item in raw]
        if cells and all(_ALIGN.fullmatch(item) for item in cells):
            continue
        tag = "th" if not rows else "td"
        rows.append([(tag, cell) for cell in cells])
    return rows


def _pipe_cell(value: str) -> str:
    return " ".join(value.replace("**", "").split())


def _format_rows(rows: list[list[tuple[str, str]]]) -> str:
    if not rows:
        return ""
    header_cells = rows[0]
    headed = any(tag == "th" for tag, _text in header_cells)
    headers = [text for _tag, text in header_cells]
    data = rows[1:] if headed else rows
    if not headed:
        return "\n".join(
            " | ".join(text for _tag, text in row) for row in data
        )
    lines: list[str] = []
    for row in data:
        parts: list[str] = []
        for index, (_tag, text) in enumerate(row):
            header = headers[index] if index < len(headers) else ""
            if index == 0 or header == "":
                parts.append(text)
            else:
                parts.append(f"{header}: {text}")
        lines.append(" | ".join(part for part in parts if part != ""))
    return "\n".join(lines)
