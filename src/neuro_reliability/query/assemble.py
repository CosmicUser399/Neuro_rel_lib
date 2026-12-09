"""Сборка QueryRequest из карточки и последних пар."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from neuro_reliability.chat.context_card import ContextCard
from neuro_reliability.chat.contracts import Message
from neuro_reliability.query.contracts import QueryRequest
from neuro_reliability.query.contracts import QueryScope
from neuro_reliability.query.contracts import RecentPair
from neuro_reliability.query.contracts import ScopeMode
from neuro_reliability.query.contracts import ensure_executable

_PAIR_STATUSES = frozenset({"complete", "partial"})


def assemble_query_request(
    *,
    request_id: str,
    question: str,
    mode: ScopeMode,
    requested_document_ids: list[str],
    admitted_document_ids: list[str],
    corpus_snapshot_id: str,
    user_id: str,
    history: Sequence[Message],
    context_card: ContextCard | None = None,
    max_pairs: int = 2,
) -> QueryRequest:
    """Собрать запрос: последняя готовая карточка и не больше двух пар.

    В пары входят только основные ответы complete и partial.
    Боковые сообщения, резюме, failed и более старые пары
    сверх предела не входят. Пустой допуск запрос не исполняет.
    """
    if max_pairs not in (1, 2):
        raise ValueError("в запрос входят одна или две пары")
    pairs = _recent_pairs(history, max_pairs)
    ids = [
        item
        for pair in pairs
        for item in (
            pair.question_message_id,
            pair.answer_message_id,
        )
    ]
    scope_data: dict[str, Any] = {
        "mode": mode,
        "requested_document_ids": requested_document_ids,
        "admitted_document_ids": admitted_document_ids,
        "corpus_snapshot_id": corpus_snapshot_id,
        "user_id": user_id,
        "recent_pair_message_ids": ids,
    }
    if context_card is not None:
        scope_data["context_card_revision"] = context_card.revision
    scope = QueryScope.model_validate(scope_data)
    ensure_executable(scope)
    request_data: dict[str, Any] = {
        "request_id": request_id,
        "question": question,
        "query_scope": scope,
        "recent_pairs": pairs,
    }
    if context_card is not None:
        request_data["context_card"] = context_card
    return QueryRequest.model_validate(request_data)


def _recent_pairs(
    history: Sequence[Message],
    max_pairs: int,
) -> list[RecentPair]:
    ordered = _ordered(history)
    answers: dict[str, Message] = {}
    for message in ordered:
        if not _pair_answer(message) or message.reply_to is None:
            continue
        answers[message.reply_to] = message
    pairs: list[RecentPair] = []
    for message in ordered:
        if not _pair_question(message):
            continue
        answer = answers.get(message.message_id)
        if answer is None:
            continue
        pairs.append(
            RecentPair(
                question_message_id=message.message_id,
                answer_message_id=answer.message_id,
                question_text=message.text,
                answer_text=answer.text,
            )
        )
    return pairs[-max_pairs:]


def _ordered(history: Sequence[Message]) -> list[Message]:
    indexed = list(enumerate(history))
    indexed.sort(key=lambda item: (item[1].created_at, item[0]))
    return [message for _, message in indexed]


def _pair_question(message: Message) -> bool:
    return (
        message.thread == "main"
        and message.kind == "question"
        and message.status == "confirmed"
    )


def _pair_answer(message: Message) -> bool:
    return (
        message.thread == "main"
        and message.kind == "answer"
        and message.status in _PAIR_STATUSES
    )
