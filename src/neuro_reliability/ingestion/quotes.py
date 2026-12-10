"""Поиск дословной цитаты в декодированном тексте."""

from __future__ import annotations

import re


def find_quote(text: str, quote: str) -> tuple[int, int] | None:
    """Найти цитату. Пробелы цитаты совпадают с любым пробелом файла."""
    if quote == "":
        return None
    exact = text.find(quote)
    if exact >= 0:
        return exact, exact + len(quote)
    parts = quote.split()
    if not parts:
        return None
    pattern = r"\s+".join(re.escape(part) for part in parts)
    found = re.search(pattern, text)
    if found is None:
        return None
    return found.start(), found.end()
