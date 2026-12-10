"""Dense-поиск: фильтр редакции, карточка и расширение."""

from __future__ import annotations

from neuro_reliability.chat.context_card import ContextCard
from neuro_reliability.models.block_d import Annotation
from neuro_reliability.query.contracts import SubQuery
from neuro_reliability.query.search import EditionIndex
from neuro_reliability.query.search import search_dense
from neuro_reliability.retrieval.store import ScoredPoint
from neuro_reliability.retrieval.store import SearchFilter
from tests.unit.package_factory import make_element


class _Leak:
    """Возвращает чужую редакцию, даже если фильтр её запретил."""

    def __init__(self, points: list[ScoredPoint]) -> None:
        self.points = points
        self.filters: list[SearchFilter] = []

    def alias_target(self, alias: str) -> str | None:
        if alias == "alias-v1":
            return "col-v1"
        return None

    def search(
        self,
        name: str,
        vector: list[float],
        *,
        limit: int,
        query_filter: SearchFilter,
    ) -> list[ScoredPoint]:
        del name, vector, limit
        self.filters.append(query_filter)
        return list(self.points)


def test_neighbor_from_other_edition_is_dropped() -> None:
    edition, _old = _pair()
    leak = _point("OLD", "V0", "D1")
    store = _Leak([_point("A", "V1", "D1"), leak])
    outcome = search_dense(
        subqueries=[_query("SQ1", "порог пункта 1")],
        vectors=[[1.0, 0.0]],
        editions=[edition],
        store=store,
        allowed_versions=frozenset({"V1"}),
        admitted_document_ids=frozenset({"D1"}),
        corpus_snapshot_ids=frozenset({"S1"}),
        user_id="user-a",
        card=_card("X", "V1"),
        k_per_subquery=5,
        max_parent_contexts=6,
    )
    anchors = {item.anchor_id for item in outcome.hits}
    assert "OLD" not in anchors
    assert "A" in anchors
    assert "B" in anchors
    assert "P" in anchors
    assert "U" not in anchors
    joined = " ".join(outcome.events)
    assert "expand:neighbor:B:from:A:version:V1" in joined
    assert "expand:parent:P:from:A:version:V1" in joined
    assert "expand:annotation:N1:from:A:version:V1" in joined
    assert "drop:post:OLD:редакция вне VersionScope" in joined
    assert "hit:context_card:X:V1" in joined
    assert store.filters[0].version_ids == frozenset({"V1"})
    assert outcome.notes[0].annotation_id == "N1"


def test_complex_query_climbs_to_subsection() -> None:
    edition, _old = _pair()
    store = _Leak([_point("A", "V1", "D1")])
    outcome = search_dense(
        subqueries=[_query("SQ1", "порог виброскорости")],
        vectors=[[1.0, 0.0]],
        editions=[edition],
        store=store,
        allowed_versions=frozenset({"V1"}),
        admitted_document_ids=frozenset({"D1"}),
        corpus_snapshot_ids=frozenset({"S1"}),
        user_id="user-a",
        card=None,
        k_per_subquery=5,
        max_parent_contexts=6,
    )
    anchors = {item.anchor_id for item in outcome.hits}
    assert {"A", "P", "U"} <= anchors
    assert "S" not in anchors


def test_parent_budget_stops_the_climb() -> None:
    edition = _chain()
    store = _Leak([_point("LEAF", "V1", "D1")])
    outcome = search_dense(
        subqueries=[_query("SQ1", "порог виброскорости")],
        vectors=[[1.0, 0.0]],
        editions=[edition],
        store=store,
        allowed_versions=frozenset({"V1"}),
        admitted_document_ids=frozenset({"D1"}),
        corpus_snapshot_ids=frozenset({"S1"}),
        user_id="user-a",
        card=None,
        k_per_subquery=5,
        max_parent_contexts=2,
    )
    anchors = {item.anchor_id for item in outcome.hits}
    assert anchors == {"LEAF", "P4", "P3"}


def test_same_element_keeps_every_subquery() -> None:
    edition, _old = _pair()
    store = _Leak([_point("A", "V1", "D1")])
    outcome = search_dense(
        subqueries=[
            _query("SQ1", "порог виброскорости"),
            _query("SQ2", "ресурс подшипника", order_index=1),
        ],
        vectors=[[1.0, 0.0], [1.0, 0.0]],
        editions=[edition],
        store=store,
        allowed_versions=frozenset({"V1"}),
        admitted_document_ids=frozenset({"D1"}),
        corpus_snapshot_ids=frozenset({"S1"}),
        user_id="user-a",
        card=None,
        k_per_subquery=5,
        max_parent_contexts=6,
    )
    seed = next(item for item in outcome.hits if item.anchor_id == "A")
    joined = " ".join(outcome.events)
    assert "queries:SQ1,SQ2" in joined
    assert seed.channel == "dense"
    assert "dense:one_semantic_query" in joined


def _query(subquery_id: str, text: str, order_index: int = 0) -> SubQuery:
    return SubQuery(
        subquery_id=subquery_id,
        order_index=order_index,
        aspect=text,
        semantic_query=text,
    )


def _point(element_id: str, version_id: str, document_id: str) -> ScoredPoint:
    return ScoredPoint(
        point_id=f"p-{element_id}",
        score=0.9,
        payload={
            "element_id": element_id,
            "version_id": version_id,
            "document_id": document_id,
            "snapshot_id": "S1",
            "access_tags": ["user-a"],
        },
    )


def _card(element_id: str, version_id: str) -> ContextCard:
    return ContextCard.model_validate(
        {
            "chat_id": "CH1",
            "revision": 1,
            "boundary_message_id": "M1",
            "schema_version": "context-card-1",
            "norms": [
                {
                    "designation": "ГОСТ Р СИНТ-01",
                    "source_message_id": "M1",
                    "version_id": version_id,
                    "element_id": element_id,
                    "printed_path": "пункт 1",
                }
            ],
            "extractor_version": "context_card_extract_v1",
            "created_at": "2026-12-08T10:02:00Z",
        }
    )


def _pair() -> tuple[EditionIndex, str]:
    root = make_element(
        "R",
        parent_id=None,
        path=["R"],
        element_type="document_root",
    )
    section = make_element(
        "S",
        parent_id="R",
        path=["R", "S"],
        element_type="section",
        number="1",
    )
    subsection = make_element(
        "U",
        parent_id="S",
        path=["R", "S", "U"],
        element_type="subsection",
        number="1",
    )
    paragraph = make_element(
        "P",
        parent_id="U",
        path=["R", "S", "U", "P"],
        element_type="paragraph",
        number="1",
    )
    clause = make_element(
        "A",
        parent_id="P",
        path=["R", "S", "U", "P", "A"],
        element_type="clause",
        number="1",
        text="Порог V1",
    ).model_copy(update={"annotation_ids": ["N1"]})
    neighbor = make_element(
        "B",
        parent_id="P",
        path=["R", "S", "U", "P", "B"],
        element_type="clause",
        number="2",
        text="Сосед V1",
        order_index=1,
    )
    extra = make_element(
        "X",
        parent_id="P",
        path=["R", "S", "U", "P", "X"],
        element_type="clause",
        number="3",
        text="Карточка",
        order_index=2,
    )
    note = Annotation.model_validate(
        {
            "annotation_id": "N1",
            "version_id": "V1",
            "target_entity_type": "element",
            "target_entity_id": "A",
            "resolution_status": "resolved",
            "annotation_type": "clarification",
            "original_text": "примечание стенда",
            "annotation_origin": "official",
            "source_locations": ["L1"],
            "order_index": 0,
            "validation_status": "verified",
        }
    )
    nodes = (
        root,
        section,
        subsection,
        paragraph,
        clause,
        neighbor,
        extra,
    )
    elements = {item.element_id: item for item in nodes}
    edition = EditionIndex(
        snapshot_id="S1",
        document_id="D1",
        version_id="V1",
        alias="alias-v1",
        generation_id="gen-v1",
        elements=elements,
        annotations={"N1": note},
        audience_keys=frozenset({"user-a"}),
        show_fragment=True,
        send_to_provider=True,
        language="ru",
    )
    return edition, "OLD"


def _chain() -> EditionIndex:
    root = make_element(
        "R",
        parent_id=None,
        path=["R"],
        element_type="document_root",
    )
    nodes = [root]
    parent = "R"
    path = ["R"]
    for name in ("P1", "P2", "P3", "P4"):
        path = [*path, name]
        nodes.append(
            make_element(
                name,
                parent_id=parent,
                path=path,
                element_type="paragraph",
                number="1",
                text=name,
            )
        )
        parent = name
    path = [*path, "LEAF"]
    nodes.append(
        make_element(
            "LEAF",
            parent_id=parent,
            path=path,
            element_type="clause",
            number="1",
            text="лист",
        )
    )
    return EditionIndex(
        snapshot_id="S1",
        document_id="D1",
        version_id="V1",
        alias="alias-v1",
        generation_id="gen-v1",
        elements={item.element_id: item for item in nodes},
        annotations={},
        audience_keys=frozenset({"user-a"}),
        show_fragment=True,
        send_to_provider=True,
        language="ru",
    )
