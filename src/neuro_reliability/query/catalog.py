"""Каталог документов, которые пользователь может выбрать.

Видимость берётся из подтверждённого допуска редакции.
Ограниченный документ остаётся в списке с флагом.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from neuro_reliability.access.grants import AccessGrant
from neuro_reliability.api.catalog import CatalogEdition
from neuro_reliability.api.catalog import CatalogEntry
from neuro_reliability.models.block_a import Document
from neuro_reliability.models.block_a import DocumentMetadata
from neuro_reliability.models.block_a import DocumentType
from neuro_reliability.models.block_a import DocumentVersion
from neuro_reliability.models.block_a import VersionArtifact
from neuro_reliability.models.package import LoadedPackage


@dataclass(frozen=True, slots=True)
class CatalogEditionSource:
    """Одна опубликованная редакция и её допуск."""

    document_id: str
    designation: str
    title: str
    document_type: DocumentType
    language: str
    version_id: str
    edition_label: str | None
    audience_keys: tuple[str, ...]
    show_fragment: bool
    indexed: bool


class SnapshotCatalog:
    """Каталог одного закреплённого набора снимков."""

    def __init__(
        self,
        corpus_snapshot_id: str,
        sources: Sequence[CatalogEditionSource],
    ) -> None:
        if corpus_snapshot_id == "":
            raise ValueError("пустая строка запрещена")
        self._corpus_snapshot_id = corpus_snapshot_id
        self._sources = list(sources)

    def corpus_snapshot_id(self) -> str:
        """Набор снимков, который каталог показывает."""
        return self._corpus_snapshot_id

    def entries(self, user_id: str) -> list[CatalogEntry]:
        """Документы пользователя. Чужие редакции скрыты."""
        return build_entries(self._sources, user_id)


def split_admission(
    admitted: Sequence[str],
    visible: set[str],
) -> tuple[list[str], list[str]]:
    """Оставить только документы, которые пользователь всё ещё видит."""
    kept = [item for item in admitted if item in visible]
    denied = [item for item in admitted if item not in visible]
    return kept, denied


def build_entries(
    sources: Sequence[CatalogEditionSource],
    user_id: str,
) -> list[CatalogEntry]:
    """Сгруппировать видимые редакции по документу."""
    grouped: dict[str, list[CatalogEditionSource]] = {}
    order: list[str] = []
    for source in sources:
        if user_id not in source.audience_keys:
            continue
        if source.document_id not in grouped:
            order.append(source.document_id)
            grouped[source.document_id] = []
        grouped[source.document_id].append(source)
    entries = [_entry(grouped[document_id]) for document_id in order]
    entries.sort(key=lambda item: (item.designation, item.document_id))
    return entries


def sources_from_packages(
    packages: Sequence[LoadedPackage],
    grants: Sequence[AccessGrant],
) -> list[CatalogEditionSource]:
    """Редакции снимков, у которых есть подтверждённый допуск."""
    confirmed: dict[str, list[AccessGrant]] = {}
    for grant in grants:
        if grant.status != "confirmed":
            continue
        confirmed.setdefault(grant.artifact_id, []).append(grant)
    sources: list[CatalogEditionSource] = []
    for loaded in packages:
        source = _from_package(loaded, confirmed)
        if source is not None:
            sources.append(source)
    return sources


def _entry(rows: list[CatalogEditionSource]) -> CatalogEntry:
    rows.sort(
        key=lambda item: (
            item.edition_label or "",
            item.version_id,
        )
    )
    first = rows[0]
    languages: list[str] = []
    for row in rows:
        if row.language not in languages:
            languages.append(row.language)
    restricted = any(
        not row.show_fragment or not row.indexed for row in rows
    )
    return CatalogEntry(
        document_id=first.document_id,
        designation=first.designation,
        title=first.title,
        document_type=first.document_type,
        languages=languages,
        editions=[_edition(row) for row in rows],
        restricted=restricted,
        show_fragment=all(row.show_fragment for row in rows),
    )


def _edition(row: CatalogEditionSource) -> CatalogEdition:
    if row.edition_label is None:
        return CatalogEdition(version_id=row.version_id)
    return CatalogEdition(
        version_id=row.version_id,
        edition_label=row.edition_label,
    )


def _from_package(
    loaded: LoadedPackage,
    confirmed: dict[str, list[AccessGrant]],
) -> CatalogEditionSource | None:
    version_id = loaded.manifest.version_id
    document = _one(loaded, "documents", Document)
    version = _version(loaded, version_id)
    if not isinstance(document, Document) or version is None:
        return None
    if version.document_id != document.document_id:
        return None
    links = [
        item
        for item in loaded.collections.get("version_artifacts", ())
        if isinstance(item, VersionArtifact)
        and item.version_id == version_id
    ]
    grants: list[AccessGrant] = []
    for link in links:
        grants.extend(confirmed.get(link.artifact_id, []))
    if not grants:
        return None
    audience = set(grants[0].audience_keys)
    for grant in grants[1:]:
        audience &= set(grant.audience_keys)
    if not audience:
        return None
    languages = [
        link.language
        for link in links
        if link.role == "official_text"
    ]
    language = languages[0] if languages else "ru"
    designation = document.original_designation or document.document_id
    return CatalogEditionSource(
        document_id=document.document_id,
        designation=designation,
        title=_title(loaded, version_id, designation),
        document_type=document.document_type,
        language=language,
        version_id=version_id,
        edition_label=version.edition_label,
        audience_keys=tuple(sorted(audience)),
        show_fragment=all(item.show_fragment for item in grants),
        indexed=all(
            item.send_to_provider and item.allow_indexing
            for item in grants
        ),
    )


def _title(
    loaded: LoadedPackage,
    version_id: str,
    fallback: str,
) -> str:
    for item in loaded.collections.get("document_metadata", ()):
        if (
            isinstance(item, DocumentMetadata)
            and item.version_id == version_id
            and item.titles
        ):
            return item.titles[0].text
    return fallback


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


def _one(
    loaded: LoadedPackage,
    name: str,
    model: type[Document],
) -> Document | None:
    for item in loaded.collections.get(name, ()):
        if isinstance(item, model):
            return item
    return None
