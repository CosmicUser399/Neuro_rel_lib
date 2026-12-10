"""Детерминированные векторы по словам.

Один и тот же текст даёт один вектор. Общие слова
повышают косинус. Обозначение документа почти не
весит, иначе короткий титул обгоняет пункт.
Это испытательный канал eval и E2E, не модель OpenAI.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Sequence

DIMENSIONS = 256
_TOKEN = re.compile(
    r"[0-9A-Za-zА-Яа-яЁё]+(?:[._-][0-9A-Za-zА-Яа-яЁё]+)*"
)
_DESIGNATION = re.compile(
    r"гост(?:\s+р)?\s+[0-9a-zа-я\-]+"
    r"|синт-[0-9a-zа-я\-]+"
    r"|synthetic iso \d+"
)
_SKIP = frozenset(
    {
        "and",
        "does",
        "for",
        "in",
        "of",
        "on",
        "the",
        "to",
        "what",
        "для",
        "задает",
        "или",
        "как",
        "какая",
        "какие",
        "какое",
        "какой",
        "требует",
        "что",
        "это",
    }
)
_DESIGNATION_WEIGHT = 0.05
_ANNEX_WEIGHT = 8.0


class LexicalEmbedder:
    """Сумма весов слов по корзинам SHA-256."""

    def __init__(self, dimensions: int = DIMENSIONS) -> None:
        if dimensions < 8:
            raise ValueError("размерность лексического вектора мала")
        self.dimensions = dimensions

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Вернуть единичные векторы в порядке текстов."""
        return [_vector(text, self.dimensions) for text in texts]


def content_overlap(question: str, quote: str) -> bool:
    """Общее содержательное слово, без обозначения документа."""
    quoted = {
        token
        for token, weight in _weighted(quote)
        if weight > _DESIGNATION_WEIGHT
    }
    return any(
        token in quoted
        for token, weight in _weighted(question)
        if weight > _DESIGNATION_WEIGHT
    )


def _vector(text: str, dimensions: int) -> list[float]:
    values = [0.0] * dimensions
    for token, weight in _weighted(text):
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        bucket = int.from_bytes(digest[:2], "big") % dimensions
        values[bucket] += weight
    norm = math.sqrt(sum(item * item for item in values))
    if norm == 0.0:
        values[0] = 1.0
        return values
    return [item / norm for item in values]


def _weighted(text: str) -> list[tuple[str, float]]:
    folded = text.casefold().replace("ё", "е")
    spans = [item.span() for item in _DESIGNATION.finditer(folded)]
    found: list[tuple[str, float]] = []
    previous = ""
    for match in _TOKEN.finditer(folded):
        token = match.group(0)
        if token in _SKIP or not _keep(token):
            continue
        if _covered(match.span(), spans):
            found.append((token, _DESIGNATION_WEIGHT))
            previous = token
            continue
        found.append((token, _weight(token)))
        if _annex(previous) and _address(token):
            found.append((f"annex-{token}", _ANNEX_WEIGHT))
        previous = token
    return found


def _annex(token: str) -> bool:
    return token == "annex" or token.startswith("приложен")


def _address(token: str) -> bool:
    if len(token) == 1 and token.isascii() and token.isalpha():
        return True
    return any(char.isdigit() for char in token)


def _keep(token: str) -> bool:
    if len(token) > 1:
        return True
    return token.isascii() and token.isalnum()


def _covered(span: tuple[int, int], spans: list[tuple[int, int]]) -> bool:
    start, end = span
    return any(start >= left and end <= right for left, right in spans)


def _weight(token: str) -> float:
    weight = 1.0
    if any(char.isdigit() for char in token):
        weight += 4.0
    if len(token) >= 6:
        weight += 1.0
    return weight
