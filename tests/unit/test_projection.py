"""Поколения Qdrant: E02, E06 и полезная нагрузка."""

from __future__ import annotations

from collections.abc import Mapping
from collections.abc import Sequence

import pytest

from neuro_reliability.access.grants import AccessGrant
from neuro_reliability.cli import main
from neuro_reliability.llm.embeddings import DeterministicEmbedder
from neuro_reliability.llm.embeddings import EmbeddingError
from neuro_reliability.llm.embeddings import embedder_from_env
from neuro_reliability.llm.gateway import DocumentTransfer
from neuro_reliability.models import build_package
from neuro_reliability.models import read_package
from neuro_reliability.models.block_e import EmbeddingConfiguration
from neuro_reliability.models.block_e import RetrievalChunk
from neuro_reliability.retrieval.chunking import build_chunks
from neuro_reliability.retrieval.constants import SPARSE_VECTOR_NAME
from neuro_reliability.retrieval.manifests import ManifestStore
from neuro_reliability.retrieval.policy import transfers_for_package
from neuro_reliability.retrieval.projection import RebuildOutcome
from neuro_reliability.retrieval.projection import project_generation
from neuro_reliability.retrieval.qdrant import QdrantVectorStore
from neuro_reliability.retrieval.qdrant import alias_actions
from neuro_reliability.retrieval.qdrant import collection_schema
from neuro_reliability.retrieval.qdrant import point_record
from neuro_reliability.retrieval.store import MemoryVectorStore
from neuro_reliability.retrieval.store import Point
from neuro_reliability.retrieval.store import VectorStoreError
from neuro_reliability.storage.snapshots import SnapshotStore
from tests.unit.package_factory import closed_world
from tests.unit.test_chunking import _node

_WHEN = "2026-12-08T09:00:00Z"
_LATER = "2026-12-08T10:00:00Z"
_CHECKSUM = "ab" * 32


class _Boom(MemoryVectorStore):
    def __init__(self) -> None:
        super().__init__()
        self.upserts = 0

    def upsert(self, name: str, points: Sequence[Point]) -> None:
        self.upserts += 1
        if self.upserts > 1:
            raise VectorStoreError("сбой записи")
        super().upsert(name, points)


class _Capture:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, object]] = []

    def request_json(
        self,
        method: str,
        url: str,
        body: Mapping[str, object] | None,
        headers: Mapping[str, str],
    ) -> Mapping[str, object]:
        del headers
        self.calls.append((method, url, body))
        if method == "GET":
            return {"result": {"aliases": []}}
        return {"status": "ok"}


def _embedding() -> EmbeddingConfiguration:
    return EmbeddingConfiguration.model_validate(
        {
            "embedding_configuration_id": "EC-TEST",
            "provider": "deterministic",
            "model": "test-embedder",
            "model_revision": "1",
            "dimensions": 8,
            "distance": "cosine",
            "preprocessing_revision": "test",
        }
    )


def _articles() -> list[RetrievalChunk]:
    elements = [_node("E0", None, ["E0"], "document_root")]
    for index in range(1, 5):
        elements.append(
            _node(
                f"E{index}",
                "E0",
                ["E0", f"E{index}"],
                "article",
                number=str(index),
                title=f"Норма {index}",
                text=f"Текст нормы {index}.",
                order_index=index,
            )
        )
    return build_chunks(
        elements,
        snapshot_id="S1",
        document_id="D1",
        version_id="V1",
        parsing_run_id="P1",
        language="ru",
    )


def _project(
    store: MemoryVectorStore,
    manifests: ManifestStore,
    generation_id: str,
    *,
    interrupt_after: int | None = None,
    created_at: str = _WHEN,
) -> tuple[RebuildOutcome, list[RetrievalChunk]]:
    chunks = _articles()
    outcome = project_generation(
        chunks,
        store=store,
        embedder=DeterministicEmbedder(8),
        transfers={
            "D1": DocumentTransfer("D1", True, ("public",)),
        },
        embedding=_embedding(),
        manifest_store=manifests,
        snapshot_id="S1",
        generation_id=generation_id,
        alias="corpus",
        source_checksum=_CHECKSUM,
        created_at=created_at,
        document_types={"D1": "FZ"},
        numbers={f"E{index}": str(index) for index in range(1, 5)},
        interrupt_after=interrupt_after,
    )
    return outcome, chunks


def test_collection_schema_reserves_sparse_vector() -> None:
    schema = collection_schema(size=3072, distance="Cosine")
    sparse = schema["sparse_vectors"]
    assert isinstance(sparse, dict)
    assert SPARSE_VECTOR_NAME in sparse
    dense = schema["vectors"]
    assert isinstance(dense, dict)
    named = dense["dense"]
    assert isinstance(named, dict)
    assert named["size"] == 3072
    actions = alias_actions("corpus", "g2", replace=True)
    rows = actions["actions"]
    assert isinstance(rows, list)
    assert rows[0]["delete_alias"]["alias_name"] == "corpus"
    assert rows[1]["create_alias"]["collection_name"] == "g2"


def test_qdrant_create_sends_sparse_name() -> None:
    transport = _Capture()
    store = QdrantVectorStore("http://qdrant.test", transport)
    store.create_collection("g1", size=8, distance="Cosine")
    method, url, body = transport.calls[0]
    assert method == "PUT"
    assert url.endswith("/collections/g1")
    assert isinstance(body, dict)
    assert SPARSE_VECTOR_NAME in body["sparse_vectors"]


def test_point_record_is_dense_only() -> None:
    record = point_record(
        Point(
            point_id="6f0c1c2e-1a4b-5d6e-8f70-91a2b3c4d5e6",
            vector=(0.1, 0.2),
            payload={"document_id": "D1", "element_id": "E1"},
        )
    )
    vector = record["vector"]
    assert isinstance(vector, dict)
    assert list(vector) == ["dense"]
    payload = record["payload"]
    assert isinstance(payload, dict)
    assert "status" not in payload


def test_e02_partial_write_keeps_previous_generation(tmp_path) -> None:
    store = MemoryVectorStore()
    manifests = ManifestStore(tmp_path)
    ready, chunks = _project(store, manifests, "g1")
    assert ready.switched is True
    assert ready.manifest.state == "ready"
    assert len(store.info("g1").points) == len(chunks)
    half = len(chunks) // 2
    broken, _same = _project(
        store,
        manifests,
        "g2",
        interrupt_after=half,
        created_at=_LATER,
    )
    assert broken.manifest.state == "building"
    assert broken.manifest.item_count == half
    assert broken.switched is False
    assert broken.reader_generation_id == "g1"
    assert store.alias_target("corpus") == "g1"
    assert len(store.info("g2").points) == half
    point = next(iter(store.info("g1").points.values()))
    by_id = {item.chunk_id: item for item in chunks}
    assert "status" not in point.payload
    assert point.point_id == point.payload["chunk_id"]
    assert point.point_id in by_id
    element_id = point.payload["element_id"]
    assert element_id == by_id[point.point_id].source_element_ids[0]
    assert point.payload["document_id"] == "D1"
    assert point.payload["document_type"] == "FZ"
    assert point.payload["version_id"] == "V1"
    assert point.payload["snapshot_id"] == "S1"
    assert point.payload["parsing_run_id"] == "P1"
    assert point.payload["language"] == "ru"
    assert point.payload["access_tags"] == ["public"]
    assert point.payload["number"] == element_id.removeprefix("E")
    assert store.info("g1").sparse_name == SPARSE_VECTOR_NAME


def test_write_error_leaves_building(tmp_path) -> None:
    store = _Boom()
    outcome, _chunks = _project(store, ManifestStore(tmp_path), "g1")
    assert outcome.manifest.state == "building"
    assert outcome.switched is False
    assert outcome.reader_generation_id is None
    assert outcome.manifest.item_count == 1
    assert len(store.info("g1").points) == 1


def test_e06_rebuild_keeps_undm_point_ids(tmp_path) -> None:
    store = MemoryVectorStore()
    manifests = ManifestStore(tmp_path)
    _first, chunks = _project(store, manifests, "g1")
    ids = {point.point_id for point in store.info("g1").points.values()}
    assert ids == {item.chunk_id for item in chunks}
    locations = {
        item.chunk_id: list(item.source_locations) for item in chunks
    }
    store.delete_collection("g1")
    second, again = _project(
        store,
        manifests,
        "g1",
        created_at="2026-12-08T11:00:00Z",
    )
    assert second.switched is True
    assert second.manifest.state == "ready"
    rebuilt = {
        point.point_id for point in store.info("g1").points.values()
    }
    assert rebuilt == ids
    assert {
        item.chunk_id: list(item.source_locations) for item in again
    } == locations
    for point in store.info("g1").points.values():
        element_id = point.payload["element_id"]
        assert any(
            element_id in item.source_element_ids for item in chunks
        )


def _grant(send: bool) -> AccessGrant:
    return AccessGrant.model_validate(
        {
            "grant_id": "G1",
            "artifact_id": "A1",
            "basis": "проверка допуска",
            "allow_storage": True,
            "allow_extraction": True,
            "send_to_provider": send,
            "allow_indexing": True,
            "show_fragment": True,
            "audience_keys": ["user-a"],
            "status": "confirmed",
            "reviewed_at": _WHEN,
        }
    )


def test_grant_without_send_blocks_transfer() -> None:
    world = closed_world()
    package = build_package(
        snapshot_id="S1",
        version_id="V1",
        parsing_run_id="P1",
        published_at="2026-12-08T09:04:00Z",
        collections=world.collections,
    )
    loaded = read_package(package)
    closed = transfers_for_package(loaded, [_grant(False)])
    assert closed["D1"].allowed is False
    assert closed["D1"].reason == "нет разрешения send_to_provider"
    opened = transfers_for_package(loaded, [_grant(True)])
    assert opened["D1"].allowed is True
    assert opened["D1"].access_tags == ("user-a",)


def test_rebuild_command_writes_manifest(tmp_path, monkeypatch) -> None:
    world = closed_world()
    package = build_package(
        snapshot_id="S1",
        version_id="V1",
        parsing_run_id="P1",
        published_at="2026-12-08T09:04:00Z",
        collections=world.collections,
    )
    SnapshotStore(tmp_path).publish(package, context=world.context)
    code = main(
        [
            "index",
            "rebuild",
            "S1",
            "--root",
            str(tmp_path),
            "--generation",
            "g1",
            "--embedder",
            "deterministic",
            "--qdrant-url",
            "memory",
            "--created-at",
            _WHEN,
        ]
    )
    assert code == 0
    manifest = ManifestStore(tmp_path).load("S1", "g1")
    assert manifest.state == "ready"
    assert manifest.backend == "qdrant"
    missing = main(
        [
            "index",
            "rebuild",
            "missing",
            "--root",
            str(tmp_path),
            "--generation",
            "g2",
            "--embedder",
            "deterministic",
            "--qdrant-url",
            "memory",
        ]
    )
    assert missing == 2
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(EmbeddingError, match="OPENAI_API_KEY"):
        embedder_from_env(_embedding(), "openai")
