"""Чтение контрольной выборки и запроса к сервису."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from neuro_reliability.chat.context_card import ContextCard
from neuro_reliability.chat.context_card import ContextNorm
from neuro_reliability.chat.context_card import ContextParameter
from neuro_reliability.chat.extract import EXTRACTOR_VERSION
from neuro_reliability.chat.extract import SCHEMA_VERSION
from neuro_reliability.query.catalog import SnapshotCatalog
from neuro_reliability.query.contracts import QueryRequest

_S001 = {
    "multi_document": "междокументные",
    "exact_address": "нормативные",
    "deep_numbering": "нормативные",
    "edition": "версионные",
    "applicability_date": "версионные",
    "table": "табличные",
    "status_conflict": "версионные",
    "insufficient_evidence": "нормативные",
    "outside_selection": "междокументные",
    "unresolved_reference": "нормативные",
    "english": "нормативные",
    "annex_clause": "нормативные",
    "clarification": "комплексные",
    "appendix_clause": "нормативные",
    "history": "комплексные",
    "parameters": "комплексные",
    "topic_change": "комплексные",
}
_WHEN = "2026-12-10T12:00:00Z"


def load_questions(path: Path) -> list[dict[str, Any]]:
    """Прочитать questions.yaml. Категория S001 дописывается рядом."""
    parsed = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(parsed, dict):
        raise ValueError("выборка должна быть объектом")
    rows = parsed.get("questions")
    if not isinstance(rows, list) or not rows:
        raise ValueError("в выборке нет вопросов")
    questions: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str):
            raise ValueError("вопрос выборки без id")
        copied = dict(row)
        category = str(row.get("category") or "")
        copied["s001"] = _S001.get(category, "комплексные")
        questions.append(copied)
    return questions


def build_request(
    question: dict[str, Any],
    catalog: SnapshotCatalog,
    *,
    user_id: str,
) -> QueryRequest:
    """Собрать запрос: выбор, две последние пары и карточку эталона."""
    by_name = {
        item.designation: item.document_id
        for item in catalog.entries(user_id)
    }
    requested = [
        by_name[str(item["designation"])]
        for item in _rows(question.get("selection"))
    ]
    limit = int(question.get("recent_pairs_limit") or 2)
    pairs = _rows(question.get("preceding_pairs"))[-limit:]
    recent: list[dict[str, str]] = []
    pair_ids: list[str] = []
    for pair in pairs:
        question_id = str(pair["question_message_id"])
        answer_id = str(pair["answer_message_id"])
        recent.append(
            {
                "question_message_id": question_id,
                "answer_message_id": answer_id,
                "question_text": _text(pair.get("question")),
                "answer_text": _text(pair.get("answer")),
            }
        )
        pair_ids.extend((question_id, answer_id))
    card = _card(question, by_name, pairs)
    scope: dict[str, object] = {
        "mode": "documents",
        "requested_document_ids": requested,
        "admitted_document_ids": requested,
        "corpus_snapshot_id": catalog.corpus_snapshot_id(),
        "user_id": user_id,
        "recent_pair_message_ids": pair_ids,
    }
    body: dict[str, object] = {
        "request_id": str(question["id"]),
        "question": _text(question.get("question")),
        "query_scope": scope,
        "recent_pairs": recent,
    }
    if card is not None:
        scope["context_card_revision"] = card.revision
        body["context_card"] = card.model_dump(
            mode="json",
            exclude_none=True,
        )
    return QueryRequest.model_validate(body)


def _card(
    question: dict[str, Any],
    by_name: dict[str, str],
    pairs: list[dict[str, Any]],
) -> ContextCard | None:
    raw = question.get("expected_context_card")
    if not isinstance(raw, dict) or not pairs:
        return None
    boundary = str(pairs[-1]["answer_message_id"])
    norms = [
        ContextNorm.model_validate(_norm(item, by_name))
        for item in _rows(raw.get("norms"))
    ]
    parameters = [
        ContextParameter.model_validate(_parameter(item))
        for item in _rows(raw.get("parameters"))
    ]
    return ContextCard(
        chat_id="eval",
        revision=1,
        boundary_message_id=boundary,
        schema_version=SCHEMA_VERSION,
        norms=norms,
        parameters=parameters,
        extractor_version=EXTRACTOR_VERSION,
        created_at=_WHEN,
    )


def _rows(value: object) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _text(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("в выборке пустой текст")
    return " ".join(value.split())


def _norm(
    item: dict[str, Any],
    by_name: dict[str, str],
) -> dict[str, str]:
    body = {
        "designation": str(item["designation"]),
        "source_message_id": str(item["source_message_id"]),
    }
    document_id = by_name.get(str(item["designation"]))
    if document_id is not None:
        body["document_id"] = document_id
    printed = item.get("printed_path")
    if isinstance(printed, str) and printed != "":
        body["printed_path"] = printed
    return body


def _parameter(item: dict[str, Any]) -> dict[str, str]:
    body = {
        "name": str(item["name"]),
        "value": str(item["value"]),
        "source_message_id": str(item["source_message_id"]),
    }
    unit = item.get("unit")
    if isinstance(unit, str) and unit != "":
        body["unit"] = unit
    return body
