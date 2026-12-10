"""Сервис запросов: один проход от вопроса до ответа.

Снимок и конфигурация закреплены на время запроса.
В журнал не попадает текст ограниченного документа.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC
from datetime import datetime

from neuro_reliability.llm.embeddings import EmbeddingProvider
from neuro_reliability.llm.lexical import content_overlap
from neuro_reliability.llm.responses import ResponsesError
from neuro_reliability.llm.responses import TextCompleter
from neuro_reliability.models.block_a import ExtractionRun
from neuro_reliability.models.block_a import SourceArtifact
from neuro_reliability.models.block_a import SourceLocation
from neuro_reliability.models.block_a import StatusAssertion
from neuro_reliability.models.block_a import VersionArtifact
from neuro_reliability.models.block_b import StructuralElement
from neuro_reliability.models.block_d import Annotation
from neuro_reliability.models.block_e import RetrievalHit
from neuro_reliability.models.block_e import RetrievalTrace
from neuro_reliability.models.partial_date import PartialDate
from neuro_reliability.query.answer import assemble_answer
from neuro_reliability.query.catalog import SnapshotCatalog
from neuro_reliability.query.catalog import split_admission
from neuro_reliability.query.condenser import condense
from neuro_reliability.query.contracts import AnswerPayload
from neuro_reliability.query.contracts import Citation
from neuro_reliability.query.contracts import CondensedQuery
from neuro_reliability.query.contracts import EmptyAdmission
from neuro_reliability.query.contracts import Evidence
from neuro_reliability.query.contracts import QueryRequest
from neuro_reliability.query.contracts import VersionScope
from neuro_reliability.query.contracts import ensure_executable
from neuro_reliability.query.evidence import evidence_from_element
from neuro_reliability.query.evidence import printed_path
from neuro_reliability.query.evidence import verify_citation_chain
from neuro_reliability.query.prompts import generation_user_text
from neuro_reliability.query.prompts import load_instruction
from neuro_reliability.query.search import EditionIndex
from neuro_reliability.query.search import SearchOutcome
from neuro_reliability.query.search import search_dense
from neuro_reliability.query.settings import QuerySettings
from neuro_reliability.query.versions import EditionFact
from neuro_reliability.query.versions import resolve_version_scope
from neuro_reliability.query.versions import version_ids
from neuro_reliability.retrieval.store import VectorStore

logger = logging.getLogger(__name__)

_ANSWER_SCHEMA: dict[str, object] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "claims": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "subquery_id": {"type": "string"},
                    "statement": {"type": "string"},
                    "claim_kind": {"type": "string"},
                    "evidence_ids": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                    "conditions": {"type": ["string", "null"]},
                },
                "required": [
                    "subquery_id",
                    "statement",
                    "claim_kind",
                    "evidence_ids",
                    "conditions",
                ],
            },
        }
    },
    "required": ["claims"],
}


@dataclass
class QueryEdition:
    """Редакция, доступная поиску и проверке цитаты."""

    index: EditionIndex
    designation: str
    edition_label: str | None = None
    edition_key: str | None = None
    effective_date: PartialDate | None = None
    termination_date: PartialDate | None = None
    status_assertions: tuple[StatusAssertion, ...] = ()
    locations: dict[str, SourceLocation] | None = None
    artifacts: dict[str, SourceArtifact] | None = None
    artifact_bytes: dict[str, bytes] | None = None
    version_links: tuple[VersionArtifact, ...] = ()
    extraction_runs: dict[str, ExtractionRun] | None = None
    confirmed_pages: dict[int, str] | None = None


class QueryService:
    """Линейный конвейер v3. Повторного поиска нет."""

    def __init__(
        self,
        *,
        editions: Sequence[QueryEdition],
        store: VectorStore,
        embedder: EmbeddingProvider,
        completer: TextCompleter,
        settings: QuerySettings,
        catalog: SnapshotCatalog,
        corpus_snapshot_ids: Sequence[str],
        now: Callable[[], str] | None = None,
        monotonic: Callable[[], float] | None = None,
    ) -> None:
        self._editions = list(editions)
        self._store = store
        self._embedder = embedder
        self._completer = completer
        self._settings = settings
        self._catalog = catalog
        self._snapshots = frozenset(corpus_snapshot_ids)
        self._now = now or _utc_now
        self._monotonic = monotonic or _zero
        self.last_trace: RetrievalTrace | None = None

    def run(self, request: QueryRequest) -> AnswerPayload:
        """Выполнить запрос и вернуть ответ вместе с трассой."""
        started = self._now()
        started_mono = self._monotonic()
        self._check_corpus(request)
        ensure_executable(request.query_scope)
        visible = {
            item.document_id: item.designation
            for item in self._catalog.entries(request.query_scope.user_id)
        }
        kept, denied = split_admission(
            request.query_scope.admitted_document_ids,
            set(visible),
        )
        if not kept:
            raise EmptyAdmission(
                "после проверки доступа допущенных документов нет"
            )
        events: list[str] = []
        if self._settings.configuration.verification_retries == 0:
            events.append("повторный поиск не выполняется")
        condensed_result = condense(
            request,
            self._completer,
            max_subqueries=self._settings.max_subqueries,
        )
        events.extend(condensed_result.events)
        condensed = condensed_result.query
        for subquery in condensed.subqueries:
            for term in subquery.lexical_terms:
                events.append(f"lexical:{subquery.subquery_id}:{term}")
        scope = resolve_version_scope(
            condensed.condensed_question,
            _facts(self._editions, kept),
        )
        vectors = self._embedder.embed(
            [item.semantic_query for item in condensed.subqueries]
        )
        found = search_dense(
            subqueries=condensed.subqueries,
            vectors=vectors,
            editions=[item.index for item in self._editions],
            store=self._store,
            allowed_versions=version_ids(scope),
            admitted_document_ids=frozenset(kept),
            corpus_snapshot_ids=self._snapshots,
            user_id=request.query_scope.user_id,
            card=request.context_card,
            k_per_subquery=self._settings.k_per_subquery,
            max_parent_contexts=self._settings.max_parent_contexts,
        )
        events.extend(found.events)
        evidence, citations, invalid = self._prove(found, scope)
        evidence, citations = _on_topic(
            condensed.condensed_question,
            evidence,
            citations,
        )
        self._log_evidence(evidence)
        outside = _outside(request.question, visible, kept)
        expired = self._expired(started_mono)
        model_text = None
        if not expired:
            model_text = self._generate(
                condensed,
                request,
                evidence,
                found.notes,
            )
        payload = assemble_answer(
            answer_id=f"AN-{request.request_id}",
            condensed=condensed,
            scope=scope,
            corpus_snapshot_id=request.query_scope.corpus_snapshot_id,
            evidence=evidence,
            citations=citations,
            model_text=model_text,
            outside_designations=outside,
            access_denied=denied,
            deadline=expired,
            invalid_citation=invalid,
        )
        self.last_trace = _trace(
            request,
            self._settings,
            condensed,
            scope,
            found.hits,
            events,
            payload.status,
            started,
            self._now(),
        )
        return payload

    def _check_corpus(self, request: QueryRequest) -> None:
        pinned = request.query_scope.corpus_snapshot_id
        if pinned != self._catalog.corpus_snapshot_id():
            raise ValueError("снимок корпуса не совпал с сервисом")

    def _expired(self, started: float) -> bool:
        elapsed = (self._monotonic() - started) * 1000
        return elapsed > self._settings.configuration.deadline_ms

    def _prove(
        self,
        found: SearchOutcome,
        scope: VersionScope,
    ) -> tuple[list[Evidence], list[Citation], bool]:
        kept_evidence: list[Evidence] = []
        citations: list[Citation] = []
        invalid = False
        for hit in found.hits:
            built = self._one_evidence(
                hit,
                found.elements,
                len(kept_evidence) + 1,
            )
            if built is None:
                continue
            evidence, element, edition = built
            path = printed_path(
                element,
                {element.element_id: element},
            )
            verdict = verify_citation_chain(
                citation=_probe_citation(evidence, edition),
                evidence_by_id={evidence.evidence_id: evidence},
                elements={evidence.element_id: element},
                locations=edition.locations or {},
                artifacts=edition.artifacts or {},
                artifact_bytes=edition.artifact_bytes or {},
                version_links=edition.version_links,
                version_scope=scope,
                corpus_snapshot_ids=set(self._snapshots),
                show_fragment=edition.index.show_fragment,
                confirmed_pages=edition.confirmed_pages,
                extraction_runs=edition.extraction_runs or {},
            )
            if not verdict.valid:
                invalid = True
                continue
            kept_evidence.append(evidence)
            citations.append(
                Citation(
                    citation_id=f"CIT{len(citations) + 1}",
                    evidence_id=evidence.evidence_id,
                    designation=edition.designation,
                    printed_path=path or element.element_id,
                    locator_label=verdict.locator_label
                    or "страница первоисточника не подтверждена",
                    edition_label=edition.edition_label,
                )
            )
        return kept_evidence, citations, invalid

    def _one_evidence(
        self,
        hit: RetrievalHit,
        elements: dict[str, StructuralElement],
        number: int,
    ) -> tuple[Evidence, StructuralElement, QueryEdition] | None:
        element = elements.get(f"{hit.version_id}:{hit.anchor_id}")
        edition = _edition_for(self._editions, hit.version_id)
        if element is None or edition is None:
            return None
        evidence = evidence_from_element(
            element,
            evidence_id=f"EV{number}",
            subquery_id=hit.subquery_id,
            document_id=edition.index.document_id,
            snapshot_id=edition.index.snapshot_id,
            language=edition.index.language,
        )
        if evidence is None:
            return None
        return evidence, element, edition

    def _generate(
        self,
        condensed: CondensedQuery,
        request: QueryRequest,
        evidence: Sequence[Evidence],
        notes: Sequence[Annotation],
    ) -> str | None:
        instructions = load_instruction("answer_rules_v1.txt")
        user_text = generation_user_text(
            condensed_question=condensed.condensed_question,
            card=request.context_card,
            evidence_lines=_evidence_lines(evidence, self._editions),
            note_lines=[item.original_text for item in notes],
        )
        try:
            return self._completer.complete(
                instructions=instructions,
                user_text=user_text,
                schema_name="answer_claims",
                schema=_ANSWER_SCHEMA,
            )
        except (
            OSError,
            ResponsesError,
            RuntimeError,
            TypeError,
            ValueError,
        ):
            logger.warning("сборка ответа без модели")
            return None

    def _log_evidence(self, evidence: Sequence[Evidence]) -> None:
        hidden: set[str] = set()
        for item in evidence:
            edition = _edition_for(self._editions, item.version_id)
            logger.info(
                "кандидат документ %s редакция %s элемент %s",
                item.document_id,
                item.version_id,
                item.element_id,
            )
            if edition is not None and not edition.index.send_to_provider:
                hidden.add(item.document_id)
        for document_id in sorted(hidden):
            logger.info(
                "покрытие уменьшено: документ %s не отправлен провайдеру",
                document_id,
            )


def _on_topic(
    question: str,
    evidence: list[Evidence],
    citations: list[Citation],
) -> tuple[list[Evidence], list[Citation]]:
    """Убрать ближайшие чанки без общих слов вопроса.

    Локальная сборка иначе цитирует любой соседний пункт.
    """
    kept = [
        item
        for item in evidence
        if content_overlap(question, item.quote)
    ]
    ids = {item.evidence_id for item in kept}
    shown = [item for item in citations if item.evidence_id in ids]
    return kept, shown


def _facts(
    editions: Sequence[QueryEdition],
    kept: Sequence[str],
) -> list[EditionFact]:
    facts: list[EditionFact] = []
    allowed = set(kept)
    for item in editions:
        if item.index.document_id not in allowed:
            continue
        facts.append(
            EditionFact(
                document_id=item.index.document_id,
                version_id=item.index.version_id,
                designation=item.designation,
                edition_label=item.edition_label,
                edition_key=item.edition_key,
                effective_date=item.effective_date,
                termination_date=item.termination_date,
                status_assertions=item.status_assertions,
            )
        )
    return facts


def _outside(
    question: str,
    visible: dict[str, str],
    kept: Sequence[str],
) -> list[str]:
    admitted = set(kept)
    found: list[str] = []
    for document_id, designation in visible.items():
        if document_id in admitted:
            continue
        folded = designation.casefold()
        if folded in question.casefold() and designation not in found:
            found.append(designation)
    return found


def _evidence_lines(
    evidence: Sequence[Evidence],
    editions: Sequence[QueryEdition],
) -> list[str]:
    lines: list[str] = []
    for item in evidence:
        edition = _edition_for(editions, item.version_id)
        if edition is not None and not edition.index.send_to_provider:
            lines.append(
                f"{item.evidence_id} | текст не передаётся провайдеру"
            )
            continue
        designation = item.document_id
        if edition is not None:
            designation = edition.designation
        lines.append(f"{item.evidence_id} | {designation} | {item.quote}")
    return lines


def _edition_for(
    editions: Sequence[QueryEdition],
    version_id: str,
) -> QueryEdition | None:
    for item in editions:
        if item.index.version_id == version_id:
            return item
    return None


def _probe_citation(evidence: Evidence, edition: QueryEdition) -> Citation:
    return Citation(
        citation_id="CIT-probe",
        evidence_id=evidence.evidence_id,
        designation=edition.designation,
        printed_path=evidence.element_id,
        locator_label="проверка",
        edition_label=edition.edition_label,
    )


def _trace(
    request: QueryRequest,
    settings: QuerySettings,
    condensed: CondensedQuery,
    scope: VersionScope,
    hits: Sequence[RetrievalHit],
    events: list[str],
    status: str,
    started: str,
    completed: str,
) -> RetrievalTrace:
    outcome = status if status in {
        "complete",
        "partial",
        "abstained",
        "clarification",
    } else "abstained"
    return RetrievalTrace.model_validate(
        {
            "trace_id": f"TR-{request.request_id}",
            "snapshot_id": request.query_scope.corpus_snapshot_id,
            "configuration_id": (
                settings.configuration.retrieval_configuration_id
            ),
            "subquery_ids": [
                item.subquery_id for item in condensed.subqueries
            ],
            "hit_ids": [item.hit_id for item in hits],
            "selected_version_ids": sorted(version_ids(scope)),
            "route_events": events,
            "outcome": outcome,
            "started_at": started,
            "completed_at": completed,
        }
    )


def _utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _zero() -> float:
    return 0.0
