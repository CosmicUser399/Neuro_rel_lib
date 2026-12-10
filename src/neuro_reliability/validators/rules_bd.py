"""Межзаписочные проверки блоков B и D."""

from __future__ import annotations

from collections import defaultdict

from neuro_reliability.models.block_b import StructuralElement
from neuro_reliability.models.block_d import AmendmentOperation
from neuro_reliability.models.block_d import DocumentAmendment
from neuro_reliability.models.partial_date import PartialDate
from neuro_reliability.models.selectors import TextSelector
from neuro_reliability.validators.catalog import Catalog
from neuro_reliability.validators.context import ValidationContext
from neuro_reliability.validators.intervals import same_partial
from neuro_reliability.validators.issues import IssueLog

_SPECIAL_OPERATIONS = frozenset(
    {"applicability_change", "effective_date_change"}
)


def check_tree(catalog: Catalog, log: IssueLog) -> None:
    """B01: один корень, родитель той же редакции, без цикла."""
    grouped: dict[str, list[StructuralElement]] = defaultdict(list)
    for element in catalog.elements.values():
        grouped[element.version_id].append(element)
    for version_id, nodes in grouped.items():
        _one_tree(version_id, nodes, catalog.elements, log)


def check_numbers(catalog: Catalog, log: IssueLog) -> None:
    """B02: печатный путь уникален среди детей одного родителя.

    Совпадение не перезаписывает узел. 14 и 14_1 различны.
    Одинаковый номер под разными родителями допустим.
    """
    groups: dict[tuple[str | None, tuple[str, ...]], list[str]] = defaultdict(
        list
    )
    for element in catalog.elements.values():
        key = _printed_key(element)
        if key is None:
            continue
        group = (element.parent_id, key)
        groups[group].append(element.element_id)
    for (_parent, key), identifiers in groups.items():
        if len(identifiers) < 2:
            continue
        log.add(
            "B02",
            "error",
            "совпадение печатного пути у детей одного родителя, "
            "записи не перезаписываются: " + "/".join(key),
            identifiers[1],
            "/number",
        )


def check_coverage(
    catalog: Catalog,
    context: ValidationContext,
    log: IssueLog,
) -> None:
    """B03: один канонический срез и служебные строки вне текста."""
    spans = {
        (item.artifact_id, item.start, item.end)
        for item in context.service_spans
    }
    ranges: list[tuple[str, str, int, int]] = []
    for element in catalog.elements.values():
        for location_id in element.source_locations:
            location = catalog.locations.get(location_id)
            if location is None:
                continue
            selector = location.selector
            if not isinstance(selector, TextSelector):
                continue
            ranges.append(
                (
                    element.element_id,
                    location.artifact_id,
                    selector.start,
                    selector.end,
                )
            )
            for artifact_id, start, end in spans:
                if artifact_id != location.artifact_id:
                    continue
                if selector.start < end and start < selector.end:
                    log.add(
                        "B03",
                        "error",
                        "служебная строка вошла в текст элемента",
                        element.element_id,
                        "/text",
                        [location_id],
                    )
    _overlaps(ranges, catalog, log)
    _order(catalog, log)


def check_headings(catalog: Catalog, log: IssueLog) -> None:
    """B04: abstract и история раздельно, указатель хранит номер."""
    for element in catalog.elements.values():
        mixed = (
            element.element_type == "abstract"
            and element.original_type == "amendment_history"
        ) or (
            element.element_type == "amendment_history"
            and element.original_type == "abstract"
        )
        if mixed:
            log.add(
                "B04",
                "error",
                "abstract и amendment_history распознаны раздельно",
                element.element_id,
                "/element_type",
            )
        if element.element_type != "index_entry":
            continue
        if element.number is None or element.text is None:
            log.add(
                "B04",
                "error",
                "указатель хранит оригинальные номер и текст",
                element.element_id,
            )


def check_annotations(catalog: Catalog, log: IssueLog) -> None:
    """D01: цель аннотации существует в той же редакции."""
    for annotation in catalog.annotations.values():
        if annotation.resolution_status != "resolved":
            continue
        target_id = annotation.target_entity_id
        if target_id is None:
            continue
        kind = annotation.target_entity_type
        if kind in {"element", "paragraph"}:
            element = catalog.elements.get(target_id)
            if element is None or element.version_id != annotation.version_id:
                log.add(
                    "D01",
                    "error",
                    "цель аннотации не из этой редакции",
                    annotation.annotation_id,
                    "/target_entity_id",
                )
            continue
        if kind == "version":
            if target_id != annotation.version_id:
                log.add(
                    "D01",
                    "error",
                    "цель аннотации не из этой редакции",
                    annotation.annotation_id,
                    "/target_entity_id",
                )
            continue
        log.add(
            "D01",
            "error",
            "цель аннотации не найдена в редакции",
            annotation.annotation_id,
            "/target_entity_id",
        )


def check_references_resolution(catalog: Catalog, log: IssueLog) -> None:
    """D02: подтверждённая цель однозначна.

    unresolved и ambiguous сохраняют исходный текст без цели.
    """
    for reference in catalog.references.values():
        if reference.resolution_status != "resolved":
            continue
        if reference.target_number is None:
            continue
        matches = [
            element.element_id
            for element in catalog.elements.values()
            if element.version_id == reference.version_id
            and element.number == reference.target_number
        ]
        if len(matches) == 1:
            continue
        log.add(
            "D02",
            "error",
            "подтверждённая цель неоднозначна или отсутствует",
            reference.reference_id,
            "/target_entity_id",
        )


def check_amendment_targets(catalog: Catalog, log: IssueLog) -> None:
    """D03: редакция цели того же документа.

    Неизвестный amending_document_id допустим.
    """
    for amendment in catalog.amendments.values():
        version_id = amendment.target_version_id
        if version_id is None:
            continue
        version = catalog.versions.get(version_id)
        if version is None:
            log.add(
                "D03",
                "error",
                "целевая редакция не найдена",
                amendment.amendment_id,
                "/target_version_id",
            )
            continue
        if version.document_id != amendment.target_document_id:
            log.add(
                "D03",
                "error",
                "целевая редакция другого документа",
                amendment.amendment_id,
                "/target_version_id",
            )
        for element_id in amendment.affected_element_ids:
            element = catalog.elements.get(element_id)
            if element is None:
                continue
            owner = catalog.versions.get(element.version_id)
            if owner is None:
                continue
            if owner.document_id != amendment.target_document_id:
                log.add(
                    "D03",
                    "error",
                    "затронутый элемент другого документа",
                    amendment.amendment_id,
                    "/affected_element_ids",
                )


def check_amendment_dates(catalog: Catalog, log: IssueLog) -> None:
    """D04: даты операций не подменяются датой записи."""
    for amendment in catalog.amendments.values():
        for operation in amendment.operations:
            if not _copied_fallback(operation, amendment):
                continue
            log.add(
                "D04",
                "error",
                "неподтверждённый fallback общей даты операции",
                amendment.amendment_id,
                "/operations",
            )


def operation_effective_date(
    operation: AmendmentOperation,
    amendment: DocumentAmendment,
) -> PartialDate | None:
    """Дата операции. Дата записи сюда не подставляется."""
    del amendment
    return operation.effective_date


def _one_tree(
    version_id: str,
    nodes: list[StructuralElement],
    by_id: dict[str, StructuralElement],
    log: IssueLog,
) -> None:
    roots = [
        node
        for node in nodes
        if node.parent_id is None or node.element_type == "document_root"
    ]
    if len(roots) != 1:
        log.add(
            "B01",
            "error",
            "у редакции ожидается один корень",
            version_id,
        )
    for node in nodes:
        if node.parent_id is None:
            continue
        parent = by_id.get(node.parent_id)
        if parent is None:
            log.add(
                "B01",
                "error",
                "родитель отсутствует в этом дереве",
                node.element_id,
                "/parent_id",
            )
            continue
        if parent.version_id != node.version_id:
            log.add(
                "B01",
                "error",
                "родитель из другой редакции",
                node.element_id,
                "/parent_id",
            )
        seen: set[str] = set()
        current: StructuralElement | None = node
        while current is not None and current.parent_id is not None:
            if current.element_id in seen:
                log.add(
                    "B01",
                    "error",
                    "цикл в дереве",
                    node.element_id,
                    "/parent_id",
                )
                break
            seen.add(current.element_id)
            current = by_id.get(current.parent_id)
    if len(roots) != 1:
        return
    children: dict[str, list[str]] = defaultdict(list)
    for node in nodes:
        if node.parent_id is not None:
            children[node.parent_id].append(node.element_id)
    reached: set[str] = set()
    stack = [roots[0].element_id]
    while stack:
        current_id = stack.pop()
        if current_id in reached:
            continue
        reached.add(current_id)
        stack.extend(children.get(current_id, []))
    for node in nodes:
        if node.element_id in reached:
            continue
        log.add(
            "B01",
            "error",
            "узел не связан с корнем",
            node.element_id,
        )


def _printed_key(element: StructuralElement) -> tuple[str, ...] | None:
    if element.number is None:
        return None
    if element.element_type == "index_entry":
        language = element.language or ""
        return (element.element_type, element.number, language)
    return (element.element_type, element.number)


def _overlaps(
    ranges: list[tuple[str, str, int, int]],
    catalog: Catalog,
    log: IssueLog,
) -> None:
    by_artifact: dict[str, list[tuple[str, int, int]]] = defaultdict(list)
    for element_id, artifact_id, start, end in ranges:
        by_artifact[artifact_id].append((element_id, start, end))
    parents = {
        element.element_id: element.parent_id
        for element in catalog.elements.values()
    }
    for items in by_artifact.values():
        for index, left in enumerate(items):
            for right in items[index + 1 :]:
                if left[2] <= right[1] or right[2] <= left[1]:
                    continue
                related = (
                    parents.get(left[0]) == right[0]
                    or parents.get(right[0]) == left[0]
                )
                if not related:
                    continue
                log.add(
                    "B03",
                    "error",
                    ("один фрагмент лежит и у родителя, и у потомка"),
                    left[0],
                    "/source_locations",
                )


def _order(catalog: Catalog, log: IssueLog) -> None:
    siblings: dict[str | None, list[StructuralElement]] = defaultdict(list)
    for element in catalog.elements.values():
        siblings[element.parent_id].append(element)
    for group in siblings.values():
        placed: list[tuple[int, int, str]] = []
        for element in group:
            start = _single_start(element, catalog)
            if start is None:
                continue
            placed.append((element.order_index, start, element.element_id))
        if len(placed) < 2:
            continue
        by_order = [item[1] for item in sorted(placed)]
        if by_order != sorted(by_order):
            log.add(
                "B03",
                "error",
                "порядок элементов не следует порядку текста",
                placed[0][2],
            )


def _single_start(
    element: StructuralElement,
    catalog: Catalog,
) -> int | None:
    starts: list[int] = []
    for location_id in element.source_locations:
        location = catalog.locations.get(location_id)
        if location is None:
            continue
        if isinstance(location.selector, TextSelector):
            starts.append(location.selector.start)
    if len(starts) != 1:
        return None
    return starts[0]


def _copied_fallback(
    operation: AmendmentOperation,
    amendment: DocumentAmendment,
) -> bool:
    if not _is_special(operation):
        return False
    if operation.effective_date is None or amendment.effective_date is None:
        return False
    return same_partial(operation.effective_date, amendment.effective_date)


def _is_special(operation: AmendmentOperation) -> bool:
    if operation.operation_type in _SPECIAL_OPERATIONS:
        return True
    return (
        operation.applicability_date is not None
        or operation.applicability_conditions is not None
        or operation.effective_date_conditions is not None
    )
