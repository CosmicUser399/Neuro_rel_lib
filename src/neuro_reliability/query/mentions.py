"""Детерминированные обозначения, адреса и даты вопроса.

Модель дополняет этот разбор, но не заменяет его.
"""

from __future__ import annotations

import re

from neuro_reliability.models.partial_date import PartialDate

_DESIGNATION = re.compile(
    r"ГОСТ(?:\s+Р)?\s+[0-9A-Za-zА-Яа-яЁё\-]+"
    r"|СИНТ-[0-9A-Za-zА-Яа-яЁё\-]+"
    r"|SYNTHETIC ISO \d+",
    re.IGNORECASE,
)
_NUMBER = re.compile(r"\d+(?:[._]\d+)*")
_EDITION = re.compile(r"редакци[яи]\s+V\d+", re.IGNORECASE)
_CHANGE = re.compile(r"изменение\s+№\s*\d+", re.IGNORECASE)
_ANNEX = re.compile(
    r"Annex\s+[A-Z]|clause\s+\d+|приложени[ея]\s+\d+",
    re.IGNORECASE,
)
_ASPECT_SPLIT = re.compile(
    r"\s+и\s+как(?:ой|ая|ие|ое)\s+",
    re.IGNORECASE,
)
_DATE = re.compile(
    r"(?:(\d{1,2})\s+)?"
    r"(январ\w*|феврал\w*|март\w*|апрел\w*|"
    r"ма[йяе]\w*|июн\w*|июл\w*|август\w*|"
    r"сентябр\w*|октябр\w*|ноябр\w*|декабр\w*)"
    r"\s+(\d{4})",
    re.IGNORECASE,
)
_JURISDICTION = re.compile(r"\b[A-Z][A-Z0-9]+(?:-[A-Z0-9]+)+\b")
_MONTHS = (
    ("январ", 1),
    ("феврал", 2),
    ("март", 3),
    ("апрел", 4),
    ("мае", 5),
    ("мая", 5),
    ("май", 5),
    ("июн", 6),
    ("июл", 7),
    ("август", 8),
    ("сентябр", 9),
    ("октябр", 10),
    ("ноябр", 11),
    ("декабр", 12),
)
_STOP = frozenset(
    {
        "какой",
        "какая",
        "какие",
        "какое",
        "задаёт",
        "задает",
        "требует",
        "пункт",
        "пункта",
        "статья",
        "статьи",
        "редакции",
        "редакция",
        "документа",
        "документ",
        "напомни",
        "требование",
    }
)


def designations(text: str) -> list[str]:
    """Обозначения документов без вложенных совпадений."""
    found: list[tuple[int, int, str]] = []
    for match in _DESIGNATION.finditer(text):
        value = _clean_designation(match.group(0))
        found.append((match.start(), match.end(), value))
    found.sort(key=lambda item: (item[0], -(item[1] - item[0])))
    kept: list[str] = []
    spans: list[tuple[int, int]] = []
    for start, end, value in found:
        if any(start >= left and end <= right for left, right in spans):
            continue
        spans.append((start, end))
        if value not in kept:
            kept.append(value)
    return kept


def numbers(text: str) -> list[str]:
    """Номера пунктов и адреса. Повтор не возвращается."""
    return _unique(_NUMBER.findall(text))


def edition_phrase(text: str) -> str | None:
    """Фраза «редакция V0», если она есть в тексте."""
    match = _EDITION.search(text)
    if match is None:
        return None
    return match.group(0)


def query_date(text: str) -> PartialDate | None:
    """Первая явная дата вопроса. День не подставляется."""
    match = _DATE.search(text)
    if match is None:
        return None
    day_text, month_text, year_text = match.groups()
    month = _month_number(month_text)
    if month is None:
        return None
    payload: dict[str, int] = {
        "year": int(year_text),
        "month": month,
    }
    if day_text is not None:
        payload["day"] = int(day_text)
    return PartialDate.model_validate(payload)


def jurisdiction_of(text: str) -> str | None:
    """Код юрисдикции вида SYNTH-J1."""
    match = _JURISDICTION.search(text)
    if match is None:
        return None
    return match.group(0)


def split_aspects(question: str, limit: int) -> list[str]:
    """1–5 аспектов: отдельные вопросы и «и какой»."""
    clauses: list[str] = []
    for part in question.split("?"):
        for piece in _ASPECT_SPLIT.split(part):
            text = piece.strip(" .;")
            if text:
                clauses.append(text)
    if not clauses:
        clauses = [question.strip()]
    return clauses[:limit]


def lexical_terms(text: str, limit: int = 12) -> list[str]:
    """Обозначения, номера, изменение и содержательные слова."""
    terms: list[str] = []
    terms.extend(designations(text))
    terms.extend(numbers(text))
    change = _CHANGE.search(text)
    if change is not None:
        terms.append(_squash(change.group(0)))
    annex = _ANNEX.search(text)
    if annex is not None:
        terms.append(_squash(annex.group(0)))
    edition = edition_phrase(text)
    if edition is not None:
        terms.append(edition)
    for word in re.findall(r"[0-9A-Za-zА-Яа-яЁё\-]{5,}", text):
        if word.casefold() in _STOP:
            continue
        terms.append(word)
        if len(terms) >= limit:
            break
    return _unique(terms)[:limit]


def has_number(text: str, number: str) -> bool:
    """Номер стоит отдельно и не является частью 2_1."""
    pattern = rf"(?<![\d._]){re.escape(number)}(?![\d._])"
    return re.search(pattern, text) is not None


def _month_number(token: str) -> int | None:
    folded = token.casefold()
    for stem, month in _MONTHS:
        if folded.startswith(stem):
            return month
    return None


def _clean_designation(value: str) -> str:
    return " ".join(value.split())


def _squash(value: str) -> str:
    return " ".join(value.split())


def _unique(items: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        key = item.casefold()
        if item and key not in seen:
            seen.add(key)
            result.append(item)
    return result
