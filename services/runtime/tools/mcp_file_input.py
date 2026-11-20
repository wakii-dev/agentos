"""A platform file handed to a write tool BY REFERENCE (spec ams-inc-08-1-aegis AD-34, R-13).

Harness component (rules.md §0): **Tool** (the contract says which input field is a file) +
**Security** (bucket, tenant and size guards before a byte leaves) + **Observability** (metric
+ audit per file). The opposite direction of :mod:`.mcp_file_ingest`, on the same contract key.

A tool that takes file bytes as base64 (e.g. ``jira-files-write.jira_add_attachment``) declares
that string field in its ``input_schema`` — the wire name stays the system's, so a catalog
refresh keeps the annotation (``mcp_contract_keys``)::

    "content_base64": {"type": "string", "format": "agentos-object-content",
                       "x-agentos-max-bytes": 5242880,
                       "x-agentos-filename-field": "filename",
                       "x-agentos-content-type-field": "mime"}

Inside the platform the VALUE of that field is always a ref (``minio://<bucket>/<key>``). A step
binds it, the ledger and the approval hash see it, and :func:`resolve_file_inputs` swaps it for
the base64 on a COPY of the arguments right before the dial. So the bytes never reach a step
input or output, Temporal, ``tool_invocations``, the audit trail or a log line, and the egress
guard hashes the same arguments at approval and at send (it runs before the swap).

Fail loud, zero calls: a value that is not a ref (inline base64 included), a foreign bucket,
another tenant's key, a key no run of this chain wrote (:func:`_require_own_file`), an object
over the declared cap, a type outside the allow-list, or an annotation with no cap. Only the
size, type and digest are recorded, never the key or content.
"""
from __future__ import annotations

import base64
import copy
import hashlib
import json
import logging
import re
from typing import Any

from prometheus_client import Counter, Histogram

from .mcp_file_ingest import (
    ALLOWED_CONTENT_TYPES,
    CONTENT_FORMAT,
    CONTENT_TYPE_FIELD_KEY,
    FILENAME_FIELD_KEY,
    _ref_schemas,
)
from .mcp_policy import McpPolicyDenied, resolve_tool_policy

logger = logging.getLogger("agentos.runtime.tools.mcp_file_input")

MAX_BYTES_KEY = "x-agentos-max-bytes"
#: An upstream error quoting the content back (whole or cut): any long base64 run in its text.
_CONTENT_ECHO = re.compile(r"[A-Za-z0-9+/]{256,}={0,2}")
CONTENT_MASK = "[nội dung tệp đã ẩn]"

MCP_FILE_INPUT = Counter("agentos_mcp_file_input_total",
                         "Platform files sent to a tool by reference", ["server", "outcome"])
MCP_FILE_INPUT_BYTES = Histogram("agentos_mcp_file_input_bytes",
                                 "Size of a platform file sent to a tool", ["server"],
                                 buckets=(1e3, 1e4, 1e5, 1e6, 3e6, 5e6))


def _max_bytes(schema: dict[str, Any], policy: Any) -> int:
    from .mcp_client_hub import McpCallError

    cap = schema.get(MAX_BYTES_KEY)
    if not isinstance(cap, int) or isinstance(cap, bool) or cap <= 0:
        raise McpCallError(f"{policy.server_key}.{policy.tool_name}: tham số tệp trong hợp đồng "
                           f"thiếu {MAX_BYTES_KEY}.", reason="policy")
    return cap


def _run_chain(conn: Any, run_id: str | None, tenant_id: str) -> set[str]:
    """``run_id`` and the runs that handed work down to it (``runs.parent_run_id``)."""
    from ..activities.handoff import MAX_CHAIN_DEPTH as MAX_DEPTH

    chain: set[str] = set()
    cursor = run_id
    while cursor and cursor not in chain and len(chain) <= MAX_DEPTH:
        chain.add(str(cursor))
        with conn.cursor() as cur:
            cur.execute("SELECT parent_run_id FROM runs WHERE run_id = %s AND tenant_id = %s",
                        (cursor, tenant_id))
            row = cur.fetchone()
        cursor = dict(row).get("parent_run_id") if row else None
    return chain


def _require_own_file(conn: Any, ref: Any, *, run_id: str | None, tenant_id: str) -> None:
    """A file leaves only if a run of this chain wrote it: its key names that run as a path
    segment (``tenants/<t>/runs/<run>/…``, ``…/ingest/<run>/…``). Tenant scope alone would let
    a person who may start the workflow name any object of the tenant (an input flagged
    ``handoff_only`` is hidden from the forms, not refused by ``POST /runs``); the approver sees
    a name and a size, and the upload goes out with the approver's PAT (AD-40)."""
    from ..object_refs import RefError, parse_ref

    _, key = parse_ref(ref, kind="mcp_file_input")
    if not _run_chain(conn, run_id, tenant_id) & set(key.split("/")):
        raise RefError("Tệp không do lượt chạy này hoặc lượt đã chuyển giao cho nó tạo ra — "
                       "từ chối gửi", kind="mcp_file_input")


def _read(conn: Any, ref: Any, schema: dict[str, Any], policy: Any, run_id: str | None) -> bytes:
    """The bytes of a ref of this run chain through the ONE door (``object_refs``: bucket +
    tenant + size)."""
    from ..object_refs import RefError, read_ref_bytes
    from .mcp_client_hub import McpCallError

    cap = _max_bytes(schema, policy)
    try:
        _require_own_file(conn, ref, run_id=run_id, tenant_id=policy.tenant_id)
        return read_ref_bytes(ref, max_bytes=cap, extra={"tenant_id": policy.tenant_id},
                              kind="mcp_file_input")
    except RefError as exc:  # its text names no key
        raise McpCallError(f"{policy.server_key}.{policy.tool_name}: {exc}",
                           reason="schema") from exc


def _content_type(container: Any, schema: dict[str, Any], policy: Any) -> str:
    from .mcp_client_hub import McpCallError

    field = str(schema.get(CONTENT_TYPE_FIELD_KEY) or "")
    declared = container.get(field) if field and isinstance(container, dict) else None
    ctype = str(declared or "").split(";")[0].strip().lower()
    if ctype and ctype not in ALLOWED_CONTENT_TYPES:
        raise McpCallError(f"{policy.server_key}.{policy.tool_name}: kiểu tệp {ctype} không "
                           "được gửi.", reason="schema")
    return ctype


def _audit(conn: Any, policy: Any, *, run_id: str | None, size: int, content_type: str,
           digest: str) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO audit_events (run_id, actor, event_type, payload_json, created_at, "
            "tenant_id) VALUES (%s, 'system:mcp_file_input', 'mcp.file.outbound', "
            "%s::jsonb, NOW(), %s)",
            (run_id, json.dumps({"server": policy.server_key, "tool": policy.tool_name,
                                 "size_bytes": size, "content_type": content_type,
                                 "sha256": digest}), policy.tenant_id))


def resolve_file_inputs(conn: Any, policy: Any, arguments: dict[str, Any], *,
                        run_id: str | None) -> dict[str, Any]:
    """The arguments to SEND: ``arguments`` itself when the contract declares no file field,
    else a copy with every declared ref replaced by its base64. ``arguments`` is untouched."""
    from .mcp_client_hub import McpCallError

    found: list = []
    _ref_schemas(policy.input_schema, arguments, found, CONTENT_FORMAT)
    if not found:
        return arguments
    if policy.zone == "external":  # the redactor + content guard of that zone see only the ref
        MCP_FILE_INPUT.labels(policy.server_key, "policy").inc()
        raise McpCallError(f"{policy.server_key}.{policy.tool_name}: chưa cho phép gửi tệp của "
                           "nền tảng ra hệ thống bên ngoài", reason="policy")
    wire = copy.deepcopy(arguments)
    found = []
    _ref_schemas(policy.input_schema, wire, found, CONTENT_FORMAT)
    server = policy.server_key
    for container, key, schema in found:
        try:
            ctype = _content_type(container, schema, policy)
            body = _read(conn, container[key], schema, policy, run_id)
        except McpCallError as exc:
            MCP_FILE_INPUT.labels(server, exc.reason).inc()
            raise
        container[key] = base64.b64encode(body).decode("ascii")
        MCP_FILE_INPUT.labels(server, "ok").inc()
        MCP_FILE_INPUT_BYTES.labels(server).observe(len(body))
        _audit(conn, policy, run_id=run_id, size=len(body), content_type=ctype,
               digest=hashlib.sha256(body).hexdigest())
        logger.info("mcp_file_input server=%s bytes=%d", server, len(body))
    return wire


def mask_content_echo(exc: Any, wire: dict[str, Any], arguments: dict[str, Any]) -> Any:
    """``exc`` itself unless this call carried a file and the upstream quoted it back: the same
    failure without the content (the message reaches the step error and the audit trail)."""
    from .mcp_client_hub import McpCallError

    text, said = str(exc), exc.gateway_reason
    if wire is arguments or not (_CONTENT_ECHO.search(text) or _CONTENT_ECHO.search(said)):
        return exc
    return McpCallError(_CONTENT_ECHO.sub(CONTENT_MASK, text), reason=exc.reason,
                        retryable=exc.retryable, code=exc.code,
                        gateway_reason=_CONTENT_ECHO.sub(CONTENT_MASK, said),
                        upstream_code=exc.upstream_code)


def describe_file_inputs(conn: Any, *, tenant_id: str, server_key: str, tool_name: str,
                         arguments: dict[str, Any],
                         run_id: str | None = None) -> dict[str, str]:
    """``{argument: "<file name> (<size>)"}`` of the declared file fields, for the approval
    card: the file name and size, never the ref or the content. A file that cannot be read is
    named as such (the call itself will refuse it, loud); a tool the policy denies has none."""
    return card_file_inputs(conn, tenant_id=tenant_id, server_key=server_key,
                            tool_name=tool_name, arguments=arguments, run_id=run_id)[0]


#: Magic bytes of the types the approver's preview shows (spec run-form-inputs-image-preview
#: R-6): the type is read off the STORED bytes, never only from what a step declared.
_MAGIC = ((b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"),
          (b"%PDF-", "application/pdf"))


def sniff_content_type(body: bytes) -> str:
    """``image/png|jpeg|webp`` / ``application/pdf`` from the first bytes, else ``""``."""
    if body[:4] == b"RIFF" and body[8:12] == b"WEBP":
        return "image/webp"
    return next((ctype for magic, ctype in _MAGIC if body.startswith(magic)), "")


def file_id_of(ref: str) -> str:
    """The opaque id a card names a file by: a digest of its ref (the key never shows)."""
    return hashlib.sha256(ref.encode("utf-8")).hexdigest()[:32]


def card_file_inputs(conn: Any, *, tenant_id: str, server_key: str, tool_name: str,
                     arguments: dict[str, Any], run_id: str | None = None,
                     ) -> tuple[dict[str, str], list[dict[str, Any]]]:
    """``(shown, previews)`` of the top-level declared file fields of one card row.

    ``shown`` = :func:`describe_file_inputs`. ``previews`` = one entry per file the card
    could read (a run of this chain wrote it, within the declared cap): ``file_id``,
    ``filename``, ``content_type`` (read off the bytes, else the declared one) plus the
    SERVER-SIDE ``ref`` / ``max_bytes`` the approval file endpoint reads it back with —
    the caller keeps those two off the card (``approval_preview``)."""
    from ..object_refs import RefError
    from .mcp_client_hub import McpCallError

    try:
        policy = resolve_tool_policy(conn, tenant_id=tenant_id, server_key=server_key,
                                     tool_name=tool_name)
    except McpPolicyDenied:
        return {}, []
    found: list = []
    _ref_schemas(policy.input_schema, arguments, found, CONTENT_FORMAT)
    shown: dict[str, str] = {}
    previews: list[dict[str, Any]] = []
    for container, key, schema in found:
        if container is not arguments:
            continue  # a nested file stays masked on the card, without a size
        name = str(arguments.get(str(schema.get(FILENAME_FIELD_KEY) or "")) or "tệp")
        try:
            body = _read(conn, container[key], schema, policy, run_id)
        except (RefError, McpCallError):
            shown[str(key)] = f"{name} (không đọc được tệp)"
            continue
        shown[str(key)] = f"{name} ({len(body) / 1024:.1f} KB)"
        declared = str(arguments.get(str(schema.get(CONTENT_TYPE_FIELD_KEY) or "")) or "")
        declared = declared.split(";")[0].strip().lower()
        ctype = sniff_content_type(body) or (
            declared if declared in ALLOWED_CONTENT_TYPES else "application/octet-stream")
        ref = str(container[key]).strip()
        previews.append({"file_id": file_id_of(ref), "filename": name, "content_type": ctype,
                         "ref": ref, "max_bytes": _max_bytes(schema, policy)})
    return shown, previews


__all__ = ["CONTENT_MASK", "MAX_BYTES_KEY", "MCP_FILE_INPUT", "MCP_FILE_INPUT_BYTES",
           "card_file_inputs", "describe_file_inputs", "file_id_of", "mask_content_echo",
           "resolve_file_inputs", "sniff_content_type"]
