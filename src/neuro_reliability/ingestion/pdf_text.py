"""Текстовый слой PDF локальной библиотекой.

Байты не отправляются провайдеру. Читается только
текст страниц и видимый CropBox.
"""

from __future__ import annotations

import io
import logging
from dataclasses import dataclass

from pypdf import PdfReader
from pypdf.errors import PdfReadError

logger = logging.getLogger(__name__)

TOOL_NAME = "pypdf"


def tool_version() -> str:
    """Версия локальной библиотеки чтения PDF."""
    from pypdf import __version__

    return __version__


@dataclass(frozen=True)
class PdfPageText:
    """Текст и размер одной физической страницы."""

    text: str
    width: float
    height: float


def read_pdf_pages(data: bytes) -> tuple[PdfPageText, ...] | None:
    """Прочитать страницы в физическом порядке.

    None — слой не прочитан. Пустой кортеж — PDF без страниц.
    """
    try:
        reader = PdfReader(io.BytesIO(data))
        pages = tuple(_page(item) for item in reader.pages)
    except (PdfReadError, ValueError, OSError, TypeError):
        logger.warning("текстовый слой PDF не прочитан")
        return None
    return pages


def _page(item: object) -> PdfPageText:
    text = getattr(item, "extract_text", None)
    raw = text() if callable(text) else ""
    if not isinstance(raw, str):
        raw = ""
    box = getattr(item, "cropbox", None)
    width = _side(box, "width")
    height = _side(box, "height")
    return PdfPageText(text=raw, width=width, height=height)


def _side(box: object, name: str) -> float:
    if box is None:
        return 0.0
    value = getattr(box, name, 0)
    try:
        return abs(float(value))
    except (TypeError, ValueError):
        return 0.0
