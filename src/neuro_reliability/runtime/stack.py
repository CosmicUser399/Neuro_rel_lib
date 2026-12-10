"""Опубликованный синтетический корпус и сервис запросов.

Снимок берётся из конвейера V3-I06, а не из ручной
сборки элементов. Индекс читает только этот снимок.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from neuro_reliability.access.grants import AccessGrant
from neuro_reliability.access.grants import GrantRegistry
from neuro_reliability.chat.source import FragmentOf
from neuro_reliability.ingestion.pipeline import ingest
from neuro_reliability.llm.embeddings import EmbeddingProvider
from neuro_reliability.llm.lexical import DIMENSIONS
from neuro_reliability.llm.lexical import LexicalEmbedder
from neuro_reliability.llm.responses import TextCompleter
from neuro_reliability.models.block_e import EmbeddingConfiguration
from neuro_reliability.models.corpus import CorpusSnapshot
from neuro_reliability.query.catalog import SnapshotCatalog
from neuro_reliability.query.catalog import sources_from_packages
from neuro_reliability.query.service import QueryEdition
from neuro_reliability.query.service import QueryService
from neuro_reliability.query.settings import QuerySettings
from neuro_reliability.query.settings import default_retrieval_config_path
from neuro_reliability.query.settings import load_query_settings
from neuro_reliability.retrieval.manifests import ManifestStore
from neuro_reliability.retrieval.policy import transfers_for_package
from neuro_reliability.retrieval.projection import rebuild_snapshot
from neuro_reliability.retrieval.qdrant import open_vector_store
from neuro_reliability.retrieval.store import VectorStore
from neuro_reliability.runtime.editions import edition_from_package
from neuro_reliability.runtime.editions import fragment_resolver
from neuro_reliability.storage.blobs import BlobStore
from neuro_reliability.storage.snapshots import SnapshotStore

logger = logging.getLogger(__name__)

CORPUS_ID = "CS-SYN-V3"
PUBLISHED_AT = "2026-12-10T12:00:00Z"
EMBEDDING_ID = "EC-LEXICAL-V1"
_MANIFESTS = (
    "fixtures/synthetic/syn-d1/v0/manifest.yaml",
    "fixtures/synthetic/syn-d1/v1/manifest.yaml",
    "fixtures/synthetic/syn-d2/manifest.yaml",
    "fixtures/synthetic/syn-d3/manifest.yaml",
    "fixtures/synthetic/syn-d4/manifest.yaml",
    "fixtures/synthetic/syn-d5/manifest.yaml",
)


@dataclass
class PublishedStack:
    """Корпус, индекс и сервис одного прогона."""

    root: Path
    corpus: CorpusSnapshot
    editions: list[QueryEdition]
    catalog: SnapshotCatalog
    service: QueryService
    vector_store: VectorStore
    embedder: EmbeddingProvider
    settings: QuerySettings
    embedder_name: str
    fragments: FragmentOf


def open_stack(
    root: Path,
    *,
    repo: Path | None = None,
    qdrant_url: str = "memory",
    completer: TextCompleter,
    published_at: str = PUBLISHED_AT,
) -> PublishedStack:
    """Опубликовать синтетику, пересобрать индекс и открыть сервис.

    Повтор использует уже опубликованные снимки и пишет
    новое поколение индекса.
    """
    base = repo or _repo_root()
    corpus = _ensure_corpus(root, base, published_at)
    store = SnapshotStore(root)
    grants = GrantRegistry(root).load()
    blobs = BlobStore(root)
    vectors = open_vector_store(qdrant_url)
    embedder = LexicalEmbedder(DIMENSIONS)
    embedding = _embedding()
    settings = load_query_settings(default_retrieval_config_path())
    editions = _editions(
        store,
        corpus,
        grants,
        blobs,
        vectors,
        embedder,
        embedding,
        published_at,
    )
    catalog = SnapshotCatalog(
        corpus.corpus_snapshot_id,
        sources_from_packages(
            [store.read_snapshot(item) for item in corpus.snapshot_ids],
            grants,
        ),
    )
    # В QueryService этот набор — snapshot_id редакций.
    # Идентификатор CorpusSnapshot живёт в каталоге.
    service = QueryService(
        editions=editions,
        store=vectors,
        embedder=embedder,
        completer=completer,
        settings=settings,
        catalog=catalog,
        corpus_snapshot_ids=list(corpus.snapshot_ids),
    )
    return PublishedStack(
        root=root,
        corpus=corpus,
        editions=editions,
        catalog=catalog,
        service=service,
        vector_store=vectors,
        embedder=embedder,
        settings=settings,
        embedder_name=f"lexical-v1:{DIMENSIONS}",
        fragments=fragment_resolver(editions),
    )


def rebuild_generation(
    stack: PublishedStack,
    *,
    generation_prefix: str,
    created_at: str = PUBLISHED_AT,
) -> None:
    """Пересобрать индекс тех же снимков другим поколением."""
    store = SnapshotStore(stack.root)
    grants = GrantRegistry(stack.root).load()
    embedding = _embedding()
    manifests = ManifestStore(stack.root)
    for snapshot_id in stack.corpus.snapshot_ids:
        loaded = store.read_snapshot(snapshot_id)
        outcome = rebuild_snapshot(
            loaded,
            store=stack.vector_store,
            embedder=stack.embedder,
            transfers=transfers_for_package(loaded, grants),
            embedding=embedding,
            manifest_store=manifests,
            generation_id=f"{generation_prefix}-{snapshot_id}",
            alias=_alias(snapshot_id),
            created_at=created_at,
        )
        if outcome.switched:
            logger.info("поколение %s", outcome.manifest.generation_id)


def _ensure_corpus(
    root: Path,
    repo: Path,
    published_at: str,
) -> CorpusSnapshot:
    store = SnapshotStore(root)
    current = store.current_corpus_id()
    if current == CORPUS_ID:
        return store.read_corpus(CORPUS_ID)
    snapshot_ids: list[str] = []
    for relative in _MANIFESTS:
        result = ingest(
            repo / relative,
            root=root,
            published_at=published_at,
        )
        if not result.published or result.snapshot_id is None:
            reason = result.quarantine_reason or result.publication_status
            raise RuntimeError(f"снимок не опубликован: {reason}")
        if result.snapshot_id not in snapshot_ids:
            snapshot_ids.append(result.snapshot_id)
    return store.publish_corpus(
        corpus_snapshot_id=CORPUS_ID,
        snapshot_ids=snapshot_ids,
        published_at=published_at,
    )


def _editions(
    store: SnapshotStore,
    corpus: CorpusSnapshot,
    grants: list[AccessGrant],
    blobs: BlobStore,
    vectors: VectorStore,
    embedder: EmbeddingProvider,
    embedding: EmbeddingConfiguration,
    created_at: str,
) -> list[QueryEdition]:
    manifests = ManifestStore(store.root)
    editions: list[QueryEdition] = []
    for snapshot_id in corpus.snapshot_ids:
        loaded = store.read_snapshot(snapshot_id)
        generation_id = f"g-{snapshot_id}"
        rebuild_snapshot(
            loaded,
            store=vectors,
            embedder=embedder,
            transfers=transfers_for_package(loaded, grants),
            embedding=embedding,
            manifest_store=manifests,
            generation_id=generation_id,
            alias=_alias(snapshot_id),
            created_at=created_at,
        )
        edition = edition_from_package(
            loaded,
            grants,
            alias=_alias(snapshot_id),
            generation_id=generation_id,
            blobs=blobs,
        )
        if edition is not None:
            editions.append(edition)
    return editions


def _embedding() -> EmbeddingConfiguration:
    return EmbeddingConfiguration.model_validate(
        {
            "embedding_configuration_id": EMBEDDING_ID,
            "provider": "deterministic",
            "model": "lexical-v1",
            "model_revision": "lexical-v1",
            "dimensions": DIMENSIONS,
            "distance": "cosine",
            "preprocessing_revision": "v3-initial",
        }
    )


def _alias(snapshot_id: str) -> str:
    return f"edition-{snapshot_id}"


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[3]
