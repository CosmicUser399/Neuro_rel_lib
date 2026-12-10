"""HTTP-процесс чатов на опубликованном корпусе."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI

from neuro_reliability.api.app import create_app
from neuro_reliability.api.store import ChatStore
from neuro_reliability.evaluation.completer import LocalCompleter
from neuro_reliability.runtime.stack import open_stack


def create_serving_app(
    root: Path,
    database: str,
    *,
    qdrant_url: str = "memory",
) -> FastAPI:
    """Сервис чатов вызывает V3-Q08, а не заглушку ответа."""
    stack = open_stack(
        root,
        qdrant_url=qdrant_url,
        completer=LocalCompleter(),
    )
    store = ChatStore(
        stack.catalog,
        database=database,
        fragment_of=stack.fragments,
        answer_runner=stack.service.run,
    )
    return create_app(store=store)
