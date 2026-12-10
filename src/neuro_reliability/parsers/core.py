"""Построчное ядро разбора с фиксированным профилем.

Разметка заголовка снимается только для сопоставления.
В текст узла она входит дословно. Служебные строки
выгрузки не создают узлов и не попадают в текст.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from dataclasses import field

from neuro_reliability.parsers.profiles import PatternRule
from neuro_reliability.parsers.profiles import ResolvedProfile

_CONTINUE = frozenset(
    {"clause", "list_item", "subclause", "amendment_entry"}
)
_CAPS_MIN_HEADING = 2
_CAPS_MIN_APPENDIX = 5
_ROLE_LINE = re.compile(r"^\((normative|informative)\)$", re.IGNORECASE)


@dataclass
class SourceLine:
    """Строка файла с исходными смещениями."""

    start: int
    end: int
    raw: str
    match: str
    was_heading: bool
    service: bool = False
    page_number: int | None = None


@dataclass
class PageMark:
    """Граница страницы по метке «Страница N»."""

    number: int
    start: int
    end: int


@dataclass
class TreeNode:
    """Узел дерева до записи UNDM."""

    element_type: str
    rank: int
    number: str | None = None
    title: str | None = None
    original_type: str | None = None
    content_role: str = "normative"
    validation_status: str = "verified"
    spans: list[tuple[int, int]] = field(default_factory=list)
    children: list[TreeNode] = field(default_factory=list)
    flags: set[str] = field(default_factory=set)
    closed: bool = False

    def add_span(self, start: int, end: int) -> None:
        if end > start:
            self.spans.append((start, end))


@dataclass
class ParseResult:
    """Дерево, служебные интервалы и метки страниц."""

    root: TreeNode
    lines: tuple[SourceLine, ...]
    service_spans: tuple[tuple[int, int], ...]
    page_marks: tuple[PageMark, ...]
    profile: ResolvedProfile


def parse_text(text: str, profile: ResolvedProfile) -> ParseResult:
    """Разобрать декодированный текст утверждённым профилем."""
    if profile.status != "approved":
        raise ValueError("публикационный разбор выбирает approved")
    lines = tuple(_mark(_split(text), profile))
    root = TreeNode("document_root", 0, content_role="normative")
    stack: list[TreeNode] = [root]
    pending: list[tuple[int, int]] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        if line.service:
            index += 1
            continue
        if _blank(line):
            _keep_blank(stack, pending, line)
            index += 1
            continue
        split_at = _inline_appendix(line, profile)
        if split_at is not None:
            _prefix_before_appendix(stack, pending, line, split_at[0])
            node = _open_rule(
                profile,
                _rule_by_id(profile, "inline_appendix"),
                line,
                split_at[1],
                split_at[2],
            )
            node.spans.clear()
            node.add_span(split_at[0], line.end)
            _attach(stack, node, profile)
            _flush(pending, node)
            index = _consume_caps(
                lines,
                index + 1,
                node,
                profile,
                window=profile.title_window,
                min_letters=_CAPS_MIN_APPENDIX,
            )
            continue
        table_end = _table_end(lines, index, profile)
        if table_end is not None:
            node = _table_node(lines[index], profile)
            node.add_span(lines[index].start, lines[table_end].end)
            _flush(pending, node)
            _attach(stack, node, profile)
            index = table_end + 1
            continue
        rule = _match_rule(line, profile, stack)
        if rule is not None:
            node = _open_rule(profile, rule, line, None, None)
            node.add_span(line.start, line.end)
            _flush(pending, node)
            _attach(stack, node, profile)
            if "annex" in rule.flags:
                index = _consume_role(lines, index + 1, node)
            elif "join_caps" in rule.flags:
                minimum = _CAPS_MIN_APPENDIX if "appendix" in rule.flags else (
                    _CAPS_MIN_HEADING
                )
                index = _consume_caps(
                    lines,
                    index + 1,
                    node,
                    profile,
                    window=1 if "appendix" not in rule.flags else (
                        profile.title_window
                    ),
                    min_letters=minimum,
                )
            else:
                index += 1
            _close_if_done(stack, node)
            continue
        if _history_entry(stack, line, profile, pending):
            index += 1
            continue
        if _absorb(stack, line):
            index += 1
            continue
        node = _fallback_node(line, profile)
        node.add_span(line.start, line.end)
        _flush(pending, node)
        _attach(stack, node, profile)
        index += 1
    return ParseResult(
        root=root,
        lines=lines,
        service_spans=tuple(
            (line.start, line.end) for line in lines if line.service
        ),
        page_marks=tuple(
            PageMark(line.page_number, line.start, line.end)
            for line in lines
            if line.page_number is not None
        ),
        profile=profile,
    )


def node_text(node: TreeNode, source: str) -> str:
    """Дословный текст узла без служебных строк."""
    spans = coalesce(node.spans)
    parts: list[str] = []
    last = len(spans) - 1
    for index, (start, end) in enumerate(spans):
        parts.append(source[start:end])
        if index != last:
            parts.append("\n")
    return "".join(parts)


def coalesce(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Склеить соприкасающиеся срезы одного узла."""
    if not spans:
        return []
    ordered = sorted(spans)
    groups = [[ordered[0][0], ordered[0][1]]]
    for start, end in ordered[1:]:
        if start <= groups[-1][1]:
            groups[-1][1] = max(groups[-1][1], end)
        else:
            groups.append([start, end])
    return [(start, end) for start, end in groups if end > start]


def _split(text: str) -> list[SourceLine]:
    lines: list[SourceLine] = []
    offset = 0
    for piece in text.splitlines(keepends=True):
        raw = piece
        newline = ""
        if raw.endswith("\r\n"):
            newline = "\r\n"
            raw = raw[:-2]
        elif raw.endswith(("\n", "\r")):
            newline = raw[-1]
            raw = raw[:-1]
        match, heading = _clean(raw)
        end = offset + len(piece)
        lines.append(
            SourceLine(
                start=offset,
                end=end,
                raw=raw,
                match=match,
                was_heading=heading,
            )
        )
        del newline
        offset = end
    return lines


def _clean(raw: str) -> tuple[str, bool]:
    text = raw.strip()
    heading = text.startswith("#")
    if heading:
        text = text.lstrip("#").strip()
    text = text.replace("**", "")
    if text.endswith("\\"):
        text = text[:-1].rstrip()
    return text.strip(), heading


def _mark(
    lines: list[SourceLine],
    profile: ResolvedProfile,
) -> list[SourceLine]:
    for line in lines:
        if any(
            pattern.search(line.match) or pattern.search(line.raw)
            for pattern in profile.ignore_patterns
        ):
            line.service = True
        page = profile.page_line_pattern
        if page is not None:
            found = page.search(line.match) or page.search(line.raw)
            if found is not None:
                line.service = True
                line.page_number = int(found.group(1))
    return lines


def _blank(line: SourceLine) -> bool:
    return line.raw.strip() == ""


def _keep_blank(
    stack: list[TreeNode],
    pending: list[tuple[int, int]],
    line: SourceLine,
) -> None:
    top = stack[-1]
    if top.element_type in _CONTINUE or top.element_type in {
        "paragraph",
        "note",
    }:
        top.add_span(line.start, line.end)
        return
    pending.append((line.start, line.end))


def _flush(pending: list[tuple[int, int]], node: TreeNode) -> None:
    for start, end in pending:
        node.add_span(start, end)
    pending.clear()


def _rule_by_id(
    profile: ResolvedProfile,
    rule_id: str,
) -> PatternRule:
    for rule in profile.rules:
        if rule.rule_id == rule_id:
            return rule
    raise ValueError(f"в профиле нет правила {rule_id}")


def _inline_appendix(
    line: SourceLine,
    profile: ResolvedProfile,
) -> tuple[int, str, str | None] | None:
    rule = None
    for item in profile.rules:
        if "inline_appendix" in item.flags:
            rule = item
            break
    if rule is None:
        return None
    found = rule.pattern.search(line.raw)
    if found is None or found.start() <= 0:
        return None
    prefix = line.raw[: found.start()].strip().strip("*#").strip()
    if prefix == "":
        return None
    number = found.group(1) if found.lastindex else ""
    title = found.group(2) if found.lastindex and found.lastindex >= 2 else ""
    title_text = title.strip() if isinstance(title, str) else ""
    return found.start() + line.start, number, title_text or None


def _prefix_before_appendix(
    stack: list[TreeNode],
    pending: list[tuple[int, int]],
    line: SourceLine,
    split: int,
) -> None:
    prefix = line.raw[: split - line.start]
    kind = "note" if prefix.lstrip().startswith("(") else "paragraph"
    node = TreeNode(
        kind,
        4,
        content_role="editorial" if kind == "note" else "normative",
        flags={"note"} if kind == "note" else set(),
    )
    node.add_span(line.start, split)
    if kind == "note":
        node.closed = ")" in prefix
    _flush(pending, node)
    _attach(stack, node, None)


def _table_end(
    lines: tuple[SourceLine, ...] | list[SourceLine],
    index: int,
    profile: ResolvedProfile,
) -> int | None:
    line = lines[index]
    html = _has_flag(profile, "html_table") and "<table" in line.raw.lower()
    pipe = _has_flag(profile, "pipe_table") and line.match.startswith("|")
    if not html and not pipe:
        return None
    if html:
        cursor = index
        while cursor < len(lines):
            if "</table>" in lines[cursor].raw.lower():
                return cursor
            cursor += 1
        return len(lines) - 1
    cursor = index
    while cursor + 1 < len(lines) and lines[cursor + 1].match.startswith("|"):
        cursor += 1
    return cursor


def _has_flag(profile: ResolvedProfile, flag: str) -> bool:
    return any(flag in rule.flags for rule in profile.rules)


def _table_node(line: SourceLine, profile: ResolvedProfile) -> TreeNode:
    del profile
    return TreeNode(
        "unknown",
        4,
        original_type="table",
        content_role="normative",
        validation_status="needs_review",
    )


def _match_rule(
    line: SourceLine,
    profile: ResolvedProfile,
    stack: list[TreeNode],
) -> PatternRule | None:
    for rule in profile.rules:
        if "inline_appendix" in rule.flags:
            continue
        if "html_table" in rule.flags or "pipe_table" in rule.flags:
            continue
        if rule.pattern.search(line.match) is None:
            continue
        if "dotted" in rule.flags and _preface_item(line, profile, stack):
            return None
        return rule
    return None


def _preface_item(
    line: SourceLine,
    profile: ResolvedProfile,
    stack: list[TreeNode],
) -> bool:
    pattern = profile.preface_item_pattern
    if pattern is None:
        return False
    if not any(node.element_type == "preface" for node in stack):
        return False
    found = None
    for rule in profile.rules:
        if "dotted" in rule.flags:
            found = rule.pattern.search(line.match)
            break
    if found is None or found.lastindex is None:
        return False
    number = found.group(1)
    if "." in number:
        return False
    rest = found.group(2) if found.lastindex >= 2 else ""
    return pattern.search(rest.strip()) is not None


def _open_rule(
    profile: ResolvedProfile,
    rule: PatternRule,
    line: SourceLine,
    number: str | None,
    title: str | None,
) -> TreeNode:
    del profile
    found = rule.pattern.search(line.match)
    if number is None and rule.number_group and found is not None:
        number = found.group(rule.number_group)
    if title is None and "heading" in rule.flags and found is not None:
        if rule.title_group and found.lastindex and (
            found.lastindex >= rule.title_group
        ):
            title = found.group(rule.title_group).strip()
    title_text = title.strip() if isinstance(title, str) else ""
    if title_text == "":
        title_text = ""
    node = TreeNode(
        element_type=rule.element_type,
        rank=rule.rank,
        number=number or None,
        title=title_text or None,
        original_type=rule.original_type,
        content_role=_role(rule.element_type),
        validation_status=_status(rule.element_type, rule.original_type),
        flags=set(rule.flags),
    )
    if "note" in rule.flags:
        node.closed = ")" in line.raw
    if rule.element_type == "amendment_entry":
        node.closed = line.raw.rstrip().endswith((";", ")"))
    return node


def _fallback_node(line: SourceLine, profile: ResolvedProfile) -> TreeNode:
    conservative = (
        profile.fallback == "conservative" and line.was_heading
    )
    if conservative:
        return TreeNode(
            "unknown",
            1,
            content_role="unknown",
            validation_status="needs_review",
        )
    if profile.fallback == "conservative":
        return TreeNode("paragraph", 4, validation_status="needs_review")
    return TreeNode("paragraph", 4)


def _attach(
    stack: list[TreeNode],
    node: TreeNode,
    profile: ResolvedProfile | None,
) -> None:
    del profile
    if "dotted" in node.flags and node.number is not None:
        _attach_dotted(stack, node)
        return
    while len(stack) > 1 and stack[-1].rank >= node.rank:
        stack.pop()
    stack[-1].children.append(node)
    stack.append(node)


def _attach_dotted(stack: list[TreeNode], node: TreeNode) -> None:
    number = node.number or ""
    if "." in number:
        prefix = number.rsplit(".", 1)[0]
        while len(stack) > 1 and stack[-1].number != prefix:
            stack.pop()
        if stack[-1].number != prefix:
            del stack[1:]
    else:
        while len(stack) > 1 and stack[-1].element_type in {
            "preface",
            "scope",
            "foreword",
            "section",
            "subsection",
            "clause",
            "subclause",
            "paragraph",
            "note",
            "unknown",
        }:
            stack.pop()
    depth = number.count(".")
    types = ("section", "subsection", "clause", "subclause")
    node.element_type = types[min(depth, len(types) - 1)]
    node.rank = depth + 2
    stack[-1].children.append(node)
    stack.append(node)


def _history_entry(
    stack: list[TreeNode],
    line: SourceLine,
    profile: ResolvedProfile,
    pending: list[tuple[int, int]],
) -> bool:
    pattern = profile.entry_pattern
    history = _history_node(stack)
    if pattern is None or history is None:
        return False
    if pattern.search(line.match) is None and pattern.search(line.raw) is None:
        return False
    while stack[-1] is not history:
        stack.pop()
    node = TreeNode(
        "amendment_entry",
        2,
        content_role="editorial",
        original_type="amendment_entry",
    )
    _flush(pending, node)
    node.add_span(line.start, line.end)
    node.closed = line.raw.rstrip().endswith((";", ")"))
    history.children.append(node)
    if not node.closed:
        stack.append(node)
    return True


def _history_node(stack: list[TreeNode]) -> TreeNode | None:
    for node in reversed(stack):
        if node.element_type in {
            "chapter",
            "article",
            "appendix",
            "annex",
        }:
            return None
        if node.element_type == "amendment_history":
            return node
    return None


def _absorb(stack: list[TreeNode], line: SourceLine) -> bool:
    top = stack[-1]
    if top.element_type == "note" and not top.closed:
        top.add_span(line.start, line.end)
        top.closed = ")" in line.raw
        if top.closed and len(stack) > 1:
            stack.pop()
        return True
    if top.element_type in _CONTINUE and not top.closed:
        top.add_span(line.start, line.end)
        return True
    return False


def _close_if_done(stack: list[TreeNode], node: TreeNode) -> None:
    if node.closed and stack and stack[-1] is node:
        stack.pop()


def _consume_caps(
    lines: tuple[SourceLine, ...] | list[SourceLine],
    index: int,
    node: TreeNode,
    profile: ResolvedProfile,
    *,
    window: int,
    min_letters: int,
) -> int:
    seen = 0
    cursor = index
    while cursor < len(lines) and seen < window:
        line = lines[cursor]
        if line.service or _blank(line):
            if line.service:
                break
            cursor += 1
            continue
        if _match_rule(line, profile, [node]) is not None:
            break
        if not _caps(line.match, min_letters):
            break
        extra = line.match.strip()
        node.title = f"{node.title} {extra}".strip() if node.title else extra
        node.add_span(line.start, line.end)
        cursor += 1
        seen += 1
        if "appendix" not in node.flags:
            window = seen + 1
    return cursor


def _consume_role(
    lines: tuple[SourceLine, ...] | list[SourceLine],
    index: int,
    node: TreeNode,
) -> int:
    if index >= len(lines):
        return index
    line = lines[index]
    if line.service or _blank(line):
        return index
    found = _ROLE_LINE.match(line.match)
    if found is None:
        return index
    role = found.group(1).lower()
    node.content_role = "normative" if role == "normative" else "informative"
    node.add_span(line.start, line.end)
    return index + 1


def _caps(text: str, minimum: int) -> bool:
    letters = [char for char in text if char.isalpha()]
    if len(letters) < minimum:
        return False
    return all(char.isupper() for char in letters)


def _role(element_type: str) -> str:
    roles = {
        "note": "editorial",
        "amendment_history": "editorial",
        "amendment_entry": "editorial",
        "editorial_note": "editorial",
        "commentary": "commentary",
        "unknown": "unknown",
        "foreword": "informative",
        "preface": "informative",
    }
    return roles.get(element_type, "normative")


def _status(element_type: str, original_type: str | None) -> str:
    if element_type == "unknown" and original_type != "table":
        return "needs_review"
    if element_type == "unknown":
        return "needs_review"
    return "verified"
