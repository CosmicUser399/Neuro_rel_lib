"""Допуск документа к передаче текста провайдеру."""

from __future__ import annotations

from collections.abc import Sequence

from neuro_reliability.access.grants import AccessGrant
from neuro_reliability.llm.gateway import DocumentTransfer
from neuro_reliability.models.block_a import VersionArtifact
from neuro_reliability.models.package import LoadedPackage
from neuro_reliability.retrieval.chunking import snapshot_document


def transfers_for_package(
    loaded: LoadedPackage,
    grants: Sequence[AccessGrant],
) -> dict[str, DocumentTransfer]:
    """Один документ снимка. Нет допуска — передача закрыта."""
    document_id, _document_type = snapshot_document(loaded)
    version_id = loaded.manifest.version_id
    confirmed = {
        item.artifact_id: item
        for item in grants
        if item.status == "confirmed"
    }
    relevant: list[AccessGrant] = []
    rows = loaded.collections.get("version_artifacts", ())
    for item in rows:
        if (
            isinstance(item, VersionArtifact)
            and item.version_id == version_id
            and item.artifact_id in confirmed
        ):
            relevant.append(confirmed[item.artifact_id])
    if not relevant:
        return {
            document_id: DocumentTransfer(
                document_id,
                False,
                (),
                "нет подтверждённого допуска",
            )
        }
    send = all(item.send_to_provider for item in relevant)
    indexing = all(item.allow_indexing for item in relevant)
    reason = _reason(send, indexing)
    tags = tuple(
        sorted({key for item in relevant for key in item.audience_keys})
    )
    return {
        document_id: DocumentTransfer(
            document_id,
            reason is None,
            tags,
            reason,
        )
    }


def _reason(send: bool, indexing: bool) -> str | None:
    if not send:
        return "нет разрешения send_to_provider"
    if not indexing:
        return "индексация запрещена"
    return None
