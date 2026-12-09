"""Проверки каркаса репозитория."""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path

import pytest

from neuro_reliability import __version__
from neuro_reliability.logging_config import configure_logging

_ROOT = Path(__file__).resolve().parents[2]
_LAW = "116-ФЗ - 2026 - О промышленной безопасности ОПО"
_IGNORED = (
    f"data/documents/116-FZ/versions/2026/raw/{_LAW}.pdf",
    f"data/documents/116-FZ/versions/2026/extracted/{_LAW}.md",
    f"data/documents/116-FZ/versions/2026/extracted/{_LAW}.txt",
    "data/documents/116-FZ/versions/2026/objects/tables/Таблица 1.html",
    "data/documents/PB-NGPP/versions/2016/raw/doc.pdf",
    ".env",
    "secrets/openai.key",
    "credentials.json",
    "sources/law.pdf",
    "sources/notes.txt",
    "sources/simple_normative_rag_prototype_v1.ipynb",
    f"sources/{_LAW}.md",
    f"sources/{_LAW}.txt",
)
_SPEC = "sources/Обсуждение проекта - 005.md"


def _git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-c", "core.quotePath=false", *args],
        cwd=_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def test_package_version() -> None:
    assert __version__ == "0.1.0"


def test_configure_logging_emits_record(
    caplog: pytest.LogCaptureFixture,
) -> None:
    configure_logging(level="INFO")
    logger = logging.getLogger("neuro_reliability.skeleton")
    with caplog.at_level(logging.INFO, logger="neuro_reliability"):
        logger.info("каркас готов")
    assert "каркас готов" in caplog.text


def test_configure_logging_rejects_unknown_level() -> None:
    with pytest.raises(ValueError, match="неизвестный уровень"):
        configure_logging(level="NOPE")


def test_corpus_and_secrets_are_gitignored() -> None:
    result = _git("check-ignore", "--", *_IGNORED)
    found = {
        line.strip().replace("\\", "/")
        for line in result.stdout.splitlines()
        if line.strip()
    }
    missing = [path for path in _IGNORED if path not in found]
    assert result.returncode == 0
    assert not missing


def test_specification_sources_are_not_ignored() -> None:
    result = _git("check-ignore", "--", _SPEC)
    assert result.returncode == 1
    assert result.stdout.strip() == ""


def test_pre_commit_scans_secrets() -> None:
    text = (_ROOT / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    assert "id: detect-secrets" in text
    assert "id: detect-private-key" in text
    assert "id: nbstripout" in text
    assert "id: ruff-check" in text
    assert "exclude: ^notebooks/" in text


def test_qdrant_image_is_pinned() -> None:
    text = (_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "qdrant/qdrant:v1.20.3" in text
    assert ":latest" not in text


def test_env_example_has_no_secrets() -> None:
    text = (_ROOT / ".env.example").read_text(encoding="utf-8")
    assert "OPENAI_API_KEY=" in text
    assert "sk-" not in text
