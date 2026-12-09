"""OpenAPI сервиса чатов и типы TypeScript."""

from __future__ import annotations

import json
from typing import Any

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi
from pydantic import TypeAdapter

from neuro_reliability.api.errors import ErrorEnvelope
from neuro_reliability.api.schemas import AcceptedQuery
from neuro_reliability.api.schemas import MessageView
from neuro_reliability.api.schemas import SourceView
from neuro_reliability.api.schemas import Workspace
from neuro_reliability.chat.context_card import ContextCard
from neuro_reliability.chat.contracts import Chat
from neuro_reliability.chat.contracts import Message
from neuro_reliability.chat.contracts import OperationRecord
from neuro_reliability.chat.contracts import Selection
from neuro_reliability.chat.contracts import Summary
from neuro_reliability.models.schema_export import _strip_null
from neuro_reliability.query.contracts import AnswerPayload
from neuro_reliability.query.contracts import Citation
from neuro_reliability.query.contracts import Claim
from neuro_reliability.query.contracts import CondensedQuery
from neuro_reliability.query.contracts import Evidence
from neuro_reliability.query.contracts import QueryRequest
from neuro_reliability.query.contracts import QueryScope
from neuro_reliability.query.contracts import RecentPair

_CONTRACT_MODELS = (
    QueryRequest,
    QueryScope,
    RecentPair,
    CondensedQuery,
    Evidence,
    Claim,
    Citation,
    AnswerPayload,
    ContextCard,
    Chat,
    Message,
    Selection,
    Summary,
    OperationRecord,
    ErrorEnvelope,
    AcceptedQuery,
    MessageView,
    SourceView,
    Workspace,
)
_ENVELOPE_RESPONSE = {
    "description": "Конверт ошибки",
    "content": {
        "application/json": {
            "schema": {
                "$ref": "#/components/schemas/ErrorEnvelope",
            }
        }
    },
}


def attach_openapi(app: FastAPI) -> None:
    """Подменить схему: конверт ошибок и контракты запроса."""

    def custom() -> dict[str, Any]:
        cached = app.openapi_schema
        if isinstance(cached, dict):
            return cached
        generated = get_openapi(
            title=app.title,
            version=app.version,
            description=app.description,
            routes=app.routes,
        )
        prepared = prepare_openapi(generated)
        app.openapi_schema = prepared
        return prepared

    app.openapi = custom  # type: ignore[method-assign]


def chat_openapi() -> dict[str, Any]:
    """Схема приложения с пользователями конфигурации."""
    from neuro_reliability.api.app import create_app

    schema = create_app().openapi()
    if not isinstance(schema, dict):
        raise RuntimeError("OpenAPI сервиса чатов должна быть объектом")
    return schema


def chat_openapi_bytes() -> bytes:
    """Стабильные байты OpenAPI для сверки."""
    text = json.dumps(
        chat_openapi(),
        ensure_ascii=False,
        indent=2,
        sort_keys=True,
    )
    return (text + "\n").encode("utf-8")


def chat_typescript() -> str:
    """Типы клиента, снятые с OpenAPI."""
    return typescript_from_openapi(chat_openapi())


def prepare_openapi(schema: dict[str, Any]) -> dict[str, Any]:
    """Убрать null и добавить контракты, которых нет в маршрутах."""
    components = schema.setdefault("components", {})
    models = components.setdefault("schemas", {})
    if isinstance(models, dict):
        models.pop("HTTPValidationError", None)
        models.pop("ValidationError", None)
        for name, document in _contract_schemas().items():
            if name not in models:
                models[name] = document
    for path_item in schema.get("paths", {}).values():
        if not isinstance(path_item, dict):
            continue
        for operation in path_item.values():
            if not isinstance(operation, dict):
                continue
            responses = operation.get("responses")
            if isinstance(responses, dict) and "422" in responses:
                responses["422"] = _ENVELOPE_RESPONSE
    cleaned = _strip_null(schema)
    if not isinstance(cleaned, dict):
        raise RuntimeError("OpenAPI сервиса чатов должна быть объектом")
    return cleaned


def typescript_from_openapi(schema: dict[str, Any]) -> str:
    """Собрать объявления TypeScript из components.schemas."""
    models = schema.get("components", {}).get("schemas", {})
    if not isinstance(models, dict):
        raise RuntimeError("в OpenAPI нет components.schemas")
    lines = [
        "/* Сгенерировано из OpenAPI сервиса чатов.",
        " * Не редактировать вручную.",
        " */",
        "",
    ]
    for name in sorted(models):
        node = models[name]
        if isinstance(node, dict):
            lines.extend(_emit_schema(name, node))
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _contract_schemas() -> dict[str, Any]:
    combined: Any = _CONTRACT_MODELS[0]
    for model in _CONTRACT_MODELS[1:]:
        combined = combined | model
    generated = TypeAdapter(combined).json_schema(
        mode="validation",
        ref_template="#/components/schemas/{model}",
    )
    defs = generated.get("$defs", {})
    if not isinstance(defs, dict):
        return {}
    return {str(name): node for name, node in defs.items()}


def _emit_schema(name: str, node: dict[str, Any]) -> list[str]:
    if "enum" in node and "properties" not in node:
        union = _enum(node["enum"])
        return [f"export type {name} = {union};"]
    if "properties" in node or node.get("type") == "object":
        return _interface(name, node)
    if "$ref" in node or "allOf" in node:
        return [f"export type {name} = {_ts_type(node)};"]
    raise RuntimeError(f"схема {name} не переводится в TypeScript")


def _interface(name: str, node: dict[str, Any]) -> list[str]:
    required = set(node.get("required", []))
    properties = node.get("properties", {})
    lines = [f"export interface {name} {{"]
    if isinstance(properties, dict):
        for prop, spec in properties.items():
            optional = "?" if prop not in required else ""
            rendered = _ts_type(spec if isinstance(spec, dict) else {})
            lines.append(f"    {prop}{optional}: {rendered};")
    lines.append("}")
    return lines


def _ts_type(node: dict[str, Any]) -> str:
    if "$ref" in node:
        return str(node["$ref"]).rsplit("/", 1)[-1]
    options = node.get("anyOf")
    if isinstance(options, list):
        parts = [
            _ts_type(item)
            for item in options
            if isinstance(item, dict) and item.get("type") != "null"
        ]
        return " | ".join(parts) if parts else "unknown"
    if "allOf" in node and isinstance(node["allOf"], list):
        parts = [
            _ts_type(item)
            for item in node["allOf"]
            if isinstance(item, dict)
        ]
        return " & ".join(parts) if parts else "unknown"
    if "enum" in node:
        return _enum(node["enum"])
    kind = node.get("type")
    if kind == "array":
        items = node.get("items", {})
        inner = _ts_type(items if isinstance(items, dict) else {})
        if " " in inner:
            return f"({inner})[]"
        return f"{inner}[]"
    if kind == "object":
        extra = node.get("additionalProperties")
        if isinstance(extra, dict):
            return f"Record<string, {_ts_type(extra)}>"
        return "Record<string, unknown>"
    if kind == "string":
        return "string"
    if kind in {"integer", "number"}:
        return "number"
    if kind == "boolean":
        return "boolean"
    return "unknown"


def _enum(values: object) -> str:
    if not isinstance(values, list):
        return "unknown"
    return " | ".join(
        json.dumps(item, ensure_ascii=False) for item in values
    )
