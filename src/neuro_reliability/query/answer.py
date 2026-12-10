"""Линейная сборка ответа без повторного поиска.

Утверждение без опоры этого запроса в ответ не входит.
Статус считается по покрытию подвопросов.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from collections.abc import Sequence

from neuro_reliability.query.contracts import AnswerPayload
from neuro_reliability.query.contracts import AnswerSection
from neuro_reliability.query.contracts import Citation
from neuro_reliability.query.contracts import Claim
from neuro_reliability.query.contracts import CondensedQuery
from neuro_reliability.query.contracts import Evidence
from neuro_reliability.query.contracts import Gap
from neuro_reliability.query.contracts import SubQuery
from neuro_reliability.query.contracts import VersionScope

_KINDS = frozenset({"direct_requirement", "analytical_inference"})


def assemble_answer(
    *,
    answer_id: str,
    condensed: CondensedQuery,
    scope: VersionScope,
    corpus_snapshot_id: str,
    evidence: Sequence[Evidence],
    citations: Sequence[Citation],
    model_text: str | None,
    outside_designations: Sequence[str] = (),
    access_denied: Sequence[str] = (),
    deadline: bool = False,
    invalid_citation: bool = False,
) -> AnswerPayload:
    """Собрать ответ из проверенных доказательств и утверждений."""
    by_id = {item.evidence_id: item for item in evidence}
    claims = _claims(model_text, condensed, by_id)
    if not claims and evidence and not deadline:
        claims = _quoted_claims(evidence)
    gaps = _gaps(
        condensed.subqueries,
        evidence,
        claims,
        outside_designations,
        access_denied,
        deadline,
        invalid_citation,
        scope,
    )
    status = _status(
        condensed.subqueries,
        evidence,
        gaps,
        deadline=deadline,
        claims=claims,
    )
    prefix = None
    remembered = condensed.answered_in_history
    if remembered is not None:
        prefix = f"Это уже обсуждалось: {remembered}."
    sections = _sections(claims, gaps, citations, scope, evidence, prefix)
    return AnswerPayload(
        answer_id=answer_id,
        status=status,
        condensed_query=condensed,
        version_scope=scope,
        corpus_snapshot_id=corpus_snapshot_id,
        evidence=list(evidence),
        claims=claims,
        citations=list(citations),
        sections=sections,
        gaps=gaps,
    )


def _claims(
    model_text: str | None,
    condensed: CondensedQuery,
    evidence: Mapping[str, Evidence],
) -> list[Claim]:
    if model_text is None:
        return []
    payload = _object(model_text)
    if payload is None:
        return []
    rows = payload.get("claims")
    if not isinstance(rows, list):
        return []
    aspects = {item.subquery_id for item in condensed.subqueries}
    claims: list[Claim] = []
    for row in rows:
        claim = _one_claim(row, aspects, evidence, len(claims) + 1)
        if claim is not None:
            claims.append(claim)
    return claims


def _one_claim(
    row: object,
    aspects: set[str],
    evidence: Mapping[str, Evidence],
    number: int,
) -> Claim | None:
    if not isinstance(row, dict):
        return None
    subquery_id = row.get("subquery_id")
    statement = row.get("statement")
    kind = row.get("claim_kind")
    raw_ids = row.get("evidence_ids")
    if (
        not isinstance(subquery_id, str)
        or subquery_id not in aspects
        or not isinstance(statement, str)
        or statement.strip() == ""
        or kind not in _KINDS
        or not isinstance(raw_ids, list)
    ):
        return None
    evidence_ids = [item for item in raw_ids if isinstance(item, str)]
    if not evidence_ids or any(item not in evidence for item in evidence_ids):
        return None
    conditions = row.get("conditions")
    payload: dict[str, object] = {
        "claim_id": f"CL{number}",
        "subquery_id": subquery_id,
        "statement": " ".join(statement.split()),
        "claim_kind": kind,
        "supporting_evidence_ids": evidence_ids,
    }
    if isinstance(conditions, str) and conditions.strip():
        payload["conditions"] = " ".join(conditions.split())
    return Claim.model_validate(payload)


def _quoted_claims(evidence: Sequence[Evidence]) -> list[Claim]:
    claims: list[Claim] = []
    seen: set[str] = set()
    for item in evidence:
        if item.subquery_id in seen:
            continue
        seen.add(item.subquery_id)
        claims.append(
            Claim(
                claim_id=f"CL{len(claims) + 1}",
                subquery_id=item.subquery_id,
                statement=item.quote,
                claim_kind="direct_requirement",
                supporting_evidence_ids=[item.evidence_id],
            )
        )
    return claims


def _gaps(
    subqueries: Sequence[SubQuery],
    evidence: Sequence[Evidence],
    claims: Sequence[Claim],
    outside: Sequence[str],
    denied: Sequence[str],
    deadline: bool,
    invalid_citation: bool,
    scope: VersionScope,
) -> list[Gap]:
    covered = {item.subquery_id for item in evidence}
    gaps: list[Gap] = []
    for subquery in subqueries:
        if subquery.subquery_id in covered:
            continue
        gaps.append(
            Gap(
                gap_id=f"GP{len(gaps) + 1}",
                reason="no_evidence",
                subquery_id=subquery.subquery_id,
                description=(
                    "По подвопросу "
                    f"«{subquery.aspect}» положение не найдено."
                ),
            )
        )
    for designation in outside:
        gaps.append(
            Gap(
                gap_id=f"GP{len(gaps) + 1}",
                reason="outside_selection",
                description=(
                    f"Документ {designation} не входит в выбор. "
                    "Расширьте выбор документов."
                ),
            )
        )
    for document_id in denied:
        gaps.append(
            Gap(
                gap_id=f"GP{len(gaps) + 1}",
                reason="access_denied",
                description=f"Документ {document_id} недоступен.",
            )
        )
    if invalid_citation:
        gaps.append(
            Gap(
                gap_id=f"GP{len(gaps) + 1}",
                reason="invalid_citation",
                description=(
                    "Цитата не прошла проверку "
                    "и в ответ не включена."
                ),
            )
        )
    if _version_gap(scope):
        gaps.append(
            Gap(
                gap_id=f"GP{len(gaps) + 1}",
                reason="version_uncertain",
                description=" ".join(scope.warnings),
            )
        )
    if deadline:
        gaps.append(
            Gap(
                gap_id=f"GP{len(gaps) + 1}",
                reason="no_evidence",
                description=(
                    "Срок запроса истёк, "
                    "повторный поиск не выполняется."
                ),
            )
        )
    del claims
    return gaps


def _version_gap(scope: VersionScope) -> bool:
    conflict = any("статус" in item for item in scope.warnings)
    ambiguous = any(group.basis == "ambiguous" for group in scope.groups)
    return conflict or ambiguous


def _status(
    subqueries: Sequence[SubQuery],
    evidence: Sequence[Evidence],
    gaps: Sequence[Gap],
    *,
    deadline: bool,
    claims: Sequence[Claim],
) -> str:
    covered = {item.subquery_id for item in evidence}
    if deadline and not claims:
        return "partial" if evidence else "failed"
    if not covered:
        return "abstained"
    if len(covered) == len(subqueries) and not gaps:
        return "complete"
    return "partial"


def _sections(
    claims: Sequence[Claim],
    gaps: Sequence[Gap],
    citations: Sequence[Citation],
    scope: VersionScope,
    evidence: Sequence[Evidence],
    prefix: str | None,
) -> list[AnswerSection]:
    sections: list[AnswerSection] = []
    summary = _summary(claims, gaps, prefix)
    if summary:
        sections.append(
            AnswerSection(
                kind="summary",
                text=summary,
                claim_ids=[item.claim_id for item in claims],
            )
        )
    direct = [
        item for item in claims if item.claim_kind == "direct_requirement"
    ]
    if direct:
        sections.append(
            AnswerSection(
                kind="requirements",
                text=" ".join(item.statement for item in direct),
                claim_ids=[item.claim_id for item in direct],
            )
        )
    inferred = [
        item
        for item in claims
        if item.claim_kind == "analytical_inference"
    ]
    if inferred:
        sections.append(
            AnswerSection(
                kind="elaboration",
                text=" ".join(
                    f"Пояснение: {item.statement}" for item in inferred
                ),
                claim_ids=[item.claim_id for item in inferred],
            )
        )
    limited = [item for item in claims if item.conditions]
    if limited:
        sections.append(
            AnswerSection(
                kind="limitations",
                text=" ".join(
                    item.conditions or "" for item in limited
                ),
                claim_ids=[item.claim_id for item in limited],
            )
        )
    comparison = _comparison(scope, claims, evidence)
    if comparison is not None:
        sections.append(
            AnswerSection(
                kind="comparison",
                text=comparison,
                claim_ids=[item.claim_id for item in claims],
            )
        )
    if citations:
        sections.append(
            AnswerSection(
                kind="sources",
                text="; ".join(
                    _source_line(item) for item in citations
                ),
                claim_ids=[],
            )
        )
    return sections


def _summary(
    claims: Sequence[Claim],
    gaps: Sequence[Gap],
    prefix: str | None,
) -> str:
    parts: list[str] = []
    if prefix:
        parts.append(prefix)
    if claims:
        parts.append(claims[0].statement)
    if gaps:
        parts.append(
            "Чего не хватает: "
            + "; ".join(item.description for item in gaps)
        )
    return " ".join(parts)


def _comparison(
    scope: VersionScope,
    claims: Sequence[Claim],
    evidence: Sequence[Evidence],
) -> str | None:
    if len(scope.groups) < 2:
        return None
    by_id = {item.evidence_id: item for item in evidence}
    lines: list[str] = []
    for group in scope.groups:
        members = {
            (item.document_id, item.version_id) for item in group.members
        }
        related = [
            claim.statement
            for claim in claims
            if _in_group(claim, by_id, members)
        ]
        body = "; ".join(related) if related else "нет положений"
        lines.append(f"{group.label}: {body}")
    return " ".join(lines)


def _in_group(
    claim: Claim,
    evidence: Mapping[str, Evidence],
    members: set[tuple[str, str]],
) -> bool:
    for evidence_id in claim.supporting_evidence_ids:
        item = evidence.get(evidence_id)
        if item is None:
            continue
        if (item.document_id, item.version_id) in members:
            return True
    return False


def _source_line(citation: Citation) -> str:
    edition = citation.edition_label or "не установлена"
    return (
        f"{citation.designation}, {edition}, "
        f"{citation.printed_path}, {citation.locator_label}"
    )


def _object(raw: str) -> Mapping[str, object] | None:
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if isinstance(payload, dict):
        return payload
    return None
