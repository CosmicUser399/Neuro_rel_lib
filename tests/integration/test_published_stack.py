"""ИТ-1 и ИТ-2: опубликованный снимок, индекс и сервис чатов."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from neuro_reliability.evaluation.harness import run_eval
from neuro_reliability.runtime.server import create_serving_app
from neuro_reliability.runtime.stack import CORPUS_ID

_ROOT = Path(__file__).resolve().parents[2]
_QUESTION = "Что требует статья 16_1, пункт 2_1 СИНТ-ФЗ-02?"


@pytest.fixture(scope="module")
def corpus(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("published")


def test_eval_on_published_snapshot(corpus: Path) -> None:
    output = corpus / "report.md"
    summary = run_eval(
        root=corpus / "data",
        questions_path=_ROOT / "fixtures" / "golden" / "questions.yaml",
        output=output,
        user_id="user-a",
        repo=_ROOT,
    )
    text = output.read_text(encoding="utf-8")
    assert CORPUS_ID in text
    assert "EC-LEXICAL-V1" in text
    assert "междокументные" in text
    assert summary.hard_failures() == []
    assert summary.rebuild_stable
    assert summary.closed_leak is False
    refused = next(
        item
        for item in summary.scores
        if item.question_id == "GQ-08"
    )
    assert refused.status == "abstained"


def test_chat_runs_query_service(corpus: Path) -> None:
    app = create_serving_app(
        corpus / "data",
        str(corpus / "chat.sqlite"),
    )
    client = TestClient(app)
    headers = {"X-User-Id": "user-a"}
    assert client.get("/api/health").json()["status"] == "ok"
    catalog = client.get("/api/catalog", headers=headers).json()
    names = {item["designation"] for item in catalog}
    assert "ГОСТ Р СИНТ-01" in names
    assert "СИНТ-ЛИЧ-05" not in names
    created = client.post(
        "/api/chats",
        headers=headers,
        json={"client_operation_id": "c1"},
    )
    assert created.status_code == 201
    chat_id = created.json()["chat_id"]
    screen = client.get(
        "/api/workspace",
        params={"chat_id": chat_id},
        headers=headers,
    ).json()
    posted = client.post(
        f"/api/chats/{chat_id}/messages",
        headers=headers,
        json={
            "client_operation_id": "q1",
            "text": _QUESTION,
            "selection": {
                "mode": screen["selection"]["mode"],
                "revision": screen["selection"]["revision"],
                "document_ids": screen["selection"]["document_ids"],
            },
        },
    )
    assert posted.status_code == 202
    assert posted.json()["answer"]["status"] == "pending"
    answer_id = posted.json()["answer"]["message_id"]
    view = client.get(
        f"/api/chats/{chat_id}/messages/{answer_id}",
        headers=headers,
    ).json()
    assert view["message"]["status"] != "pending"
    quotes = " ".join(
        item["quote"] for item in view["answer"]["evidence"]
    )
    assert "журнале Ж-16" in quotes
    foreign = client.get(
        "/api/workspace",
        params={"chat_id": chat_id},
        headers={"X-User-Id": "user-b"},
    )
    assert foreign.json()["notice"] == "Чат не найден"
