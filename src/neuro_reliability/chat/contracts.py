"""Записи диалога. Они хранятся отдельно от UNDM."""

from __future__ import annotations

from typing import Literal
from typing import Self

from pydantic import Field
from pydantic import model_validator

from neuro_reliability.models.base import Instant
from neuro_reliability.models.base import NonEmptyStr
from neuro_reliability.models.base import StrictModel
from neuro_reliability.models.base import _as_datetime
from neuro_reliability.models.base import _ensure_unique
from neuro_reliability.query.contracts import QueryScope

ThreadName = Literal["main", "side"]
MessageRole = Literal["user", "assistant"]
MessageKind = Literal[
    "question",
    "answer",
    "side_question",
    "side_answer",
    "summary",
]
MessageStatus = Literal[
    "confirmed",
    "pending",
    "complete",
    "partial",
    "abstained",
    "failed",
    "cancelled",
]
OperationName = Literal[
    "main_query",
    "side_query",
    "summary",
    "delete",
]
OperationStatus = Literal[
    "accepted",
    "pending",
    "complete",
    "failed",
    "cancelled",
]
_KIND_SHAPE = {
    "question": ("main", "user"),
    "answer": ("main", "assistant"),
    "side_question": ("side", "user"),
    "side_answer": ("side", "assistant"),
    "summary": ("side", "assistant"),
}
_ANSWER_KINDS = frozenset({"answer", "side_answer"})
_SIDE_KINDS = frozenset(
    {"side_question", "side_answer", "summary"}
)
_CONFIRMED_KINDS = frozenset(
    {"question", "side_question", "summary"}
)
_ANSWER_STATUSES = frozenset(
    {
        "pending",
        "complete",
        "partial",
        "abstained",
        "failed",
        "cancelled",
    }
)
_READY_STATUSES = frozenset({"complete", "partial", "abstained"})
_OPEN_STATUSES = frozenset({"pending", "cancelled"})


class Chat(StrictModel):
    """Чат владельца. Чужой и удалённый для чтения недоступны."""

    chat_id: NonEmptyStr
    owner_user_id: NonEmptyStr
    title: NonEmptyStr
    created_at: Instant
    updated_at: Instant
    selection_revision: int = Field(ge=1)
    deleted_at: Instant | None = None

    @model_validator(mode="after")
    def _time(self) -> Self:
        created = _as_datetime(self.created_at)
        updated = _as_datetime(self.updated_at)
        if updated < created:
            raise ValueError("updated_at раньше created_at")
        if (
            self.deleted_at is not None
            and _as_datetime(self.deleted_at) < created
        ):
            raise ValueError("deleted_at раньше created_at")
        return self


class Selection(StrictModel):
    """Действующий выбор документов чата."""

    chat_id: NonEmptyStr
    revision: int = Field(ge=1)
    mode: Literal["documents", "all_available"]
    updated_at: Instant
    document_ids: list[NonEmptyStr] = Field(default_factory=list)

    @model_validator(mode="after")
    def _documents(self) -> Self:
        _ensure_unique(self.document_ids, "document_ids")
        if self.mode == "all_available" and self.document_ids:
            raise ValueError("при all_available список документов пуст")
        return self


class Message(StrictModel):
    """Сообщение основного или бокового чата.

    query_scope и answer_id есть только у основного ответа.
    Вопрос принимается со статусом confirmed.
    """

    message_id: NonEmptyStr
    chat_id: NonEmptyStr
    thread: ThreadName
    role: MessageRole
    kind: MessageKind
    text: NonEmptyStr
    status: MessageStatus
    client_operation_id: NonEmptyStr
    created_at: Instant
    message_refs: list[NonEmptyStr] = Field(default_factory=list)
    reply_to: NonEmptyStr | None = None
    boundary_message_id: NonEmptyStr | None = None
    query_scope: QueryScope | None = None
    answer_id: NonEmptyStr | None = None

    @model_validator(mode="after")
    def _shape(self) -> Self:
        _check_message(self)
        return self


class Summary(StrictModel):
    """Неизменяемое резюме бокового чата."""

    summary_id: NonEmptyStr
    chat_id: NonEmptyStr
    message_id: NonEmptyStr
    boundary_message_id: NonEmptyStr
    text: NonEmptyStr
    created_at: Instant
    citation_ids: list[NonEmptyStr] = Field(default_factory=list)

    @model_validator(mode="after")
    def _citations(self) -> Self:
        _ensure_unique(self.citation_ids, "citation_ids")
        return self


class OperationRecord(StrictModel):
    """Идемпотентная операция чата.

    Повтор с тем же client_operation_id возвращает прежний
    результат и вторую запись не создаёт.
    """

    client_operation_id: NonEmptyStr
    chat_id: NonEmptyStr
    operation: OperationName
    status: OperationStatus
    created_at: Instant


def _check_message(message: Message) -> None:
    thread, role = _KIND_SHAPE[message.kind]
    if message.thread != thread or message.role != role:
        raise ValueError(
            "ветка и роль не соответствуют виду сообщения"
        )
    if message.kind in _CONFIRMED_KINDS:
        if message.status != "confirmed":
            raise ValueError("принятое сообщение подтверждено")
    elif message.status not in _ANSWER_STATUSES:
        raise ValueError("недопустимый статус ответа")
    _ensure_unique(message.message_refs, "message_refs")
    _check_links(message)


def _check_links(message: Message) -> None:
    is_main_answer = message.kind == "answer"
    if is_main_answer and message.query_scope is None:
        raise ValueError("у основного ответа есть query_scope")
    if not is_main_answer and message.query_scope is not None:
        raise ValueError("query_scope только у основного ответа")
    if message.kind in _ANSWER_KINDS and message.reply_to is None:
        raise ValueError("у ответа есть reply_to")
    if message.kind not in _ANSWER_KINDS and message.reply_to is not None:
        raise ValueError("reply_to только у ответа")
    side = message.kind in _SIDE_KINDS
    if side and message.boundary_message_id is None:
        raise ValueError("у бокового сообщения есть граница")
    if not side and message.boundary_message_id is not None:
        raise ValueError("граница только у бокового сообщения")
    if message.answer_id is not None and not is_main_answer:
        raise ValueError("answer_id только у основного ответа")
    if (
        is_main_answer
        and message.status in _READY_STATUSES
        and message.answer_id is None
    ):
        raise ValueError("у готового ответа есть answer_id")
    if (
        is_main_answer
        and message.status in _OPEN_STATUSES
        and message.answer_id is not None
    ):
        raise ValueError("у незавершённого ответа нет answer_id")
