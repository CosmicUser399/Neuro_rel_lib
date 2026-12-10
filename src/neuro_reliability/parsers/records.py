"""Сборка дерева, аннотаций и ссылок в записи UNDM."""

from __future__ import annotations

from dataclasses import dataclass
from dataclasses import field

from neuro_reliability.models.block_a import SourceLocation
from neuro_reliability.models.block_b import StructuralElement
from neuro_reliability.models.block_d import Annotation
from neuro_reliability.models.block_d import DocumentAmendment
from neuro_reliability.models.block_d import DocumentReference
from neuro_reliability.parsers.annotations import NoteDraft
from neuro_reliability.parsers.annotations import ReferenceDraft
from neuro_reliability.parsers.annotations import collect_annotations
from neuro_reliability.parsers.core import ParseResult
from neuro_reliability.parsers.core import TreeNode
from neuro_reliability.parsers.core import coalesce
from neuro_reliability.parsers.core import node_text

_AMENDMENT_TYPES = frozenset(
    {
        "addition",
        "modification",
        "replacement",
        "deletion",
        "repeal",
        "correction",
        "renumbering",
        "applicability_change",
        "effective_date_change",
        "mixed",
        "unknown",
    }
)


@dataclass
class BuiltStructure:
    """Записи одной редакции после разбора primary."""

    elements: list[StructuralElement] = field(default_factory=list)
    locations: list[SourceLocation] = field(default_factory=list)
    annotations: list[Annotation] = field(default_factory=list)
    references: list[DocumentReference] = field(default_factory=list)
    amendments: list[DocumentAmendment] = field(default_factory=list)


@dataclass
class _Ids:
    element: int = 0
    location: int = 0
    annotation: int = 0
    reference: int = 0
    amendment: int = 0
    operation: int = 0

    def take(self, kind: str) -> str:
        prefixes = {
            "element": "E",
            "location": "S",
            "annotation": "AN",
            "reference": "RF",
            "amendment": "AM",
            "operation": "OP",
        }
        current = getattr(self, kind) + 1
        setattr(self, kind, current)
        return f"{prefixes[kind]}{current:04d}"


def build_structure(
    result: ParseResult,
    source: str,
    *,
    version_id: str,
    parsing_run_id: str,
    artifact_id: str,
    document_id: str,
    language: str | None = None,
) -> BuiltStructure:
    """Превратить дерево разбора в записи снимка."""
    built = BuiltStructure()
    ids = _Ids()
    owners: dict[int, str] = {}
    locators: dict[int, list[str]] = {}
    _elements(
        result.root,
        source,
        built,
        ids,
        owners,
        locators,
        version_id=version_id,
        parsing_run_id=parsing_run_id,
        artifact_id=artifact_id,
        parent_id=None,
        path=[],
        level=0,
        order_index=0,
        language=language,
    )
    notes, references = collect_annotations(result.root, source)
    _bind(
        built,
        notes,
        references,
        ids,
        owners,
        locators,
        version_id=version_id,
        document_id=document_id,
    )
    return built


def _elements(
    node: TreeNode,
    source: str,
    built: BuiltStructure,
    ids: _Ids,
    owners: dict[int, str],
    locators: dict[int, list[str]],
    *,
    version_id: str,
    parsing_run_id: str,
    artifact_id: str,
    parent_id: str | None,
    path: list[str],
    level: int,
    order_index: int,
    language: str | None,
) -> None:
    element_id = ids.take("element")
    owners[id(node)] = element_id
    here = [*path, element_id]
    segments, places = _segments(
        node,
        source,
        built,
        ids,
        artifact_id,
    )
    locators[id(node)] = places
    payload: dict[str, object] = {
        "element_id": element_id,
        "version_id": version_id,
        "parsing_run_id": parsing_run_id,
        "element_type": node.element_type,
        "level": level,
        "order_index": order_index,
        "hierarchy_path": here,
        "content_role": node.content_role,
        "source_locations": places,
        "segments": segments,
        "annotation_ids": [],
        "validation_status": node.validation_status,
    }
    if parent_id is not None:
        payload["parent_id"] = parent_id
    if node.number is not None:
        payload["number"] = node.number
    if node.title is not None:
        payload["title"] = node.title
    if node.original_type is not None:
        payload["original_type"] = node.original_type
    if segments:
        payload["text"] = node_text(node, source)
    if parent_id is None and language is not None:
        payload["language"] = language
    built.elements.append(StructuralElement.model_validate(payload))
    for index, child in enumerate(node.children):
        _elements(
            child,
            source,
            built,
            ids,
            owners,
            locators,
            version_id=version_id,
            parsing_run_id=parsing_run_id,
            artifact_id=artifact_id,
            parent_id=element_id,
            path=here,
            level=level + 1,
            order_index=index,
            language=None,
        )


def _segments(
    node: TreeNode,
    source: str,
    built: BuiltStructure,
    ids: _Ids,
    artifact_id: str,
) -> tuple[list[dict[str, object]], list[str]]:
    segments: list[dict[str, object]] = []
    places: list[str] = []
    spans = coalesce(node.spans)
    for start, end in spans:
        snippet = source[start:end]
        if snippet == "":
            continue
        location_id = ids.take("location")
        built.locations.append(
            SourceLocation.model_validate(
                {
                    "location_id": location_id,
                    "artifact_id": artifact_id,
                    "selector": {
                        "kind": "text",
                        "start": start,
                        "end": end,
                    },
                }
            )
        )
        segments.append(
            {
                "order_index": len(segments),
                "text": snippet,
                "source_location_id": location_id,
            }
        )
        places.append(location_id)
    if len(segments) > 1:
        for index in range(len(segments) - 1):
            segments[index]["joiner_after"] = "\n"
    return segments, places


def _bind(
    built: BuiltStructure,
    notes: list[NoteDraft],
    references: list[ReferenceDraft],
    ids: _Ids,
    owners: dict[int, str],
    locators: dict[int, list[str]],
    *,
    version_id: str,
    document_id: str,
) -> None:
    by_element = {item.element_id: item for item in built.elements}
    linked: dict[str, list[str]] = {}
    ref_ids: dict[int, str] = {}
    for draft in references:
        ref_id = _reference(
            draft,
            built,
            ids,
            owners,
            locators,
            version_id=version_id,
        )
        if ref_id is not None:
            ref_ids[id(draft)] = ref_id
    for note in notes:
        _annotation(
            note,
            built,
            ids,
            owners,
            locators,
            ref_ids,
            linked,
            by_element,
            version_id=version_id,
            document_id=document_id,
        )
    patched: list[StructuralElement] = []
    for element in built.elements:
        extra = linked.get(element.element_id, [])
        if not extra:
            patched.append(element)
            continue
        payload = element.model_dump(mode="json")
        payload["annotation_ids"] = extra
        patched.append(StructuralElement.model_validate(payload))
    built.elements = patched


def _reference(
    draft: ReferenceDraft,
    built: BuiltStructure,
    ids: _Ids,
    owners: dict[int, str],
    locators: dict[int, list[str]],
    *,
    version_id: str,
) -> str | None:
    places = locators.get(id(draft.owner), [])
    owner_id = owners.get(id(draft.owner))
    if not places or owner_id is None:
        return None
    ref_id = ids.take("reference")
    payload: dict[str, object] = {
        "reference_id": ref_id,
        "version_id": version_id,
        "source_entity_id": owner_id,
        "source_entity_type": "element",
        "reference_type": (
            "internal_reference"
            if draft.target_number is not None
            else "related_to"
        ),
        "original_reference_text": draft.text,
        "resolution_status": draft.resolution,
        "source_locations": [places[0]],
    }
    if draft.resolution == "resolved" and draft.target is not None:
        target_id = owners.get(id(draft.target))
        if target_id is None:
            payload["resolution_status"] = "unresolved"
            payload["target_designation"] = draft.text
        else:
            payload["target_entity_type"] = "element"
            payload["target_entity_id"] = target_id
            if draft.target_number is not None:
                payload["target_number"] = draft.target_number
    else:
        if draft.target_number is not None:
            payload["target_number"] = draft.target_number
        if draft.locator is not None:
            payload["target_designation"] = draft.locator
    built.references.append(DocumentReference.model_validate(payload))
    return ref_id


def _annotation(
    note: NoteDraft,
    built: BuiltStructure,
    ids: _Ids,
    owners: dict[int, str],
    locators: dict[int, list[str]],
    ref_ids: dict[int, str],
    linked: dict[str, list[str]],
    by_element: dict[str, StructuralElement],
    *,
    version_id: str,
    document_id: str,
) -> None:
    del by_element
    places = locators.get(id(note.owner), [])
    owner_id = owners.get(id(note.owner))
    if not places or owner_id is None:
        return
    annotation_id = ids.take("annotation")
    target_id = None
    if note.resolution == "resolved" and note.target is not None:
        target_id = owners.get(id(note.target))
    resolution = note.resolution
    if resolution == "resolved" and target_id is None:
        resolution = "unresolved"
    payload: dict[str, object] = {
        "annotation_id": annotation_id,
        "version_id": version_id,
        "target_entity_type": _target_kind(note),
        "resolution_status": resolution,
        "annotation_type": note.annotation_type,
        "original_text": note.original_text,
        "annotation_origin": note.origin,
        "source_locations": [places[0]],
        "order_index": ids.annotation - 1,
        "validation_status": "needs_review",
    }
    if resolution == "resolved" and target_id is not None:
        payload["target_entity_id"] = target_id
    elif note.locator is not None:
        payload["target_locator"] = note.locator
    if note.effective_date is not None:
        payload["effective_date"] = note.effective_date.model_dump(
            mode="json"
        )
    if note.applicability_date is not None:
        payload["applicability_date"] = (
            note.applicability_date.model_dump(mode="json")
        )
    if note.applicability_conditions is not None:
        payload["applicability_conditions"] = note.applicability_conditions
    related = [
        ref_ids[id(item)]
        for item in note.references
        if id(item) in ref_ids
    ]
    if related:
        payload["related_reference_ids"] = related
    built.annotations.append(Annotation.model_validate(payload))
    anchor = target_id if target_id is not None else owner_id
    linked.setdefault(anchor, [])
    if annotation_id not in linked[anchor]:
        linked[anchor].append(annotation_id)
    if note.make_amendment:
        _amendment(
            note,
            built,
            ids,
            owners,
            places,
            annotation_id,
            version_id=version_id,
            document_id=document_id,
        )


def _amendment(
    note: NoteDraft,
    built: BuiltStructure,
    ids: _Ids,
    owners: dict[int, str],
    places: list[str],
    annotation_id: str,
    *,
    version_id: str,
    document_id: str,
) -> None:
    operations = []
    for index, operation in enumerate(note.operations):
        item: dict[str, object] = {
            "operation_id": ids.take("operation"),
            "order_index": index,
            "operation_type": operation.operation_type,
            "target_entity_type": "element",
            "original_text": operation.original_text,
            "source_locations": [places[0]],
            "resolution_status": "unresolved",
            "validation_status": "needs_review",
        }
        if operation.effective_date is not None:
            item["effective_date"] = operation.effective_date.model_dump(
                mode="json"
            )
        if operation.applicability_date is not None:
            item["applicability_date"] = (
                operation.applicability_date.model_dump(mode="json")
            )
        if operation.applicability_conditions is not None:
            item["applicability_conditions"] = (
                operation.applicability_conditions
            )
        if note.locator is not None:
            item["target_locator"] = note.locator
        operations.append(item)
    kind = "unknown"
    if len(operations) >= 2:
        kind = "mixed"
    elif operations:
        kind = str(operations[0]["operation_type"])
    if kind not in _AMENDMENT_TYPES:
        kind = "unknown"
    payload: dict[str, object] = {
        "amendment_id": ids.take("amendment"),
        "target_document_id": document_id,
        "target_version_id": version_id,
        "amendment_type": kind,
        "original_text": note.original_text,
        "source_locations": [places[0]],
        "validation_status": "needs_review",
        "annotation_ids": [annotation_id],
        "operations": operations,
    }
    if note.designation is not None:
        payload["amending_document_designation"] = note.designation
    if note.amending_date is not None:
        payload["amending_document_date"] = note.amending_date.model_dump(
            mode="json"
        )
    if note.history_owner is not None:
        history_id = owners.get(id(note.history_owner))
        if history_id is not None:
            payload["history_entry_ids"] = [history_id]
    built.amendments.append(DocumentAmendment.model_validate(payload))


def _target_kind(note: NoteDraft) -> str:
    target = note.target
    if target is not None and target.element_type == "paragraph":
        return "paragraph"
    if target is not None:
        return "element"
    return "element"
