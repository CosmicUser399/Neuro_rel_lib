"""Команды конвейера корпуса."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

from neuro_reliability.ingestion.pipeline import ingest
from neuro_reliability.logging_config import configure_logging

logger = logging.getLogger(__name__)


def main(argv: list[str] | None = None) -> int:
    """Разобрать команду neuro-rel и вернуть код выхода."""
    configure_logging()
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
    args = parser.parse_args(argv)
    if args.command != "ingest":
        return 1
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


if __name__ == "__main__":
    raise SystemExit(main())
