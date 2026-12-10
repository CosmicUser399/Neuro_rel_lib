"""Сверка числовых токенов таблиц primary и cross_check."""

from __future__ import annotations

import re
from collections import Counter

from neuro_reliability.validators.issues import IssueDraft

_PAGE = re.compile(r"Страница\s+(\d+)")
_TABLE = re.compile(r"<table\b[^>]*>[\s\S]*?</table>", re.IGNORECASE)
_CELL = re.compile(r"<t[dh]\b[^>]*>([\s\S]*?)</t[dh]>", re.IGNORECASE)
_TAG = re.compile(r"<[^>]+>")
_TOKEN = re.compile(r"\d+")
_LESS = re.compile(r"менее\s+(\d+)")


def compare_table_numbers(
    primary_text: str,
    cross_text: str,
) -> list[IssueDraft]:
    """Найти усечённые числа таблиц. Это предупреждение.

    Страницы делятся меткой «Страница N». Токен — максимальная
    цепочка цифр в ячейке. Расхождение: токен A чаще в таблице,
    чем на странице сверки, а более длинный токен B, который
    начинается на A, чаще в сверке. Публикацию это не блокирует.
    """
    primary_pages = _pages(primary_text)
    cross_pages = _pages(cross_text)
    if not primary_pages and not cross_pages:
        primary_pages = {0: primary_text}
        cross_pages = {0: cross_text}
    drafts: list[IssueDraft] = []
    for number in sorted(set(primary_pages) & set(cross_pages)):
        cells = _cells(primary_pages[number])
        left = Counter(_TOKEN.findall(" ".join(cells)))
        right = Counter(_TOKEN.findall(cross_pages[number]))
        for token, longer in _pairs(left, right):
            quote = _quote(cells, token, longer)
            message = f"числа не сверены: в таблице {token}, в сверке {longer}"
            if quote is not None:
                message = f"{message}; ячейка «{quote}»"
            drafts.append(
                IssueDraft(
                    rule_id="RD32",
                    severity="warning",
                    message=message,
                )
            )
    return drafts


def _pages(text: str) -> dict[int, str]:
    matches = list(_PAGE.finditer(text))
    pages: dict[int, str] = {}
    for index, match in enumerate(matches):
        start = match.end()
        end = len(text)
        if index + 1 < len(matches):
            end = matches[index + 1].start()
        number = int(match.group(1))
        previous = pages.get(number, "")
        pages[number] = previous + text[start:end]
    return pages


def _cells(page: str) -> list[str]:
    cells: list[str] = []
    for table in _TABLE.findall(page):
        for raw in _CELL.findall(table):
            plain = _TAG.sub("", raw)
            cells.append(" ".join(plain.split()))
    return cells


def _pairs(
    left: Counter[str],
    right: Counter[str],
) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for token, count in left.items():
        if len(token) < 3 or count <= right[token]:
            continue
        for longer, longer_count in right.items():
            longer_here = longer.startswith(token) and len(longer) > len(token)
            if not longer_here or longer_count <= left[longer]:
                continue
            found.append((token, longer))
            break
    return found


def _quote(cells: list[str], token: str, longer: str) -> str | None:
    fallback: str | None = None
    for cell in cells:
        tokens = _TOKEN.findall(cell)
        if token not in tokens or longer in tokens:
            continue
        less = _LESS.search(cell)
        if less is not None and less.group(1) == token:
            return cell
        if fallback is None:
            fallback = cell
    return fallback
