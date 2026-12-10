"""Структурный parent-child чанкинг редакции.

Поисковый текст хранится в RetrievalChunk.text.
Цитата читается только из StructuralElement.text.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from neuro_reliability.models.block_a import Document
from neuro_reliability.models.block_a import DocumentVersion
from neuro_reliability.models.block_a import VersionArtifact
from neuro_reliability.models.block_b import StructuralElement
from neuro_reliability.models.block_e import RetrievalChunk
from neuro_reliability.models.block_e import content_sha256_for
from neuro_reliability.models.package import LoadedPackage
from neuro_reliability.retrieval.constants import CHUNKING_STRATEGY
from neuro_reliability.retrieval.constants import CHUNKING_VERSION
from neuro_reliability.retrieval.search_text import render_search_text
from neuro_reliability.retrieval.search_text import search_body
from neuro_reliability.retrieval.tokenizer import token_count

logger = logging.getLogger(__name__)

CHUNK_NAMESPACE = uuid.uuid5(
    uuid.NAMESPACE_OID,
    "neuro-reliability.retrieval.chunk.v1",
)


@dataclass(frozen=True, slots=True)
class _Draft:
    element: StructuralElement
    role: str
    ancestors: tuple[StructuralElement, ...]


def chunk_id_for(snapshot_id: str, element_id: str, role: str) -> str:
    """Стабильный UUID точки. Повтор сборки даёт тот же id."""
    key = f"{snapshot_id}:{element_id}:{role}"
    return str(uuid.uuid5(CHUNK_NAMESPACE, key))


def normative_text(element: StructuralElement) -> str | None:
    """Текст цитаты. Берётся из элемента, не из чанка."""
    return element.text


def build_chunks(
    elements: Sequence[StructuralElement],
    *,
    snapshot_id: str,
    document_id: str,
    version_id: str,
    parsing_run_id: str,
    language: str | None = None,
) -> list[RetrievalChunk]:
    """Собрать листовые чанки и родительский контекст."""
    _check_edition(elements, version_id, parsing_run_id)
    kids = _children(elements)
    drafts: list[_Draft] = []
    for root in elements:
        if root.parent_id is None:
            _walk(root, (), kids, drafts, frozenset())
    return _materialize(
        drafts,
        snapshot_id=snapshot_id,
        document_id=document_id,
        language=language,
    )


def chunks_from_package(loaded: LoadedPackage) -> list[RetrievalChunk]:
    """Чанки одной опубликованной редакции."""
    manifest = loaded.manifest
    elements = _elements(loaded)
    document_id, _document_type = snapshot_document(loaded)
    return build_chunks(
        elements,
        snapshot_id=manifest.snapshot_id,
        document_id=document_id,
        version_id=manifest.version_id,
        parsing_run_id=manifest.parsing_run_id,
        language=_language(loaded, manifest.version_id),
    )


def snapshot_document(loaded: LoadedPackage) -> tuple[str, str]:
    """Идентификатор и тип документа снимка."""
    version_id = loaded.manifest.version_id
    document_id = ""
    versions = loaded.collections.get("document_versions", ())
    for item in versions:
        if (
            isinstance(item, DocumentVersion)
            and item.version_id == version_id
        ):
            document_id = item.document_id
            break
    if document_id == "":
        raise ValueError("в снимке нет редакции")
    documents = loaded.collections.get("documents", ())
    for item in documents:
        if isinstance(item, Document) and item.document_id == document_id:
            return document_id, item.document_type
    raise ValueError("в снимке нет документа")


def printed_numbers(loaded: LoadedPackage) -> dict[str, str]:
    """Печатные номера узлов снимка."""
    found: dict[str, str] = {}
    for item in _elements(loaded):
        if item.number is not None:
            found[item.element_id] = item.number
    return found


def _elements(loaded: LoadedPackage) -> list[StructuralElement]:
    rows = loaded.collections.get("structural_elements", ())
    return [item for item in rows if isinstance(item, StructuralElement)]


def _language(loaded: LoadedPackage, version_id: str) -> str | None:
    rows = loaded.collections.get("version_artifacts", ())
    for item in rows:
        if (
            isinstance(item, VersionArtifact)
            and item.version_id == version_id
            and item.role == "official_text"
        ):
            return item.language
    return None


def _check_edition(
    elements: Sequence[StructuralElement],
    version_id: str,
    parsing_run_id: str,
) -> None:
    known = {item.element_id for item in elements}
    for item in elements:
        if item.version_id != version_id:
            raise ValueError("элемент другой редакции")
        if item.parsing_run_id != parsing_run_id:
            raise ValueError("элемент другого запуска разбора")
        parent_id = item.parent_id
        if parent_id is not None and parent_id not in known:
            raise ValueError("родитель узла отсутствует в снимке")


def _children(
    elements: Sequence[StructuralElement],
) -> dict[str, list[StructuralElement]]:
    kids: dict[str, list[StructuralElement]] = {
        item.element_id: [] for item in elements
    }
    for item in elements:
        if item.parent_id is None:
            continue
        kids.setdefault(item.parent_id, []).append(item)
    for group in kids.values():
        group.sort(key=lambda item: (item.order_index, item.element_id))
    return kids


def _walk(
    element: StructuralElement,
    ancestors: tuple[StructuralElement, ...],
    kids: dict[str, list[StructuralElement]],
    drafts: list[_Draft],
    stack: frozenset[str],
) -> None:
    if element.element_id in stack:
        raise ValueError("цикл дерева элементов")
    nested = stack | {element.element_id}
    children = kids.get(element.element_id, [])
    content = [item for item in children if _has_content(item, kids)]
    if element.element_type == "document_root":
        for child in children:
            _walk(child, (*ancestors, element), kids, drafts, nested)
        return
    if content:
        visible = bool(element.source_locations) and bool(
            render_search_text(element, ancestors)
        )
        if visible:
            drafts.append(_Draft(element, "parent", ancestors))
            if search_body(element):
                drafts.append(_Draft(element, "body", ancestors))
        for child in children:
            _walk(child, (*ancestors, element), kids, drafts, nested)
        return
    if element.text and element.source_locations:
        drafts.append(_Draft(element, "leaf", ancestors))


def _has_content(
    element: StructuralElement,
    kids: dict[str, list[StructuralElement]],
) -> bool:
    if element.text:
        return True
    return any(
        _has_content(child, kids)
        for child in kids.get(element.element_id, [])
    )


def _materialize(
    drafts: Sequence[_Draft],
    *,
    snapshot_id: str,
    document_id: str,
    language: str | None,
) -> list[RetrievalChunk]:
    ids = {
        (draft.element.element_id, draft.role): chunk_id_for(
            snapshot_id,
            draft.element.element_id,
            draft.role,
        )
        for draft in drafts
    }
    chunks: list[RetrievalChunk] = []
    for draft in drafts:
        text = render_search_text(draft.element, draft.ancestors)
        if text == "":
            logger.warning(
                "пустой поисковый текст элемента %s",
                draft.element.element_id,
            )
            continue
        parent_id = _parent_chunk_id(draft, ids)
        chunks.append(
            _chunk(
                draft,
                text=text,
                chunk_id=ids[(draft.element.element_id, draft.role)],
                parent_id=parent_id,
                snapshot_id=snapshot_id,
                document_id=document_id,
                language=_chunk_language(draft.element, language),
            )
        )
    return chunks


def _parent_chunk_id(
    draft: _Draft,
    ids: dict[tuple[str, str], str],
) -> str | None:
    if draft.role != "parent":
        own = ids.get((draft.element.element_id, "parent"))
        if own is not None:
            return own
    for ancestor in reversed(draft.ancestors):
        found = ids.get((ancestor.element_id, "parent"))
        if found is not None:
            return found
    return None


def _chunk_language(
    element: StructuralElement,
    fallback: str | None,
) -> str | None:
    if element.language is not None:
        return element.language
    return fallback


def _chunk(
    draft: _Draft,
    *,
    text: str,
    chunk_id: str,
    parent_id: str | None,
    snapshot_id: str,
    document_id: str,
    language: str | None,
) -> RetrievalChunk:
    element = draft.element
    kind = (
        "parent_context" if draft.role == "parent" else "structural_element"
    )
    payload: dict[str, object] = {
        "chunk_id": chunk_id,
        "version_id": element.version_id,
        "parsing_run_id": element.parsing_run_id,
        "document_id": document_id,
        "source_element_ids": [element.element_id],
        "source_object_ids": [],
        "chunk_type": kind,
        "text": text,
        "hierarchy_path": list(element.hierarchy_path),
        "token_count": token_count(text),
        "chunking_strategy": CHUNKING_STRATEGY,
        "chunking_version": CHUNKING_VERSION,
        "source_locations": list(element.source_locations),
        "snapshot_id": snapshot_id,
        "content_sha256": content_sha256_for(text),
    }
    if parent_id is not None:
        payload["parent_id"] = parent_id
    if language is not None:
        payload["language"] = language
    return RetrievalChunk.model_validate(payload)
