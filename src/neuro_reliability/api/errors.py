"""Конверт ошибки HTTP."""

from __future__ import annotations

from neuro_reliability.models.base import NonEmptyStr
from neuro_reliability.models.base import StrictModel


class ErrorEnvelope(StrictModel):
    """Ошибка API. retryable — тот же запрос можно повторить."""

    code: NonEmptyStr
    message: NonEmptyStr
    retryable: bool


class ApiError(Exception):
    """Ошибка операции, которую видит клиент."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        *,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.retryable = retryable

    def envelope(self) -> dict[str, object]:
        """Тело ответа без лишних полей."""
        body = ErrorEnvelope(
            code=self.code,
            message=self.message,
            retryable=self.retryable,
        )
        dumped = body.model_dump()
        if not isinstance(dumped, dict):
            raise RuntimeError("конверт ошибки должен быть объектом")
        return dumped
