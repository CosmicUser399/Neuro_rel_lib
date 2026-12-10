"""Сервис чатов вызывает раннер запроса, а не остаётся в pending."""

from __future__ import annotations

from pathlib import Path

from neuro_reliability.api.catalog import CatalogEdition
from neuro_reliability.api.catalog import CatalogEntry
from neuro_reliability.api.catalog import StaticCatalog
from neuro_reliability.api.schemas import PostMessage
from neuro_reliability.api.schemas import SelectionSnapshot
from neuro_reliability.api.store import ChatStore
from neuro_reliability.query.contracts import QueryRequest
from neuro_reliability.query.fallback import failed_answer

_USER = "user-a"


def test_runner_completes_pending_answer(tmp_path: Path) -> None:
    store = ChatStore(
        _catalog(),
        database=str(tmp_path / "chat.sqlite"),
        answer_runner=failed_answer,
    )
    created = store.create_chat(_USER, "op-create")
    posted = _ask(store, created.chat_id, "op-q")
    assert posted.answer.status == "pending"
    ready = store.get_message(
        _USER,
        created.chat_id,
        posted.answer.message_id,
    )
    assert ready.message.status == "failed"
    assert ready.answer is not None
    assert ready.answer.status == "failed"


def test_runner_failure_is_recorded(tmp_path: Path) -> None:
    def broken(request: QueryRequest):
        del request
        raise RuntimeError("сбой")

    store = ChatStore(
        _catalog(),
        database=str(tmp_path / "chat.sqlite"),
        answer_runner=broken,
    )
    created = store.create_chat(_USER, "op-create")
    posted = _ask(store, created.chat_id, "op-q")
    ready = store.get_message(
        _USER,
        created.chat_id,
        posted.answer.message_id,
    )
    assert ready.message.status == "failed"


def test_without_runner_answer_stays_pending(tmp_path: Path) -> None:
    store = ChatStore(
        _catalog(),
        database=str(tmp_path / "chat.sqlite"),
    )
    created = store.create_chat(_USER, "op-create")
    posted = _ask(store, created.chat_id, "op-q")
    ready = store.get_message(
        _USER,
        created.chat_id,
        posted.answer.message_id,
    )
    assert ready.message.status == "pending"
    assert ready.answer is None


def _ask(store: ChatStore, chat_id: str, operation_id: str):
    return store.post_message(
        _USER,
        chat_id,
        PostMessage(
            client_operation_id=operation_id,
            text="Какой порог?",
            selection=SelectionSnapshot(
                mode="all_available",
                revision=1,
            ),
        ),
    )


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
                        edition_label="редакция V1",
                    )
                ],
                restricted=False,
                show_fragment=True,
            )
        ],
    )
