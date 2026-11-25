"""Fixture contract checks + MCP wire projection — the pure half, no SDK (spec mcp-enabler R-2/R-3).

One generic mock serves every ``fixtures/<server_key>.json``; adding a system is adding one
file, never Python. So the file has to be checked as hard as code would be. ``validate_fixture``
is that check. It runs in the Docker build (``server.py --selftest``) and in
``services/tests/test_mcp_mock_fixtures.py``, and fails loudly on any break. A broken fixture
must never reach a golden run as a "working" upstream.

The rules are the agentos-mcps template contract
(``connectors/agentos-mcps-template/sdk/agentos_mcp_sdk/contract.py``), because a real type-2
server copies this file as its ``catalog.json`` (R-2). They are restated here, not imported:
the template is its own repo and the services venv cannot import its SDK. The test pins the
two together.

Every tool DECLARES its MCP ``annotations`` in the fixture (so a real server that copies the
file serves the same hints); ``validate_fixture`` requires them to equal
``expected_annotations`` — derived from ``effects`` + ``delegation_level``, which in turn
equal the factory catalog (``dwf_catalog.py``, pinned by ``test_mcp_mock_catalog.py``).
"""
from __future__ import annotations

import re
from typing import Any

from .contract_tool_error import (  # re-exported: in ``__all__`` (the canned tool-error answer, #2352)
    TOOL_ERROR_CODE_KEY,
    TOOL_ERROR_CODES,
    TOOL_ERROR_KEY,
    check_tool_errors,
    tool_error_code,
    tool_error_text,
)
from .selectors import selector_problem

#: Same alphabets as the template contract + the conformance checker.
TOOL_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
#: The name alphabet of a server NOT built on the agentos-mcps contract (its wire publishes
#: no annotations — aegis/Higress wraps an upstream API whose names, e.g. ``getLeaveTypes``,
#: are not ours to change): the platform catalog's own (``mcp_catalog_sync._TOOL_RE``).
UPSTREAM_TOOL_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
SERVER_KEY_RE = re.compile(r"^[a-z][a-z0-9-]{0,62}$")
EFFECTS = ("read", "write")
IDEMPOTENCY = ("none", "key", "run_step")
DELEGATION_LEVELS = ("L0", "L1", "L2", "L3", "L4", "L5")
#: A tool whose name starts with this is a DRY RUN ("chạy thử, KHÔNG ghi"). It must be a
#: read: the mock then never records it as a mutation, and the platform gates it as a read.
DRY_RUN_PREFIX = "check_"


class FixtureContractError(ValueError):
    """A fixture breaks the contract. The message names the server, the tool and the rule."""


def _check_schema(schema: Any, where: str) -> None:
    import jsonschema

    if not isinstance(schema, dict) or schema.get("type") != "object":
        raise FixtureContractError(f'{where}: must be a JSON Schema with "type": "object"')
    try:
        jsonschema.Draft202012Validator.check_schema(schema)
    except jsonschema.SchemaError as exc:
        raise FixtureContractError(f"{where}: invalid JSON Schema: {exc.message}") from exc


#: Per-tool list of fixture MODES that deliberately violate ``output_schema`` (to drive the
#: platform's "upstream answered garbage" branch). Declared, never inferred: an undeclared
#: off-contract answer is a broken fixture. ``default`` can never be listed.
OFF_CONTRACT_KEY = "off_contract_modes"


class MockToolError(Exception):
    """The canned answer of a call is a TOOL ERROR (:data:`TOOL_ERROR_KEY`): the transport
    answers ``isError: true`` with :attr:`text` (+ :attr:`code` in ``_meta`` when the answer
    declares one); nothing is written."""

    def __init__(self, text: str, code: str | None = None) -> None:
        self.text, self.code = text, code
        super().__init__(text)


def _canned_outputs(tool: dict[str, Any]) -> list[tuple[str, Any]]:
    off = set(tool.get(OFF_CONTRACT_KEY) or [])
    named = [(f"fixtures.{k}", v) for k, v in (tool.get("fixtures") or {}).items()
             if k not in off]
    over = [(f"fixture_overrides.{k}", v)
            for k, v in (tool.get("fixture_overrides") or {}).items()]
    # a tool-error answer is not data: the output contract does not apply to it
    return [(label, v) for label, v in named + over if tool_error_text(v) is None]


#: A READ tool's declaration of the WRITES it reflects within one platform run
#: (semantics: ``tools.mcp_mock.reflects``). Structural contract here; that the
#: named write exists is checked with the fixtures loaded (``check_reflect_targets``).
REFLECTS_KEY = "reflects"
_REFLECT_KEYS = frozenset({"write", "match"})
_REFLECT_EFFECTS = ("append", "set")  # #2465: set = a non-list field the write changes
_QUALIFIED_RE = re.compile(r"^[a-z][a-z0-9-]{0,62}\.[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
#: A WRITE tool's fixture modes under which the write is accepted but NOT reflected
#: (``tools.mcp_mock.reflects``): declared, existing non-default modes.
UNREFLECTED_MODES_KEY = "unreflected_modes"
#: The list name of a bare-array answer, as the hub names it (``mcp_wire.hub_view``).
ARRAY_FIELD = "items"


def _list_fields(schema: dict[str, Any]) -> set[str]:
    """Output fields whose declared type admits an array."""
    out = set()
    for name, prop in ((schema or {}).get("properties") or {}).items():
        kind = (prop or {}).get("type")
        kinds = kind if isinstance(kind, list) else [kind]
        if "array" in kinds:
            out.add(name)
    return out


def check_reflects(tool: dict[str, Any], where: str) -> None:
    """Fixture contract of a tool's :data:`REFLECTS_KEY` block (``validate_fixture``)."""
    declared = tool.get(REFLECTS_KEY)
    if declared is None:
        return
    if tool.get("effects") != "read":
        raise FixtureContractError(f"{where}: only a read tool may declare {REFLECTS_KEY}")
    if not isinstance(declared, list) or not declared:
        raise FixtureContractError(f"{where}.{REFLECTS_KEY}: must be a non-empty list")
    inputs = set((tool.get("input_schema") or {}).get("properties") or {})
    array_answer = isinstance((tool.get("fixtures") or {}).get("default"), list)
    fields = {ARRAY_FIELD} if array_answer else _list_fields(tool.get("output_schema") or {})
    props = (tool.get("output_schema") or {}).get("properties") or {}
    others = set() if array_answer else set(props) - fields
    for i, decl in enumerate(declared):
        at = f"{where}.{REFLECTS_KEY}[{i}]"
        extra = set(decl) - _REFLECT_KEYS if isinstance(decl, dict) else set()
        if not isinstance(decl, dict) or not _REFLECT_KEYS <= set(decl) or not extra \
                or extra - set(_REFLECT_EFFECTS):
            raise FixtureContractError(
                f"{at}: keys must be {sorted(_REFLECT_KEYS)} + one of {_REFLECT_EFFECTS}")
        if not isinstance(decl["write"], str) or not _QUALIFIED_RE.match(decl["write"]):
            raise FixtureContractError(f"{at}.write: must be <server>.<tool>")
        match = decl["match"]
        if (not isinstance(match, dict) or not match
                or not all(isinstance(v, str) and v.strip() for v in match.values())):
            raise FixtureContractError(f"{at}.match: must be {{<read argument>: <write argument>}}")
        unknown = sorted(set(match) - inputs)
        if unknown:
            raise FixtureContractError(f"{at}.match: {unknown} are not inputs of this tool")
        for eff, kind, ok in (("append", "list", fields), ("set", "non-list", others)):
            spec = decl.get(eff, {})
            if eff in decl and (not isinstance(spec, dict) or not spec):
                raise FixtureContractError(f"{at}.{eff}: must be {{<field>: <template>}}")
            if sorted(set(spec) - ok):
                raise FixtureContractError(f"{at}.{eff}: {sorted(set(spec) - ok)} are not {kind} "
                                           f"fields of the answer (have {sorted(ok)})")


#: A list tool's declaration of how one argument narrows its list (semantics:
#: ``answers.apply_filter``): ``{"argument", "list", "match", "field"?}``.
FIXTURE_FILTER_KEY = "fixture_filter"
FILTER_MATCHES = ("substring", "equals")


def check_fixture_filter(tool: dict[str, Any], where: str) -> None:
    """Fixture contract of a tool's :data:`FIXTURE_FILTER_KEY` block (``validate_fixture``):
    a declared input, a list the default answer has, a known match, and ``field`` exactly
    when the list holds objects (each of which carries it)."""
    spec = tool.get(FIXTURE_FILTER_KEY)
    if spec is None:
        return
    at = f"{where}.{FIXTURE_FILTER_KEY}"
    if not isinstance(spec, dict) or not {"argument", "list", "match"} <= set(spec) \
            or not set(spec) <= {"argument", "list", "match", "field"}:
        raise FixtureContractError(f"{at}: keys must be argument, list, match (+ field)")
    if spec["argument"] not in ((tool.get("input_schema") or {}).get("properties") or {}):
        raise FixtureContractError(f"{at}: {spec['argument']!r} is not an input")
    if spec["match"] not in FILTER_MATCHES:
        raise FixtureContractError(f"{at}: match must be one of {FILTER_MATCHES}")
    default = (tool.get("fixtures") or {}).get("default")
    items = default if isinstance(default, list) and spec["list"] == ARRAY_FIELD else (
        default.get(spec["list"]) if isinstance(default, dict) else None)
    if not isinstance(items, list) or not items:
        raise FixtureContractError(f"{at}: fixtures.default has no non-empty list "
                                   f"{spec['list']!r}")
    objects = all(isinstance(i, dict) for i in items)
    if objects != ("field" in spec) or (objects and not all(spec["field"] in i for i in items)) \
            or (not objects and not all(isinstance(i, str) for i in items)):
        raise FixtureContractError(f"{at}: a list of objects needs a field every item has; "
                                   "a list of strings takes no field")


#: Optional per-tool date (``YYYY-MM-DD``) on which the fixture's shape was last checked
#: against the REAL upstream (spec wf-readiness R-5). ``null`` / absent = never verified —
#: the readiness tool reports it, it never guesses. Date only: a fixture is data, not
#: evidence, so the "how" lives in the integration doc the fixture names.
VERIFIED_AGAINST_KEY = "verified_against"
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def check_verified_against(tool: dict[str, Any], where: str) -> None:
    """Fixture contract of :data:`VERIFIED_AGAINST_KEY` (``validate_fixture``): absent or
    ``null`` is fine; anything else must be a calendar date written ``YYYY-MM-DD``."""
    value = tool.get(VERIFIED_AGAINST_KEY)
    if value is None:
        return
    at = f"{where}.{VERIFIED_AGAINST_KEY}"
    if not isinstance(value, str) or not _ISO_DATE_RE.match(value):
        raise FixtureContractError(f"{at}: must be an ISO date YYYY-MM-DD or null, got {value!r}")
    from datetime import date

    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise FixtureContractError(f"{at}: {value!r} is not a calendar date") from exc


def tool_verified_against(tool: dict[str, Any]) -> str | None:
    """The tool's :data:`VERIFIED_AGAINST_KEY` date (``YYYY-MM-DD``) or ``None`` when the
    fixture never recorded one — for the readiness tool (``scripts/wf_readiness.py``)."""
    check_verified_against(tool, str(tool.get("name")))
    return tool.get(VERIFIED_AGAINST_KEY)


def check_unreflected_modes(tool: dict[str, Any], where: str) -> None:
    """Fixture contract of :data:`UNREFLECTED_MODES_KEY` (``validate_fixture``)."""
    modes = tool.get(UNREFLECTED_MODES_KEY)
    if modes is None:
        return
    if tool.get("effects") != "write":
        raise FixtureContractError(
            f"{where}: only a write tool may declare {UNREFLECTED_MODES_KEY}")
    if (not isinstance(modes, list) or not modes or "default" in modes
            or not set(modes) <= set(tool.get("fixtures") or {})):
        raise FixtureContractError(
            f"{where}: {UNREFLECTED_MODES_KEY} must name existing non-default modes")


#: Optional server-level list of the header(s) that carry the skill owner's credential
#: (token_strategy ``skill_owner_secret``) — the same names the platform registers as
#: ``mcp_servers.credential_headers`` and the gateway target forwards. A server that
#: declares it refuses every ``tools/call`` that carries none of them (non-empty), as the
#: real upstream would (e.g. Jira without its PAT), BEFORE any fixture answer is produced.
CREDENTIAL_HEADERS_KEY = "credential_headers"
#: Same alphabet as ``services/runtime/tools/mcp_credentials_resolve._HEADER_NAME``.
HEADER_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,63}$")
#: The error code a refused call carries (the agentos-mcps SDK's ``upstream_unauthorized``,
#: as ``connectors/.../jira-confluence/credentials.owner_token`` raises it).
CREDENTIAL_ERROR_CODE = "upstream_unauthorized"


def credential_headers(data: dict[str, Any]) -> tuple[str, ...]:
    """The declared credential header names of one fixture (``()`` = none declared)."""
    raw = data.get(CREDENTIAL_HEADERS_KEY)
    if raw is None:
        return ()
    key = data.get("server_key")
    if not isinstance(raw, list) or not raw:
        raise FixtureContractError(f"{key}: {CREDENTIAL_HEADERS_KEY} must be a non-empty list")
    for name in raw:
        if not isinstance(name, str) or not HEADER_NAME_RE.match(name) \
                or name.lower() == "authorization":
            raise FixtureContractError(
                f"{key}: {CREDENTIAL_HEADERS_KEY} entry {name!r} must match "
                f"{HEADER_NAME_RE.pattern} and not be Authorization")
    return tuple(raw)


def missing_credential(declared: tuple[str, ...], headers: Any) -> str | None:
    """``None`` when the call may proceed; otherwise the refusal message.

    ``headers`` is any mapping with case-insensitive ``get`` (Starlette ``Headers``) or a
    lower-cased dict. A server with nothing declared never refuses. A value that is
    empty or contains whitespace counts as absent (same rule as the real server).
    """
    if not declared:
        return None
    for name in declared:
        value = str((headers or {}).get(name.lower()) or "").strip()
        if value and not any(c in value for c in "\r\n\t "):
            return None
    return ("Thiếu thông tin xác thực của chủ kỹ năng (cần một trong: "
            + ", ".join(declared) + ").")


#: HTTP status an aegis/Higress gateway answers when the declared PAT header is missing.
GATEWAY_FORBIDDEN_STATUS = 403


def expired_bearer(token: str, *, now: float | None = None) -> bool:
    """``True`` when ``token`` is a JWT whose UNVERIFIED ``exp`` has passed — a real gateway
    refuses such a bearer with HTTP 401 (spec mcp-aegis-jira-confluence R-14, review P1-1),
    so the mock must too, or a stale-session bug passes on kind. The mock still NEVER
    verifies a signature; a token without a readable ``exp`` (``test-token``) is accepted.
    Same for every server: generic, not per fixture."""
    import base64
    import binascii
    import json
    import time

    parts = str(token or "").split(".")
    if len(parts) != 3:
        return False
    try:
        claims = json.loads(base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4)))
    except (ValueError, binascii.Error, UnicodeError):
        return False
    exp = claims.get("exp") if isinstance(claims, dict) else None
    if not isinstance(exp, (int, float)) or isinstance(exp, bool):
        return False
    return float(exp) <= (time.time() if now is None else now)


def gateway_credential_refusal(data: dict[str, Any], headers: Any) -> dict[str, str] | None:
    """The HTTP 403 body an aegis-wrapped server answers when the caller sent none of the
    declared ``credential_headers``. Returns ``None`` when the call may proceed.

    aegis (Higress) refuses at the gateway, before MCP, on EVERY ``/mcp`` request, including
    ``tools/list`` (probe 2026-10-26, spec mcp-aegis-jira-confluence R-7). It does this while
    exchanging the token, so the body names the first declared header in lower case. A server
    on the agentos-mcps contract (``wire.annotations`` true) refuses per ``tools/call`` instead
    (tool error ``upstream_unauthorized``, :func:`missing_credential`), so it gets ``None``
    here. The same holds for a server that declares no credential header."""
    declared = credential_headers(data)
    if wire_of(data)["annotations"] or missing_credential(declared, headers) is None:
        return None
    return {"error": "forbidden",
            "reason": f"token exchange failed: client_pat_missing: {declared[0].lower()}"}


#: What a server publishes on the wire unless its fixture's ``wire`` block says otherwise
#: (spec mcp-aegis-inside): the agentos-mcps contract (annotations + ``_meta`` level,
#: ``outputSchema``, ``structuredContent``) at ``/mcp``. An aegis/Higress-wrapped server
#: publishes NO annotations and NO outputSchema — its fixture sets those to ``false``.
WIRE_DEFAULTS: dict[str, Any] = {"mcp_path": "/mcp", "annotations": True,
                                 "output_schema": True, "structured_content": True}


def wire_of(data: dict[str, Any]) -> dict[str, Any]:
    """The fixture's wire configuration over :data:`WIRE_DEFAULTS` (unknown keys refused)."""
    wire = data.get("wire") or {}
    if not isinstance(wire, dict) or not set(wire) <= set(WIRE_DEFAULTS):
        raise FixtureContractError(
            f"{data.get('server_key')}: wire must be an object with keys from "
            f"{sorted(WIRE_DEFAULTS)}")
    return {**WIRE_DEFAULTS, **wire}


def validate_fixture(data: dict[str, Any], *, expected_key: str | None = None) -> None:
    """Raise :class:`FixtureContractError` on the first contract break in one fixture.

    The annotation / output-schema rules apply only to what the fixture's ``wire``
    publishes: a server that publishes none (aegis) has nothing there to check."""
    import jsonschema

    key = data.get("server_key")
    if not isinstance(key, str) or not SERVER_KEY_RE.match(key):
        raise FixtureContractError(f"server_key {key!r} must match {SERVER_KEY_RE.pattern}")
    if expected_key is not None and key != expected_key:
        raise FixtureContractError(f"file {expected_key}.json declares server_key {key!r}")
    credential_headers(data)
    wire = wire_of(data)
    tools = data.get("tools")
    if not isinstance(tools, list) or not tools:
        raise FixtureContractError(f"{key}: fixture has no tools")
    seen: set[str] = set()
    for tool in tools:
        name = tool.get("name")
        where = f"{key}.{name}"
        name_re = TOOL_NAME_RE if wire["annotations"] else UPSTREAM_TOOL_NAME_RE
        if not isinstance(name, str) or not name_re.match(name):
            raise FixtureContractError(f"{where}: name must match {name_re.pattern}")
        if name in seen:
            raise FixtureContractError(f"{where}: duplicate tool")
        seen.add(name)
        if len(str(tool.get("description") or "").strip()) < 10:
            raise FixtureContractError(f"{where}: description must be ≥10 chars")
        if tool.get("effects") not in EFFECTS:
            raise FixtureContractError(f"{where}: effects must be one of {EFFECTS}")
        if tool.get("idempotency") not in IDEMPOTENCY:
            raise FixtureContractError(f"{where}: idempotency must be one of {IDEMPOTENCY}")
        if tool.get("delegation_level") not in DELEGATION_LEVELS:
            raise FixtureContractError(f"{where}: delegation_level must be one of "
                                       f"{DELEGATION_LEVELS}")
        if name.startswith(DRY_RUN_PREFIX) and tool["effects"] != "read":
            raise FixtureContractError(f"{where}: a {DRY_RUN_PREFIX}* dry-run tool must be "
                                       "effects=read (it never mutates)")
        if wire["annotations"] and tool.get("annotations") != expected_annotations(tool):
            raise FixtureContractError(
                f"{where}: annotations must be {expected_annotations(tool)} (from effects + "
                f"delegation_level + idempotency), got {tool.get('annotations')!r}")
        _check_schema(tool.get("input_schema"), f"{where}.input_schema")
        if tool["input_schema"].get("additionalProperties") is not False:
            raise FixtureContractError(f'{where}.input_schema: set "additionalProperties": false')
        if wire["output_schema"]:
            _check_schema(tool.get("output_schema"), f"{where}.output_schema")
        selector = selector_problem(tool)  # one or several inputs (selectors.py)
        if selector is not None:
            raise FixtureContractError(f"{where}: {selector}")
        if "default" not in (tool.get("fixtures") or {}):
            raise FixtureContractError(f"{where}: fixtures.default is required")
        from .records import RecordError, check_declaration

        try:
            check_declaration(tool, where)
        except RecordError as exc:
            raise FixtureContractError(str(exc)) from exc
        off = tool.get(OFF_CONTRACT_KEY) or []
        if "default" in off or not set(off) <= set(tool["fixtures"]):
            raise FixtureContractError(
                f"{where}: {OFF_CONTRACT_KEY} must name existing non-default modes")
        check_reflects(tool, where)
        check_unreflected_modes(tool, where)
        check_fixture_filter(tool, where)
        check_verified_against(tool, where)
        check_tool_errors(tool, where)
        for label, output in (_canned_outputs(tool) if wire["output_schema"] else ()):
            try:
                jsonschema.validate(output, tool["output_schema"])
            except jsonschema.ValidationError as exc:
                raise FixtureContractError(
                    f"{where}: {label} violates output_schema: {exc.message}") from exc


#: Lowest delegation level whose WRITE is destructive (changes or removes existing data).
#: Below it (L2) a write only adds something new from a template — a comment, a mail,
#: an attachment, a new ticket — so it is published ``destructiveHint: false``. Levels
#: come from ``docs/specs/_tools/dwf_catalog.py`` (pinned by test_mcp_mock_catalog.py).
DESTRUCTIVE_FROM_LEVEL = 3


def expected_annotations(tool: dict[str, Any]) -> dict[str, bool]:
    """The MCP hints a tool MUST publish, from its ``effects`` + ``delegation_level`` +
    ``idempotency`` (camelCase wire form, every hint explicit):

    * read            → ``readOnlyHint: true,  destructiveHint: false``
    * write, L0–L2    → ``readOnlyHint: false, destructiveHint: false``
    * write, L3+      → ``readOnlyHint: false, destructiveHint: true``

    ``idempotentHint`` = read or ``idempotency == "key"``; ``openWorldHint`` = true (the
    agentos-mcps SDK rule). The platform's effective level honours a declared level only
    for a write that says ``destructiveHint: false``; any other write counts as L3.
    """
    read = tool.get("effects") == "read"
    level = str(tool.get("delegation_level") or "L5")
    rank = int(level[1]) if level[1:].isdigit() else 5
    return {
        "readOnlyHint": read,
        "destructiveHint": (not read) and rank >= DESTRUCTIVE_FROM_LEVEL,
        "idempotentHint": read or tool.get("idempotency") == "key",
        "openWorldHint": True,
    }


def tool_annotations(tool: dict[str, Any]) -> dict[str, bool]:
    """The hints the mock serves: the fixture's declared ``annotations`` (which
    ``validate_fixture`` requires to equal :func:`expected_annotations`)."""
    return dict(tool.get("annotations") or expected_annotations(tool))


#: Where a server declares a tool's delegation level on the MCP wire (``Tool._meta``) —
#: the key AgentOS reads (``services/runtime/tools/mcp_catalog_levels.DELEGATION_META_KEY``).
DELEGATION_META_KEY = "io.agentos/delegation-level"


def tool_meta(tool: dict[str, Any]) -> dict[str, str]:
    """``Tool._meta`` the mock serves: the fixture's declared delegation level. Without
    it the catalog refresh treats every write as undeclared (L3), so a templated L2
    notify (``destructiveHint: false``) could never keep its level."""
    return {DELEGATION_META_KEY: str(tool["delegation_level"])}


def wire_tool(tool: dict[str, Any], wire: dict[str, Any] | None = None) -> dict[str, Any]:
    """One fixture tool as ``tools/list`` serves it on the MCP wire. ``wire`` (the
    fixture's :func:`wire_of`) drops what the server does not publish: no
    ``outputSchema``; no ``annotations`` / ``_meta`` level (the AgentOS hints)."""
    wire = wire or WIRE_DEFAULTS
    out: dict[str, Any] = {"name": tool["name"], "description": tool["description"],
                           "inputSchema": tool["input_schema"]}
    if wire["output_schema"]:
        out["outputSchema"] = tool.get("output_schema") or {}
    if wire["annotations"]:
        out["annotations"] = tool_annotations(tool)
        out["_meta"] = tool_meta(tool)
    return out


def declares_audit_ref(tool: dict[str, Any]) -> bool:
    """True when the tool's own output contract carries an ``audit_ref`` field."""
    return "audit_ref" in ((tool.get("output_schema") or {}).get("properties") or {})


__all__ = [
    "CREDENTIAL_ERROR_CODE", "CREDENTIAL_HEADERS_KEY", "credential_headers",
    "missing_credential", "GATEWAY_FORBIDDEN_STATUS", "gateway_credential_refusal",
    "DELEGATION_META_KEY", "DRY_RUN_PREFIX", "FixtureContractError", "MockToolError", "TOOL_ERROR_KEY",
    "REFLECTS_KEY", "UNREFLECTED_MODES_KEY", "check_reflects", "check_unreflected_modes",
    "FIXTURE_FILTER_KEY", "FILTER_MATCHES", "check_fixture_filter",
    "VERIFIED_AGAINST_KEY", "check_verified_against", "tool_verified_against",
    "declares_audit_ref", "tool_error_text", "tool_error_code", "check_tool_errors",
    "TOOL_ERROR_CODE_KEY", "TOOL_ERROR_CODES",
    "expected_annotations", "tool_annotations", "tool_meta",
    "WIRE_DEFAULTS", "validate_fixture", "wire_of", "wire_tool",
]
