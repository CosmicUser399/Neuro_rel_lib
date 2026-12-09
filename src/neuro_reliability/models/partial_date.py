"""Частичная нормативная дата блока A."""

from __future__ import annotations

import calendar
from typing import Self

from pydantic import model_validator

from neuro_reliability.models.base import UndmModel


class PartialDate(UndmModel):
    """Год и указанные источником месяц и день.

    День проверяется по пролептическому григорианскому
    календарю. Отсутствующие части не сериализуются.
    """

    year: int
    month: int | None = None
    day: int | None = None

    @model_validator(mode="after")
    def _calendar(self) -> Self:
        if not 1 <= self.year <= 9999:
            raise ValueError("год PartialDate вне диапазона 1–9999")
        if self.month is None:
            if self.day is not None:
                raise ValueError("день PartialDate требует месяц")
            return self
        if not 1 <= self.month <= 12:
            raise ValueError("месяц PartialDate вне диапазона 1–12")
        if self.day is None:
            return self
        last_day = calendar.monthrange(self.year, self.month)[1]
        if not 1 <= self.day <= last_day:
            raise ValueError("день PartialDate отсутствует в календаре")
        return self
