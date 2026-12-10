"""Команды конвейера корпуса, индекса и воркера чатов."""

from __future__ import annotations

import argparse
import logging
import os
import time
from datetime import UTC
from datetime import datetime
from pathlib import Path

from alembic.util.exc import CommandError
from sqlalchemy.exc import SQLAlchemyError

from neuro_reliability.access.grants import GrantRegistry
from neuro_reliability.api.catalog import StaticCatalog
from neuro_reliability.api.store import ChatStore
from neuro_reliability.chat.extract import EmptyCompleter
from neuro_reliability.ingestion.pipeline import ingest
from neuro_reliability.llm.embeddings import EmbeddingError
from neuro_reliability.llm.embeddings import default_embedding_config_path
from neuro_reliability.llm.embeddings import embedder_from_env
from neuro_reliability.llm.embeddings import load_embedding_configuration
from neuro_reliability.llm.responses import OpenAIResponses
from neuro_reliability.llm.responses import TextCompleter
from neuro_reliability.logging_config import configure_logging
from neuro_reliability.retrieval.constants import CORPUS_ALIAS
from neuro_reliability.retrieval.manifests import ManifestStore
from neuro_reliability.retrieval.policy import transfers_for_package
from neuro_reliability.retrieval.projection import rebuild_snapshot
from neuro_reliability.retrieval.qdrant import open_vector_store
from neuro_reliability.retrieval.store import VectorStoreError
from neuro_reliability.storage.snapshots import SnapshotStore

logger = logging.getLogger(__name__)


def main(argv: list[str] | None = None) -> int:
    """Разобрать команду neuro-rel и вернуть код выхода."""
    configure_logging()
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command == "ingest":
        return _run_ingest(args)
    if args.command == "index":
        return _run_index(args)
    if args.command == "worker":
        return _run_worker(args)
    return 1


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="neuro-rel")
    commands = parser.add_subparsers(dest="command", required=True)
    ingest_command = commands.add_parser("ingest")
    ingest_command.add_argument("manifest")
    ingest_command.add_argument(
        "--root",
        default="data/corpus",
        help="каталог байтов, допуска и снимков",
    )
    ingest_command.add_argument("--published-at")
    index = commands.add_parser("index")
    nested = index.add_subparsers(dest="index_command", required=True)
    rebuild = nested.add_parser("rebuild")
    rebuild.add_argument("snapshot_id")
    rebuild.add_argument("--root", default="data/corpus")
    rebuild.add_argument("--generation", required=True)
    rebuild.add_argument("--alias", default=CORPUS_ALIAS)
    rebuild.add_argument(
        "--embedder",
        choices=("openai", "deterministic"),
        default="openai",
    )
    rebuild.add_argument(
        "--qdrant-url",
        default="",
        help="URL Qdrant; пусто — переменная QDRANT_URL",
    )
    rebuild.add_argument(
        "--embedding-config",
        default="",
        help="YAML EmbeddingConfiguration",
    )
    rebuild.add_argument("--created-at", default="")
    worker = commands.add_parser("worker")
    worker.add_argument("--database", required=True)
    worker.add_argument("--once", action="store_true")
    worker.add_argument(
        "--completer",
        choices=("empty", "openai"),
        default="empty",
    )
    return parser


def _run_ingest(args: argparse.Namespace) -> int:
    result = ingest(
        Path(args.manifest),
        root=Path(args.root),
        published_at=args.published_at,
    )
    if result.published:
        logger.info("снимок %s", result.snapshot_id)
        return 0
    logger.warning(
        "карантин: %s",
        result.quarantine_reason or result.publication_status,
    )
    return 2


def _run_index(args: argparse.Namespace) -> int:
    if args.index_command != "rebuild":
        return 1
    try:
        return _rebuild(args)
    except (OSError, ValueError, EmbeddingError, VectorStoreError) as exc:
        logger.warning("пересборка индекса: %s", exc)
        return 2


def _rebuild(args: argparse.Namespace) -> int:
    root = Path(args.root)
    snapshots = SnapshotStore(root)
    loaded = snapshots.read_snapshot(args.snapshot_id)
    config_path = (
        Path(args.embedding_config)
        if args.embedding_config
        else default_embedding_config_path()
    )
    embedding = load_embedding_configuration(config_path)
    embedder = embedder_from_env(embedding, args.embedder)
    url = args.qdrant_url or _qdrant_url()
    outcome = rebuild_snapshot(
        loaded,
        store=open_vector_store(url),
        embedder=embedder,
        transfers=transfers_for_package(
            loaded,
            GrantRegistry(root).load(),
        ),
        embedding=embedding,
        manifest_store=ManifestStore(root),
        generation_id=args.generation,
        alias=args.alias,
        created_at=args.created_at or _now(),
    )
    if outcome.switched:
        logger.info(
            "поколение %s, %s",
            outcome.manifest.generation_id,
            outcome.coverage.note(),
        )
        return 0
    logger.warning(
        "поколение %s в состоянии %s, %s",
        outcome.manifest.generation_id,
        outcome.manifest.state,
        outcome.coverage.note(),
    )
    return 2


def _run_worker(args: argparse.Namespace) -> int:
    store: ChatStore | None = None
    try:
        completer = _worker_completer(args.completer)
        store = ChatStore(
            StaticCatalog("CS-dev"),
            database=args.database,
        )
        if args.once:
            store.process_jobs(completer)
            return 0
        while True:
            store.process_jobs(completer)
            time.sleep(1.0)
    except (
        CommandError,
        OSError,
        RuntimeError,
        SQLAlchemyError,
        ValueError,
    ) as exc:
        logger.warning("воркер: %s", type(exc).__name__)
        return 2
    finally:
        if store is not None:
            store.close()


def _worker_completer(kind: str) -> TextCompleter:
    if kind == "empty":
        return EmptyCompleter()
    api_key = os.environ.get("OPENAI_API_KEY", "")
    if api_key == "":
        raise RuntimeError("OPENAI_API_KEY не задан")
    model = os.environ.get("OPENAI_MODEL", "gpt-6-luna")
    return OpenAIResponses(api_key=api_key, model=model)


def _qdrant_url() -> str:
    return os.environ.get("QDRANT_URL", "http://localhost:6333")


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


if __name__ == "__main__":
    raise SystemExit(main())
