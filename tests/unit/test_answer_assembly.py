"""Сборка ответа: выдуманный список не проходит, пробел остаётся."""

from __future__ import annotations

import json

from neuro_reliability.query.answer import assemble_answer
from neuro_reliability.query.contracts import Citation
from neuro_reliability.query.contracts import CondensedQuery
from neuro_reliability.query.contracts import Evidence
from neuro_reliability.query.contracts import QueryRequest
from neuro_reliability.query.contracts import SubQuery
from neuro_reliability.query.contracts import VersionScope
from neuro_reliability.query.prompts import condenser_user_text
from neuro_reliability.query.prompts import generation_user_text

_PAST = "УНИКАЛЬНЫЙ-ПРОШЛЫЙ-ОТВЕТ"


def test_generation_prompt_has_no_previous_answer() -> None:
    request = _request()
    condensed = condenser_user_text(request)
    generated = generation_user_text(
        condensed_question=request.question,
        card=request.context_card,
        evidence_lines=["EV1 | ГОСТ Р СИНТ-01 | Порог 3,6."],
        note_lines=["примечание стенда"],
    )
    assert _PAST in condensed
    assert _PAST not in generated
    assert "800 т" in generated
    assert "Синтин-7" in generated
    assert "Аннотации, отдельно от текста нормы:" in generated
    assert "примечание стенда" in generated
    evidence_line = next(
        line for line in generated.splitlines() if line.startswith("EV1")
    )
    assert "примечание стенда" not in evidence_line


def test_invented_license_list_is_dropped() -> None:
    evidence = _evidence("EV1", "SQ1", "Деятельность подлежит учёту.")
    model = json.dumps(
        {
            "claims": [
                {
                    "subquery_id": "SQ1",
                    "statement": "Деятельность подлежит учёту.",
                    "claim_kind": "direct_requirement",
                    "evidence_ids": ["EV1"],
                    "conditions": None,
                },
                {
                    "subquery_id": "SQ2",
                    "statement": (
                        "Лицензируются строительство и эксплуатация."
                    ),
                    "claim_kind": "direct_requirement",
                    "evidence_ids": ["EV-missing"],
                    "conditions": None,
                },
            ]
        }
    )
    answer = assemble_answer(
        answer_id="AN1",
        condensed=_condensed(),
        scope=_scope(),
        corpus_snapshot_id="CS1",
        evidence=[evidence],
        citations=[_citation(evidence)],
        model_text=model,
    )
    text = " ".join(item.text for item in answer.sections)
    assert answer.status == "partial"
    assert any(item.reason == "no_evidence" for item in answer.gaps)
    assert "строительство" not in text
    assert "Деятельность подлежит учёту." in text


def test_missing_evidence_abstains() -> None:
    answer = assemble_answer(
        answer_id="AN1",
        condensed=_condensed(one=True),
        scope=_scope(),
        corpus_snapshot_id="CS1",
        evidence=[],
        citations=[],
        model_text=None,
    )
    assert answer.status == "abstained"
    assert answer.gaps[0].reason == "no_evidence"


def test_document_outside_selection_is_a_gap() -> None:
    answer = assemble_answer(
        answer_id="AN1",
        condensed=_condensed(one=True),
        scope=_scope(),
        corpus_snapshot_id="CS1",
        evidence=[],
        citations=[],
        model_text=None,
        outside_designations=["SYNTHETIC ISO 03"],
    )
    outside = next(
        item for item in answer.gaps if item.reason == "outside_selection"
    )
    assert "SYNTHETIC ISO 03" in outside.description
    assert "Расширьте выбор" in outside.description
    assert answer.status == "abstained"


def test_history_prefix_uses_the_message_id() -> None:
    condensed = _condensed(one=True)
    remembered = condensed.model_copy(
        update={"answered_in_history": "m-gq15-a1"}
    )
    evidence = _evidence("EV1", "SQ1", "Отметка в журнале Ж-16.")
    answer = assemble_answer(
        answer_id="AN1",
        condensed=remembered,
        scope=_scope(),
        corpus_snapshot_id="CS1",
        evidence=[evidence],
        citations=[_citation(evidence)],
        model_text=None,
    )
    assert answer.sections[0].text.startswith(
        "Это уже обсуждалось: m-gq15-a1."
    )


def test_deadline_with_evidence_is_partial() -> None:
    evidence = _evidence("EV1", "SQ1", "Порог 3,6.")
    answer = assemble_answer(
        answer_id="AN1",
        condensed=_condensed(one=True),
        scope=_scope(),
        corpus_snapshot_id="CS1",
        evidence=[evidence],
        citations=[_citation(evidence)],
        model_text=None,
        deadline=True,
    )
    assert answer.status == "partial"
    assert answer.claims == []


def _request() -> QueryRequest:
    return QueryRequest.model_validate(
        {
            "request_id": "QR1",
            "question": "Какой класс опасности?",
            "query_scope": {
                "mode": "documents",
                "requested_document_ids": ["D1"],
                "admitted_document_ids": ["D1"],
                "corpus_snapshot_id": "CS1",
                "user_id": "user-a",
                "recent_pair_message_ids": ["Q1", "A1"],
                "context_card_revision": 1,
            },
            "recent_pairs": [
                {
                    "question_message_id": "Q1",
                    "answer_message_id": "A1",
                    "question_text": "Зафиксируй массу.",
                    "answer_text": _PAST,
                }
            ],
            "context_card": {
                "chat_id": "CH1",
                "revision": 1,
                "boundary_message_id": "A1",
                "schema_version": "context-card-1",
                "parameters": [
                    {
                        "name": "substance",
                        "value": "Синтин-7",
                        "source_message_id": "Q1",
                    },
                    {
                        "name": "mass",
                        "value": "800 т",
                        "source_message_id": "Q1",
                    },
                ],
                "extractor_version": "context_card_extract_v1",
                "created_at": "2026-12-08T10:02:00Z",
            },
        }
    )


def _condensed(*, one: bool = False) -> CondensedQuery:
    rows = [
        SubQuery(
            subquery_id="SQ1",
            order_index=0,
            aspect="виды деятельности",
            semantic_query="виды деятельности",
        )
    ]
    if not one:
        rows.append(
            SubQuery(
                subquery_id="SQ2",
                order_index=1,
                aspect="лицензирование",
                semantic_query="лицензирование",
            )
        )
    return CondensedQuery(
        condensed_question="Какие виды деятельности лицензируются?",
        subqueries=rows,
    )


def _evidence(evidence_id: str, subquery_id: str, quote: str) -> Evidence:
    return Evidence(
        evidence_id=evidence_id,
        subquery_id=subquery_id,
        document_id="D1",
        version_id="V1",
        snapshot_id="S1",
        language="ru",
        element_id="A",
        source_locations=["L1"],
        quote=quote,
        spans=[{"segment_index": 0, "start": 0, "end": len(quote)}],
        role="primary_requirement",
    )


def _citation(evidence: Evidence) -> Citation:
    return Citation(
        citation_id="CIT1",
        evidence_id=evidence.evidence_id,
        designation="СИНТ-ФЗ-02",
        printed_path="статья 1",
        locator_label="проверка",
    )


def _scope() -> VersionScope:
    return VersionScope.model_validate(
        {
            "scope_id": "VS1",
            "groups": [
                {
                    "group_id": "VG1",
                    "label": "редакция V1",
                    "basis": "explicit_edition",
                    "members": [
                        {"document_id": "D1", "version_id": "V1"},
                    ],
                }
            ],
        }
    )
