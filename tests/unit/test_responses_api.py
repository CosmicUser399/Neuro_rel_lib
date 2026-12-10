"""Responses API: текст ответа и ошибка без тела запроса."""

from __future__ import annotations

from collections.abc import Mapping

import pytest

from neuro_reliability.llm.responses import OpenAIResponses
from neuro_reliability.llm.responses import ResponsesError


class _Transport:
    def __init__(self, *, fail: bool) -> None:
        self.fail = fail
        self.body: Mapping[str, object] | None = None

    def request_json(
        self,
        method: str,
        url: str,
        body: Mapping[str, object] | None,
        headers: Mapping[str, str],
    ) -> Mapping[str, object]:
        del method, url
        self.body = body
        assert headers["Authorization"] == "Bearer test-key"
        if self.fail:
            raise RuntimeError("тело запроса не для журнала")
        return {
            "output": [
                {"content": [{"text": "{\"claims\": []}"}]}
            ]
        }


def test_output_text_is_returned() -> None:
    transport = _Transport(fail=False)
    client = OpenAIResponses(
        api_key="test-key",  # pragma: allowlist secret
        model="test-model",
        transport=transport,
        endpoint="https://example.test/v1/responses",
    )
    text = client.complete(
        instructions="инструкция",
        user_text="вопрос",
        schema_name="answer_claims",
        schema={"type": "object"},
    )
    assert text == "{\"claims\": []}"
    assert transport.body is not None
    text_format = transport.body["text"]
    assert isinstance(text_format, dict)
    assert text_format["format"]["strict"] is True


def test_error_hides_the_request_body() -> None:
    client = OpenAIResponses(
        api_key="test-key",  # pragma: allowlist secret
        model="test-model",
        transport=_Transport(fail=True),
        endpoint="https://example.test/v1/responses",
    )
    with pytest.raises(ResponsesError, match="модель недоступна") as caught:
        client.complete(
            instructions="секретный текст",
            user_text="секретный вопрос",
            schema_name="answer_claims",
            schema={"type": "object"},
        )
    assert "секретный" not in str(caught.value)
