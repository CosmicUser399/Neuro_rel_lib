"""Метрики раздела 4.9 по одному ответу и по выборке."""

from __future__ import annotations

import math
from dataclasses import dataclass
from dataclasses import field
from typing import Any

from neuro_reliability.query.contracts import AnswerPayload
from neuro_reliability.query.contracts import Citation
from neuro_reliability.query.contracts import Evidence


@dataclass
class QuestionScore:
    """Счёт одного контрольного вопроса."""

    question_id: str
    category: str
    s001: str
    expected_status: str
    status: str
    latency_ms: float
    provision_total: int
    provision_hits: int
    hits_in_top10: int
    document_total: int
    document_hits: int
    evidence_count: int
    relevant_at_10: int
    first_rank: int | None
    citation_total: int
    citation_ok: int
    claim_total: int
    faithful_claims: int
    ranks: tuple[int, ...]
    foreign_hits: int
    invalid_citation: bool
    history_leaked: bool
    condensed_ok: bool
    search_clean: bool


@dataclass
class MetricSummary:
    """Сводка прогона и инварианты v3."""

    scores: list[QuestionScore] = field(default_factory=list)
    closed_leak: bool = False
    rebuild_stable: bool = False
    unsupported_before: float = 0.0
    unsupported_after: float = 0.0

    def recall_at_10(self) -> float | None:
        return _ratio(
            sum(item.hits_in_top10 for item in self._with_provisions()),
            sum(item.provision_total for item in self._with_provisions()),
        )

    def precision_at_10(self) -> float | None:
        shown = sum(
            min(10, item.evidence_count) for item in self._with_provisions()
        )
        relevant = sum(
            item.relevant_at_10 for item in self._with_provisions()
        )
        return _ratio(relevant, shown)

    def mrr_exact(self) -> float | None:
        rows = [
            item
            for item in self.scores
            if item.category == "exact_address"
        ]
        if not rows:
            return None
        total = 0.0
        for item in rows:
            total += 0.0 if item.first_rank is None else 1.0 / item.first_rank
        return total / len(rows)

    def ndcg_at_10(self) -> float | None:
        values = [
            _ndcg(item) for item in self._with_provisions()
        ]
        if not values:
            return None
        return sum(values) / len(values)

    def document_coverage(self) -> float | None:
        return _ratio(
            sum(item.document_hits for item in self._with_provisions()),
            sum(item.document_total for item in self._with_provisions()),
        )

    def clause_coverage(self) -> float | None:
        return _ratio(
            sum(item.provision_hits for item in self._with_provisions()),
            sum(item.provision_total for item in self._with_provisions()),
        )

    def latency(self, fraction: float) -> float:
        values = sorted(item.latency_ms for item in self.scores)
        if not values:
            return 0.0
        index = min(
            len(values) - 1,
            max(0, math.ceil(fraction * len(values)) - 1),
        )
        return values[index]

    def abstention(self) -> tuple[float | None, float | None]:
        expected = [
            item for item in self.scores if item.expected_status == "abstained"
        ]
        actual = [item for item in self.scores if item.status == "abstained"]
        true_positive = [
            item
            for item in expected
            if item.status == "abstained"
        ]
        precision = _ratio(len(true_positive), len(actual))
        recall = _ratio(len(true_positive), len(expected))
        return precision, recall

    def citation_accuracy(self) -> float | None:
        return _ratio(
            sum(item.citation_ok for item in self.scores),
            sum(item.citation_total for item in self.scores),
        )

    def faithfulness(self) -> float | None:
        return _ratio(
            sum(item.faithful_claims for item in self.scores),
            sum(item.claim_total for item in self.scores),
        )

    def foreign_share(self) -> float:
        evidence = sum(item.evidence_count for item in self.scores)
        foreign = sum(item.foreign_hits for item in self.scores)
        if evidence == 0:
            return 0.0
        return foreign / evidence

    def missed_provisions(self) -> list[str]:
        missed = [
            item.question_id
            for item in self._with_provisions()
            if item.hits_in_top10 < item.provision_total
        ]
        return missed

    def hard_failures(self) -> list[str]:
        """Инварианты v3, которые не ждут утверждения порога."""
        failed: list[str] = []
        if any(item.invalid_citation for item in self.scores):
            failed.append("показана неподтверждённая цитата")
        if self.unsupported_after != 0.0:
            failed.append("есть утверждение без Evidence")
        if self.foreign_share() != 0.0:
            failed.append("в ответе смешаны редакции")
        if self.closed_leak:
            failed.append("в контекст попал закрытый текст")
        if any(item.history_leaked for item in self.scores):
            failed.append("в генерацию попал текст прошлого ответа")
        if not self.rebuild_stable:
            failed.append("топ пересборки индекса не совпал")
        if self.missed_provisions():
            failed.append("эталонное положение вне top-10")
        return failed

    def _with_provisions(self) -> list[QuestionScore]:
        return [item for item in self.scores if item.provision_total > 0]


def score_question(
    question: dict[str, Any],
    payload: AnswerPayload,
    *,
    latency_ms: float,
    generation_text: str,
) -> QuestionScore:
    """Сопоставить ответ с эталонными положениями."""
    provisions = _dicts(question.get("expected_provisions"))
    forbidden = _dicts(question.get("must_not_use"))
    ranks: list[int] = []
    documents: set[str] = set()
    found_documents: set[str] = set()
    for item in provisions:
        documents.add(str(item.get("designation") or ""))
        rank = _rank(payload, item)
        if rank is not None:
            ranks.append(rank)
            found_documents.add(str(item.get("designation") or ""))
    relevant = _relevant_count(payload, provisions)
    citations_ok = _citations_ok(payload)
    faithful, claims = _faithful(payload)
    return QuestionScore(
        question_id=str(question["id"]),
        category=str(question.get("category") or ""),
        s001=str(question.get("s001") or ""),
        expected_status=str(question.get("expected_status") or ""),
        status=payload.status,
        latency_ms=latency_ms,
        provision_total=len(provisions),
        provision_hits=len(ranks),
        hits_in_top10=sum(1 for rank in ranks if rank <= 10),
        document_total=len(documents),
        document_hits=len(found_documents),
        evidence_count=len(payload.evidence),
        relevant_at_10=relevant,
        first_rank=min(ranks) if ranks else None,
        citation_total=len(payload.citations),
        citation_ok=citations_ok,
        claim_total=claims,
        faithful_claims=faithful,
        ranks=tuple(ranks),
        foreign_hits=_foreign(payload, forbidden),
        invalid_citation=any(
            item.reason == "invalid_citation" for item in payload.gaps
        ),
        history_leaked=_leaked(question, generation_text, payload),
        condensed_ok=_condensed_ok(question, payload),
        search_clean=_search_clean(question, payload),
    )


def _rank(payload: AnswerPayload, provision: dict[str, Any]) -> int | None:
    quote = _fold(str(provision.get("quote") or ""))
    designation = str(provision.get("designation") or "")
    edition = provision.get("edition_label")
    if quote == "":
        return None
    for index, evidence in enumerate(payload.evidence, start=1):
        citation = _citation(payload, evidence)
        if citation is None or citation.designation != designation:
            continue
        if isinstance(edition, str) and citation.edition_label != edition:
            continue
        if quote in _fold(evidence.quote):
            return index
    return None


def _relevant_count(
    payload: AnswerPayload,
    provisions: list[dict[str, Any]],
) -> int:
    count = 0
    for evidence in payload.evidence[:10]:
        if any(_rank_one(evidence, payload, item) for item in provisions):
            count += 1
    return count


def _rank_one(
    evidence: Evidence,
    payload: AnswerPayload,
    provision: dict[str, Any],
) -> bool:
    return _rank(
        payload.model_copy(update={"evidence": [evidence]}),
        provision,
    ) == 1


def _citations_ok(payload: AnswerPayload) -> int:
    by_id = {item.evidence_id: item for item in payload.evidence}
    ok = 0
    for citation in payload.citations:
        evidence = by_id.get(citation.evidence_id)
        if evidence is None or citation.locator_label == "":
            continue
        if _fold(evidence.quote) != "":
            ok += 1
    return ok


def _faithful(payload: AnswerPayload) -> tuple[int, int]:
    by_id = {item.evidence_id: item for item in payload.evidence}
    faithful = 0
    for claim in payload.claims:
        quotes = [
            by_id[item].quote
            for item in claim.supporting_evidence_ids
            if item in by_id
        ]
        statement = _fold(claim.statement)
        if any(_same(statement, quote) for quote in quotes):
            faithful += 1
    return faithful, len(payload.claims)


def _foreign(
    payload: AnswerPayload,
    forbidden: list[dict[str, Any]],
) -> int:
    count = 0
    for evidence in payload.evidence:
        quote = _fold(evidence.quote)
        for item in forbidden:
            wanted = _fold(str(item.get("quote") or ""))
            if wanted and wanted in quote:
                count += 1
                break
    return count


def _leaked(
    question: dict[str, Any],
    generation_text: str,
    payload: AnswerPayload,
) -> bool:
    folded = _fold(generation_text)
    evidence = " ".join(_fold(item.quote) for item in payload.evidence)
    for pair in _dicts(question.get("preceding_pairs")):
        answer = _fold(str(pair.get("answer") or ""))
        if len(answer) < 24:
            continue
        if answer in folded and answer not in evidence:
            return True
    return False


def _condensed_ok(question: dict[str, Any], payload: AnswerPayload) -> bool:
    text = payload.condensed_query.condensed_question.casefold()
    required = _strings(question.get("condensed_question_must_contain"))
    banned = _strings(question.get("condensed_question_must_not_contain"))
    if any(item.casefold() not in text for item in required):
        return False
    return all(item.casefold() not in text for item in banned)


def _search_clean(question: dict[str, Any], payload: AnswerPayload) -> bool:
    banned = _strings(question.get("search_must_not_contain"))
    if not banned:
        return True
    blob = " ".join(
        item.semantic_query for item in payload.condensed_query.subqueries
    ).casefold()
    return all(item.casefold() not in blob for item in banned)


def _citation(
    payload: AnswerPayload, evidence: Evidence
) -> Citation | None:
    for item in payload.citations:
        if item.evidence_id == evidence.evidence_id:
            return item
    return None


def _ndcg(score: QuestionScore) -> float:
    ideal = min(10, score.provision_total)
    if ideal == 0:
        return 1.0
    seen: set[int] = set()
    dcg = 0.0
    for rank in score.ranks:
        if rank > 10 or rank in seen:
            continue
        seen.add(rank)
        dcg += 1.0 / math.log2(rank + 1)
    idcg = sum(1.0 / math.log2(rank + 1) for rank in range(1, ideal + 1))
    return dcg / idcg


def _same(statement: str, quote: str) -> bool:
    folded = _fold(quote)
    return statement in folded or folded in statement


def _ratio(found: int, total: int) -> float | None:
    if total == 0:
        return None
    return found / total


def _dicts(value: object) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _strings(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str) and item]


def _fold(text: str) -> str:
    return " ".join(text.casefold().replace("ё", "е").split())
