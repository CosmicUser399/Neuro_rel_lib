"""Локальный провайдер: модель не подменяет разбор."""

from __future__ import annotations

from collections.abc import Mapping


class LocalCompleter:
    """Отказ модели. Конденсатор и сборка идут своим кодом.

    Текст генерации сохраняется, чтобы проверить, что в него
    не попали прошлые ответы и закрытый документ.
    """

    def __init__(self) -> None:
        self.generation: list[str] = []

    def complete(
        self,
        *,
        instructions: str,
        user_text: str,
        schema_name: str,
        schema: Mapping[str, object],
    ) -> str:
        """Запомнить вход генерации и перейти на локальный разбор."""
        del instructions, schema
        if schema_name == "answer_claims":
            self.generation.append(user_text)
        raise RuntimeError("локальный разбор")
