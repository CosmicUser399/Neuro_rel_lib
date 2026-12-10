"""Лексический испытательный эмбеддер детерминирован."""

from __future__ import annotations

from neuro_reliability.llm.lexical import LexicalEmbedder
from neuro_reliability.llm.lexical import content_overlap
from neuro_reliability.retrieval.store import cosine_similarity


def test_unrelated_quote_has_no_content_overlap() -> None:
    assert content_overlap(
        "Какой ресурс подшипника качения в часах задаёт "
        "ГОСТ Р СИНТ-01?",
        "Порог виброскорости образца серии СИНТ не превышает "
        "3,6 мм/с.",
    ) is False
    assert content_overlap(
        "Какой порог виброскорости задаёт пункт 5.4.2?",
        "5.4.2 Порог виброскорости образца серии СИНТ "
        "не превышает 3,6 мм/с.",
    )


def test_same_text_has_the_same_vector() -> None:
    embedder = LexicalEmbedder(32)
    first = embedder.embed(["пункт 5.4.2 порог"])
    second = embedder.embed(["пункт 5.4.2 порог"])
    assert first == second
    assert len(first[0]) == 32


def test_title_does_not_outrank_the_clause() -> None:
    embedder = LexicalEmbedder(128)
    query, title, clause = embedder.embed(
        [
            "Какой срок регистрации задаёт пункт 2 статьи 16 "
            "СИНТ-ФЗ-02?",
            "ОБОЗНАЧЕНИЕ: СИНТ-ФЗ-02",
            "Пункт 2. Срок регистрации объекта серии СИНТ "
            "составляет десять рабочих дней.",
        ]
    )
    assert cosine_similarity(query, clause) > cosine_similarity(
        query, title
    )


def test_annex_letter_prefers_the_named_annex() -> None:
    embedder = LexicalEmbedder(128)
    query, annex_a, annex_b = embedder.embed(
        [
            "What does Annex A clause 1 of SYNTHETIC ISO 03 require?",
            "Annex A clause 1 requires the label SYNT-A1 "
            "on the sample.",
            "Annex B clause 1 records the note SYNT-B1 "
            "for information only.",
        ]
    )
    assert cosine_similarity(query, annex_a) > cosine_similarity(
        query, annex_b
    )


def test_appendix_number_beats_the_other_appendix() -> None:
    embedder = LexicalEmbedder(128)
    query, second, first = embedder.embed(
        [
            "Что требует пункт 1 приложения 2 СИНТ-ФЗ-02?",
            "Приложение 2 → Пункт 1. Класс опасности прогона "
            "назначается по таблице 1 настоящего приложения.",
            "Приложение 1 → Пункт 1. К категории стендовых "
            "установок относятся объекты контура К-7.",
        ]
    )
    assert cosine_similarity(query, second) > cosine_similarity(
        query, first
    )


def test_shared_token_ranks_above_unrelated_text() -> None:
    embedder = LexicalEmbedder(64)
    query, near, far = embedder.embed(
        [
            "статья 16_1 пункт 2_1 журнал Ж-16",
            "Пункт 2_1 статьи 16_1 требует отметки в журнале Ж-16.",
            "Область применения образцов серии стенда.",
        ]
    )
    assert cosine_similarity(query, near) > cosine_similarity(query, far)
