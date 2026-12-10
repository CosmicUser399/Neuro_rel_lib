"""Сравнение дерева с эталоном печатных номеров."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from collections.abc import Sequence
from typing import Any

from neuro_reliability.models.block_b import StructuralElement
from neuro_reliability.validators.context import StructureExpectation
from neuro_reliability.validators.issues import IssueDraft


def expectation_from_structure(
    structure: Mapping[str, Any],
) -> StructureExpectation:
    """Собрать номера из блока structure ожиданий."""
    return StructureExpectation(
        article_numbers=_numbers(structure.get("articles")),
        appendix_numbers=_numbers(structure.get("appendices")),
        chapter_numbers=_numbers(structure.get("chapters")),
    )


def _numbers(value: object) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    found: list[str] = []
    for item in value:
        if isinstance(item, dict) and item.get("number") is not None:
            found.append(str(item["number"]))
    return tuple(found)


def compare_structure(
    elements: Sequence[StructuralElement],
    expectation: StructureExpectation,
) -> list[IssueDraft]:
    """Сверить числа статей, приложений и глав с эталоном."""
    drafts: list[IssueDraft] = []
    _compare(
        drafts,
        "статей",
        expectation.article_numbers,
        _actual(elements, "article"),
    )
    _compare(
        drafts,
        "приложений",
        expectation.appendix_numbers,
        _actual(elements, "appendix"),
    )
    _compare(
        drafts,
        "глав",
        expectation.chapter_numbers,
        _actual(elements, "chapter"),
    )
    return drafts


def _actual(
    elements: Sequence[StructuralElement],
    element_type: str,
) -> list[str]:
    return [
        element.number
        for element in elements
        if (
            element.element_type == element_type and element.number is not None
        )
    ]


def _compare(
    drafts: list[IssueDraft],
    label: str,
    expected: tuple[str, ...],
    actual: list[str],
) -> None:
    if not expected:
        return
    if Counter(expected) == Counter(actual):
        return
    drafts.append(
        IssueDraft(
            rule_id="NUMBERING",
            severity="error",
            message=(
                f"число {label}: ожидалось {len(expected)}, "
                f"найдено {len(actual)}"
            ),
        )
    )


def match_ratio(
    expected: tuple[str, ...],
    actual: list[str],
) -> tuple[int, int]:
    """Сколько ожидаемых номеров нашлось, и сколько их всего."""
    if not expected:
        return (0, 0)
    found = Counter(actual)
    matched = 0
    for number in expected:
        if found[number] > 0:
            matched += 1
            found[number] -= 1
    return matched, len(expected)
