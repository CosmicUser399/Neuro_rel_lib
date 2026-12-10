"""Боковой чат, источник, контекст запроса и экстрактор."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
import yaml
from sqlalchemy import text

from neuro_reliability.api.catalog import CatalogEdition
from neuro_reliability.api.catalog import CatalogEntry
from neuro_reliability.api.catalog import StaticCatalog
from neuro_reliability.api.errors import ApiError
from neuro_reliability.api.schemas import PostMessage
from neuro_reliability.api.schemas import SelectionSnapshot
from neuro_reliability.api.schemas import SideRequest
from neuro_reliability.api.schemas import SummaryRequest
from neuro_reliability.api.store import ChatStore
from neuro_reliability.chat.context_card import ContextCard
from neuro_reliability.chat.context_card import ContextNorm
from neuro_reliability.chat.database import open_chat_engine
from neuro_reliability.chat.extract import EmptyCompleter
from neuro_reliability.chat.source import FragmentOf
from neuro_reliability.cli import main
from neuro_reliability.llm.responses import ResponsesError
from neuro_reliability.query.contracts import AnswerPayload
from neuro_reliability.query.contracts import Evidence

_USER = "user-a"


class _Clock:
    def __init__(self) -> None:
        self._n = 0

    def __call__(self) -> str:
        self._n += 1
        minute, second = divmod(self._n, 60)
        return f"2026-12-08T10:{minute:02d}:{second:02d}Z"


class _Refuse:
    def complete(
        self,
        *,
        instructions: str,
        user_text: str,
        schema_name: str,
        schema: object,
    ) -> str:
        del instructions, user_text, schema_name, schema
        raise ResponsesError("модель недоступна")


class _Timeout:
    def complete(
        self,
        *,
        instructions: str,
        user_text: str,
        schema_name: str,
        schema: object,
    ) -> str:
        del instructions, user_text, schema_name, schema
        raise TimeoutError


class _Ammonia:
    def complete(
        self,
        *,
        instructions: str,
        user_text: str,
        schema_name: str,
        schema: object,
    ) -> str:
        del instructions, schema_name, schema
        message_id = ""
        for line in user_text.splitlines():
            if line.startswith("source_message_id: "):
                message_id = line.split(": ", 1)[1]
        if "аммиак" not in user_text.casefold():
            return '{"parameters":[],"constraints":[]}'
        body = {
            "parameters": [
                {
                    "name": "вещество",
                    "value": "аммиак",
                    "unit": None,
                    "source_message_id": message_id,
                },
                {
                    "name": "масса",
                    "value": "30",
                    "unit": "т",
                    "source_message_id": message_id,
                },
            ],
            "constraints": [],
        }
        return json.dumps(body, ensure_ascii=False)


def test_context_skips_old_failed_and_side_messages() -> None:
    store = ChatStore(_catalog(), clock=_Clock(), max_pairs=2)
    chat_id = store.create_chat(_USER, "op-c").chat_id
    first = _ask(store, chat_id, "op-1", "Вопрос один")
    store.record_answer(chat_id, first.answer.message_id, _payload("A1"))
    second = _ask(store, chat_id, "op-2", "Вопрос два")
    store.record_answer(
        chat_id,
        second.answer.message_id,
        _payload("A2", citation_id="CIT2"),
    )
    failed = _ask(store, chat_id, "op-3", "Вопрос без нормы")
    store.record_answer(
        chat_id,
        failed.answer.message_id,
        _payload("A3", status="failed"),
    )
    third = _ask(store, chat_id, "op-4", "Вопрос четыре")
    store.record_answer(
        chat_id,
        third.answer.message_id,
        _payload("A4", citation_id="CIT4"),
    )
    store.post_side_message(
        _USER,
        chat_id,
        SideRequest(
            client_operation_id="op-side",
            text="Что это значит?",
            seen_boundary_message_id=third.answer.message_id,
        ),
    )
    store.save_context_card(
        _card(chat_id, first.question.message_id, revision=1)
    )
    follow = _ask(store, chat_id, "op-5", "Уточнение")
    request = store.query_request(
        _USER,
        chat_id,
        follow.answer.message_id,
    )
    assert request.context_card is not None
    assert request.context_card.revision == 1
    ids = [
        pair.question_message_id for pair in request.recent_pairs
    ]
    assert ids == [
        second.question.message_id,
        third.question.message_id,
    ]
    assert "Вопрос один" not in request.model_dump_json()
    assert "Вопрос без нормы" not in request.model_dump_json()
    assert "Что это значит?" not in request.model_dump_json()
    store.close()


def test_side_boundary_and_immutable_summary() -> None:
    store = ChatStore(_catalog(), clock=_Clock())
    chat_id = store.create_chat(_USER, "op-c").chat_id
    with pytest.raises(ApiError) as empty:
        store.post_summary(
            _USER,
            chat_id,
            SummaryRequest(client_operation_id="op-sum"),
        )
    assert empty.value.status_code == 409
    first = _ask(store, chat_id, "op-1", "Вопрос один про класс")
    store.record_answer(chat_id, first.answer.message_id, _payload("A1"))
    summary = store.post_summary(
        _USER,
        chat_id,
        SummaryRequest(client_operation_id="op-sum"),
    )
    assert summary.summary.citation_ids == ["CIT1"]
    saved = summary.message.text
    second = _ask(store, chat_id, "op-2", "Поздний вопрос ГОСТ Р ДВА")
    store.record_answer(
        chat_id,
        second.answer.message_id,
        _payload("A2", citation_id="CIT2"),
    )
    current = store.get_message(
        _USER,
        chat_id,
        summary.message.message_id,
    )
    assert current.message.text == saved
    assert "CIT2" not in summary.summary.citation_ids
    assert "Поздний вопрос" not in saved
    third = _ask(store, chat_id, "op-3", "Ещё один вопрос")
    store.record_answer(
        chat_id,
        third.answer.message_id,
        _payload("A3"),
    )
    again = store.post_summary(
        _USER,
        chat_id,
        SummaryRequest(client_operation_id="op-sum-2"),
    )
    assert again.summary.citation_ids == ["CIT1", "CIT2"]
    side = store.post_side_message(
        _USER,
        chat_id,
        SideRequest(
            client_operation_id="op-side",
            text="Что это значит?",
            seen_boundary_message_id=first.answer.message_id,
        ),
    )
    assert side.suggest_main_search is False
    assert side.answer is not None
    assert first.question.message_id in side.answer.text
    assert "Поздний вопрос" not in side.answer.text
    moved = store.post_side_message(
        _USER,
        chat_id,
        SideRequest(
            client_operation_id="op-move",
            text="Какой пункт задаёт класс?",
            seen_boundary_message_id=second.answer.message_id,
        ),
    )
    assert moved.suggest_main_search is True
    assert moved.answer is not None
    assert "Перенесите его в основной чат" in moved.answer.text
    follow = _ask(store, chat_id, "op-3", "Ещё один вопрос")
    request = store.query_request(
        _USER,
        chat_id,
        follow.answer.message_id,
    )
    assert all(
        "Что это значит?" not in pair.question_text
        for pair in request.recent_pairs
    )
    store.close()


def test_ammonia_stays_until_card_is_rebuilt() -> None:
    store = ChatStore(_catalog(), clock=_Clock())
    chat_id = store.create_chat(_USER, "op-c").chat_id
    first = _ask(store, chat_id, "op-1", "Класс для аммиака 30 т")
    store.record_answer(chat_id, first.answer.message_id, _payload("A1"))
    assert store.process_jobs(_Ammonia()) == 1
    _ask(store, chat_id, "op-2", "А если другая редакция?")
    third = _ask(store, chat_id, "op-3", "Повтори вывод")
    request = store.query_request(
        _USER,
        chat_id,
        third.answer.message_id,
    )
    assert request.context_card is not None
    values = {
        item.name: item.value for item in request.context_card.parameters
    }
    assert values["вещество"] == "аммиак"
    assert values["масса"] == "30"
    store.close()


def test_llm_refusal_keeps_norms_and_timeout_retries(
    tmp_path: Path,
) -> None:
    path = str(tmp_path / "chat.sqlite")
    store = ChatStore(
        _catalog(),
        clock=_Clock(),
        database=path,
        max_job_attempts=2,
    )
    chat_id = store.create_chat(_USER, "op-c").chat_id
    posted = _ask(store, chat_id, "op-1", "Вопрос про ГОСТ Р СИНТ-01")
    store.record_answer(chat_id, posted.answer.message_id, _payload("A1"))
    store.close()
    refused = ChatStore(
        _catalog(),
        clock=_Clock(),
        database=path,
    )
    assert refused.process_jobs(_Refuse()) == 1
    card = refused.get_context_card(_USER, chat_id)
    assert any(item.designation == "ГОСТ Р СИНТ-01" for item in card.norms)
    assert card.parameters == []
    refused.close()
    timed = ChatStore(
        _catalog(),
        clock=_Clock(),
        database=str(tmp_path / "retry.sqlite"),
        max_job_attempts=2,
    )
    other = timed.create_chat(_USER, "op-c").chat_id
    answer = _ask(timed, other, "op-1", "Вопрос")
    timed.record_answer(other, answer.answer.message_id, _payload("A1"))
    timed.process_jobs(_Timeout())
    with pytest.raises(ApiError):
        timed.get_context_card(_USER, other)
    with sqlite3.connect(tmp_path / "retry.sqlite") as connection:
        row = connection.execute(
            "SELECT status, attempts FROM background_jobs"
        ).fetchone()
    assert row == ("failed", 2)
    timed.close()


def test_redelivery_does_not_write_second_revision(
    tmp_path: Path,
) -> None:
    path = tmp_path / "chat.sqlite"
    store = ChatStore(_catalog(), clock=_Clock(), database=str(path))
    chat_id = store.create_chat(_USER, "op-c").chat_id
    posted = _ask(store, chat_id, "op-1", "Вопрос")
    store.record_answer(chat_id, posted.answer.message_id, _payload("A1"))
    store.process_jobs(EmptyCompleter())
    revision = store.get_context_card(_USER, chat_id).revision
    store.close()
    engine = open_chat_engine(str(path))
    with engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE background_jobs SET status = 'pending', "
                "attempts = 0"
            )
        )
    engine.dispose()
    again = ChatStore(_catalog(), clock=_Clock(), database=str(path))
    again.process_jobs(EmptyCompleter())
    assert again.get_context_card(_USER, chat_id).revision == revision
    with sqlite3.connect(path) as connection:
        count = connection.execute(
            "SELECT COUNT(*) FROM context_cards"
        ).fetchone()
    assert count == (1,)
    again.close()


def test_delete_cancels_jobs_and_drops_cards(tmp_path: Path) -> None:
    path = tmp_path / "chat.sqlite"
    store = ChatStore(_catalog(), clock=_Clock(), database=str(path))
    chat_id = store.create_chat(_USER, "op-c").chat_id
    posted = _ask(store, chat_id, "op-1", "Вопрос")
    store.record_answer(chat_id, posted.answer.message_id, _payload("A1"))
    store.process_jobs(EmptyCompleter())
    later = _ask(store, chat_id, "op-2", "Ещё вопрос")
    store.record_answer(chat_id, later.answer.message_id, _payload("A2"))
    store.delete_chat(_USER, chat_id, "op-del")
    with pytest.raises(ApiError):
        store.get_context_card(_USER, chat_id)
    records = {
        item.operation: item.status
        for item in store.operation_records(_USER, chat_id)
    }
    assert records["main_query"] == "complete"
    assert records["delete"] == "complete"
    store.close()
    with sqlite3.connect(path) as connection:
        cards = connection.execute(
            "SELECT COUNT(*) FROM context_cards"
        ).fetchone()
        jobs = connection.execute(
            "SELECT status FROM background_jobs ORDER BY created_at"
        ).fetchall()
    assert cards == (0,)
    assert jobs == [("complete",), ("cancelled",)]


def test_inaccessible_document_leaves_stored_card() -> None:
    store = ChatStore(_catalog(), clock=_Clock())
    chat_id = store.create_chat(_USER, "op-c").chat_id
    posted = _ask(store, chat_id, "op-1", "Вопрос")
    store.save_context_card(
        _card(
            chat_id,
            posted.question.message_id,
            norms=[
                ContextNorm(
                    designation="ГОСТ Р СИНТ-01",
                    source_message_id=posted.question.message_id,
                    document_id="D1",
                ),
                ContextNorm(
                    designation="закрытый",
                    source_message_id=posted.question.message_id,
                    document_id="D9",
                ),
                ContextNorm(
                    designation="ГОСТ Р СИНТ-02",
                    source_message_id=posted.question.message_id,
                ),
            ],
        )
    )
    follow = _ask(store, chat_id, "op-2", "Уточнение")
    request = store.query_request(
        _USER,
        chat_id,
        follow.answer.message_id,
    )
    assert request.context_card is not None
    documents = {
        item.document_id for item in request.context_card.norms
    }
    assert documents == {None, "D1"}
    stored = store.get_context_card(_USER, chat_id)
    assert {item.document_id for item in stored.norms} == {
        None,
        "D1",
        "D9",
    }
    store.close()


def test_old_norms_are_evicted_first() -> None:
    store = ChatStore(_catalog(), clock=_Clock(), max_card_norms=3)
    chat_id = store.create_chat(_USER, "op-c").chat_id
    posted = _ask(store, chat_id, "op-1", "Вопрос без обозначения")
    store.save_context_card(
        _card(
            chat_id,
            posted.question.message_id,
            norms=[
                ContextNorm(
                    designation=f"N{index}",
                    source_message_id=posted.question.message_id,
                )
                for index in range(3)
            ],
        )
    )
    store.record_answer(chat_id, posted.answer.message_id, _payload("A1"))
    store.process_jobs(EmptyCompleter())
    card = store.get_context_card(_USER, chat_id)
    names = [item.designation for item in card.norms]
    assert names[0] == "N1"
    assert "ГОСТ Р СИНТ-01" in names
    assert "N0" not in names
    assert len(names) == 3
    store.close()


def test_syn_d4_hides_fragment_and_page() -> None:
    root = Path(__file__).resolve().parents[2]
    manifest = root / "fixtures" / "synthetic" / "syn-d4" / "manifest.yaml"
    loaded = yaml.safe_load(manifest.read_text(encoding="utf-8"))
    assert loaded["access"]["show_fragment"] is False

    def lookup(evidence: Evidence) -> tuple[str | None, int | None]:
        del evidence
        return "родительский пункт", 4

    hidden = _source_store(show_fragment=False, lookup=lookup)
    shown = _source_store(show_fragment=True, lookup=lookup)
    for store, visible in ((hidden, False), (shown, True)):
        chat_id = store.create_chat(_USER, "op-c").chat_id
        posted = _ask(store, chat_id, "op-1", "Вопрос")
        store.record_answer(
            chat_id,
            posted.answer.message_id,
            _payload("A1", locator="PDF, страница 4"),
        )
        view = store.get_citation(_USER, chat_id, "CIT1")
        assert view.show_fragment is visible
        if visible:
            assert view.quote == "порог"
            assert view.parent_context == "родительский пункт"
            assert view.pdf_page == 4
        else:
            assert view.quote is None
            assert view.parent_context is None
            assert view.pdf_page is None
        store.close()


def test_worker_once_writes_card(tmp_path: Path) -> None:
    path = tmp_path / "chat.sqlite"
    store = ChatStore(_catalog(), clock=_Clock(), database=str(path))
    chat_id = store.create_chat(_USER, "op-c").chat_id
    posted = _ask(store, chat_id, "op-1", "Вопрос")
    store.record_answer(chat_id, posted.answer.message_id, _payload("A1"))
    store.close()
    code = main(
        [
            "worker",
            "--database",
            str(path),
            "--once",
            "--completer",
            "empty",
        ]
    )
    assert code == 0
    loaded = ChatStore(_catalog(), clock=_Clock(), database=str(path))
    card = loaded.get_context_card(_USER, chat_id)
    assert card.revision == 1
    assert card.extractor_version == "context_card_extract_v1"
    loaded.close()


def _source_store(
    *,
    show_fragment: bool,
    lookup: FragmentOf,
) -> ChatStore:
    catalog = _catalog(show_fragment=show_fragment)
    return ChatStore(
        catalog,
        clock=_Clock(),
        fragment_of=lookup,
    )


def _catalog(show_fragment: bool = True) -> StaticCatalog:
    return StaticCatalog(
        "CS1",
        entries=[
            CatalogEntry(
                document_id="D1",
                designation="ГОСТ Р СИНТ-01",
                title="Синтетический стандарт",
                document_type="GOST_R",
                languages=["ru"],
                editions=[
                    CatalogEdition(
                        version_id="V1",
                        edition_label="Редакция 2",
                    )
                ],
                restricted=not show_fragment,
                show_fragment=show_fragment,
            )
        ],
    )


def _ask(
    store: ChatStore,
    chat_id: str,
    operation_id: str,
    text: str,
):
    return store.post_message(
        _USER,
        chat_id,
        PostMessage(
            client_operation_id=operation_id,
            text=text,
            selection=SelectionSnapshot(
                mode="all_available",
                revision=1,
            ),
        ),
    )


def _card(
    chat_id: str,
    boundary: str,
    *,
    revision: int = 1,
    norms: list[ContextNorm] | None = None,
) -> ContextCard:
    data: dict[str, object] = {
        "chat_id": chat_id,
        "revision": revision,
        "boundary_message_id": boundary,
        "schema_version": "context-card-1",
        "extractor_version": "context_card_extract_v1",
        "created_at": "2026-12-08T10:02:00Z",
    }
    if norms is not None:
        data["norms"] = norms
    return ContextCard.model_validate(data)


def _payload(
    answer_id: str,
    *,
    status: str = "complete",
    citation_id: str = "CIT1",
    locator: str = "производный текст, символы [0,5)",
) -> AnswerPayload:
    body = json.loads(json.dumps(_BODY))
    body["answer_id"] = answer_id
    body["status"] = status
    body["citations"][0]["citation_id"] = citation_id
    body["citations"][0]["locator_label"] = locator
    if status == "failed":
        body["evidence"] = []
        body["claims"] = []
        body["citations"] = []
        body["sections"] = []
    return AnswerPayload.model_validate(body)


_BODY: dict[str, object] = {
    "answer_id": "AN1",
    "status": "complete",
    "condensed_query": {
        "condensed_question": "Класс аммиака",
        "subqueries": [
            {
                "subquery_id": "SQ1",
                "order_index": 0,
                "aspect": "класс",
                "semantic_query": "класс аммиака",
            }
        ],
    },
    "version_scope": {
        "scope_id": "VS1",
        "groups": [
            {
                "group_id": "VG1",
                "label": "редакция 2",
                "basis": "explicit_edition",
                "members": [
                    {"document_id": "D1", "version_id": "V1"}
                ],
            }
        ],
    },
    "corpus_snapshot_id": "CS1",
    "evidence": [
        {
            "evidence_id": "EV1",
            "subquery_id": "SQ1",
            "document_id": "D1",
            "version_id": "V1",
            "snapshot_id": "S1",
            "language": "ru",
            "element_id": "E1",
            "source_locations": ["L10"],
            "quote": "порог",
            "spans": [{"segment_index": 0, "start": 0, "end": 5}],
            "role": "primary_requirement",
        }
    ],
    "claims": [
        {
            "claim_id": "CL1",
            "subquery_id": "SQ1",
            "statement": "Порог берётся из таблицы.",
            "claim_kind": "direct_requirement",
            "supporting_evidence_ids": ["EV1"],
        }
    ],
    "citations": [
        {
            "citation_id": "CIT1",
            "evidence_id": "EV1",
            "designation": "ГОСТ Р СИНТ-01",
            "printed_path": "таблица 2",
            "locator_label": "производный текст",
        }
    ],
    "sections": [
        {
            "kind": "summary",
            "text": "Кратко: порог берётся из таблицы 2.",
            "claim_ids": ["CL1"],
        }
    ],
}
