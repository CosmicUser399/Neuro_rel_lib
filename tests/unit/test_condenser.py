"""Query Condenser: аспекты, переформулировка и запасной разбор."""

from __future__ import annotations

from pathlib import Path

import yaml

from neuro_reliability.llm.parse_query_aspects import parse_query_aspects
from neuro_reliability.query.condenser import condense
from neuro_reliability.query.contracts import QueryRequest

_ROOT = Path(__file__).resolve().parents[2]


class _Fail:
    def complete(self, **_kwargs: object) -> str:
        raise RuntimeError("модель недоступна")


class _Text:
    def __init__(self, raw: str) -> None:
        self.raw = raw

    def complete(self, **_kwargs: object) -> str:
        return self.raw


def test_gq01_gq02_gq05_extract_addresses() -> None:
    first = _local("GQ-01")
    blob = _blob(first)
    assert len(first.subqueries) == 3
    assert "5.4.2" in blob
    assert "ГОСТ Р СИНТ-01" in blob
    assert "СИНТ-ФЗ-02" in blob
    assert "16" in blob
    assert "лопаток" in blob or "усталости" in blob
    second = _blob(_local("GQ-02"))
    assert "16_1" in second
    assert "2_1" in second
    assert "СИНТ-ФЗ-02" in second
    third = _blob(_local("GQ-05")).casefold()
    assert "гост р синт-01" in third
    assert "изменение" in third
    assert "2032" in third
    assert "май" in third


def test_gq13_and_gq16_keep_card_context() -> None:
    expanded = _local("GQ-13")
    text = expanded.condensed_question
    assert "ГОСТ Р СИНТ-01" in text
    assert "5.4.2" in text
    assert "редакция V0" in text or "редакции V0" in text
    assert expanded.answered_in_history is None
    follow = _local("GQ-16")
    folded = follow.condensed_question.casefold()
    assert "синт-фз-02" in folded
    assert "800" in follow.condensed_question


def test_gq17_does_not_keep_previous_topic() -> None:
    result = condense(_request("GQ-17"), _Fail())
    text = _blob(result.query).casefold()
    assert "synthetic iso 03" in text
    assert "синтин-7" not in text
    assert "800" not in text
    assert "синт-фз-02" not in text


def test_sticky_model_is_replaced_by_local_draft() -> None:
    raw = """
    {
      "condensed_question": "Класс Синтин-7 при 800 т по СИНТ-ФЗ-02",
      "answered_in_history": null,
      "subqueries": [
        {
          "aspect": "Синтин-7",
          "semantic_query": "СИНТ-ФЗ-02 800",
          "lexical_terms": ["Синтин-7"]
        }
      ]
    }
    """
    result = condense(_request("GQ-17"), _Text(raw))
    assert result.events == ("condenser:llm",)
    text = _blob(result.query).casefold()
    assert "синтин-7" not in text
    assert "synthetic iso 03" in text


def test_fenced_aspects_match_v2_parser() -> None:
    raw = "```json\n[\"Альфа\", \"Бета\", \"Альфа\"]\n```"
    result = condense(_request("GQ-02"), _Text(raw))
    expected = parse_query_aspects(raw, _item("GQ-02")["question"])
    assert [item.aspect for item in result.query.subqueries] == expected
    assert result.events == ("condenser:parsed_aspects",)


def test_gq15_points_at_earlier_answer() -> None:
    result = _local("GQ-15")
    assert result.answered_in_history == "m-gq15-a1"


def test_llm_failure_records_trace_event() -> None:
    result = condense(_request("GQ-02"), _Fail())
    assert result.events == ("condenser:fallback:llm",)
    assert "Не отвечай" in result.instructions
    assert "Ревизия:" not in result.instructions


def _local(question_id: str):
    return condense(_request(question_id), _Fail()).query


def _blob(query) -> str:
    parts = [query.condensed_question]
    for item in query.subqueries:
        parts.append(item.aspect)
        parts.append(item.semantic_query)
        parts.extend(item.lexical_terms)
    return " ".join(parts)


def _request(question_id: str) -> QueryRequest:
    item = _item(question_id)
    pairs = item.get("preceding_pairs") or []
    limit = int(item.get("recent_pairs_limit") or 2)
    selected = pairs[-limit:]
    card = _card(item)
    pair_rows = [
        {
            "question_message_id": pair["question_message_id"],
            "answer_message_id": pair["answer_message_id"],
            "question_text": pair["question"],
            "answer_text": pair["answer"],
        }
        for pair in selected
    ]
    ids = [
        value
        for pair in pair_rows
        for value in (
            pair["question_message_id"],
            pair["answer_message_id"],
        )
    ]
    scope: dict[str, object] = {
        "mode": "documents",
        "requested_document_ids": ["D1"],
        "admitted_document_ids": ["D1"],
        "corpus_snapshot_id": "CS1",
        "user_id": "user-a",
        "recent_pair_message_ids": ids,
    }
    payload: dict[str, object] = {
        "request_id": "QR1",
        "question": item["question"],
        "query_scope": scope,
        "recent_pairs": pair_rows,
    }
    if card is not None:
        scope["context_card_revision"] = card["revision"]
        payload["context_card"] = card
    return QueryRequest.model_validate(payload)


def _card(item: dict[str, object]) -> dict[str, object] | None:
    expected = item.get("expected_context_card")
    if not isinstance(expected, dict):
        return None
    norms = []
    for norm in expected.get("norms") or []:
        if not isinstance(norm, dict):
            continue
        norms.append(
            {
                "designation": norm["designation"],
                "printed_path": norm.get("printed_path"),
                "source_message_id": norm["source_message_id"],
            }
        )
    parameters = []
    for param in expected.get("parameters") or []:
        if not isinstance(param, dict):
            continue
        parameters.append(
            {
                "name": param["name"],
                "value": param["value"],
                "source_message_id": param["source_message_id"],
            }
        )
    boundary = "M0"
    if norms:
        boundary = str(norms[-1]["source_message_id"])
    elif parameters:
        boundary = str(parameters[-1]["source_message_id"])
    return {
        "chat_id": "CH1",
        "revision": 1,
        "boundary_message_id": boundary,
        "schema_version": "context-card-1",
        "norms": norms,
        "parameters": parameters,
        "extractor_version": "context_card_extract_v1",
        "created_at": "2026-12-08T10:02:00Z",
    }


def _item(question_id: str) -> dict[str, object]:
    document = yaml.safe_load(
        (_ROOT / "fixtures" / "golden" / "questions.yaml").read_text(
            encoding="utf-8"
        )
    )
    for item in document["questions"]:
        if item["id"] == question_id:
            return item
    raise AssertionError(question_id)
