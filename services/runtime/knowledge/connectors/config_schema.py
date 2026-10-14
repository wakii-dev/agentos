"""JSON Schema for a declarative KB source connector + its validator (T-16, R-19).

ADR-0055 §1: "Thêm hệ thống mới = thêm cấu hình, không viết code." That promise only
holds if the config is validated at CREATE time with messages an admin can act on —
otherwise a typo surfaces hours later as an empty sync run.

Validation happens in ONE place (:func:`validate_connector_config`), used by the
API route (422 with per-field messages) and again by the connector factory before a
sync run (a config written before a schema change must not reach the network).

Convention follows the repo: ``jsonschema`` Draft 2020-12 + ``best_match`` for the
error the user most likely caused (same as ``runtime/policy_dsl.py``).

Shape, in the order an admin fills it in::

    base_url            https://qms.example.com/api
    auth                {kind: none|bearer|basic|api_key_header, credential_ref, …}
    list                {path, method, params, items_path, record_id_prefix}
    pagination          {kind: page|offset|cursor, …}
    updated_since       {param, format}
    mapping             {external_id, title, content|download_url, …}
    defaults            {scope_ids, audience, collection_name, doc_code_prefix}
    schedule_interval   minutes (advisory — see the scheduling TD)

**No secret ever appears here**: ``auth.credential_ref`` is a vault KEY. The value
is loaded at run time through the shared ``SessionVault``.
"""
from __future__ import annotations

from typing import Any

#: Auth kinds a declarative connector supports. ``oauth2``/login-exchange are
#: deliberately absent: ``activities.api_fetch`` already implements them for the
#: fetch-op path, and wiring them here too would duplicate token minting + caching.
#: A source needing them is the documented "write an adapter" case.
AUTH_KINDS = ("none", "bearer", "basic", "api_key_header")

#: Pagination strategies. ``page`` = 1-based page number, ``offset`` = row offset,
#: ``cursor`` = opaque token read out of the response.
PAGINATION_KINDS = ("page", "offset", "cursor")

#: ``updated_since`` wire formats for the watermark parameter.
SINCE_FORMATS = ("iso8601", "date", "epoch_s", "epoch_ms")

#: Mapping keys that accept a dotted path into a record object.
MAPPING_FIELDS = (
    "external_id", "title", "content", "download_url", "content_type", "filename",
    "updated_at", "external_version", "deleted", "doc_code", "effective_from",
    "effective_to",
)

_DOTTED = {"type": "string", "minLength": 1, "maxLength": 200,
           "pattern": r"^[A-Za-z0-9_][A-Za-z0-9_.\-\[\]]*$"}

CONNECTOR_CONFIG_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "KB declarative REST connector",
    "type": "object",
    "required": ["base_url", "list", "mapping", "defaults"],
    "additionalProperties": False,
    "properties": {
        # Which adapter interprets this config. Absent ⇒ "rest" (declarative).
        # A non-REST system gets its own adapter module + a value here; the schema
        # below still describes the REST shape, which such a config simply ignores.
        "adapter": {"enum": ["rest"]},
        "base_url": {"type": "string", "minLength": 8, "maxLength": 500,
                     "pattern": r"^https?://"},
        "auth": {
            "type": "object",
            "additionalProperties": False,
            "required": ["kind"],
            "properties": {
                "kind": {"enum": list(AUTH_KINDS)},
                # A vault KEY, never the secret. Tenant-scoped shape is enforced in
                # the route (``api_credentials`` convention) — the schema only bounds it.
                "credential_ref": {"type": "string", "minLength": 1, "maxLength": 300},
                "header_name": {"type": "string", "minLength": 1, "maxLength": 100},
                "username": {"type": "string", "maxLength": 200},
            },
        },
        "list": {
            "type": "object",
            "additionalProperties": False,
            "required": ["path"],
            "properties": {
                "path": {"type": "string", "minLength": 1, "maxLength": 300},
                "method": {"enum": ["GET", "POST"]},
                "params": {"type": "object", "additionalProperties":
                           {"type": ["string", "number", "boolean"]}},
                "headers": {"type": "object", "additionalProperties": {"type": "string"}},
                # Where the record array lives in the response (dotted). Empty/absent
                # ⇒ the response body itself is the array.
                "items_path": {"type": "string", "maxLength": 200},
            },
        },
        "pagination": {
            "type": "object",
            "additionalProperties": False,
            "required": ["kind"],
            "properties": {
                "kind": {"enum": list(PAGINATION_KINDS)},
                "page_param": {"type": "string", "maxLength": 100},
                "size_param": {"type": "string", "maxLength": 100},
                "offset_param": {"type": "string", "maxLength": 100},
                "limit_param": {"type": "string", "maxLength": 100},
                "cursor_param": {"type": "string", "maxLength": 100},
                "next_path": {"type": "string", "maxLength": 200},
                "page_size": {"type": "integer", "minimum": 1, "maximum": 1000},
                "start_page": {"type": "integer", "minimum": 0, "maximum": 1},
                "total_path": {"type": "string", "maxLength": 200},
            },
        },
        "updated_since": {
            "type": "object",
            "additionalProperties": False,
            "required": ["param"],
            "properties": {
                "param": {"type": "string", "minLength": 1, "maxLength": 100},
                "format": {"enum": list(SINCE_FORMATS)},
            },
        },
        "mapping": {
            "type": "object",
            "additionalProperties": False,
            "required": ["external_id"],
            "properties": {
                **{k: _DOTTED for k in MAPPING_FIELDS},
                # Value in the ``deleted`` field that MEANS deleted, when the source
                # uses a word instead of a boolean ("DELETED", "INACTIVE").
                "deleted_true_value": {"type": ["string", "boolean", "number"]},
            },
        },
        "defaults": {
            "type": "object",
            "additionalProperties": False,
            "required": ["scope_ids"],
            "properties": {
                # Applicability is deterministic per source (ADR-0055 §3.1) and
                # REQUIRED non-empty: content with no scope may never reach 'ready'.
                "scope_ids": {"type": "array", "minItems": 1, "maxItems": 50,
                              "items": {"type": "integer", "minimum": 1}},
                "audience": {
                    "type": "array", "maxItems": 50,
                    "items": {
                        "type": "object",
                        "required": ["kind"],
                        "additionalProperties": False,
                        "properties": {"kind": {"enum": ["all", "group", "role"]},
                                       "value": {"type": "string", "maxLength": 200}},
                    },
                },
                "collection_name": {"type": "string", "minLength": 1, "maxLength": 120},
                "owner_contact": {"type": "string", "maxLength": 200},
            },
        },
        #: Advisory sync period in minutes. Nothing schedules automatically yet
        #: (see the scheduling tech-debt row); the admin screen shows it and "sync
        #: now" is the trigger.
        "schedule_interval_minutes": {"type": "integer", "minimum": 5, "maximum": 10080},
    },
}

#: Field-path → Vietnamese hint for the errors an admin hits most. Keyed by the
#: json-pointer-ish path the validator reports, so the message is actionable
#: ("thiếu scope_ids") instead of raw schema wording.
_HINTS = {
    "base_url": "base_url phải là URL http(s) đầy đủ, ví dụ https://qms.example.com/api",
    "list": "Khai 'list.path' — đường dẫn API liệt kê văn bản (ví dụ /documents).",
    "list.path": "list.path là đường dẫn tương đối so với base_url, ví dụ /documents.",
    "mapping": "Khai 'mapping.external_id' — trường mã định danh của hệ thống nguồn.",
    "mapping.external_id": "mapping.external_id là tên trường (hỗ trợ dấu chấm, ví dụ meta.id).",
    "defaults": "Khai 'defaults.scope_ids' — phạm vi áp dụng mặc định cho văn bản của nguồn này.",
    "defaults.scope_ids": "defaults.scope_ids phải có ít nhất 1 phạm vi (nội dung "
                          "không khai phạm vi sẽ không được dùng).",
    "auth.kind": f"auth.kind chỉ nhận: {', '.join(AUTH_KINDS)}.",
    "pagination.kind": f"pagination.kind chỉ nhận: {', '.join(PAGINATION_KINDS)}.",
    "updated_since.format": f"updated_since.format chỉ nhận: {', '.join(SINCE_FORMATS)}.",
}


class ConnectorConfigError(ValueError):
    """Config rejected. ``field`` is the dotted path, ``detail`` the Vietnamese hint."""

    def __init__(self, field: str, detail: str) -> None:
        self.field = field
        self.detail = detail
        super().__init__(f"{field}: {detail}" if field else detail)


def _path_of(error: Any) -> str:
    return ".".join(str(p) for p in error.absolute_path)


def _semantic_checks(config: dict[str, Any]) -> None:
    """Cross-field rules JSON Schema cannot express without becoming unreadable."""
    mapping = config.get("mapping") or {}
    if not mapping.get("content") and not mapping.get("download_url"):
        raise ConnectorConfigError(
            "mapping.content",
            "Phải ánh xạ 'content' (nội dung nằm sẵn trong kết quả liệt kê) hoặc "
            "'download_url' (địa chỉ tải tệp) — nếu không thì không có gì để nạp.")
    auth = config.get("auth") or {}
    kind = auth.get("kind", "none")
    if kind != "none" and not (auth.get("credential_ref") or "").strip():
        raise ConnectorConfigError(
            "auth.credential_ref",
            f"auth.kind='{kind}' cần 'credential_ref' — khoá bí mật trong vault "
            "(KHÔNG dán giá trị bí mật vào cấu hình).")
    if kind == "api_key_header" and not (auth.get("header_name") or "").strip():
        raise ConnectorConfigError(
            "auth.header_name", "auth.kind='api_key_header' cần 'header_name'.")
    if kind == "basic" and not (auth.get("username") or "").strip():
        raise ConnectorConfigError(
            "auth.username", "auth.kind='basic' cần 'username'.")
    page = config.get("pagination") or {}
    if page.get("kind") == "cursor" and not (page.get("next_path") or "").strip():
        raise ConnectorConfigError(
            "pagination.next_path",
            "pagination.kind='cursor' cần 'next_path' — đường dẫn tới con trỏ trang "
            "sau trong response (ví dụ meta.next).")
    if page.get("kind") in ("page", "offset"):
        key = "page_param" if page.get("kind") == "page" else "offset_param"
        if not (page.get(key) or "").strip():
            raise ConnectorConfigError(
                f"pagination.{key}",
                f"pagination.kind='{page['kind']}' cần '{key}' — tên tham số phân trang.")


def validate_connector_config(config: Any) -> dict[str, Any]:
    """Validate + return the config, or raise :class:`ConnectorConfigError`.

    Structural errors come from the schema (``best_match`` picks the one the admin
    most likely caused), then :func:`_semantic_checks` covers the cross-field rules.
    Returns the SAME object (no normalisation here — the store owns persistence
    shape, so validation stays a pure gate).
    """
    from jsonschema import Draft202012Validator
    from jsonschema.exceptions import best_match

    if not isinstance(config, dict):
        raise ConnectorConfigError(
            "config", f"Cấu hình phải là một đối tượng JSON, nhận {type(config).__name__}.")
    error = best_match(Draft202012Validator(CONNECTOR_CONFIG_SCHEMA).iter_errors(config))
    if error is not None:
        path = _path_of(error)
        # A `required` failure reports the PARENT path; name the missing property so
        # the hint lookup (and the admin) see the actual field.
        missing = ""
        if error.validator == "required":
            missing = str(error.message).split("'")[1] if "'" in str(error.message) else ""
        field = ".".join(p for p in (path, missing) if p) or "config"
        detail = _HINTS.get(field) or _HINTS.get(path) or error.message
        raise ConnectorConfigError(field, detail)
    _semantic_checks(config)
    return config


__all__ = [
    "AUTH_KINDS", "CONNECTOR_CONFIG_SCHEMA", "MAPPING_FIELDS", "PAGINATION_KINDS",
    "SINCE_FORMATS", "ConnectorConfigError", "validate_connector_config",
]
