"""Разбор текста профилем FZ."""

from __future__ import annotations

from neuro_reliability.parsers.core import ParseResult
from neuro_reliability.parsers.core import parse_text
from neuro_reliability.parsers.profiles import load_resolved


def parse_document(text: str) -> ParseResult:
    """Разобрать текст утверждённым профилем FZ версии 1."""
    profile = load_resolved("FZ", "1")
    return parse_text(text, profile)
