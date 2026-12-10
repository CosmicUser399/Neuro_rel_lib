"""Таблицы диалогов. Метки времени — не нормативные даты."""

from __future__ import annotations

from sqlalchemy import ForeignKey
from sqlalchemy import Index
from sqlalchemy import Integer
from sqlalchemy import Text
from sqlalchemy import UniqueConstraint
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.orm import Mapped
from sqlalchemy.orm import mapped_column


class Base(DeclarativeBase):
    """База прикладных таблиц чата."""


class ChatRow(Base):
    """Чат, действующий режим и ревизия выбора."""

    __tablename__ = "chats"

    chat_id: Mapped[str] = mapped_column(Text, primary_key=True)
    owner_user_id: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[str] = mapped_column(Text)
    deleted_at: Mapped[str | None] = mapped_column(Text)
    selection_mode: Mapped[str] = mapped_column(Text)
    selection_revision: Mapped[int] = mapped_column(Integer)
    selection_document_ids: Mapped[str] = mapped_column(Text)
    selection_updated_at: Mapped[str] = mapped_column(Text)


class MessageRow(Base):
    """Сообщение основного или бокового чата."""

    __tablename__ = "messages"
    __table_args__ = (
        Index("ix_messages_chat_seq", "chat_id", "seq"),
    )

    message_id: Mapped[str] = mapped_column(Text, primary_key=True)
    chat_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("chats.chat_id"),
    )
    seq: Mapped[int] = mapped_column(Integer)
    thread: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    message_text: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    client_operation_id: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(Text)
    reply_to: Mapped[str | None] = mapped_column(Text)
    boundary_message_id: Mapped[str | None] = mapped_column(Text)
    message_refs: Mapped[str] = mapped_column(Text)
    query_scope: Mapped[str | None] = mapped_column(Text)
    answer_id: Mapped[str | None] = mapped_column(Text)
    answer_payload: Mapped[str | None] = mapped_column(Text)
    query_request: Mapped[str | None] = mapped_column(Text)


class OperationRow(Base):
    """Одна операция чата. Повтор ключа не создаёт вторую строку."""

    __tablename__ = "operations"

    chat_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("chats.chat_id"),
        primary_key=True,
    )
    client_operation_id: Mapped[str] = mapped_column(
        Text,
        primary_key=True,
    )
    name: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(Text)
    result_json: Mapped[str] = mapped_column(Text)


class ChatCreateRow(Base):
    """Идемпотентное создание чата до смены заголовка."""

    __tablename__ = "chat_creates"

    owner_user_id: Mapped[str] = mapped_column(Text, primary_key=True)
    client_operation_id: Mapped[str] = mapped_column(
        Text,
        primary_key=True,
    )
    chat_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("chats.chat_id"),
    )
    result_json: Mapped[str] = mapped_column(Text)


class ViewStateRow(Base):
    """Позиция просмотра чата."""

    __tablename__ = "view_state"

    chat_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("chats.chat_id"),
        primary_key=True,
    )
    anchor_message_id: Mapped[str] = mapped_column(Text)


class SummaryRow(Base):
    """Неизменяемое резюме и его цитаты."""

    __tablename__ = "summaries"

    summary_id: Mapped[str] = mapped_column(Text, primary_key=True)
    chat_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("chats.chat_id"),
    )
    message_id: Mapped[str] = mapped_column(Text)
    boundary_message_id: Mapped[str] = mapped_column(Text)
    summary_text: Mapped[str] = mapped_column(Text)
    citation_ids: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(Text)


class ContextCardRow(Base):
    """Ревизия карточки. Пара (чат, номер) не перезаписывается."""

    __tablename__ = "context_cards"

    chat_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("chats.chat_id"),
        primary_key=True,
    )
    revision: Mapped[int] = mapped_column(Integer, primary_key=True)
    boundary_message_id: Mapped[str] = mapped_column(Text)
    card_json: Mapped[str] = mapped_column(Text)
    extractor_version: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(Text)


class BackgroundJobRow(Base):
    """Фоновая задача экстрактора или резюме."""

    __tablename__ = "background_jobs"
    __table_args__ = (
        UniqueConstraint(
            "chat_id",
            "idempotency_key",
            name="uq_background_jobs_key",
        ),
    )

    job_id: Mapped[str] = mapped_column(Text, primary_key=True)
    job_type: Mapped[str] = mapped_column(Text)
    chat_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("chats.chat_id"),
    )
    idempotency_key: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(Text)
    payload_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(Text)
