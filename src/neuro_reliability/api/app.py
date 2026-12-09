"""Приложение FastAPI сервиса чатов."""

from __future__ import annotations

import logging
from collections.abc import Callable

from fastapi import FastAPI
from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from neuro_reliability.api.catalog import Catalog
from neuro_reliability.api.catalog import StaticCatalog
from neuro_reliability.api.errors import ApiError
from neuro_reliability.api.identity import IdentityDirectory
from neuro_reliability.api.identity import default_identity_path
from neuro_reliability.api.identity import load_dev_identity
from neuro_reliability.api.openapi import attach_openapi
from neuro_reliability.api.routes import router
from neuro_reliability.api.store import ChatStore

logger = logging.getLogger(__name__)
_DESCRIPTION = (
    "HTTP API чатов. Основной ответ принимается с кодом 202, "
    "готовность читается опросом сообщения. "
    "Ошибки — конверт code, message, retryable. "
    "Пользователь v3 передаётся заголовком X-User-Id."
)


def create_app(
    *,
    identity: IdentityDirectory | None = None,
    catalog: Catalog | None = None,
    store: ChatStore | None = None,
    clock: Callable[[], str] | None = None,
) -> FastAPI:
    """Собрать сервис чатов.

    Без аргументов берутся пользователи config/identity/v3-dev.yaml
    и пустой каталог снимка CS-dev. Переданное хранилище
    важнее каталога: у хранилища уже есть свой каталог.
    """
    resolved_identity = (
        identity
        if identity is not None
        else load_dev_identity(default_identity_path())
    )
    if store is None:
        resolved_catalog = (
            catalog if catalog is not None else StaticCatalog("CS-dev")
        )
        resolved_store = ChatStore(resolved_catalog, clock=clock)
    else:
        resolved_store = store
    app = FastAPI(
        title="Сервис чатов",
        version="0.1.0",
        description=_DESCRIPTION,
    )
    app.state.identity = resolved_identity
    app.state.store = resolved_store
    app.include_router(router)
    _install_errors(app)
    attach_openapi(app)
    return app


def _install_errors(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    def _api_error(
        request: Request,
        exc: ApiError,
    ) -> JSONResponse:
        del request
        return JSONResponse(
            status_code=exc.status_code,
            content=exc.envelope(),
        )

    @app.exception_handler(RequestValidationError)
    def _invalid(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        del request
        places = [str(item.get("loc")) for item in exc.errors()]
        logger.info("запрос отклонён: %s", places)
        body = ApiError(
            422,
            "invalid_request",
            "Запрос не соответствует контракту",
            retryable=False,
        )
        return JSONResponse(status_code=422, content=body.envelope())

    @app.exception_handler(StarletteHTTPException)
    def _http(
        request: Request,
        exc: StarletteHTTPException,
    ) -> JSONResponse:
        del request
        if exc.status_code == 404:
            code = "not_found"
            message = "Маршрут не найден"
        else:
            code = "http_error"
            message = "Запрос отклонён"
        body = ApiError(
            exc.status_code,
            code,
            message,
            retryable=exc.status_code >= 500,
        )
        return JSONResponse(
            status_code=exc.status_code,
            content=body.envelope(),
        )
