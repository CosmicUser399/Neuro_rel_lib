"""Контракты QueryRequest, ответа и сборки контекста."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from neuro_reliability.chat.context_card import ContextCard
from neuro_reliability.chat.contracts import Message
from neuro_reliability.query.assemble import assemble_query_request
from neuro_reliability.query.contracts import AnswerPayload
from neuro_reliability.query.contracts import EmptyAdmission
from neuro_reliability.query.contracts import QueryRequest
from neuro_reliability.query.contracts import QueryScope
from neuro_reliability.query.contracts import ensure_answer_in_scope
from neuro_reliability.query.contracts import ensure_executable


def _scope(**extra: object) -> dict[str, object]:
    data: dict[str, object] = {
        "mode": "documents",
        "requested_document_ids": ["D1"],
        "admitted_document_ids": ["D1"],
        "corpus_snapshot_id": "CS1",
        "user_id": "user-a",
    }
    data.update(extra)
    return data


def _condensed() -> dict[str, object]:
    return {
        "condensed_question": (
            "Какой класс ОПО для аммиака массой 30 т?"
        ),
        "subqueries": [
            {
                "subquery_id": "SQ1",
                "order_index": 0,
                "aspect": "класс опасности аммиака",
                "semantic_query": (
                    "класс опасности аммиака при массе 30 т"
                ),
                "lexical_terms": ["аммиак", "30 т"],
            }
        ],
    }


def _versions() -> dict[str, object]:
    return {
        "scope_id": "VS1",
        "groups": [
            {
                "group_id": "VG1",
                "label": "на июнь 2032",
                "basis": "explicit_date",
                "members": [
                    {"document_id": "D1", "version_id": "V1"}
                ],
            }
        ],
        "warnings": ["редакция не названа"],
    }


def _evidence() -> dict[str, object]:
    return {
        "evidence_id": "EV1",
        "subquery_id": "SQ1",
        "document_id": "D1",
        "version_id": "V1",
        "snapshot_id": "S1",
        "language": "ru",
        "element_id": "E1",
        "source_locations": ["L10"],
        "quote": "…- См.",
        "spans": [{"segment_index": 0, "start": 0, "end": 6}],
        "role": "limitation",
    }


def _payload(**extra: object) -> dict[str, object]:
    data: dict[str, object] = {
        "answer_id": "AN1",
        "status": "partial",
        "condensed_query": _condensed(),
        "version_scope": _versions(),
        "corpus_snapshot_id": "CS1",
        "evidence": [_evidence()],
        "claims": [
            {
                "claim_id": "CL1",
                "subquery_id": "SQ1",
                "statement": (
                    "При массе 30 т применяется порог таблицы 2."
                ),
                "claim_kind": "direct_requirement",
                "conditions": "при массе аммиака 30 т",
                "supporting_evidence_ids": ["EV1"],
            }
        ],
        "citations": [
            {
                "citation_id": "CIT1",
                "evidence_id": "EV1",
                "designation": "ГОСТ Р СИНТ-01",
                "edition_label": "Редакция 2",
                "printed_path": "статья 16_1, пункт 2_1",
                "locator_label": "производный текст, символы [0,6)",
            }
        ],
        "sections": [
            {
                "kind": "summary",
                "text": "Кратко: порог берётся из таблицы 2.",
                "claim_ids": ["CL1"],
            }
        ],
        "gaps": [
            {
                "gap_id": "GP1",
                "subquery_id": "SQ1",
                "reason": "no_evidence",
                "description": (
                    "Порог для второго класса "
                    "в выбранных документах не найден."
                ),
            }
        ],
    }
    data.update(extra)
    return data


def _card(revision: int = 1) -> dict[str, object]:
    return {
        "chat_id": "CH1",
        "revision": revision,
        "boundary_message_id": "M2",
        "schema_version": "context-card-1",
        "norms": [
            {
                "designation": "ГОСТ Р СИНТ-01",
                "document_id": "D1",
                "version_id": "V1",
                "element_id": "E1",
                "printed_path": "статья 4, пункт 3",
                "source_message_id": "M2",
            }
        ],
        "parameters": [
            {
                "name": "вещество",
                "value": "аммиак",
                "unit": "т",
                "source_message_id": "M1",
            }
        ],
        "constraints": [
            {
                "text": "только для ОПО III класса",
                "source_message_id": "M1",
            }
        ],
        "open_questions": [
            {
                "description": "Порог для второго класса не найден.",
                "source_message_id": "M2",
            }
        ],
        "extractor_version": "context_card_extract_v1",
        "created_at": "2026-12-08T10:02:00Z",
    }


def _request(
    *,
    card: dict[str, object] | None = None,
    pairs: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    pair_list = [] if pairs is None else pairs
    ids: list[str] = []
    for pair in pair_list:
        ids.append(str(pair["question_message_id"]))
        ids.append(str(pair["answer_message_id"]))
    scope = _scope(recent_pair_message_ids=ids)
    if card is not None:
        scope["context_card_revision"] = card["revision"]
    data: dict[str, object] = {
        "request_id": "QR1",
        "question": "А для второго класса?",
        "query_scope": scope,
        "recent_pairs": pair_list,
    }
    if card is not None:
        data["context_card"] = card
    return data


def _question(
    message_id: str,
    text: str,
    created_at: str,
) -> Message:
    return Message.model_validate(
        {
            "message_id": message_id,
            "chat_id": "CH1",
            "thread": "main",
            "role": "user",
            "kind": "question",
            "text": text,
            "status": "confirmed",
            "client_operation_id": f"op-{message_id}",
            "created_at": created_at,
        }
    )


def _answer(
    message_id: str,
    reply_to: str,
    text: str,
    created_at: str,
    status: str = "complete",
) -> Message:
    data: dict[str, object] = {
        "message_id": message_id,
        "chat_id": "CH1",
        "thread": "main",
        "role": "assistant",
        "kind": "answer",
        "text": text,
        "status": status,
        "client_operation_id": f"op-{reply_to}",
        "created_at": created_at,
        "reply_to": reply_to,
        "query_scope": _scope(),
    }
    if status in {"complete", "partial", "abstained"}:
        data["answer_id"] = f"AN-{message_id}"
    return Message.model_validate(data)


def test_dictionary_examples_round_trip() -> None:
    request = QueryRequest.model_validate(
        _request(card=_card(), pairs=[_pair("M1", "M2")])
    )
    payload = AnswerPayload.model_validate(_payload())
    again = QueryRequest.model_validate(
        request.model_dump(exclude_none=True)
    )
    restored = AnswerPayload.model_validate(
        payload.model_dump(exclude_none=True)
    )
    assert again.context_card is not None
    assert again.context_card.revision == 1
    assert again.query_scope.context_card_revision == 1
    assert again.recent_pairs[0].question_text.startswith("Какой")
    assert restored.status == "partial"
    assert restored.citations[0].evidence_id == "EV1"
    assert len("…- См.") == 6


def test_request_rejects_null_extra_and_context_drift() -> None:
    payload = _request()
    payload["question"] = None
    with pytest.raises(ValidationError, match="явный null"):
        QueryRequest.model_validate(payload)
    foreign = _request()
    foreign["note"] = "лишнее"
    with pytest.raises(ValidationError):
        QueryRequest.model_validate(foreign)
    drifted = _request(card=_card(revision=2))
    scope = drifted["query_scope"]
    assert isinstance(scope, dict)
    scope["context_card_revision"] = 1
    with pytest.raises(ValidationError, match="ревизия карточки"):
        QueryRequest.model_validate(drifted)


def test_scope_and_pair_limits() -> None:
    with pytest.raises(ValidationError):
        QueryScope.model_validate(
            _scope(
                mode="all_available",
                requested_document_ids=["D1"],
                admitted_document_ids=["D1"],
            )
        )
    with pytest.raises(ValidationError, match="вне выбора"):
        QueryScope.model_validate(
            _scope(admitted_document_ids=["D1", "D2"])
        )
    with pytest.raises(ValidationError, match="пары идентификаторов"):
        QueryScope.model_validate(
            _scope(recent_pair_message_ids=["M1"])
        )
    pairs = [_pair("M1", "M2"), _pair("M3", "M4"), _pair("M5", "M6")]
    with pytest.raises(ValidationError):
        QueryRequest.model_validate(_request(pairs=pairs))
    with pytest.raises(EmptyAdmission):
        ensure_executable(
            QueryScope.model_validate(
                _scope(admitted_document_ids=[])
            )
        )


def test_answer_rejects_broken_citation_edition_and_order() -> None:
    foreign = _payload()
    citations = foreign["citations"]
    assert isinstance(citations, list)
    citations[0]["evidence_id"] = "EV-other"
    with pytest.raises(ValidationError, match="чужое Evidence"):
        AnswerPayload.model_validate(foreign)
    wrong_edition = _payload()
    evidence = wrong_edition["evidence"]
    assert isinstance(evidence, list)
    evidence[0]["version_id"] = "V0"
    with pytest.raises(ValidationError, match="VersionScope"):
        AnswerPayload.model_validate(wrong_edition)
    two_editions = _versions()
    groups = two_editions["groups"]
    assert isinstance(groups, list)
    members = groups[0]["members"]
    members.append({"document_id": "D1", "version_id": "V0"})
    with pytest.raises(ValidationError, match="members"):
        AnswerPayload.model_validate(
            _payload(version_scope=two_editions)
        )
    swapped = _payload()
    sections = swapped["sections"]
    assert isinstance(sections, list)
    sections.insert(
        0,
        {
            "kind": "requirements",
            "text": "Требование.",
            "claim_ids": ["CL1"],
        },
    )
    sections.append(sections.pop(0))
    # summary then requirements is valid; reverse it.
    sections.reverse()
    with pytest.raises(ValidationError, match="порядок шаблона"):
        AnswerPayload.model_validate(swapped)
    aspects = _condensed()
    subqueries = aspects["subqueries"]
    assert isinstance(subqueries, list)
    subqueries.extend(
        {
            "subquery_id": f"SQ{index}",
            "order_index": index - 1,
            "aspect": f"аспект {index}",
            "semantic_query": f"формулировка {index}",
        }
        for index in range(2, 7)
    )
    with pytest.raises(ValidationError):
        AnswerPayload.model_validate(
            _payload(condensed_query=aspects)
        )


def test_clarification_is_reserved_on_the_payload() -> None:
    payload = AnswerPayload.model_validate(
        {
            "answer_id": "AN9",
            "status": "clarification",
            "condensed_query": _condensed(),
            "version_scope": _versions(),
            "corpus_snapshot_id": "CS1",
        }
    )
    assert payload.status == "clarification"


def test_answer_must_stay_inside_admission() -> None:
    scope = QueryScope.model_validate(_scope())
    payload = AnswerPayload.model_validate(_payload())
    ensure_answer_in_scope(scope, payload)
    outside = payload.model_copy(deep=True)
    outside.evidence[0].document_id = "D2"
    with pytest.raises(ValidationError):
        # Копия с чужим документом не проходит VersionScope.
        AnswerPayload.model_validate(
            outside.model_dump(exclude_none=True)
        )
    admitted = QueryScope.model_validate(
        _scope(
            requested_document_ids=["D1", "D2"],
            admitted_document_ids=["D1"],
        )
    )
    leaked = _payload()
    evidence = leaked["evidence"]
    assert isinstance(evidence, list)
    evidence[0]["document_id"] = "D2"
    evidence[0]["version_id"] = "V9"
    versions = _versions()
    groups = versions["groups"]
    assert isinstance(groups, list)
    groups[0]["members"] = [
        {"document_id": "D2", "version_id": "V9"}
    ]
    leaked["version_scope"] = versions
    payload_d2 = AnswerPayload.model_validate(leaked)
    with pytest.raises(ValueError, match="admitted_document_ids"):
        ensure_answer_in_scope(admitted, payload_d2)


def test_recent_pairs_follow_ch07() -> None:
    history = [
        _question("M1", "первый", "2026-12-08T10:00:01Z"),
        _answer("M2", "M1", "ответ 1", "2026-12-08T10:00:02Z"),
        _question("M3", "второй", "2026-12-08T10:00:03Z"),
        _answer(
            "M4",
            "M3",
            "сбой",
            "2026-12-08T10:00:04Z",
            status="failed",
        ),
        _question("M5", "третий", "2026-12-08T10:00:05Z"),
        _answer(
            "M6",
            "M5",
            "ответ 3",
            "2026-12-08T10:00:06Z",
            status="partial",
        ),
        _question("M7", "четвёртый", "2026-12-08T10:00:07Z"),
        _answer("M8", "M7", "ответ 4", "2026-12-08T10:00:08Z"),
        Message.model_validate(
            {
                "message_id": "M9",
                "chat_id": "CH1",
                "thread": "side",
                "role": "user",
                "kind": "side_question",
                "text": "уточни",
                "status": "confirmed",
                "client_operation_id": "op-side",
                "created_at": "2026-12-08T10:00:09Z",
                "boundary_message_id": "M2",
                "message_refs": ["M2"],
            }
        ),
    ]
    card = ContextCard.model_validate(_card())
    request = assemble_query_request(
        request_id="QR1",
        question="А для второго класса?",
        mode="documents",
        requested_document_ids=["D1"],
        admitted_document_ids=["D1"],
        corpus_snapshot_id="CS1",
        user_id="user-a",
        history=history,
        context_card=card,
    )
    assert request.context_card is not None
    assert request.context_card.revision == 1
    assert request.query_scope.context_card_revision == 1
    assert [pair.question_message_id for pair in request.recent_pairs] == [
        "M5",
        "M7",
    ]
    assert request.query_scope.recent_pair_message_ids == [
        "M5",
        "M6",
        "M7",
        "M8",
    ]
    with pytest.raises(ValueError, match="одна или две"):
        assemble_query_request(
            request_id="QR2",
            question="ещё",
            mode="documents",
            requested_document_ids=["D1"],
            admitted_document_ids=["D1"],
            corpus_snapshot_id="CS1",
            user_id="user-a",
            history=[],
            max_pairs=3,
        )


def test_duplicate_parameter_name_rejected() -> None:
    raw = _card()
    parameters = raw["parameters"]
    assert isinstance(parameters, list)
    parameters.append(
        {
            "name": "вещество",
            "value": "хлор",
            "source_message_id": "M3",
        }
    )
    with pytest.raises(ValidationError, match="parameters"):
        ContextCard.model_validate(raw)


def _pair(question_id: str, answer_id: str) -> dict[str, object]:
    return {
        "question_message_id": question_id,
        "answer_message_id": answer_id,
        "question_text": "Какой класс для аммиака 30 т?",
        "answer_text": "При массе 30 т см. таблицу 2.",
    }
