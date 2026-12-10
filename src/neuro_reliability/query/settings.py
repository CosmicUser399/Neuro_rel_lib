"""Стартовые бюджеты поиска v3 из конфигурации."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from neuro_reliability.models.block_e import RetrievalConfiguration


@dataclass(frozen=True, slots=True)
class QuerySettings:
    """Бюджеты одного запроса. Пороги score сюда не входят."""

    configuration: RetrievalConfiguration
    max_subqueries: int
    k_per_subquery: int
    max_parent_contexts: int


def default_retrieval_config_path() -> Path:
    """Файл ``config/retrieval/v3-initial.yaml``."""
    return (
        Path(__file__).resolve().parents[3]
        / "config"
        / "retrieval"
        / "v3-initial.yaml"
    )


def load_query_settings(path: Path) -> QuerySettings:
    """Прочитать бюджеты. В v3 канал поиска один: dense."""
    parsed = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(parsed, dict):
        raise ValueError("конфигурация поиска — объект")
    limit = int(parsed["k_per_subquery"])
    parents = int(parsed["max_parent_contexts"])
    configuration = RetrievalConfiguration.model_validate(
        {
            "retrieval_configuration_id": parsed[
                "retrieval_configuration_id"
            ],
            "revision": parsed["revision"],
            "channels": list(parsed["channels"]),
            "candidate_limits": {"dense": limit},
            "expansion_limits": {"parent": parents},
            "deadline_ms": int(parsed["deadline_ms"]),
            "verification_retries": int(parsed["verification_retries"]),
        }
    )
    return QuerySettings(
        configuration=configuration,
        max_subqueries=int(parsed["max_subqueries"]),
        k_per_subquery=limit,
        max_parent_contexts=parents,
    )
