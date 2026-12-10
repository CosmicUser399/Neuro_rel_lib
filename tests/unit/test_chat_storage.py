"""Миграция хранилища диалогов и идемпотентность операций."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from sqlalchemy import inspect
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from neuro_reliability.api.catalog import CatalogEdition
from neuro_reliability.api.catalog import CatalogEntry
from neuro_reliability.api.catalog import StaticCatalog
from neuro_reliability.api.errors import ApiError
from neuro_reliability.api.schemas import PostMessage
from neuro_reliability.api.schemas import SelectionSnapshot
from neuro_reliability.api.store import ChatStore
from neuro_reliability.chat.database import open_chat_engine
from neuro_reliability.chat.database import upgrade_chat_database
from neuro_reliability.chat.tables import Base
from neuro_reliability.query.contracts import AnswerPayload

_USER = "user-a"


class _Clock:
    def __init__(self) -> None:
        self._n = 0

    def __call__(self) -> str:
        self._n += 1
        minute, second = divmod(self._n, 60)
        return f"2026-12-08T10:{minute:02d}:{second:02d}Z"


def test_migration_matches_models(tmp_path: Path) -> None:
    engine = open_chat_engine(str(tmp_path / "chat.sqlite"))
    upgrade_chat_database(engine)
    upgrade_chat_database(engine)
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert set(Base.metadata.tables) <= tables
    for name, table in Base.metadata.tables.items():
        columns = {col["name"] for col in inspector.get_columns(name)}
        assert columns == set(table.columns.keys())
    cards = inspector.get_pk_constraint("context_cards")
    assert set(cards["constrained_columns"]) == {
        "chat_id",
        "revision",
    }
    operations = inspector.get_pk_constraint("operations")
    assert set(operations["constrained_columns"]) == {
        "chat_id",
        "client_operation_id",
    }


def test_operation_and_revision_are_unique(tmp_path: Path) -> None:
    engine = open_chat_engine(str(tmp_path / "chat.sqlite"))
    upgrade_chat_database(engine)
    with engine.begin() as connection:
        connection.execute(text(_CHAT_SQL), {"id": "CH1"})
        connection.execute(text(_OPERATION_SQL), {"op": "op-1"})
        connection.execute(text(_CARD_SQL), {"revision": 1})
    with engine.begin() as connection:
        with pytest.raises(IntegrityError):
            connection.execute(text(_OPERATION_SQL), {"op": "op-1"})
    with engine.begin() as connection:
        with pytest.raises(IntegrityError):
            connection.execute(text(_CARD_SQL), {"revision": 1})


def test_repeat_after_reload_does_not_duplicate(
    tmp_path: Path,
) -> None:
    path = str(tmp_path / "chat.sqlite")
    clock = _Clock()
    store = ChatStore(_catalog(), clock=clock, database=path)
    created = store.create_chat(_USER, "op-create")
    posted = store.post_message(_USER, created.chat_id, _post("op-q"))
    store.record_answer(
        created.chat_id,
        posted.answer.message_id,
        _payload(),
    )
    store.close()
    again = ChatStore(_catalog(), clock=clock, database=path)
    replay_create = again.create_chat(_USER, "op-create")
    assert replay_create.chat_id == created.chat_id
    assert replay_create.title == "Новый чат"
    replay = again.post_message(_USER, created.chat_id, _post("op-q"))
    assert replay.answer.message_id == posted.answer.message_id
    assert replay.answer.status == "pending"
    ready = again.get_message(
        _USER,
        created.chat_id,
        posted.answer.message_id,
    )
    assert ready.message.status == "complete"
    screen = again.workspace(_USER, created.chat_id)
    questions = [
        item for item in screen.messages if item.kind == "question"
    ]
    assert len(questions) == 1
    assert screen.active_chat is not None
    assert screen.active_chat.title == _QUESTION
    with sqlite3.connect(path) as connection:
        count = connection.execute(
            "SELECT COUNT(*) FROM messages"
        ).fetchone()
    assert count is not None
    assert count[0] == 2
    again.close()


def test_late_answer_keeps_deleted_chat(tmp_path: Path) -> None:
    path = str(tmp_path / "chat.sqlite")
    store = ChatStore(_catalog(), clock=_Clock(), database=path)
    created = store.create_chat(_USER, "op-create")
    posted = store.post_message(_USER, created.chat_id, _post("op-q"))
    store.delete_chat(_USER, created.chat_id, "op-del")
    with pytest.raises(ApiError, match="Чат не найден") as caught:
        store.record_answer(
            created.chat_id,
            posted.answer.message_id,
            _payload(),
        )
    assert caught.value.status_code == 404
    store.close()
    with sqlite3.connect(path) as connection:
        deleted = connection.execute(
            "SELECT deleted_at FROM chats"
        ).fetchone()
        status = connection.execute(
            "SELECT status FROM messages WHERE kind = 'answer'"
        ).fetchone()
    assert deleted is not None
    assert deleted[0] is not None
    assert status == ("cancelled",)


def _catalog() -> StaticCatalog:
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
                restricted=False,
                show_fragment=True,
            )
        ],
    )


def _post(operation_id: str) -> PostMessage:
    return PostMessage(
        client_operation_id=operation_id,
        text=_QUESTION,
        selection=SelectionSnapshot(
            mode="all_available",
            revision=1,
        ),
    )


def _payload() -> AnswerPayload:
    return AnswerPayload.model_validate(_PAYLOAD)


_QUESTION = "Какой класс для аммиака 30 т?"
_CHAT_SQL = (
    "INSERT INTO chats ("
    "chat_id, owner_user_id, title, created_at, updated_at, "
    "deleted_at, selection_mode, selection_revision, "
    "selection_document_ids, selection_updated_at"
    ") VALUES ("
    ":id, 'user-a', 'Новый чат', "
    "'2026-12-08T10:00:00Z', '2026-12-08T10:00:00Z', "
    "NULL, 'all_available', 1, '[]', "
    "'2026-12-08T10:00:00Z')"
)
_OPERATION_SQL = (
    "INSERT INTO operations ("
    "chat_id, client_operation_id, name, status, "
    "created_at, result_json"
    ") VALUES ("
    "'CH1', :op, 'delete', 'complete', "
    "'2026-12-08T10:00:01Z', "
    "'{\"name\": \"delete\", \"value\": null}')"
)
_CARD_SQL = (
    "INSERT INTO context_cards ("
    "chat_id, revision, boundary_message_id, card_json, "
    "extractor_version, created_at"
    ") VALUES ("
    "'CH1', :revision, 'M1', '{}', "
    "'context_card_extract_v1', '2026-12-08T10:00:02Z')"
)
_PAYLOAD: dict[str, object] = {
    "answer_id": "AN1",
    "status": "complete",
    "condensed_query": {
        "condensed_question": "Класс аммиака 30 т",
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
            "locator_label": "производный текст, символы [0,5)",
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

