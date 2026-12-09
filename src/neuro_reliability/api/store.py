"""Память чатов до хранилища V3-C01.

Сообщения не меняются на месте: в список пишется копия.
Повтор client_operation_id возвращает прежний результат.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from dataclasses import field
from datetime import UTC
from datetime import datetime
from typing import Any
from typing import cast

from neuro_reliability.api.catalog import Catalog
from neuro_reliability.api.catalog import CatalogEntry
from neuro_reliability.api.errors import ApiError
from neuro_reliability.api.schemas import AcceptedQuery
from neuro_reliability.api.schemas import MessageView
from neuro_reliability.api.schemas import PostMessage
from neuro_reliability.api.schemas import SelectionInput
from neuro_reliability.api.schemas import SelectionSnapshot
from neuro_reliability.api.schemas import SideAccepted
from neuro_reliability.api.schemas import SideRequest
from neuro_reliability.api.schemas import SourceView
from neuro_reliability.api.schemas import SummaryAccepted
from neuro_reliability.api.schemas import SummaryRequest
from neuro_reliability.api.schemas import ViewState
from neuro_reliability.api.schemas import ViewStateInput
from neuro_reliability.api.schemas import Workspace
from neuro_reliability.chat.context_card import ContextCard
from neuro_reliability.chat.contracts import Chat
from neuro_reliability.chat.contracts import Message
from neuro_reliability.chat.contracts import OperationRecord
from neuro_reliability.chat.contracts import OperationStatus
from neuro_reliability.chat.contracts import Selection
from neuro_reliability.chat.contracts import Summary
from neuro_reliability.models import new_id
from neuro_reliability.query.assemble import assemble_query_request
from neuro_reliability.query.contracts import AnswerPayload
from neuro_reliability.query.contracts import EmptyAdmission
from neuro_reliability.query.contracts import QueryRequest
from neuro_reliability.query.contracts import ensure_answer_in_scope

logger = logging.getLogger(__name__)
_NEW_TITLE = "Новый чат"
_ABSENT = object()
_READY = frozenset({"complete", "partial", "abstained"})


def utc_now() -> str:
    """Текущий момент UTC с суффиксом Z."""
    moment = datetime.now(UTC)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class _Saved:
    name: str
    value: object


@dataclass
class _ChatState:
    chat: Chat
    selection: Selection
    messages: list[Message] = field(default_factory=list)
    summaries: list[Summary] = field(default_factory=list)
    cards: list[ContextCard] = field(default_factory=list)
    answers: dict[str, AnswerPayload] = field(default_factory=dict)
    requests: dict[str, QueryRequest] = field(default_factory=dict)
    operations: dict[str, _Saved] = field(default_factory=dict)
    records: list[OperationRecord] = field(default_factory=list)
    anchor: str | None = None


def _not_found() -> ApiError:
    return ApiError(
        404,
        "not_found",
        "Чат не найден",
        retryable=False,
    )


def _recall(saved: _Saved | None, name: str) -> object:
    if saved is None:
        return _ABSENT
    if saved.name != name:
        raise ApiError(
            409,
            "operation_conflict",
            "Идентификатор операции уже использован",
            retryable=False,
        )
    return saved.value


def _confirmed_main(message: Message) -> bool:
    if message.thread != "main":
        return False
    if message.kind == "question" and message.status == "confirmed":
        return True
    return message.kind == "answer" and message.status in _READY


class ChatStore:
    """Операции чатов в памяти процесса."""

    def __init__(
        self,
        catalog: Catalog,
        *,
        clock: Callable[[], str] | None = None,
        max_pairs: int = 2,
    ) -> None:
        if max_pairs not in (1, 2):
            raise ValueError("в запрос входят одна или две пары")
        self._catalog = catalog
        self._clock = utc_now if clock is None else clock
        self._max_pairs = max_pairs
        self._chats: dict[str, _ChatState] = {}
        self._created: dict[tuple[str, str], _Saved] = {}

    def create_chat(
        self,
        user_id: str,
        client_operation_id: str,
    ) -> Chat:
        """Создать чат в режиме всех документов."""
        key = (user_id, client_operation_id)
        found = _recall(self._created.get(key), "create")
        if found is not _ABSENT:
            return cast(Chat, found)
        now = self._clock()
        chat_id = new_id()
        chat = Chat(
            chat_id=chat_id,
            owner_user_id=user_id,
            title=_NEW_TITLE,
            created_at=now,
            updated_at=now,
            selection_revision=1,
        )
        selection = Selection(
            chat_id=chat_id,
            revision=1,
            mode="all_available",
            updated_at=now,
        )
        self._chats[chat_id] = _ChatState(
            chat=chat,
            selection=selection,
        )
        self._created[key] = _Saved("create", chat)
        return chat

    def update_selection(
        self,
        user_id: str,
        chat_id: str,
        body: SelectionInput,
    ) -> Selection:
        """Сохранить новую ревизию выбора."""
        state = self._owned(user_id, chat_id)
        found = _recall(
            state.operations.get(body.client_operation_id),
            "selection",
        )
        if found is not _ABSENT:
            return cast(Selection, found)
        self._ensure_live(state)
        if body.revision != state.selection.revision:
            raise ApiError(
                409,
                "stale_selection",
                "Ревизия выбора устарела",
                retryable=False,
            )
        if body.mode == "all_available" and body.document_ids:
            raise ApiError(
                422,
                "invalid_selection",
                "В режиме всех документов список пуст",
                retryable=False,
            )
        self._ensure_admitted(user_id, body.document_ids)
        now = self._clock()
        revision = state.selection.revision + 1
        selection = Selection(
            chat_id=chat_id,
            revision=revision,
            mode=body.mode,
            document_ids=list(body.document_ids),
            updated_at=now,
        )
        state.selection = selection
        state.chat = state.chat.model_copy(
            update={
                "selection_revision": revision,
                "updated_at": now,
            }
        )
        state.operations[body.client_operation_id] = _Saved(
            "selection",
            selection,
        )
        return selection

    def post_message(
        self,
        user_id: str,
        chat_id: str,
        body: PostMessage,
    ) -> AcceptedQuery:
        """Принять основной вопрос и поставить ответ в pending."""
        state = self._owned(user_id, chat_id)
        found = _recall(
            state.operations.get(body.client_operation_id),
            "main_query",
        )
        if found is not _ABSENT:
            return cast(AcceptedQuery, found)
        self._ensure_live(state)
        self._require_same_selection(state, body.selection)
        if (
            state.selection.mode == "documents"
            and not state.selection.document_ids
        ):
            raise ApiError(
                409,
                "empty_selection",
                "Выберите документы",
                retryable=False,
            )
        request = self._build_request(user_id, state, body.text)
        asked_at = self._clock()
        answered_at = self._clock()
        question_id = new_id()
        answer_id = new_id()
        question = Message(
            message_id=question_id,
            chat_id=chat_id,
            thread="main",
            role="user",
            kind="question",
            text=body.text,
            status="confirmed",
            client_operation_id=body.client_operation_id,
            created_at=asked_at,
        )
        answer = Message(
            message_id=answer_id,
            chat_id=chat_id,
            thread="main",
            role="assistant",
            kind="answer",
            text="Ответ готовится",
            status="pending",
            client_operation_id=body.client_operation_id,
            created_at=answered_at,
            reply_to=question_id,
            query_scope=request.query_scope,
        )
        accepted = AcceptedQuery(question=question, answer=answer)
        updates: dict[str, object] = {"updated_at": answered_at}
        if state.chat.title == _NEW_TITLE:
            updates["title"] = body.text
        state.chat = state.chat.model_copy(update=updates)
        state.messages.extend((question, answer))
        state.requests[answer_id] = request
        state.records.append(
            OperationRecord(
                client_operation_id=body.client_operation_id,
                chat_id=chat_id,
                operation="main_query",
                status="pending",
                created_at=asked_at,
            )
        )
        state.operations[body.client_operation_id] = _Saved(
            "main_query",
            accepted,
        )
        return accepted

    def get_message(
        self,
        user_id: str,
        chat_id: str,
        message_id: str,
    ) -> MessageView:
        """Состояние сообщения для опроса."""
        state = self._live(user_id, chat_id)
        message = _find_message(state, message_id)
        if message is None:
            raise ApiError(
                404,
                "not_found",
                "Сообщение не найдено",
                retryable=False,
            )
        data: dict[str, Any] = {"message": message}
        answer = state.answers.get(message_id)
        if answer is not None:
            data["answer"] = answer
        return MessageView.model_validate(data)

    def post_side_message(
        self,
        user_id: str,
        chat_id: str,
        body: SideRequest,
    ) -> SideAccepted:
        """Принять боковой вопрос в пределах подтверждённой границы."""
        state = self._owned(user_id, chat_id)
        found = _recall(
            state.operations.get(body.client_operation_id),
            "side_query",
        )
        if found is not _ABSENT:
            return cast(SideAccepted, found)
        self._ensure_live(state)
        confirmed = _confirmed(state)
        if body.seen_boundary_message_id not in {
            item.message_id for item in confirmed
        }:
            code = (
                "no_confirmed_messages"
                if not confirmed
                else "stale_boundary"
            )
            detail = (
                "В основном чате ещё нет подтверждённых сообщений"
                if not confirmed
                else "Граница бокового чата не подтверждена"
            )
            raise ApiError(409, code, detail, retryable=False)
        now = self._clock()
        message = Message(
            message_id=new_id(),
            chat_id=chat_id,
            thread="side",
            role="user",
            kind="side_question",
            text=body.text,
            status="confirmed",
            client_operation_id=body.client_operation_id,
            created_at=now,
            boundary_message_id=body.seen_boundary_message_id,
            message_refs=[body.seen_boundary_message_id],
        )
        accepted = SideAccepted(
            message=message,
            suggest_main_search=False,
        )
        state.messages.append(message)
        state.chat = state.chat.model_copy(
            update={"updated_at": now}
        )
        state.records.append(
            OperationRecord(
                client_operation_id=body.client_operation_id,
                chat_id=chat_id,
                operation="side_query",
                status="complete",
                created_at=now,
            )
        )
        state.operations[body.client_operation_id] = _Saved(
            "side_query",
            accepted,
        )
        return accepted

    def post_summary(
        self,
        user_id: str,
        chat_id: str,
        body: SummaryRequest,
    ) -> SummaryAccepted:
        """Собрать резюме по подтверждённой основной истории."""
        state = self._owned(user_id, chat_id)
        found = _recall(
            state.operations.get(body.client_operation_id),
            "summary",
        )
        if found is not _ABSENT:
            return cast(SummaryAccepted, found)
        self._ensure_live(state)
        confirmed = _confirmed(state)
        if not confirmed:
            raise ApiError(
                409,
                "no_confirmed_messages",
                "В основном чате ещё нет подтверждённых сообщений",
                retryable=False,
            )
        boundary = confirmed[-1]
        boundary_at = _index_of(state, boundary.message_id)
        questions = [
            item.text
            for index, item in enumerate(state.messages)
            if index <= boundary_at
            and item.kind == "question"
            and item.status == "confirmed"
        ]
        if not questions:
            raise ApiError(
                409,
                "no_confirmed_messages",
                "В основном чате ещё нет подтверждённых сообщений",
                retryable=False,
            )
        text = "\n".join(f"Вопрос: {item}" for item in questions)
        citation_ids = _citations_until(state, boundary_at)
        now = self._clock()
        message = Message(
            message_id=new_id(),
            chat_id=chat_id,
            thread="side",
            role="assistant",
            kind="summary",
            text=text,
            status="confirmed",
            client_operation_id=body.client_operation_id,
            created_at=now,
            boundary_message_id=boundary.message_id,
            message_refs=[item.message_id for item in confirmed],
        )
        summary = Summary(
            summary_id=new_id(),
            chat_id=chat_id,
            message_id=message.message_id,
            boundary_message_id=boundary.message_id,
            text=text,
            citation_ids=citation_ids,
            created_at=now,
        )
        accepted = SummaryAccepted(summary=summary, message=message)
        state.messages.append(message)
        state.summaries.append(summary)
        state.chat = state.chat.model_copy(
            update={"updated_at": now}
        )
        state.records.append(
            OperationRecord(
                client_operation_id=body.client_operation_id,
                chat_id=chat_id,
                operation="summary",
                status="complete",
                created_at=now,
            )
        )
        state.operations[body.client_operation_id] = _Saved(
            "summary",
            accepted,
        )
        return accepted

    def delete_chat(
        self,
        user_id: str,
        chat_id: str,
        client_operation_id: str,
    ) -> None:
        """Мягко удалить чат и отменить выполняющиеся операции."""
        state = self._owned(user_id, chat_id)
        found = _recall(
            state.operations.get(client_operation_id),
            "delete",
        )
        if found is not _ABSENT:
            return
        self._ensure_live(state)
        now = self._clock()
        state.messages = [
            (
                item.model_copy(update={"status": "cancelled"})
                if item.kind == "answer" and item.status == "pending"
                else item
            )
            for item in state.messages
        ]
        state.records = [
            (
                item.model_copy(update={"status": "cancelled"})
                if item.status == "pending"
                else item
            )
            for item in state.records
        ]
        state.chat = state.chat.model_copy(
            update={"deleted_at": now, "updated_at": now}
        )
        state.cards.clear()
        state.anchor = None
        state.records.append(
            OperationRecord(
                client_operation_id=client_operation_id,
                chat_id=chat_id,
                operation="delete",
                status="complete",
                created_at=now,
            )
        )
        state.operations[client_operation_id] = _Saved("delete", None)

    def get_citation(
        self,
        user_id: str,
        chat_id: str,
        citation_id: str,
    ) -> SourceView:
        """Реквизиты цитаты. Фрагмент — только при show_fragment."""
        state = self._live(user_id, chat_id)
        for payload in state.answers.values():
            view = self._citation_view(user_id, payload, citation_id)
            if view is not None:
                return view
        raise ApiError(
            404,
            "not_found",
            "Источник не найден",
            retryable=False,
        )

    def get_context_card(
        self,
        user_id: str,
        chat_id: str,
    ) -> ContextCard:
        """Последняя готовая ревизия карточки."""
        state = self._live(user_id, chat_id)
        if not state.cards:
            raise ApiError(
                404,
                "not_found",
                "Карточка контекста не найдена",
                retryable=False,
            )
        return max(state.cards, key=lambda item: item.revision)

    def put_view_state(
        self,
        user_id: str,
        chat_id: str,
        body: ViewStateInput,
    ) -> ViewState:
        """Запомнить позицию просмотра."""
        state = self._live(user_id, chat_id)
        if _find_message(state, body.anchor_message_id) is None:
            raise ApiError(
                422,
                "unknown_anchor",
                "Сообщение позиции не найдено",
                retryable=False,
            )
        state.anchor = body.anchor_message_id
        return ViewState(
            chat_id=chat_id,
            anchor_message_id=body.anchor_message_id,
        )

    def workspace(
        self,
        user_id: str,
        chat_id: str | None,
    ) -> Workspace:
        """Чаты пользователя, каталог и открытый диалог."""
        chats = [
            state.chat
            for state in self._chats.values()
            if state.chat.owner_user_id == user_id
            and state.chat.deleted_at is None
        ]
        chats.sort(
            key=lambda item: (item.updated_at, item.chat_id),
            reverse=True,
        )
        data: dict[str, Any] = {
            "chats": chats,
            "catalog": self._catalog.entries(user_id),
            "corpus_snapshot_id": self._catalog.corpus_snapshot_id(),
            "messages": [],
        }
        if chat_id is None:
            return Workspace.model_validate(data)
        state = self._chats.get(chat_id)
        visible = (
            state is not None
            and state.chat.owner_user_id == user_id
            and state.chat.deleted_at is None
        )
        if not visible or state is None:
            data["notice"] = "Чат не найден"
            return Workspace.model_validate(data)
        data["active_chat"] = state.chat
        data["selection"] = state.selection
        data["messages"] = list(state.messages)
        if state.anchor is not None:
            data["anchor_message_id"] = state.anchor
        return Workspace.model_validate(data)

    def record_answer(
        self,
        chat_id: str,
        message_id: str,
        payload: AnswerPayload,
    ) -> None:
        """Записать ответ сервиса запросов в ожидающее сообщение.

        Удалённый чат ответ не принимает и не восстанавливается.
        Статус clarification зарезервирован и не сохраняется.
        """
        state = self._chats.get(chat_id)
        if state is None or state.chat.deleted_at is not None:
            logger.info("ответ отброшен: чат недоступен")
            raise _not_found()
        message = _find_message(state, message_id)
        if message is None or message.kind != "answer":
            raise ValueError("полезная нагрузка пишется в основной ответ")
        if message.status != "pending":
            raise ValueError("ответ уже завершён")
        if payload.status == "clarification":
            raise ValueError("статус clarification зарезервирован")
        scope = message.query_scope
        if scope is None:
            raise ValueError("у основного ответа есть query_scope")
        ensure_answer_in_scope(scope, payload)
        updated = message.model_copy(
            update={
                "status": payload.status,
                "answer_id": payload.answer_id,
                "text": _answer_text(payload),
            }
        )
        _replace_message(state, updated)
        state.answers[message_id] = payload
        operation_status: OperationStatus = (
            "failed" if payload.status == "failed" else "complete"
        )
        _finish_operation(
            state,
            message.client_operation_id,
            operation_status,
        )

    def save_context_card(self, card: ContextCard) -> None:
        """Добавить ревизию. Повтор того же номера отклоняется."""
        state = self._chats.get(card.chat_id)
        if state is None or state.chat.deleted_at is not None:
            raise _not_found()
        if any(item.revision == card.revision for item in state.cards):
            raise ValueError("повторная запись revision")
        state.cards.append(card)

    def query_request(
        self,
        user_id: str,
        chat_id: str,
        message_id: str,
    ) -> QueryRequest:
        """Запрос, собранный для основного ответа."""
        state = self._live(user_id, chat_id)
        request = state.requests.get(message_id)
        if request is None:
            raise ApiError(
                404,
                "not_found",
                "Запрос не найден",
                retryable=False,
            )
        return request

    def operation_records(
        self,
        user_id: str,
        chat_id: str,
    ) -> list[OperationRecord]:
        """Журнал операций владельца, включая удалённый чат."""
        return list(self._owned(user_id, chat_id).records)

    def _build_request(
        self,
        user_id: str,
        state: _ChatState,
        question: str,
    ) -> QueryRequest:
        visible = self._catalog.entries(user_id)
        allowed = {item.document_id for item in visible}
        if state.selection.mode == "documents":
            requested = list(state.selection.document_ids)
            admitted = [item for item in requested if item in allowed]
        else:
            requested = []
            admitted = [item.document_id for item in visible]
        card = (
            max(state.cards, key=lambda item: item.revision)
            if state.cards
            else None
        )
        try:
            return assemble_query_request(
                request_id=new_id(),
                question=question,
                mode=state.selection.mode,
                requested_document_ids=requested,
                admitted_document_ids=admitted,
                corpus_snapshot_id=self._catalog.corpus_snapshot_id(),
                user_id=user_id,
                history=state.messages,
                context_card=card,
                max_pairs=self._max_pairs,
            )
        except EmptyAdmission as exc:
            raise ApiError(
                422,
                "no_admitted_documents",
                "Нет допущенных документов",
                retryable=False,
            ) from exc

    def _citation_view(
        self,
        user_id: str,
        payload: AnswerPayload,
        citation_id: str,
    ) -> SourceView | None:
        citation = next(
            (
                item
                for item in payload.citations
                if item.citation_id == citation_id
            ),
            None,
        )
        if citation is None:
            return None
        evidence = next(
            (
                item
                for item in payload.evidence
                if item.evidence_id == citation.evidence_id
            ),
            None,
        )
        if evidence is None:
            return None
        entry = self._entry(user_id, evidence.document_id)
        if entry is None:
            raise ApiError(
                404,
                "not_found",
                "Источник не найден",
                retryable=False,
            )
        data: dict[str, Any] = {
            "citation": citation,
            "snapshot_id": evidence.snapshot_id,
            "show_fragment": entry.show_fragment,
        }
        if entry.show_fragment:
            data["quote"] = evidence.quote
        return SourceView.model_validate(data)

    def _entry(
        self,
        user_id: str,
        document_id: str,
    ) -> CatalogEntry | None:
        for item in self._catalog.entries(user_id):
            if item.document_id == document_id:
                return item
        return None

    def _ensure_admitted(
        self,
        user_id: str,
        document_ids: list[str],
    ) -> None:
        allowed = {
            item.document_id
            for item in self._catalog.entries(user_id)
        }
        if any(item not in allowed for item in document_ids):
            raise ApiError(
                422,
                "document_not_admitted",
                "Документ не допущен",
                retryable=False,
            )

    def _owned(self, user_id: str, chat_id: str) -> _ChatState:
        state = self._chats.get(chat_id)
        if state is None or state.chat.owner_user_id != user_id:
            raise _not_found()
        return state

    def _live(self, user_id: str, chat_id: str) -> _ChatState:
        state = self._owned(user_id, chat_id)
        self._ensure_live(state)
        return state

    def _ensure_live(self, state: _ChatState) -> None:
        if state.chat.deleted_at is not None:
            raise _not_found()

    def _require_same_selection(
        self,
        state: _ChatState,
        selection: SelectionSnapshot,
    ) -> None:
        current = (
            state.selection.mode,
            tuple(state.selection.document_ids),
            state.selection.revision,
        )
        incoming = (
            selection.mode,
            tuple(selection.document_ids),
            selection.revision,
        )
        if current != incoming:
            raise ApiError(
                409,
                "stale_selection",
                "Выбор документов устарел",
                retryable=False,
            )


def _find_message(state: _ChatState, message_id: str) -> Message | None:
    for item in state.messages:
        if item.message_id == message_id:
            return item
    return None


def _replace_message(state: _ChatState, message: Message) -> None:
    state.messages = [
        message if item.message_id == message.message_id else item
        for item in state.messages
    ]


def _confirmed(state: _ChatState) -> list[Message]:
    return [item for item in state.messages if _confirmed_main(item)]


def _index_of(state: _ChatState, message_id: str) -> int:
    for index, item in enumerate(state.messages):
        if item.message_id == message_id:
            return index
    raise ValueError("сообщение границы отсутствует")


def _citations_until(state: _ChatState, boundary_at: int) -> list[str]:
    found: list[str] = []
    for index, item in enumerate(state.messages):
        if index > boundary_at or item.kind != "answer":
            continue
        payload = state.answers.get(item.message_id)
        if payload is None:
            continue
        found.extend(
            citation.citation_id for citation in payload.citations
        )
    return found


def _answer_text(payload: AnswerPayload) -> str:
    parts = [item.text for item in payload.sections]
    if parts:
        return "\n\n".join(parts)
    gaps = [item.description for item in payload.gaps]
    if gaps:
        return "\n".join(gaps)
    return "Ответ без нормативных разделов"


def _finish_operation(
    state: _ChatState,
    operation_id: str,
    status: OperationStatus,
) -> None:
    state.records = [
        (
            item.model_copy(update={"status": status})
            if (
                item.client_operation_id == operation_id
                and item.status == "pending"
            )
            else item
        )
        for item in state.records
    ]
