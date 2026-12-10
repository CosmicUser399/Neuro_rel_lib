"""Карточка источника: фрагмент, родитель и страница PDF."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from neuro_reliability.api.schemas import SourceView
from neuro_reliability.query.contracts import Citation
from neuro_reliability.query.contracts import Evidence

FragmentOf = Callable[[Evidence], tuple[str | None, int | None]]
_PAGE = re.compile(r"PDF,\s*страница\s+(\d+)")


def pdf_page(label: str) -> int | None:
    """Номер страницы из подписи локатора, если она подтверждена."""
    match = _PAGE.search(label)
    if match is None:
        return None
    number = int(match.group(1))
    if number < 1:
        return None
    return number


def source_view(
    *,
    citation: Citation,
    evidence: Evidence,
    show_fragment: bool,
    parent_context: str | None = None,
    pdf_page_number: int | None = None,
) -> SourceView:
    """Собрать карточку. Без show_fragment остаются реквизиты."""
    data: dict[str, Any] = {
        "citation": citation,
        "snapshot_id": evidence.snapshot_id,
        "show_fragment": show_fragment,
    }
    if not show_fragment:
        return SourceView.model_validate(data)
    data["quote"] = evidence.quote
    if parent_context:
        data["parent_context"] = parent_context
    page = pdf_page_number
    if page is None:
        page = pdf_page(citation.locator_label)
    if page is not None:
        data["pdf_page"] = page
    return SourceView.model_validate(data)
