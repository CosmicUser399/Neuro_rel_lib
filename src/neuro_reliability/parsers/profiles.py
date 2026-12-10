"""Загрузка фиксированных профилей и разрешение наследования."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

from neuro_reliability.models.block_e import ParserProfile
from neuro_reliability.models.block_e import ProfileParent
from neuro_reliability.models.schema_export import canonical_json

PARSER_VERSION = "0.1.0"


class ProfileError(ValueError):
    """Профиль не читается или не утверждён."""


class ProfileCycleError(ProfileError):
    """Наследование профиля зациклено."""


@dataclass(frozen=True)
class PatternRule:
    """Одно декларативное правило сопоставления строки."""

    rule_id: str
    pattern: re.Pattern[str]
    element_type: str
    rank: int
    number_group: int | None
    title_group: int | None
    original_type: str | None
    flags: frozenset[str]


@dataclass(frozen=True)
class ResolvedProfile:
    """Снимок профиля со всеми унаследованными правилами."""

    profile_id: str
    profile_version: str
    family: str
    document_types: tuple[str, ...]
    supported_formats: tuple[str, ...]
    status: str
    provenance: str
    parent_id: str | None
    parent_version: str | None
    fallback: str
    title_window: int
    entry_pattern: re.Pattern[str] | None
    preface_item_pattern: re.Pattern[str] | None
    page_line_pattern: re.Pattern[str] | None
    ignore_patterns: tuple[re.Pattern[str], ...]
    rules: tuple[PatternRule, ...]
    configuration_sha256: str
    resolved_sha256: str
    configuration_key: str
    resolved_key: str
    chain: tuple[ParserProfile, ...]


def profiles_dir() -> Path:
    """Каталог profiles рядом с репозиторием или текущей папкой."""
    here = Path(__file__).resolve()
    for parent in here.parents:
        candidate = parent / "profiles" / "base.json"
        if candidate.is_file():
            return candidate.parent
    cwd = Path.cwd() / "profiles"
    if (cwd / "base.json").is_file():
        return cwd
    raise ProfileError("каталог profiles не найден")


def load_resolved(
    profile_id: str,
    profile_version: str,
    *,
    root: Path | None = None,
) -> ResolvedProfile:
    """Разрешить профиль из каталога JSON."""
    folder = root if root is not None else profiles_dir()
    documents = _read_dir(folder)
    return resolve_profile_map(
        documents,
        profile_id,
        profile_version,
    )


def resolve_profile_map(
    documents: dict[tuple[str, str], dict[str, object]],
    profile_id: str,
    profile_version: str,
) -> ResolvedProfile:
    """Разрешить уже прочитанные документы профилей.

    Ключ карты — (profile_id, profile_version). Цикл
    наследования отклоняется.
    """
    snapshot, chain = _merge(
        documents,
        profile_id,
        profile_version,
        (),
    )
    leaf = documents[(profile_id, profile_version)]
    if str(leaf.get("status", "")) != "approved":
        raise ProfileError("публикационный разбор выбирает approved")
    return _compile(leaf, snapshot, chain)


def _read_dir(
    folder: Path,
) -> dict[tuple[str, str], dict[str, object]]:
    found: dict[tuple[str, str], dict[str, object]] = {}
    for path in sorted(folder.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ProfileError(f"{path.name} не объект")
        payload["__file_sha256"] = _sha_bytes(path.read_bytes())
        payload["__file_name"] = path.name
        key = (str(payload["profile_id"]), str(payload["profile_version"]))
        found[key] = payload
    return found


def _merge(
    documents: dict[tuple[str, str], dict[str, object]],
    profile_id: str,
    profile_version: str,
    stack: tuple[tuple[str, str], ...],
) -> tuple[dict[str, object], tuple[ParserProfile, ...]]:
    key = (profile_id, profile_version)
    if key in stack:
        raise ProfileCycleError("цикл наследования профиля")
    raw = documents.get(key)
    if raw is None:
        raise ProfileError(f"профиль {profile_id}@{profile_version} не найден")
    parent_raw = raw.get("parent")
    parent_snapshot: dict[str, object] | None = None
    parent_chain: tuple[ParserProfile, ...] = ()
    if isinstance(parent_raw, dict):
        parent_snapshot, parent_chain = _merge(
            documents,
            str(parent_raw["profile_id"]),
            str(parent_raw["profile_version"]),
            stack + (key,),
        )
    snapshot = _compose(raw, parent_snapshot)
    record = _record(raw, snapshot)
    return snapshot, parent_chain + (record,)


def _compose(
    raw: dict[str, object],
    parent: dict[str, object] | None,
) -> dict[str, object]:
    own_rules = _rule_dicts(raw.get("rules"))
    own_ids = {item["id"] for item in own_rules}
    inherited: list[dict[str, object]] = []
    ignore: list[str] = []
    if parent is not None:
        parent_rules = parent.get("rules")
        if isinstance(parent_rules, list):
            for item in parent_rules:
                if isinstance(item, dict) and item.get("id") not in own_ids:
                    inherited.append(item)
        parent_ignore = parent.get("ignore_line_patterns")
        if isinstance(parent_ignore, list):
            ignore.extend(str(item) for item in parent_ignore)
    own_ignore = raw.get("ignore_line_patterns")
    if isinstance(own_ignore, list):
        for item in own_ignore:
            text = str(item)
            if text not in ignore:
                ignore.append(text)
    page = raw.get("page_line_pattern")
    if page is None and parent is not None:
        page = parent.get("page_line_pattern")
    fallback = raw.get("fallback")
    if fallback is None and parent is not None:
        fallback = parent.get("fallback")
    window = raw.get("title_window")
    if window is None and parent is not None:
        window = parent.get("title_window")
    entry = raw.get("entry_pattern")
    if entry is None and parent is not None:
        entry = parent.get("entry_pattern")
    preface = raw.get("preface_item_pattern")
    if preface is None and parent is not None:
        preface = parent.get("preface_item_pattern")
    parents: list[dict[str, str]] = []
    if parent is not None:
        previous = parent.get("parents")
        if isinstance(previous, list):
            for item in previous:
                if isinstance(item, dict):
                    parents.append(
                        {
                            "profile_id": str(item["profile_id"]),
                            "profile_version": str(item["profile_version"]),
                        }
                    )
        parents.append(
            {
                "profile_id": str(parent["profile_id"]),
                "profile_version": str(parent["profile_version"]),
            }
        )
    return {
        "profile_id": str(raw["profile_id"]),
        "profile_version": str(raw["profile_version"]),
        "parents": parents,
        "ignore_line_patterns": ignore,
        "page_line_pattern": page,
        "fallback": fallback or "body",
        "title_window": int(window) if isinstance(window, int) else 8,
        "entry_pattern": entry,
        "preface_item_pattern": preface,
        "rules": own_rules + inherited,
    }


def _rule_dicts(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        return []
    rules: list[dict[str, object]] = []
    for item in value:
        if isinstance(item, dict):
            rules.append(dict(item))
    return rules


def _record(
    raw: dict[str, object],
    snapshot: dict[str, object],
) -> ParserProfile:
    parent = raw.get("parent")
    parent_model = None
    if isinstance(parent, dict):
        parent_model = ProfileParent.model_validate(
            {
                "profile_id": str(parent["profile_id"]),
                "profile_version": str(parent["profile_version"]),
            }
        )
    types = raw.get("document_types")
    formats = raw.get("supported_formats")
    if not isinstance(types, list) or not isinstance(formats, list):
        raise ProfileError("у профиля нет типов или форматов")
    file_name = str(raw.get("__file_name", raw["profile_id"]))
    stored_sha = raw.get("__file_sha256")
    if isinstance(stored_sha, str):
        file_sha = stored_sha
    else:
        file_sha = _sha_bytes(canonical_json(raw))
    resolved_sha = _sha_bytes(canonical_json(snapshot))
    payload: dict[str, object] = {
        "profile_id": str(raw["profile_id"]),
        "profile_version": str(raw["profile_version"]),
        "family": str(raw["family"]),
        "document_types": types,
        "supported_formats": formats,
        "configuration_key": f"profiles/{file_name}",
        "configuration_sha256": file_sha,
        "resolved_configuration_key": (
            f"{raw['profile_id']}@{raw['profile_version']}"
        ),
        "resolved_sha256": resolved_sha,
        "status": str(raw["status"]),
        "provenance": str(raw["provenance"]),
    }
    if parent_model is not None:
        payload["parent_profile"] = parent_model
    return ParserProfile.model_validate(payload)


def _compile(
    raw: dict[str, object],
    snapshot: dict[str, object],
    chain: tuple[ParserProfile, ...],
) -> ResolvedProfile:
    rules: list[PatternRule] = []
    raw_rules = snapshot.get("rules")
    if isinstance(raw_rules, list):
        for item in raw_rules:
            if isinstance(item, dict):
                rules.append(_compile_rule(item))
    ignore_raw = snapshot.get("ignore_line_patterns")
    ignore: list[re.Pattern[str]] = []
    if isinstance(ignore_raw, list):
        ignore.extend(re.compile(str(item)) for item in ignore_raw)
    page = snapshot.get("page_line_pattern")
    entry = snapshot.get("entry_pattern")
    preface = snapshot.get("preface_item_pattern")
    selected = chain[-1]
    parent = raw.get("parent")
    parent_id = None
    parent_version = None
    if isinstance(parent, dict):
        parent_id = str(parent["profile_id"])
        parent_version = str(parent["profile_version"])
    raw_types = raw.get("document_types")
    raw_formats = raw.get("supported_formats")
    if not isinstance(raw_types, list) or not isinstance(raw_formats, list):
        raise ProfileError("у профиля нет типов или форматов")
    types = tuple(str(item) for item in raw_types)
    formats = tuple(str(item) for item in raw_formats)
    return ResolvedProfile(
        profile_id=selected.profile_id,
        profile_version=selected.profile_version,
        family=str(raw["family"]),
        document_types=types,
        supported_formats=formats,
        status=selected.status,
        provenance=selected.provenance,
        parent_id=parent_id,
        parent_version=parent_version,
        fallback=str(snapshot.get("fallback") or "body"),
        title_window=_window(snapshot.get("title_window")),
        entry_pattern=(
            re.compile(str(entry)) if isinstance(entry, str) else None
        ),
        preface_item_pattern=(
            re.compile(str(preface)) if isinstance(preface, str) else None
        ),
        page_line_pattern=(
            re.compile(str(page)) if isinstance(page, str) else None
        ),
        ignore_patterns=tuple(ignore),
        rules=tuple(rules),
        configuration_sha256=selected.configuration_sha256,
        resolved_sha256=selected.resolved_sha256,
        configuration_key=selected.configuration_key,
        resolved_key=selected.resolved_configuration_key,
        chain=chain,
    )


def _compile_rule(raw: dict[str, object]) -> PatternRule:
    flags_raw = raw.get("flags")
    flags: frozenset[str]
    if isinstance(flags_raw, list):
        flags = frozenset(str(item) for item in flags_raw)
    else:
        flags = frozenset()
    number = raw.get("number_group")
    title = raw.get("title_group")
    original = raw.get("original_type")
    return PatternRule(
        rule_id=str(raw["id"]),
        pattern=re.compile(str(raw["pattern"])),
        element_type=str(raw["element_type"]),
        rank=int(raw["rank"]) if isinstance(raw["rank"], int) else 4,
        number_group=number if isinstance(number, int) else None,
        title_group=title if isinstance(title, int) else None,
        original_type=str(original) if isinstance(original, str) else None,
        flags=flags,
    )


def _window(value: object) -> int:
    if isinstance(value, int):
        return value
    return 8


def _sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()
