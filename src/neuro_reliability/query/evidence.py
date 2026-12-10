"""Evidence из текста элемента и проверка цепочки цитаты.

Цитата берётся из StructuralElement.text, не из чанка.
Невалидная цитата не показывается.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass

from neuro_reliability.models.block_a import ExtractionRun
from neuro_reliability.models.block_a import SourceArtifact
from neuro_reliability.models.block_a import SourceLocation
from neuro_reliability.models.block_a import VersionArtifact
from neuro_reliability.models.block_b import StructuralElement
from neuro_reliability.models.block_b import TextSegment
from neuro_reliability.query.contracts import Citation
from neuro_reliability.query.contracts import Evidence
from neuro_reliability.query.contracts import EvidenceRole
from neuro_reliability.query.contracts import QuoteSpan
from neuro_reliability.query.contracts import VersionScope

_EXPLANATORY = frozenset(
    {"note", "editorial_note", "commentary", "example"}
)


@dataclass(frozen=True, slots=True)
class ChainVerdict:
    """Итог проверки одной цитаты."""

    valid: bool
    show_quote: bool
    reason: str | None
    locator_label: str


def evidence_from_element(
    element: StructuralElement,
    *,
    evidence_id: str,
    subquery_id: str,
    document_id: str,
    snapshot_id: str,
    language: str,
) -> Evidence | None:
    """Доказательство на весь текст элемента."""
    if not element.text or not element.segments:
        return None
    spans = [
        QuoteSpan(
            segment_index=segment.order_index,
            start=0,
            end=len(segment.text),
        )
        for segment in element.segments
    ]
    return Evidence(
        evidence_id=evidence_id,
        subquery_id=subquery_id,
        document_id=document_id,
        version_id=element.version_id,
        snapshot_id=snapshot_id,
        language=language,
        element_id=element.element_id,
        source_locations=list(element.source_locations),
        quote=element.text,
        spans=spans,
        role=_role(element),
    )


def verify_citation_chain(
    *,
    citation: Citation,
    evidence_by_id: Mapping[str, Evidence],
    elements: Mapping[str, StructuralElement],
    locations: Mapping[str, SourceLocation],
    artifacts: Mapping[str, SourceArtifact],
    artifact_bytes: Mapping[str, bytes],
    version_links: Sequence[VersionArtifact],
    version_scope: VersionScope,
    corpus_snapshot_ids: set[str],
    show_fragment: bool,
    confirmed_pages: Mapping[int, str] | None = None,
    extraction_runs: Mapping[str, ExtractionRun] | None = None,
) -> ChainVerdict:
    """Проверить Citation → Evidence → SourceLocation → артефакт."""
    evidence = evidence_by_id.get(citation.evidence_id)
    if evidence is None:
        return ChainVerdict(False, False, "чужое Evidence", "")
    element = elements.get(evidence.element_id)
    if element is None:
        return ChainVerdict(False, False, "элемент не найден", "")
    reason = _structural_reason(
        evidence,
        element,
        version_scope,
        corpus_snapshot_ids,
    )
    if reason is not None:
        return ChainVerdict(False, False, reason, "")
    label = locator_label(
        evidence,
        element,
        locations,
        artifacts,
        extraction_runs or {},
        confirmed_pages,
    )
    reason = _byte_reason(
        evidence,
        element,
        locations,
        artifacts,
        artifact_bytes,
        version_links,
        confirmed_pages,
    )
    if reason is not None:
        return ChainVerdict(False, False, reason, label)
    return ChainVerdict(True, show_fragment, None, label)


def locator_label(
    evidence: Evidence,
    element: StructuralElement,
    locations: Mapping[str, SourceLocation],
    artifacts: Mapping[str, SourceArtifact],
    extraction_runs: Mapping[str, ExtractionRun],
    confirmed_pages: Mapping[int, str] | None,
) -> str:
    """Подпись локатора: страница PDF или производный текст."""
    labels: list[str] = []
    for location_id in evidence.source_locations:
        location = locations.get(location_id)
        artifact = None
        if location is not None:
            artifact = artifacts.get(location.artifact_id)
        if location is None or artifact is None:
            continue
        labels.append(
            _one_label(
                location,
                artifact,
                element,
                extraction_runs,
                confirmed_pages,
            )
        )
    if not labels:
        return "производный текст, страница первоисточника не подтверждена"
    return "; ".join(labels)


def printed_path(
    element: StructuralElement,
    elements: Mapping[str, StructuralElement],
) -> str:
    """Печатный путь узла без корня документа."""
    parts: list[str] = []
    for element_id in element.hierarchy_path:
        node = elements.get(element_id)
        if node is None or node.element_type == "document_root":
            continue
        parts.append(_node_label(node))
    return ", ".join(part for part in parts if part)


def visible_quote(evidence: Evidence, show_fragment: bool) -> str | None:
    """Фрагмент для экрана. Без права показа его нет."""
    if not show_fragment:
        return None
    return evidence.quote


def _structural_reason(
    evidence: Evidence,
    element: StructuralElement,
    scope: VersionScope,
    snapshots: set[str],
) -> str | None:
    if evidence.snapshot_id not in snapshots:
        return "снимок вне корпуса"
    allowed = {
        (member.document_id, member.version_id)
        for group in scope.groups
        for member in group.members
    }
    if (evidence.document_id, evidence.version_id) not in allowed:
        return "редакция вне VersionScope"
    if evidence.version_id != element.version_id:
        return "редакция вне VersionScope"
    if evidence.quote not in (element.text or ""):
        return "цитата вне текста"
    if not _spans_match(element, evidence.quote, evidence.spans):
        return "срез не совпал с quote"
    for location_id in evidence.source_locations:
        if location_id not in element.source_locations:
            return "локатор вне элемента"
    return None


def _spans_match(
    element: StructuralElement,
    quote: str,
    spans: Sequence[QuoteSpan],
) -> bool:
    parts: list[str] = []
    segments = list(element.segments)
    for index, span in enumerate(spans):
        if span.segment_index >= len(segments):
            return False
        segment = segments[span.segment_index]
        if span.end > len(segment.text):
            return False
        parts.append(segment.text[span.start : span.end])
        if index + 1 >= len(spans):
            continue
        nxt = spans[index + 1]
        if (
            span.end == len(segment.text)
            and nxt.segment_index == span.segment_index + 1
            and nxt.start == 0
            and segment.joiner_after is not None
        ):
            parts.append(segment.joiner_after)
    return "".join(parts) == quote


def _byte_reason(
    evidence: Evidence,
    element: StructuralElement,
    locations: Mapping[str, SourceLocation],
    artifacts: Mapping[str, SourceArtifact],
    artifact_bytes: Mapping[str, bytes],
    version_links: Sequence[VersionArtifact],
    confirmed_pages: Mapping[int, str] | None,
) -> str | None:
    primary_run = _primary_run(element, locations, artifacts)
    for location_id in evidence.source_locations:
        location = locations.get(location_id)
        if location is None:
            return "локатор вне элемента"
        artifact = artifacts.get(location.artifact_id)
        if artifact is None:
            return "срез байтов не совпал"
        reason = _slice_reason(
            location,
            artifact,
            artifact_bytes,
            element,
            evidence.quote,
        )
        if reason is not None:
            return reason
        reason = _upstream_reason(
            location,
            evidence,
            locations,
            artifacts,
            version_links,
            confirmed_pages,
            primary_run,
        )
        if reason is not None:
            return reason
    return None


def _slice_reason(
    location: SourceLocation,
    artifact: SourceArtifact,
    artifact_bytes: Mapping[str, bytes],
    element: StructuralElement,
    quote: str,
) -> str | None:
    raw = artifact_bytes.get(artifact.artifact_id)
    if raw is None:
        return "срез байтов не совпал"
    digest = hashlib.sha256(raw).hexdigest()
    if digest != artifact.sha256 or len(raw) != artifact.byte_size:
        return "хеш артефакта не совпал"
    encoding = artifact.encoding or "utf-8"
    decoded = raw.decode(encoding)
    selector = location.selector
    if selector.kind == "text":
        fragment = decoded[selector.start : selector.end]
        segment = _segment(element, location.location_id)
        expected = segment.text if segment is not None else quote
        if fragment != expected:
            return "срез байтов не совпал"
        return None
    if selector.kind == "whole" and quote not in decoded:
        return "срез байтов не совпал"
    return None


def _upstream_reason(
    location: SourceLocation,
    evidence: Evidence,
    locations: Mapping[str, SourceLocation],
    artifacts: Mapping[str, SourceArtifact],
    version_links: Sequence[VersionArtifact],
    confirmed_pages: Mapping[int, str] | None,
    primary_run: str | None,
) -> str | None:
    stack = list(location.upstream_location_ids)
    seen: set[str] = set()
    while stack:
        current_id = stack.pop()
        if current_id in seen:
            return "upstream вне редакции"
        seen.add(current_id)
        current = locations.get(current_id)
        if current is None:
            return "upstream вне редакции"
        artifact = artifacts.get(current.artifact_id)
        if artifact is None:
            return "upstream вне редакции"
        if artifact.kind == "original" and not _linked(
            artifact.artifact_id,
            evidence.version_id,
            version_links,
        ):
            return "upstream вне редакции"
        run_id = artifact.extraction_run_id
        if (
            run_id is not None
            and primary_run is not None
            and run_id != primary_run
        ):
            return "upstream вне редакции"
        selector = current.selector
        if selector.kind == "pdf" and confirmed_pages is not None:
            page = confirmed_pages.get(selector.page_index)
            if page is None or evidence.quote not in page:
                return "страница не подтверждена"
        stack.extend(current.upstream_location_ids)
    return None


def _one_label(
    location: SourceLocation,
    artifact: SourceArtifact,
    element: StructuralElement,
    extraction_runs: Mapping[str, ExtractionRun],
    confirmed_pages: Mapping[int, str] | None,
) -> str:
    selector = location.selector
    if selector.kind == "pdf" and confirmed_pages is not None:
        page = confirmed_pages.get(selector.page_index)
        if page is not None:
            number = selector.page_index + 1
            return f"PDF, страница {number}"
    span = "файл целиком"
    if selector.kind == "text":
        span = f"символы [{selector.start},{selector.end})"
    name = artifact.storage_key.rsplit("/", 1)[-1]
    tool = "ExtractionRun"
    run_id = artifact.extraction_run_id
    if run_id is not None and run_id in extraction_runs:
        tool = extraction_runs[run_id].extractor
    del element
    return (
        f"Производный текст (MD/TXT, конвертер {tool}), "
        f"{span}, {name}, "
        "страница первоисточника не подтверждена"
    )


def _role(element: StructuralElement) -> EvidenceRole:
    if element.element_type == "definition":
        return "definition"
    if element.element_type in _EXPLANATORY:
        return "explanatory_material"
    return "primary_requirement"


def _segment(
    element: StructuralElement,
    location_id: str,
) -> TextSegment | None:
    for segment in element.segments:
        if segment.source_location_id == location_id:
            return segment
    return None


def _linked(
    artifact_id: str,
    version_id: str,
    links: Sequence[VersionArtifact],
) -> bool:
    return any(
        item.artifact_id == artifact_id and item.version_id == version_id
        for item in links
    )


def _primary_run(
    element: StructuralElement,
    locations: Mapping[str, SourceLocation],
    artifacts: Mapping[str, SourceArtifact],
) -> str | None:
    for location_id in element.source_locations:
        location = locations.get(location_id)
        if location is None:
            continue
        artifact = artifacts.get(location.artifact_id)
        if artifact is not None and artifact.extraction_run_id:
            return artifact.extraction_run_id
    return None


def _node_label(element: StructuralElement) -> str:
    names = {
        "article": "статья",
        "clause": "пункт",
        "subclause": "подпункт",
        "appendix": "приложение",
        "annex": "приложение",
        "chapter": "глава",
        "section": "раздел",
        "subsection": "подраздел",
        "paragraph": "абзац",
    }
    label = names.get(element.element_type, element.element_type)
    if element.number is not None:
        return f"{label} {element.number}"
    if element.title is not None:
        return element.title
    return label
