"""Провайдер эмбеддингов и детерминированный испытательный режим."""

from __future__ import annotations

import hashlib
import math
import os
from collections.abc import Mapping
from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

import yaml

from neuro_reliability.llm.transport import HttpTransport
from neuro_reliability.llm.transport import UrllibTransport
from neuro_reliability.models.block_e import EmbeddingConfiguration

_OPENAI_URL = "https://api.openai.com/v1/embeddings"
_FIELDS = (
    "embedding_configuration_id",
    "provider",
    "model",
    "model_revision",
    "dimensions",
    "distance",
    "preprocessing_revision",
)
_UNPINNED = "unpinned"


class EmbeddingError(Exception):
    """Сбой эмбеддинга. Текст запроса в сообщение не входит."""


class EmbeddingProvider(Protocol):
    """Векторы в том же порядке, что и входные тексты."""

    def embed(self, texts: Sequence[str]) -> Sequence[Sequence[float]]:
        """Посчитать dense-векторы."""


class DeterministicEmbedder:
    """Вектор из SHA-256 текста. Один текст даёт один вектор."""

    def __init__(self, dimensions: int) -> None:
        if dimensions < 1:
            raise ValueError("размерность положительна")
        self.dimensions = dimensions

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Вернуть единичные векторы заданной размерности."""
        return [_unit_vector(text, self.dimensions) for text in texts]


class OpenAIEmbedder:
    """Адаптер OpenAI Embeddings. Ключ передаётся аргументом."""

    def __init__(
        self,
        configuration: EmbeddingConfiguration,
        *,
        api_key: str,
        transport: HttpTransport | None = None,
        endpoint: str = _OPENAI_URL,
    ) -> None:
        if api_key == "":
            raise ValueError("пустой ключ провайдера")
        self._configuration = configuration
        self._api_key = api_key
        self._transport = (
            UrllibTransport() if transport is None else transport
        )
        self._endpoint = endpoint

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Запросить векторы модели из конфигурации."""
        if not texts:
            return []
        body: dict[str, object] = {
            "model": self._configuration.model,
            "input": list(texts),
            "dimensions": self._configuration.dimensions,
        }
        try:
            payload = self._transport.request_json(
                "POST",
                self._endpoint,
                body,
                {"Authorization": f"Bearer {self._api_key}"},
            )
        except RuntimeError as exc:
            raise EmbeddingError("провайдер эмбеддингов недоступен") from exc
        return _read_vectors(
            payload,
            len(texts),
            self._configuration.dimensions,
        )


def load_embedding_configuration(path: Path) -> EmbeddingConfiguration:
    """Прочитать YAML. Пустая ревизия модели остаётся ``unpinned``."""
    parsed = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(parsed, dict):
        raise ValueError("конфигурация эмбеддингов — объект")
    payload: dict[str, object] = {}
    for name in _FIELDS:
        if name in parsed:
            payload[name] = parsed[name]
    if payload.get("model_revision") is None:
        payload["model_revision"] = _UNPINNED
    return EmbeddingConfiguration.model_validate(payload)


def default_embedding_config_path() -> Path:
    """Стартовый файл ``config/embedding/v3-initial.yaml``."""
    return (
        Path(__file__).resolve().parents[3]
        / "config"
        / "embedding"
        / "v3-initial.yaml"
    )


def embedder_from_env(
    configuration: EmbeddingConfiguration,
    kind: str,
) -> EmbeddingProvider:
    """Собрать провайдер. ``openai`` читает ``OPENAI_API_KEY``."""
    if kind == "deterministic":
        return DeterministicEmbedder(configuration.dimensions)
    if kind != "openai":
        raise ValueError("неизвестный эмбеддер")
    api_key = os.environ.get("OPENAI_API_KEY", "")
    if api_key == "":
        raise EmbeddingError("OPENAI_API_KEY не задан")
    return OpenAIEmbedder(configuration, api_key=api_key)


def _unit_vector(text: str, dimensions: int) -> list[float]:
    seed = hashlib.sha256(text.encode("utf-8")).digest()
    values: list[float] = []
    block = 0
    while len(values) < dimensions:
        digest = hashlib.sha256(seed + block.to_bytes(4, "big")).digest()
        block += 1
        offset = 0
        while offset + 4 <= len(digest) and len(values) < dimensions:
            raw = int.from_bytes(digest[offset : offset + 4], "big")
            values.append(raw / 4294967295)
            offset += 4
    scale = math.sqrt(sum(item * item for item in values)) or 1.0
    return [item / scale for item in values]


def _read_vectors(
    payload: Mapping[str, object],
    count: int,
    dimensions: int,
) -> list[list[float]]:
    rows = payload.get("data")
    if not isinstance(rows, list) or len(rows) != count:
        raise EmbeddingError("провайдер вернул иное число векторов")
    ordered: list[tuple[int, list[float]]] = []
    for row in rows:
        if not isinstance(row, dict):
            raise EmbeddingError("провайдер вернул иное число векторов")
        index = row.get("index")
        vector = row.get("embedding")
        if not isinstance(index, int) or not isinstance(vector, list):
            raise EmbeddingError("провайдер вернул иное число векторов")
        if len(vector) != dimensions:
            raise EmbeddingError("размерность вектора не совпала")
        values = [float(item) for item in vector]
        ordered.append((index, values))
    ordered.sort(key=lambda item: item[0])
    return [vector for _index, vector in ordered]
