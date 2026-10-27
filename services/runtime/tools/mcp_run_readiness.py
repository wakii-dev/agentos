"""Run-start readiness that depends on THIS run's inputs (spec mcp-aegis-jira-confluence
R-6, R-15) — an extension of the one run-door gate (``mcp_credential_gate.
assert_run_ready``), not a second gate.

Harness component (rules.md §0): **Governance** (fail-closed before the run row exists)
+ **Tool** (where each system is reachable in this environment).

Two rules, both DATA-driven, both answering in the resolver's shape
``{usage_id, server_key, skill_id, reason, message}`` so every door (Portal ``POST /runs``,
chat, hand-off) refuses with the same readable sentence:

* **A step the inputs activate calls a system not connected here** (R-6). A step is
  ACTIVATED unless one conjunct of its guard that reads run inputs only (no step result)
  is cleanly false for these inputs — sound: a false conjunct makes the ``and`` false.
  A system is NOT READY when it is ``transport='aegis'`` and no endpoint resolves (the
  deployment's aegis base / the row's URL, ``mcp_aegis_result.aegis_endpoint``), or when
  the endpoint registry (``mcp_endpoints``) has a row for this environment
  (``AGENTOS_PLATFORM_ENVIRONMENT``) that does not resolve (``planned``, or a borrowed
  environment that is). A system with no registry row is not judged (unchanged); a
  deployment without the environment setting skips the registry rule (logged).
* **An input required only together with another** (R-15): ``definition.inputs[].
  required_with = [<other input>, …]`` — the input must be given when any of them is
  (JSON Schema ``dependentRequired`` read from the input's side; the run inputs are not a
  JSON Schema document, so the rule lives here).
"""
from __future__ import annotations

import ast
import logging
from typing import Any

logger = logging.getLogger("agentos.runtime.tools.mcp_run_readiness")

#: ``definition.inputs[]`` key of R-15.
REQUIRED_WITH_KEY = "required_with"
REASON_INPUT = "input_required_with"
REASON_NOT_CONNECTED = "server_not_connected"


def _given(value: Any) -> bool:
    return value is not None and not (isinstance(value, str) and not value.strip()) \
        and value != [] and value != {}


def _labels(definition: dict) -> dict[str, str]:
    return {str(i["name"]): str(i.get("label") or i["name"])
            for i in (definition.get("inputs") or []) if isinstance(i, dict) and i.get("name")}


def input_problems(definition: dict, inputs: dict) -> list[dict[str, Any]]:
    """R-15: each declared ``required_with`` input left empty while a partner is given."""
    labels, out = _labels(definition), []
    for decl in definition.get("inputs") or []:
        partners = decl.get(REQUIRED_WITH_KEY) if isinstance(decl, dict) else None
        if not partners or _given(inputs.get(decl.get("name"))):
            continue
        given = [p for p in partners if _given(inputs.get(p))]
        if given:
            name = str(decl["name"])
            out.append({"usage_id": "", "server_key": "", "skill_id": None,
                        "reason": REASON_INPUT,
                        "message": f"Có «{labels.get(given[0], given[0])}» thì cần nhập "
                                   f"«{labels.get(name, name)}»."})
    return out


def _input_conjuncts(guard: str, step_ids: set[str]) -> list[tuple[str, set[str]]]:
    """``(text, input names)`` of each top-level ``and`` conjunct of ``guard`` that reads
    run inputs only. Unparseable ⇒ ``[]`` (nothing can be decided: the step counts)."""
    from ..specs.guard import neutralize_fallbacks
    from ..specs.guard_algebra import referenced_roots

    try:
        tree = ast.parse(neutralize_fallbacks(guard), mode="eval")
    except SyntaxError:
        return []
    nodes, out = [tree.body], []
    while nodes:
        node = nodes.pop(0)
        if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.And):
            nodes[:0] = list(node.values)
            continue
        text = ast.unparse(node)
        roots = referenced_roots(text)
        if roots and not roots & (step_ids | {"fallbackvalue", "indexedvalue"}):
            out.append((text, roots))
    return out


def activating_inputs(step: dict, inputs: dict, step_ids: set[str]) -> set[str] | None:
    """``None`` when these inputs SKIP ``step`` (an inputs-only conjunct is cleanly false),
    else the input names its inputs-only conjuncts read (what turns the step on)."""
    from ..specs.guard import eval_guard_tristate

    guard = str(step.get("guard") or "").strip()
    names: set[str] = set()
    for text, roots in (_input_conjuncts(guard, step_ids) if guard else []):
        if eval_guard_tristate(text, dict(inputs)) is False:
            return None
        names |= roots
    return names


def _server(conn, tenant_id: str, server_key: str) -> dict | None:
    with conn.cursor() as cur:
        cur.execute("SELECT server_key, transport, base_url, display_name FROM mcp_servers "
                    "WHERE tenant_id = %s AND server_key = %s", (tenant_id, server_key))
        return cur.fetchone()


def _registry_unresolved(conn, server_key: str) -> bool:
    """Does the endpoint registry say ``server_key`` is not usable in THIS environment?"""
    from services.api.config_integrations import get_platform_environment

    from .mcp_endpoints import EndpointUnresolved, get_endpoint, resolve_active

    try:
        env = get_platform_environment()
    except ValueError as exc:
        logger.warning("run readiness: %s — registry rule skipped", exc)
        return False
    with conn.cursor() as cur:
        cur.execute("SELECT to_regclass('mcp_endpoints') AS t")
        row = cur.fetchone()
    if not (row or {}).get("t") or get_endpoint(conn, server_key, env) is None:
        return False
    try:
        resolve_active(conn, server_key, environment=env)
    except EndpointUnresolved:
        return True
    return False


def server_connected(conn, *, tenant_id: str, server_key: str) -> bool:
    """Can a call to ``server_key`` reach a real endpoint in this environment (module doc)."""
    row = _server(conn, tenant_id, server_key)
    if row is None:
        return True  # unknown server: the hub refuses it with its own reason
    if row.get("transport") == "aegis":
        from .mcp_aegis_result import aegis_endpoint

        return bool(aegis_endpoint(server_key, row.get("base_url")))
    return not _registry_unresolved(conn, server_key)


def not_connected(conn, *, tenant_id: str, definition: dict, inputs: dict,
                  usages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """R-6: one entry per system a step ACTIVATED by ``inputs`` calls that is not
    connected here; the sentence names the system and the input(s) to leave empty."""
    steps = {str(s.get("id")): s for s in definition.get("steps") or [] if isinstance(s, dict)}
    labels, seen, out = _labels(definition), {}, []
    for usage in usages:
        step = steps.get(str(usage.get("usage_id")))
        key = str(usage.get("server_key") or "")
        if step is None or not key:
            continue
        names = activating_inputs(step, inputs, set(steps))
        if names is None:
            continue
        if key not in seen:
            seen[key] = (set(), server_connected(conn, tenant_id=tenant_id, server_key=key),
                         usage)
        seen[key][0].update(names)
    for key, (names, connected, usage) in seen.items():
        if connected:
            continue
        row = _server(conn, tenant_id, key) or {}
        label = str(row.get("display_name") or key)
        fields = [f"«{labels.get(n, n)}»" for n in sorted(names) if n in labels]
        tail = (f" Bỏ trống ô {', '.join(fields)} để chạy phần còn lại của yêu cầu."
                if fields else " Quy trình này chưa chạy được ở đây.")
        out.append({"usage_id": usage.get("usage_id"), "server_key": key,
                    "skill_id": usage.get("skill_id"), "reason": REASON_NOT_CONNECTED,
                    "message": f"{label} chưa được nối ở môi trường này.{tail}"})
    return out


__all__ = ["REASON_INPUT", "REASON_NOT_CONNECTED", "REQUIRED_WITH_KEY", "activating_inputs",
           "input_problems", "not_connected", "server_connected"]
