"""OpenAPI сервиса чатов и изоляция чужого диалога."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from neuro_reliability.api.app import create_app
from neuro_reliability.api.catalog import CatalogEdition
from neuro_reliability.api.catalog import CatalogEntry
from neuro_reliability.api.catalog import StaticCatalog
from neuro_reliability.api.errors import ApiError
from neuro_reliability.api.identity import default_identity_path
from neuro_reliability.api.identity import load_dev_identity
from neuro_reliability.api.openapi import chat_openapi
from neuro_reliability.api.openapi import chat_openapi_bytes
from neuro_reliability.api.openapi import chat_typescript
from neuro_reliability.api.store import ChatStore
from neuro_reliability.models.schema_export import schema_bytes
from neuro_reliability.query.contracts import AnswerPayload

_A = {"X-User-Id": "user-a"}
_B = {"X-User-Id": "user-b"}


class _Clock:
    def __init__(self) -> None:
        self._n = 0

    def __call__(self) -> str:
        self._n += 1
        minute, second = divmod(self._n, 60)
        return f"2026-12-08T10:{minute:02d}:{second:02d}Z"


def _entry(show_fragment: bool) -> CatalogEntry:
    return CatalogEntry(
        document_id="D1",
        designation="ГОСТ Р СИНТ-01",
        title="Синтетический стандарт",
        document_type="GOST_R",
        languages=["ru"],
        editions=[
            CatalogEdition(
                version_id="V1",
                edition_label="Редакция 2",
            )
        ],
        restricted=not show_fragment,
        show_fragment=show_fragment,
    )


def _client(show_fragment: bool = True) -> TestClient:
    catalog = StaticCatalog("CS1", entries=[_entry(show_fragment)])
    app = create_app(catalog=catalog, clock=_Clock())
    return TestClient(app)


@pytest.fixture
def client() -> Iterator[TestClient]:
    with _client() as http:
        yield http


def test_dev_identity_has_two_users() -> None:
    directory = load_dev_identity(default_identity_path())
    assert directory.user_ids() == ("user-a", "user-b")


def test_missing_and_unknown_user_share_envelope() -> None:
    with _client() as http:
        missing = http.get("/api/workspace")
        unknown = http.get(
            "/api/workspace",
            headers={"X-User-Id": "user-c"},
        )
    assert missing.status_code == 401
    assert missing.json() == unknown.json()
    assert missing.json() == {
        "code": "unauthenticated",
        "message": "Пользователь не опознан",
        "retryable": False,
    }


def test_user_b_gets_404_on_user_a_chat(client: TestClient) -> None:
    created = client.post(
        "/api/chats",
        headers=_A,
        json={"client_operation_id": "op-create"},
    )
    assert created.status_code == 201
    chat_id = created.json()["chat_id"]
    foreign = client.get(
        f"/api/chats/{chat_id}/context-card",
        headers=_B,
    )
    missing = client.get(
        "/api/chats/missing-chat/context-card",
        headers=_A,
    )
    assert foreign.status_code == 404
    assert foreign.json() == missing.json()
    assert foreign.json()["code"] == "not_found"
    assert foreign.json()["retryable"] is False
    assert set(foreign.json()) == {"code", "message", "retryable"}


def test_empty_admission_and_empty_selection(client: TestClient) -> None:
    chat_id = _create(client)
    with _client_without_documents() as bare:
        bare_id = bare.post(
            "/api/chats",
            headers=_A,
            json={"client_operation_id": "op-create"},
        ).json()["chat_id"]
        denied = bare.post(
            f"/api/chats/{bare_id}/messages",
            headers=_A,
            json=_message("op-q", "all_available", 1, []),
        )
    assert denied.status_code == 422
    assert denied.json()["code"] == "no_admitted_documents"
    saved = client.put(
        f"/api/chats/{chat_id}/selection",
        headers=_A,
        json={
            "mode": "documents",
            "revision": 1,
            "client_operation_id": "op-sel",
            "document_ids": [],
        },
    )
    assert saved.status_code == 200
    blocked = client.post(
        f"/api/chats/{chat_id}/messages",
        headers=_A,
        json=_message("op-q", "documents", 2, []),
    )
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "empty_selection"


def test_message_is_accepted_and_polled(client: TestClient) -> None:
    chat_id = _select(client)
    first = client.post(
        f"/api/chats/{chat_id}/messages",
        headers=_A,
        json=_message("op-q", "documents", 2, ["D1"]),
    )
    assert first.status_code == 202
    body = first.json()
    assert body["question"]["status"] == "confirmed"
    assert body["answer"]["status"] == "pending"
    assert body["answer"]["query_scope"]["corpus_snapshot_id"] == "CS1"
    assert body["answer"]["query_scope"]["recent_pair_message_ids"] == []
    answer_id = body["answer"]["message_id"]
    replay = client.post(
        f"/api/chats/{chat_id}/messages",
        headers=_A,
        json=_message("op-q", "documents", 2, ["D1"]),
    )
    assert replay.json() == body
    polled = client.get(
        f"/api/chats/{chat_id}/messages/{answer_id}",
        headers=_A,
    )
    assert polled.status_code == 200
    assert polled.json()["message"]["status"] == "pending"
    assert "answer" not in polled.json()
    screen = client.get("/api/workspace", headers=_A).json()
    assert len(screen["chats"]) == 1
    assert len(screen["messages"]) == 0
    opened = client.get(
        "/api/workspace",
        headers=_A,
        params={"chat_id": chat_id},
    ).json()
    assert len(opened["messages"]) == 2
    hidden = client.get(
        "/api/workspace",
        headers=_B,
        params={"chat_id": chat_id},
    )
    assert hidden.status_code == 200
    assert hidden.json()["notice"] == "Чат не найден"
    assert "active_chat" not in hidden.json()


def test_follow_up_uses_card_and_last_pair(client: TestClient) -> None:
    chat_id = _select(client)
    posted = client.post(
        f"/api/chats/{chat_id}/messages",
        headers=_A,
        json=_message("op-q1", "documents", 2, ["D1"]),
    ).json()
    answer_id = posted["answer"]["message_id"]
    store = _store(client)
    store.record_answer(chat_id, answer_id, _answer_payload())
    store.save_context_card(
        _card(chat_id, posted["question"]["message_id"])
    )
    second = client.post(
        f"/api/chats/{chat_id}/messages",
        headers=_A,
        json=_message("op-q2", "documents", 2, ["D1"]),
    )
    assert second.status_code == 202
    replay = client.post(
        f"/api/chats/{chat_id}/messages",
        headers=_A,
        json=_message("op-q1", "documents", 2, ["D1"]),
    )
    assert replay.json()["answer"]["status"] == "pending"
    ready = client.get(
        f"/api/chats/{chat_id}/messages/{answer_id}",
        headers=_A,
    ).json()
    assert ready["message"]["status"] == "complete"
    assert ready["answer"]["answer_id"] == "AN1"
    request = store.query_request(
        "user-a",
        chat_id,
        second.json()["answer"]["message_id"],
    )
    assert request.context_card is not None
    assert request.context_card.revision == 1
    assert len(request.recent_pairs) == 1
    assert request.recent_pairs[0].question_message_id == (
        posted["question"]["message_id"]
    )
    card = client.get(
        f"/api/chats/{chat_id}/context-card",
        headers=_A,
    )
    assert card.status_code == 200
    assert card.json()["revision"] == 1
    with pytest.raises(ValueError, match="повторная запись"):
        store.save_context_card(_card(chat_id, answer_id))


def test_citation_hides_quote_without_show_fragment() -> None:
    for show in (True, False):
        with _client(show) as http:
            chat_id = _select(http)
            posted = http.post(
                f"/api/chats/{chat_id}/messages",
                headers=_A,
                json=_message("op-q", "documents", 2, ["D1"]),
            ).json()
            answer_id = posted["answer"]["message_id"]
            _store(http).record_answer(
                chat_id,
                answer_id,
                _answer_payload(),
            )
            source = http.get(
                f"/api/chats/{chat_id}/citations/CIT1",
                headers=_A,
            )
            assert source.status_code == 200
            body = source.json()
            assert body["show_fragment"] is show
            assert body["citation"]["designation"] == "ГОСТ Р СИНТ-01"
            if show:
                assert body["quote"] == "порог"
            else:
                assert "quote" not in body
            foreign = http.get(
                f"/api/chats/{chat_id}/citations/CIT1",
                headers=_B,
            )
            assert foreign.status_code == 404


def test_delete_hides_chat_and_drops_late_answer(
    client: TestClient,
) -> None:
    chat_id = _select(client)
    posted = client.post(
        f"/api/chats/{chat_id}/messages",
        headers=_A,
        json=_message("op-q", "documents", 2, ["D1"]),
    ).json()
    deleted = client.request(
        "DELETE",
        f"/api/chats/{chat_id}",
        headers=_A,
        json={"client_operation_id": "op-del"},
    )
    assert deleted.status_code == 204
    assert deleted.content == b""
    again = client.request(
        "DELETE",
        f"/api/chats/{chat_id}",
        headers=_A,
        json={"client_operation_id": "op-del"},
    )
    assert again.status_code == 204
    gone = client.get(
        f"/api/chats/{chat_id}/messages/"
        f"{posted['answer']['message_id']}",
        headers=_A,
    )
    assert gone.status_code == 404
    store = _store(client)
    with pytest.raises(ApiError, match="Чат не найден") as caught:
        store.record_answer(
            chat_id,
            posted["answer"]["message_id"],
            _answer_payload(),
        )
    assert getattr(caught.value, "status_code", None) == 404
    records = store.operation_records("user-a", chat_id)
    statuses = {item.operation: item.status for item in records}
    assert statuses["main_query"] == "cancelled"
    assert statuses["delete"] == "complete"
    listed = client.get("/api/workspace", headers=_A).json()
    assert listed["chats"] == []


def test_selection_conflicts_and_summary(client: TestClient) -> None:
    chat_id = _select(client)
    stale = client.put(
        f"/api/chats/{chat_id}/selection",
        headers=_A,
        json={
            "mode": "documents",
            "revision": 1,
            "client_operation_id": "op-stale",
            "document_ids": ["D1"],
        },
    )
    assert stale.status_code == 409
    assert stale.json()["code"] == "stale_selection"
    unknown = client.put(
        f"/api/chats/{chat_id}/selection",
        headers=_A,
        json={
            "mode": "documents",
            "revision": 2,
            "client_operation_id": "op-unknown",
            "document_ids": ["NOPE"],
        },
    )
    assert unknown.status_code == 422
    assert unknown.json()["code"] == "document_not_admitted"
    early = client.post(
        f"/api/chats/{chat_id}/summaries",
        headers=_A,
        json={"client_operation_id": "op-sum"},
    )
    assert early.status_code == 409
    assert early.json()["code"] == "no_confirmed_messages"
    posted = client.post(
        f"/api/chats/{chat_id}/messages",
        headers=_A,
        json=_message("op-q", "documents", 2, ["D1"]),
    ).json()
    _store(client).record_answer(
        chat_id,
        posted["answer"]["message_id"],
        _answer_payload(),
    )
    summary = client.post(
        f"/api/chats/{chat_id}/summaries",
        headers=_A,
        json={"client_operation_id": "op-sum"},
    )
    assert summary.status_code == 201
    assert summary.json()["summary"]["citation_ids"] == ["CIT1"]
    side = client.post(
        f"/api/chats/{chat_id}/side-messages",
        headers=_A,
        json={
            "client_operation_id": "op-side",
            "text": "Что это значит?",
            "seen_boundary_message_id": posted["answer"]["message_id"],
        },
    )
    assert side.status_code == 201
    assert side.json()["suggest_main_search"] is False


def test_openapi_publishes_query_and_chat_contracts() -> None:
    schema = chat_openapi()
    paths = schema["paths"]
    assert "202" in paths["/api/chats/{chat_id}/messages"]["post"][
        "responses"
    ]
    assert (
        "204"
        in paths["/api/chats/{chat_id}"]["delete"]["responses"]
    )
    models = schema["components"]["schemas"]
    request = models["QueryRequest"]["properties"]
    assert "context_card" in request
    assert "recent_pairs" in request
    for name in (
        "CondensedQuery",
        "Evidence",
        "Claim",
        "Citation",
        "AnswerPayload",
        "ErrorEnvelope",
    ):
        assert name in models
    assert "HTTPValidationError" not in models
    schemes = schema["components"]["securitySchemes"]
    assert any(
        item.get("name") == "X-User-Id" for item in schemes.values()
    )
    typescript = chat_typescript()
    request_block = typescript.split(
        "export interface QueryRequest",
        1,
    )[1].split("export interface", 1)[0]
    assert "context_card?" in request_block
    assert "recent_pairs" in request_block
    assert "RecentPair[]" in request_block
    assert "export interface AnswerPayload" in typescript
    assert "QueryRequest" not in schema_bytes().decode("utf-8")


def test_exported_contracts_match_openapi() -> None:
    """schemas/ совпадает с генерацией из текущего приложения."""
    root = Path(__file__).resolve().parents[2] / "schemas"
    assert (root / "chat-api.openapi.json").read_bytes() == (
        chat_openapi_bytes()
    )
    assert (root / "chat-api.ts").read_text(encoding="utf-8") == (
        chat_typescript()
    )


def _create(client: TestClient) -> str:
    response = client.post(
        "/api/chats",
        headers=_A,
        json={"client_operation_id": "op-create"},
    )
    assert response.status_code == 201
    chat_id = response.json()["chat_id"]
    assert isinstance(chat_id, str)
    return chat_id


def _select(client: TestClient) -> str:
    chat_id = _create(client)
    saved = client.put(
        f"/api/chats/{chat_id}/selection",
        headers=_A,
        json={
            "mode": "documents",
            "revision": 1,
            "client_operation_id": "op-sel",
            "document_ids": ["D1"],
        },
    )
    assert saved.status_code == 200
    assert saved.json()["revision"] == 2
    return chat_id


def _message(
    operation_id: str,
    mode: str,
    revision: int,
    document_ids: list[str],
) -> dict[str, object]:
    return {
        "client_operation_id": operation_id,
        "text": "Какой класс для аммиака 30 т?",
        "selection": {
            "mode": mode,
            "revision": revision,
            "document_ids": document_ids,
        },
    }


def _store(client: TestClient) -> ChatStore:
    store = client.app.state.store
    assert isinstance(store, ChatStore)
    return store


def _client_without_documents() -> TestClient:
    app = create_app(catalog=StaticCatalog("CS1"), clock=_Clock())
    return TestClient(app)


def _answer_payload() -> AnswerPayload:
    return AnswerPayload.model_validate(
        {
            "answer_id": "AN1",
            "status": "complete",
            "condensed_query": {
                "condensed_question": (
                    "Какой класс ОПО для аммиака массой 30 т?"
                ),
                "subqueries": [
                    {
                        "subquery_id": "SQ1",
                        "order_index": 0,
                        "aspect": "класс опасности аммиака",
                        "semantic_query": "класс аммиака",
                    }
                ],
            },
            "version_scope": {
                "scope_id": "VS1",
                "groups": [
                    {
                        "group_id": "VG1",
                        "label": "редакция 2",
                        "basis": "explicit_edition",
                        "members": [
                            {
                                "document_id": "D1",
                                "version_id": "V1",
                            }
                        ],
                    }
                ],
            },
            "corpus_snapshot_id": "CS1",
            "evidence": [
                {
                    "evidence_id": "EV1",
                    "subquery_id": "SQ1",
                    "document_id": "D1",
                    "version_id": "V1",
                    "snapshot_id": "S1",
                    "language": "ru",
                    "element_id": "E1",
                    "source_locations": ["L10"],
                    "quote": "порог",
                    "spans": [
                        {"segment_index": 0, "start": 0, "end": 5}
                    ],
                    "role": "primary_requirement",
                }
            ],
            "claims": [
                {
                    "claim_id": "CL1",
                    "subquery_id": "SQ1",
                    "statement": "Порог берётся из таблицы.",
                    "claim_kind": "direct_requirement",
                    "supporting_evidence_ids": ["EV1"],
                }
            ],
            "citations": [
                {
                    "citation_id": "CIT1",
                    "evidence_id": "EV1",
                    "designation": "ГОСТ Р СИНТ-01",
                    "printed_path": "таблица 2",
                    "locator_label": "производный текст, символы [0,5)",
                }
            ],
            "sections": [
                {
                    "kind": "summary",
                    "text": "Кратко: порог берётся из таблицы 2.",
                    "claim_ids": ["CL1"],
                }
            ],
        }
    )


def _card(chat_id: str, boundary: str) -> object:
    from neuro_reliability.chat.context_card import ContextCard

    return ContextCard.model_validate(
        {
            "chat_id": chat_id,
            "revision": 1,
            "boundary_message_id": boundary,
            "schema_version": "context-card-1",
            "extractor_version": "context_card_extract_v1",
            "created_at": "2026-12-08T10:02:00Z",
        }
    )
