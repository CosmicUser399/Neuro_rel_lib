"""Пределы диалога из config/chat/v3.yaml."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass(frozen=True, slots=True)
class ChatSettings:
    """Сколько пар входит в запрос и сколько живёт карточка."""

    recent_pairs: int
    max_card_norms: int
    max_job_attempts: int


def default_chat_config_path() -> Path:
    """Файл ``config/chat/v3.yaml``."""
    return (
        Path(__file__).resolve().parents[3]
        / "config"
        / "chat"
        / "v3.yaml"
    )


def load_chat_settings(path: Path | None = None) -> ChatSettings:
    """Прочитать пределы. Пар в запросе — одна или две."""
    source = default_chat_config_path() if path is None else path
    parsed = yaml.safe_load(source.read_text(encoding="utf-8"))
    if not isinstance(parsed, dict):
        raise ValueError("конфигурация чата — объект")
    pairs = int(parsed["recent_pairs"])
    norms = int(parsed["max_card_norms"])
    attempts = int(parsed["max_job_attempts"])
    if pairs not in (1, 2):
        raise ValueError("в запрос входят одна или две пары")
    if norms < 1 or attempts < 1:
        raise ValueError("пределы карточки и попыток начинаются с 1")
    return ChatSettings(
        recent_pairs=pairs,
        max_card_norms=norms,
        max_job_attempts=attempts,
    )
