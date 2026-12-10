"""Dense-поиск, кандидаты карточки и расширение контекста.

Фильтр редакции стоит до поиска и повторяется после него.
Сосед из другой редакции в выборку не входит.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from dataclasses import field

from neuro_reliability.chat.context_card import ContextCard
from neuro_reliability.models.block_b import StructuralElement
from neuro_reliability.models.block_d import Annotation
from neuro_reliability.models.block_e import RetrievalHit
from neuro_reliability.query.contracts import SubQuery
from neuro_reliability.retrieval.store import ScoredPoint
from neuro_reliability.retrieval.store import SearchFilter
from neuro_reliability.retrieval.store import VectorStore

_ADDRESS = re.compile(
    r"пункт|статья|приложени|clause|annex",
    re.IGNORECASE,
)
_STOP = frozenset({"subsection", "section", "chapter", "part"})


@dataclass(frozen=True, slots=True)
class EditionIndex:
    """Дерево одной редакции и алиас её поколения."""

    snapshot_id: str
    document_id: str
    version_id: str
    alias: str
    generation_id: str
    elements: Mapping[str, StructuralElement]
    annotations: Mapping[str, Annotation]
    audience_keys: frozenset[str]
    show_fragment: bool
    send_to_provider: bool
    language: str


@dataclass
class _Candidate:
    document_id: str
    version_id: str
    snapshot_id: str
    element_id: str
    channel: str
    rank: int
    score: float | None
    subquery_ids: list[str]
    generation_id: str
    expanded_from: str | None = None


@dataclass
class SearchOutcome:
    """Попадания, события происхождения и аннотации."""

    hits: list[RetrievalHit] = field(default_factory=list)
    events: list[str] = field(default_factory=list)
    elements: dict[str, StructuralElement] = field(default_factory=dict)
    notes: list[Annotation] = field(default_factory=list)


def search_dense(
    *,
    subqueries: Sequence[SubQuery],
    vectors: Sequence[Sequence[float]],
    editions: Sequence[EditionIndex],
    store: VectorStore,
    allowed_versions: frozenset[str],
    admitted_document_ids: frozenset[str],
    corpus_snapshot_ids: frozenset[str],
    user_id: str,
    card: ContextCard | None,
    k_per_subquery: int,
    max_parent_contexts: int,
) -> SearchOutcome:
    """Найти элементы и расширить их в той же редакции."""
    if len(vectors) != len(subqueries):
        raise ValueError("у каждого подвопроса один вектор")
    outcome = SearchOutcome()
    outcome.events.append("dense:one_semantic_query")
    raw: list[_Candidate] = []
    for subquery, vector in zip(subqueries, vectors, strict=True):
        raw.extend(
            _search_one(
                subquery,
                vector,
                editions,
                store,
                allowed_versions,
                admitted_document_ids,
                corpus_snapshot_ids,
                user_id,
                k_per_subquery,
                outcome.events,
            )
        )
    _context_card(
        card,
        subqueries,
        editions,
        allowed_versions,
        admitted_document_ids,
        corpus_snapshot_ids,
        user_id,
        k_per_subquery,
        raw,
        outcome.events,
    )
    unique = _dedup(raw)
    _expand(
        unique,
        editions,
        _narrow(subqueries),
        max_parent_contexts,
        outcome,
    )
    _materialize(unique, outcome, editions)
    return outcome


def _search_one(
    subquery: SubQuery,
    vector: Sequence[float],
    editions: Sequence[EditionIndex],
    store: VectorStore,
    allowed_versions: frozenset[str],
    admitted: frozenset[str],
    snapshots: frozenset[str],
    user_id: str,
    limit: int,
    events: list[str],
) -> list[_Candidate]:
    found: list[_Candidate] = []
    for edition in editions:
        if not _edition_open(
            edition,
            allowed_versions,
            admitted,
            snapshots,
            user_id,
            events,
        ):
            continue
        target = store.alias_target(edition.alias)
        if target is None:
            events.append(f"drop:alias:{edition.alias}")
            continue
        query_filter = SearchFilter(
            document_ids=frozenset({edition.document_id}),
            version_ids=frozenset({edition.version_id}),
            snapshot_ids=frozenset({edition.snapshot_id}),
            access_tag=user_id,
        )
        points = store.search(
            target,
            vector,
            limit=limit,
            query_filter=query_filter,
        )
        for rank, point in enumerate(points, start=1):
            candidate = _from_point(point, edition, subquery, rank)
            if candidate is None:
                events.append("drop:post:payload")
                continue
            reason = _reject(
                candidate,
                edition,
                allowed_versions,
                admitted,
                snapshots,
                user_id,
            )
            if reason is not None:
                events.append(
                    f"drop:post:{candidate.element_id}:{reason}"
                )
                continue
            found.append(candidate)
    return found


def _from_point(
    point: ScoredPoint,
    edition: EditionIndex,
    subquery: SubQuery,
    rank: int,
) -> _Candidate | None:
    payload = point.payload
    element_id = payload.get("element_id")
    version_id = payload.get("version_id")
    document_id = payload.get("document_id")
    snapshot_id = payload.get("snapshot_id")
    if (
        not isinstance(element_id, str)
        or not isinstance(version_id, str)
        or not isinstance(document_id, str)
        or not isinstance(snapshot_id, str)
        or element_id == ""
        or version_id == ""
        or document_id == ""
        or snapshot_id == ""
    ):
        return None
    return _Candidate(
        document_id=document_id,
        version_id=version_id,
        snapshot_id=snapshot_id,
        element_id=element_id,
        channel="dense",
        rank=rank,
        score=point.score,
        subquery_ids=[subquery.subquery_id],
        generation_id=edition.generation_id,
    )


def _context_card(
    card: ContextCard | None,
    subqueries: Sequence[SubQuery],
    editions: Sequence[EditionIndex],
    allowed_versions: frozenset[str],
    admitted: frozenset[str],
    snapshots: frozenset[str],
    user_id: str,
    limit: int,
    raw: list[_Candidate],
    events: list[str],
) -> None:
    if card is None or not subqueries:
        return
    subquery_id = subqueries[0].subquery_id
    by_version = {item.version_id: item for item in editions}
    for norm in card.norms:
        if norm.element_id is None or norm.version_id is None:
            events.append("skip:context_card:no_element")
            continue
        edition = by_version.get(norm.version_id)
        if edition is None or norm.element_id not in edition.elements:
            events.append(
                f"drop:context_card:{norm.element_id}:нет в снимке"
            )
            continue
        candidate = _Candidate(
            document_id=edition.document_id,
            version_id=edition.version_id,
            snapshot_id=edition.snapshot_id,
            element_id=norm.element_id,
            channel="context_card",
            rank=limit + 1,
            score=None,
            subquery_ids=[subquery_id],
            generation_id=edition.generation_id,
        )
        reason = _reject(
            candidate,
            edition,
            allowed_versions,
            admitted,
            snapshots,
            user_id,
        )
        if reason is not None:
            events.append(
                f"drop:context_card:{norm.element_id}:{reason}"
            )
            continue
        raw.append(candidate)
        events.append(
            f"hit:context_card:{norm.element_id}:{norm.version_id}"
        )


def _dedup(raw: Sequence[_Candidate]) -> list[_Candidate]:
    found: dict[tuple[str, str], _Candidate] = {}
    for item in raw:
        key = (item.version_id, item.element_id)
        current = found.get(key)
        if current is None:
            found[key] = item
            continue
        if item.rank < current.rank:
            current.rank = item.rank
            current.score = item.score
            current.channel = item.channel
            current.generation_id = item.generation_id
        for subquery_id in item.subquery_ids:
            if subquery_id not in current.subquery_ids:
                current.subquery_ids.append(subquery_id)
    return list(found.values())


def _expand(
    unique: list[_Candidate],
    editions: Sequence[EditionIndex],
    narrow: bool,
    parent_budget: int,
    outcome: SearchOutcome,
) -> None:
    by_version = {item.version_id: item for item in editions}
    seeds = list(unique)
    known = {(item.version_id, item.element_id) for item in unique}
    parents_left = parent_budget
    for seed in seeds:
        edition = by_version.get(seed.version_id)
        if edition is None:
            continue
        element = edition.elements.get(seed.element_id)
        if element is None:
            continue
        for kind, node, note in _related(
            element,
            edition,
            narrow,
            parents_left,
        ):
            if kind == "parent":
                parents_left -= 1
            if kind == "annotation" and note is not None:
                outcome.notes.append(note)
                outcome.events.append(
                    "expand:annotation:"
                    f"{note.annotation_id}:from:{seed.element_id}"
                    f":version:{seed.version_id}"
                )
                continue
            key = (node.version_id, node.element_id)
            origin = (
                f"expand:{kind}:{node.element_id}:from:"
                f"{seed.element_id}:version:{seed.version_id}"
            )
            if node.version_id != seed.version_id:
                outcome.events.append(
                    f"drop:expand:{node.element_id}:другая редакция"
                )
                continue
            if key in known:
                outcome.events.append(origin + ":already")
                continue
            known.add(key)
            unique.append(
                _Candidate(
                    document_id=seed.document_id,
                    version_id=seed.version_id,
                    snapshot_id=seed.snapshot_id,
                    element_id=node.element_id,
                    channel=kind,
                    rank=seed.rank + 100,
                    score=None,
                    subquery_ids=list(seed.subquery_ids),
                    generation_id=seed.generation_id,
                    expanded_from=seed.element_id,
                )
            )
            outcome.events.append(origin)


def _related(
    element: StructuralElement,
    edition: EditionIndex,
    narrow: bool,
    parents_left: int,
) -> Iterator[tuple[str, StructuralElement, Annotation | None]]:
    children = _children(edition)
    current_id = element.parent_id
    yielded = 0
    while current_id is not None and yielded < parents_left:
        current = edition.elements.get(current_id)
        if current is None or current.element_type == "document_root":
            break
        if current.version_id != element.version_id:
            break
        yield "parent", current, None
        yielded += 1
        if narrow or current.element_type in _STOP:
            break
        current_id = current.parent_id
    for child in children.get(element.element_id, []):
        if child.version_id == element.version_id and child.text:
            yield "child", child, None
    siblings = children.get(element.parent_id or "", [])
    index = _index(siblings, element.element_id)
    if index is None:
        pass
    else:
        for shift in (-1, 1):
            other = index + shift
            if other < 0 or other >= len(siblings):
                continue
            sibling = siblings[other]
            if sibling.version_id == element.version_id:
                yield "neighbor", sibling, None
    for annotation_id in element.annotation_ids:
        note = edition.annotations.get(annotation_id)
        if note is not None and note.version_id == element.version_id:
            yield "annotation", element, note


def _hit_order(item: _Candidate) -> tuple[int, float, int, str]:
    """Сначала плотные попадания по убыванию сходства."""
    if item.score is None:
        return (1, 0.0, item.rank, item.element_id)
    return (0, -item.score, item.rank, item.element_id)


def _materialize(
    unique: Sequence[_Candidate],
    outcome: SearchOutcome,
    editions: Sequence[EditionIndex],
) -> None:
    by_version = {item.version_id: item for item in editions}
    ordered = sorted(unique, key=_hit_order)
    origins = {
        f"{item.version_id}:{item.element_id}": f"H{index}"
        for index, item in enumerate(ordered, start=1)
    }
    for index, item in enumerate(ordered, start=1):
        edition = by_version.get(item.version_id)
        if edition is None:
            continue
        element = edition.elements.get(item.element_id)
        if element is None:
            continue
        expanded = None
        if item.expanded_from is not None:
            expanded = origins.get(
                f"{item.version_id}:{item.expanded_from}"
            )
        channel = "dense" if item.channel == "dense" else "exact"
        payload: dict[str, object] = {
            "hit_id": f"H{index}",
            "subquery_id": item.subquery_ids[0],
            "snapshot_id": item.snapshot_id,
            "version_id": item.version_id,
            "anchor_type": "element",
            "anchor_id": item.element_id,
            "channel": channel,
            "rank": max(item.rank, 1),
            "generation_id": item.generation_id,
        }
        if item.score is not None:
            payload["score"] = item.score
        if expanded is not None:
            payload["expanded_from_hit_id"] = expanded
        hit = RetrievalHit.model_validate(payload)
        outcome.hits.append(hit)
        joined = ",".join(item.subquery_ids)
        outcome.events.append(
            f"hit:{hit.hit_id}:channel:{item.channel}:"
            f"element:{item.element_id}:queries:{joined}"
        )
        key = f"{item.version_id}:{item.element_id}"
        outcome.elements[key] = element


def _edition_open(
    edition: EditionIndex,
    allowed_versions: frozenset[str],
    admitted: frozenset[str],
    snapshots: frozenset[str],
    user_id: str,
    events: list[str],
) -> bool:
    if edition.version_id not in allowed_versions:
        return False
    if edition.document_id not in admitted:
        return False
    if edition.snapshot_id not in snapshots:
        return False
    if user_id not in edition.audience_keys:
        events.append(f"drop:access:{edition.document_id}")
        return False
    return True


def _reject(
    candidate: _Candidate,
    edition: EditionIndex,
    allowed_versions: frozenset[str],
    admitted: frozenset[str],
    snapshots: frozenset[str],
    user_id: str,
) -> str | None:
    if (
        candidate.version_id != edition.version_id
        or candidate.version_id not in allowed_versions
    ):
        return "редакция вне VersionScope"
    if candidate.document_id not in admitted:
        return "документ вне области"
    if candidate.snapshot_id not in snapshots:
        return "снимок вне корпуса"
    if user_id not in edition.audience_keys:
        return "нет доступа"
    element = edition.elements.get(candidate.element_id)
    if element is None or element.version_id != candidate.version_id:
        return "элемент вне снимка"
    return None


def _children(
    edition: EditionIndex,
) -> dict[str, list[StructuralElement]]:
    grouped: dict[str, list[StructuralElement]] = {}
    for element in edition.elements.values():
        if element.parent_id is None:
            continue
        grouped.setdefault(element.parent_id, []).append(element)
    for rows in grouped.values():
        rows.sort(key=lambda item: (item.order_index, item.element_id))
    return grouped


def _index(rows: Sequence[StructuralElement], element_id: str) -> int | None:
    for index, item in enumerate(rows):
        if item.element_id == element_id:
            return index
    return None


def _narrow(subqueries: Sequence[SubQuery]) -> bool:
    return any(_ADDRESS.search(item.semantic_query) for item in subqueries)
