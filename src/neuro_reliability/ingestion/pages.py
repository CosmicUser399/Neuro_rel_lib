"""Подтверждение страниц по меткам «Страница N».

Метки MD и TXT сверяются между собой и с текстовым
слоем PDF. Совпадение всех меток даёт сегмент MD между
метками и страницу целиком, без рамки. Расхождение
отклоняет файл соответствия, и цитата ведёт к MD.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from neuro_reliability.ingestion.pdf_text import TOOL_NAME
from neuro_reliability.ingestion.pdf_text import PdfPageText
from neuro_reliability.ingestion.pdf_text import tool_version
from neuro_reliability.models.block_a import SourceLocation
from neuro_reliability.models.selectors import PdfSelector
from neuro_reliability.models.selectors import TextSelector

METHOD = "page_label_v1"
_LABEL = re.compile(r"Страница\s+(\d+)(?!\d)")
_TXT_LINE = re.compile(r"Страница\s+(\d+)$")

AlignmentStatus = Literal["confirmed", "rejected", "absent"]


@dataclass(frozen=True)
class PageSpan:
    """Сегмент MD одной подтверждённой страницы."""

    page_index: int
    printed_label: str
    start: int
    end: int


@dataclass(frozen=True)
class _Mark:
    number: int
    start: int
    end: int


@dataclass(frozen=True)
class PageAlignment:
    """Итог сверки меток. spans заполнен только при confirmed."""

    status: AlignmentStatus
    reason: str | None
    spans: tuple[PageSpan, ...]
    method: str
    tool: str
    tool_version: str


@dataclass(frozen=True)
class QuoteCard:
    """Подпись локатора для карточки цитаты.

    accepted ложно при чужой печатной странице (E07).
    pdf_page — физическая страница с единицы, только
    когда подтверждена страница целиком.
    """

    accepted: bool
    locator_label: str
    pdf_page: int | None
    reason: str | None = None


def confirm_page_alignment(
    md_text: str,
    txt_text: str | None,
    pdf_pages: tuple[PdfPageText, ...] | None,
) -> PageAlignment:
    """Сверить метки MD, TXT и текстового слоя PDF.

    Метка открывает страницу: текст после неё до следующей
    метки относится к этой странице. После последней метки
    сегмент идёт до конца MD. На странице с индексом N-1
    должна стоять метка N.
    """
    marks, mark_error = _md_marks(md_text)
    md_numbers = [mark.number for mark in marks]
    txt_numbers = None if txt_text is None else _txt_numbers(txt_text)
    pdf_numbers = (
        None
        if pdf_pages is None
        else [_label_numbers(page.text) for page in pdf_pages]
    )
    if mark_error is not None:
        return _reject(mark_error)
    if _nothing(md_numbers, txt_numbers, pdf_numbers):
        return _absent()
    if txt_numbers is None:
        return _reject("нет TXT для сверки меток")
    if pdf_pages is None or pdf_numbers is None:
        return _reject("нет текстового слоя PDF")
    if md_numbers != txt_numbers:
        return _reject("метки MD и TXT разошлись")
    expected = list(range(1, len(md_numbers) + 1))
    if md_numbers != expected:
        return _reject("пропуск, сдвиг или повтор метки")
    if len(pdf_numbers) != len(expected):
        return _reject("число страниц PDF не равно числу меток")
    labels: list[str] = []
    for index, found in enumerate(pdf_numbers):
        if found != [index + 1]:
            return _reject("метка PDF не совпала со страницей")
        visible = _label_texts(pdf_pages[index].text)
        labels.append(visible[0])
    return PageAlignment(
        status="confirmed",
        reason=None,
        spans=tuple(_spans(md_text, marks, labels)),
        method=METHOD,
        tool=TOOL_NAME,
        tool_version=tool_version(),
    )


def attach_confirmed_pages(
    locations: list[SourceLocation],
    alignment: PageAlignment,
    *,
    primary_artifact_id: str,
    original_artifact_id: str,
) -> list[SourceLocation]:
    """Добавить страницы PDF и upstream у попадающих срезов.

    Уже заполненный upstream не заменяется. Без подтверждения
    список локаторов не меняется.
    """
    if alignment.status != "confirmed":
        return locations
    page_ids: dict[int, str] = {}
    created: list[SourceLocation] = []
    for span in alignment.spans:
        if span.page_index in page_ids:
            continue
        location_id = f"PG{span.page_index + 1:04d}"
        page_ids[span.page_index] = location_id
        created.append(
            SourceLocation.model_validate(
                {
                    "location_id": location_id,
                    "artifact_id": original_artifact_id,
                    "selector": {
                        "kind": "pdf",
                        "page_index": span.page_index,
                        "printed_label": span.printed_label,
                    },
                }
            )
        )
    updated: list[SourceLocation] = []
    for location in locations:
        updated.append(
            _with_upstream(
                location,
                alignment.spans,
                page_ids,
                primary_artifact_id,
            )
        )
    return updated + created


def quote_card(
    location: SourceLocation,
    upstream: SourceLocation | None,
    *,
    artifact_name: str,
    claimed_printed_label: str | None = None,
) -> QuoteCard:
    """Собрать подпись локатора.

    Без upstream допустим только явный локатор MD.
    Заявленная чужая метка страницы карточку не проходит.
    """
    selector = location.selector
    if not isinstance(selector, TextSelector):
        raise ValueError("карточка цитаты читает селектор text")
    md_label = _md_label(selector, artifact_name)
    if upstream is None:
        if claimed_printed_label is not None:
            return QuoteCard(
                accepted=False,
                locator_label=md_label,
                pdf_page=None,
                reason="страница не подтверждена",
            )
        return QuoteCard(
            accepted=True,
            locator_label=md_label,
            pdf_page=None,
        )
    page = upstream.selector
    if not isinstance(page, PdfSelector) or page.box is not None:
        return QuoteCard(
            accepted=False,
            locator_label=md_label,
            pdf_page=None,
            reason="upstream не страница целиком",
        )
    label = page.printed_label
    if label is None:
        return QuoteCard(
            accepted=False,
            locator_label=md_label,
            pdf_page=None,
            reason="у страницы нет печатной метки",
        )
    foreign = (
        claimed_printed_label is not None
        and claimed_printed_label != label
    )
    if foreign:
        return QuoteCard(
            accepted=False,
            locator_label=md_label,
            pdf_page=None,
            reason="чужая печатная страница",
        )
    return QuoteCard(
        accepted=True,
        locator_label=f"PDF, страница целиком, метка «{label}»",
        pdf_page=page.page_index + 1,
    )


def alignment_configuration(
    extractor_configuration_sha256: str,
    alignment: PageAlignment,
) -> dict[str, object]:
    """Снимок настроек: хеш конвертера и инструмент страниц."""
    return {
        "extractor_configuration_sha256": (
            extractor_configuration_sha256
        ),
        "page_alignment": {
            "method": alignment.method,
            "tool": alignment.tool,
            "tool_version": alignment.tool_version,
        },
    }


def page_map_document(
    parsing_run_id: str,
    alignment: PageAlignment,
) -> dict[str, object]:
    """Файл соответствия: сегмент MD → страница целиком."""
    pages: list[dict[str, object]] = []
    for span in alignment.spans:
        pages.append(
            {
                "end": span.end,
                "page_index": span.page_index,
                "printed_label": span.printed_label,
                "start": span.start,
            }
        )
    return {
        "method": alignment.method,
        "pages": pages,
        "parsing_run_id": parsing_run_id,
        "schema_version": "page-alignment-v1",
        "tool": alignment.tool,
        "tool_version": alignment.tool_version,
    }


def _base(status: AlignmentStatus, reason: str | None) -> PageAlignment:
    return PageAlignment(
        status=status,
        reason=reason,
        spans=(),
        method=METHOD,
        tool=TOOL_NAME,
        tool_version=tool_version(),
    )


def _reject(reason: str) -> PageAlignment:
    return _base("rejected", reason)


def _absent() -> PageAlignment:
    return _base("absent", None)


def _nothing(
    md_numbers: list[int],
    txt_numbers: list[int] | None,
    pdf_numbers: list[list[int]] | None,
) -> bool:
    if md_numbers:
        return False
    if txt_numbers:
        return False
    if pdf_numbers is None:
        return True
    return all(not page for page in pdf_numbers)


def _md_marks(text: str) -> tuple[list[_Mark], str | None]:
    marks: list[_Mark] = []
    offset = 0
    for piece in text.splitlines(keepends=True):
        found = list(_LABEL.finditer(piece))
        if len(found) > 1:
            return [], "повтор метки в строке MD"
        if len(found) == 1:
            marks.append(
                _Mark(
                    number=int(found[0].group(1)),
                    start=offset,
                    end=offset + len(piece),
                )
            )
        offset += len(piece)
    return marks, None


def _txt_numbers(text: str) -> list[int]:
    numbers: list[int] = []
    for line in text.splitlines():
        found = _TXT_LINE.fullmatch(line.strip())
        if found is not None:
            numbers.append(int(found.group(1)))
    return numbers


def _label_numbers(text: str) -> list[int]:
    return [int(item) for item in _LABEL.findall(text)]


def _label_texts(text: str) -> list[str]:
    return [
        re.sub(r"\s+", " ", match.group(0)).strip()
        for match in _LABEL.finditer(text)
    ]


def _spans(
    text: str,
    marks: list[_Mark],
    labels: list[str],
) -> list[PageSpan]:
    spans: list[PageSpan] = []
    last = len(marks) - 1
    for index, mark in enumerate(marks):
        start = mark.end
        end = marks[index + 1].start if index != last else len(text)
        spans.append(
            PageSpan(
                page_index=mark.number - 1,
                printed_label=labels[index],
                start=start,
                end=end,
            )
        )
    return spans


def _with_upstream(
    location: SourceLocation,
    spans: tuple[PageSpan, ...],
    page_ids: dict[int, str],
    primary_artifact_id: str,
) -> SourceLocation:
    selector = location.selector
    if location.upstream_location_ids:
        return location
    if location.artifact_id != primary_artifact_id:
        return location
    if not isinstance(selector, TextSelector):
        return location
    span = _covering(spans, selector.start, selector.end)
    if span is None:
        return location
    return location.model_copy(
        update={"upstream_location_ids": [page_ids[span.page_index]]}
    )


def _covering(
    spans: tuple[PageSpan, ...],
    start: int,
    end: int,
) -> PageSpan | None:
    found: PageSpan | None = None
    for span in spans:
        inside = span.start <= start and end <= span.end
        if not inside or span.end <= span.start:
            continue
        if found is not None:
            return None
        found = span
    return found


def _md_label(selector: TextSelector, artifact_name: str) -> str:
    return (
        "Производный текст (MD/TXT, конвертер из "
        "ExtractionRun), символы "
        f"[{selector.start},{selector.end}); "
        f"{artifact_name}; "
        "страница первоисточника не подтверждена"
    )
