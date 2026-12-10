"""Токенизатор, закреплённый за chunking_version 1.0.0.

Ревизия ``unicode-word-v1`` считает слово Юникода
или знак пунктуации одним токеном. Это не токенизатор
поставщика эмбеддингов: ревизия модели ещё открыта.
"""

from __future__ import annotations

import re

from neuro_reliability.retrieval.constants import TOKENIZER_REVISION

_TOKEN = re.compile(r"\w+|[^\w\s]", re.UNICODE)


def token_count(text: str) -> int:
    """Число токенов ревизии ``unicode-word-v1``."""
    return len(_TOKEN.findall(text))


def tokenizer_revision() -> str:
    """Имя закреплённой ревизии токенизатора."""
    return TOKENIZER_REVISION
