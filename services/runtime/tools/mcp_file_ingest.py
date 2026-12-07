"""Generic ingest of system files into the platform object store (AD-S5-2, OQ-E4-2).

Harness component (rules.md §0): **Tool** (the catalog contract says which output field is
a file) + **Security** (size / zip-bomb / content-type / tenant guards before a byte is
stored) + **Observability** (metric + audit per file).

A tool may answer with a REF to a file that lives in ITS system (``minio://mock/…`` on the
mock; a document store upstream). The platform reads files only from its own bucket under
the run's tenant (``object_refs``), so such a ref could never reach the next step. The
contract declares the field — a string schema with ``"format": "agentos-object-ref"`` and
``"x-agentos-download-tool": "<tool>"`` (the read tool of the SAME server that returns
``{content_base64, content_type, size_bytes}``). Before the output leaves the hub, every
declared ref that is not already a platform ref of the tenant is:

1. fetched through the ONE call path (``mcp_client_hub.call_tool`` → policy, schema, the
   usage's identity, the MCP gateway — the only egress), never a second HTTP client;
2. checked: decoded size streamed in chunks against :data:`INGEST_MAX_BYTES` (the
   declared ``size_bytes`` is not trusted), content type in :data:`ALLOWED_CONTENT_TYPES`,
   a zip container (xlsx/docx) bounded in total uncompressed size and ratio (zip bomb) —
   except a password-protected OOXML file, a CFB container with ``EncryptionInfo`` +
   ``EncryptedPackage`` (``office_container.is_encrypted_ooxml``, spec file-password-check
   R-4), which has nothing to unzip; any other CFB declared as OOXML is still refused;
3. stored under ``tenants/<tenant>/mcp/<server>/ingest/<run>/<sha256>/<name>`` through the
   shared S3 client factory (fail loud), audited (``mcp.file.ingested``, no key/content)
   and counted (``agentos_mcp_file_ingest_total``);
4. replaced in the output by ``minio://<platform bucket>/<key>`` — what ``read_ref`` reads.

A declared ref with no download tool, or any failed guard, refuses the call (fail loud):
the next step would otherwise fail later on a ref it can never read.

INLINE CONTENT (a read tool that answers the file itself, e.g. ``jira-files.
jira_get_attachment``: ``{filename, mime_type, encoding, base64}``) — the contract declares
the base64 field ``"format": "agentos-object-content"`` with
``"x-agentos-content-type-field"`` (and optionally ``"x-agentos-filename-field"``) naming
SIBLING fields of the same object. The same guards (2) and store/audit/metric (3) apply and
the field is replaced by the platform ref (4): the raw base64 never leaves the hub, and
``read_ref`` gets a file name with its extension. ``null`` content (a text file answered in
``text``, a truncated binary) is left as is. No second call, no second server involved.
"""
from __future__ import annotations

import base64
import binascii
import copy
import hashlib
import io
import json
import logging
import re
import zipfile
from collections.abc import Awaitable, Callable
from typing import Any

from prometheus_client import Counter, Histogram

logger = logging.getLogger("agentos.runtime.tools.mcp_file_ingest")

REF_FORMAT = "agentos-object-ref"
DOWNLOAD_TOOL_KEY = "x-agentos-download-tool"
CONTENT_FORMAT = "agentos-object-content"
CONTENT_TYPE_FIELD_KEY = "x-agentos-content-type-field"
FILENAME_FIELD_KEY = "x-agentos-filename-field"
#: Largest file one ref may bring in. The download answer is base64 inside one MCP
#: response capped at ``mcp_client_hub.MCP_RESPONSE_MAX_BYTES`` (4 MiB) ⇒ ≤ 3 MiB of file.
INGEST_MAX_BYTES = 3 * 1024 * 1024
#: Zip containers (xlsx/docx): total uncompressed size and compression ratio bounds.
ZIP_MAX_UNCOMPRESSED = 50 * 1024 * 1024
ZIP_MAX_RATIO = 100
_CHUNK = 64 * 1024  # base64 chars decoded per step (a multiple of 4)
ALLOWED_CONTENT_TYPES = frozenset({
    "text/csv", "text/plain", "text/markdown", "application/json", "application/pdf",
    "image/png", "image/jpeg", "message/rfc822", "application/vnd.ms-excel",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
})
_ZIP_TYPES = frozenset({
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
})
_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")

MCP_FILE_INGEST = Counter("agentos_mcp_file_ingest_total",
                          "System files brought into the platform object store",
                          ["server", "outcome"])
MCP_FILE_INGEST_BYTES = Histogram("agentos_mcp_file_ingest_bytes",
                                  "Size of an ingested system file", ["server"],
                                  buckets=(1e3, 1e4, 1e5, 1e6, 3e6))

#: ``fetch(download_tool, arguments) -> output`` — the hub's own call path.
Fetch = Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]


def _ref_schemas(schema: Any, value: Any, out: list, fmt: str = REF_FORMAT) -> None:
    """``(container, key, schema)`` of every value in ``value`` declared with ``fmt``."""
    if not isinstance(schema, dict):
        return
    if isinstance(value, dict):
        for key, item in value.items():
            child = (schema.get("properties") or {}).get(key)
            if isinstance(child, dict) and child.get("format") == fmt:
                out.append((value, key, child))
            else:
                _ref_schemas(child, item, out, fmt)
    elif isinstance(value, list):
        child = schema.get("items")
        for index, item in enumerate(value):
            if isinstance(child, dict) and child.get("format") == fmt:
                out.append((value, index, child))
            else:
                _ref_schemas(child, item, out, fmt)


def declared_download_tools(output_schema: Any) -> set[str]:
    """The download tools an output schema names (seeding allows them with the tool)."""
    found: set[str] = set()

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if node.get("format") == REF_FORMAT and node.get(DOWNLOAD_TOOL_KEY):
                found.add(str(node[DOWNLOAD_TOOL_KEY]))
            for item in node.values():
                walk(item)
        elif isinstance(node, list):
            for item in node:
                walk(item)
    walk(output_schema)
    return found


def _is_platform_ref(ref: str, tenant_id: str) -> bool:
    from services.api.config import get_s3_bucket
    from services.infra.object_key_scope import is_tenant_scoped_key

    from ..object_refs import RefError, parse_ref

    try:
        bucket, key = parse_ref(ref)
    except RefError:
        return False
    return bucket == get_s3_bucket() and is_tenant_scoped_key(key, tenant_id)


def _decode_bounded(text: Any, server: str) -> bytes:
    """Decode base64 chunk by chunk; refuse as soon as the bytes pass the cap."""
    from .mcp_client_hub import McpCallError

    if not isinstance(text, str) or not text:
        raise McpCallError(f"{server}: tệp tải về rỗng.", reason="schema")
    out = io.BytesIO()
    compact = "".join(text.split())
    for start in range(0, len(compact), _CHUNK):
        try:
            out.write(base64.b64decode(compact[start:start + _CHUNK], validate=True))
        except (binascii.Error, ValueError) as exc:
            raise McpCallError(f"{server}: tệp tải về không phải base64 hợp lệ.",
                               reason="schema") from exc
        if out.tell() > INGEST_MAX_BYTES:
            raise McpCallError(f"{server}: tệp vượt giới hạn {INGEST_MAX_BYTES} byte.",
                               reason="schema")
    return out.getvalue()


def _check_zip(body: bytes, server: str) -> None:
    from ..office_container import is_encrypted_ooxml
    from .mcp_client_hub import McpCallError

    if is_encrypted_ooxml(body):
        return  # a password-protected OOXML file: a CFB wrapper, nothing to unzip (R-4)
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            total = sum(info.file_size for info in archive.infolist())
    except zipfile.BadZipFile as exc:
        raise McpCallError(f"{server}: tệp nén hỏng.", reason="schema") from exc
    if total > ZIP_MAX_UNCOMPRESSED or total > ZIP_MAX_RATIO * max(len(body), 1):
        raise McpCallError(f"{server}: tệp nén giải ra quá lớn (nghi zip bomb).",
                           reason="schema")


def _store(tenant_id: str, server: str, run_id: str | None, name: str, body: bytes,
           content_type: str) -> str:
    from services.api.config import get_s3_bucket
    from services.infra.object_key_scope import tenant_key_prefix
    from services.infra.s3_client import get_s3_client

    from .mcp_client_hub import McpCallError

    digest = hashlib.sha256(body).hexdigest()
    name = _SAFE_NAME.sub("-", name).strip(".-")[:120] or "file"
    run = _SAFE_NAME.sub("-", str(run_id or "call"))[:80]
    key = f"{tenant_key_prefix(tenant_id, 'mcp', server)}ingest/{run}/{digest[:16]}/{name}"
    try:
        get_s3_client().put_object(Bucket=get_s3_bucket(), Key=key, Body=body,
                                   ContentType=content_type)
    except Exception as exc:  # noqa: BLE001 — fail loud with OUR type (no key in the text)
        raise McpCallError(f"{server}: không lưu được tệp vào kho đối tượng "
                           f"({type(exc).__name__}).", reason="http") from exc
    return f"minio://{get_s3_bucket()}/{key}"


def _audit(conn: Any, *, tenant_id: str, run_id: str | None, server: str, tool: str,
           download_tool: str, size: int, content_type: str, digest: str) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO audit_events (run_id, actor, event_type, payload_json, created_at, "
            "tenant_id) VALUES (%s, 'system:mcp_file_ingest', 'mcp.file.ingested', "
            "%s::jsonb, NOW(), %s)",
            (run_id, json.dumps({"server": server, "tool": tool, "download_tool": download_tool,
                                 "size_bytes": size, "content_type": content_type,
                                 "sha256": digest}), tenant_id))


def hub_fetch(conn: Any, *, tenant_id: str, server_key: str, **call: Any) -> Fetch:
    """The download call through the hub's own door (policy → schema → the usage's
    identity → gateway), as a READ; ``call`` = the outer call's identity + usage."""
    async def fetch(tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        from .mcp_client_hub import call_tool

        outcome = await call_tool(conn, tenant_id=tenant_id, server_key=server_key,
                                  tool_name=tool, arguments=arguments,
                                  compiled_effects="read", **call)
        return dict(outcome.output)
    return fetch


def _bring_in(conn: Any, policy: Any, *, run_id: str | None, name: str,
              content_b64: Any, content_type: Any, via: str) -> str:
    """Guard (type, streamed size, zip) → store → audit → meter; returns the platform ref."""
    from .mcp_client_hub import McpCallError

    server = policy.server_key
    try:
        ctype = str(content_type or "").split(";")[0].strip().lower()
        if ctype not in ALLOWED_CONTENT_TYPES:
            raise McpCallError(f"{server}: kiểu tệp {ctype or '?'} không được nhận.",
                               reason="schema")
        body = _decode_bounded(content_b64, server)
        if ctype in _ZIP_TYPES:
            _check_zip(body, server)
        ref = _store(policy.tenant_id, server, run_id, name, body, ctype)
    except McpCallError as exc:
        MCP_FILE_INGEST.labels(server, exc.reason).inc()
        raise
    MCP_FILE_INGEST.labels(server, "ok").inc()
    MCP_FILE_INGEST_BYTES.labels(server).observe(len(body))
    _audit(conn, tenant_id=policy.tenant_id, run_id=run_id, server=server,
           tool=policy.tool_name, download_tool=via, size=len(body),
           content_type=ctype, digest=hashlib.sha256(body).hexdigest())
    logger.info("mcp_file_ingest server=%s bytes=%d", server, len(body))
    return ref


def _inline_contents(conn: Any, policy: Any, out: dict[str, Any], run_id: str | None) -> None:
    """Declared inline base64 content → platform ref, in place (see module: INLINE)."""
    from .mcp_client_hub import McpCallError

    found: list = []
    _ref_schemas(policy.output_schema, out, found, CONTENT_FORMAT)
    for container, key, schema in found:
        content = container[key]
        if content is None or (isinstance(content, str)
                               and _is_platform_ref(content, policy.tenant_id)):
            continue
        type_field = str(schema.get(CONTENT_TYPE_FIELD_KEY) or "")
        if not isinstance(container, dict) or not type_field:
            MCP_FILE_INGEST.labels(policy.server_key, "schema").inc()
            raise McpCallError(f"{policy.server_key}.{policy.tool_name}: nội dung tệp khai "
                               "trong hợp đồng thiếu trường kiểu tệp.", reason="schema")
        name = container.get(str(schema.get(FILENAME_FIELD_KEY) or "")) or str(key)
        container[key] = _bring_in(conn, policy, run_id=run_id, name=str(name),
                                   content_b64=content, content_type=container.get(type_field),
                                   via=policy.tool_name)


async def ingest_file_refs(conn: Any, policy: Any, output: dict[str, Any], *, fetch: Fetch,
                           run_id: str | None) -> dict[str, Any]:
    """``output`` with every declared foreign ref, and every declared inline file content,
    replaced by a platform ref (see module)."""
    from ..object_refs import filename_of
    from .mcp_client_hub import McpCallError

    found: list = []
    _ref_schemas(policy.output_schema, output, found)
    _ref_schemas(policy.output_schema, output, found, CONTENT_FORMAT)
    if not found:
        return output
    out = copy.deepcopy(output)
    _inline_contents(conn, policy, out, run_id)
    found = []
    _ref_schemas(policy.output_schema, out, found)
    server = policy.server_key
    for container, key, schema in found:
        ref = container[key]
        if not isinstance(ref, str) or _is_platform_ref(ref, policy.tenant_id):
            continue
        tool = str(schema.get(DOWNLOAD_TOOL_KEY) or "")
        try:
            if not tool:
                raise McpCallError(f"{server}.{policy.tool_name}: trả về tham chiếu tệp nhưng "
                                   "hợp đồng không khai công cụ tải tệp.", reason="schema")
            answer = await fetch(tool, {"ref": ref})
        except McpCallError as exc:
            MCP_FILE_INGEST.labels(server, exc.reason).inc()
            raise
        container[key] = _bring_in(conn, policy, run_id=run_id, name=filename_of(ref),
                                   content_b64=answer.get("content_base64"),
                                   content_type=answer.get("content_type"), via=tool)
    return out


__all__ = [
    "ALLOWED_CONTENT_TYPES", "CONTENT_FORMAT", "CONTENT_TYPE_FIELD_KEY", "DOWNLOAD_TOOL_KEY",
    "FILENAME_FIELD_KEY", "INGEST_MAX_BYTES", "MCP_FILE_INGEST", "REF_FORMAT", "ZIP_MAX_RATIO",
    "ZIP_MAX_UNCOMPRESSED", "declared_download_tools", "hub_fetch", "ingest_file_refs",
]
