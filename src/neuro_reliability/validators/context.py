"""Внешние факты, которых нет в записях пакета."""

from __future__ import annotations

from dataclasses import dataclass
from dataclasses import field


@dataclass(frozen=True)
class PdfPageGeometry:
    """Ширина и высота видимого CropBox в пунктах."""

    width: float
    height: float


@dataclass(frozen=True)
class PdfGeometry:
    """Страницы PDF с нуля, в физическом порядке."""

    pages: tuple[PdfPageGeometry, ...]


@dataclass(frozen=True)
class XlsxGeometry:
    """Имена листов по возрастанию sheet_index."""

    sheet_names: tuple[str, ...]


@dataclass(frozen=True)
class ImageGeometry:
    """Размер растра в пикселях."""

    width: int
    height: int


@dataclass(frozen=True)
class ServiceSpan:
    """Отброшенная служебная строка в скалярах Unicode."""

    artifact_id: str
    start: int
    end: int


@dataclass(frozen=True)
class StructureExpectation:
    """Ожидаемые печатные номера дерева.

    Номера сравниваются как множества с учётом повторов.
    Пустой кортеж не участвует в проверке этой группы.
    """

    article_numbers: tuple[str, ...] = ()
    appendix_numbers: tuple[str, ...] = ()
    chapter_numbers: tuple[str, ...] = ()


@dataclass(frozen=True)
class TableCrossCheck:
    """Пара primary и cross_check для сверки чисел."""

    primary_text: str
    cross_text: str


@dataclass
class ValidationContext:
    """Байты, геометрия, снимки профилей и эталон дерева."""

    artifact_bytes: dict[str, bytes] = field(default_factory=dict)
    registered_storage_keys: dict[str, str] = field(
        default_factory=dict,
    )
    profile_snapshots: set[str] | None = None
    configuration_snapshots: set[str] | None = None
    pdf_geometry: dict[str, PdfGeometry] = field(default_factory=dict)
    xlsx_geometry: dict[str, XlsxGeometry] = field(
        default_factory=dict,
    )
    image_geometry: dict[str, ImageGeometry] = field(
        default_factory=dict,
    )
    service_spans: list[ServiceSpan] = field(default_factory=list)
    structure: StructureExpectation | None = None
    table_checks: list[TableCrossCheck] = field(default_factory=list)
    admitted_artifact_ids: set[str] | None = None
    require_snapshots: bool = False
