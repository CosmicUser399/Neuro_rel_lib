"""Вызов OpenAI Responses API со структурированным выводом.

Тело запроса и текст ответа в журнал не пишутся.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol

from neuro_reliability.llm.transport import HttpTransport
from neuro_reliability.llm.transport import UrllibTransport

_RESPONSES_URL = "https://api.openai.com/v1/responses"


class ResponsesError(Exception):
    """Сбой ответа модели. Текст запроса в сообщение не входит."""


class TextCompleter(Protocol):
    """Один структурированный ответ модели."""

    def complete(
        self,
        *,
        instructions: str,
        user_text: str,
        schema_name: str,
        schema: Mapping[str, object],
    ) -> str:
        """Вернуть текст JSON по схеме."""


class OpenAIResponses:
    """Адаптер Responses API. Ключ передаётся аргументом."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        transport: HttpTransport | None = None,
        endpoint: str = _RESPONSES_URL,
    ) -> None:
        if api_key == "" or model == "":
            raise ValueError("пустой ключ или имя модели")
        self._api_key = api_key
        self._model = model
        self._transport = (
            UrllibTransport() if transport is None else transport
        )
        self._endpoint = endpoint

    def complete(
        self,
        *,
        instructions: str,
        user_text: str,
        schema_name: str,
        schema: Mapping[str, object],
    ) -> str:
        """Запросить JSON. В ошибке нет тела ответа."""
        body: dict[str, object] = {
            "model": self._model,
            "input": [
                {"role": "system", "content": instructions},
                {"role": "user", "content": user_text},
            ],
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": schema_name,
                    "schema": dict(schema),
                    "strict": True,
                }
            },
        }
        try:
            payload = self._transport.request_json(
                "POST",
                self._endpoint,
                body,
                {"Authorization": f"Bearer {self._api_key}"},
            )
        except RuntimeError as exc:
            raise ResponsesError("модель недоступна") from exc
        return read_output_text(payload)


def read_output_text(payload: Mapping[str, object]) -> str:
    """Достать первый текстовый фрагмент ответа."""
    output = payload.get("output")
    if not isinstance(output, list):
        raise ResponsesError("в ответе модели нет output")
    for item in output:
        if not isinstance(item, dict):
            continue
        content = item.get("content")
        if not isinstance(content, list):
            continue
        for block in content:
            if not isinstance(block, dict):
                continue
            text = block.get("text")
            if isinstance(text, str) and text.strip():
                return text
    raise ResponsesError("в ответе модели нет текста")
