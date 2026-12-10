"""Состояние одного чата в памяти сервиса."""

from __future__ import annotations

from dataclasses import dataclass
from dataclasses import field

from neuro_reliability.chat.context_card import ContextCard
from neuro_reliability.chat.contracts import Chat
from neuro_reliability.chat.contracts import Message
from neuro_reliability.chat.contracts import OperationRecord
from neuro_reliability.chat.contracts import Selection
from neuro_reliability.chat.contracts import Summary
from neuro_reliability.query.contracts import AnswerPayload
from neuro_reliability.query.contracts import QueryRequest


@dataclass(frozen=True)
class SavedResult:
    """Прежний результат идемпотентной операции."""

    name: str
    value: object


@dataclass
class BackgroundJob:
    """Строка очереди без внешнего брокера."""

    job_id: str
    job_type: str
    idempotency_key: str
    status: str
    attempts: int
    error: str | None
    payload: dict[str, str]
    created_at: str


@dataclass
class ChatState:
    """Чат и его сообщения, операции, карточки и задачи."""

    chat: Chat
    selection: Selection
    messages: list[Message] = field(default_factory=list)
    summaries: list[Summary] = field(default_factory=list)
    cards: list[ContextCard] = field(default_factory=list)
    answers: dict[str, AnswerPayload] = field(default_factory=dict)
    requests: dict[str, QueryRequest] = field(default_factory=dict)
    operations: dict[str, SavedResult] = field(default_factory=dict)
    records: list[OperationRecord] = field(default_factory=list)
    jobs: list[BackgroundJob] = field(default_factory=list)
    anchor: str | None = None
