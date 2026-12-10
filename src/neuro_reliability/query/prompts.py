"""Тексты конденсатора и сборки ответа.

В генерацию входят инструкция, карточка, доказательства
и переформулированный вопрос. Переписка туда не входит.
"""

from __future__ import annotations

from pathlib import Path

from neuro_reliability.chat.context_card import ContextCard
from neuro_reliability.query.contracts import QueryRequest

_PROMPTS = Path(__file__).resolve().parents[1] / "llm" / "prompts"


def load_instruction(name: str) -> str:
    """Текст инструкции без строк паспорта, которые начинаются с #."""
    raw = (_PROMPTS / name).read_text(encoding="utf-8")
    lines = [
        line for line in raw.splitlines() if not line.startswith("#")
    ]
    return "\n".join(lines).strip()


def condenser_user_text(request: QueryRequest) -> str:
    """Карточка, не больше двух пар и новый вопрос."""
    lines = ["Карточка контекста:"]
    card = request.context_card
    if card is None:
        lines.append("нет")
    else:
        lines.append(card.model_dump_json())
    lines.append("Последние пары:")
    if not request.recent_pairs:
        lines.append("нет")
    for index, pair in enumerate(request.recent_pairs, start=1):
        lines.append(
            f"Пара {index}, вопрос {pair.question_message_id}:"
        )
        lines.append(pair.question_text)
        lines.append(f"Ответ {pair.answer_message_id}:")
        lines.append(pair.answer_text)
    lines.append("Новый вопрос:")
    lines.append(request.question)
    return "\n".join(lines)


def generation_user_text(
    *,
    condensed_question: str,
    card: ContextCard | None,
    evidence_lines: list[str],
    note_lines: list[str],
) -> str:
    """Вход генерации без текстов прошлых ответов."""
    lines = [
        "Переформулированный вопрос:",
        condensed_question,
        "Условия пользователя, это не норма:",
    ]
    lines.extend(_conditions(card))
    lines.append("Доказательства текущего запроса:")
    if evidence_lines:
        lines.extend(evidence_lines)
    else:
        lines.append("нет")
    lines.append("Аннотации, отдельно от текста нормы:")
    if note_lines:
        lines.extend(note_lines)
    else:
        lines.append("нет")
    return "\n".join(lines)


def _conditions(card: ContextCard | None) -> list[str]:
    if card is None:
        return ["нет"]
    lines: list[str] = []
    for item in card.parameters:
        unit = f" {item.unit}" if item.unit else ""
        lines.append(f"- {item.name}: {item.value}{unit}")
    for item in card.constraints:
        lines.append(f"- ограничение: {item.text}")
    if not lines:
        return ["нет"]
    return lines
