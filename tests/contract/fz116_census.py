"""Срез заголовков 116-ФЗ для сверки с ожиданиями.

Это не парсер профиля FZ. Правила только те, которыми
исправляется вывод v2_6: заголовок из нескольких прописных
строк собирается целиком, название главы берётся со следующей
строки, «Приложение N» и прописной заголовок в пределах
восьми следующих строк считаются приложением.
"""

from __future__ import annotations

import re

_CHAPTER = re.compile(
    r"(?i)^ГЛАВА\s+([IVXLCDM]+|\d+)\b\.?\s*(.*)$"
)
_ARTICLE = re.compile(
    r"(?i)^СТАТЬЯ\s+(\d+(?:_\d+)?)\s*\.?\s*(.*)$"
)
_APPENDIX = re.compile(
    r"(?i)^ПРИЛОЖЕНИЕ\s+(?:N\s*)?(\d+|[А-ЯA-Z])\b\.?\s*(.*)$"
)
_APPENDIX_INLINE = re.compile(
    r"\bПриложение\s+(?:N\s*)?(\d+|[А-ЯA-Z])\b"
)
_TITLE_WINDOW = 8
_POINT = re.compile(r"^(\d{1,3}(?:_\d+)?)\.\s+")
_LETTERS = re.compile(r"[^А-ЯЁA-Z]")


def census_document(text: str) -> dict[str, list[dict[str, object]]]:
    """Вернуть главы, статьи и приложения без текста норм."""
    lines = text.splitlines()
    marks = _markers(lines)
    chapters: list[dict[str, object]] = []
    articles: list[dict[str, object]] = []
    appendices: list[dict[str, object]] = []
    chapter_number = ""
    for index, mark in enumerate(marks):
        end = marks[index + 1][0] if index + 1 < len(marks) else len(lines)
        kind, number, rest, start = mark[1], mark[2], mark[3], mark[0]
        if kind == "chapter":
            title = _chapter_title(rest, lines, start + 1, end)
            chapter_number = number
            chapters.append({"number": number, "title": title})
            continue
        if kind == "article":
            title = _join_caps(rest, lines, start + 1, end)
            articles.append(
                {
                    "number": number,
                    "title": title,
                    "chapter": chapter_number,
                    "clause_numbers": _clauses(lines, start + 1, end),
                }
            )
            continue
        appendices.append(
            {
                "number": number,
                "title": _title_in_window(lines, start + 1),
            }
        )
    return {
        "chapters": chapters,
        "articles": articles,
        "appendices": appendices,
    }


def _markers(
    lines: list[str],
) -> list[tuple[int, str, str, str]]:
    found: list[tuple[int, str, str, str]] = []
    for index, line in enumerate(lines):
        text = _clean(line)
        chapter = _CHAPTER.match(text)
        if chapter:
            found.append(
                (index, "chapter", chapter.group(1), chapter.group(2))
            )
            continue
        article = _ARTICLE.match(text)
        if article:
            found.append(
                (index, "article", article.group(1), article.group(2))
            )
            continue
        appendix = _APPENDIX.match(text)
        if appendix:
            found.append(
                (index, "appendix", appendix.group(1), appendix.group(2))
            )
            continue
        inline = _APPENDIX_INLINE.search(text)
        if inline and _title_in_window(lines, index + 1):
            found.append((index, "appendix", inline.group(1), ""))
    return found


def _clean(line: str) -> str:
    text = line.strip()
    text = re.sub(r"^#{1,6}\s+", "", text)
    text = text.replace("**", "")
    text = re.sub(r"<[^>]+>", "", text)
    return " ".join(text.split())


def _is_caps(text: str) -> bool:
    letters = _LETTERS.sub("", text)
    return len(letters) >= 5 and text == text.upper()


def _title_in_window(lines: list[str], start: int) -> str:
    last = min(len(lines), start + _TITLE_WINDOW)
    for line in lines[start:last]:
        text = _clean(line)
        if _is_caps(text):
            return text
    return ""


def _chapter_title(
    same_line: str,
    lines: list[str],
    start: int,
    end: int,
) -> str:
    head = " ".join(same_line.split())
    if head:
        return head
    return _join_caps("", lines, start, end)


def _join_caps(
    head: str,
    lines: list[str],
    start: int,
    end: int,
) -> str:
    parts = [head] if head.strip() else []
    for line in lines[start:end]:
        text = _clean(line)
        if not text:
            if parts:
                break
            continue
        if text.startswith("(") or _POINT.match(text):
            break
        if _CHAPTER.match(text) or _ARTICLE.match(text):
            break
        if _APPENDIX.match(text):
            break
        if _is_caps(text):
            parts.append(text)
            continue
        break
    return " ".join(parts)


def _clauses(lines: list[str], start: int, end: int) -> list[str]:
    numbers: list[str] = []
    for line in lines[start:end]:
        match = _POINT.match(_clean(line))
        if match and match.group(1) not in numbers:
            numbers.append(match.group(1))
    return numbers
