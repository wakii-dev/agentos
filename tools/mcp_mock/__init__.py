"""Mock MCP servers (Inside / SSC) — the PURE half: catalog, fixtures, state.

Why this half imports nothing
=============================
``mcp 2.3.0`` requires ``sse-starlette>=3.0`` → ``starlette>=0.49``, while the
services image pins ``starlette<0.39`` for ``fastapi 0.115.2``. The SDK therefore
cannot be installed into the main virtualenv, and lives only in this mock's own
container (``requirements.txt`` next to this file, mirroring how
``tools/llm_sim`` keeps its closure out of the services image).

So the module is split:

* **this file** — pure Python + stdlib: reads the tracked fixture JSON, renders the
  tool descriptors, and holds the per-process call counters / fixture mode /
  idempotency map. Importable from ``services/tests`` with no SDK present, which
  is what lets ``test_mcp_mock_contract.py`` deep-equal the descriptors the mock
  SERVES against the schemas the seed WRITES into ``mcp_server_tools``.
* **``server.py``** — imports the SDK and wraps these descriptors into
  ``Tool`` / ``ListToolsResult`` / ``CallToolResult``, plus the plain-HTTP routes.

Both read the SAME fixture file, so there is no second copy of a schema to drift.

The fixture JSON is the contract
================================
``fixtures/{inside,ssc}.json`` carries, per tool: the JSON Schemas, ``effects``,
``delegation_level``, the idempotency class, and the canned outputs. All of it is
SYNTHETIC (no real HR text, no real names, no PII) — these are stand-ins until the
company SSO/MCP metadata lands (OQ-41 / decision B-b).
"""
from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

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


def server_keys() -> tuple[str, ...]:
    """Every mock server that has a fixture (sorted, so output is stable)."""
    return tuple(sorted(p.stem for p in FIXTURE_DIR.glob("*.json")))


def _tool_entry(server_key: str, tool_name: str) -> dict[str, Any]:
    for tool in load_fixture(server_key)["tools"]:
        if tool.get("name") == tool_name:
            return tool
    raise MockFixtureError(f"server {server_key!r} has no tool {tool_name!r}")


def wire_config(server_key: str) -> dict[str, Any]:
    """Wire/transport configuration for one mock server (MCP path, schema publishing, etc).

    Fixture may omit wire; defaults apply: standard MCP at /mcp, with annotations +
    outputSchema + structuredContent (inside/ssc behaviour). Only lc-inside-service
    carries an explicit wire config.
    """
    fixture = load_fixture(server_key)
    default = {
        "mcp_path": "/mcp",
        "annotations": True,
        "output_schema": True,
        "structured_content": True,
    }
    return {**default, **(fixture.get("wire") or {})}

def tool_descriptors(server_key: str) -> list[dict[str, Any]]:
    """The MCP descriptors this server publishes — i.e. exactly what
    ``list_tools`` returns, as plain dicts.

    ``server.py`` turns each dict into a ``Tool(**d)``, so testing THIS is testing
    what the server serves, not a parallel copy of it. Order follows the fixture
    file so a deep-equal against the DB snapshot is order-stable.

    Per wire config: if wire.output_schema is false, omit the key entirely (aegis).
    Otherwise include it (may be {} or full schema).
    """
    out: list[dict[str, Any]] = []
    wire = wire_config(server_key)
    for tool in load_fixture(server_key)["tools"]:
        required = [f for f in _DESCRIPTOR_FIELDS if f != "output_schema"]
        missing = [f for f in required if f not in tool]
        if missing:
            raise MockFixtureError(
                f"tool {tool.get('name')!r} of {server_key!r} is missing {missing}")
        descriptor = {field: tool[field] for field in _DESCRIPTOR_FIELDS if field != "output_schema"}
        # Conditionally include output_schema based on wire config
        if wire["output_schema"]:
            descriptor["output_schema"] = tool.get("output_schema", {})
        out.append(descriptor)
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
    """Per-process call counters, fixture modes and the idempotency map.

    In-memory on purpose: the manifest runs ONE replica, and a mock that forgot
    its counters across a restart is easier to debug than one with a datastore.
    ``/__stats`` and ``/__fixture`` read and drive this.
    """

    def __init__(self) -> None:
        self._calls: dict[str, int] = {}
        self._modes: dict[str, str] = {}
        self._idempotent: dict[str, dict[str, Any]] = {}

    # ── counters ─────────────────────────────────────────────────────────────
    def record_call(self, server_key: str, tool_name: str) -> int:
        """Count one call that actually reached the tool body. A request that is
        short-circuited by ``Idempotency-Key`` must NOT be counted — that is the
        whole assertion of golden step b14 ("counter +0")."""
        with _lock:
            key = f"{server_key}.{tool_name}"
            self._calls[key] = self._calls.get(key, 0) + 1
            return self._calls[key]

    def stats(self) -> dict[str, Any]:
        with _lock:
            return {
                "calls": dict(self._calls),
                "modes": dict(self._modes),
                "idempotency_keys": sorted(self._idempotent),
            }

    def reset(self) -> None:
        with _lock:
            self._calls.clear()
            self._modes.clear()
            self._idempotent.clear()

    # ── fixture mode ─────────────────────────────────────────────────────────
    def set_mode(self, qualified_tool: str, mode: str) -> None:
        """Point ``"<server>.<tool>"`` at a named fixture (e.g. ``__negative__``).

        The mode must EXIST in the fixture: a typo would otherwise silently leave
        the happy-path answer in place and make a negative-branch test pass while
        testing nothing.
        """
        server_key, _, tool_name = qualified_tool.partition(".")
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
    def replay(self, idempotency_key: str | None) -> dict[str, Any] | None:
        """The output previously returned for this key, if any."""
        if not idempotency_key:
            return None
        with _lock:
            stored = self._idempotent.get(idempotency_key)
            return dict(stored) if stored is not None else None

    def remember(self, idempotency_key: str | None, output: dict[str, Any]) -> None:
        if not idempotency_key:
            return
        with _lock:
            self._idempotent.setdefault(idempotency_key, dict(output))


def resolve_output(
    server_key: str, tool_name: str, arguments: dict[str, Any], *, mode: str = DEFAULT_MODE,
) -> dict[str, Any] | list[dict[str, Any]]:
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

    Note: aegis createLeaveRequest returns a JSON array, so we preserve list fixtures as-is.
    """
    entry = _tool_entry(server_key, tool_name)
    fixtures = entry.get("fixtures") or {}
    if mode != DEFAULT_MODE:
        if mode not in fixtures:
            raise MockFixtureError(
                f"tool {server_key}.{tool_name} has no fixture mode {mode!r}")
        fixture = fixtures[mode]
        # Preserve list fixtures (aegis); convert dict fixtures to a copy
        return list(fixture) if isinstance(fixture, list) else dict(fixture)
    by_argument = entry.get("fixture_by_argument")
    if by_argument:
        selector = arguments.get(by_argument)
        override = (entry.get("fixture_overrides") or {}).get(selector)
        if override is not None:
            fixture = override
            return list(fixture) if isinstance(fixture, list) else dict(fixture)
    if DEFAULT_MODE not in fixtures:
        raise MockFixtureError(
            f"tool {server_key}.{tool_name} has no 'default' fixture")
    fixture = fixtures[DEFAULT_MODE]
    return list(fixture) if isinstance(fixture, list) else dict(fixture)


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
    "MockFixtureError",
    "MockState",
    "load_fixture",
    "resolve_output",
    "seed_rows",
    "server_keys",
    "tool_descriptors",
    "validate_arguments",
]
