"""Общие ограничения формы записей UNDM."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Annotated
from typing import Any
from urllib.parse import urlparse

from pydantic import AfterValidator
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import SerializerFunctionWrapHandler
from pydantic import model_serializer
from pydantic import model_validator

_INSTANT = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z$"
)
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_MIME = re.compile(r"^[^/\s;]+/[^/\s;]+$")
_LANGUAGE = re.compile(
    r"^(?:"
    r"[A-Za-z]{2,3}"
    r"(?:-[A-Za-z]{3}){0,3}"
    r"(?:-[A-Za-z]{4})?"
    r"(?:-(?:[A-Za-z]{2}|\d{3}))?"
    r"(?:-(?:[A-Za-z0-9]{5,8}|\d[A-Za-z0-9]{3}))*"
    r"(?:-[0-9A-WY-Za-wy-z](?:-[A-Za-z0-9]{2,8})+)*"
    r"|[A-Za-z]{4}"
    r"|[A-Za-z]{5,8}"
    r"|[Xx](?:-[A-Za-z0-9]{1,8})+"
    r")$"
)


def new_id() -> str:
    """Сгенерировать непрозрачный идентификатор UUID."""
    return str(uuid.uuid4())


def _non_empty(value: str) -> str:
    if value == "":
        raise ValueError("пустая строка запрещена")
    return value


def _as_datetime(value: str) -> datetime:
    return datetime.fromisoformat(value[:-1] + "+00:00")


def _instant(value: str) -> str:
    if _INSTANT.fullmatch(value) is None:
        raise ValueError("Instant задаётся в UTC с суффиксом Z")
    try:
        _as_datetime(value)
    except ValueError as exc:
        message = "Instant не является календарной датой"
        raise ValueError(message) from exc
    return value


def _language(value: str) -> str:
    if _LANGUAGE.fullmatch(value) is None:
        raise ValueError("языковая метка не соответствует BCP 47")
    return value


def _sha256(value: str) -> str:
    if _SHA256.fullmatch(value) is None:
        raise ValueError("sha256 — 64 строчные hex-цифры")
    return value


def _media_type(value: str) -> str:
    if _MIME.fullmatch(value) is None:
        raise ValueError("MIME без параметров")
    return value


def _absolute_uri(value: str) -> str:
    parsed = urlparse(value)
    if parsed.scheme == "" or parsed.netloc == "":
        raise ValueError("URI должен быть абсолютным")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("URI не содержит секретов")
    return value


def _json_pointer(value: str) -> str:
    if not value.startswith("/"):
        raise ValueError("JSON Pointer начинается с /")
    for token in value.split("/")[1:]:
        index = 0
        while index < len(token):
            if token[index] != "~":
                index += 1
                continue
            escaped = index + 1 < len(token) and token[index + 1] in "01"
            if not escaped:
                raise ValueError(
                    "некорректное экранирование JSON Pointer"
                )
            index += 2
    return value


def _storage_key(value: str) -> str:
    parts = value.split("/")
    portable = (
        not value.startswith("/")
        and "\\" not in value
        and ":" not in value
        and all(part not in {"", ".", ".."} for part in parts)
    )
    if not portable:
        raise ValueError(
            "storage_key — относительный ключ без выхода из корня"
        )
    return value


NonEmptyStr = Annotated[str, AfterValidator(_non_empty)]
Instant = Annotated[str, AfterValidator(_instant)]
Language = Annotated[str, AfterValidator(_language)]
Sha256 = Annotated[str, AfterValidator(_sha256)]
MediaType = Annotated[str, AfterValidator(_media_type)]
AbsoluteUri = Annotated[str, AfterValidator(_absolute_uri)]
JsonPointer = Annotated[str, AfterValidator(_json_pointer)]
StorageKey = Annotated[str, AfterValidator(_storage_key)]


class UndmModel(BaseModel):
    """База записей UNDM: лишние ключи и null запрещены."""

    model_config = ConfigDict(extra="forbid", strict=True)

    @model_validator(mode="before")
    @classmethod
    def _reject_explicit_null(cls, data: Any) -> Any:
        if data is None:
            raise ValueError("явный null запрещён")
        if isinstance(data, dict):
            for key, item in data.items():
                if item is None:
                    message = f"явный null запрещён: {key}"
                    raise ValueError(message)
        return data

    @model_serializer(mode="wrap")
    def _omit_null(
        self,
        handler: SerializerFunctionWrapHandler,
    ) -> Any:
        dumped = handler(self)
        if not isinstance(dumped, dict):
            return dumped
        return {
            key: value
            for key, value in dumped.items()
            if value is not None
        }
