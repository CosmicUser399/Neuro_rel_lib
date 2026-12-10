"""HTTP JSON без записи тела запроса в журнал."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Protocol
from urllib import error
from urllib import request


class HttpTransport(Protocol):
    """Один JSON-запрос. Тело ответа — объект."""

    def request_json(
        self,
        method: str,
        url: str,
        body: Mapping[str, object] | None,
        headers: Mapping[str, str],
    ) -> Mapping[str, object]:
        """Выполнить запрос и вернуть объект JSON."""


class UrllibTransport:
    """Транспорт стандартной библиотеки."""

    def __init__(self, timeout: float = 30.0) -> None:
        self._timeout = timeout

    def request_json(
        self,
        method: str,
        url: str,
        body: Mapping[str, object] | None,
        headers: Mapping[str, str],
    ) -> Mapping[str, object]:
        """Выполнить запрос. В ошибке нет тела ответа."""
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
        merged = dict(headers)
        if data is not None:
            merged["Content-Type"] = "application/json"
        call = request.Request(
            url,
            data=data,
            headers=merged,
            method=method,
        )
        try:
            with request.urlopen(call, timeout=self._timeout) as response:
                raw = response.read()
        except error.HTTPError as exc:
            message = f"HTTP {exc.code}"
            raise RuntimeError(message) from None
        except error.URLError as exc:
            raise RuntimeError("сеть недоступна") from exc
        parsed = json.loads(raw.decode("utf-8"))
        if not isinstance(parsed, dict):
            raise RuntimeError("ответ не объект JSON")
        return parsed
