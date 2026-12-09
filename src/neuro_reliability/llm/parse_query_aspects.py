"""Разбор аспектов, если модель не вернула схему.

Резервный разборщик ответа декомпозиции из прототипа v2
(``parse_query_aspects``). Снимает ограждение кода, ищет
JSON-массив, убирает пустые строки и дубли по ``casefold``.
Если аспектов нет, возвращает исходный вопрос.
"""

from __future__ import annotations

import json
import re

_FENCE = "`" * 3
_ARRAY = re.compile(r"\[[\s\S]*\]")


def parse_query_aspects(
    raw: str,
    question: str,
    max_queries: int = 5,
) -> list[str]:
    """Вернуть поисковые аспекты из сырого текста модели."""
    text = raw.strip()
    text = text.replace(_FENCE + "json", "").replace(_FENCE, "")
    text = text.strip()
    values = _load_array(text)
    aspects: list[str] = []
    seen: set[str] = set()
    for value in values:
        item = str(value).strip()
        key = item.casefold()
        if item and key not in seen:
            seen.add(key)
            aspects.append(item)
        if len(aspects) >= max_queries:
            break
    return aspects or [question]


def _load_array(text: str) -> list[object]:
    parsed = _decode(text)
    if isinstance(parsed, list):
        return parsed
    match = _ARRAY.search(text)
    if match is None:
        return []
    parsed = _decode(match.group(0))
    if isinstance(parsed, list):
        return parsed
    return []


def _decode(text: str) -> object:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None
