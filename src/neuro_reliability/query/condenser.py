"""Query Condenser: карточка, две пары и новый вопрос.

Сбой модели оставляет один локальный разбор и событие
трассы. В v3 у аспекта одна смысловая формулировка.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass

from neuro_reliability.chat.context_card import ContextCard
from neuro_reliability.llm.parse_query_aspects import parse_query_aspects
from neuro_reliability.llm.responses import ResponsesError
from neuro_reliability.llm.responses import TextCompleter
from neuro_reliability.query.contracts import CondensedQuery
from neuro_reliability.query.contracts import QueryRequest
from neuro_reliability.query.contracts import RecentPair
from neuro_reliability.query.contracts import SubQuery
from neuro_reliability.query.mentions import designations
from neuro_reliability.query.mentions import edition_phrase
from neuro_reliability.query.mentions import has_number
from neuro_reliability.query.mentions import lexical_terms
from neuro_reliability.query.mentions import numbers
from neuro_reliability.query.mentions import split_aspects
from neuro_reliability.query.prompts import condenser_user_text
from neuro_reliability.query.prompts import load_instruction

logger = logging.getLogger(__name__)

_SCHEMA: dict[str, object] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "condensed_question": {"type": "string"},
        "answered_in_history": {"type": ["string", "null"]},
        "subqueries": {
            "type": "array",
            "minItems": 1,
            "maxItems": 5,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "aspect": {"type": "string"},
                    "semantic_query": {"type": "string"},
                    "lexical_terms": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                },
                "required": [
                    "aspect",
                    "semantic_query",
                    "lexical_terms",
                ],
            },
        },
    },
    "required": [
        "condensed_question",
        "answered_in_history",
        "subqueries",
    ],
}


@dataclass(frozen=True, slots=True)
class CondenseResult:
    """Формулировка поиска и события трассы."""

    query: CondensedQuery
    events: tuple[str, ...]
    instructions: str
    user_text: str


def condense(
    request: QueryRequest,
    completer: TextCompleter,
    *,
    max_subqueries: int = 5,
) -> CondenseResult:
    """Собрать CondensedQuery одним вызовом или локальным разбором."""
    instructions = load_instruction("condense_v1.txt")
    user_text = condenser_user_text(request)
    draft = _local_query(request, max_subqueries)
    forbidden = _forbidden_tokens(request)
    try:
        raw = completer.complete(
            instructions=instructions,
            user_text=user_text,
            schema_name="condensed_query",
            schema=_SCHEMA,
        )
    except (
        OSError,
        ResponsesError,
        RuntimeError,
        TypeError,
        ValueError,
    ):
        logger.warning("конденсатор перешёл на локальный разбор")
        return CondenseResult(
            draft,
            ("condenser:fallback:llm",),
            instructions,
            user_text,
        )
    parsed, event = _from_model(
        raw,
        request,
        draft,
        max_subqueries,
        forbidden,
    )
    return CondenseResult(parsed, (event,), instructions, user_text)


def _local_query(
    request: QueryRequest,
    max_subqueries: int,
) -> CondensedQuery:
    card = request.context_card
    history = _history_designations(card, request.recent_pairs)
    own = designations(request.question)
    imported = _import_context(own, history)
    condensed, suffix = _expand(request, imported)
    aspects = split_aspects(request.question, max_subqueries)
    if imported:
        aspects = _with_context(aspects, condensed, suffix)
    answered = _remembered(request, imported)
    return _build(condensed, aspects, answered)


def _from_model(
    raw: str,
    request: QueryRequest,
    draft: CondensedQuery,
    max_subqueries: int,
    forbidden: Sequence[str],
) -> tuple[CondensedQuery, str]:
    payload = _object(raw)
    if payload is None:
        aspects = parse_query_aspects(
            raw,
            request.question,
            max_queries=max_subqueries,
        )
        query = _build(
            draft.condensed_question,
            aspects,
            draft.answered_in_history,
        )
        guarded = _guard(query, draft, forbidden)
        return guarded, "condenser:parsed_aspects"
    question = _text(payload.get("condensed_question"))
    rows = payload.get("subqueries")
    if not question or not isinstance(rows, list) or not rows:
        return draft, "condenser:fallback:schema"
    aspects: list[str] = []
    terms: list[list[str]] = []
    semantics: list[str] = []
    for row in rows[:max_subqueries]:
        if not isinstance(row, dict):
            continue
        aspect = _text(row.get("aspect"))
        semantic = _text(row.get("semantic_query")) or aspect
        if not aspect or not semantic:
            continue
        aspects.append(aspect)
        semantics.append(semantic)
        lexical = row.get("lexical_terms")
        if isinstance(lexical, list):
            terms.append([str(item) for item in lexical if str(item)])
        else:
            terms.append([])
    if not aspects:
        return draft, "condenser:fallback:schema"
    answered = _accepted_history(
        payload.get("answered_in_history"),
        request,
        draft.answered_in_history,
    )
    query = _build_semantic(
        question,
        aspects,
        semantics,
        terms,
        answered,
    )
    guarded = _guard(query, draft, forbidden)
    return guarded, "condenser:llm"


def _guard(
    query: CondensedQuery,
    draft: CondensedQuery,
    forbidden: Sequence[str],
) -> CondensedQuery:
    """Не переносить прошлую тему, если вопрос уже о другом."""
    if _contains_forbidden(query, forbidden):
        return draft
    return _merge_terms(query, draft)


def _contains_forbidden(
    query: CondensedQuery,
    forbidden: Sequence[str],
) -> bool:
    parts = [query.condensed_question]
    for item in query.subqueries:
        parts.append(item.aspect)
        parts.append(item.semantic_query)
    folded = " ".join(parts).casefold()
    for token in forbidden:
        if len(token) >= 3 and token.casefold() in folded:
            return True
    return False


def _merge_terms(
    primary: CondensedQuery,
    extra: CondensedQuery,
) -> CondensedQuery:
    rows: list[SubQuery] = []
    for index, item in enumerate(primary.subqueries):
        terms = list(item.lexical_terms)
        if index < len(extra.subqueries):
            terms.extend(extra.subqueries[index].lexical_terms)
        lexical = lexical_terms(" ".join(terms))
        if not lexical:
            lexical = list(item.lexical_terms) or [item.aspect]
        rows.append(
            item.model_copy(update={"lexical_terms": lexical[:12]})
        )
    return primary.model_copy(update={"subqueries": rows})


def _build(
    condensed: str,
    aspects: Sequence[str],
    answered: str | None,
) -> CondensedQuery:
    rows: list[SubQuery] = []
    for index, aspect in enumerate(aspects[:5]):
        semantic = aspect
        if index == 0 and condensed not in aspect:
            semantic = condensed
        terms = lexical_terms(f"{aspect} {semantic}")
        rows.append(
            SubQuery(
                subquery_id=f"SQ{index + 1}",
                order_index=index,
                aspect=aspect,
                semantic_query=semantic,
                lexical_terms=terms or [aspect],
            )
        )
    return _condensed(condensed, rows, answered)


def _build_semantic(
    condensed: str,
    aspects: Sequence[str],
    semantics: Sequence[str],
    terms: Sequence[Sequence[str]],
    answered: str | None,
) -> CondensedQuery:
    rows: list[SubQuery] = []
    for index, aspect in enumerate(aspects):
        lexical = lexical_terms(
            " ".join(terms[index]) + " " + aspect
        )
        rows.append(
            SubQuery(
                subquery_id=f"SQ{index + 1}",
                order_index=index,
                aspect=aspect,
                semantic_query=semantics[index],
                lexical_terms=lexical or [aspect],
            )
        )
    return _condensed(condensed, rows, answered)


def _condensed(
    condensed: str,
    rows: list[SubQuery],
    answered: str | None,
) -> CondensedQuery:
    if answered is None:
        return CondensedQuery(
            condensed_question=condensed,
            subqueries=rows,
        )
    return CondensedQuery(
        condensed_question=condensed,
        subqueries=rows,
        answered_in_history=answered,
    )


def _expand(request: QueryRequest, imported: bool) -> tuple[str, str]:
    question = " ".join(request.question.split())
    if not imported:
        return question, ""
    suffix = _suffix(request)
    if not suffix:
        return question, ""
    return f"{question} {suffix}".strip(), suffix


def _suffix(request: QueryRequest) -> str:
    card = request.context_card
    bits: list[str] = []
    designation = _latest_designation(card, request.recent_pairs)
    path = _latest_path(card, request.recent_pairs)
    folded = request.question.casefold()
    if designation and designation.casefold() not in folded:
        bits.append(designation)
    if path and not _path_covered(request.question, path):
        bits.append(path)
    phrase = edition_phrase(request.question)
    if phrase is None:
        card_edition = _card_edition(card)
        if card_edition is not None:
            bits.append(card_edition)
    if card is not None:
        for item in card.parameters:
            if item.value.casefold() not in request.question.casefold():
                bits.append(item.value)
    return " ".join(bits)


def _with_context(
    aspects: list[str],
    condensed: str,
    suffix: str,
) -> list[str]:
    if len(aspects) == 1:
        return [condensed]
    if not suffix:
        return aspects
    return [f"{item} {suffix}".strip() for item in aspects]


def _import_context(own: Sequence[str], history: Sequence[str]) -> bool:
    if not own:
        return True
    known = {item.casefold() for item in history}
    return all(item.casefold() in known for item in own)


def _history_designations(
    card: ContextCard | None,
    pairs: Sequence[RecentPair],
) -> list[str]:
    texts: list[str] = []
    if card is not None:
        texts.extend(item.designation for item in card.norms)
    for pair in pairs:
        texts.append(pair.question_text)
    found: list[str] = []
    for text in texts:
        for item in designations(text):
            if item not in found:
                found.append(item)
    if card is not None:
        for norm in card.norms:
            if norm.designation not in found:
                found.append(norm.designation)
    return found


def _forbidden_tokens(request: QueryRequest) -> list[str]:
    card = request.context_card
    history = _history_designations(card, request.recent_pairs)
    own = designations(request.question)
    if _import_context(own, history):
        return []
    banned: list[str] = []
    for item in history:
        if item.casefold() not in request.question.casefold():
            banned.append(item)
    if card is None:
        return banned
    for item in card.parameters:
        banned.append(item.value)
        banned.extend(
            token for token in item.value.split() if len(token) >= 3
        )
    return banned


def _remembered(request: QueryRequest, imported: bool) -> str | None:
    if not imported or edition_phrase(request.question) is not None:
        return None
    if "напомни" not in request.question.casefold():
        return None
    asked = numbers(request.question)
    if not asked:
        return None
    card = request.context_card
    if card is not None:
        for norm in reversed(card.norms):
            path = norm.printed_path or ""
            if all(has_number(path, number) for number in asked):
                return norm.source_message_id
    for pair in reversed(request.recent_pairs):
        if all(
            has_number(pair.question_text, number) for number in asked
        ):
            return pair.answer_message_id
    return None


def _accepted_history(
    value: object,
    request: QueryRequest,
    local: str | None,
) -> str | None:
    if local is not None:
        return local
    if not isinstance(value, str) or value == "":
        return None
    known = {
        pair.answer_message_id for pair in request.recent_pairs
    }
    card = request.context_card
    if card is not None:
        known.update(item.source_message_id for item in card.norms)
    if value in known:
        return value
    return None


def _latest_designation(
    card: ContextCard | None,
    pairs: Sequence[RecentPair],
) -> str | None:
    if card is not None and card.norms:
        return card.norms[-1].designation
    for pair in reversed(pairs):
        found = designations(pair.question_text)
        if found:
            return found[-1]
    return None


def _latest_path(
    card: ContextCard | None,
    pairs: Sequence[RecentPair],
) -> str | None:
    if card is not None:
        for norm in reversed(card.norms):
            if norm.printed_path is not None:
                return norm.printed_path
    for pair in reversed(pairs):
        nums = numbers(pair.question_text)
        if nums:
            return " ".join(nums)
    return None


def _card_edition(card: ContextCard | None) -> str | None:
    if card is None:
        return None
    for norm in reversed(card.norms):
        path = norm.printed_path or ""
        phrase = edition_phrase(norm.designation + " " + path)
        if phrase is not None:
            return phrase
    return None


def _path_covered(question: str, path: str) -> bool:
    asked = numbers(path)
    if not asked:
        return path.casefold() in question.casefold()
    return all(has_number(question, number) for number in asked)


def _object(raw: str) -> Mapping[str, object] | None:
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if isinstance(payload, dict):
        return payload
    return None


def _text(value: object) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())
