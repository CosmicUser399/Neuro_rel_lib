"""Синтетический корпус SYN-D1…D5 и вопросы GQ-01…GQ-17."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import get_args

import pytest
import yaml
from pydantic import TypeAdapter
from pydantic import ValidationError

from neuro_reliability.models.base import Instant
from neuro_reliability.models.base import Sha256
from neuro_reliability.models.block_a import DocumentStatus
from neuro_reliability.models.block_a import DocumentType
from neuro_reliability.models.partial_date import PartialDate
from tests.contract.pdf_text import PDFS
from tests.contract.pdf_text import build_pdf
from tests.contract.pdf_text import extract_pages
from tests.contract.synthetic_schema import Manifest
from tests.contract.synthetic_schema import PageMap
from tests.contract.synthetic_schema import Question
from tests.contract.synthetic_schema import QuestionFile

_ROOT = Path(__file__).resolve().parents[2]
_SYN = _ROOT / "fixtures" / "synthetic"
_DATE_KEYS = {
    "adoption_date",
    "revision_date",
    "publication_date",
    "effective_date",
    "termination_date",
}
_IDS = [f"GQ-{number:02d}" for number in range(1, 18)]
_DIALOG = {"GQ-13", "GQ-15", "GQ-16", "GQ-17"}
_SUBS = {"GQ-01", "GQ-02", "GQ-05"}
_BANNED = (
    "промышленной безопасности",
    "116-ФЗ",
    "опасных производственных",
    "акрилонитрил",
    "Федеральным законом",
    "Государственной Думой",
)
_INSTANT = TypeAdapter(Instant)
_SHA = TypeAdapter(Sha256)


def _load(path: Path) -> object:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _manifests() -> list[tuple[Path, Manifest]]:
    paths = sorted(_SYN.glob("**/manifest.yaml"))
    found: list[tuple[Path, Manifest]] = []
    for path in paths:
        found.append((path, Manifest.model_validate(_load(path))))
    return found


def _text(relative: str) -> str:
    return (_ROOT / relative).read_text(encoding="utf-8")


def _questions() -> list[Question]:
    document = QuestionFile.model_validate(
        _load(_ROOT / "fixtures" / "golden" / "questions.yaml")
    )
    return document.questions


def test_manifests_match_schema_bytes_and_grants() -> None:
    rows = _manifests()
    assert [item.document_key for _, item in rows] == [
        "SYN-D1",
        "SYN-D1",
        "SYN-D2",
        "SYN-D3",
        "SYN-D4",
        "SYN-D5",
    ]
    by_key: dict[str, list[Manifest]] = {}
    for _path, item in rows:
        by_key.setdefault(item.document_key, []).append(item)
        _check_manifest(_path, item)
    v1 = next(
        item
        for item in by_key["SYN-D1"]
        if item.edition_key == "V1"
    )
    assert v1.predecessor_edition_key == "V0"
    assert any(
        item.edition_key == "V0" for item in by_key["SYN-D1"]
    )
    _check_d1_dates(v1)
    d2 = by_key["SYN-D2"][0]
    _check_d2_notes(d2)
    d4 = by_key["SYN-D4"][0]
    assert d4.access.send_to_provider is False
    assert d4.access.show_fragment is False
    assert d4.access.allow_indexing is False
    assert "мм/с" not in d4.access.basis
    year_only = PartialDate.model_validate(
        d4.dates["effective_date"]
    )
    dumped = json.loads(year_only.model_dump_json())
    assert dumped == {"year": 2032}
    d5 = by_key["SYN-D5"][0]
    assert d5.access.audience_keys == ["user-b"]
    assert d5.dates == {}
    visible = {
        "user-a": _visible(rows, "user-a"),
        "user-b": _visible(rows, "user-b"),
    }
    assert "SYN-D5" not in visible["user-a"]
    assert "SYN-D5" in visible["user-b"]
    assert "SYN-D4" in visible["user-a"]
    assert "SYN-D4" in visible["user-b"]


def test_syn_d1_page_map_is_partial() -> None:
    path = _SYN / "syn-d1" / "v1" / "page-map.yaml"
    page_map = PageMap.model_validate(_load(path))
    pdf = extract_pages(
        (_SYN / "syn-d1" / "v1" / "original.pdf").read_bytes()
    )
    source = _text("fixtures/synthetic/syn-d1/v1/source.md")
    for item in page_map.confirmed:
        assert item.quote in source
        assert item.quote in pdf[item.page_index]
    joined = "\n".join(pdf)
    for item in page_map.unmapped:
        assert item.quote in source
        assert item.quote not in joined
    assert len(page_map.unmapped) >= 1


def test_syn_d2_page_labels_shift_and_export_shape() -> None:
    aligned = extract_pages(
        (_SYN / "syn-d2" / "original.pdf").read_bytes()
    )
    shifted = extract_pages(
        (_SYN / "syn-d2" / "original-shifted.pdf").read_bytes()
    )
    assert len(aligned) == 6
    assert len(shifted) == 6
    for index, page in enumerate(aligned):
        number = index + 1
        assert f"Страница {number}" in page
        assert f"Страница {number + 1}" not in page
    for index, page in enumerate(shifted):
        assert f"Страница {index + 1}" not in page
        assert f"Страница {index + 2}" in page
    md = _text("fixtures/synthetic/syn-d2/source.md")
    txt = _text("fixtures/synthetic/syn-d2/source.txt")
    for number in range(1, 7):
        assert len(
            re.findall(rf"Страница {number}(?!\d)", md)
        ) == 1
        assert len(
            re.findall(rf"(?m)^Страница {number}$", txt)
        ) == 1
    assert txt.count("ических документов") == 6
    assert "но менее 250</td>" in md
    assert "но менее 2500 | 50" in txt
    assert "но менее 2500 | 50" not in md
    assert "но менее 250</td>" not in txt
    assert "стендовая\u00a0установка" in md
    assert "стендовая\u00a0установка" in txt
    assert "Принят\\\n" in md
    assert "1\\. К категории стендовых установок" in md
    assert "СТАТЬЯ 16_1. МАРКЕР**\nСРОЧНОСТИ\n" in md
    assert "# **ГЛАВА I**\n\n# **ОБЩИЕ ПОЛОЖЕНИЯ**" in md
    assert re.search(r"(?m)^# \*\*ГЛАВА I\*\*$", md)
    assert re.search(r"(?m)^# СТАТЬЯ 14\. ПАСПОРТ СТЕНДА$", md)
    assert re.search(
        r"(?m)^## \*\*СТАТЬЯ 1\. ОСНОВНЫЕ ПОНЯТИЯ\*\*$",
        md,
    )
    for token in (
        "СТАТЬЯ 14.",
        "СТАТЬЯ 14_1.",
        "СТАТЬЯ 16.",
        "СТАТЬЯ 16_1.",
        "СТАТЬЯ 16_2.",
        "СТАТЬЯ 15.",
        "СТАТЬЯ 1.",
        "Приложение 2",
        "а) датчик",
        "1) первый цикл",
        "СИНТ-ОТСУТ-99",
        "Информация об изменяющих документах",
        "Комментарий к статье 1",
        "Документ сохранен с портала",
    ):
        assert token in md
    article_15 = md.split("СТАТЬЯ 15. ХРАНЕНИЕ ЖУРНАЛА", 1)[1]
    article_15 = article_15.split("СТАТЬЯ 16.", 1)[0]
    assert "Журнал Ж-16 хранится" in article_15
    assert re.search(r"(?m)^\d+\.", article_15) is None
    dual = md.index("N СИНТ-ИЗМ-05")
    previous = md.index("предыдущую редакцию", dual)
    between = md[dual:previous]
    assert "Документ сохранен с портала" in between
    assert "Страница 5" in between
    left = md.index("а) датчик давления контура К-7;")
    right = md.index("б) клапан сброса контура К-7;")
    marker = 'Текст/Редакция документа подготовлены АО "Кодекс"'
    assert marker in md[left:right]
    assert "Приложение 1" in md
    assert ") Приложение 1\n" in md


def test_questions_cover_gq_and_verbatim_quotes() -> None:
    questions = _questions()
    assert [item.id for item in questions] == _IDS
    corpus = _corpus_text()
    by_id = {item.id: item for item in questions}
    for item in questions:
        _check_question(item, corpus)
    assert (
        by_id["GQ-13"].preceding_pairs is not None
        and by_id["GQ-13"].preceding_pairs[0].question
        == by_id["GQ-04"].question
    )
    follow = by_id["GQ-13"]
    assert follow.condenser_comparison is not None
    for token in follow.condenser_comparison.without_condenser_misses:
        assert token not in follow.question
    for token in follow.condensed_question_must_contain or []:
        assert token not in follow.question
    repeat = by_id["GQ-15"]
    assert repeat.preceding_pairs is not None
    assert repeat.recent_pairs_limit == 2
    assert len(repeat.preceding_pairs) == 3
    first = repeat.preceding_pairs[0].answer_message_id
    assert repeat.answered_in_history == first
    recent = repeat.preceding_pairs[-repeat.recent_pairs_limit :]
    assert first not in {pair.answer_message_id for pair in recent}
    d2 = _text("fixtures/synthetic/syn-d2/source.md")
    d2_txt = _text("fixtures/synthetic/syn-d2/source.txt")
    assert "800 т" not in d2
    assert "800 т" not in d2_txt
    topic = by_id["GQ-17"]
    prior = "\n".join(
        pair.question + "\n" + pair.answer
        for pair in topic.preceding_pairs or []
    )
    d3 = _text("fixtures/synthetic/syn-d3/source.md")
    for token in topic.condensed_question_must_not_contain or []:
        assert token in prior
        assert token not in d3
        assert token not in "".join(
            topic.condensed_question_must_contain or []
        )
    for phrase in _BANNED:
        assert phrase not in corpus


def test_committed_pdfs_match_builder() -> None:
    for relative, pages in PDFS.items():
        data = (_ROOT / relative).read_bytes()
        assert data == build_pdf(pages)
        assert extract_pages(data) == [
            "\n".join(lines) for lines in pages
        ]


def test_question_file_rejects_unknown_key() -> None:
    payload = _load(_ROOT / "fixtures" / "golden" / "questions.yaml")
    assert isinstance(payload, dict)
    payload["extra"] = True
    with pytest.raises(ValidationError):
        QuestionFile.model_validate(payload)


def _check_manifest(path: Path, item: Manifest) -> None:
    assert item.document_type in get_args(DocumentType)
    assert item.registry_identifier == item.document_key
    config = _ROOT / item.extraction.configuration_file
    raw_config = config.read_bytes()
    assert hashlib.sha256(raw_config).hexdigest() == (
        item.extraction.configuration_sha256
    )
    _SHA.validate_python(item.extraction.configuration_sha256)
    locators = {locator.locator_id: locator for locator in item.locators}
    assert len(locators) == len(item.locators)
    for locator in item.locators:
        _quote_in_artifact(path, locator)
    _check_passport(item, locators)
    assert set(item.dates) == set(item.date_evidence)
    assert set(item.dates) <= _DATE_KEYS
    for name, value in item.dates.items():
        date = PartialDate.model_validate(value)
        assert date.year != 2026
        _quote_in_artifact(path, locators[item.date_evidence[name]])
    for locator_id in item.edition_evidence:
        quote = _quote_in_artifact(path, locators[locator_id])
        if locator_id.endswith("edition"):
            assert item.edition_label in quote
    for note in item.change_notes:
        _quote_in_artifact(path, locators[note.locator])
        for operation in note.operations:
            for key in (
                operation.effective_locator,
                operation.applicability_locator,
            ):
                if key is not None:
                    _quote_in_artifact(path, locators[key])
    for assertion in item.status_assertions:
        assert assertion.status in get_args(DocumentStatus)
        PartialDate.model_validate(assertion.as_of_date)
        _INSTANT.validate_python(assertion.observed_at)
        _quote_in_artifact(path, locators[assertion.locator])
    primaries = [
        artifact
        for artifact in item.artifacts
        if artifact.derivation_role == "primary"
    ]
    assert len(primaries) == 1
    originals = [
        artifact
        for artifact in item.artifacts
        if artifact.kind == "original"
    ]
    assert len(originals) == 1
    seen_paths = {artifact.path for artifact in item.artifacts}
    for artifact in item.artifacts:
        _check_artifact(path, artifact)
    for fixture in item.negative_fixtures:
        assert fixture.path not in seen_paths
        _check_hash(
            path.parent / fixture.path,
            fixture.sha256,
            fixture.byte_size,
        )
    _INSTANT.validate_python(item.access.reviewed_at)
    assert item.access.status == "confirmed"
    assert item.original_designation in _primary_text(path, item)
    if item.page_map is not None:
        assert (path.parent / item.page_map).is_file()


def _check_passport(
    item: Manifest,
    locators: dict,
) -> None:
    texts = [
        *item.passport.titles,
        *item.passport.abstracts,
        *item.passport.scope,
    ]
    for entry in texts:
        assert locators[entry.locator].quote == entry.text
    for code in item.passport.classification_codes:
        assert code.code in locators[code.locator].quote


def _check_d1_dates(item: Manifest) -> None:
    note = item.change_notes[0]
    general = PartialDate.model_validate(note.general_effective_date)
    operation = note.operations[0]
    started = PartialDate.model_validate(operation.effective_date)
    applies = PartialDate.model_validate(operation.applicability_date)
    stamps = (
        general.model_dump(),
        started.model_dump(),
        applies.model_dump(),
    )
    assert len(set(map(str, stamps))) == 3
    assert item.dates["effective_date"] == {
        "year": 2032,
        "month": 3,
        "day": 1,
    }
    assert operation.order_index == 2


def _check_d2_notes(item: Manifest) -> None:
    assert "effective_date" not in item.dates
    dual, undated, delayed = item.change_notes
    first, second = dual.operations
    assert first.effective_date != second.effective_date
    assert "effective_date" not in undated.operations[0].model_dump(
        exclude_none=True
    )
    assert delayed.applicability_date == {
        "year": 2032,
        "month": 7,
        "day": 1,
    }
    assert dual.general_effective_date is None


def _check_artifact(directory: Path, artifact: object) -> None:
    from tests.contract.synthetic_schema import Artifact

    assert isinstance(artifact, Artifact)
    if ".." in artifact.path or artifact.path.startswith("/"):
        raise AssertionError(artifact.path)
    if artifact.kind == "original":
        assert artifact.derivation_role is None
        assert artifact.encoding is None
    else:
        assert artifact.derivation_role is not None
        assert artifact.encoding == "utf-8"
    _INSTANT.validate_python(artifact.registered_at)
    _check_hash(
        directory.parent / artifact.path,
        artifact.sha256,
        artifact.byte_size,
    )
    if artifact.format in {"md", "txt"}:
        data = (directory.parent / artifact.path).read_bytes()
        assert not data.startswith(b"\xef\xbb\xbf")
        data.decode("utf-8")


def _check_hash(path: Path, digest: str, size: int) -> None:
    data = path.read_bytes()
    _SHA.validate_python(digest)
    assert hashlib.sha256(data).hexdigest() == digest
    assert len(data) == size


def _quote_in_artifact(directory: Path, locator: object) -> str:
    from tests.contract.synthetic_schema import Locator

    assert isinstance(locator, Locator)
    path = directory.parent / locator.artifact
    if locator.selector.kind == "text":
        text = path.read_text(encoding="utf-8")
        assert text.count(locator.quote) == 1
        return locator.quote
    pages = extract_pages(path.read_bytes())
    page_index = locator.selector.page_index
    assert page_index is not None
    assert locator.quote in pages[page_index]
    return locator.quote


def _primary_text(directory: Path, item: Manifest) -> str:
    primary = next(
        artifact
        for artifact in item.artifacts
        if artifact.derivation_role == "primary"
    )
    return (directory.parent / primary.path).read_text(encoding="utf-8")


def _visible(
    rows: list[tuple[Path, Manifest]],
    user: str,
) -> set[str]:
    return {
        item.document_key
        for _, item in rows
        if user in item.access.audience_keys
    }


def _corpus_text() -> str:
    parts: list[str] = []
    for path in _SYN.rglob("*"):
        if path.suffix in {".md", ".txt"}:
            parts.append(path.read_text(encoding="utf-8"))
    return "\n".join(parts)


def _check_question(item: Question, corpus: str) -> None:
    if item.id in _DIALOG:
        assert item.preceding_pairs
        assert item.expected_context_card is not None
    if item.id in _SUBS:
        assert item.expected_subqueries
    for provision in item.expected_provisions:
        source = _text(provision.source)
        assert provision.quote in source
        assert provision.edition_label in source
    for unused in item.must_not_use or []:
        assert unused.quote in _text(unused.source)
        assert unused.quote not in {
            provision.quote for provision in item.expected_provisions
        }
    for gap in item.expected_gaps:
        if gap.topic is not None:
            assert gap.topic not in corpus
        if gap.reason == "outside_selection" and gap.quote is not None:
            assert gap.source is not None
            assert gap.quote in _text(gap.source)
            for selected in item.selection:
                assert selected.designation != gap.designation
    if item.expected_dates is not None:
        roles = [date.role for date in item.expected_dates]
        assert len(roles) == len(set(roles))
        blob = "\n".join(
            provision.quote for provision in item.expected_provisions
        )
        for date in item.expected_dates:
            PartialDate.model_validate(
                {
                    "year": date.year,
                    "month": date.month,
                    "day": date.day,
                }
            )
            assert date.quote in blob
        assert item.inactive_roles == ["applicability_date"]
