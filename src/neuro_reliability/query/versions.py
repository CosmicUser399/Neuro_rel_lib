"""VersionScope v3: редакция до поиска и после него.

«Последняя загруженная» редакция не выбирается.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from neuro_reliability.models.block_a import StatusAssertion
from neuro_reliability.models.partial_date import PartialDate
from neuro_reliability.query.contracts import VersionBasis
from neuro_reliability.query.contracts import VersionGroup
from neuro_reliability.query.contracts import VersionMember
from neuro_reliability.query.contracts import VersionScope
from neuro_reliability.query.mentions import edition_phrase
from neuro_reliability.query.mentions import jurisdiction_of
from neuro_reliability.query.mentions import query_date
from neuro_reliability.validators.intervals import intersects
from neuro_reliability.validators.intervals import interval_of

_BLOCKING = frozenset(
    {"suspended", "withdrawn", "superseded", "expired"}
)
_KEY = re.compile(r"^[A-Za-z]*\d+$")


@dataclass(frozen=True, slots=True)
class EditionFact:
    """Редакция, которую можно включить в область ответа."""

    document_id: str
    version_id: str
    designation: str
    edition_label: str | None = None
    edition_key: str | None = None
    effective_date: PartialDate | None = None
    termination_date: PartialDate | None = None
    status_assertions: tuple[StatusAssertion, ...] = ()


def resolve_version_scope(
    question: str,
    editions: Sequence[EditionFact],
    *,
    jurisdiction: str | None = None,
) -> VersionScope:
    """Собрать группы применимости. Порядок списка не решает выбор."""
    area = jurisdiction or jurisdiction_of(question)
    asked = query_date(question)
    chosen: list[tuple[EditionFact, VersionBasis]] = []
    warnings: list[str] = []
    for rows in _by_document(editions):
        picks, notes = _pick(question, rows, asked)
        chosen.extend(picks)
        warnings.extend(notes)
    warnings.extend(_status_warnings(chosen, area, asked))
    if not chosen:
        warnings.append("на дату редакция не выбрана")
        return _scope(
            [
                VersionGroup(
                    group_id="VG1",
                    label="редакция не выбрана",
                    basis="unknown",
                    members=[],
                )
            ],
            warnings,
        )
    groups = _groups(chosen)
    return _scope(groups, warnings)


def version_ids(scope: VersionScope) -> frozenset[str]:
    """Все редакции, которые фильтр поиска имеет право читать."""
    found: set[str] = set()
    for group in scope.groups:
        for member in group.members:
            found.add(member.version_id)
    return frozenset(found)


def _by_document(
    editions: Sequence[EditionFact],
) -> list[list[EditionFact]]:
    order: list[str] = []
    grouped: dict[str, list[EditionFact]] = {}
    for item in editions:
        if item.document_id not in grouped:
            order.append(item.document_id)
            grouped[item.document_id] = []
        grouped[item.document_id].append(item)
    return [grouped[document_id] for document_id in order]


def _pick(
    question: str,
    rows: Sequence[EditionFact],
    asked: PartialDate | None,
) -> tuple[list[tuple[EditionFact, VersionBasis]], list[str]]:
    named = [row for row in rows if _named(question, row)]
    if named:
        basis: VersionBasis = (
            "historical_comparison"
            if _comparison(question) and len(named) > 1
            else "explicit_edition"
        )
        return [(row, basis) for row in named], []
    if asked is not None:
        matched = [row for row in rows if _covers(row, asked)]
        if len(matched) == 1:
            return [(matched[0], "explicit_date")], []
        if len(matched) > 1:
            return (
                [(row, "ambiguous") for row in matched],
                ["на дату подходят несколько редакций"],
            )
        return [], ["на дату редакция не выбрана"]
    if len(rows) == 1:
        return [(rows[0], "unknown")], ["редакция не названа"]
    return (
        [(row, "unknown") for row in rows],
        ["редакция не названа"],
    )


def _named(question: str, row: EditionFact) -> bool:
    folded = question.casefold()
    label = row.edition_label
    if label is not None and label.casefold() in folded:
        return True
    phrase = edition_phrase(question)
    key = row.edition_key
    if phrase is not None and key is not None and _key_in(phrase, key):
        return True
    if key is None or _KEY.fullmatch(key) is None or len(key) < 2:
        return False
    return _key_in(question, key)


def _comparison(question: str) -> bool:
    folded = question.casefold()
    return "сравн" in folded or "до и после" in folded


def _covers(row: EditionFact, asked: PartialDate) -> bool:
    window = interval_of(asked)
    if row.effective_date is None and row.termination_date is None:
        return True
    if row.effective_date is None:
        start = date.min
    else:
        start = interval_of(row.effective_date).start
    if row.termination_date is None:
        end = date.max
    else:
        end = interval_of(row.termination_date).end
    return window.start <= end and start <= window.end


def _status_warnings(
    chosen: Sequence[tuple[EditionFact, VersionBasis]],
    jurisdiction: str | None,
    asked: PartialDate | None,
) -> list[str]:
    if jurisdiction is None or asked is None:
        return []
    if not any(
        _conflict(row.status_assertions, jurisdiction, asked)
        for row, _basis in chosen
    ):
        return []
    return ["статус редакции в юрисдикции не однозначен"]


def _conflict(
    assertions: Sequence[StatusAssertion],
    jurisdiction: str,
    asked: PartialDate,
) -> bool:
    window = interval_of(asked)
    statuses: set[str] = set()
    for item in assertions:
        if item.jurisdiction != jurisdiction or item.status == "unknown":
            continue
        if not intersects(interval_of(item.as_of_date), window):
            continue
        statuses.add(item.status)
    return "in_force" in statuses and bool(statuses & _BLOCKING)


def _key_in(text: str, key: str) -> bool:
    pattern = rf"(?<![A-Za-z0-9]){re.escape(key)}(?![A-Za-z0-9])"
    return re.search(pattern, text, re.IGNORECASE) is not None


def _groups(
    chosen: Sequence[tuple[EditionFact, VersionBasis]],
) -> list[VersionGroup]:
    separate = _separate(chosen)
    if not separate:
        basis = chosen[0][1]
        return [
            VersionGroup(
                group_id="VG1",
                label=_joined_label([row for row, _basis in chosen]),
                basis=basis,
                members=[_member(row) for row, _basis in chosen],
            )
        ]
    groups: list[VersionGroup] = []
    for index, (row, basis) in enumerate(chosen, start=1):
        groups.append(
            VersionGroup(
                group_id=f"VG{index}",
                label=row.edition_label or row.edition_key or row.version_id,
                basis=basis,
                members=[_member(row)],
            )
        )
    return groups


def _separate(
    chosen: Sequence[tuple[EditionFact, VersionBasis]],
) -> bool:
    if any(
        basis in {"historical_comparison", "ambiguous", "unknown"}
        for _row, basis in chosen
    ):
        return True
    documents = [row.document_id for row, _basis in chosen]
    return len(documents) != len(set(documents))


def _joined_label(rows: Sequence[EditionFact]) -> str:
    labels = [
        row.edition_label or row.edition_key or row.version_id
        for row in rows
    ]
    return "; ".join(labels)


def _member(row: EditionFact) -> VersionMember:
    return VersionMember(
        document_id=row.document_id,
        version_id=row.version_id,
    )


def _scope(
    groups: list[VersionGroup],
    warnings: list[str],
) -> VersionScope:
    unique: list[str] = []
    for item in warnings:
        if item not in unique:
            unique.append(item)
    return VersionScope(
        scope_id="VS1",
        groups=groups,
        warnings=unique,
    )
