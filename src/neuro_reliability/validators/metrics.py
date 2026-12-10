"""Метрики разбора из отчёта качества.

reference_integrity — доля unresolved среди аннотаций
и ссылок. Остальные метрики тем выше, чем полнее
результат. Object Coverage относится к v7 и не
считается.
"""

from __future__ import annotations

from neuro_reliability.validators.catalog import Catalog
from neuro_reliability.validators.context import ValidationContext
from neuro_reliability.validators.issues import METRIC_NAMES
from neuro_reliability.validators.issues import IssueLog
from neuro_reliability.validators.pointers import document_paths
from neuro_reliability.validators.pointers import metadata_paths
from neuro_reliability.validators.pointers import organization_paths
from neuro_reliability.validators.pointers import version_paths
from neuro_reliability.validators.rules_a import _decode
from neuro_reliability.validators.structure import _actual
from neuro_reliability.validators.structure import match_ratio

_COORDINATE_RULES = frozenset({"A12", "A13", "A14"})


def compute_metrics(
    catalog: Catalog,
    context: ValidationContext,
    log: IssueLog,
) -> dict[str, float]:
    """Посчитать девять метрик отчёта."""
    hierarchy, numbering = _tree_accuracy(catalog, context, log)
    values = {
        "text_coverage": _text_coverage(catalog, context),
        "hierarchy_accuracy": hierarchy,
        "numbering_accuracy": numbering,
        "parent_integrity": _parent_integrity(catalog),
        "duplicate_detection": _duplicates(log),
        "reference_integrity": _unresolved_share(catalog),
        "metadata_completeness": _metadata(catalog),
        "source_traceability": _traceability(catalog, log),
        "profile_validation": _profiles(catalog, context),
    }
    return {name: values[name] for name in METRIC_NAMES}


def _has(log: IssueLog, rule_id: str) -> bool:
    return any(item.rule_id == rule_id for item in log.items)


def _text_coverage(catalog: Catalog, context: ValidationContext) -> float:
    ratios: list[float] = []
    for artifact in catalog.artifacts.values():
        raw = context.artifact_bytes.get(artifact.artifact_id)
        if raw is None or artifact.encoding is None:
            continue
        text = _decode(artifact, raw)
        if text is None or text == "":
            continue
        excluded = _excluded(context, artifact.artifact_id, len(text))
        universe = set(range(len(text))) - excluded
        if not universe:
            continue
        covered: set[int] = set()
        for element in catalog.elements.values():
            for location_id in element.source_locations:
                location = catalog.locations.get(location_id)
                if location is None:
                    continue
                if location.artifact_id != artifact.artifact_id:
                    continue
                selector = location.selector
                start = getattr(selector, "start", None)
                end = getattr(selector, "end", None)
                if not isinstance(start, int) or not isinstance(end, int):
                    continue
                covered.update(range(start, end))
        ratios.append(len(covered & universe) / len(universe))
    if not ratios:
        return 1.0
    return sum(ratios) / len(ratios)


def _excluded(
    context: ValidationContext,
    artifact_id: str,
    length: int,
) -> set[int]:
    excluded: set[int] = set()
    for span in context.service_spans:
        if span.artifact_id != artifact_id:
            continue
        start = max(0, span.start)
        end = min(length, span.end)
        excluded.update(range(start, end))
    return excluded


def _tree_accuracy(
    catalog: Catalog,
    context: ValidationContext,
    log: IssueLog,
) -> tuple[float, float]:
    expectation = context.structure
    elements = list(catalog.elements.values())
    if expectation is None:
        hierarchy = 0.0 if _has(log, "B01") else 1.0
        numbering = 0.0 if _has(log, "B02") else 1.0
        return hierarchy, numbering
    groups = (
        ("article", expectation.article_numbers),
        ("appendix", expectation.appendix_numbers),
        ("chapter", expectation.chapter_numbers),
    )
    hierarchy_hit = 0
    hierarchy_total = 0
    numbering_hit = 0
    numbering_total = 0
    for element_type, expected in groups:
        matched, total = match_ratio(expected, _actual(elements, element_type))
        hierarchy_hit += matched
        hierarchy_total += total
        if element_type != "chapter":
            numbering_hit += matched
            numbering_total += total
    if hierarchy_total == 0:
        hierarchy = 1.0
    else:
        hierarchy = hierarchy_hit / hierarchy_total
    if numbering_total == 0:
        numbering = 1.0
    else:
        numbering = numbering_hit / numbering_total
    return hierarchy, numbering


def _parent_integrity(catalog: Catalog) -> float:
    nodes = [
        element
        for element in catalog.elements.values()
        if element.parent_id is not None
    ]
    if not nodes:
        return 1.0
    ok = 0
    for element in nodes:
        parent = catalog.elements.get(element.parent_id or "")
        if parent is None:
            continue
        if parent.version_id == element.version_id:
            ok += 1
    return ok / len(nodes)


def _duplicates(log: IssueLog) -> float:
    if _has(log, "B02") or _has(log, "B03"):
        return 0.0
    return 1.0


def _unresolved_share(catalog: Catalog) -> float:
    total = 0
    unresolved = 0
    for annotation in catalog.annotations.values():
        total += 1
        if annotation.resolution_status != "resolved":
            unresolved += 1
    for reference in catalog.references.values():
        total += 1
        if reference.resolution_status != "resolved":
            unresolved += 1
    if total == 0:
        return 0.0
    return unresolved / total


def _metadata(catalog: Catalog) -> float:
    required = 0
    covered = 0
    pairs: list[tuple[list[str], set[str]]] = []
    for document in catalog.documents.values():
        paths = document_paths(document)
        have = {item.path for item in document.provenance}
        pairs.append((paths, have))
    for version in catalog.versions.values():
        paths = version_paths(version)
        have = {item.path for item in version.provenance}
        pairs.append((paths, have))
    for metadata in catalog.metadata.values():
        paths = metadata_paths(metadata)
        have = {item.path for item in metadata.provenance}
        pairs.append((paths, have))
    for organization in catalog.organizations.values():
        paths = organization_paths(organization)
        have = {item.path for item in organization.provenance}
        pairs.append((paths, have))
    for paths, have in pairs:
        required += len(paths)
        covered += sum(1 for path in paths if path in have)
    if required == 0:
        return 1.0
    return covered / required


def _traceability(catalog: Catalog, log: IssueLog) -> float:
    total = len(catalog.locations)
    if total == 0:
        return 1.0
    failed: set[str] = set()
    for item in log.items:
        if item.rule_id not in _COORDINATE_RULES:
            continue
        failed.update(item.source_locations)
        if item.entity_id is not None:
            failed.add(item.entity_id)
    ok = 0
    for location in catalog.locations.values():
        if location.artifact_id not in catalog.artifacts:
            continue
        if location.location_id in failed:
            continue
        ok += 1
    return ok / total


def _profiles(catalog: Catalog, context: ValidationContext) -> float:
    runs = list(catalog.parsing_runs.values())
    if not runs:
        return 1.0
    if not context.require_snapshots and context.profile_snapshots is None:
        return 1.0
    known = context.profile_snapshots or set()
    ok = 0
    for run in runs:
        record = catalog.profiles.get((run.profile_id, run.profile_version))
        hash_ok = run.profile_sha256 in known
        record_ok = (
            record is None or record.resolved_sha256 == run.profile_sha256
        )
        if hash_ok and record_ok:
            ok += 1
    return ok / len(runs)
