"""Сборка неизменяемой ревизии карточки контекста.

Нормативы и пробелы берутся из ответа без модели.
Параметры и ограничения — только из текста вопроса.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from collections.abc import Mapping
from collections.abc import Sequence

from neuro_reliability.chat.context_card import ContextCard
from neuro_reliability.chat.context_card import ContextConstraint
from neuro_reliability.chat.context_card import ContextNorm
from neuro_reliability.chat.context_card import ContextOpenQuestion
from neuro_reliability.chat.context_card import ContextParameter
from neuro_reliability.chat.contracts import Message
from neuro_reliability.llm.responses import ResponsesError
from neuro_reliability.llm.responses import TextCompleter
from neuro_reliability.query.contracts import AnswerPayload
from neuro_reliability.query.mentions import designations
from neuro_reliability.query.prompts import load_instruction

logger = logging.getLogger(__name__)
SCHEMA_VERSION = "context-card-1"
EXTRACTOR_VERSION = "context_card_extract_v1"
_SCHEMA: dict[str, object] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "parameters": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "name": {"type": "string"},
                    "value": {"type": "string"},
                    "unit": {"type": ["string", "null"]},
                    "source_message_id": {"type": "string"},
                },
                "required": [
                    "name",
                    "value",
                    "unit",
                    "source_message_id",
                ],
            },
        },
        "constraints": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "text": {"type": "string"},
                    "source_message_id": {"type": "string"},
                },
                "required": ["text", "source_message_id"],
            },
        },
    },
    "required": ["parameters", "constraints"],
}


class EmptyCompleter:
    """Пустые списки. Нормативы всё равно собирает код."""

    def complete(
        self,
        *,
        instructions: str,
        user_text: str,
        schema_name: str,
        schema: Mapping[str, object],
    ) -> str:
        """Вернуть JSON без параметров и ограничений."""
        del instructions, user_text, schema_name, schema
        return '{"parameters":[],"constraints":[]}'


def project_card(
    card: ContextCard,
    allowed_document_ids: set[str],
) -> ContextCard:
    """Убрать нормативы документов вне текущего доступа.

    Сама ревизия в хранилище не меняется.
    """
    norms = [
        item
        for item in card.norms
        if item.document_id is None
        or item.document_id in allowed_document_ids
    ]
    if len(norms) == len(card.norms):
        return card
    return card.model_copy(update={"norms": norms})


def extract_card(
    *,
    previous: ContextCard | None,
    chat_id: str,
    question: Message,
    answer: Message,
    payload: AnswerPayload,
    created_at: str,
    completer: TextCompleter | None,
    norm_limit: int,
) -> ContextCard:
    """Новая ревизия по прежней карточке и подтверждённой паре.

    Отказ модели оставляет нормативы из Evidence.
    TimeoutError не создаёт ревизию: его ловит воркер.
    """
    if previous is not None and previous.chat_id != chat_id:
        raise ValueError("карточка другого чата")
    if norm_limit < 1:
        raise ValueError("предел нормативов начинается с 1")
    parameters, constraints = _from_question(question, completer)
    revision = 1 if previous is None else previous.revision + 1
    old_norms: list[ContextNorm] = []
    old_parameters: list[ContextParameter] = []
    old_constraints: list[ContextConstraint] = []
    old_open: list[ContextOpenQuestion] = []
    if previous is not None:
        old_norms = list(previous.norms)
        old_parameters = list(previous.parameters)
        old_constraints = list(previous.constraints)
        old_open = list(previous.open_questions)
    return ContextCard(
        chat_id=chat_id,
        revision=revision,
        boundary_message_id=answer.message_id,
        schema_version=SCHEMA_VERSION,
        norms=_keep_latest(
            old_norms,
            _norms(payload, answer.message_id, question),
            norm_limit,
            _norm_key,
        ),
        parameters=_merge_parameters(
            old_parameters,
            parameters,
            norm_limit,
        ),
        constraints=_keep_latest(
            old_constraints,
            constraints,
            norm_limit,
            _constraint_key,
        ),
        open_questions=_keep_latest(
            old_open,
            _gaps(payload, answer.message_id),
            norm_limit,
            _open_key,
        ),
        extractor_version=EXTRACTOR_VERSION,
        created_at=created_at,
    )


def _from_question(
    question: Message,
    completer: TextCompleter | None,
) -> tuple[list[ContextParameter], list[ContextConstraint]]:
    if completer is None:
        return [], []
    try:
        raw = completer.complete(
            instructions=load_instruction(
                "context_card_extract_v1.txt"
            ),
            user_text=_user_text(question.message_id, question.text),
            schema_name="context_card_extract",
            schema=_SCHEMA,
        )
    except ResponsesError:
        logger.info("экстрактор карточки не вернул параметры")
        return [], []
    return _read_model(raw, question.message_id)


def _user_text(message_id: str, text: str) -> str:
    return f"source_message_id: {message_id}\nВопрос:\n{text}"


def _read_model(
    raw: str,
    question_id: str,
) -> tuple[list[ContextParameter], list[ContextConstraint]]:
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        logger.info("экстрактор карточки не разобрал параметры")
        return [], []
    if not isinstance(parsed, dict):
        logger.info("экстрактор карточки не разобрал параметры")
        return [], []
    return (
        _parameters(parsed.get("parameters"), question_id),
        _constraints(parsed.get("constraints"), question_id),
    )


def _parameters(
    raw: object,
    question_id: str,
) -> list[ContextParameter]:
    if not isinstance(raw, list):
        return []
    found: dict[str, ContextParameter] = {}
    for item in raw:
        built = _parameter(item, question_id)
        if built is not None:
            found[built.name] = built
    return list(found.values())


def _parameter(
    item: object,
    question_id: str,
) -> ContextParameter | None:
    if not isinstance(item, dict):
        return None
    name = item.get("name")
    value = item.get("value")
    source = item.get("source_message_id")
    unit = item.get("unit")
    if not isinstance(name, str) or name == "":
        return None
    if not isinstance(value, str) or value == "":
        return None
    if source != question_id:
        return None
    data: dict[str, str] = {
        "name": name,
        "value": value,
        "source_message_id": question_id,
    }
    if isinstance(unit, str) and unit != "":
        data["unit"] = unit
    return ContextParameter.model_validate(data)


def _constraints(
    raw: object,
    question_id: str,
) -> list[ContextConstraint]:
    if not isinstance(raw, list):
        return []
    found: list[ContextConstraint] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, dict):
            continue
        text = item.get("text")
        source = item.get("source_message_id")
        if not isinstance(text, str) or text == "" or text in seen:
            continue
        if source != question_id:
            continue
        seen.add(text)
        found.append(
            ContextConstraint(
                text=text,
                source_message_id=question_id,
            )
        )
    return found


def _norms(
    payload: AnswerPayload,
    answer_id: str,
    question: Message,
) -> list[ContextNorm]:
    by_id = {item.evidence_id: item for item in payload.evidence}
    norms: list[ContextNorm] = []
    seen: set[str] = set()
    for citation in payload.citations:
        evidence = by_id.get(citation.evidence_id)
        if evidence is None:
            continue
        norms.append(
            ContextNorm(
                designation=citation.designation,
                source_message_id=answer_id,
                document_id=evidence.document_id,
                version_id=evidence.version_id,
                element_id=evidence.element_id,
                printed_path=citation.printed_path,
            )
        )
        seen.add(citation.designation)
    for name in designations(question.text):
        if name in seen:
            continue
        seen.add(name)
        norms.append(
            ContextNorm(
                designation=name,
                source_message_id=question.message_id,
            )
        )
    return norms


def _gaps(
    payload: AnswerPayload,
    answer_id: str,
) -> list[ContextOpenQuestion]:
    return [
        ContextOpenQuestion(
            description=item.description,
            source_message_id=answer_id,
        )
        for item in payload.gaps
    ]


def _merge_parameters(
    previous: Sequence[ContextParameter],
    new: Sequence[ContextParameter],
    limit: int,
) -> list[ContextParameter]:
    ordered = list(previous)
    index = {item.name: pos for pos, item in enumerate(ordered)}
    for item in new:
        pos = index.get(item.name)
        if pos is None:
            index[item.name] = len(ordered)
            ordered.append(item)
            continue
        ordered[pos] = item
    if len(ordered) <= limit:
        return ordered
    return ordered[-limit:]


def _keep_latest[T](
    previous: Sequence[T],
    new: Sequence[T],
    limit: int,
    key: Callable[[T], object],
) -> list[T]:
    ordered = list(previous) + list(new)
    seen: set[object] = set()
    kept_rev: list[T] = []
    for item in reversed(ordered):
        marker = key(item)
        if marker in seen:
            continue
        seen.add(marker)
        kept_rev.append(item)
    kept = list(reversed(kept_rev))
    if len(kept) <= limit:
        return kept
    return kept[-limit:]


def _norm_key(
    item: ContextNorm,
) -> tuple[str, str | None, str | None, str | None, str | None]:
    return (
        item.designation,
        item.document_id,
        item.version_id,
        item.element_id,
        item.printed_path,
    )


def _constraint_key(item: ContextConstraint) -> str:
    return item.text


def _open_key(item: ContextOpenQuestion) -> str:
    return item.description
