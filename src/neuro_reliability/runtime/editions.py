"""Редакция запроса из опубликованного снимка."""

from __future__ import annotations

from collections.abc import Sequence

from neuro_reliability.access.grants import AccessGrant
from neuro_reliability.chat.source import FragmentOf
from neuro_reliability.models.block_a import DocumentVersion
from neuro_reliability.models.block_a import ExtractionRun
from neuro_reliability.models.block_a import SourceArtifact
from neuro_reliability.models.block_a import SourceLocation
from neuro_reliability.models.block_a import VersionArtifact
from neuro_reliability.models.block_b import StructuralElement
from neuro_reliability.models.block_d import Annotation
from neuro_reliability.models.package import LoadedPackage
from neuro_reliability.query.catalog import sources_from_packages
from neuro_reliability.query.contracts import Evidence
from neuro_reliability.query.search import EditionIndex
from neuro_reliability.query.service import QueryEdition
from neuro_reliability.storage.blobs import BlobStore


def edition_from_package(
    loaded: LoadedPackage,
    grants: Sequence[AccessGrant],
    *,
    alias: str,
    generation_id: str,
    blobs: BlobStore,
) -> QueryEdition | None:
    """Собрать редакцию, если у снимка есть подтверждённый допуск."""
    sources = sources_from_packages([loaded], grants)
    if not sources:
        return None
    source = sources[0]
    elements = _typed(loaded, "structural_elements", StructuralElement)
    version = _version(loaded, source.version_id)
    artifacts = _typed(loaded, "source_artifacts", SourceArtifact)
    return QueryEdition(
        index=EditionIndex(
            snapshot_id=loaded.manifest.snapshot_id,
            document_id=source.document_id,
            version_id=source.version_id,
            alias=alias,
            generation_id=generation_id,
            elements={item.element_id: item for item in elements},
            annotations={
                item.annotation_id: item
                for item in _typed(loaded, "annotations", Annotation)
            },
            audience_keys=frozenset(source.audience_keys),
            show_fragment=source.show_fragment,
            send_to_provider=source.indexed,
            language=source.language,
        ),
        designation=source.designation,
        edition_label=source.edition_label,
        edition_key=None if version is None else version.edition_key,
        effective_date=(
            None if version is None else version.effective_date
        ),
        termination_date=(
            None if version is None else version.termination_date
        ),
        status_assertions=(
            ()
            if version is None
            else tuple(version.status_assertions)
        ),
        locations={
            item.location_id: item
            for item in _typed(loaded, "source_locations", SourceLocation)
        },
        artifacts={item.artifact_id: item for item in artifacts},
        artifact_bytes={
            item.artifact_id: blobs.read(item) for item in artifacts
        },
        version_links=tuple(
            _typed(loaded, "version_artifacts", VersionArtifact)
        ),
        extraction_runs={
            item.extraction_run_id: item
            for item in _typed(loaded, "extraction_runs", ExtractionRun)
        },
    )


def fragment_resolver(editions: Sequence[QueryEdition]) -> FragmentOf:
    """Родительский текст элемента. Страницу берёт локатор."""
    parents: dict[tuple[str, str], str] = {}
    for edition in editions:
        elements = edition.index.elements
        for element in elements.values():
            parent_id = element.parent_id
            if parent_id is None:
                continue
            parent = elements.get(parent_id)
            if parent is None or not parent.text:
                continue
            parents[(edition.index.version_id, element.element_id)] = (
                parent.text
            )

    def resolve(evidence: Evidence) -> tuple[str | None, int | None]:
        text = parents.get((evidence.version_id, evidence.element_id))
        return text, None

    return resolve


def _version(
    loaded: LoadedPackage,
    version_id: str,
) -> DocumentVersion | None:
    for item in loaded.collections.get("document_versions", ()):
        if (
            isinstance(item, DocumentVersion)
            and item.version_id == version_id
        ):
            return item
    return None


def _typed[T](
    loaded: LoadedPackage,
    name: str,
    model: type[T],
) -> list[T]:
    return [
        item
        for item in loaded.collections.get(name, ())
        if isinstance(item, model)
    ]
