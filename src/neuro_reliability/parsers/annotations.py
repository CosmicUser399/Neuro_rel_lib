"""Аннотации, кандидаты изменений и буквальные ссылки.

Даты берутся только из явного текста. Общая дата
записи не подставляется в операцию с собственной датой.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from dataclasses import field

from neuro_reliability.models.partial_date import PartialDate
from neuro_reliability.parsers.core import TreeNode
from neuro_reliability.parsers.core import node_text

_MONTHS = {
    "января": 1,
    "февраля": 2,
    "марта": 3,
    "апреля": 4,
    "мая": 5,
    "июня": 6,
    "июля": 7,
    "августа": 8,
    "сентября": 9,
    "октября": 10,
    "ноября": 11,
    "декабря": 12,
}
_DATE = re.compile(
    r"(\d{1,2})\s+([А-Яа-яЁё]+)\s+(\d{4})\s+года",
)
_CUE = re.compile(
    r"(?:в действие с|вступает в силу с|вступили в силу с|"
    r"вступление в силу установлено с|"
    r"включен(?:а|о)?\s+с|дополнен(?:а|о)?\s+с)",
    re.IGNORECASE,
)
_UNTIL = re.compile(
    r"не применяются до|не применяется до",
    re.IGNORECASE,
)
_APPLY = re.compile(r"применя\w*", re.IGNORECASE)
_FROM = re.compile(
    r"от\s+(\d{1,2})\s+([А-Яа-яЁё]+)\s+(\d{4})\s+года",
)
_UNDER = re.compile(r"<u>(.*?)</u>", re.DOTALL)
_NOTE = re.compile(
    r"\([^()]*(?:редакц|в ред|дополнительно включен|Изменение)[^()]*\)",
    re.IGNORECASE,
)
_POINT = re.compile(
    r"пункт[аеу]?\s+(\d+(?:_\d+)?)",
    re.IGNORECASE,
)
_ARTICLE = re.compile(
    r"стать[яиею]\s+(\d+(?:_\d+)?)",
    re.IGNORECASE,
)
_SPLIT = re.compile(r"\s*;\s*|\s+За исключением\s+", re.IGNORECASE)


@dataclass
class OperationDraft:
    """Одна операция внутри примечания."""

    operation_type: str
    original_text: str
    effective_date: PartialDate | None = None
    applicability_date: PartialDate | None = None
    applicability_conditions: str | None = None
    designation: str | None = None


@dataclass
class ReferenceDraft:
    """Подчёркнутый или буквальный кандидат ссылки."""

    text: str
    owner: TreeNode
    resolution: str
    target: TreeNode | None = None
    target_number: str | None = None
    target_kind: str | None = None
    locator: str | None = None


@dataclass
class NoteDraft:
    """Аннотация и необязательная запись об изменении."""

    owner: TreeNode
    original_text: str
    annotation_type: str
    origin: str
    resolution: str
    target: TreeNode | None
    locator: str | None
    effective_date: PartialDate | None = None
    applicability_date: PartialDate | None = None
    applicability_conditions: str | None = None
    amending_date: PartialDate | None = None
    designation: str | None = None
    make_amendment: bool = False
    history_owner: TreeNode | None = None
    operations: list[OperationDraft] = field(default_factory=list)
    references: list[ReferenceDraft] = field(default_factory=list)


def collect_annotations(
    root: TreeNode,
    source: str,
) -> tuple[list[NoteDraft], list[ReferenceDraft]]:
    """Собрать аннотации и ссылки по дереву."""
    notes: list[NoteDraft] = []
    references: list[ReferenceDraft] = []
    for node in _walk(root):
        text = node_text(node, source).strip()
        if text == "":
            continue
        if node.element_type == "amendment_entry":
            notes.append(_entry(node, text, root))
        elif node.element_type == "note" or node.original_type == "note":
            notes.append(_note(node, text, root))
        else:
            for match in _NOTE.finditer(text):
                notes.append(_note(node, match.group(0), root))
        for match in _UNDER.finditer(text):
            inner = " ".join(match.group(1).split())
            if inner == "":
                continue
            references.append(_reference(inner, node, root))
    for note in notes:
        for ref in references:
            if ref.owner is note.owner and ref.text in note.original_text:
                note.references.append(ref)
    return notes, references


def _walk(node: TreeNode) -> list[TreeNode]:
    found = [node]
    for child in node.children:
        found.extend(_walk(child))
    return found


def _note(node: TreeNode, text: str, root: TreeNode) -> NoteDraft:
    operations = _operations(text)
    resolution, target, locator = _target(node, text, root)
    effective = _single_effective(operations)
    applicability = _single_applicability(operations)
    conditions = _conditions(text)
    kind = "applicability_note" if applicability else "amendment_note"
    if "Изменение" in text and node.element_type != "note":
        kind = "amendment_note"
    designation = next(
        (item.designation for item in operations if item.designation),
        _designation(text),
    )
    return NoteDraft(
        owner=node,
        original_text=text,
        annotation_type=kind,
        origin="editorial",
        resolution=resolution,
        target=target,
        locator=locator,
        effective_date=effective,
        applicability_date=applicability,
        applicability_conditions=conditions,
        amending_date=_from_date(text),
        designation=designation,
        make_amendment=bool(operations),
        operations=operations,
    )


def _entry(node: TreeNode, text: str, root: TreeNode) -> NoteDraft:
    del root
    operations = _operations(text)
    if not operations:
        operations = [
            OperationDraft(
                "unknown",
                text,
                designation=_designation(text),
                effective_date=_date_after(_CUE, text),
            )
        ]
    return NoteDraft(
        owner=node,
        original_text=text,
        annotation_type="amendment_note",
        origin="editorial",
        resolution="unresolved",
        target=None,
        locator=text,
        amending_date=_from_date(text),
        designation=_designation(text),
        make_amendment=True,
        history_owner=node,
        operations=operations,
    )


def _operations(text: str) -> list[OperationDraft]:
    parts = [part for part in _SPLIT.split(text) if part.strip()]
    if len(parts) <= 1:
        parts = [text]
    drafts: list[OperationDraft] = []
    for part in parts:
        effective = _date_after(_CUE, part)
        applicability = _applicability_date(part)
        designation = _designation(part)
        if (
            effective is None
            and applicability is None
            and designation is None
            and not _signal(part)
        ):
            continue
        drafts.append(
            OperationDraft(
                _operation_type(part, applicability),
                part.strip(),
                effective_date=effective,
                applicability_date=applicability,
                applicability_conditions=_conditions(part),
                designation=designation,
            )
        )
    return drafts


def _single_effective(
    operations: list[OperationDraft],
) -> PartialDate | None:
    dates = [
        item.effective_date
        for item in operations
        if item.effective_date is not None
    ]
    if len(dates) == 1:
        return dates[0]
    return None


def _single_applicability(
    operations: list[OperationDraft],
) -> PartialDate | None:
    dates = [
        item.applicability_date
        for item in operations
        if item.applicability_date is not None
    ]
    if len(dates) == 1:
        return dates[0]
    return None


def _applicability_date(text: str) -> PartialDate | None:
    if _UNTIL.search(text) is not None:
        return _date_after(_UNTIL, text)
    if _APPLY.search(text) is None:
        return None
    cue = re.compile(r"применя\w*(?:[^.]{0,80}?)\sс", re.IGNORECASE)
    return _date_after(cue, text)


def _date_after(
    cue: re.Pattern[str],
    text: str,
) -> PartialDate | None:
    found = cue.search(text)
    if found is None:
        return None
    return _first_date(text[found.end() :])


def _from_date(text: str) -> PartialDate | None:
    found = _FROM.search(text)
    if found is None:
        return None
    return _partial(found.group(1), found.group(2), found.group(3))


def _first_date(text: str) -> PartialDate | None:
    found = _DATE.search(text)
    if found is None:
        return None
    return _partial(found.group(1), found.group(2), found.group(3))


def _partial(day: str, month: str, year: str) -> PartialDate | None:
    number = _MONTHS.get(month.casefold())
    if number is None:
        return None
    return PartialDate.model_validate(
        {"year": int(year), "month": number, "day": int(day)}
    )


def _designation(text: str) -> str | None:
    underlined = _UNDER.search(text)
    if underlined is not None:
        value = " ".join(underlined.group(1).split())
        if value != "":
            return value
    found = re.search(
        r"((?:Федеральн\w+\s+закон\w*|Синтетическ\w+\s+\w+)"
        r"(?:\s+от\s+\d{1,2}\s+\S+\s+\d{4}\s+года)?"
        r"(?:\s+N\s+\S+)?)",
        text,
        re.IGNORECASE,
    )
    if found is None:
        return None
    return " ".join(found.group(1).split())


def _operation_type(text: str, applicability: PartialDate | None) -> str:
    folded = text.casefold()
    if applicability is not None and "не применяются" in folded:
        return "applicability_change"
    if "включен" in folded:
        return "addition"
    if "редакц" in folded:
        return "modification"
    if applicability is not None:
        return "applicability_change"
    return "unknown"


def _signal(text: str) -> bool:
    folded = text.casefold()
    return (
        "редакц" in folded
        or "включен" in folded
        or "изменение" in folded
        or "в силу" in folded
    )


def _conditions(text: str) -> str | None:
    found = re.search(
        r"(не применяются до[^.]+\.|применяется к[^.]+\.)",
        text,
        re.IGNORECASE,
    )
    if found is None:
        return None
    return " ".join(found.group(1).split())


def _target(
    node: TreeNode,
    text: str,
    root: TreeNode,
) -> tuple[str, TreeNode | None, str | None]:
    point = _POINT.search(text)
    if point is not None and "настоящей статьи" in text.casefold():
        number = point.group(1)
        article = _ancestor(root, node, "article")
        matches = _clauses(article or root, number)
        if len(matches) == 1:
            return "resolved", matches[0], None
        if len(matches) > 1:
            return "ambiguous", None, f"пункт {number}"
        return "unresolved", None, f"пункт {number}"
    if node.element_type == "note":
        parent = _parent_of(root, node)
        if parent is not None and parent.element_type in {
            "clause",
            "article",
            "paragraph",
            "appendix",
        }:
            return "resolved", parent, None
    if node.element_type in {"clause", "paragraph", "article"}:
        return "resolved", node, None
    return "unresolved", None, text


def _reference(text: str, node: TreeNode, root: TreeNode) -> ReferenceDraft:
    point = _POINT.search(text)
    article = _ARTICLE.search(text)
    if point is not None and "акт" not in text.casefold():
        number = point.group(1)
        scope = root
        if "настоящей статьи" in text.casefold():
            scope = _ancestor(root, node, "article") or root
        matches = _clauses(scope, number)
        if len(matches) == 1:
            return ReferenceDraft(
                text,
                node,
                "resolved",
                matches[0],
                number,
                "element",
            )
        if len(matches) > 1:
            return ReferenceDraft(
                text,
                node,
                "ambiguous",
                None,
                number,
                None,
                f"пункт {number}",
            )
    if article is not None and "акт" not in text.casefold():
        number = article.group(1)
        matches = [
            item
            for item in _walk(root)
            if item.element_type == "article" and item.number == number
        ]
        if len(matches) == 1:
            return ReferenceDraft(
                text,
                node,
                "resolved",
                matches[0],
                number,
                "element",
            )
    return ReferenceDraft(text, node, "unresolved", locator=text)


def _ancestor(
    root: TreeNode,
    node: TreeNode,
    kind: str,
) -> TreeNode | None:
    path = _path_to(root, node)
    if path is None:
        return None
    for item in reversed(path[:-1]):
        if item.element_type == kind:
            return item
    return None


def _path_to(
    root: TreeNode,
    target: TreeNode,
) -> list[TreeNode] | None:
    if root is target:
        return [root]
    for child in root.children:
        found = _path_to(child, target)
        if found is not None:
            return [root, *found]
    return None


def _parent_of(root: TreeNode, target: TreeNode) -> TreeNode | None:
    for node in _walk(root):
        for child in node.children:
            if child is target:
                return node
    return None


def _clauses(scope: TreeNode, number: str) -> list[TreeNode]:
    return [
        item
        for item in _walk(scope)
        if item.element_type == "clause" and item.number == number
    ]
