"""Сервис запросов поверх Qdrant: доступ, срок и журнал."""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Mapping

import pytest

from neuro_reliability.models.block_a import SourceArtifact
from neuro_reliability.models.block_a import SourceLocation
from neuro_reliability.models.block_e import RetrievalConfiguration
from neuro_reliability.query.catalog import CatalogEditionSource
from neuro_reliability.query.catalog import SnapshotCatalog
from neuro_reliability.query.contracts import EmptyAdmission
from neuro_reliability.query.contracts import QueryRequest
from neuro_reliability.query.service import QueryEdition
from neuro_reliability.query.service import QueryService
from neuro_reliability.query.settings import QuerySettings
from neuro_reliability.query.settings import default_retrieval_config_path
from neuro_reliability.query.settings import load_query_settings
from neuro_reliability.retrieval.qdrant import QdrantVectorStore
from neuro_reliability.retrieval.store import cosine_similarity
from tests.unit.package_factory import make_element

_QUOTE = "Порог 3,6."
_SECRET = "Закрытый порог 9,9"


class _Embed:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        return [[1.0, 0.0] for _item in texts]


class _Model:
    def __init__(self) -> None:
        self.names: list[str] = []
        self.users: list[str] = []

    def complete(
        self,
        *,
        instructions: str,
        user_text: str,
        schema_name: str,
        schema: Mapping[str, object],
    ) -> str:
        del instructions, schema
        self.names.append(schema_name)
        self.users.append(user_text)
        raise RuntimeError("нет модели")


class _Qdrant:
    def __init__(self) -> None:
        self.collections: dict[str, dict[str, dict[str, object]]] = {}
        self.aliases: dict[str, str] = {}
        self.searches: list[dict[str, object]] = []

    def request_json(
        self,
        method: str,
        url: str,
        body: Mapping[str, object] | None,
        headers: Mapping[str, str],
    ) -> Mapping[str, object]:
        del headers
        path = url.removeprefix("http://qdrant")
        if method == "GET" and path == "/aliases":
            rows = [
                {"alias_name": alias, "collection_name": name}
                for alias, name in self.aliases.items()
            ]
            return {"result": {"aliases": rows}}
        if method == "POST" and path == "/collections/aliases":
            self._aliases(body or {})
            return {"result": True}
        if method == "PUT" and path.startswith("/collections/"):
            return self._put(path, body or {})
        if method == "POST" and path.endswith("/points/search"):
            return self._search(path, body or {})
        if method == "DELETE":
            return {"result": True}
        raise RuntimeError(method + " " + path)

    def _aliases(self, body: Mapping[str, object]) -> None:
        actions = body.get("actions")
        if not isinstance(actions, list):
            return
        for action in actions:
            if not isinstance(action, dict):
                continue
            delete = action.get("delete_alias")
            create = action.get("create_alias")
            if isinstance(delete, dict):
                alias = delete.get("alias_name")
                if isinstance(alias, str):
                    self.aliases.pop(alias, None)
            if isinstance(create, dict):
                alias = create.get("alias_name")
                name = create.get("collection_name")
                if isinstance(alias, str) and isinstance(name, str):
                    self.aliases[alias] = name

    def _put(
        self,
        path: str,
        body: Mapping[str, object],
    ) -> Mapping[str, object]:
        if "/points" in path:
            name = path.split("/collections/", 1)[1].split("/points", 1)[0]
            points = body.get("points")
            if isinstance(points, list):
                for point in points:
                    if not isinstance(point, dict):
                        continue
                    point_id = point.get("id")
                    if isinstance(point_id, str):
                        self.collections[name][point_id] = point
            return {"result": {}}
        name = path.removeprefix("/collections/")
        self.collections[name] = {}
        return {"result": True}

    def _search(
        self,
        path: str,
        body: Mapping[str, object],
    ) -> Mapping[str, object]:
        self.searches.append(dict(body))
        name = path.split("/collections/", 1)[1].split("/points", 1)[0]
        vector = body.get("vector")
        query: list[float] = []
        if isinstance(vector, dict):
            raw = vector.get("vector")
            if isinstance(raw, list):
                query = [float(item) for item in raw]
        limit = body.get("limit")
        size = limit if isinstance(limit, int) else 1
        filt = body.get("filter")
        scored: list[tuple[float, dict[str, object]]] = []
        for point in self.collections.get(name, {}).values():
            payload = point.get("payload")
            if not isinstance(payload, dict) or not _match(payload, filt):
                continue
            stored = point.get("vector")
            dense: list[float] = []
            values = stored.get("dense") if isinstance(stored, dict) else None
            if isinstance(values, list):
                dense = [float(item) for item in values]
            scored.append((cosine_similarity(query, dense), point))
        scored.sort(key=lambda item: (-item[0], str(item[1].get("id"))))
        rows = [
            {
                "id": point["id"],
                "score": score,
                "payload": point["payload"],
            }
            for score, point in scored[:size]
        ]
        return {"result": rows}


def test_v3_initial_budgets() -> None:
    settings = load_query_settings(default_retrieval_config_path())
    assert settings.k_per_subquery == 5
    assert settings.max_parent_contexts == 6
    assert settings.configuration.verification_retries == 0
    assert settings.configuration.channels == ["dense"]


def test_qdrant_keeps_the_scoped_edition(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    service, embedder, model = _service(_QUOTE, send=True)
    answer = service.run(_request("Какой порог задаёт пункт 1?"))
    assert answer.status == "complete"
    assert {item.version_id for item in answer.evidence} == {"V1"}
    assert _QUOTE in answer.evidence[0].quote
    assert embedder.calls
    semantics = [
        item.semantic_query
        for item in answer.condensed_query.subqueries
    ]
    assert embedder.calls[0] == semantics
    trace = service.last_trace
    assert trace is not None
    joined = " ".join(trace.route_events)
    assert "dense:one_semantic_query" in joined
    assert "повторный поиск не выполняется" in joined
    assert any(item.startswith("lexical:") for item in trace.route_events)
    assert _QUOTE not in caplog.text
    sent = " ".join(model.users)
    assert "answer_claims" not in model.names or _QUOTE in sent


def test_restricted_text_is_not_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    service, _embedder, model = _service(_SECRET, send=False)
    service.run(_request("Какой порог задаёт пункт 1?"))
    generated = [
        text
        for name, text in zip(model.names, model.users, strict=True)
        if name == "answer_claims"
    ]
    assert generated
    assert _SECRET not in generated[0]
    assert "не передаётся провайдеру" in generated[0]
    assert "9,9" not in caplog.text
    assert "покрытие уменьшено" in caplog.text


def test_deadline_skips_generation() -> None:
    ticks = iter((0.0, 100.0))
    service, _embedder, model = _service(
        _QUOTE,
        send=True,
        monotonic=lambda: next(ticks),
    )
    answer = service.run(_request("Какой порог задаёт пункт 1?"))
    assert answer.status == "partial"
    assert "answer_claims" not in model.names
    trace = service.last_trace
    assert trace is not None
    assert "повторный поиск не выполняется" in trace.route_events


def test_recheck_hides_another_users_document() -> None:
    service, _embedder, _model = _service(_QUOTE, send=True, audience="user-b")
    with pytest.raises(EmptyAdmission):
        service.run(_request("Какой порог задаёт пункт 1?"))


def test_corpus_must_match_the_service() -> None:
    service, _embedder, _model = _service(_QUOTE, send=True)
    request = _request("Какой порог задаёт пункт 1?")
    foreign = request.model_copy(
        update={
            "query_scope": request.query_scope.model_copy(
                update={"corpus_snapshot_id": "CS-other"}
            )
        }
    )
    with pytest.raises(ValueError, match="снимок корпуса"):
        service.run(foreign)


def _service(
    quote: str,
    *,
    send: bool,
    audience: str = "user-a",
    monotonic=None,
):
    raw = quote.encode("utf-8")
    artifact = SourceArtifact.model_validate(
        {
            "artifact_id": "A2",
            "kind": "extraction_output",
            "derivation_role": "primary",
            "format": "md",
            "media_type": "text/markdown",
            "storage_key": "blobs/a2.md",
            "sha256": hashlib.sha256(raw).hexdigest(),
            "byte_size": len(raw),
            "encoding": "utf-8",
            "registered_at": "2026-12-08T09:00:00Z",
            "extraction_run_id": "ER1",
        }
    )
    location = SourceLocation.model_validate(
        {
            "location_id": "L1",
            "artifact_id": "A2",
            "selector": {"kind": "text", "start": 0, "end": len(quote)},
        }
    )
    root = make_element(
        "R",
        parent_id=None,
        path=["R"],
        element_type="document_root",
    )
    clause = make_element(
        "A",
        parent_id="R",
        path=["R", "A"],
        text=quote,
        number="1",
    )
    edition = QueryEdition(
        index=_index(root, clause, send=send, audience=audience),
        designation="ГОСТ Р СИНТ-01",
        edition_label="редакция V1",
        edition_key="V1",
        locations={"L1": location},
        artifacts={"A2": artifact},
        artifact_bytes={"A2": raw},
    )
    transport = _Qdrant()
    store = QdrantVectorStore("http://qdrant", transport)
    store.create_collection("col-v1", size=2, distance="cosine")
    from neuro_reliability.retrieval.store import Point

    store.upsert(
        "col-v1",
        [
            Point(
                "p-v1",
                (1.0, 0.0),
                {
                    "element_id": "A",
                    "version_id": "V1",
                    "document_id": "D1",
                    "snapshot_id": "S1",
                    "access_tags": [audience],
                },
            ),
            Point(
                "p-v0",
                (1.0, 0.0),
                {
                    "element_id": "OLD",
                    "version_id": "V0",
                    "document_id": "D1",
                    "snapshot_id": "S1",
                    "access_tags": [audience],
                },
            ),
        ],
    )
    store.switch_alias("alias-v1", "col-v1")
    embedder = _Embed()
    model = _Model()
    catalog = SnapshotCatalog(
        "CS1",
        [
            CatalogEditionSource(
                document_id="D1",
                designation="ГОСТ Р СИНТ-01",
                title="Правила",
                document_type="GOST_R",
                language="ru",
                version_id="V1",
                edition_label="редакция V1",
                audience_keys=(audience,),
                show_fragment=send,
                indexed=send,
            )
        ],
    )
    loaded = load_query_settings(default_retrieval_config_path())
    settings = QuerySettings(
        configuration=loaded.configuration,
        max_subqueries=loaded.max_subqueries,
        k_per_subquery=loaded.k_per_subquery,
        max_parent_contexts=loaded.max_parent_contexts,
    )
    service = QueryService(
        editions=[edition],
        store=store,
        embedder=embedder,
        completer=model,
        settings=settings,
        catalog=catalog,
        corpus_snapshot_ids=["S1"],
        now=lambda: "2026-12-08T10:00:00Z",
        monotonic=monotonic,
    )
    return service, embedder, model


def _index(root, clause, *, send: bool, audience: str):
    from neuro_reliability.query.search import EditionIndex

    return EditionIndex(
        snapshot_id="S1",
        document_id="D1",
        version_id="V1",
        alias="alias-v1",
        generation_id="gen-v1",
        elements={
            root.element_id: root,
            clause.element_id: clause,
        },
        annotations={},
        audience_keys=frozenset({audience}),
        show_fragment=send,
        send_to_provider=send,
        language="ru",
    )


def _request(question: str) -> QueryRequest:
    return QueryRequest.model_validate(
        {
            "request_id": "QR1",
            "question": question,
            "query_scope": {
                "mode": "documents",
                "requested_document_ids": ["D1"],
                "admitted_document_ids": ["D1"],
                "corpus_snapshot_id": "CS1",
                "user_id": "user-a",
            },
        }
    )


def _match(payload: Mapping[str, object], filt: object) -> bool:
    if not isinstance(filt, dict):
        return True
    must = filt.get("must")
    if not isinstance(must, list):
        return True
    for item in must:
        if not isinstance(item, dict):
            return False
        key = item.get("key")
        match = item.get("match")
        if not isinstance(key, str) or not isinstance(match, dict):
            return False
        choices = match.get("any")
        if not isinstance(choices, list):
            return False
        value = payload.get(key)
        if key == "access_tags":
            if not isinstance(value, list) or not set(choices) & set(value):
                return False
            continue
        if value not in choices:
            return False
    return True


def test_configuration_object_is_used() -> None:
    configuration = RetrievalConfiguration.model_validate(
        {
            "retrieval_configuration_id": "RC-V3-INITIAL",
            "revision": "v3-initial",
            "channels": ["dense"],
            "candidate_limits": {"dense": 5},
            "expansion_limits": {"parent": 6},
            "deadline_ms": 8000,
            "verification_retries": 0,
        }
    )
    assert configuration.deadline_ms == 8000
