"""Generic mock MCP servers — the PURE half: catalog, fixtures, state, call logic.

ONE framework serves every internal company system from ``fixtures/<server_key>.json``
(spec mcp-enabler R-3): adding a system is one fixture file + one gateway target, zero
Python. Started as the Inside / SSC mock of Golden 2; the fixture shape is unchanged.

Why this half imports nothing
=============================
``mcp 2.3.0`` requires ``sse-starlette>=3.0`` → ``starlette>=0.49``, while the
services image pins ``starlette<0.39`` for ``fastapi 0.115.2``. The SDK therefore
cannot be installed into the main virtualenv, and lives only in this mock's own
container (``requirements.txt`` next to this file, mirroring how
``tools/llm_sim`` keeps its closure out of the services image).

So the module is split:

* **this file** — pure Python + stdlib: reads the tracked fixture JSON, renders the
  tool descriptors, holds the per-server call counters / fixture mode / idempotency
  map / write ledger, and runs one call (``run_call``). Importable from
  ``services/tests`` with no SDK present, so the contract tests exercise the SAME code
  the server runs.
* **``contract.py``** — the fixture contract check + MCP wire projection (pure too).
* **``server.py``** — imports the SDK and wraps all of this into ``Tool`` /
  ``ListToolsResult`` / ``CallToolResult``, plus the plain-HTTP routes; ``--server all``
  serves every fixture from one process.

The fixture JSON is the contract
================================
``fixtures/*.json`` carries, per tool: the JSON Schemas, ``effects``,
``delegation_level``, the idempotency class, and the canned outputs. All of it is
SYNTHETIC (no real names, phones, order codes or HR text) — stand-ins until the
company systems' real metadata lands (mcp-enabler OQ-1). A real type-2 server copies
the same file as its ``catalog.json`` (R-2).
"""
from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .contract import (
    credential_headers,
    declares_audit_ref,
    missing_credential,
    validate_fixture,
    wire_tool,
)
from .records import RecordError, check_records
from .records import answer as record_answer

FIXTURE_DIR = Path(__file__).parent / "fixtures"

#: Fixture mode meaning "use the normal canned answer".
DEFAULT_MODE = "default"

#: The descriptor fields an MCP ``Tool`` carries. Kept explicit (rather than
#: "everything in the JSON") so the catalogue the mock PUBLISHES is exactly the
#: MCP surface, and our extra governance fields (effects / delegation_level /
#: idempotency / fixtures) stay out of it. Verified against the real SDK
#: 2026-10-16: ``Tool.model_fields`` includes ``input_schema`` + ``output_schema``
#: in snake_case.
_DESCRIPTOR_FIELDS = ("name", "description", "input_schema", "output_schema")

#: The governance metadata the SEED copies into ``mcp_server_tools`` alongside the
#: schemas. Not part of the MCP descriptor.
_POLICY_FIELDS = ("effects", "delegation_level", "idempotency")

_lock = threading.RLock()


class MockFixtureError(Exception):
    """A malformed/unknown fixture — raised loudly so a broken mock cannot pass
    itself off as a working upstream (which would make a golden run green for the
    wrong reason)."""


def _fixture_path(server_key: str) -> Path:
    """Resolve ``server_key`` to its fixture file, refusing anything that is not a
    bare identifier.

    ``server_key`` reaches this function from an HTTP path segment, so the
    traversal guard is not theoretical: a bare-name check plus ``Path.name``
    means ``../../etc/passwd`` can never become a read.
    """
    key = (server_key or "").strip()
    if not key.replace("_", "").replace("-", "").isalnum():
        raise MockFixtureError(f"invalid server key {server_key!r}")
    path = FIXTURE_DIR / Path(f"{key}.json").name
    if not path.is_file():
        raise MockFixtureError(f"no fixture for server {key!r}")
    return path


def load_fixture(server_key: str) -> dict[str, Any]:
    """The tracked fixture for one mock server. Read fresh each call — the file is
    tiny and a mock that re-reads is easier to reason about than one with a cache
    to invalidate."""
    try:
        data = json.loads(_fixture_path(server_key).read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise MockFixtureError(f"fixture {server_key!r} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("tools"), list):
        raise MockFixtureError(f"fixture {server_key!r} must be an object with 'tools'")
    return data


def credential_refusal(server_key: str, headers: Any) -> str | None:
    """The refusal message for a ``tools/call`` that lacks the server's declared owner
    credential header (``contract.CREDENTIAL_HEADERS_KEY``), or ``None`` to proceed.
    Checked by BOTH transports before ``run_call``, so a refused call never counts."""
    return missing_credential(credential_headers(load_fixture(server_key)), headers)


def server_keys() -> tuple[str, ...]:
    """Every mock server that has a fixture (sorted, so output is stable)."""
    return tuple(sorted(p.stem for p in FIXTURE_DIR.glob("*.json")))


def _tool_entry(server_key: str, tool_name: str) -> dict[str, Any]:
    for tool in load_fixture(server_key)["tools"]:
        if tool.get("name") == tool_name:
            return tool
    raise MockFixtureError(f"server {server_key!r} has no tool {tool_name!r}")


def tool_descriptors(server_key: str) -> list[dict[str, Any]]:
    """The MCP descriptors this server publishes — i.e. exactly what
    ``list_tools`` returns, as plain dicts.

    ``server.py`` turns each dict into a ``Tool(**d)``, so testing THIS is testing
    what the server serves, not a parallel copy of it. Order follows the fixture
    file so a deep-equal against the DB snapshot is order-stable.
    """
    out: list[dict[str, Any]] = []
    for tool in load_fixture(server_key)["tools"]:
        missing = [f for f in _DESCRIPTOR_FIELDS if f not in tool]
        if missing:
            raise MockFixtureError(
                f"tool {tool.get('name')!r} of {server_key!r} is missing {missing}")
        out.append({field: tool[field] for field in _DESCRIPTOR_FIELDS})
    return out


def seed_rows(server_key: str) -> list[dict[str, Any]]:
    """Descriptor + governance metadata per tool — the rows the seed writes into
    ``mcp_server_tools``. One function so "what the mock serves" and "what the
    registry allows" are generated from one file."""
    rows: list[dict[str, Any]] = []
    for tool, descriptor in zip(
        load_fixture(server_key)["tools"], tool_descriptors(server_key), strict=True
    ):
        missing = [f for f in _POLICY_FIELDS if f not in tool]
        if missing:
            raise MockFixtureError(
                f"tool {tool.get('name')!r} of {server_key!r} is missing {missing}")
        rows.append({**descriptor, **{f: tool[f] for f in _POLICY_FIELDS}})
    return rows


class MockState:
    """Call counters, fixture modes, the idempotency map and the write ledger of ONE server.

    In-memory on purpose: the manifest runs ONE replica, and a mock that forgot
    its counters across a restart is easier to debug than one with a datastore.
    ``/__stats`` and ``/__fixture`` read and drive this. ``--server all`` keeps one
    instance per server, so ``/<server>/__reset`` never clears another server's
    counters. ``server_key`` (optional) makes ``set_mode`` refuse another server's tool.
    """

    def __init__(self, server_key: str | None = None) -> None:
        self.server_key = server_key
        self._calls: dict[str, int] = {}
        #: D-4: the same counters per platform run (``X-AgentOS-Run``), so a golden case
        #: attributes the calls of ITS run and of its detached hand-off children apart
        self._calls_by_run: dict[str, dict[str, int]] = {}
        self._modes: dict[str, str] = {}
        self._idempotent: dict[tuple[str | None, str], dict[str, Any]] = {}
        self._audit: dict[tuple[str | None, str], str] = {}
        self._writes: list[dict[str, Any]] = []
        self._records: list[dict[str, Any]] = []

    # ── counters ─────────────────────────────────────────────────────────────
    def record_call(self, server_key: str, tool_name: str, run_id: str | None = None) -> int:
        """Count one call that actually reached the tool body. A request that is
        short-circuited by ``Idempotency-Key`` must NOT be counted — that is the
        whole assertion of golden step b14 ("counter +0"). ``run_id`` (the platform's
        ``X-AgentOS-Run``) also counts it for that run; no run ⇒ the ``""`` bucket."""
        with _lock:
            key = f"{server_key}.{tool_name}"
            self._calls[key] = self._calls.get(key, 0) + 1
            bucket = self._calls_by_run.setdefault(run_id or "", {})
            bucket[key] = bucket.get(key, 0) + 1
            return self._calls[key]

    def stats(self) -> dict[str, Any]:
        with _lock:
            return {
                "calls": dict(self._calls),
                "calls_by_run": {r: dict(c) for r, c in self._calls_by_run.items()},
                "modes": dict(self._modes),
                "idempotency_keys": sorted({k for _, k in self._idempotent}),
                "writes": [dict(w) for w in self._writes],
                "records": len(self._records),
            }

    def reset(self) -> None:
        with _lock:
            self._calls.clear()
            self._calls_by_run.clear()
            self._modes.clear()
            self._idempotent.clear()
            self._audit.clear()
            self._writes.clear()
            self._records.clear()

    # ── seeded records (records.py) ──────────────────────────────────────────
    def seed_records(self, records: Any) -> int:
        """Append validated records of THIS server (``POST /__records``); ``reset`` clears."""
        if self.server_key is None:
            raise MockFixtureError("records need a server-scoped state")
        try:
            checked = check_records(load_fixture(self.server_key), records)
        except RecordError as exc:
            raise MockFixtureError(str(exc)) from exc
        with _lock:
            self._records.extend(checked)
            return len(self._records)

    def records(self) -> list[dict[str, Any]]:
        with _lock:
            return list(self._records)

    # ── write ledger ─────────────────────────────────────────────────────────
    def record_write(self, qualified_tool: str, *, keyed: bool,
                     arguments: dict[str, Any] | None = None,
                     run_id: str | None = None) -> str:
        """Append one mutation and return its ``audit_ref`` (deterministic per process).

        Only a WRITE tool that really ran reaches this: a replay and every read —
        including a ``check_*`` dry run — never does, so ``stats()["writes"]`` is
        exactly the list of side effects the mock would have caused upstream.
        """
        with _lock:
            ref = f"AUD-MOCK-{qualified_tool.replace('.', '-')}-{len(self._writes) + 1:06d}"
            self._writes.append({"tool": qualified_tool, "audit_ref": ref,
                                 "idempotency_key": keyed, "run_id": run_id or "",
                                 "arguments": dict(arguments or {})})
            return ref

    # ── fixture mode ─────────────────────────────────────────────────────────
    def set_mode(self, qualified_tool: str, mode: str) -> None:
        """Point ``"<server>.<tool>"`` at a named fixture (e.g. ``__negative__``).

        The mode must EXIST in the fixture: a typo would otherwise silently leave
        the happy-path answer in place and make a negative-branch test pass while
        testing nothing.
        """
        server_key, _, tool_name = qualified_tool.partition(".")
        if self.server_key is not None and server_key != self.server_key:
            raise MockFixtureError(
                f"{qualified_tool!r} is not a tool of server {self.server_key!r}")
        entry = _tool_entry(server_key, tool_name)
        if mode not in (entry.get("fixtures") or {}):
            raise MockFixtureError(
                f"tool {qualified_tool!r} has no fixture mode {mode!r} "
                f"(have: {sorted((entry.get('fixtures') or {}))})")
        with _lock:
            self._modes[qualified_tool] = mode

    def mode_of(self, qualified_tool: str) -> str:
        with _lock:
            return self._modes.get(qualified_tool, DEFAULT_MODE)

    # ── idempotency ──────────────────────────────────────────────────────────
    def replay(self, idempotency_key: str | None,
               tool: str | None = None) -> dict[str, Any] | None:
        """The output previously returned for this key (of this tool), if any.

        Scoped by tool: a key a client reuses for ANOTHER tool must not return the
        first tool's answer (it would have the wrong shape)."""
        if not idempotency_key:
            return None
        with _lock:
            stored = self._idempotent.get((tool, idempotency_key))
            return dict(stored) if stored is not None else None

    def remember(self, idempotency_key: str | None, output: dict[str, Any],
                 tool: str | None = None, audit_ref: str | None = None) -> None:
        if not idempotency_key:
            return
        with _lock:
            self._idempotent.setdefault((tool, idempotency_key), dict(output))
            if audit_ref is not None:
                self._audit.setdefault((tool, idempotency_key), audit_ref)

    def audit_ref_of(self, idempotency_key: str | None, tool: str) -> str | None:
        if not idempotency_key:
            return None
        with _lock:
            return self._audit.get((tool, idempotency_key))


@dataclass(frozen=True)
class CallOutcome:
    """What one tool call produced. ``audit_ref`` is set for every WRITE (also on a replay,
    where it is the ORIGINAL write's ref) and is ``None`` for a read."""

    output: dict[str, Any]
    replayed: bool
    audit_ref: str | None


#: Placeholder of the CALLER's tenant in a fixture ref (``minio://mock/tenants/{tenant}/mcp/
#: <server>/…``): the platform reads a ref only under the run's tenant prefix (S2b).
TENANT_PLACEHOLDER = "{tenant}"


def render_tenant(value: Any, tenant: str | None) -> Any:
    """``value`` with every ``{tenant}`` replaced by the caller's tenant (``X-AgentOS-Tenant``).

    No tenant ⇒ unchanged: the placeholder stays, so a platform read of that ref fails
    closed (never a guessed tenant)."""
    if (not isinstance(tenant, str) or not tenant or "/" in tenant or "\\" in tenant
            or tenant in {".", ".."}):
        return value
    if isinstance(value, str):
        return value.replace(TENANT_PLACEHOLDER, tenant)
    if isinstance(value, list):
        return [render_tenant(v, tenant) for v in value]
    if isinstance(value, dict):
        return {k: render_tenant(v, tenant) for k, v in value.items()}
    return value


def run_call(
    state: MockState, server_key: str, tool_name: str, arguments: dict[str, Any], *,
    idempotency_key: str | None, tenant: str | None = None, run_id: str | None = None,
) -> CallOutcome:
    """Validate → (write: maybe replay) → canned output → (write: ledger + audit_ref).

    The ONE call path of every transport (``/mcp`` and ``/tools/{tool}``), so they can
    never answer differently.

    * Reads (incl. ``check_*`` dry runs) never touch the idempotency map or the write
      ledger — they mutate nothing; only the call counter moves.
    * A write with an ``Idempotency-Key`` already answered FOR THIS TOOL replays the
      first answer: the counter is NOT bumped and no second ledger entry is written
      (golden step b14: "same ticket_id, counter +0").
    * Every write that runs gets an ``audit_ref``. When the tool's own output contract
      declares ``audit_ref``, it is written into the output; it is always returned on
      the outcome so the transport can expose it (``_meta`` / header).
    """
    validate_arguments(server_key, tool_name, arguments)
    entry = _tool_entry(server_key, tool_name)
    qualified = f"{server_key}.{tool_name}"
    if entry.get("serves_files") is True:  # AD-S5-2: the bytes behind this server's refs
        output = served_file(server_key, str(arguments.get("ref") or ""), tenant)
        state.record_call(server_key, tool_name, run_id)
        return CallOutcome(output, False, None)
    write = entry.get("effects") == "write"
    if write:
        replayed = state.replay(idempotency_key, tool=qualified)
        if replayed is not None:
            return CallOutcome(replayed, True, state.audit_ref_of(idempotency_key, qualified))
    output = render_tenant(
        resolve_output(server_key, tool_name, arguments, mode=state.mode_of(qualified),
                       records=state.records()), tenant)
    state.record_call(server_key, tool_name, run_id)
    if not write:
        return CallOutcome(output, False, None)
    audit_ref = state.record_write(qualified, keyed=bool(idempotency_key), arguments=arguments,
                                   run_id=run_id)
    if declares_audit_ref(entry):
        output["audit_ref"] = audit_ref
    state.remember(idempotency_key, output, tool=qualified, audit_ref=audit_ref)
    return CallOutcome(output, False, audit_ref)


#: Synthetic files behind the fixtures' ``minio://mock/tenants/{tenant}/mcp/<server>/…`` refs
#: (``files/<server>/<rest>``) — served by a ``serves_files`` tool (``download_file``).
FILES_DIR = Path(__file__).parent / "files"
MOCK_REF_PREFIX = "minio://mock/tenants/"
_CONTENT_TYPES = {".csv": "text/csv", ".pdf": "application/pdf", ".png": "image/png",
                  ".md": "text/markdown", ".eml": "message/rfc822", ".txt": "text/plain",
                  ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}


def served_file(server_key: str, ref: str, tenant: str | None) -> dict[str, Any]:
    """``{content_base64, content_type, size_bytes}`` of one of THIS server's refs.

    Fail loud (:class:`MockFixtureError`) on a ref of another server/tenant, a traversal
    segment, or a file the mock does not have — never an empty answer."""
    import base64

    rest = ref[len(MOCK_REF_PREFIX):] if ref.startswith(MOCK_REF_PREFIX) else ""
    parts = rest.split("/")
    if (len(parts) < 4 or parts[1:3] != ["mcp", server_key]
            or (tenant and parts[0] != tenant)
            or any(p in ("", ".", "..") or "\\" in p for p in parts)):
        raise MockFixtureError(f"{server_key}: no such file ref {ref!r}")
    path = FILES_DIR / server_key / "/".join(parts[3:])
    if not path.is_file():
        raise MockFixtureError(f"{server_key}: no such file ref {ref!r}")
    body = path.read_bytes()
    return {"content_base64": base64.b64encode(body).decode("ascii"),
            "content_type": _CONTENT_TYPES.get(path.suffix.lower(), "application/octet-stream"),
            "size_bytes": len(body)}


def wire_tools(server_key: str) -> list[dict[str, Any]]:
    """The tools exactly as ``tools/list`` serves them on the MCP wire (camelCase +
    explicit annotations) — what the conformance checker judges."""
    return [wire_tool(t) for t in load_fixture(server_key)["tools"]]


def validate_server(server_key: str) -> None:
    """Fail loud (``contract.FixtureContractError``) on any contract break of one fixture."""
    validate_fixture(load_fixture(server_key), expected_key=server_key)


def resolve_output(
    server_key: str, tool_name: str, arguments: dict[str, Any], *, mode: str = DEFAULT_MODE,
    records: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """The canned output for one call.

    Precedence, most specific first:

    1. an explicitly set fixture ``mode`` (``/__fixture``) — the operator asked for
       this branch, so it wins over any argument-derived answer;
    2. ``fixture_overrides[arguments[fixture_by_argument]]`` — per-employee answers;
    3. ``fixtures['default']``.

    A tool whose fixture declares neither a matching mode nor a default is an
    error, not an empty object: returning ``{}`` would fail the caller's
    ``output_schema`` validation with a confusing message instead of naming the
    real problem (an incomplete fixture).
    """
    entry = _tool_entry(server_key, tool_name)
    fixtures = entry.get("fixtures") or {}
    if mode != DEFAULT_MODE:
        if mode not in fixtures:
            raise MockFixtureError(
                f"tool {server_key}.{tool_name} has no fixture mode {mode!r}")
        return dict(fixtures[mode])
    try:  # 2. seeded records (records.py) — nothing seeded ⇒ None, unchanged behaviour
        seeded = record_answer(entry, arguments, records or [])
    except RecordError as exc:
        raise MockFixtureError(str(exc)) from exc
    if seeded is not None:
        return seeded
    by_argument = entry.get("fixture_by_argument")
    if by_argument:
        selector = arguments.get(by_argument)
        override = (entry.get("fixture_overrides") or {}).get(selector)
        if override is not None:
            return dict(override)
    if DEFAULT_MODE not in fixtures:
        raise MockFixtureError(
            f"tool {server_key}.{tool_name} has no 'default' fixture")
    return dict(fixtures[DEFAULT_MODE])


def validate_arguments(server_key: str, tool_name: str, arguments: dict[str, Any]) -> None:
    """Validate a call's arguments against the published ``input_schema``.

    The mock validates too, deliberately. MCP SDK v2 dropped automatic jsonschema
    validation (Context7-verified 2026-10-16), and a mock that accepts anything
    would hide a real contract break: the platform could ship a wrong argument
    shape and every golden run would still pass.
    """
    import jsonschema

    entry = _tool_entry(server_key, tool_name)
    jsonschema.validate(arguments, entry["input_schema"])


__all__ = [
    "DEFAULT_MODE",
    "FIXTURE_DIR",
    "CallOutcome",
    "MockFixtureError",
    "MockState",
    "credential_refusal",
    "load_fixture",
    "resolve_output",
    "run_call",
    "seed_rows",
    "server_keys",
    "tool_descriptors",
    "validate_arguments",
    "validate_server",
    "wire_tools",
]
