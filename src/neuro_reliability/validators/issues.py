"""Черновики замечаний и сборка ValidationReport."""

from __future__ import annotations

from dataclasses import dataclass
from dataclasses import field

from neuro_reliability.models.block_e import ValidationIssue
from neuro_reliability.models.block_e import ValidationReport

RULESET_VERSION = "design-2"

METRIC_NAMES = (
    "text_coverage",
    "hierarchy_accuracy",
    "numbering_accuracy",
    "parent_integrity",
    "duplicate_detection",
    "reference_integrity",
    "metadata_completeness",
    "source_traceability",
    "profile_validation",
)


@dataclass
class IssueDraft:
    """Замечание до назначения issue_id."""

    rule_id: str
    severity: str
    message: str
    entity_id: str | None = None
    field_path: str | None = None
    source_locations: list[str] = field(default_factory=list)


class IssueLog:
    """Накопитель замечаний одной проверки."""

    def __init__(self) -> None:
        self.items: list[IssueDraft] = []

    def add(
        self,
        rule_id: str,
        severity: str,
        message: str,
        entity_id: str | None = None,
        field_path: str | None = None,
        source_locations: list[str] | None = None,
    ) -> None:
        self.items.append(
            IssueDraft(
                rule_id=rule_id,
                severity=severity,
                message=message,
                entity_id=entity_id,
                field_path=field_path,
                source_locations=list(source_locations or []),
            )
        )


def outcome_for(items: list[IssueDraft]) -> str:
    """pass, review при предупреждениях, fail при ошибках."""
    if any(item.severity == "error" for item in items):
        return "fail"
    if any(item.severity == "warning" for item in items):
        return "review"
    return "pass"


def blocks_publication(report: ValidationReport) -> bool:
    """Ошибки формы и целостности блокируют публикацию."""
    return report.outcome == "fail"


def build_report(
    *,
    report_id: str,
    parsing_run_id: str,
    completed_at: str,
    items: list[IssueDraft],
    metrics: dict[str, float],
) -> ValidationReport:
    """Собрать отчёт с устойчивыми идентификаторами."""
    ordered = sorted(
        items,
        key=lambda item: (
            item.rule_id,
            item.entity_id or "",
            item.field_path or "",
            item.message,
        ),
    )
    issues: list[ValidationIssue] = []
    for index, item in enumerate(ordered, start=1):
        payload: dict[str, object] = {
            "issue_id": f"VI{index:04d}",
            "rule_id": item.rule_id,
            "severity": item.severity,
            "message": item.message,
            "source_locations": item.source_locations,
        }
        if item.entity_id is not None:
            payload["entity_id"] = item.entity_id
        if item.field_path is not None:
            payload["field_path"] = item.field_path
        issues.append(ValidationIssue.model_validate(payload))
    return ValidationReport.model_validate(
        {
            "report_id": report_id,
            "parsing_run_id": parsing_run_id,
            "ruleset_version": RULESET_VERSION,
            "completed_at": completed_at,
            "outcome": outcome_for(items),
            "issues": issues,
            "metrics": metrics,
        }
    )
