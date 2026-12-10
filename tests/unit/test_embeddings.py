"""Эмбеддинги, шлюз передачи и стартовая конфигурация."""

from __future__ import annotations

from collections.abc import Mapping
from collections.abc import Sequence

from neuro_reliability.llm.embeddings import DeterministicEmbedder
from neuro_reliability.llm.embeddings import OpenAIEmbedder
from neuro_reliability.llm.embeddings import default_embedding_config_path
from neuro_reliability.llm.embeddings import load_embedding_configuration
from neuro_reliability.llm.gateway import DocumentTransfer
from neuro_reliability.llm.gateway import TransferGateway
from neuro_reliability.models.block_e import EmbeddingConfiguration
from neuro_reliability.models.block_e import RetrievalChunk
from neuro_reliability.models.block_e import content_sha256_for
from neuro_reliability.retrieval.constants import CATALOG_NOT_INDEXED

_KEY = "test-key"  # pragma: allowlist secret


class _Recording:
    def __init__(self) -> None:
        self.texts: list[str] = []

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        self.texts.extend(texts)
        return DeterministicEmbedder(4).embed(texts)


class _Transport:
    def __init__(self) -> None:
        self.calls = 0
        self.bodies: list[Mapping[str, object]] = []

    def request_json(
        self,
        method: str,
        url: str,
        body: Mapping[str, object] | None,
        headers: Mapping[str, str],
    ) -> Mapping[str, object]:
        self.calls += 1
        if body is not None:
            self.bodies.append(body)
        assert method == "POST"
        assert url.endswith("/embeddings")
        assert headers["Authorization"] == f"Bearer {_KEY}"
        return {
            "data": [
                {"index": 0, "embedding": [0.1, 0.2, 0.3, 0.4]},
            ]
        }


def _chunk(chunk_id: str, document_id: str, text: str) -> RetrievalChunk:
    return RetrievalChunk.model_validate(
        {
            "chunk_id": chunk_id,
            "version_id": "V1",
            "parsing_run_id": "P1",
            "document_id": document_id,
            "source_element_ids": ["E1"],
            "source_object_ids": [],
            "chunk_type": "structural_element",
            "text": text,
            "hierarchy_path": ["E0", "E1"],
            "token_count": 1,
            "chunking_strategy": "parent-child",
            "chunking_version": "1.0.0",
            "source_locations": ["L1"],
            "snapshot_id": "S1",
            "language": "ru",
            "content_sha256": content_sha256_for(text),
        }
    )


def _config() -> EmbeddingConfiguration:
    return EmbeddingConfiguration.model_validate(
        {
            "embedding_configuration_id": "EC-TEST",
            "provider": "openai",
            "model": "text-embedding-3-large",
            "model_revision": "unpinned",
            "dimensions": 4,
            "distance": "cosine",
            "preprocessing_revision": "v3-initial",
        }
    )


def test_initial_embedding_configuration() -> None:
    loaded = load_embedding_configuration(
        default_embedding_config_path()
    )
    assert loaded.provider == "openai"
    assert loaded.model == "text-embedding-3-large"
    assert loaded.dimensions == 3072
    assert loaded.distance == "cosine"
    assert loaded.model_revision == "unpinned"


def test_deterministic_embedder_is_stable() -> None:
    embedder = DeterministicEmbedder(8)
    first = embedder.embed(["сосуд", "сосуд"])
    second = embedder.embed(["сосуд"])
    assert first[0] == second[0]
    assert first[0] != embedder.embed(["насос"])[0]
    assert len(first[0]) == 8


def test_gateway_does_not_send_forbidden_text() -> None:
    allowed = _chunk("C1", "D1", "открытый порог 5000")
    closed = _chunk("C2", "D4", "закрытый порог 2500")
    recorder = _Recording()
    vectors, coverage = TransferGateway(recorder).embed_allowed(
        [allowed, closed],
        {
            "D1": DocumentTransfer("D1", True, ("public",)),
            "D4": DocumentTransfer(
                "D4",
                False,
                (),
                "нет разрешения send_to_provider",
            ),
        },
    )
    assert closed.text not in recorder.texts
    assert recorder.texts == [allowed.text]
    assert vectors[0] is not None
    assert vectors[1] is None
    assert coverage.indexed_count == 1
    assert coverage.omitted_count == 1
    assert coverage.omitted_count > 0
    assert "покрытие уменьшено" in coverage.note()
    closed_state = next(
        item
        for item in coverage.documents
        if item.document_id == "D4"
    )
    assert closed_state.label == CATALOG_NOT_INDEXED
    assert closed_state.indexed is False


def test_openai_adapter_sends_model_and_dimensions() -> None:
    transport = _Transport()
    embedder = OpenAIEmbedder(
        _config(),
        api_key=_KEY,
        transport=transport,
    )
    vector = embedder.embed(["сосуд"])
    assert vector == [[0.1, 0.2, 0.3, 0.4]]
    body = transport.bodies[0]
    assert body["model"] == "text-embedding-3-large"
    assert body["dimensions"] == 4
    assert body["input"] == ["сосуд"]


def test_gateway_skips_provider_when_transfer_is_closed() -> None:
    transport = _Transport()
    embedder = OpenAIEmbedder(
        _config(),
        api_key=_KEY,
        transport=transport,
    )
    closed = _chunk("C2", "D4", "закрытый текст")
    _vectors, coverage = TransferGateway(embedder).embed_allowed(
        [closed],
        {"D4": DocumentTransfer("D4", False, ())},
    )
    assert transport.calls == 0
    assert coverage.documents[0].label == CATALOG_NOT_INDEXED
