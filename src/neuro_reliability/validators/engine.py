"""Порядок проверки пакета: форма уже в моделях.

Дальше ключи и ссылки, файлы и координаты, полевые
доказательства, дерево и связи B/D, затем допуск.
"""

from __future__ import annotations

from collections.abc import Mapping
from collections.abc import Sequence

from neuro_reliability.models.base import UndmModel
from neuro_reliability.models.block_e import ValidationReport
from neuro_reliability.models.snapshot import SnapshotManifest
from neuro_reliability.validators.catalog import build_catalog
from neuro_reliability.validators.context import ValidationContext
from neuro_reliability.validators.issues import IssueLog
from neuro_reliability.validators.issues import build_report
from neuro_reliability.validators.metrics import compute_metrics
from neuro_reliability.validators.rules_a import check_admission
from neuro_reliability.validators.rules_a import check_chronology
from neuro_reliability.validators.rules_a import check_evidence
from neuro_reliability.validators.rules_a import check_files
from neuro_reliability.validators.rules_a import check_references
from neuro_reliability.validators.rules_a import check_status
from neuro_reliability.validators.rules_a import check_traces
from neuro_reliability.validators.rules_bd import check_amendment_dates
from neuro_reliability.validators.rules_bd import check_amendment_targets
from neuro_reliability.validators.rules_bd import check_annotations
from neuro_reliability.validators.rules_bd import check_coverage
from neuro_reliability.validators.rules_bd import check_headings
from neuro_reliability.validators.rules_bd import check_numbers
from neuro_reliability.validators.rules_bd import check_references_resolution
from neuro_reliability.validators.rules_bd import check_tree
from neuro_reliability.validators.structure import compare_structure
from neuro_reliability.validators.tables import compare_table_numbers


def validate_records(
    collections: Mapping[str, Sequence[UndmModel]],
    *,
    report_id: str,
    parsing_run_id: str,
    completed_at: str,
    context: ValidationContext | None = None,
    manifest: SnapshotManifest | None = None,
) -> ValidationReport:
    """Проверить пакет и собрать ValidationReport.

    Ошибки не удаляют записи: совпавший печатный путь
    остаётся в пакете и помечается B02.
    """
    facts = context if context is not None else ValidationContext()
    log = IssueLog()
    catalog = build_catalog(dict(collections), log)
    check_references(catalog, manifest, log)
    check_files(catalog, facts, log)
    check_evidence(catalog, log)
    check_chronology(catalog, log)
    check_status(catalog, log)
    check_traces(catalog, facts, log)
    check_tree(catalog, log)
    check_numbers(catalog, log)
    check_coverage(catalog, facts, log)
    check_headings(catalog, log)
    check_annotations(catalog, log)
    check_references_resolution(catalog, log)
    check_amendment_targets(catalog, log)
    check_amendment_dates(catalog, log)
    if facts.structure is not None:
        log.items.extend(
            compare_structure(
                list(catalog.elements.values()),
                facts.structure,
            )
        )
    for pair in facts.table_checks:
        log.items.extend(
            compare_table_numbers(pair.primary_text, pair.cross_text)
        )
    check_admission(catalog, facts, log)
    return build_report(
        report_id=report_id,
        parsing_run_id=parsing_run_id,
        completed_at=completed_at,
        items=log.items,
        metrics=compute_metrics(catalog, facts, log),
    )
