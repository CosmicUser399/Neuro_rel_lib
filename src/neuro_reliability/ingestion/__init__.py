"""Регистрация источников, разбор и публикация редакции."""

from neuro_reliability.ingestion.manifest import IngestError
from neuro_reliability.ingestion.pipeline import IngestResult
from neuro_reliability.ingestion.pipeline import ingest

__all__ = [
    "IngestError",
    "IngestResult",
    "ingest",
]
