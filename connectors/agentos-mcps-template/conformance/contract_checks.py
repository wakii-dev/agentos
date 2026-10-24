"""Pure checks of the AgentOS MCP server contract (spec mcp-enablement R-9).

No I/O: each function judges one ``tools/list`` entry or one JSON-RPC response.
``mcp_conformance.py`` (wire + live run + CLI) drives them; agentos pins them to
``mcp_catalog_sync`` / ``mcp_schema.json`` in ``services/tests/test_mcp_conformance_checker.py``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import jsonschema


#: Tool name: snake_case, starts with a letter, ≤64 chars. Stricter than the catalog
#: alphabet (``mcp_catalog_sync._TOOL_RE``) on purpose: no ``.``/``-`` (the catalog key
#: ``mcp:<server>.<tool>`` uses ``.`` as separator) and no upper case.
TOOL_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
#: Server key = agentgateway target name = catalog server segment. No ``_`` (the
#: gateway's prefix separator), same alphabet as ``mcp_catalog_sync._SERVER_RE``.
SERVER_KEY_RE = re.compile(r"^[a-z][a-z0-9-]{0,62}$")

#: Stable tool-error codes (``result._meta["io.agentos/error"].code``).
ERROR_CODES = frozenset({
    "invalid_arguments", "not_found", "conflict", "upstream_unauthorized",
    "upstream_forbidden", "upstream_rate_limited", "upstream_unavailable",
    "upstream_timeout", "upstream_bad_response", "internal",
})
ERROR_META_KEY = "io.agentos/error"
#: Platform labels (``mcp_catalog_sync``): read ⇒ L0 (OQ-6), write ⇒ L3.
READ_LEVEL, WRITE_LEVEL = "L0", "L3"
PROBE_KEY = "__agentos_conformance_probe__"
#: Vendor keyword on an ``inputSchema`` property: the platform fills it, the user is never
#: asked (``services/runtime/ai/mcp_tool_choice.BIND_KEYWORD``). ``initiator`` = the person
#: the run acts for (``${initiator}``). Allowed only on a top-level ``"type": "string"``
#: property; any other place or value is a contract break (the platform would ignore it
#: and ask the user for an identity it should have filled).
BIND_KEYWORD = "x-agentos-bind"
BIND_VALUES = frozenset({"initiator"})

PASS, WARN, FAIL = "PASS", "WARN", "FAIL"


@dataclass
class Check:
    id: str
    level: str
    message: str
    tool: str | None = None


@dataclass
class Report:
    url: str
    strict: bool
    checks: list[Check] = field(default_factory=list)

    def add(self, cid: str, level: str, message: str, tool: str | None = None) -> None:
        if self.strict and level == WARN:
            level = FAIL
        self.checks.append(Check(cid, level, message, tool))

    @property
    def failed(self) -> bool:
        return any(c.level == FAIL for c in self.checks)


# ── pure checks over one tools/list entry (unit-tested) ───────────────────────


#: Where a server declares a tool's delegation level (``Tool._meta``), as AgentOS reads it.
DELEGATION_META_KEY = "io.agentos/delegation-level"
_LEVELS = ("L0", "L1", "L2", "L3", "L4", "L5")


def label_of(annotations: Any, meta: Any = None) -> tuple[str, str]:
    """``(effects, delegation_level)`` exactly as the platform derives it
    (``mcp_catalog_levels.derived_level``): read = explicit ``readOnlyHint: true`` and not
    destructive; the level is the one declared in ``_meta`` (else read L0 / write L3),
    except a write that is not explicitly ``destructiveHint: false`` never goes below L3."""
    ann = annotations if isinstance(annotations, dict) else {}
    read = ann.get("readOnlyHint") is True and ann.get("destructiveHint") is not True
    effects = "read" if read else "write"
    declared = meta.get(DELEGATION_META_KEY) if isinstance(meta, dict) else None
    if declared not in _LEVELS:
        return effects, READ_LEVEL if read else WRITE_LEVEL
    if read or ann.get("destructiveHint") is False:
        return effects, declared
    return effects, max(declared, WRITE_LEVEL, key=_LEVELS.index)


def project_descriptor(server_key: str, tool: dict[str, Any]) -> dict[str, Any]:
    """The AgentOS catalog descriptor this tool becomes (``mcp:<server>.<tool>``)."""
    effects, level = label_of(tool.get("annotations"), tool.get("_meta"))
    name = tool.get("name")
    return {
        "name": f"mcp:{server_key}.{name}",
        "description": str(tool.get("description") or "") or f"mcp:{server_key}.{name}",
        "version": "1.0.0",
        "input_schema": tool.get("inputSchema") if isinstance(tool.get("inputSchema"), dict)
        else {"type": "object"},
        "output_schema": tool.get("outputSchema") if isinstance(tool.get("outputSchema"), dict)
        else {"type": "object"},
        "risk_level": "low" if effects == "read" else "high",
        "delegation_level": level,
        "display_name": f"{server_key} · {name}",
        "category": "mcp",
    }


def _schema_problem(schema: Any, what: str) -> str | None:
    if not isinstance(schema, dict):
        return f"{what} is missing or not an object"
    try:
        jsonschema.Draft202012Validator.check_schema(schema)
    except jsonschema.SchemaError as exc:
        return f"{what} is not a valid JSON Schema: {exc.message}"
    if schema.get("type") != "object":
        return f'{what} must have "type": "object"'
    return None


def check_tool(report: Report, server_key: str, tool: Any,
               descriptor_schema: dict[str, Any] | None) -> None:
    if not isinstance(tool, dict):
        report.add("tool.shape", FAIL, "tools/list entry is not an object")
        return
    name = tool.get("name")
    tname = str(name)
    if not isinstance(name, str) or not TOOL_NAME_RE.match(name):
        report.add("tool.name", FAIL,
                   f"name {name!r} must match {TOOL_NAME_RE.pattern} (snake_case verb_noun)", tname)
    else:
        report.add("tool.name", PASS, "snake_case name", tname)

    desc = tool.get("description")
    if not isinstance(desc, str) or not desc.strip():
        report.add("tool.description", FAIL, "description is empty (Teach grounds on it)", tname)
    elif len(desc.strip()) < 10:
        report.add("tool.description", WARN, "description shorter than 10 chars", tname)
    else:
        report.add("tool.description", PASS, "description present", tname)

    problem = _schema_problem(tool.get("inputSchema"), "inputSchema")
    if problem:
        report.add("tool.input_schema", FAIL, problem, tname)
    elif tool["inputSchema"].get("additionalProperties") is not False:
        report.add("tool.input_schema", WARN,
                   'inputSchema should set "additionalProperties": false', tname)
    else:
        report.add("tool.input_schema", PASS, "valid closed object schema", tname)

    if "outputSchema" not in tool:
        report.add("tool.output_schema", WARN,
                   "no outputSchema: the platform cannot validate the result", tname)
    else:
        problem = _schema_problem(tool.get("outputSchema"), "outputSchema")
        report.add("tool.output_schema", FAIL if problem else PASS,
                   problem or "valid object schema", tname)

    if not problem:
        _check_bindings(report, tool["inputSchema"], tname)

    _check_annotations(report, tool.get("annotations"), tname)

    if descriptor_schema is not None and isinstance(name, str):
        try:
            jsonschema.validate(project_descriptor(server_key, tool), descriptor_schema)
        except jsonschema.ValidationError as exc:
            report.add("tool.descriptor", FAIL,
                       f"projected AgentOS descriptor violates mcp_schema.json: {exc.message}",
                       tname)
        else:
            report.add("tool.descriptor", PASS, "projects to a valid mcp_schema.json descriptor",
                       tname)


def _bind_places(node: Any, path: str) -> list[str]:
    """Every JSON path under ``node`` that carries :data:`BIND_KEYWORD`."""
    found: list[str] = []
    if isinstance(node, dict):
        if BIND_KEYWORD in node:
            found.append(path or "/")
        for key, value in node.items():
            found += _bind_places(value, f"{path}/{key}")
    elif isinstance(node, list):
        for i, value in enumerate(node):
            found += _bind_places(value, f"{path}/{i}")
    return found


def _check_bindings(report: Report, schema: dict[str, Any], tname: str) -> None:
    """``x-agentos-bind`` is optional; when present it must be one the platform honours."""
    places = _bind_places(schema, "")
    if not places:
        return
    props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
    problems: list[str] = []
    bound: list[str] = []
    for place in places:
        key = place.removeprefix("/properties/")
        if place == f"/properties/{key}" and key in props:
            spec = props[key]
            if spec.get(BIND_KEYWORD) not in BIND_VALUES:
                problems.append(f"{key}: {BIND_KEYWORD} must be one of {sorted(BIND_VALUES)}")
            elif spec.get("type") != "string":
                problems.append(f'{key}: a bound argument must be "type": "string"')
            else:
                bound.append(key)
        else:
            problems.append(f"{place}: {BIND_KEYWORD} is honoured only on a top-level property")
    if problems:
        report.add("tool.bind", FAIL, "; ".join(problems), tname)
    else:
        report.add("tool.bind", PASS, f"platform fills {', '.join(bound)} with the initiator",
                   tname)


def _check_annotations(report: Report, ann: Any, tname: str) -> None:
    if not isinstance(ann, dict) or not isinstance(ann.get("readOnlyHint"), bool):
        report.add("tool.annotations", WARN,
                   "no explicit readOnlyHint: the platform labels it write/L3 until an admin "
                   "overrides", tname)
        return
    if ann["readOnlyHint"] and ann.get("destructiveHint") is True:
        report.add("tool.annotations", FAIL, "readOnlyHint=true contradicts destructiveHint=true",
                   tname)
        return
    if not ann["readOnlyHint"] and not (isinstance(ann.get("destructiveHint"), bool)
                                        and isinstance(ann.get("idempotentHint"), bool)):
        report.add("tool.annotations", WARN,
                   "write tool should state destructiveHint and idempotentHint explicitly", tname)
        return
    effects, level = label_of(ann)
    report.add("tool.annotations", PASS, f"labelled {effects}/{level}", tname)


def invalid_arguments_for(schema: Any) -> dict[str, Any] | None:
    """Arguments that MUST fail ``schema``, or ``None`` if none can be built safely."""
    if not isinstance(schema, dict):
        return None
    if schema.get("required"):
        return {}
    if schema.get("additionalProperties") is False:
        return {PROBE_KEY: True}
    return None


def classify_tool_error(resp: dict[str, Any] | None, *, expected_code: str,
                        protocol_ok: bool) -> tuple[str, str]:
    """Level + message for a response that MUST be an error."""
    if resp is None:
        return FAIL, "no JSON-RPC response"
    if "error" in resp:
        code = (resp.get("error") or {}).get("code")
        if protocol_ok and code == -32602:
            return PASS, "JSON-RPC error -32602"
        return FAIL, f"unexpected JSON-RPC error {code}"
    result = resp.get("result") or {}
    if result.get("isError") is not True:
        return FAIL, "server returned a SUCCESS result for a request that must fail"
    texts = [c.get("text") for c in result.get("content") or []
             if isinstance(c, dict) and c.get("type") == "text"]
    if not texts or not str(texts[0]).strip():
        return FAIL, "isError result without a text content block"
    err = ((result.get("_meta") or {}).get(ERROR_META_KEY)) or {}
    if err.get("code") not in ERROR_CODES:
        return WARN, f'isError result lacks _meta["{ERROR_META_KEY}"].code'
    if err.get("code") != expected_code:
        return WARN, f"error code {err.get('code')!r}, expected {expected_code!r}"
    return PASS, f"isError with code {expected_code}"


def classify_unknown_tool(resp: dict[str, Any] | None) -> tuple[str, str]:
    if resp is None:
        return FAIL, "no JSON-RPC response"
    if "error" in resp:
        code = (resp.get("error") or {}).get("code")
        return (PASS, "JSON-RPC error -32602") if code == -32602 else (
            FAIL, f"expected -32602, got {code}")
    if (resp.get("result") or {}).get("isError") is True:
        return WARN, "unknown tool answered with isError instead of JSON-RPC -32602"
    return FAIL, "server returned a SUCCESS result for an unknown tool"
