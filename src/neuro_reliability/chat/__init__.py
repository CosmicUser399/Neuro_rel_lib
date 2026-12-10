"""Чаты, резюме и карточка контекста."""

from typing import Any

__all__ = [
    "Chat",
    "ContextCard",
    "Message",
    "Selection",
    "Summary",
]

_CONTRACTS = frozenset(
    {"Chat", "Message", "Selection", "Summary"}
)


def __getattr__(name: str) -> Any:
    """Отложить импорт, чтобы пакеты не замыкались."""
    if name == "ContextCard":
        from neuro_reliability.chat.context_card import ContextCard

        return ContextCard
    if name in _CONTRACTS:
        from neuro_reliability.chat import contracts

        return getattr(contracts, name)
    raise AttributeError(name)
