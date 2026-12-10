"""Ответ, когда сервис запросов не завершил проход."""

from __future__ import annotations

from neuro_reliability.query.contracts import AnswerPayload
from neuro_reliability.query.contracts import AnswerSection
from neuro_reliability.query.contracts import CondensedQuery
from neuro_reliability.query.contracts import Gap
from neuro_reliability.query.contracts import QueryRequest
from neuro_reliability.query.contracts import SubQuery
from neuro_reliability.query.contracts import VersionGroup
from neuro_reliability.query.contracts import VersionScope

_FAIL = "Сервис запросов не ответил. Повторите вопрос."


def failed_answer(request: QueryRequest) -> AnswerPayload:
    """Собрать статус failed без доказательств и цитат."""
    question = " ".join(request.question.split())
    condensed = CondensedQuery(
        condensed_question=question,
        subqueries=[
            SubQuery(
                subquery_id="SQ1",
                order_index=0,
                aspect=question,
                semantic_query=question,
            )
        ],
    )
    scope = VersionScope(
        scope_id="VS-failed",
        groups=[
            VersionGroup(
                group_id="VG-failed",
                label="не определена",
                basis="unknown",
                members=[],
            )
        ],
    )
    return AnswerPayload(
        answer_id=f"AN-{request.request_id}",
        status="failed",
        condensed_query=condensed,
        version_scope=scope,
        corpus_snapshot_id=request.query_scope.corpus_snapshot_id,
        gaps=[
            Gap(
                gap_id="GP1",
                reason="no_evidence",
                description=_FAIL,
            )
        ],
        sections=[AnswerSection(kind="summary", text=_FAIL)],
    )
