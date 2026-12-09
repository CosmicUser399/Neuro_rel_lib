"""Неизменяемая карточка контекста диалога."""

from __future__ import annotations

from typing import Self

from pydantic import Field
from pydantic import model_validator

from neuro_reliability.models.base import Instant
from neuro_reliability.models.base import NonEmptyStr
from neuro_reliability.models.base import StrictModel
from neuro_reliability.models.base import _ensure_unique


class ContextNorm(StrictModel):
    """Норматив карточки, собранный из ответа без модели."""

    designation: NonEmptyStr
    source_message_id: NonEmptyStr
    document_id: NonEmptyStr | None = None
    version_id: NonEmptyStr | None = None
    element_id: NonEmptyStr | None = None
    printed_path: NonEmptyStr | None = None


class ContextParameter(StrictModel):
    """Параметр среды из текста вопроса пользователя."""

    name: NonEmptyStr
    value: NonEmptyStr
    source_message_id: NonEmptyStr
    unit: NonEmptyStr | None = None


class ContextConstraint(StrictModel):
    """Ограничение словами пользователя."""

    text: NonEmptyStr
    source_message_id: NonEmptyStr


class ContextOpenQuestion(StrictModel):
    """Пробел прежнего ответа."""

    description: NonEmptyStr
    source_message_id: NonEmptyStr


class ContextCard(StrictModel):
    """Ревизия карточки. Следующий вопрос читает последнюю готовую.

    Карточка не является доказательством. Нормативное
    утверждение опирается только на Evidence этого запроса.
    """

    chat_id: NonEmptyStr
    revision: int = Field(ge=1)
    boundary_message_id: NonEmptyStr
    schema_version: NonEmptyStr
    norms: list[ContextNorm] = Field(default_factory=list)
    parameters: list[ContextParameter] = Field(default_factory=list)
    constraints: list[ContextConstraint] = Field(default_factory=list)
    open_questions: list[ContextOpenQuestion] = Field(
        default_factory=list,
    )
    extractor_version: NonEmptyStr
    created_at: Instant

    @model_validator(mode="after")
    def _unique_parameters(self) -> Self:
        names = [item.name for item in self.parameters]
        _ensure_unique(names, "parameters")
        return self
