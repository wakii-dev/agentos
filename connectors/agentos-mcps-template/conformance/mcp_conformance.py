"""MCP server conformance checker — the AgentOS MCP server contract (spec mcp-enablement R-9).

Runs against ANY MCP server URL (a type-2 server from this template, a type-1
agentgateway OpenAPI target, or the in-cluster mock) and checks what the platform
relies on: ``tools/list``, tool names, JSON Schemas, read/write annotations, the
projected AgentOS descriptor (``services/runtime/tools/mcp_schema.json``) and the
error shape. Contract text: ``docs/conventions/tool-mcp-protocol.md`` §"MCP server
contract".

Usage::

    python mcp_conformance.py --url http://127.0.0.1:8000/mcp --server-key inside \
        --token-file ./dev-token [--strict] [--probe-writes] \
        [--call 'leave_balance={"employee_id":"e1"}'] [--descriptor-schema PATH] [--json]

Exit code: 0 = no FAIL · 1 = at least one FAIL · 2 = could not run (usage/connection).

Levels: every check is PASS, WARN or FAIL. ``--strict`` turns every WARN into a FAIL;
a server built from the template MUST pass ``--strict``. WARN exists for peers we do
not own (an OpenAPI-generated target carries no annotations; the legacy mock answers
an unknown tool with ``isError``).

Deliberately independent of ``services/runtime/tools/mcp_wire.py`` (a checker that
shared the client under test could not catch the client's own mistakes) and free of
the MCP SDK: stdlib + ``jsonschema`` only, so it runs in this repo's venv, in the
``agentos-mcps`` CI and on a laptop. ``services/tests/test_mcp_conformance_checker.py``
pins the request headers and the label/name projection to the platform's own code.

SAFETY. The checker never calls a tool with VALID arguments unless asked (``--call``).
Its error probe sends arguments that violate the tool's ``inputSchema``; the contract
requires a server to validate before any upstream side effect. Write tools are probed
only with ``--probe-writes`` (never point that at a production system).
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import jsonschema
from contract_checks import (  # sibling module: run as a script or with conformance/ on sys.path
    BIND_KEYWORD,
    BIND_VALUES,
    ERROR_CODES,
    ERROR_META_KEY,
    FAIL,
    PASS,
    PROBE_KEY,
    SERVER_KEY_RE,
    TOOL_NAME_RE,
    WARN,
    Check,
    Report,
    check_tool,
    classify_tool_error,
    classify_unknown_tool,
    invalid_arguments_for,
    label_of,
    project_descriptor,
)


PROTOCOL_VERSION = "2026-07-28"
CLIENT_INFO = {"name": "agentos-mcp-conformance", "version": "1"}
MAX_LIST_PAGES = 50
MAX_BODY_BYTES = 4 * 1024 * 1024


class TransportError(Exception):
    """The server could not be reached / answered nothing parseable (exit 2)."""


# ── wire (pure parts are unit-tested) ─────────────────────────────────────────


def build_request(method: str, params: dict[str, Any], *, request_id: int,
                  token: str | None) -> tuple[dict[str, Any], dict[str, str]]:
    """Body + headers of one stateless 2026-07-28 request (no initialize, no session)."""
    meta = {"io.modelcontextprotocol/protocolVersion": PROTOCOL_VERSION,
            "io.modelcontextprotocol/clientCapabilities": {},
            "io.modelcontextprotocol/clientInfo": dict(CLIENT_INFO)}
    body = {"jsonrpc": "2.0", "id": request_id, "method": method,
            "params": {**params, "_meta": meta}}
    headers = {"Content-Type": "application/json",
               "Accept": "application/json, text/event-stream",
               "MCP-Protocol-Version": PROTOCOL_VERSION, "Mcp-Method": method}
    if params.get("name") is not None:
        headers["Mcp-Name"] = str(params["name"])
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return body, headers


def parse_messages(raw: bytes, content_type: str) -> list[Any]:
    """Every JSON-RPC message in a JSON or SSE body."""
    text = raw.decode("utf-8")
    if content_type.split(";")[0].strip().lower() == "text/event-stream":
        out = []
        for block in text.replace("\r\n", "\n").split("\n\n"):
            data = [ln[5:].lstrip(" ") for ln in block.split("\n") if ln.startswith("data:")]
            if data:
                out.append(json.loads("\n".join(data)))
        return out
    parsed = json.loads(text)
    return parsed if isinstance(parsed, list) else [parsed]


def find_response(messages: list[Any], request_id: Any) -> dict[str, Any] | None:
    for msg in messages:
        if isinstance(msg, dict) and msg.get("id") == request_id and (
                "result" in msg or "error" in msg):
            return msg
    return None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:  # noqa: ARG002
        return None  # a conformant server never redirects an MCP POST


@dataclass
class HttpAnswer:
    status: int
    headers: dict[str, str]
    body: bytes


class Client:
    def __init__(self, url: str, token: str | None, timeout_s: float) -> None:
        self.url, self.token, self.timeout_s = url, token, timeout_s
        self._opener = urllib.request.build_opener(_NoRedirect)

    def post_raw(self, data: bytes, headers: dict[str, str]) -> HttpAnswer:
        req = urllib.request.Request(self.url, data=data, headers=headers, method="POST")
        try:
            with self._opener.open(req, timeout=self.timeout_s) as resp:
                return HttpAnswer(resp.status, {k.lower(): v for k, v in resp.headers.items()},
                                  resp.read(MAX_BODY_BYTES + 1))
        except urllib.error.HTTPError as exc:
            return HttpAnswer(exc.code, {k.lower(): v for k, v in exc.headers.items()},
                              exc.read(MAX_BODY_BYTES + 1))
        except (urllib.error.URLError, OSError) as exc:
            raise TransportError(f"cannot reach {self.url}: {exc}") from exc

    def rpc(self, method: str, params: dict[str, Any], *,
            token: str | None = "__default__") -> tuple[HttpAnswer, dict[str, Any] | None]:
        rid = random.randint(1, 2**31 - 1)  # noqa: S311 - correlation id
        tok = self.token if token == "__default__" else token
        body, headers = build_request(method, params, request_id=rid, token=tok)
        ans = self.post_raw(json.dumps(body).encode("utf-8"), headers)
        if len(ans.body) > MAX_BODY_BYTES:
            raise TransportError(f"{method}: response larger than {MAX_BODY_BYTES} bytes")
        try:
            msgs = parse_messages(ans.body, ans.headers.get("content-type", ""))
        except (ValueError, UnicodeDecodeError):
            return ans, None
        return ans, find_response(msgs, rid)


# ── live run ──────────────────────────────────────────────────────────────────


def _list_tools(client: Client, report: Report) -> list[Any]:
    tools: list[Any] = []
    cursor = None
    for _ in range(MAX_LIST_PAGES):
        ans, resp = client.rpc("tools/list", {"cursor": cursor} if cursor else {})
        if ans.status != 200 or resp is None or "result" not in resp:
            report.add("protocol.tools_list", FAIL,
                       f"tools/list failed: HTTP {ans.status}, body {ans.body[:200]!r}")
            return []
        if "mcp-session-id" in ans.headers:
            report.add("protocol.stateless", WARN,
                       "server issued Mcp-Session-Id; 2026-07-28 servers are stateless")
        page = resp["result"].get("tools")
        if not isinstance(page, list):
            report.add("protocol.tools_list", FAIL, "result.tools is not a list")
            return []
        tools.extend(page)
        cursor = resp["result"].get("nextCursor")
        if not cursor:
            break
    else:
        report.add("protocol.tools_list", FAIL, f"more than {MAX_LIST_PAGES} pages")
        return []
    if not tools:
        report.add("protocol.tools_list", FAIL, "tools/list returned no tools for this caller")
    else:
        report.add("protocol.tools_list", PASS, f"{len(tools)} tools, stateless (no initialize)")
    names = [t.get("name") for t in tools if isinstance(t, dict)]
    dupes = sorted({n for n in names if names.count(n) > 1})
    if dupes:
        report.add("protocol.unique_names", FAIL, f"duplicate tool names: {dupes}")
    return tools


def _check_auth(client: Client, report: Report) -> None:
    ans, _ = client.rpc("tools/list", {}, token=None)
    if ans.status != 401:
        report.add("auth.bearer_required", FAIL,
                   f"request without a bearer got HTTP {ans.status}, expected 401")
    elif "bearer" not in ans.headers.get("www-authenticate", "").lower():
        report.add("auth.bearer_required", WARN, "401 without WWW-Authenticate: Bearer")
    else:
        report.add("auth.bearer_required", PASS, "401 + WWW-Authenticate without a bearer")


def _check_protocol_errors(client: Client, report: Report) -> None:
    _, resp = client.rpc("agentos/conformance-unknown-method", {})
    code = ((resp or {}).get("error") or {}).get("code")
    report.add("error.unknown_method", PASS if code == -32601 else FAIL,
               "JSON-RPC -32601" if code == -32601 else f"expected -32601, got {resp!r:.200}")
    _, headers = build_request("tools/list", {}, request_id=1, token=client.token)
    ans = client.post_raw(b"{not json", headers)
    try:
        msgs = parse_messages(ans.body, ans.headers.get("content-type", ""))
    except (ValueError, UnicodeDecodeError):
        msgs = []
    codes = [((m or {}).get("error") or {}).get("code") for m in msgs if isinstance(m, dict)]
    ok = -32700 in codes or (ans.status == 400 and not msgs)
    report.add("error.parse", PASS if ok else FAIL,
               "malformed JSON rejected" if ok else f"expected -32700, got HTTP {ans.status}")
    _, resp = client.rpc("tools/call", {"name": "agentos_conformance_no_such_tool",
                                        "arguments": {}})
    level, msg = classify_unknown_tool(resp)
    report.add("error.unknown_tool", level, msg)


def _probe_invalid_arguments(client: Client, report: Report, tools: list[Any],
                             probe_writes: bool) -> None:
    for tool in tools:
        if not isinstance(tool, dict) or not isinstance(tool.get("name"), str):
            continue
        name = tool["name"]
        effects, _ = label_of(tool.get("annotations"))
        if effects == "write" and not probe_writes:
            report.add("error.invalid_arguments", PASS, "write tool not probed (no --probe-writes)",
                       name)
            continue
        args = invalid_arguments_for(tool.get("inputSchema"))
        if args is None:
            report.add("error.invalid_arguments", WARN,
                       "cannot build schema-violating arguments (no required, open schema)", name)
            continue
        _, resp = client.rpc("tools/call", {"name": name, "arguments": args})
        level, msg = classify_tool_error(resp, expected_code="invalid_arguments", protocol_ok=True)
        report.add("error.invalid_arguments", level, msg, name)


def _run_samples(client: Client, report: Report, tools: list[Any],
                 samples: dict[str, dict[str, Any]]) -> None:
    by_name = {t.get("name"): t for t in tools if isinstance(t, dict)}
    for name, args in samples.items():
        tool = by_name.get(name)
        if tool is None:
            report.add("call.sample", FAIL, "--call names a tool tools/list did not show", name)
            continue
        _, resp = client.rpc("tools/call", {"name": name, "arguments": args})
        result = (resp or {}).get("result")
        if not isinstance(result, dict) or result.get("isError") is not False:
            report.add("call.sample", FAIL, f"call did not succeed: {resp!r:.300}", name)
            continue
        structured = result.get("structuredContent")
        if not isinstance(structured, dict):
            report.add("call.sample", WARN, "no structuredContent object", name)
            continue
        try:
            jsonschema.validate(structured, tool.get("outputSchema") or {"type": "object"})
        except jsonschema.ValidationError as exc:
            report.add("call.sample", FAIL, f"structuredContent violates outputSchema: "
                                            f"{exc.message}", name)
            continue
        report.add("call.sample", PASS, "structuredContent matches outputSchema", name)


def _gateway_scope(report: Report, server_key: str, tools: list[Any]) -> list[Any]:
    """Behind agentgateway (``prefixMode: always``) one URL lists EVERY target's tools as
    ``<target>_<tool>``. When any tool carries this server's prefix, check only those —
    other targets are not this server — and judge the name without the prefix. Calls
    still use the prefixed name (the gateway routes by it)."""
    prefix = f"{server_key}_"
    mine = [t for t in tools if isinstance(t, dict) and str(t.get("name", "")).startswith(prefix)]
    if not mine:
        return tools
    report.add("protocol.gateway", PASS,
               f"gateway URL: {len(mine)} of {len(tools)} tools belong to {server_key!r}")
    return mine


def run(url: str, *, server_key: str, token: str | None, strict: bool, probe_writes: bool,
        samples: dict[str, dict[str, Any]], descriptor_schema: dict[str, Any] | None,
        check_auth: bool = True, timeout_s: float = 15.0) -> Report:
    report = Report(url=url, strict=strict)
    client = Client(url, token, timeout_s)
    if not SERVER_KEY_RE.match(server_key):
        report.add("server.key", FAIL, f"server key {server_key!r} must match "
                                       f"{SERVER_KEY_RE.pattern} (no '_')")
    if check_auth:
        _check_auth(client, report)
    else:
        report.add("auth.bearer_required", WARN, "skipped (--no-auth-check)")
    if descriptor_schema is None:
        report.add("tool.descriptor", WARN, "mcp_schema.json not found: projection not checked")
    tools = _gateway_scope(report, server_key, _list_tools(client, report))
    for tool in tools:
        name = tool.get("name") if isinstance(tool, dict) else None
        if isinstance(name, str) and name.startswith(f"{server_key}_"):
            tool = {**tool, "name": name[len(server_key) + 1:]}  # the server's own name
        check_tool(report, server_key, tool, descriptor_schema)
    _check_protocol_errors(client, report)
    _probe_invalid_arguments(client, report, tools, probe_writes)
    _run_samples(client, report, tools, samples)
    return report


def find_descriptor_schema(explicit: str | None) -> dict[str, Any] | None:
    """``--descriptor-schema`` › a pinned copy next to this file (the agentos-mcps repo
    vendors ``conformance/mcp_schema.json``) › the agentos source tree."""
    if explicit:
        return json.loads(Path(explicit).read_text(encoding="utf-8"))
    pinned = Path(__file__).with_name("mcp_schema.json")
    if pinned.is_file():
        return json.loads(pinned.read_text(encoding="utf-8"))
    for parent in Path(__file__).resolve().parents:
        cand = parent / "services" / "runtime" / "tools" / "mcp_schema.json"
        if cand.is_file():
            return json.loads(cand.read_text(encoding="utf-8"))
    return None


def _parse_call(spec: str) -> tuple[str, dict[str, Any]]:
    name, sep, raw = spec.partition("=")
    if not sep:
        raise argparse.ArgumentTypeError("--call expects tool='{json}'")
    args = json.loads(raw)
    if not isinstance(args, dict):
        raise argparse.ArgumentTypeError("--call arguments must be a JSON object")
    return name.strip(), args


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="AgentOS MCP server conformance checker (R-9)")
    p.add_argument("--url", required=True, help="the server's MCP endpoint, e.g. http://h:8000/mcp")
    p.add_argument("--server-key", required=True,
                   help="the gateway target / catalog server name (e.g. inside)")
    p.add_argument("--token", help="bearer for the calls (dev/mock tokens only)")
    p.add_argument("--token-file", help="file holding the bearer (preferred over --token)")
    p.add_argument("--strict", action="store_true", help="every WARN is a FAIL")
    p.add_argument("--probe-writes", action="store_true",
                   help="also send schema-violating calls to WRITE tools (never on production)")
    p.add_argument("--no-auth-check", action="store_true",
                   help="skip the 401-without-bearer check (only for a peer behind a proxy)")
    p.add_argument("--call", action="append", default=[], type=_parse_call,
                   help="tool='{json args}': a real call whose result is checked")
    p.add_argument("--descriptor-schema", help="path to mcp_schema.json (auto-found in agentos)")
    p.add_argument("--timeout", type=float, default=15.0)
    p.add_argument("--json", action="store_true", help="machine-readable report")
    a = p.parse_args(argv)
    token = a.token
    if a.token_file:
        token = Path(a.token_file).read_text(encoding="utf-8").strip()
    try:
        report = run(a.url, server_key=a.server_key, token=token, strict=a.strict,
                     probe_writes=a.probe_writes, samples=dict(a.call),
                     descriptor_schema=find_descriptor_schema(a.descriptor_schema),
                     check_auth=not a.no_auth_check, timeout_s=a.timeout)
    except TransportError as exc:
        print(f"ERROR {exc}", file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps({"url": report.url, "strict": report.strict, "failed": report.failed,
                          "checks": [asdict(c) for c in report.checks]}, ensure_ascii=False,
                         indent=2))
    else:
        for c in report.checks:
            print(f"{c.level:4}  {c.id:26} {c.tool or '-':28} {c.message}")
        counts = {lvl: sum(c.level == lvl for c in report.checks) for lvl in (PASS, WARN, FAIL)}
        print(f"\n{counts[PASS]} pass · {counts[WARN]} warn · {counts[FAIL]} fail"
              f"{' (strict)' if report.strict else ''} — {'FAILED' if report.failed else 'OK'}")
    return 1 if report.failed else 0


__all__ = [
    "BIND_KEYWORD", "BIND_VALUES", "ERROR_CODES", "ERROR_META_KEY", "FAIL", "PASS", "PROBE_KEY", "SERVER_KEY_RE",
    "TOOL_NAME_RE", "WARN", "Check", "Client", "Report", "TransportError", "build_request",
    "check_tool", "classify_tool_error", "classify_unknown_tool", "find_descriptor_schema",
    "find_response", "invalid_arguments_for", "label_of", "main", "parse_messages",
    "project_descriptor", "run",
]


if __name__ == "__main__":
    sys.exit(main())
