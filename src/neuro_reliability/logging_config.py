"""Настройка логирования стандартной библиотеки."""

from __future__ import annotations

import logging
import os

_LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"
_PACKAGE = "neuro_reliability"
_DEFAULT_LEVEL = "INFO"


def configure_logging(level: str | None = None) -> None:
    """Настраивает логгер пакета.

    Уровень берётся из аргумента или из ``LOG_LEVEL``.
    Повторный вызов обновляет уровень и формат.
    """
    resolved = _resolve_level(level)
    logger = logging.getLogger(_PACKAGE)
    logger.setLevel(resolved)
    if logger.handlers:
        for handler in logger.handlers:
            handler.setLevel(resolved)
        return
    handler = logging.StreamHandler()
    handler.setLevel(resolved)
    handler.setFormatter(logging.Formatter(_LOG_FORMAT))
    logger.addHandler(handler)


def _resolve_level(level: str | None) -> int:
    raw = level if level is not None else os.environ.get(
        "LOG_LEVEL",
        _DEFAULT_LEVEL,
    )
    numeric = logging.getLevelNamesMapping().get(raw.upper())
    if numeric is None:
        message = f"неизвестный уровень логирования: {raw}"
        raise ValueError(message)
    return numeric
