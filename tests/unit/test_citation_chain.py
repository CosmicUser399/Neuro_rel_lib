"""Цепочка цитаты: байты, страница и показ фрагмента."""

from __future__ import annotations

import hashlib

from neuro_reliability.models.block_a import SourceArtifact
from neuro_reliability.models.block_a import SourceLocation
from neuro_reliability.models.block_a import VersionArtifact
from neuro_reliability.models.block_b import StructuralElement
from neuro_reliability.query.contracts import Citation
from neuro_reliability.query.contracts import Evidence
from neuro_reliability.query.contracts import VersionScope
from neuro_reliability.query.evidence import evidence_from_element
from neuro_reliability.query.evidence import verify_citation_chain
from neuro_reliability.query.evidence import visible_quote
from tests.unit.package_factory import make_element

_QUOTE = "Порог 3,6."


def test_foreign_evidence_is_rejected() -> None:
    evidence, element, locations, artifacts, raw = _ready()
    verdict = verify_citation_chain(
        citation=_citation("EV-other"),
        evidence_by_id={evidence.evidence_id: evidence},
        elements={element.element_id: element},
        locations=locations,
        artifacts=artifacts,
        artifact_bytes=raw,
        version_links=(),
        version_scope=_scope(),
        corpus_snapshot_ids={"S1"},
        show_fragment=True,
    )
    assert verdict.valid is False
    assert verdict.reason == "чужое Evidence"


def test_snapshot_and_edition_must_belong_to_scope() -> None:
    evidence, element, locations, artifacts, raw = _ready()
    foreign = evidence.model_copy(update={"snapshot_id": "S-other"})
    verdict = _check(foreign, element, locations, artifacts, raw)
    assert verdict.reason == "снимок вне корпуса"
    other = evidence.model_copy(update={"version_id": "V0"})
    verdict = _check(other, element, locations, artifacts, raw)
    assert verdict.reason == "редакция вне VersionScope"


def test_quote_span_and_hash_must_match() -> None:
    evidence, element, locations, artifacts, raw = _ready()
    bad_quote = evidence.model_copy(update={"quote": "нет такого"})
    assert _check(bad_quote, element, locations, artifacts, raw).reason == (
        "цитата вне текста"
    )
    dumped = evidence.model_dump(exclude_none=True)
    dumped["spans"] = [{"segment_index": 0, "start": 0, "end": 1}]
    short = Evidence.model_validate(dumped)
    assert _check(short, element, locations, artifacts, raw).reason == (
        "срез не совпал с quote"
    )
    broken = dict(raw)
    broken["A2"] = "другие байты".encode()
    assert _check(evidence, element, locations, artifacts, broken).reason == (
        "хеш артефакта не совпал"
    )


def test_two_segments_join_with_the_separator() -> None:
    left = "…- См."
    right = "предыдущую редакцию)"
    text = f"{left} {right}"
    dumped = _element(text).model_dump(exclude_none=True)
    dumped["text"] = text
    dumped["source_locations"] = ["L1", "L2"]
    dumped["segments"] = [
        {
            "order_index": 0,
            "text": left,
            "source_location_id": "L1",
            "joiner_after": " ",
        },
        {
            "order_index": 1,
            "text": right,
            "source_location_id": "L2",
        },
    ]
    element = StructuralElement.model_validate(dumped)
    evidence = evidence_from_element(
        element,
        evidence_id="EV1",
        subquery_id="SQ1",
        document_id="D1",
        snapshot_id="S1",
        language="ru",
    )
    assert evidence is not None
    locations = {
        "L1": _location("L1", 0, len(left)),
        "L2": _location("L2", len(left) + 1, len(text)),
    }
    artifacts, raw = _bytes(text)
    verdict = _check(evidence, element, locations, artifacts, raw)
    assert verdict.valid is True


def test_unconfirmed_page_fails_and_markdown_stays_labeled() -> None:
    evidence, element, locations, artifacts, raw = _ready()
    linked = _with_upstream(locations, artifacts)
    missed = verify_citation_chain(
        citation=_citation(evidence.evidence_id),
        evidence_by_id={evidence.evidence_id: evidence},
        elements={element.element_id: element},
        locations=linked[0],
        artifacts=linked[1],
        artifact_bytes=raw,
        version_links=linked[2],
        version_scope=_scope(),
        corpus_snapshot_ids={"S1"},
        show_fragment=True,
        confirmed_pages={0: "другая страница"},
    )
    assert missed.reason == "страница не подтверждена"
    plain = _check(evidence, element, locations, artifacts, raw)
    assert plain.valid is True
    assert "не подтверждена" in plain.locator_label
    assert "Производный текст" in plain.locator_label


def test_other_extraction_run_breaks_the_chain() -> None:
    evidence, element, locations, artifacts, raw = _ready()
    linked = _with_upstream(locations, artifacts, run_id="ER2")
    verdict = verify_citation_chain(
        citation=_citation(evidence.evidence_id),
        evidence_by_id={evidence.evidence_id: evidence},
        elements={element.element_id: element},
        locations=linked[0],
        artifacts=linked[1],
        artifact_bytes=raw,
        version_links=linked[2],
        version_scope=_scope(),
        corpus_snapshot_ids={"S1"},
        show_fragment=True,
    )
    assert verdict.reason == "upstream вне редакции"


def test_hidden_fragment_keeps_the_citation() -> None:
    evidence, element, locations, artifacts, raw = _ready()
    verdict = verify_citation_chain(
        citation=_citation(evidence.evidence_id),
        evidence_by_id={evidence.evidence_id: evidence},
        elements={element.element_id: element},
        locations=locations,
        artifacts=artifacts,
        artifact_bytes=raw,
        version_links=(),
        version_scope=_scope(),
        corpus_snapshot_ids={"S1"},
        show_fragment=False,
    )
    assert verdict.valid is True
    assert verdict.show_quote is False
    assert visible_quote(evidence, False) is None


def _check(
    evidence: Evidence,
    element: StructuralElement,
    locations: dict[str, SourceLocation],
    artifacts: dict[str, SourceArtifact],
    raw: dict[str, bytes],
):
    return verify_citation_chain(
        citation=_citation(evidence.evidence_id),
        evidence_by_id={evidence.evidence_id: evidence},
        elements={element.element_id: element},
        locations=locations,
        artifacts=artifacts,
        artifact_bytes=raw,
        version_links=(),
        version_scope=_scope(),
        corpus_snapshot_ids={"S1"},
        show_fragment=True,
    )


def _ready():
    element = _element(_QUOTE)
    evidence = evidence_from_element(
        element,
        evidence_id="EV1",
        subquery_id="SQ1",
        document_id="D1",
        snapshot_id="S1",
        language="ru",
    )
    assert evidence is not None
    locations = {"L1": _location("L1", 0, len(_QUOTE))}
    artifacts, raw = _bytes(_QUOTE)
    return evidence, element, locations, artifacts, raw


def _element(text: str) -> StructuralElement:
    root = make_element(
        "R",
        parent_id=None,
        path=["R"],
        element_type="document_root",
    )
    del root
    return make_element(
        "A",
        parent_id="R",
        path=["R", "A"],
        text=text,
        number="1",
    )


def _location(location_id: str, start: int, end: int) -> SourceLocation:
    return SourceLocation.model_validate(
        {
            "location_id": location_id,
            "artifact_id": "A2",
            "selector": {"kind": "text", "start": start, "end": end},
        }
    )


def _bytes(text: str) -> tuple[dict[str, SourceArtifact], dict[str, bytes]]:
    raw = text.encode("utf-8")
    artifact = SourceArtifact.model_validate(
        {
            "artifact_id": "A2",
            "kind": "extraction_output",
            "derivation_role": "primary",
            "format": "md",
            "media_type": "text/markdown",
            "storage_key": "blobs/a2.md",
            "sha256": hashlib.sha256(raw).hexdigest(),
            "byte_size": len(raw),
            "encoding": "utf-8",
            "registered_at": "2026-12-08T09:00:00Z",
            "extraction_run_id": "ER1",
        }
    )
    return {artifact.artifact_id: artifact}, {artifact.artifact_id: raw}


def _with_upstream(
    locations: dict[str, SourceLocation],
    artifacts: dict[str, SourceArtifact],
    run_id: str | None = None,
):
    primary = locations["L1"].model_copy(
        update={"upstream_location_ids": ["U1"]}
    )
    updated = dict(locations)
    updated["L1"] = primary
    copies = dict(artifacts)
    if run_id is None:
        pdf = b"%PDF-1.4\n"
        copies["A1"] = SourceArtifact.model_validate(
            {
                "artifact_id": "A1",
                "kind": "original",
                "format": "pdf",
                "media_type": "application/pdf",
                "storage_key": "blobs/a1.pdf",
                "sha256": hashlib.sha256(pdf).hexdigest(),
                "byte_size": len(pdf),
                "registered_at": "2026-12-08T09:00:00Z",
            }
        )
        updated["U1"] = SourceLocation.model_validate(
            {
                "location_id": "U1",
                "artifact_id": "A1",
                "selector": {"kind": "pdf", "page_index": 0},
            }
        )
    else:
        body = b"upstream"
        copies["A3"] = SourceArtifact.model_validate(
            {
                "artifact_id": "A3",
                "kind": "extraction_output",
                "derivation_role": "primary",
                "format": "md",
                "media_type": "text/markdown",
                "storage_key": "blobs/a3.md",
                "sha256": hashlib.sha256(body).hexdigest(),
                "byte_size": len(body),
                "encoding": "utf-8",
                "registered_at": "2026-12-08T09:00:00Z",
                "extraction_run_id": run_id,
            }
        )
        updated["U1"] = SourceLocation.model_validate(
            {
                "location_id": "U1",
                "artifact_id": "A3",
                "selector": {"kind": "text", "start": 0, "end": len(body)},
            }
        )
    link = VersionArtifact.model_validate(
        {
            "version_id": "V1",
            "artifact_id": "A1",
            "language": "ru",
            "role": "official_text",
            "association_evidence": ["L1"],
        }
    )
    return updated, copies, (link,)


def _citation(evidence_id: str) -> Citation:
    return Citation(
        citation_id="CIT1",
        evidence_id=evidence_id,
        designation="ГОСТ Р СИНТ-01",
        printed_path="пункт 1",
        locator_label="проверка",
    )


def _scope() -> VersionScope:
    return VersionScope.model_validate(
        {
            "scope_id": "VS1",
            "groups": [
                {
                    "group_id": "VG1",
                    "label": "редакция V1",
                    "basis": "explicit_edition",
                    "members": [
                        {"document_id": "D1", "version_id": "V1"},
                    ],
                }
            ],
        }
    )
