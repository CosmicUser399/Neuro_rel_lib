"""Форма блока A: A01, A03, A04, A08, A11, A18, A20."""

from __future__ import annotations

import json
import uuid

import pytest
from pydantic import ValidationError

from neuro_reliability.models import ClassificationCode
from neuro_reliability.models import Document
from neuro_reliability.models import DocumentMetadata
from neuro_reliability.models import DocumentVersion
from neuro_reliability.models import ExtractionRun
from neuro_reliability.models import FieldEvidence
from neuro_reliability.models import HtmlSelector
from neuro_reliability.models import ImageSelector
from neuro_reliability.models import LocalizedText
from neuro_reliability.models import Organization
from neuro_reliability.models import OrganizationRole
from neuro_reliability.models import ParsingRun
from neuro_reliability.models import PartialDate
from neuro_reliability.models import PdfSelector
from neuro_reliability.models import SourceArtifact
from neuro_reliability.models import SourceLocation
from neuro_reliability.models import StatusAssertion
from neuro_reliability.models import TextSelector
from neuro_reliability.models import UndmModel
from neuro_reliability.models import VersionArtifact
from neuro_reliability.models import WholeSelector
from neuro_reliability.models import XlsxSelector
from neuro_reliability.models import ensure_selector_compatible
from neuro_reliability.models import new_id
from neuro_reliability.models import parse_selector
from neuro_reliability.models import verbatim_text

_SHA = (
    "ba7816bf8f01cfea414140de5dae2223"
    "b00361a396177a9cb410ff61f20015ad"
)
_CREATED = "2026-12-08T09:00:00Z"
_UPDATED = "2026-12-08T09:30:00Z"
_LOADED = "2035-01-01T00:00:00Z"
_SAMPLE = "1а.\u00a0Текст"
_MARKED = "1а.\u00a0Текст <u>ссылка</u> \\"


def _evidence(path: str) -> dict[str, object]:
    return {
        "path": path,
        "source_locations": ["L1"],
        "method": "verbatim",
    }


def _document() -> dict[str, object]:
    return {
        "document_id": "D1",
        "document_type": "GOST_R",
        "original_designation": "ГОСТ Р СИНТ-01",
        "identity_authority": "synthetic.registry",
        "registry_identifier": "reg-01",
        "created_at": _CREATED,
        "updated_at": _UPDATED,
        "provenance": [_evidence("/document_type")],
    }


def _version() -> dict[str, object]:
    return {
        "version_id": "V1",
        "document_id": "D1",
        "edition_label": "Редакция 2",
        "edition_key": "rev-2",
        "edition_evidence": ["L1"],
        "predecessor_version_id": "V0",
        "creation_date": {"year": 2031},
        "revision_date": {"year": 2032},
        "adoption_date": {"year": 2032, "month": 4},
        "publication_date": {"year": 2032, "month": 5},
        "effective_date": {"year": 2032, "month": 6},
        "termination_date": {"year": 2035},
        "status_assertions": [
            {
                "status": "in_force",
                "jurisdiction": "SYNTH-J1",
                "as_of_date": {"year": 2032, "month": 6},
                "observed_at": "2026-12-08T09:15:00Z",
                "source_locations": ["L2"],
            }
        ],
        "provenance": [
            {
                "path": "/publication_date",
                "source_locations": ["L1"],
                "method": "normalized",
                "parsing_run_id": "P1",
            }
        ],
    }


def _metadata() -> dict[str, object]:
    return {
        "version_id": "V1",
        "titles": [
            {"language": "ru", "text": "Синтетический стандарт"}
        ],
        "abstracts": [
            {"language": "ru", "text": "Пример области документа"}
        ],
        "scope": [{"language": "ru", "text": "Испытания образцов"}],
        "classification_codes": [
            {
                "classification_system": "OKSTU",
                "code": "0027",
                "description": [
                    {
                        "language": "ru",
                        "text": "Синтетическая группа",
                    }
                ],
                "source_locations": ["L1"],
            }
        ],
        "organizations": [
            {"organization_id": "O1", "role": "issuer"}
        ],
        "publication_reference": "Синтетический бюллетень № 2",
        "provenance": [_evidence("/titles/0")],
    }


def _original() -> dict[str, object]:
    return {
        "artifact_id": "A1",
        "kind": "original",
        "format": "pdf",
        "media_type": "application/pdf",
        "storage_key": "blobs/a1.pdf",
        "source_uri": "https://example.invalid/a1.pdf",
        "sha256": _SHA,
        "byte_size": 3,
        "registered_at": _CREATED,
    }


def _markdown() -> dict[str, object]:
    return {
        "artifact_id": "A2",
        "kind": "extraction_output",
        "derivation_role": "primary",
        "format": "md",
        "media_type": "text/markdown",
        "storage_key": "blobs/a2.md",
        "sha256": _SHA,
        "byte_size": 20,
        "encoding": "utf-8",
        "registered_at": "2026-12-08T09:01:00Z",
        "extraction_run_id": "E1",
    }


def _organization() -> dict[str, object]:
    return {
        "organization_id": "O1",
        "names": [
            {"language": "ru", "text": "Испытательный союз"}
        ],
        "registry_namespace": "synthetic.org",
        "registry_identifier": "ORG-01",
        "provenance": [_evidence("/names/0")],
    }


_EXAMPLES: list[tuple[str, type[UndmModel], dict[str, object]]] = [
    ("document", Document, _document()),
    ("version", DocumentVersion, _version()),
    ("metadata", DocumentMetadata, _metadata()),
    ("original", SourceArtifact, _original()),
    ("markdown", SourceArtifact, _markdown()),
    (
        "location",
        SourceLocation,
        {
            "location_id": "L1",
            "artifact_id": "A1",
            "selector": {"kind": "pdf", "page_index": 0},
            "upstream_location_ids": ["L0"],
        },
    ),
    ("year", PartialDate, {"year": 2032}),
    (
        "year-month",
        PartialDate,
        {"year": 2032, "month": 4},
    ),
    (
        "full-date",
        PartialDate,
        {"year": 2032, "month": 4, "day": 30},
    ),
    (
        "localized",
        LocalizedText,
        {"language": "ru", "text": "Синтетический стандарт"},
    ),
    (
        "code",
        ClassificationCode,
        {
            "classification_system": "OKSTU",
            "code": "0027",
            "source_locations": ["L1"],
        },
    ),
    ("organization", Organization, _organization()),
    (
        "role",
        OrganizationRole,
        {"organization_id": "O1", "role": "issuer"},
    ),
    (
        "status",
        StatusAssertion,
        {
            "status": "in_force",
            "jurisdiction": "SYNTH-J1",
            "as_of_date": {"year": 2032, "month": 6},
            "observed_at": "2026-12-08T09:15:00Z",
            "source_locations": ["L2"],
        },
    ),
    (
        "evidence",
        FieldEvidence,
        {
            "path": "/publication_date",
            "source_locations": ["L1"],
            "method": "normalized",
            "parsing_run_id": "P1",
        },
    ),
    (
        "version-artifact",
        VersionArtifact,
        {
            "version_id": "V1",
            "artifact_id": "A1",
            "language": "ru",
            "role": "official_text",
            "association_evidence": ["L1"],
        },
    ),
    (
        "extraction",
        ExtractionRun,
        {
            "extraction_run_id": "E1",
            "input_artifact_id": "A1",
            "extractor": "LlamaParse",
            "extractor_version": "synthetic-build",
            "configuration_sha256": _SHA,
            "completed_at": "2026-12-08T09:01:00Z",
        },
    ),
    (
        "parsing",
        ParsingRun,
        {
            "parsing_run_id": "P1",
            "version_id": "V1",
            "input_artifact_ids": ["A2"],
            "parser_version": "synthetic-build",
            "profile_id": "GOST",
            "profile_version": "1",
            "profile_sha256": _SHA,
            "completed_at": "2026-12-08T09:02:00Z",
        },
    ),
    ("whole", WholeSelector, {"kind": "whole"}),
    (
        "text",
        TextSelector,
        {"kind": "text", "start": 0, "end": 12},
    ),
    (
        "pdf",
        PdfSelector,
        {
            "kind": "pdf",
            "page_index": 0,
            "printed_label": "iv",
            "box": [10, 20, 100, 60],
        },
    ),
    (
        "html",
        HtmlSelector,
        {
            "kind": "html",
            "node_path": [1, 0],
            "html_parser_id": "synthetic-parser@1/document",
            "start": 0,
            "end": 12,
        },
    ),
    (
        "xlsx",
        XlsxSelector,
        {
            "kind": "xlsx",
            "sheet_index": 0,
            "sheet_name": "Данные",
            "row_start": 0,
            "row_end": 2,
            "col_start": 1,
            "col_end": 3,
        },
    ),
    ("image", ImageSelector, {"kind": "image"}),
]


@pytest.mark.parametrize(
    ("model", "payload"),
    [(item[1], item[2]) for item in _EXAMPLES],
    ids=[item[0] for item in _EXAMPLES],
)
def test_dictionary_examples_round_trip(
    model: type[UndmModel],
    payload: dict[str, object],
) -> None:
    value = model.model_validate(payload)
    restored = model.model_validate(value.model_dump())
    assert restored == value


def test_new_id_is_uuid() -> None:
    first = new_id()
    second = new_id()
    uuid.UUID(first)
    assert first != second
    document = Document.model_validate(
        {
            "document_id": first,
            "document_type": "UNKNOWN",
            "created_at": _CREATED,
            "updated_at": _CREATED,
        }
    )
    assert document.document_id == first


def test_a01_omitted_list_becomes_empty() -> None:
    omitted = DocumentMetadata.model_validate({"version_id": "V1"})
    empty = DocumentMetadata.model_validate(
        {"version_id": "V1", "titles": []}
    )
    assert omitted.titles == []
    assert omitted.abstracts == []
    assert omitted.scope == []
    assert omitted.classification_codes == []
    assert omitted.organizations == []
    assert omitted.provenance == []
    assert omitted == empty


def test_a01_null_titles_rejected() -> None:
    with pytest.raises(ValidationError, match="явный null"):
        DocumentMetadata.model_validate(
            {"version_id": "V1", "titles": None}
        )


def test_a01_json_null_rejected() -> None:
    with pytest.raises(ValidationError, match="явный null"):
        DocumentMetadata.model_validate_json(
            '{"version_id": "V1", "titles": null}'
        )


def test_a01_unknown_field_rejected() -> None:
    with pytest.raises(ValidationError):
        DocumentMetadata.model_validate(
            {"version_id": "V1", "titles_extra": []}
        )


def test_a01_unknown_nested_field_rejected() -> None:
    with pytest.raises(ValidationError):
        PartialDate.model_validate({"year": 2032, "hour": 1})


def test_a01_registry_identifier_needs_authority() -> None:
    payload = _document()
    del payload["identity_authority"]
    with pytest.raises(ValidationError, match="identity_authority"):
        Document.model_validate(payload)


def test_a01_edition_evidence_required() -> None:
    with pytest.raises(ValidationError):
        DocumentVersion.model_validate(
            {"version_id": "V1", "document_id": "D1"}
        )


def test_a01_edition_key_needs_evidence() -> None:
    with pytest.raises(ValidationError, match="edition_evidence"):
        DocumentVersion.model_validate(
            {
                "version_id": "V1",
                "document_id": "D1",
                "edition_key": "rev-2",
                "edition_evidence": [],
            }
        )


def test_a01_version_without_key_allows_empty_evidence() -> None:
    version = DocumentVersion.model_validate(
        {
            "version_id": "V1",
            "document_id": "D1",
            "edition_evidence": [],
        }
    )
    assert version.edition_key is None
    assert version.publication_date is None


def test_a01_storage_key_stays_inside_root() -> None:
    payload = _original()
    payload["storage_key"] = "../a.pdf"
    with pytest.raises(ValidationError, match="storage_key"):
        SourceArtifact.model_validate(payload)


def test_a01_sha256_is_lowercase_hex() -> None:
    payload = _original()
    payload["sha256"] = _SHA.upper()
    with pytest.raises(ValidationError):
        SourceArtifact.model_validate(payload)


def test_a01_organization_registry_is_a_pair() -> None:
    payload = _organization()
    del payload["registry_identifier"]
    with pytest.raises(ValidationError, match="registry_"):
        Organization.model_validate(payload)


def test_a01_selector_rejects_foreign_field() -> None:
    with pytest.raises(ValidationError):
        parse_selector({"kind": "whole", "page_index": 0})


def test_a03_publication_independent_of_load_time() -> None:
    document = Document.model_validate(
        {
            "document_id": "D1",
            "document_type": "FZ",
            "created_at": _LOADED,
            "updated_at": _LOADED,
        }
    )
    version = DocumentVersion.model_validate(
        {
            "version_id": "V1",
            "document_id": document.document_id,
            "edition_evidence": [],
            "publication_date": {"year": 2032},
        }
    )
    assert document.created_at == _LOADED
    assert version.publication_date == PartialDate(year=2032)
    dumped = json.loads(version.model_dump_json())
    assert dumped["publication_date"] == {"year": 2032}
    assert "created_at" not in dumped


def test_a03_missing_publication_is_not_filled() -> None:
    version = DocumentVersion.model_validate(
        {
            "version_id": "V1",
            "document_id": "D1",
            "edition_evidence": [],
        }
    )
    assert version.publication_date is None
    dumped = version.model_dump()
    assert "publication_date" not in dumped
    assert "created_at" not in dumped


def test_a03_updated_at_not_before_created_at() -> None:
    with pytest.raises(ValidationError, match="updated_at"):
        Document.model_validate(
            {
                "document_id": "D1",
                "document_type": "FZ",
                "created_at": _UPDATED,
                "updated_at": _CREATED,
            }
        )
    document = Document.model_validate(
        {
            "document_id": "D1",
            "document_type": "UNKNOWN",
            "created_at": _CREATED,
            "updated_at": _CREATED,
        }
    )
    assert document.updated_at == document.created_at


def test_a03_instant_requires_utc_z() -> None:
    with pytest.raises(ValidationError, match="Instant"):
        Document.model_validate(
            {
                "document_id": "D1",
                "document_type": "FZ",
                "created_at": "2035-01-01T00:00:00+00:00",
                "updated_at": _LOADED,
            }
        )


@pytest.mark.parametrize(
    "payload",
    [
        {"year": 2032, "month": 2, "day": 29},
        {"year": 2000, "month": 2, "day": 29},
        {"year": 2032, "month": 4},
        {"year": 2032},
    ],
)
def test_a04_accepts_stated_precision(
    payload: dict[str, int],
) -> None:
    date = PartialDate.model_validate(payload)
    assert date.year == payload["year"]
    assert date.month == payload.get("month")
    assert date.day == payload.get("day")


@pytest.mark.parametrize(
    "payload",
    [
        {"year": 2031, "month": 2, "day": 29},
        {"year": 1900, "month": 2, "day": 29},
        {"year": 2032, "day": 1},
        {"year": 0},
        {"year": 10000},
        {"year": 2032, "month": 13},
        {"year": 2032, "month": 4, "day": 31},
    ],
)
def test_a04_rejects_impossible_dates(
    payload: dict[str, int],
) -> None:
    with pytest.raises(ValidationError):
        PartialDate.model_validate(payload)


def test_a04_year_round_trip_omits_month() -> None:
    date = PartialDate.model_validate({"year": 2032})
    payload = json.loads(date.model_dump_json())
    assert payload == {"year": 2032}
    assert "month" not in payload
    assert "day" not in payload
    restored = PartialDate.model_validate(payload)
    assert restored.month is None
    assert restored.day is None


def test_a04_nested_year_round_trip_omits_month() -> None:
    version = DocumentVersion.model_validate(
        {
            "version_id": "V1",
            "document_id": "D1",
            "edition_evidence": [],
            "publication_date": {"year": 2032},
        }
    )
    payload = json.loads(version.model_dump_json())
    assert payload["publication_date"] == {"year": 2032}


def test_a04_explicit_null_month_rejected() -> None:
    with pytest.raises(ValidationError, match="явный null"):
        PartialDate.model_validate({"year": 2032, "month": None})


def test_a08_title_language_case_is_duplicate() -> None:
    with pytest.raises(ValidationError, match="дубликат"):
        DocumentMetadata.model_validate(
            {
                "version_id": "V1",
                "titles": [
                    {"language": "ru", "text": "Первый"},
                    {"language": "RU", "text": "Второй"},
                ],
            }
        )


def test_a08_distinct_languages_keep_case() -> None:
    meta = DocumentMetadata.model_validate(
        {
            "version_id": "V1",
            "titles": [
                {"language": "RU", "text": "Стандарт"},
                {"language": "en", "text": "Standard"},
            ],
        }
    )
    assert [item.language for item in meta.titles] == ["RU", "en"]


def test_a08_translation_role_is_separate_from_language() -> None:
    official = VersionArtifact.model_validate(
        {
            "version_id": "V1",
            "artifact_id": "A1",
            "language": "ru",
            "role": "official_text",
            "association_evidence": ["L1"],
        }
    )
    translation = VersionArtifact.model_validate(
        {
            "version_id": "V1",
            "artifact_id": "A1",
            "language": "en",
            "role": "translation",
            "association_evidence": ["L2"],
        }
    )
    assert official.role == "official_text"
    assert translation.language == "en"
    assert translation.role == "translation"
    with pytest.raises(ValidationError):
        VersionArtifact.model_validate(
            {
                "version_id": "V1",
                "artifact_id": "A1",
                "language": "ru/en",
                "role": "translation",
                "association_evidence": ["L2"],
            }
        )


@pytest.mark.parametrize(
    ("payload", "artifact_format"),
    [
        ({"kind": "text", "start": 0, "end": 4}, "md"),
        ({"kind": "text", "start": 0, "end": 4}, "txt"),
        ({"kind": "whole"}, "pdf"),
        ({"kind": "whole"}, "other"),
        ({"kind": "pdf", "page_index": 0}, "pdf"),
        (
            {
                "kind": "html",
                "node_path": [],
                "html_parser_id": "parser@1",
            },
            "html",
        ),
        (
            {
                "kind": "xlsx",
                "sheet_index": 0,
                "sheet_name": "Данные",
                "row_start": 0,
                "row_end": 2,
                "col_start": 1,
                "col_end": 3,
            },
            "xlsx",
        ),
        ({"kind": "image"}, "image"),
    ],
)
def test_a11_compatible_selector(
    payload: dict[str, object],
    artifact_format: str,
) -> None:
    selector = parse_selector(payload)
    ensure_selector_compatible(selector, artifact_format)


@pytest.mark.parametrize(
    ("payload", "artifact_format"),
    [
        ({"kind": "text", "start": 0, "end": 4}, "pdf"),
        ({"kind": "pdf", "page_index": 0}, "md"),
        ({"kind": "html", "node_path": [], "html_parser_id": "p"}, "txt"),
        ({"kind": "xlsx", "sheet_index": 0, "sheet_name": "А",
          "row_start": 0, "row_end": 1, "col_start": 0,
          "col_end": 1}, "pdf"),
        ({"kind": "image"}, "pdf"),
        ({"kind": "text", "start": 0, "end": 1}, "other"),
        ({"kind": "pdf", "page_index": 0}, "other"),
    ],
)
def test_a11_incompatible_selector(
    payload: dict[str, object],
    artifact_format: str,
) -> None:
    selector = parse_selector(payload)
    with pytest.raises(ValueError, match="несовместим"):
        ensure_selector_compatible(selector, artifact_format)


def test_a11_original_without_extraction_run() -> None:
    artifact = SourceArtifact.model_validate(_original())
    assert artifact.extraction_run_id is None
    assert artifact.encoding is None
    assert artifact.derivation_role is None
    dumped = artifact.model_dump()
    assert "extraction_run_id" not in dumped
    assert "encoding" not in dumped
    assert "derivation_role" not in dumped


def test_a11_output_requires_run_role_and_encoding() -> None:
    missing_run = _markdown()
    del missing_run["extraction_run_id"]
    with pytest.raises(ValidationError, match="extraction_run_id"):
        SourceArtifact.model_validate(missing_run)
    missing_encoding = _markdown()
    del missing_encoding["encoding"]
    with pytest.raises(ValidationError, match="кодировка"):
        SourceArtifact.model_validate(missing_encoding)


@pytest.mark.parametrize(
    "encoding",
    ["utf-8", "utf-8-sig", "windows-1251"],
)
def test_a11_declared_text_encodings(encoding: str) -> None:
    payload = _markdown()
    payload["encoding"] = encoding
    artifact = SourceArtifact.model_validate(payload)
    assert artifact.encoding == encoding


def test_a11_pdf_rejects_encoding_and_mime_parameters() -> None:
    encoded = _original()
    encoded["encoding"] = "utf-8"
    with pytest.raises(ValidationError, match="кодировка"):
        SourceArtifact.model_validate(encoded)
    mime = _original()
    mime["media_type"] = "application/pdf; charset=binary"
    with pytest.raises(ValidationError, match="MIME"):
        SourceArtifact.model_validate(mime)


def test_a11_text_selector_on_pdf_is_rejected() -> None:
    selector = parse_selector(
        {"kind": "text", "start": 0, "end": 4}
    )
    with pytest.raises(ValueError, match="несовместим"):
        ensure_selector_compatible(selector, "pdf")


def test_text_selector_rejects_empty_range() -> None:
    with pytest.raises(ValidationError):
        parse_selector({"kind": "text", "start": 0, "end": 0})


def test_xlsx_selector_rejects_row_past_sheet() -> None:
    with pytest.raises(ValidationError):
        parse_selector(
            {
                "kind": "xlsx",
                "sheet_index": 0,
                "sheet_name": "Данные",
                "row_start": 0,
                "row_end": 1_048_577,
                "col_start": 0,
                "col_end": 1,
            }
        )


def test_a18_okstu_code_round_trip() -> None:
    raw = {
        "classification_system": "OKSTU",
        "code": "0027",
        "source_locations": ["L1"],
    }
    item = ClassificationCode.model_validate(raw)
    payload = json.loads(item.model_dump_json())
    assert payload["code"] == "0027"
    assert ClassificationCode.model_validate(payload).code == "0027"


def test_a18_numeric_code_rejected() -> None:
    with pytest.raises(ValidationError):
        ClassificationCode.model_validate(
            {
                "classification_system": "OKSTU",
                "code": 27,
                "source_locations": ["L1"],
            }
        )


def test_a18_duplicate_organization_role_rejected() -> None:
    with pytest.raises(ValidationError, match="роли"):
        DocumentMetadata.model_validate(
            {
                "version_id": "V1",
                "organizations": [
                    {"organization_id": "O1", "role": "issuer"},
                    {"organization_id": "O1", "role": "issuer"},
                ],
            }
        )


def test_a18_same_organization_in_two_roles() -> None:
    meta = DocumentMetadata.model_validate(
        {
            "version_id": "V1",
            "organizations": [
                {"organization_id": "O1", "role": "issuer"},
                {"organization_id": "O1", "role": "publisher"},
            ],
        }
    )
    assert len(meta.organizations) == 2


def test_a18_other_requires_original_label() -> None:
    with pytest.raises(ValidationError, match="original_label"):
        ClassificationCode.model_validate(
            {
                "classification_system": "OTHER",
                "code": "0027",
                "source_locations": ["L1"],
            }
        )
    item = ClassificationCode.model_validate(
        {
            "classification_system": "OTHER",
            "code": "0027",
            "original_label": "ОКСТУ",
            "source_locations": ["L1"],
        }
    )
    assert item.original_label == "ОКСТУ"


def test_a18_duplicate_classification_rejected() -> None:
    code = {
        "classification_system": "OKSTU",
        "code": "0027",
        "source_locations": ["L1"],
    }
    with pytest.raises(ValidationError, match="классификационного"):
        DocumentMetadata.model_validate(
            {
                "version_id": "V1",
                "classification_codes": [code, code],
            }
        )


def test_a20_verbatim_text_is_not_rewritten() -> None:
    item = LocalizedText.model_validate(
        {"language": "ru", "text": _SAMPLE}
    )
    assert verbatim_text(item.text) == _SAMPLE
    assert item.text != "1a. Текст"
    assert "\u00a0" in item.text
    restored = LocalizedText.model_validate_json(item.model_dump_json())
    assert restored.text == _SAMPLE


def test_a20_markup_and_backslash_remain() -> None:
    item = LocalizedText.model_validate(
        {"language": "ru", "text": _MARKED}
    )
    assert verbatim_text(item.text) == _MARKED
    assert "<u>" in item.text
    assert item.text.endswith("\\")
    restored = LocalizedText.model_validate_json(item.model_dump_json())
    assert restored.text == _MARKED


def test_a20_designation_is_verbatim() -> None:
    document = Document.model_validate(
        {
            "document_id": "D1",
            "document_type": "OTHER",
            "original_designation": _SAMPLE,
            "created_at": _LOADED,
            "updated_at": _LOADED,
        }
    )
    assert document.original_designation is not None
    assert verbatim_text(document.original_designation) == _SAMPLE
