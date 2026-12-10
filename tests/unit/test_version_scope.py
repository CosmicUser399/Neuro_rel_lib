"""VersionScope не выбирает последнюю загруженную редакцию."""

from __future__ import annotations

from neuro_reliability.models.block_a import StatusAssertion
from neuro_reliability.models.partial_date import PartialDate
from neuro_reliability.query.versions import EditionFact
from neuro_reliability.query.versions import resolve_version_scope
from neuro_reliability.query.versions import version_ids

_V1_EFFECTIVE = PartialDate.model_validate(
    {"year": 2032, "month": 3, "day": 1}
)
_V0_EFFECTIVE = PartialDate.model_validate(
    {"year": 2032, "month": 1, "day": 1}
)


def test_explicit_edition_drops_other_version() -> None:
    question = (
        "Какой порог виброскорости задаёт пункт 5.4.2 "
        "ГОСТ Р СИНТ-01 в редакции V1?"
    )
    forward = resolve_version_scope(question, [_v0(), _v1()])
    backward = resolve_version_scope(question, [_v1(), _v0()])
    assert version_ids(forward) == version_ids(backward) == frozenset({"V1"})
    assert forward.groups[0].basis == "explicit_edition"


def test_unnamed_editions_stay_together() -> None:
    question = "Какой ресурс подшипника качения задаёт ГОСТ Р СИНТ-01?"
    forward = version_ids(resolve_version_scope(question, [_v0(), _v1()]))
    backward = version_ids(resolve_version_scope(question, [_v1(), _v0()]))
    assert forward == backward == frozenset({"V0", "V1"})
    assert "редакция не названа" in resolve_version_scope(
        question, [_v1(), _v0()]
    ).warnings


def test_date_selects_matching_edition() -> None:
    question = (
        "Какие даты вступления задаёт изменение № 1 "
        "ГОСТ Р СИНТ-01 на май 2032 года?"
    )
    scope = resolve_version_scope(question, [_v1()])
    assert version_ids(scope) == frozenset({"V1"})
    assert scope.groups[0].basis == "explicit_date"


def test_date_with_two_open_editions_does_not_pick_latest() -> None:
    question = "Какие требования действуют на май 2032 года?"
    scope = resolve_version_scope(question, [_v0(), _v1()])
    assert version_ids(scope) == frozenset({"V0", "V1"})
    assert any(group.basis == "ambiguous" for group in scope.groups)
    assert scope.warnings


def test_status_conflict_keeps_named_edition_with_warning() -> None:
    question = (
        "Какой статус у редакции V1 ГОСТ Р СИНТ-01 "
        "в юрисдикции SYNTH-J1 на 1 июня 2032 года?"
    )
    conflicted = _v1()
    conflicted = EditionFact(
        document_id="D1",
        version_id="V1",
        designation="ГОСТ Р СИНТ-01",
        edition_label="редакция V1",
        edition_key="V1",
        effective_date=_V1_EFFECTIVE,
        status_assertions=(_in_force(), _suspended()),
    )
    scope = resolve_version_scope(question, [_v0(), conflicted])
    assert version_ids(scope) == frozenset({"V1"})
    assert any("статус" in item for item in scope.warnings)


def _v0() -> EditionFact:
    return EditionFact(
        document_id="D1",
        version_id="V0",
        designation="ГОСТ Р СИНТ-01",
        edition_label="редакция V0",
        edition_key="V0",
        effective_date=_V0_EFFECTIVE,
    )


def _v1() -> EditionFact:
    return EditionFact(
        document_id="D1",
        version_id="V1",
        designation="ГОСТ Р СИНТ-01",
        edition_label="редакция V1",
        edition_key="V1",
        effective_date=_V1_EFFECTIVE,
    )


def _in_force() -> StatusAssertion:
    return _status("in_force")


def _suspended() -> StatusAssertion:
    return _status("suspended")


def _status(name: str) -> StatusAssertion:
    return StatusAssertion.model_validate(
        {
            "status": name,
            "jurisdiction": "SYNTH-J1",
            "as_of_date": {"year": 2032, "month": 6, "day": 1},
            "observed_at": "2026-12-08T09:00:00Z",
            "source_locations": ["L1"],
        }
    )
