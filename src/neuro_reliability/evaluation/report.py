"""Текст отчёта базового уровня v3."""

from __future__ import annotations

from neuro_reliability.evaluation.metrics import MetricSummary
from neuro_reliability.evaluation.metrics import QuestionScore
from neuro_reliability.runtime.stack import EMBEDDING_ID
from neuro_reliability.runtime.stack import PublishedStack

_REAL = (
    "Реальная часть V3-T03 не выполнялась. "
    "В data/documents нет файлов. Для приёмки на корпусе "
    "нужны PDF 116-ФЗ, вторая редакция и второй документ "
    "другого семейства (ОР-06). Разметка эксперта "
    "RQ-01…RQ-06 в fixtures/golden/real_116fz.yaml "
    "остаётся pending. Ответ по таблице RQ-06 в v3 "
    "оценивается как текст с пометкой производного файла."
)


def render_report(
    stack: PublishedStack,
    summary: MetricSummary,
    *,
    qdrant_url: str,
    user_id: str,
    filter_drops: int,
) -> str:
    """Собрать отчёт. Снимок и конфигурация закреплены в шапке."""
    lines = [
        "# Отчёт базового уровня v3",
        "",
        f"- corpus_snapshot_id: `{stack.corpus.corpus_snapshot_id}`",
        f"- snapshot_id: `{', '.join(stack.corpus.snapshot_ids)}`",
        (
            "- retrieval: "
            f"`{stack.settings.configuration.retrieval_configuration_id}` "
            f"ревизия `{stack.settings.configuration.revision}`"
        ),
        f"- embedding: `{EMBEDDING_ID}` / `{stack.embedder_name}`",
        f"- vector_store: `{qdrant_url}`",
        f"- user_id: `{user_id}`",
        "- стоимость запроса: 0 (локальный провайдер, без OpenAI)",
        f"- потери фильтрации, событий: {filter_drops}",
        "",
        "## Метрики",
        "",
        _metric("Recall@10", summary.recall_at_10()),
        _metric("Precision@10", summary.precision_at_10()),
        _metric("MRR точных адресов", summary.mrr_exact()),
        _metric("nDCG@10", summary.ndcg_at_10()),
        _metric("Document Coverage", summary.document_coverage()),
        _metric("Clause Coverage", summary.clause_coverage()),
        _metric("точность цитат", summary.citation_accuracy()),
        _metric("Faithfulness", summary.faithfulness()),
        _pair("precision и recall отказа", summary.abstention()),
        f"- доля чужой редакции: {summary.foreign_share():.3f}",
        (
            "- Unsupported Claims Rate до проверки: "
            f"{summary.unsupported_before:.3f}"
        ),
        (
            "- Unsupported Claims Rate после проверки: "
            f"{summary.unsupported_after:.3f}"
        ),
        f"- p50, мс: {summary.latency(0.50):.1f}",
        f"- p95, мс: {summary.latency(0.95):.1f}",
        "",
        "## Категории S001 §11",
        "",
        "| Вопрос | Категория выборки | Категория S001 | Статус | Ожидание |",
        "|---|---|---|---|---|",
    ]
    for item in summary.scores:
        lines.append(_row(item))
    lines.extend(
        [
            "",
            "## Инварианты",
            "",
        ]
    )
    failures = summary.hard_failures()
    if failures:
        lines.extend(f"- не выполнен: {item}" for item in failures)
    else:
        lines.append("- инварианты v3 на синтетике выполнены")
    missed = summary.missed_provisions()
    if missed:
        lines.append("- положения вне top-10: " + ", ".join(missed))
    lines.extend(
        [
            "",
            "## Приёмка корпуса",
            "",
            _REAL,
            "",
            "Чек-лист v1 на синтетике SYN-D2 закрыт контрактными",
            "тестами структуры. Сверка выбранных страниц MD с PDF",
            "116-ФЗ, включая таблицу приложения 2, ждёт файлы ОР-06.",
            "",
        ]
    )
    return "\n".join(lines)


def _metric(name: str, value: float | None) -> str:
    if value is None:
        return f"- {name}: нет вопросов в знаменателе"
    return f"- {name}: {value:.3f}"


def _pair(name: str, value: tuple[float | None, float | None]) -> str:
    precision, recall = value
    return (
        f"- {name}: {_num(precision)} / {_num(recall)}"
    )


def _num(value: float | None) -> str:
    if value is None:
        return "н/д"
    return f"{value:.3f}"


def _row(item: QuestionScore) -> str:
    return (
        f"| {item.question_id} | {item.category} | {item.s001} "
        f"| {item.status} | {item.expected_status} |"
    )
