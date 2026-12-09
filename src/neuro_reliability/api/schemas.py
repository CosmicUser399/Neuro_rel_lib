"""Тела и ответы HTTP сервиса чатов."""

from __future__ import annotations

from typing import Self

from pydantic import Field
from pydantic import model_validator

from neuro_reliability.api.catalog import CatalogEntry
from neuro_reliability.chat.contracts import Chat
from neuro_reliability.chat.contracts import Message
from neuro_reliability.chat.contracts import Selection
from neuro_reliability.chat.contracts import Summary
from neuro_reliability.models.base import NonEmptyStr
from neuro_reliability.models.base import StrictModel
from neuro_reliability.models.base import _ensure_unique
from neuro_reliability.query.contracts import AnswerPayload
from neuro_reliability.query.contracts import Citation
from neuro_reliability.query.contracts import ScopeMode


class CreateChat(StrictModel):
    """Создание чата."""

    client_operation_id: NonEmptyStr


class SelectionInput(StrictModel):
    """Новый выбор. revision — ревизия, которую видит клиент."""

    mode: ScopeMode
    revision: int = Field(ge=1)
    client_operation_id: NonEmptyStr
    document_ids: list[NonEmptyStr] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique(self) -> Self:
        _ensure_unique(self.document_ids, "document_ids")
        return self


class SelectionSnapshot(StrictModel):
    """Выбор, с которым клиент отправляет вопрос."""

    mode: ScopeMode
    revision: int = Field(ge=1)
    document_ids: list[NonEmptyStr] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique(self) -> Self:
        _ensure_unique(self.document_ids, "document_ids")
        return self


class PostMessage(StrictModel):
    """Основной вопрос."""

    client_operation_id: NonEmptyStr
    text: NonEmptyStr
    selection: SelectionSnapshot


class AcceptedQuery(StrictModel):
    """Принятый вопрос и ещё не готовый ответ. Код HTTP — 202."""

    question: Message
    answer: Message


class MessageView(StrictModel):
    """Сообщение и полезная нагрузка, если ответ уже собран."""

    message: Message
    answer: AnswerPayload | None = None


class SideRequest(StrictModel):
    """Вопрос бокового чата и граница основного диалога."""

    client_operation_id: NonEmptyStr
    text: NonEmptyStr
    seen_boundary_message_id: NonEmptyStr


class SideAccepted(StrictModel):
    """Принятое боковое сообщение.

    suggest_main_search заполняет классификатор V3-C03.
    До него флаг ложен. answer появляется вместе с ним.
    """

    message: Message
    suggest_main_search: bool
    answer: Message | None = None


class SummaryRequest(StrictModel):
    """Команда резюме."""

    client_operation_id: NonEmptyStr


class SummaryAccepted(StrictModel):
    """Новое неизменяемое резюме и его сообщение."""

    summary: Summary
    message: Message


class DeleteChat(StrictModel):
    """Мягкое удаление чата."""

    client_operation_id: NonEmptyStr


class ViewStateInput(StrictModel):
    """Позиция просмотра."""

    anchor_message_id: NonEmptyStr


class ViewState(StrictModel):
    """Сохранённая позиция чата."""

    chat_id: NonEmptyStr
    anchor_message_id: NonEmptyStr


class SourceView(StrictModel):
    """Карточка источника.

    quote, parent_context и pdf_page есть только при
    show_fragment. Иначе клиент видит реквизиты.
    """

    citation: Citation
    snapshot_id: NonEmptyStr
    show_fragment: bool
    quote: NonEmptyStr | None = None
    parent_context: NonEmptyStr | None = None
    pdf_page: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _fragment(self) -> Self:
        if self.show_fragment:
            if self.quote is None:
                raise ValueError("при show_fragment есть quote")
            return self
        hidden = (
            self.quote is not None
            or self.parent_context is not None
            or self.pdf_page is not None
        )
        if hidden:
            raise ValueError(
                "без show_fragment фрагмент не передаётся"
            )
        return self


class Workspace(StrictModel):
    """Рабочий экран: чаты, каталог и открытый диалог.

    anchor_message_id — сохранённая позиция активного чата.
    notice есть, если запрошенный чат недоступен.
    """

    chats: list[Chat]
    catalog: list[CatalogEntry]
    corpus_snapshot_id: NonEmptyStr
    messages: list[Message] = Field(default_factory=list)
    active_chat: Chat | None = None
    selection: Selection | None = None
    anchor_message_id: NonEmptyStr | None = None
    notice: NonEmptyStr | None = None
