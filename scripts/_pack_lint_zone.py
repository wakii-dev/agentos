"""Network-zone checks of ``scripts/pack_lint.py`` (spec mcp-external-gateway T-9, R-8).

A server's zone is read from its two sources and they must agree:

* the factory catalog — ``dwf_catalog.ZONE`` / ``zone_of`` (absent = ``internal``);
* the tool contract — the mock fixture's ``"zone"`` (``tools/mcp_mock/fixtures``), the
  file the adapter and the gateway are rendered from.

Checks:

* ``zone`` (pack): a workflow that calls an external-zone tool declares ``data_purpose``
  and ``data_classes`` (spec §Design data-class policy: ``unclassified`` ⇒ blocked); the
  catalog and the contract name the same zone. (The approval of an external-zone WRITE
  is ``check_approvals``: ``dwf_catalog.gate_level`` floors it at L3.)
* ``zone`` (gateway values): the INTERNAL gateway registers no external-zone server — a
  vendor SaaS tool is reached only through ``agentos-mcp-external-gateway``.

A server whose zone cannot be read is judged by the other source; a contract-only
external server is external (fail-safe: a vendor tool never lands on the internal side).
"""
from __future__ import annotations

from typing import Any

from _pack_lint_checks import Finding

from services.runtime.tools.mcp_gate import MCP_ACTIVITY
from services.runtime.tools.mcp_targets import call_targets

EXTERNAL = "external"
INTERNAL = "internal"


def contract_zone(server: str) -> str | None:
    """The zone the tool contract (mock fixture) declares, ``None`` without a contract."""
    from tools import mcp_mock

    if server not in mcp_mock.server_keys():
        return None
    return str(mcp_mock.load_fixture(server).get("zone") or INTERNAL)


def zone_of(server: str, catalog: Any) -> str:
    """``external`` when EITHER source says so (fail-safe), else ``internal``."""
    zones = {catalog.zone_of(server), contract_zone(server)}
    return EXTERNAL if EXTERNAL in zones else INTERNAL


def _calls(definition: dict) -> list[tuple[str, str, str]]:
    """``(step id, server, tool)`` per tool a call may reach (bound: each allowed pair)."""
    return [(str(s.get("id")), server, tool) for s in definition.get("steps") or []
            if isinstance(s, dict) and s.get("activity") == MCP_ACTIVITY
            for server, tool in call_targets(s.get("inputs") or {})]


def check_zone(workflow: dict, definition: dict, ctx, where: str) -> list[Finding]:
    out: list[Finding] = []
    external = []
    for step_id, server, tool in _calls(definition):
        declared = contract_zone(server)
        listed = ctx.catalog.zone_of(server)
        in_catalog = (server, tool) in ctx.catalog.TOOL_EFFECT
        if declared is not None and in_catalog and declared != listed:
            out.append(Finding("zone", f"{where}.step[{step_id}]",
                               f"{server} is zone {listed!r} in dwf_catalog but "
                               f"{declared!r} in its tool contract — one zone per server"))
        if zone_of(server, ctx.catalog) == EXTERNAL:
            external.append(f"{server}.{tool}")
    if external:
        for key in ("data_purpose", "data_classes"):
            if not workflow.get(key):
                out.append(Finding("zone", f"{where}.{key}",
                                   f"calls external-zone tools {sorted(set(external))[:3]} "
                                   f"but declares no {key} — data leaving for a vendor "
                                   "must be classified (unclassified ⇒ blocked)"))
    return out


def gateway_targets(values: Any) -> list[str]:
    """Target names of an agentgateway values document (``[]`` when it has none)."""
    try:
        targets = values["agentgateway-standalone"]["config"]["mcp"]["targets"]
    except (KeyError, TypeError):
        return []
    return [str(t.get("name")) for t in targets or [] if isinstance(t, dict)]


def check_internal_gateway(values: Any, catalog: Any, where: str = "$") -> list[Finding]:
    """No external-zone server is a target of the INTERNAL gateway's values."""
    return [Finding("zone", f"{where}.targets[{name}]",
                    f"{name} is an external-zone server — it is served only by the external "
                    "MCP gateway, never registered on the internal one")
            for name in gateway_targets(values) if zone_of(name, catalog) == EXTERNAL]


__all__ = ["check_internal_gateway", "check_zone", "contract_zone", "gateway_targets",
           "zone_of"]
