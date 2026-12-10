"""Возможные интервалы PartialDate."""

from __future__ import annotations

import calendar
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from neuro_reliability.models.block_a import StatusAssertion
from neuro_reliability.models.partial_date import PartialDate


@dataclass(frozen=True)
class DateInterval:
    """Включительные календарные границы."""

    start: date
    end: date


def interval_of(value: PartialDate) -> DateInterval:
    """Все календарные дни, совместимые с точностью даты."""
    if value.month is None:
        start = date(value.year, 1, 1)
        end = date(value.year, 12, 31)
        return DateInterval(start, end)
    if value.day is None:
        last = calendar.monthrange(value.year, value.month)[1]
        start = date(value.year, value.month, 1)
        return DateInterval(start, date(value.year, value.month, last))
    day = date(value.year, value.month, value.day)
    return DateInterval(day, day)


def chronology(earlier: PartialDate, later: PartialDate) -> str:
    """Порядок пары: established, conflict или uncertain.

    conflict — каждый день первой даты позже каждого дня
    второй. uncertain — возможны оба порядка. Равенство
    одного дня считается установленным порядком.
    """
    left = interval_of(earlier)
    right = interval_of(later)
    if left.start > right.end:
        return "conflict"
    if left.end <= right.start:
        return "established"
    return "uncertain"


def intersects(left: DateInterval, right: DateInterval) -> bool:
    """Есть ли общий календарный день."""
    return left.start <= right.end and right.start <= left.end


def same_partial(left: PartialDate, right: PartialDate) -> bool:
    """Совпадают ли год, месяц и день без подстановки."""
    return (
        left.year == right.year
        and left.month == right.month
        and left.day == right.day
    )


_BLOCKING = frozenset({"suspended", "withdrawn", "superseded", "expired"})


def status_satisfies(
    assertions: Sequence[StatusAssertion],
    jurisdiction: str,
    on: PartialDate,
) -> bool:
    """Есть ли однозначный in_force на дату и область.

    UNKNOWN и статус unknown запросу не удовлетворяют.
    Пересечение in_force и suspended блокирует вывод.
    """
    if jurisdiction == "UNKNOWN":
        return False
    window = interval_of(on)
    statuses: set[str] = set()
    for item in assertions:
        if item.jurisdiction == "UNKNOWN" or item.status == "unknown":
            continue
        if item.jurisdiction != jurisdiction:
            continue
        if not intersects(interval_of(item.as_of_date), window):
            continue
        statuses.add(item.status)
    if "in_force" in statuses and statuses & _BLOCKING:
        return False
    return statuses == {"in_force"}
