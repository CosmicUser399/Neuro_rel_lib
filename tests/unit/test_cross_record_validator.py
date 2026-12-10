"""Отрицательные проверки A02–A19, B01–B04 и D01–D04."""

from __future__ import annotations

import hashlib
from dataclasses import replace
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from neuro_reliability.models import Document
from neuro_reliability.models import DocumentMetadata
from neuro_reliability.models import DocumentVersion
from neuro_reliability.models import FieldEvidence
from neuro_reliability.models import ImageSelector
from neuro_reliability.models import ParsingRun
from neuro_reliability.models import SourceArtifact
from neuro_reliability.models import SourceLocation
from neuro_reliability.models import StatusAssertion
from neuro_reliability.models import VersionArtifact
from neuro_reliability.models.block_d import AmendmentOperation
from neuro_reliability.models.block_d import Annotation
from neuro_reliability.models.block_d import DocumentAmendment
from neuro_reliability.models.block_d import DocumentReference
from neuro_reliability.models.partial_date import PartialDate
from neuro_reliability.validators import METRIC_NAMES
from neuro_reliability.validators import PdfGeometry
from neuro_reliability.validators import PdfPageGeometry
from neuro_reliability.validators import ServiceSpan
from neuro_reliability.validators import TableCrossCheck
from neuro_reliability.validators import XlsxGeometry
from neuro_reliability.validators import blocks_publication
from neuro_reliability.validators import compare_table_numbers
from neuro_reliability.validators import expectation_from_structure
from neuro_reliability.validators import operation_effective_date
from neuro_reliability.validators import status_satisfies
from neuro_reliability.validators import validate_records
from tests.unit.package_factory import clone
from tests.unit.package_factory import closed_world
from tests.unit.package_factory import make_element

_ROOT = Path(__file__).resolve().parents[2]
_WHEN = "2026-12-08T09:04:00Z"
_LAW = "116-ФЗ - 2026 - О промышленной безопасности ОПО"


def _rules(report) -> set[str]:
    return {issue.rule_id for issue in report.issues}


def _check(collections, context=None):
    world = closed_world()
    return validate_records(
        collections,
        report_id="VR1",
        parsing_run_id="P1",
        completed_at=_WHEN,
        context=context if context is not None else world.context,
    )


def _world_check(mutator, context=None):
    world = closed_world()
    collections = clone(world)
    mutator(collections)
    facts = context if context is not None else world.context
    return _check(collections, facts), collections


def _provenance(path: str, run: str | None = None, method: str = "verbatim"):
    payload: dict[str, object] = {
        "path": path,
        "source_locations": ["L1"],
        "method": method,
    }
    if run is not None:
        payload["parsing_run_id"] = run
    return payload


def test_closed_world_passes_with_metrics() -> None:
    world = closed_world()
    report = _check(world.collections, world.context)
    assert report.outcome == "pass"
    assert report.issues == []
    assert tuple(report.metrics) == METRIC_NAMES
    assert "object_coverage" not in report.metrics
    assert report.metrics["reference_integrity"] == 0
    assert report.metrics["profile_validation"] == 1
    assert not blocks_publication(report)


def test_a02_predecessor_other_document_and_cycle() -> None:
    world = closed_world()
    collections = clone(world)
    collections["documents"].append(
        Document.model_validate(
            {
                "document_id": "D2",
                "document_type": "UNKNOWN",
                "created_at": "2026-12-08T09:00:00Z",
                "updated_at": "2026-12-08T09:30:00Z",
            }
        )
    )
    collections["document_versions"] = [
        DocumentVersion.model_validate(
            {
                "version_id": "V1",
                "document_id": "D1",
                "edition_evidence": ["L1"],
                "predecessor_version_id": "V2",
            }
        ),
        DocumentVersion.model_validate(
            {
                "version_id": "V2",
                "document_id": "D2",
                "edition_evidence": ["L1"],
                "predecessor_version_id": "V1",
            }
        ),
    ]
    report = _check(collections, world.context)
    assert "A02" in _rules(report)
    assert blocks_publication(report)


def test_a05_conflict_blocks_and_uncertain_keeps_both() -> None:
    world = closed_world()
    conflict = clone(world)
    conflict["document_versions"] = [
        DocumentVersion.model_validate(
            {
                "version_id": "V1",
                "document_id": "D1",
                "edition_evidence": [],
                "effective_date": {"year": 2032},
                "termination_date": {"year": 2031},
                "provenance": [
                    _provenance("/effective_date"),
                    _provenance("/termination_date"),
                ],
            }
        )
    ]
    blocked = _check(conflict, world.context)
    assert any(
        issue.rule_id == "A05" and issue.severity == "error"
        for issue in blocked.issues
    )
    assert blocks_publication(blocked)
    uncertain = clone(world)
    uncertain["document_versions"] = [
        DocumentVersion.model_validate(
            {
                "version_id": "V1",
                "document_id": "D1",
                "edition_evidence": [],
                "effective_date": {"year": 2032},
                "termination_date": {"year": 2032, "month": 6},
                "provenance": [
                    _provenance("/effective_date"),
                    _provenance("/termination_date"),
                ],
            }
        )
    ]
    review = _check(uncertain, world.context)
    assert any(
        issue.rule_id == "A05" and issue.severity == "warning"
        for issue in review.issues
    )
    assert not blocks_publication(review)


def test_a06_conflict_blocks_inference_not_records() -> None:
    world = closed_world()
    collections = clone(world)
    assertions = [
        {
            "status": "in_force",
            "jurisdiction": "SYNTH-J1",
            "as_of_date": {"year": 2032, "month": 6, "day": 1},
            "observed_at": _WHEN,
            "source_locations": ["L1"],
        },
        {
            "status": "suspended",
            "jurisdiction": "SYNTH-J1",
            "as_of_date": {"year": 2032, "month": 6, "day": 1},
            "observed_at": _WHEN,
            "source_locations": ["L1"],
        },
    ]
    collections["document_versions"] = [
        DocumentVersion.model_validate(
            {
                "version_id": "V1",
                "document_id": "D1",
                "edition_evidence": [],
                "status_assertions": assertions,
            }
        )
    ]
    report = _check(collections, world.context)
    assert any(
        issue.rule_id == "A06" and issue.severity == "warning"
        for issue in report.issues
    )
    assert len(assertions) == 2
    on = PartialDate.model_validate({"year": 2032, "month": 6, "day": 1})
    stored = [StatusAssertion.model_validate(item) for item in assertions]
    assert status_satisfies(stored, "SYNTH-J1", on) is False
    unknown = StatusAssertion.model_validate(
        {
            "status": "in_force",
            "jurisdiction": "UNKNOWN",
            "as_of_date": {"year": 2032, "month": 6, "day": 1},
            "observed_at": _WHEN,
            "source_locations": ["L1"],
        }
    )
    assert status_satisfies([unknown], "SYNTH-J1", on) is False
    with pytest.raises(ValidationError):
        StatusAssertion.model_validate(
            {
                "status": "in_force",
                "jurisdiction": "SYNTH-J1",
                "observed_at": _WHEN,
                "source_locations": ["L1"],
            }
        )


def test_a07_pointer_coverage_and_method() -> None:
    world = closed_world()
    missing = clone(world)
    missing["document_metadata"] = [
        DocumentMetadata.model_validate(
            {
                "version_id": "V1",
                "titles": [{"language": "ru", "text": "Заголовок"}],
            }
        )
    ]
    report = _check(missing, world.context)
    assert any(
        issue.rule_id == "A07" and issue.field_path == "/titles/0"
        for issue in report.issues
    )
    bad_pointer = clone(world)
    bad_pointer["document_metadata"] = [
        DocumentMetadata.model_validate(
            {
                "version_id": "V1",
                "titles": [{"language": "ru", "text": "Заголовок"}],
                "provenance": [_provenance("/titles/1")],
            }
        )
    ]
    pointed = _check(bad_pointer, world.context)
    assert "A07" in _rules(pointed)
    with pytest.raises(ValidationError):
        FieldEvidence.model_validate(
            {"path": "/titles/0", "source_locations": ["L1"]}
        )


def test_a09_hash_key_and_parent_path() -> None:
    world = closed_world()
    mismatched = replace(
        world.context,
        artifact_bytes={"A1": b"a\nb"},
    )
    report = _check(world.collections, mismatched)
    assert "A09" in _rules(report)
    changed = replace(
        world.context,
        registered_storage_keys={"A1": "blobs/old.pdf"},
    )
    renamed = _check(world.collections, changed)
    assert "A09" in _rules(renamed)
    with pytest.raises(ValidationError):
        SourceArtifact.model_validate(
            {
                "artifact_id": "A9",
                "kind": "original",
                "format": "pdf",
                "media_type": "application/pdf",
                "storage_key": "../a.pdf",
                "sha256": "ab" * 32,
                "byte_size": 1,
                "registered_at": _WHEN,
            }
        )


def test_a10_edition_key_is_not_blob_dedup() -> None:
    world = closed_world()
    collections = clone(world)
    original = collections["source_artifacts"][0]
    assert isinstance(original, SourceArtifact)
    collections["document_versions"] = [
        DocumentVersion.model_validate(
            {
                "version_id": "V1",
                "document_id": "D1",
                "edition_key": "rev-1",
                "edition_evidence": ["L1"],
            }
        ),
        DocumentVersion.model_validate(
            {
                "version_id": "V2",
                "document_id": "D1",
                "edition_key": "rev-2",
                "edition_evidence": ["L1"],
            }
        ),
    ]
    twin = original.model_copy(update={"artifact_id": "A1b"})
    collections["source_artifacts"].append(twin)
    collections["version_artifacts"].append(
        VersionArtifact.model_validate(
            {
                "version_id": "V2",
                "artifact_id": "A1b",
                "language": "ru",
                "role": "official_text",
                "association_evidence": ["L1"],
            }
        )
    )
    clean = _check(collections, world.context)
    assert "A10" not in _rules(clean)
    collections["document_versions"][1] = DocumentVersion.model_validate(
        {
            "version_id": "V2",
            "document_id": "D1",
            "edition_key": "rev-1",
            "edition_evidence": ["L1"],
        }
    )
    conflict = _check(collections, world.context)
    assert "A10" in _rules(conflict)
    assert len(collections["document_versions"]) == 2


def test_a12_unicode_offsets() -> None:
    text = "A😀\r\nБ"
    assert text[4:5] == "Б"
    with pytest.raises(ValidationError):
        SourceLocation.model_validate(
            {
                "location_id": "L0",
                "artifact_id": "A2",
                "selector": {"kind": "text", "start": 0, "end": 0},
            }
        )
    world = closed_world()
    collections = clone(world)
    raw = text.encode("utf-8")
    collections["source_artifacts"].append(
        SourceArtifact.model_validate(
            {
                "artifact_id": "A2t",
                "kind": "extraction_output",
                "derivation_role": "cross_check",
                "format": "txt",
                "media_type": "text/plain",
                "storage_key": "blobs/a2.txt",
                "sha256": hashlib.sha256(raw).hexdigest(),
                "byte_size": len(raw),
                "encoding": "utf-8",
                "registered_at": _WHEN,
                "extraction_run_id": "ER1",
            }
        )
    )
    collections["source_locations"].append(
        SourceLocation.model_validate(
            {
                "location_id": "Lt",
                "artifact_id": "A2t",
                "selector": {"kind": "text", "start": 4, "end": 6},
            }
        )
    )
    facts = replace(world.context, artifact_bytes={"A2t": raw})
    report = _check(collections, facts)
    assert "A12" in _rules(report)


def test_a13_page_and_crop_box() -> None:
    world = closed_world()
    collections = clone(world)
    collections["source_locations"].append(
        SourceLocation.model_validate(
            {
                "location_id": "Lp",
                "artifact_id": "A1",
                "selector": {
                    "kind": "pdf",
                    "page_index": 0,
                    "printed_label": "iv",
                },
            }
        )
    )
    page = PdfPageGeometry(width=100, height=100)
    ok_context = replace(
        world.context,
        pdf_geometry={"A1": PdfGeometry(pages=(page,))},
    )
    assert "A13" not in _rules(_check(collections, ok_context))
    collections["source_locations"][-1] = SourceLocation.model_validate(
        {
            "location_id": "Lp",
            "artifact_id": "A1",
            "selector": {"kind": "pdf", "page_index": 1},
        }
    )
    assert "A13" in _rules(_check(collections, ok_context))
    collections["source_locations"][-1] = SourceLocation.model_validate(
        {
            "location_id": "Lp",
            "artifact_id": "A1",
            "selector": {
                "kind": "pdf",
                "page_index": 0,
                "box": [0, 0, 200, 10],
            },
        }
    )
    assert "A13" in _rules(_check(collections, ok_context))


def test_a14_xlsx_name_and_image_box() -> None:
    with pytest.raises(ValidationError):
        ImageSelector.model_validate({"kind": "image", "box": [0, 0, 1.5, 2]})
    world = closed_world()
    collections = clone(world)
    collections["source_artifacts"].append(
        SourceArtifact.model_validate(
            {
                "artifact_id": "Ax",
                "kind": "extraction_output",
                "derivation_role": "cross_check",
                "format": "xlsx",
                "media_type": "application/vnd.ms-excel",
                "storage_key": "blobs/a.xlsx",
                "sha256": "cd" * 32,
                "byte_size": 4,
                "registered_at": _WHEN,
                "extraction_run_id": "ER1",
            }
        )
    )
    collections["source_locations"].append(
        SourceLocation.model_validate(
            {
                "location_id": "Lx",
                "artifact_id": "Ax",
                "selector": {
                    "kind": "xlsx",
                    "sheet_index": 0,
                    "sheet_name": "Лист",
                    "row_start": 0,
                    "row_end": 2,
                    "col_start": 1,
                    "col_end": 3,
                },
            }
        )
    )
    facts = replace(
        world.context,
        xlsx_geometry={"Ax": XlsxGeometry(sheet_names=("Данные",))},
    )
    assert "A14" in _rules(_check(collections, facts))


def test_a15_two_primaries_and_foreign_run() -> None:
    world = closed_world()
    collections = clone(world)
    primary = collections["source_artifacts"][1]
    assert isinstance(primary, SourceArtifact)
    collections["source_artifacts"].append(
        primary.model_copy(
            update={
                "artifact_id": "A3",
                "storage_key": "blobs/a3.md",
            }
        )
    )
    assert "A15" in _rules(_check(collections, world.context))
    foreign = clone(world)
    foreign["document_versions"].append(
        DocumentVersion.model_validate(
            {
                "version_id": "V2",
                "document_id": "D1",
                "edition_evidence": [],
            }
        )
    )
    foreign["parsing_runs"].append(
        ParsingRun.model_validate(
            {
                "parsing_run_id": "P2",
                "version_id": "V2",
                "input_artifact_ids": ["A2"],
                "parser_version": "synthetic-build",
                "profile_id": "FZ",
                "profile_version": "1",
                "profile_sha256": next(
                    iter(world.context.profile_snapshots or ())
                ),
                "completed_at": _WHEN,
            }
        )
    )
    assert "A15" in _rules(_check(foreign, world.context))


def test_a16_upstream_of_another_run() -> None:
    world = closed_world()
    collections = clone(world)
    collections["source_artifacts"].append(
        SourceArtifact.model_validate(
            {
                "artifact_id": "A9",
                "kind": "original",
                "format": "pdf",
                "media_type": "application/pdf",
                "storage_key": "blobs/a9.pdf",
                "sha256": "ef" * 32,
                "byte_size": 3,
                "registered_at": _WHEN,
            }
        )
    )
    collections["source_locations"].extend(
        [
            SourceLocation.model_validate(
                {
                    "location_id": "L9",
                    "artifact_id": "A9",
                    "selector": {"kind": "whole"},
                }
            ),
            SourceLocation.model_validate(
                {
                    "location_id": "L2",
                    "artifact_id": "A2",
                    "selector": {"kind": "text", "start": 0, "end": 1},
                    "upstream_location_ids": ["L9"],
                }
            ),
        ]
    )
    assert "A16" in _rules(_check(collections, world.context))


def test_a17_run_belongs_to_version() -> None:
    world = closed_world()
    collections = clone(world)
    collections["document_versions"] = [
        DocumentVersion.model_validate(
            {
                "version_id": "V1",
                "document_id": "D1",
                "edition_evidence": [],
                "publication_date": {"year": 2032, "month": 5},
                "provenance": [
                    _provenance(
                        "/publication_date",
                        run="P2",
                        method="normalized",
                    )
                ],
            }
        )
    ]
    collections["document_versions"].append(
        DocumentVersion.model_validate(
            {
                "version_id": "V2",
                "document_id": "D1",
                "edition_evidence": [],
            }
        )
    )
    profile = next(iter(world.context.profile_snapshots or ()))
    collections["parsing_runs"].append(
        ParsingRun.model_validate(
            {
                "parsing_run_id": "P2",
                "version_id": "V2",
                "input_artifact_ids": ["A2"],
                "parser_version": "synthetic-build",
                "profile_id": "FZ",
                "profile_version": "1",
                "profile_sha256": profile,
                "completed_at": _WHEN,
            }
        )
    )
    collections["version_artifacts"].append(
        VersionArtifact.model_validate(
            {
                "version_id": "V2",
                "artifact_id": "A1",
                "language": "ru",
                "role": "edition_copy",
                "association_evidence": ["L1"],
            }
        )
    )
    assert "A17" in _rules(_check(collections, world.context))
    bare = clone(world)
    bare["document_versions"] = [
        DocumentVersion.model_validate(
            {
                "version_id": "V1",
                "document_id": "D1",
                "edition_evidence": [],
                "publication_date": {"year": 2032, "month": 5},
                "provenance": [
                    _provenance("/publication_date", method="normalized")
                ],
            }
        )
    ]
    assert "A17" in _rules(_check(bare, world.context))


def test_a19_missing_snapshot_blocks_reproduction() -> None:
    world = closed_world()
    empty = replace(world.context, profile_snapshots=set())
    report = _check(world.collections, empty)
    assert "A19" in _rules(report)
    assert blocks_publication(report)
    second = clone(world)
    profile = next(iter(world.context.profile_snapshots or ()))
    second["parsing_runs"].append(
        ParsingRun.model_validate(
            {
                "parsing_run_id": "P2",
                "version_id": "V1",
                "input_artifact_ids": ["A2"],
                "parser_version": "synthetic-build",
                "profile_id": "FZ",
                "profile_version": "1",
                "profile_sha256": profile,
                "completed_at": _WHEN,
            }
        )
    )
    kept = _check(second, world.context)
    assert "A19" not in _rules(kept)
    ids = {item.artifact_id for item in second["source_artifacts"]}
    assert {"A1", "A2"}.issubset(ids)


def test_admission_requires_confirmed_original() -> None:
    world = closed_world()
    facts = replace(world.context, admitted_artifact_ids=set())
    report = _check(world.collections, facts)
    assert "ADMISSION" in _rules(report)
    assert blocks_publication(report)


def test_b01_chain_cycle_and_foreign_parent() -> None:
    world = closed_world()
    chain = clone(world)
    nodes = [
        make_element(
            "E0",
            parent_id=None,
            path=["E0"],
            element_type="document_root",
        )
    ]
    parent = "E0"
    path = ["E0"]
    for index in range(1, 7):
        element_id = f"E{index}"
        path = [*path, element_id]
        nodes.append(
            make_element(
                element_id,
                parent_id=parent,
                path=path,
                number=str(index),
            )
        )
        parent = element_id
    chain["structural_elements"] = nodes
    assert "B01" not in _rules(_check(chain, world.context))
    cycled = clone(world)
    cycled["structural_elements"] = [
        make_element("E1", parent_id="E2", path=["E2", "E1"]),
        make_element("E2", parent_id="E1", path=["E1", "E2"]),
    ]
    assert "B01" in _rules(_check(cycled, world.context))
    foreign = clone(world)
    foreign["document_versions"].append(
        DocumentVersion.model_validate(
            {
                "version_id": "V0",
                "document_id": "D1",
                "edition_evidence": [],
            }
        )
    )
    foreign["structural_elements"] = [
        make_element(
            "E0",
            parent_id=None,
            path=["E0"],
            element_type="document_root",
            version_id="V0",
        ),
        make_element(
            "E1",
            parent_id="E0",
            path=["E0", "E1"],
            version_id="V1",
        ),
    ]
    assert "B01" in _rules(_check(foreign, world.context))


def test_b02_sibling_path_is_not_overwritten() -> None:
    world = closed_world()
    distinct = clone(world)
    distinct["structural_elements"] = [
        make_element(
            "E0",
            parent_id=None,
            path=["E0"],
            element_type="document_root",
        ),
        make_element(
            "E14",
            parent_id="E0",
            path=["E0", "E14"],
            element_type="article",
            number="14",
        ),
        make_element(
            "E14_1",
            parent_id="E0",
            path=["E0", "E14_1"],
            element_type="article",
            number="14_1",
            order_index=1,
        ),
    ]
    assert "B02" not in _rules(_check(distinct, world.context))
    same = clone(world)
    same["structural_elements"] = [
        make_element(
            "E0",
            parent_id=None,
            path=["E0"],
            element_type="document_root",
        ),
        make_element(
            "E14a",
            parent_id="E0",
            path=["E0", "E14a"],
            element_type="article",
            number="14",
        ),
        make_element(
            "E14b",
            parent_id="E0",
            path=["E0", "E14b"],
            element_type="article",
            number="14",
            order_index=1,
        ),
    ]
    report = _check(same, world.context)
    assert "B02" in _rules(report)
    assert {item.element_id for item in same["structural_elements"]} == {
        "E0",
        "E14a",
        "E14b",
    }


def test_b03_parent_duplicate_and_service_line() -> None:
    world = closed_world()
    collections = clone(world)
    collections["source_locations"].extend(
        [
            SourceLocation.model_validate(
                {
                    "location_id": "Lp",
                    "artifact_id": "A2",
                    "selector": {"kind": "text", "start": 0, "end": 4},
                }
            ),
            SourceLocation.model_validate(
                {
                    "location_id": "Lc",
                    "artifact_id": "A2",
                    "selector": {"kind": "text", "start": 0, "end": 4},
                }
            ),
        ]
    )
    collections["structural_elements"] = [
        make_element(
            "E0",
            parent_id=None,
            path=["E0"],
            element_type="document_root",
        ),
        make_element(
            "Ep",
            parent_id="E0",
            path=["E0", "Ep"],
            location_id="Lp",
        ),
        make_element(
            "Ec",
            parent_id="Ep",
            path=["E0", "Ep", "Ec"],
            location_id="Lc",
        ),
    ]
    assert "B03" in _rules(_check(collections, world.context))
    skipped = clone(world)
    skipped["source_locations"].extend(
        [
            SourceLocation.model_validate(
                {
                    "location_id": "Ls",
                    "artifact_id": "A2",
                    "selector": {"kind": "text", "start": 0, "end": 1},
                }
            )
        ]
    )
    skipped["structural_elements"] = [
        make_element(
            "E0",
            parent_id=None,
            path=["E0"],
            element_type="document_root",
        ),
        make_element(
            "Es",
            parent_id="E0",
            path=["E0", "Es"],
            location_id="Ls",
        ),
    ]
    facts = replace(
        world.context,
        service_spans=[ServiceSpan("A2", 1, 3)],
    )
    assert "B03" not in _rules(_check(skipped, facts))


def test_b04_index_keeps_number_and_abstract_is_separate() -> None:
    world = closed_world()
    missing = clone(world)
    missing["structural_elements"] = [
        make_element(
            "E0",
            parent_id=None,
            path=["E0"],
            element_type="document_root",
        ),
        make_element(
            "Ei",
            parent_id="E0",
            path=["E0", "Ei"],
            element_type="index_entry",
        ),
    ]
    assert "B04" in _rules(_check(missing, world.context))
    separate = clone(world)
    separate["structural_elements"] = [
        make_element(
            "E0",
            parent_id=None,
            path=["E0"],
            element_type="document_root",
        ),
        make_element(
            "Ea",
            parent_id="E0",
            path=["E0", "Ea"],
            element_type="abstract",
        ),
        make_element(
            "Eh",
            parent_id="E0",
            path=["E0", "Eh"],
            element_type="amendment_history",
            order_index=1,
        ),
    ]
    assert "B04" not in _rules(_check(separate, world.context))


def test_d01_target_stays_in_version() -> None:
    world = closed_world()
    good = clone(world)
    good["structural_elements"] = [
        make_element(
            "E0",
            parent_id=None,
            path=["E0"],
            element_type="document_root",
        ),
        make_element(
            "E16",
            parent_id="E0",
            path=["E0", "E16"],
            element_type="article",
            number="16",
        ),
        make_element(
            "E17",
            parent_id="E16",
            path=["E0", "E16", "E17"],
            element_type="paragraph",
        ),
    ]
    good["annotations"] = [
        Annotation.model_validate(
            {
                "annotation_id": "N1",
                "version_id": "V1",
                "target_entity_type": "paragraph",
                "target_entity_id": "E17",
                "resolution_status": "resolved",
                "annotation_type": "editorial_note",
                "original_text": "примечание к абзацу",
                "annotation_origin": "official",
                "source_locations": ["L1"],
                "order_index": 0,
                "validation_status": "verified",
            }
        )
    ]
    assert "D01" not in _rules(_check(good, world.context))
    bad = clone(world)
    bad["document_versions"].append(
        DocumentVersion.model_validate(
            {
                "version_id": "V0",
                "document_id": "D1",
                "edition_evidence": [],
            }
        )
    )
    bad["structural_elements"] = [
        make_element(
            "E17",
            parent_id=None,
            path=["E17"],
            element_type="document_root",
            version_id="V0",
        )
    ]
    bad["annotations"] = [
        Annotation.model_validate(
            {
                "annotation_id": "N1",
                "version_id": "V1",
                "target_entity_type": "element",
                "target_entity_id": "E17",
                "resolution_status": "resolved",
                "annotation_type": "editorial_note",
                "original_text": "чужая редакция",
                "annotation_origin": "official",
                "source_locations": ["L1"],
                "order_index": 0,
                "validation_status": "needs_review",
            }
        )
    ]
    assert "D01" in _rules(_check(bad, world.context))


def test_d02_ambiguous_target_is_not_confirmed() -> None:
    world = closed_world()

    def _pair(status: str) -> dict[str, list]:
        collections = clone(world)
        collections["structural_elements"] = [
            make_element(
                "E0",
                parent_id=None,
                path=["E0"],
                element_type="document_root",
            ),
            make_element(
                "Ea",
                parent_id="E0",
                path=["E0", "Ea"],
                number="2_1",
            ),
            make_element(
                "Eb",
                parent_id="E0",
                path=["E0", "Eb"],
                number="2_1",
                order_index=1,
            ),
        ]
        payload: dict[str, object] = {
            "reference_id": "R1",
            "version_id": "V1",
            "source_entity_id": "Ea",
            "source_entity_type": "element",
            "reference_type": "internal_reference",
            "original_reference_text": "пункт 2_1",
            "resolution_status": status,
            "source_locations": ["L1"],
            "target_number": "2_1",
        }
        if status == "resolved":
            payload["target_entity_type"] = "element"
            payload["target_entity_id"] = "Ea"
        collections["document_references"] = [
            DocumentReference.model_validate(payload)
        ]
        return collections

    assert "D02" not in _rules(_check(_pair("unresolved"), world.context))
    assert "D02" in _rules(_check(_pair("resolved"), world.context))


def test_d03_target_version_and_unknown_amending_document() -> None:
    world = closed_world()
    collections = clone(world)
    collections["documents"].append(
        Document.model_validate(
            {
                "document_id": "D2",
                "document_type": "UNKNOWN",
                "created_at": "2026-12-08T09:00:00Z",
                "updated_at": "2026-12-08T09:30:00Z",
            }
        )
    )
    collections["document_versions"].append(
        DocumentVersion.model_validate(
            {
                "version_id": "V2",
                "document_id": "D2",
                "edition_evidence": [],
            }
        )
    )
    collections["document_amendments"] = [
        DocumentAmendment.model_validate(
            {
                "amendment_id": "AM1",
                "target_document_id": "D1",
                "target_version_id": "V2",
                "amendment_type": "addition",
                "original_text": "изменение",
                "source_locations": ["L1"],
                "validation_status": "needs_review",
                "amending_document_id": "D-missing",
            }
        )
    ]
    report = _check(collections, world.context)
    assert "D03" in _rules(report)
    assert not any(issue.entity_id == "D-missing" for issue in report.issues)


def test_d04_dates_are_not_copied() -> None:
    amendment = DocumentAmendment.model_validate(
        {
            "amendment_id": "AM1",
            "target_document_id": "D1",
            "amendment_type": "addition",
            "original_text": "общая дата и исключение",
            "source_locations": ["L1"],
            "validation_status": "needs_review",
            "effective_date": {"year": 2032, "month": 3, "day": 1},
            "operations": [
                {
                    "operation_id": "OP1",
                    "order_index": 0,
                    "operation_type": "addition",
                    "target_entity_type": "paragraph",
                    "original_text": "добавить",
                    "source_locations": ["L1"],
                    "resolution_status": "unresolved",
                    "validation_status": "needs_review",
                    "effective_date": {
                        "year": 2032,
                        "month": 4,
                        "day": 1,
                    },
                    "applicability_date": {
                        "year": 2032,
                        "month": 6,
                        "day": 1,
                    },
                }
            ],
        }
    )
    world = closed_world()
    collections = clone(world)
    collections["document_amendments"] = [amendment]
    assert "D04" not in _rules(_check(collections, world.context))
    copied = amendment.model_copy(deep=True)
    copied.operations[0] = AmendmentOperation.model_validate(
        {
            "operation_id": "OP1",
            "order_index": 0,
            "operation_type": "applicability_change",
            "target_entity_type": "paragraph",
            "original_text": "исключение",
            "source_locations": ["L1"],
            "resolution_status": "unresolved",
            "validation_status": "needs_review",
            "effective_date": {"year": 2032, "month": 3, "day": 1},
            "applicability_date": {"year": 2032, "month": 6, "day": 1},
        }
    )
    collections["document_amendments"] = [copied]
    assert "D04" in _rules(_check(collections, world.context))
    assert (
        operation_effective_date(copied.operations[0], copied)
        == copied.operations[0].effective_date
    )
    undated = AmendmentOperation.model_validate(
        {
            "operation_id": "OP0",
            "order_index": 0,
            "operation_type": "addition",
            "target_entity_type": "paragraph",
            "original_text": "без своей даты",
            "source_locations": ["L1"],
            "resolution_status": "unresolved",
            "validation_status": "needs_review",
        }
    )
    assert operation_effective_date(undated, amendment) is None


def test_numbering_matches_fz116_expectation() -> None:
    path = _ROOT / "fixtures/prototype/fz116_expectations.yaml"
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    expectation = expectation_from_structure(loaded["structure"])
    world = closed_world()
    collections = clone(world)
    elements = [
        make_element(
            "E0",
            parent_id=None,
            path=["E0"],
            element_type="document_root",
        )
    ]
    groups = (
        ("article", expectation.article_numbers, "AR"),
        ("appendix", expectation.appendix_numbers, "AP"),
        ("chapter", expectation.chapter_numbers, "CH"),
    )
    for element_type, numbers, prefix in groups:
        for index, number in enumerate(numbers):
            element_id = f"{prefix}{index}"
            elements.append(
                make_element(
                    element_id,
                    parent_id="E0",
                    path=["E0", element_id],
                    element_type=element_type,
                    number=number,
                    order_index=index,
                )
            )
    collections["structural_elements"] = elements
    facts = replace(world.context, structure=expectation)
    assert "NUMBERING" not in _rules(_check(collections, facts))
    elements = [
        item
        for item in elements
        if getattr(item, "number", None) != expectation.article_numbers[0]
    ]
    collections["structural_elements"] = elements
    missed = _check(collections, facts)
    assert "NUMBERING" in _rules(missed)
    assert blocks_publication(missed)


def test_rd32_warns_and_does_not_block() -> None:
    primary = (
        "Страница 2\n"
        "<table><tr><td>250 и более, но менее 250</td></tr></table>\n"
    )
    cross = "Страница 2\n250 и более, но менее 2500\n"
    issues = compare_table_numbers(primary, cross)
    assert issues
    assert all(item.severity == "warning" for item in issues)
    assert any("числа не сверены" in item.message for item in issues)
    assert any("250" in item.message for item in issues)
    world = closed_world()
    facts = replace(
        world.context,
        table_checks=[TableCrossCheck(primary_text=primary, cross_text=cross)],
    )
    report = _check(world.collections, facts)
    assert report.outcome == "review"
    assert not blocks_publication(report)
    same = "Страница 1\n<table><tr><td>менее 2500</td></tr></table>\n"
    assert compare_table_numbers(same, same) == []


def _corpus() -> tuple[str, str] | None:
    folders = (
        "data/documents/116-FZ/versions/2026/extracted",
        "data/raw",
        "data/extracted",
        "sources",
    )
    for relative in folders:
        folder = _ROOT / relative
        markdown = folder / f"{_LAW}.md"
        plain = folder / f"{_LAW}.txt"
        if markdown.is_file() and plain.is_file():
            return (
                markdown.read_text(encoding="utf-8-sig"),
                plain.read_text(encoding="utf-8-sig"),
            )
    return None


@pytest.mark.real_corpus
def test_rd32_catches_truncated_cell_in_116fz() -> None:
    pair = _corpus()
    if pair is None:
        pytest.skip("нет локальных MD и TXT 116-ФЗ")
    issues = compare_table_numbers(pair[0], pair[1])
    assert any(
        "числа не сверены" in item.message and "менее 250" in item.message
        for item in issues
    )
    assert all(item.severity == "warning" for item in issues)
