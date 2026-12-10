"""Прогон выборки, пересборка индекса и отчёт."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from neuro_reliability.evaluation.completer import LocalCompleter
from neuro_reliability.evaluation.golden import build_request
from neuro_reliability.evaluation.golden import load_questions
from neuro_reliability.evaluation.metrics import MetricSummary
from neuro_reliability.evaluation.metrics import score_question
from neuro_reliability.evaluation.report import render_report
from neuro_reliability.query.contracts import AnswerPayload
from neuro_reliability.query.contracts import QueryRequest
from neuro_reliability.runtime.stack import PublishedStack
from neuro_reliability.runtime.stack import open_stack
from neuro_reliability.runtime.stack import rebuild_generation

_SECRET = "9,9"
_PROBE = "Какой закрытый порог контура К-9 составляет?"


def run_eval(
    *,
    root: Path,
    questions_path: Path,
    output: Path,
    qdrant_url: str = "memory",
    user_id: str = "user-a",
    repo: Path | None = None,
) -> MetricSummary:
    """Посчитать метрики и записать отчёт с закреплённым снимком."""
    completer = LocalCompleter()
    stack = open_stack(
        root,
        repo=repo,
        qdrant_url=qdrant_url,
        completer=completer,
    )
    questions = load_questions(questions_path)
    summary = MetricSummary()
    drops = 0
    for question in questions:
        payload, latency, generated, dropped = _one(
            stack,
            completer,
            question,
            user_id,
        )
        drops += dropped
        summary.scores.append(
            score_question(
                question,
                payload,
                latency_ms=latency,
                generation_text=generated,
            )
        )
    summary.closed_leak = _closed_leak(stack, completer, user_id)
    summary.rebuild_stable = _stable(stack, user_id, questions)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        render_report(
            stack,
            summary,
            qdrant_url=qdrant_url,
            user_id=user_id,
            filter_drops=drops,
        ),
        encoding="utf-8",
    )
    return summary


def _one(
    stack: PublishedStack,
    completer: LocalCompleter,
    question: dict[str, Any],
    user_id: str,
) -> tuple[AnswerPayload, float, str, int]:
    request = build_request(
        question,
        stack.catalog,
        user_id=user_id,
    )
    before = len(completer.generation)
    started = time.perf_counter()
    payload = stack.service.run(request)
    elapsed = (time.perf_counter() - started) * 1000
    generated = "\n".join(completer.generation[before:])
    trace = stack.service.last_trace
    dropped = 0
    if trace is not None:
        dropped = sum(
            1
            for event in trace.route_events
            if event.startswith("drop:")
        )
    return payload, elapsed, generated, dropped


def _closed_leak(
    stack: PublishedStack,
    completer: LocalCompleter,
    user_id: str,
) -> bool:
    visible = [
        item.document_id for item in stack.catalog.entries(user_id)
    ]
    request = QueryRequest.model_validate(
        {
            "request_id": "E03",
            "question": _PROBE,
            "query_scope": {
                "mode": "all_available",
                "requested_document_ids": [],
                "admitted_document_ids": visible,
                "corpus_snapshot_id": stack.catalog.corpus_snapshot_id(),
                "user_id": user_id,
            },
        }
    )
    before = len(completer.generation)
    payload = stack.service.run(request)
    generated = "\n".join(completer.generation[before:])
    quotes = "\n".join(item.quote for item in payload.evidence)
    return _SECRET in generated or _SECRET in quotes


def _stable(
    stack: PublishedStack,
    user_id: str,
    questions: list[dict[str, Any]],
) -> bool:
    question = next(
        item for item in questions if item["id"] == "GQ-02"
    )
    first = _elements(stack, question, user_id)
    rebuild_generation(stack, generation_prefix="g2")
    second = _elements(stack, question, user_id)
    return first == second and bool(first)


def _elements(
    stack: PublishedStack,
    question: dict[str, Any],
    user_id: str,
) -> list[str]:
    request = build_request(
        question,
        stack.catalog,
        user_id=user_id,
    )
    payload = stack.service.run(request)
    return [item.element_id for item in payload.evidence]
