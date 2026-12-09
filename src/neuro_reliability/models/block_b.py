"""Предварительные модели блока B: дерево редакции."""

from __future__ import annotations

from typing import Literal
from typing import Self

from pydantic import Field
from pydantic import model_validator

from neuro_reliability.models.base import Language
from neuro_reliability.models.base import NonEmptyStr
from neuro_reliability.models.base import ProvisionalModel
from neuro_reliability.models.base import ValidationStatus
from neuro_reliability.models.base import _ensure_unique

ElementType = Literal[
    "document_root",
    "title_page",
    "abstract",
    "foreword",
    "preface",
    "introduction",
    "table_of_contents",
    "scope",
    "general_provisions",
    "normative_references",
    "amendment_history",
    "amendment_entry",
    "terms_and_definitions",
    "definition",
    "abbreviations_and_symbols",
    "part",
    "chapter",
    "section",
    "subsection",
    "article",
    "clause",
    "subclause",
    "paragraph",
    "list_item",
    "note",
    "example",
    "warning",
    "appendix",
    "annex",
    "bibliography",
    "alphabetical_index",
    "index_entry",
    "keywords_section",
    "editorial_note",
    "commentary",
    "unknown",
]
ContentRole = Literal[
    "normative",
    "informative",
    "editorial",
    "commentary",
    "administrative",
    "unknown",
]


class TextSegment(ProvisionalModel):
    """Непрерывный срез производного файла.

    joiner_after — дословные символы до следующего
    сегмента. У последнего сегмента поля нет.
    """

    order_index: int = Field(ge=0)
    text: NonEmptyStr
    source_location_id: NonEmptyStr
    joiner_after: NonEmptyStr | None = None


def _joined_text(segments: list[TextSegment]) -> str:
    parts: list[str] = []
    last = len(segments) - 1
    for index, segment in enumerate(segments):
        if segment.order_index != index:
            raise ValueError(
                "order_index сегментов идёт с 0 без пропусков"
            )
        if index == last and segment.joiner_after is not None:
            raise ValueError(
                "у последнего сегмента нет joiner_after"
            )
        parts.append(segment.text)
        if segment.joiner_after is not None:
            parts.append(segment.joiner_after)
    return "".join(parts)


class StructuralElement(ProvisionalModel):
    """Узел дерева редакции.

    text равен склейке сегментов и хранит текст файла
    дословно, включая теги подчёркивания и символ
    обратной косой черты. Тип unknown допустим.
    """

    element_id: NonEmptyStr
    version_id: NonEmptyStr
    parsing_run_id: NonEmptyStr
    element_type: ElementType
    level: int = Field(ge=0)
    order_index: int = Field(ge=0)
    hierarchy_path: list[NonEmptyStr]
    content_role: ContentRole
    source_locations: list[NonEmptyStr]
    segments: list[TextSegment]
    annotation_ids: list[NonEmptyStr]
    validation_status: ValidationStatus
    parent_id: NonEmptyStr | None = None
    original_type: NonEmptyStr | None = None
    number: NonEmptyStr | None = None
    title: NonEmptyStr | None = None
    subtitle: NonEmptyStr | None = None
    text: NonEmptyStr | None = None
    language: Language | None = None

    @model_validator(mode="after")
    def _tree_and_text(self) -> Self:
        is_root = self.element_type == "document_root"
        if is_root and self.parent_id is not None:
            raise ValueError("у корня нет parent_id")
        if not is_root and self.parent_id is None:
            raise ValueError(
                "у узла кроме корня есть parent_id"
            )
        if not is_root and not self.source_locations:
            raise ValueError(
                "пустые source_locations только у корня"
            )
        _ensure_unique(self.hierarchy_path, "hierarchy_path")
        _ensure_unique(self.annotation_ids, "annotation_ids")
        if not self.hierarchy_path:
            raise ValueError("hierarchy_path непуст")
        if self.hierarchy_path[-1] != self.element_id:
            raise ValueError(
                "hierarchy_path заканчивается этим узлом"
            )
        if is_root and self.hierarchy_path != [self.element_id]:
            raise ValueError(
                "путь корня состоит из его element_id"
            )
        if not is_root and (
            len(self.hierarchy_path) < 2
            or self.hierarchy_path[-2] != self.parent_id
        ):
            raise ValueError(
                "предыдущий узел пути — parent_id"
            )
        self._check_segments()
        return self

    def _check_segments(self) -> None:
        if self.text is None:
            if self.segments:
                raise ValueError("без text список segments пуст")
            return
        if not self.segments:
            raise ValueError("text требует непустые segments")
        if _joined_text(self.segments) != self.text:
            raise ValueError("text равен склейке сегментов")
        locators = [
            segment.source_location_id
            for segment in self.segments
        ]
        if self.source_locations != locators:
            raise ValueError(
                "source_locations совпадают с локаторами сегментов"
            )
