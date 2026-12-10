"""Боковой ответ по границе и неизменяемый текст резюме."""

from __future__ import annotations

import re
from collections.abc import Sequence

from neuro_reliability.chat.contracts import Message
from neuro_reliability.query.contracts import AnswerPayload
from neuro_reliability.query.mentions import designations

_EXPLAIN = re.compile(
    r"^(?:"
    r"что это|что значит|поясни|объясни|"
    r"перескажи|как понять|о чём|о чем"
    r")\b",
    re.IGNORECASE,
)
_SEARCH = (
    "требован",
    "класс",
    "пункт",
    "стать",
    "норм",
    "найди",
    "какой",
    "какая",
    "какие",
    "какое",
    "согласно",
    "редакц",
)
_MOVE = (
    "Этот вопрос требует нового поиска. "
    "Перенесите его в основной чат."
)


def needs_new_search(text: str) -> bool:
    """Предложить перенос, если вопрос ищет новую норму."""
    stripped = " ".join(text.split())
    if _EXPLAIN.search(stripped):
        return False
    if designations(stripped):
        return True
    lowered = stripped.casefold()
    return any(token in lowered for token in _SEARCH)


def side_answer_text(
    *,
    question: str,
    history: Sequence[Message],
) -> tuple[str, bool]:
    """Текст бокового ответа и флаг переноса в основной чат.

    history — только подтверждённые основные сообщения
    на границе и раньше.
    """
    if needs_new_search(question):
        return _MOVE, True
    lines = [f"{item.message_id}: {item.text}" for item in history]
    body = "\n".join(lines) if lines else "нет"
    return "По подтверждённому основному диалогу:\n" + body, False


def render_summary(
    questions: Sequence[Message],
    answers: Sequence[tuple[Message, AnswerPayload | None]],
) -> str:
    """Вопросы, выводы, ограничения и пробелы со ссылками."""
    parts = [
        _block("Вопросы", _questions(questions)),
        _block("Подтверждённые выводы", _conclusions(answers)),
        _block("Ограничения", _limits(answers)),
        _block("Открытые вопросы", _opens(answers)),
    ]
    return "\n\n".join(parts)


def _block(title: str, lines: list[str]) -> str:
    body = lines if lines else ["- нет"]
    return title + ":\n" + "\n".join(body)


def _questions(questions: Sequence[Message]) -> list[str]:
    return [f"- {item.message_id}: {item.text}" for item in questions]


def _conclusions(
    answers: Sequence[tuple[Message, AnswerPayload | None]],
) -> list[str]:
    lines: list[str] = []
    for message, payload in answers:
        if payload is None:
            continue
        for claim in payload.claims:
            mark = _marks(payload, claim.supporting_evidence_ids)
            lines.append(
                f"- {message.message_id}: {claim.statement}{mark}"
            )
    return lines


def _limits(
    answers: Sequence[tuple[Message, AnswerPayload | None]],
) -> list[str]:
    lines: list[str] = []
    for message, payload in answers:
        if payload is None:
            continue
        for claim in payload.claims:
            if claim.conditions is None:
                continue
            lines.append(
                f"- {message.message_id}: {claim.conditions}"
            )
    return lines


def _opens(
    answers: Sequence[tuple[Message, AnswerPayload | None]],
) -> list[str]:
    lines: list[str] = []
    for message, payload in answers:
        if payload is None:
            continue
        for gap in payload.gaps:
            lines.append(
                f"- {message.message_id}: {gap.description}"
            )
    return lines


def _marks(payload: AnswerPayload, evidence_ids: list[str]) -> str:
    by_evidence = {
        item.evidence_id: item.citation_id for item in payload.citations
    }
    marks = [
        by_evidence[item] for item in evidence_ids if item in by_evidence
    ]
    if not marks:
        return ""
    return " [" + ", ".join(marks) + "]"
