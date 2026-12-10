"""Чтение и запись диалога в одной транзакции SQLite."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any
from typing import cast

from pydantic import BaseModel
from sqlalchemy import delete
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm import sessionmaker

from neuro_reliability.api.schemas import AcceptedQuery
from neuro_reliability.api.schemas import SideAccepted
from neuro_reliability.api.schemas import SummaryAccepted
from neuro_reliability.chat.context_card import ContextCard
from neuro_reliability.chat.contracts import Chat
from neuro_reliability.chat.contracts import Message
from neuro_reliability.chat.contracts import OperationRecord
from neuro_reliability.chat.contracts import Selection
from neuro_reliability.chat.contracts import Summary
from neuro_reliability.chat.database import open_chat_engine
from neuro_reliability.chat.database import upgrade_chat_database
from neuro_reliability.chat.state import BackgroundJob
from neuro_reliability.chat.state import ChatState
from neuro_reliability.chat.state import SavedResult
from neuro_reliability.chat.tables import BackgroundJobRow
from neuro_reliability.chat.tables import ChatCreateRow
from neuro_reliability.chat.tables import ChatRow
from neuro_reliability.chat.tables import ContextCardRow
from neuro_reliability.chat.tables import MessageRow
from neuro_reliability.chat.tables import OperationRow
from neuro_reliability.chat.tables import SummaryRow
from neuro_reliability.chat.tables import ViewStateRow
from neuro_reliability.query.contracts import AnswerPayload
from neuro_reliability.query.contracts import QueryRequest

_RECORD_NAMES = frozenset(
    {"main_query", "side_query", "summary", "delete"}
)
_MODELS: dict[str, type[BaseModel]] = {
    "selection": Selection,
    "main_query": AcceptedQuery,
    "side_query": SideAccepted,
    "summary": SummaryAccepted,
}


class ChatClosed(Exception):
    """Удалённый чат не принимает новую запись ответа."""


class ChatDatabase:
    """Схема Alembic и снимок состояния чата."""

    def __init__(self, database: str | None) -> None:
        self.engine = open_chat_engine(database)
        upgrade_chat_database(self.engine)
        self._factory = sessionmaker(
            self.engine,
            expire_on_commit=False,
        )

    def load_all(
        self,
    ) -> tuple[dict[str, ChatState], dict[tuple[str, str], SavedResult]]:
        """Все чаты и результаты создания."""
        with self._factory() as session:
            chats = session.scalars(select(ChatRow)).all()
            messages = _group(
                session.scalars(
                    select(MessageRow).order_by(
                        MessageRow.chat_id,
                        MessageRow.seq,
                    )
                ).all()
            )
            operations = _group(
                session.scalars(
                    select(OperationRow).order_by(
                        OperationRow.created_at,
                        OperationRow.client_operation_id,
                    )
                ).all()
            )
            summaries = _group(
                session.scalars(
                    select(SummaryRow).order_by(
                        SummaryRow.created_at,
                        SummaryRow.summary_id,
                    )
                ).all()
            )
            cards = _group(
                session.scalars(
                    select(ContextCardRow).order_by(
                        ContextCardRow.chat_id,
                        ContextCardRow.revision,
                    )
                ).all()
            )
            jobs = _group(
                session.scalars(
                    select(BackgroundJobRow).order_by(
                        BackgroundJobRow.created_at,
                        BackgroundJobRow.job_id,
                    )
                ).all()
            )
            anchors = {
                row.chat_id: row.anchor_message_id
                for row in session.scalars(select(ViewStateRow)).all()
            }
            creates = session.scalars(select(ChatCreateRow)).all()
            states = {
                row.chat_id: _state(
                    row,
                    messages.get(row.chat_id, []),
                    operations.get(row.chat_id, []),
                    summaries.get(row.chat_id, []),
                    cards.get(row.chat_id, []),
                    jobs.get(row.chat_id, []),
                    anchors.get(row.chat_id),
                )
                for row in chats
            }
            created = _creates(creates, states)
        return states, created

    def save(self, state: ChatState) -> None:
        """Записать чат. Снятие deleted_at отклоняется."""
        with self._factory() as session, session.begin():
            _write(session, state)

    def save_answer(self, state: ChatState) -> bool:
        """Записать ответ, только пока deleted_at пуст.

        Проверка и запись идут в одной транзакции.
        """
        with self._factory() as session, session.begin():
            row = session.get(ChatRow, state.chat.chat_id)
            if row is None or row.deleted_at is not None:
                return False
            _write(session, state)
        return True

    def save_create(
        self,
        user_id: str,
        operation_id: str,
        state: ChatState,
    ) -> None:
        """Сохранить новый чат и исходный результат создания."""
        with self._factory() as session, session.begin():
            _write(session, state)
            session.add(
                ChatCreateRow(
                    owner_user_id=user_id,
                    client_operation_id=operation_id,
                    chat_id=state.chat.chat_id,
                    result_json=_model_json(state.chat),
                )
            )


def _creates(
    rows: Sequence[ChatCreateRow],
    states: dict[str, ChatState],
) -> dict[tuple[str, str], SavedResult]:
    created: dict[tuple[str, str], SavedResult] = {}
    for row in rows:
        if row.chat_id not in states:
            continue
        created[row.owner_user_id, row.client_operation_id] = SavedResult(
            "create",
            Chat.model_validate_json(row.result_json),
        )
    return created


def _state(
    chat: ChatRow,
    messages: list[MessageRow],
    operations: list[OperationRow],
    summaries: list[SummaryRow],
    cards: list[ContextCardRow],
    jobs: list[BackgroundJobRow],
    anchor: str | None,
) -> ChatState:
    built = ChatState(
        chat=_chat(chat),
        selection=_selection(chat),
    )
    for message_row in messages:
        message, answer, request = _message(message_row)
        built.messages.append(message)
        if answer is not None:
            built.answers[message.message_id] = answer
        if request is not None:
            built.requests[message.message_id] = request
    for operation in operations:
        saved = _load_result(operation.result_json)
        built.operations[operation.client_operation_id] = saved
        if operation.name in _RECORD_NAMES:
            built.records.append(_record(operation))
    built.summaries = [_summary(row) for row in summaries]
    built.cards = [
        ContextCard.model_validate_json(row.card_json) for row in cards
    ]
    built.jobs = [_job(row) for row in jobs]
    built.anchor = anchor
    return built


def _chat(row: ChatRow) -> Chat:
    data: dict[str, Any] = {
        "chat_id": row.chat_id,
        "owner_user_id": row.owner_user_id,
        "title": row.title,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
        "selection_revision": row.selection_revision,
    }
    if row.deleted_at is not None:
        data["deleted_at"] = row.deleted_at
    return Chat.model_validate(data)


def _selection(row: ChatRow) -> Selection:
    return Selection.model_validate(
        {
            "chat_id": row.chat_id,
            "revision": row.selection_revision,
            "mode": row.selection_mode,
            "document_ids": _str_list(row.selection_document_ids),
            "updated_at": row.selection_updated_at,
        }
    )


def _message(
    row: MessageRow,
) -> tuple[Message, AnswerPayload | None, QueryRequest | None]:
    data: dict[str, Any] = {
        "message_id": row.message_id,
        "chat_id": row.chat_id,
        "thread": row.thread,
        "role": row.role,
        "kind": row.kind,
        "text": row.message_text,
        "status": row.status,
        "client_operation_id": row.client_operation_id,
        "created_at": row.created_at,
        "message_refs": _str_list(row.message_refs),
    }
    if row.reply_to is not None:
        data["reply_to"] = row.reply_to
    if row.boundary_message_id is not None:
        data["boundary_message_id"] = row.boundary_message_id
    if row.query_scope is not None:
        data["query_scope"] = json.loads(row.query_scope)
    if row.answer_id is not None:
        data["answer_id"] = row.answer_id
    answer = None
    if row.answer_payload is not None:
        answer = AnswerPayload.model_validate_json(row.answer_payload)
    request = None
    if row.query_request is not None:
        request = QueryRequest.model_validate_json(row.query_request)
    return Message.model_validate(data), answer, request


def _record(row: OperationRow) -> OperationRecord:
    return OperationRecord.model_validate(
        {
            "client_operation_id": row.client_operation_id,
            "chat_id": row.chat_id,
            "operation": row.name,
            "status": row.status,
            "created_at": row.created_at,
        }
    )


def _summary(row: SummaryRow) -> Summary:
    return Summary(
        summary_id=row.summary_id,
        chat_id=row.chat_id,
        message_id=row.message_id,
        boundary_message_id=row.boundary_message_id,
        text=row.summary_text,
        citation_ids=_str_list(row.citation_ids),
        created_at=row.created_at,
    )


def _job(row: BackgroundJobRow) -> BackgroundJob:
    return BackgroundJob(
        job_id=row.job_id,
        job_type=row.job_type,
        idempotency_key=row.idempotency_key,
        status=row.status,
        attempts=row.attempts,
        error=row.error,
        payload=_str_dict(row.payload_json),
        created_at=row.created_at,
    )


def _write(session: Session, state: ChatState) -> None:
    chat_id = state.chat.chat_id
    row = session.get(ChatRow, chat_id)
    if row is not None and row.deleted_at is not None:
        if state.chat.deleted_at is None:
            raise ChatClosed("чат удалён")
    if row is None:
        session.add(_chat_row(state))
        session.flush()
    else:
        _clear_children(session, chat_id)
        _copy_chat(row, state)
        session.flush()
    _add_children(session, state)


def _chat_row(state: ChatState) -> ChatRow:
    return ChatRow(
        chat_id=state.chat.chat_id,
        owner_user_id=state.chat.owner_user_id,
        title=state.chat.title,
        created_at=state.chat.created_at,
        updated_at=state.chat.updated_at,
        deleted_at=state.chat.deleted_at,
        selection_mode=state.selection.mode,
        selection_revision=state.selection.revision,
        selection_document_ids=_dump(list(state.selection.document_ids)),
        selection_updated_at=state.selection.updated_at,
    )


def _copy_chat(row: ChatRow, state: ChatState) -> None:
    fresh = _chat_row(state)
    row.owner_user_id = fresh.owner_user_id
    row.title = fresh.title
    row.created_at = fresh.created_at
    row.updated_at = fresh.updated_at
    row.deleted_at = fresh.deleted_at
    row.selection_mode = fresh.selection_mode
    row.selection_revision = fresh.selection_revision
    row.selection_document_ids = fresh.selection_document_ids
    row.selection_updated_at = fresh.selection_updated_at


def _clear_children(session: Session, chat_id: str) -> None:
    for model in (
        MessageRow,
        OperationRow,
        SummaryRow,
        ContextCardRow,
        BackgroundJobRow,
        ViewStateRow,
    ):
        session.execute(delete(model).where(model.chat_id == chat_id))
    session.flush()


def _add_children(session: Session, state: ChatState) -> None:
    for seq, message in enumerate(state.messages):
        session.add(_message_row(message, seq, state))
    for operation_id, saved in state.operations.items():
        session.add(_operation_row(state, operation_id, saved))
    for summary in state.summaries:
        session.add(_summary_row(summary))
    for card in state.cards:
        session.add(_card_row(card))
    for job in state.jobs:
        session.add(_job_row(state.chat.chat_id, job))
    if state.anchor is not None:
        session.add(
            ViewStateRow(
                chat_id=state.chat.chat_id,
                anchor_message_id=state.anchor,
            )
        )


def _message_row(
    message: Message,
    seq: int,
    state: ChatState,
) -> MessageRow:
    scope = message.query_scope
    answer = state.answers.get(message.message_id)
    request = state.requests.get(message.message_id)
    scope_json = None if scope is None else _model_json(scope)
    answer_json = None if answer is None else _model_json(answer)
    request_json = None if request is None else _model_json(request)
    return MessageRow(
        message_id=message.message_id,
        chat_id=message.chat_id,
        seq=seq,
        thread=message.thread,
        role=message.role,
        kind=message.kind,
        message_text=message.text,
        status=message.status,
        client_operation_id=message.client_operation_id,
        created_at=message.created_at,
        reply_to=message.reply_to,
        boundary_message_id=message.boundary_message_id,
        message_refs=_dump(message.message_refs),
        query_scope=scope_json,
        answer_id=message.answer_id,
        answer_payload=answer_json,
        query_request=request_json,
    )


def _operation_row(
    state: ChatState,
    operation_id: str,
    saved: SavedResult,
) -> OperationRow:
    return OperationRow(
        chat_id=state.chat.chat_id,
        client_operation_id=operation_id,
        name=saved.name,
        status=_status(state, operation_id),
        created_at=_operation_created(state, operation_id, saved),
        result_json=_dump_result(saved),
    )


def _summary_row(summary: Summary) -> SummaryRow:
    return SummaryRow(
        summary_id=summary.summary_id,
        chat_id=summary.chat_id,
        message_id=summary.message_id,
        boundary_message_id=summary.boundary_message_id,
        summary_text=summary.text,
        citation_ids=_dump(summary.citation_ids),
        created_at=summary.created_at,
    )


def _card_row(card: ContextCard) -> ContextCardRow:
    return ContextCardRow(
        chat_id=card.chat_id,
        revision=card.revision,
        boundary_message_id=card.boundary_message_id,
        card_json=_model_json(card),
        extractor_version=card.extractor_version,
        created_at=card.created_at,
    )


def _job_row(chat_id: str, job: BackgroundJob) -> BackgroundJobRow:
    return BackgroundJobRow(
        job_id=job.job_id,
        job_type=job.job_type,
        chat_id=chat_id,
        idempotency_key=job.idempotency_key,
        status=job.status,
        attempts=job.attempts,
        error=job.error,
        payload_json=_dump(job.payload),
        created_at=job.created_at,
    )


def _status(state: ChatState, operation_id: str) -> str:
    for record in state.records:
        if record.client_operation_id == operation_id:
            return record.status
    return "complete"


def _operation_created(
    state: ChatState,
    operation_id: str,
    saved: SavedResult,
) -> str:
    for record in state.records:
        if record.client_operation_id == operation_id:
            return record.created_at
    value = saved.value
    if isinstance(value, Selection):
        return value.updated_at
    return state.chat.updated_at


def _dump_result(saved: SavedResult) -> str:
    if saved.value is None:
        body: object = None
    else:
        value = saved.value
        if not isinstance(value, BaseModel):
            raise TypeError("результат операции не модель")
        body = value.model_dump(mode="json", exclude_none=True)
    return json.dumps(
        {"name": saved.name, "value": body},
        ensure_ascii=False,
    )


def _load_result(raw: str) -> SavedResult:
    parsed = _object(raw)
    name = parsed.get("name")
    if not isinstance(name, str) or name == "":
        raise ValueError("у результата нет имени")
    value = parsed.get("value")
    if value is None:
        return SavedResult(name, None)
    if not isinstance(value, dict):
        raise ValueError("результат операции — объект")
    model = _MODELS[name]
    return SavedResult(name, model.model_validate(value))


def _group(rows: Sequence[Any]) -> dict[str, list[Any]]:
    found: dict[str, list[Any]] = {}
    for row in rows:
        found.setdefault(row.chat_id, []).append(row)
    return found


def _model_json(model: BaseModel) -> str:
    return model.model_dump_json(exclude_none=True)


def _dump(value: object) -> str:
    return json.dumps(value, ensure_ascii=False)


def _object(raw: str) -> dict[str, Any]:
    loaded = json.loads(raw)
    if not isinstance(loaded, dict):
        raise ValueError("ожидался объект JSON")
    return cast(dict[str, Any], loaded)


def _str_list(raw: str) -> list[str]:
    loaded = json.loads(raw)
    if not isinstance(loaded, list):
        raise ValueError("ожидался список строк")
    result: list[str] = []
    for item in loaded:
        if not isinstance(item, str):
            raise ValueError("ожидался список строк")
        result.append(item)
    return result


def _str_dict(raw: str) -> dict[str, str]:
    loaded = _object(raw)
    result: dict[str, str] = {}
    for key, value in loaded.items():
        if not isinstance(key, str) or not isinstance(value, str):
            raise ValueError("полезная нагрузка задачи — строки")
        result[key] = value
    return result
