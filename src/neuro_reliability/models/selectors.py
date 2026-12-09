"""Размеченные селекторы координат блока A."""

from __future__ import annotations

import math
from typing import Annotated
from typing import Literal
from typing import Self

from pydantic import Field
from pydantic import TypeAdapter
from pydantic import model_validator

from neuro_reliability.models.base import NonEmptyStr
from neuro_reliability.models.base import UndmModel

ArtifactFormatName = Literal[
    "pdf",
    "md",
    "txt",
    "html",
    "xlsx",
    "image",
    "other",
]

_XLSX_MAX_ROW = 1_048_576
_XLSX_MAX_COL = 16_384
_COMPATIBLE: dict[ArtifactFormatName, frozenset[str]] = {
    "pdf": frozenset({"whole", "pdf"}),
    "md": frozenset({"whole", "text"}),
    "txt": frozenset({"whole", "text"}),
    "html": frozenset({"whole", "html"}),
    "xlsx": frozenset({"whole", "xlsx"}),
    "image": frozenset({"whole", "image"}),
    "other": frozenset({"whole"}),
}


def _finite(number: int | float) -> None:
    if isinstance(number, float) and not math.isfinite(number):
        raise ValueError("координата box должна быть конечной")


def _positive_area(box: list[int | float]) -> None:
    if len(box) != 4:
        raise ValueError("box содержит четыре координаты")
    for number in box:
        _finite(number)
    x0, y0, x1, y1 = box
    if not (x0 < x1 and y0 < y1):
        raise ValueError("площадь box должна быть положительной")


class WholeSelector(UndmModel):
    """Весь артефакт без дополнительных координат."""

    kind: Literal["whole"]


class TextSelector(UndmModel):
    """Полуоткрытый диапазон скаляров Unicode."""

    kind: Literal["text"]
    start: int
    end: int

    @model_validator(mode="after")
    def _range(self) -> Self:
        if self.start < 0 or self.end <= self.start:
            raise ValueError("диапазон text: 0 ≤ start < end")
        return self


class PdfSelector(UndmModel):
    """Физическая страница PDF и необязательная рамка."""

    kind: Literal["pdf"]
    page_index: int
    printed_label: NonEmptyStr | None = None
    box: list[int | float] | None = None

    @model_validator(mode="after")
    def _page(self) -> Self:
        if self.page_index < 0:
            raise ValueError("page_index отсчитывается от нуля")
        if self.box is not None:
            _positive_area(self.box)
        return self


class HtmlSelector(UndmModel):
    """Узел HTML и необязательный диапазон текста."""

    kind: Literal["html"]
    node_path: list[int]
    html_parser_id: NonEmptyStr
    start: int | None = None
    end: int | None = None

    @model_validator(mode="after")
    def _node(self) -> Self:
        if any(index < 0 for index in self.node_path):
            raise ValueError("индексы node_path неотрицательны")
        if (self.start is None) != (self.end is None):
            raise ValueError("start и end html задаются парой")
        if (
            self.start is not None
            and self.end is not None
            and (self.start < 0 or self.end <= self.start)
        ):
            raise ValueError("диапазон html: 0 ≤ start < end")
        return self


class XlsxSelector(UndmModel):
    """Полуоткрытая область листа XLSX."""

    kind: Literal["xlsx"]
    sheet_index: int
    sheet_name: NonEmptyStr
    row_start: int
    row_end: int
    col_start: int
    col_end: int

    @model_validator(mode="after")
    def _sheet(self) -> Self:
        if self.sheet_index < 0:
            raise ValueError("sheet_index отсчитывается от нуля")
        rows_ok = 0 <= self.row_start < self.row_end <= _XLSX_MAX_ROW
        cols_ok = 0 <= self.col_start < self.col_end <= _XLSX_MAX_COL
        if not rows_ok:
            raise ValueError("строки xlsx вне полуоткрытого диапазона")
        if not cols_ok:
            raise ValueError(
                "столбцы xlsx вне полуоткрытого диапазона"
            )
        return self


class ImageSelector(UndmModel):
    """Прямоугольник растра или весь растр."""

    kind: Literal["image"]
    box: list[int] | None = None

    @model_validator(mode="after")
    def _raster(self) -> Self:
        if self.box is None:
            return self
        if len(self.box) != 4:
            raise ValueError("box содержит четыре координаты")
        if any(coordinate < 0 for coordinate in self.box):
            raise ValueError("координаты изображения неотрицательны")
        x0, y0, x1, y1 = self.box
        if not (x0 < x1 and y0 < y1):
            raise ValueError("площадь box должна быть положительной")
        return self


Selector = Annotated[
    WholeSelector
    | TextSelector
    | PdfSelector
    | HtmlSelector
    | XlsxSelector
    | ImageSelector,
    Field(discriminator="kind"),
]

_SELECTOR_ADAPTER: TypeAdapter[Selector] = TypeAdapter(Selector)


def parse_selector(data: object) -> Selector:
    """Разобрать размеченное объединение Selector."""
    return _SELECTOR_ADAPTER.validate_python(data)


def ensure_selector_compatible(
    selector: Selector,
    artifact_format: ArtifactFormatName,
) -> None:
    """Проверить kind селектора против формата артефакта.

    Несовместимая пара, например text на PDF, — ошибка.
    """
    allowed = _COMPATIBLE.get(artifact_format)
    if allowed is None:
        message = f"неизвестный формат: {artifact_format}"
        raise ValueError(message)
    if selector.kind not in allowed:
        message = (
            f"селектор {selector.kind} несовместим "
            f"с форматом {artifact_format}"
        )
        raise ValueError(message)
