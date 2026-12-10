"""Маршруты сервиса чатов."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated
from typing import Any

from fastapi import APIRouter
from fastapi import Depends
from fastapi import Request
from fastapi import Security
from fastapi.responses import Response
from fastapi.routing import APIRoute
from fastapi.security import APIKeyHeader

from neuro_reliability.api.catalog import CatalogEntry
from neuro_reliability.api.errors import ErrorEnvelope
from neuro_reliability.api.identity import IdentityDirectory
from neuro_reliability.api.schemas import AcceptedQuery
from neuro_reliability.api.schemas import CreateChat
from neuro_reliability.api.schemas import DeleteChat
from neuro_reliability.api.schemas import MessageView
from neuro_reliability.api.schemas import PostMessage
from neuro_reliability.api.schemas import SelectionInput
from neuro_reliability.api.schemas import SideAccepted
from neuro_reliability.api.schemas import SideRequest
from neuro_reliability.api.schemas import SourceView
from neuro_reliability.api.schemas import SummaryAccepted
from neuro_reliability.api.schemas import SummaryRequest
from neuro_reliability.api.schemas import ViewState
from neuro_reliability.api.schemas import ViewStateInput
from neuro_reliability.api.schemas import Workspace
from neuro_reliability.api.store import ChatStore
from neuro_reliability.chat.context_card import ContextCard
from neuro_reliability.chat.contracts import Chat
from neuro_reliability.chat.contracts import Selection

_USER_HEADER = APIKeyHeader(
    name="X-User-Id",
    auto_error=False,
    scheme_name="DevUser",
    description="Идентификатор пользователя из конфигурации v3",
)


class _OmitNoneRoute(APIRoute):
    """JSON-ответ без явных null."""

    def __init__(
        self,
        path: str,
        endpoint: Callable[..., Any],
        **kwargs: Any,
    ) -> None:
        kwargs["response_model_exclude_none"] = True
        super().__init__(path, endpoint, **kwargs)


def _errors(*codes: int) -> dict[int | str, dict[str, Any]]:
    descriptions = {
        401: "Пользователь не опознан",
        404: "Чат не найден",
        409: "Конфликт состояния",
        422: "Запрос отклонён",
    }
    found: dict[int | str, dict[str, Any]] = {}
    for code in codes:
        found[code] = {
            "model": ErrorEnvelope,
            "description": descriptions[code],
        }
    return found


def _identity(request: Request) -> IdentityDirectory:
    identity = request.app.state.identity
    if not isinstance(identity, IdentityDirectory):
        raise RuntimeError("идентификация не настроена")
    return identity


def _store(request: Request) -> ChatStore:
    store = request.app.state.store
    if not isinstance(store, ChatStore):
        raise RuntimeError("хранилище чатов не настроено")
    return store


def current_user(
    request: Request,
    header: Annotated[str | None, Security(_USER_HEADER)],
) -> str:
    """Пользователь заголовка X-User-Id."""
    return _identity(request).require(header)


CurrentUser = Annotated[str, Depends(current_user)]
router = APIRouter(route_class=_OmitNoneRoute)


@router.get("/api/health", include_in_schema=False)
def health() -> dict[str, str]:
    """Готовность процесса. В контракт чатов не входит."""
    return {"status": "ok"}


@router.get(
    "/api/workspace",
    response_model=Workspace,
    operation_id="get_workspace",
    summary="Загрузка рабочего экрана",
    responses=_errors(401),
)
def get_workspace(
    request: Request,
    user_id: CurrentUser,
    chat_id: str | None = None,
) -> Workspace:
    """Чаты, каталог и состояние открытого диалога."""
    return _store(request).workspace(user_id, chat_id)


@router.get(
    "/api/catalog",
    response_model=list[CatalogEntry],
    operation_id="get_catalog",
    summary="Каталог доступных документов",
    responses=_errors(401),
)
def get_catalog(
    request: Request,
    user_id: CurrentUser,
) -> list[CatalogEntry]:
    """Документы, которые пользователь может выбрать."""
    return _store(request).workspace(user_id, None).catalog


@router.post(
    "/api/chats",
    response_model=Chat,
    status_code=201,
    operation_id="create_chat",
    summary="Создание чата",
    responses=_errors(401, 422),
)
def create_chat(
    body: CreateChat,
    request: Request,
    user_id: CurrentUser,
) -> Chat:
    """Чат с режимом всех доступных документов."""
    return _store(request).create_chat(
        user_id,
        body.client_operation_id,
    )


@router.put(
    "/api/chats/{chat_id}/selection",
    response_model=Selection,
    operation_id="put_selection",
    summary="Выбор документов",
    responses=_errors(401, 404, 409, 422),
)
def put_selection(
    chat_id: str,
    body: SelectionInput,
    request: Request,
    user_id: CurrentUser,
) -> Selection:
    """Новая ревизия выбора. Устаревшая ревизия — 409."""
    return _store(request).update_selection(user_id, chat_id, body)


@router.post(
    "/api/chats/{chat_id}/messages",
    response_model=AcceptedQuery,
    status_code=202,
    operation_id="post_message",
    summary="Основной запрос",
    responses=_errors(401, 404, 409, 422),
)
def post_message(
    chat_id: str,
    body: PostMessage,
    request: Request,
    user_id: CurrentUser,
) -> AcceptedQuery:
    """202: вопрос подтверждён, ответ ещё готовится."""
    return _store(request).post_message(user_id, chat_id, body)


@router.get(
    "/api/chats/{chat_id}/messages/{message_id}",
    response_model=MessageView,
    operation_id="get_message",
    summary="Состояние сообщения",
    responses=_errors(401, 404),
)
def get_message(
    chat_id: str,
    message_id: str,
    request: Request,
    user_id: CurrentUser,
) -> MessageView:
    """Опрос готовности ответа."""
    return _store(request).get_message(user_id, chat_id, message_id)


@router.post(
    "/api/chats/{chat_id}/side-messages",
    response_model=SideAccepted,
    status_code=201,
    operation_id="post_side_message",
    summary="Боковой запрос",
    responses=_errors(401, 404, 409, 422),
)
def post_side_message(
    chat_id: str,
    body: SideRequest,
    request: Request,
    user_id: CurrentUser,
) -> SideAccepted:
    """Вопрос в пределах подтверждённой границы основного чата."""
    return _store(request).post_side_message(user_id, chat_id, body)


@router.post(
    "/api/chats/{chat_id}/summaries",
    response_model=SummaryAccepted,
    status_code=201,
    operation_id="post_summary",
    summary="Резюме чата",
    responses=_errors(401, 404, 409, 422),
)
def post_summary(
    chat_id: str,
    body: SummaryRequest,
    request: Request,
    user_id: CurrentUser,
) -> SummaryAccepted:
    """Неизменяемое резюме подтверждённой истории."""
    return _store(request).post_summary(user_id, chat_id, body)


@router.delete(
    "/api/chats/{chat_id}",
    status_code=204,
    response_class=Response,
    operation_id="delete_chat",
    summary="Удаление чата",
    responses=_errors(401, 404, 422),
)
def delete_chat(
    chat_id: str,
    body: DeleteChat,
    request: Request,
    user_id: CurrentUser,
) -> Response:
    """Мягкое удаление. Повтор той же операции снова даёт 204."""
    _store(request).delete_chat(
        user_id,
        chat_id,
        body.client_operation_id,
    )
    return Response(status_code=204)


@router.get(
    "/api/chats/{chat_id}/citations/{citation_id}",
    response_model=SourceView,
    operation_id="get_citation",
    summary="Просмотр источника",
    responses=_errors(401, 404),
)
def get_citation(
    chat_id: str,
    citation_id: str,
    request: Request,
    user_id: CurrentUser,
) -> SourceView:
    """Фрагмент, если показ разрешён, иначе только реквизиты."""
    return _store(request).get_citation(
        user_id,
        chat_id,
        citation_id,
    )


@router.get(
    "/api/chats/{chat_id}/context-card",
    response_model=ContextCard,
    operation_id="get_context_card",
    summary="Карточка контекста",
    responses=_errors(401, 404),
)
def get_context_card(
    chat_id: str,
    request: Request,
    user_id: CurrentUser,
) -> ContextCard:
    """Последняя готовая ревизия карточки."""
    return _store(request).get_context_card(user_id, chat_id)


@router.put(
    "/api/chats/{chat_id}/view-state",
    response_model=ViewState,
    operation_id="put_view_state",
    summary="Позиция просмотра",
    responses=_errors(401, 404, 422),
)
def put_view_state(
    chat_id: str,
    body: ViewStateInput,
    request: Request,
    user_id: CurrentUser,
) -> ViewState:
    """Якорь, к которому клиент вернётся при открытии чата."""
    return _store(request).put_view_state(user_id, chat_id, body)
