"""An MCP read may choose its server/tool at run time, only inside a declared list (spec
ams-log-trace-multi-chain R-6, AD-4, AD-5; ``tools/mcp_targets``).

Pinned (red when the property is broken):
  * the catalog accepts ``server``/``tool`` as ONE ``${…}`` with ``allowed_targets`` and
    refuses a binding without it (and a binding with text around it);
  * the compiler keeps the binding, copies the list, refuses a bad list or a bound write;
    a literal step compiles exactly as before (no ``allowed_targets`` key);
  * the activity refuses a resolved pair outside the list (``McpTargetNotAllowed``,
    non-retryable) BEFORE any ledger / hub call, and calls a listed pair;
  * the build gate resolves every listed pair (highest level, same effects check);
  * readiness lists one usage per listed server and skips a server the tenant has no row
    for (AD-5); binding finds those (usage, server) pairs.
No database: the activity's own doors are replaced (same fakes as test_mcp_soft_read).
"""
from __future__ import annotations

import asyncio
import json
from contextlib import contextmanager
from pathlib import Path

import pytest

from services.runtime.activities import mcp_call as activity
from services.runtime.activities.mcp_target import McpTargetNotAllowed
from services.runtime.ai.mcp_step import McpStepError, compile_mcp_step
from services.runtime.specs.validator import validate_skill_spec
from services.runtime.tools import mcp_credentials_resolve as resolve
from services.runtime.tools.mcp_gate import McpGateError, mcp_step_levels
from services.runtime.tools.mcp_targets import call_targets, target_refusal

TARGETS = [{"server": "ict-log-read", "tool": "searchLogs"},
           {"server": "lc-log-read", "tool": "searchLogs"}]
BOUND = {"source": "mcp", "server": "${item.server}", "tool": "${item.tool}",
         "allowed_targets": TARGETS, "arguments": {"from": "${item.from}"}}
LITERAL = {"source": "mcp", "server": "ict-log-read", "tool": "searchLogs",
           "arguments": {"from": "${from}"}}
_FIXTURE = Path(__file__).parent / "fixtures" / "an_khoa_skill_spec.json"


def _step(params: dict, kind: str = "fetch", skill_type: str = "fetch",
          step_id: str = "s02_search") -> dict:
    op = {"id": "call", "kind": kind, "params": params}
    return {"id": step_id, "type": "ai_generated", "config": {"skill_spec": {
        "skill_id": "k", "skill_type": skill_type, "operations": [op], "outputs": []}}}


# ── schema ────────────────────────────────────────────────────────────────────

def _schema_errors(params: dict) -> list[str]:
    spec = json.loads(_FIXTURE.read_text(encoding="utf-8"))
    spec["operations"] = [{"id": "op_fetch", "kind": "fetch", "params": params}]
    return [f"{e.path}: {e.message}" for e in validate_skill_spec(spec).errors
            if e.code == "schema"]


def test_the_catalog_accepts_a_binding_with_its_list_and_a_literal_as_before():
    assert _schema_errors(BOUND) == []
    assert _schema_errors(LITERAL) == []
    assert _schema_errors({**BOUND, "allowed_targets": "${allowed_targets}"}) == []  # usage slot


@pytest.mark.parametrize("params", [
    {k: v for k, v in BOUND.items() if k != "allowed_targets"},
    {**LITERAL, "tool": "${item.tool}"},
    {**BOUND, "server": "log-${item.chain}"},              # text around the binding
    {**BOUND, "allowed_targets": []},
    {**BOUND, "allowed_targets": [{"server": "${x}", "tool": "searchLogs"}]},
    {**BOUND, "allowed_targets": [TARGETS[0], TARGETS[0]]},
])
def test_the_catalog_refuses_a_binding_without_a_literal_list(params):
    assert _schema_errors(params)


# ── compile ───────────────────────────────────────────────────────────────────

def test_the_compiler_keeps_the_binding_and_copies_the_list():
    inputs = compile_mcp_step(_step(BOUND))["inputs"]
    assert inputs["server"] == "${item.server}" and inputs["tool"] == "${item.tool}"
    assert inputs["allowed_targets"] == TARGETS


def test_a_literal_step_compiles_as_before():
    inputs = compile_mcp_step(_step(LITERAL))["inputs"]
    assert "allowed_targets" not in inputs
    assert (inputs["server"], inputs["tool"]) == ("ict-log-read", "searchLogs")


@pytest.mark.parametrize(("params", "match"), [
    ({k: v for k, v in BOUND.items() if k != "allowed_targets"}, "need allowed_targets"),
    ({**BOUND, "allowed_targets": "${allowed_targets}"}, "no binding"),  # slot left unfilled
    ({**BOUND, "allowed_targets": [{"server": "x"}]}, "literal pairs"),
    ({**BOUND, "server": "ict-log-read"}, "never match the literal server"),
    ({**LITERAL, "allowed_targets": [TARGETS[1]]}, "never match"),
])
def test_the_compiler_refuses_a_bad_list(params, match):
    with pytest.raises(McpStepError, match=match):
        compile_mcp_step(_step(params))


def test_a_write_names_its_target_literally():
    with pytest.raises(McpStepError, match="READ"):
        compile_mcp_step(_step({k: v for k, v in BOUND.items() if k != "source"},
                               "tool_call", "action"))


# ── run ───────────────────────────────────────────────────────────────────────

@pytest.fixture
def run_call(monkeypatch):
    """The activity with its doors replaced; records whether the hub was dialled."""
    from services.runtime import session_runner_gate
    from services.runtime.tools import (mcp_approval_audit, mcp_client_hub, mcp_external_call,
                                        mcp_user_token)

    seen: dict = {"hub": [], "claim": 0}

    class Outcome:
        output = {"hits": []}
        latency_ms = 1
        identity = None

        class policy:  # noqa: N801 - attribute bag
            delegation_level, policy_revision, effects = "L0", 1, "read"
            token_strategy, zone = "skill_owner_secret", "internal"

    async def hub(*_a, **k):
        seen["hub"].append((k["server_key"], k["tool_name"]))
        Outcome.egress = {}
        return Outcome

    @contextmanager
    def connection(_ctx, _store):
        yield type("Conn", (), {"commit": lambda self: None})()

    def claim(*_a, **_k):
        seen["claim"] += 1

    monkeypatch.setattr(mcp_client_hub, "call_tool", hub)
    monkeypatch.setattr(mcp_external_call, "zone_lookup", lambda *_a, **_k: lambda _k2: "internal")
    monkeypatch.setattr(mcp_approval_audit, "gating_approval", lambda *_a, **_k: None)
    monkeypatch.setattr(mcp_approval_audit, "approval_audit_fields", lambda *_a, **_k: {})
    monkeypatch.setattr(mcp_user_token, "load_user_token", lambda *_a, **_k: None)
    monkeypatch.setattr(session_runner_gate, "resolve_run_actor", lambda _c: "u")
    monkeypatch.setattr(activity, "activity_connection", connection)
    monkeypatch.setattr(activity, "_claim_or_reuse", claim)
    monkeypatch.setattr(activity, "_finish", lambda *_a, **_k: None)
    monkeypatch.setattr(activity, "activity_audit", lambda *_a, **_k: None)

    def run(server: str, tool: str):
        ctx = {"store": object(), "vault": object(), "run_id": "r1", "vars": {"chain": "t1"}}
        call = {**compile_mcp_step(_step(BOUND))["inputs"], "server": server, "tool": tool,
                "step_id": "s02_search[0]"}
        return asyncio.run(activity.mcp_call(ctx, **call))

    run.seen = seen
    return run


def test_a_listed_pair_is_called(run_call):
    assert run_call("lc-log-read", "searchLogs")["server"] == "lc-log-read"
    assert run_call.seen["hub"] == [("lc-log-read", "searchLogs")]


def test_an_unlisted_pair_is_refused_before_any_call(run_call):
    with pytest.raises(McpTargetNotAllowed) as caught:
        run_call("vac-log-read", "searchLogs")
    assert caught.value.non_retryable and caught.value.type == "McpTargetNotAllowed"
    assert "vac-log-read.searchLogs" in str(caught.value)
    assert "ict-log-read.searchLogs" in str(caught.value)  # names the allowed list
    assert run_call.seen == {"hub": [], "claim": 0}


def test_a_literal_step_has_nothing_to_check():
    assert target_refusal({"server": "a", "tool": "b"}, "a", "b") is None
    assert target_refusal({"allowed_targets": "bad"}, "a", "b")  # malformed ⇒ refused


# ── build gate ────────────────────────────────────────────────────────────────

def _definition(params: dict = BOUND) -> dict:
    return {"steps": [compile_mcp_step(_step(params))]}


def test_the_gate_resolves_every_listed_pair_and_keeps_the_highest_level():
    asked: list = []

    def lookup(server, tool):
        asked.append((server, tool))
        return {"effects": "read", "delegation_level": "L2" if server == "lc-log-read" else "L0"}

    assert mcp_step_levels(_definition(), tool_lookup=lookup) == {"s02_search": "L2"}
    assert asked == [(t["server"], t["tool"]) for t in TARGETS]
    assert mcp_step_levels(_definition(LITERAL)) == {"s02_search": "L0"}


def test_the_gate_refuses_a_listed_write_and_a_bound_step_without_its_list():
    def lookup(server, _tool):
        return {"effects": "write" if server == "lc-log-read" else "read",
                "delegation_level": "L3"}

    with pytest.raises(McpGateError, match="ERR_MCP_BINDING"):
        mcp_step_levels(_definition(), tool_lookup=lookup)
    stripped = _definition()
    stripped["steps"][0]["inputs"].pop("allowed_targets")  # e.g. a hand-edited definition
    with pytest.raises(McpGateError, match="need allowed_targets"):
        mcp_step_levels(stripped)


# ── credentials ───────────────────────────────────────────────────────────────

def test_usages_are_one_per_listed_server():
    usages = resolve.definition_usages(_definition())
    assert [(u["usage_id"], u["server_key"]) for u in usages] == [
        ("s02_search", "ict-log-read"), ("s02_search", "lc-log-read")]
    assert [u["server_key"] for u in resolve.definition_usages(_definition(LITERAL))] == [
        "ict-log-read"]
    assert call_targets({"server": "${x}", "tool": "t"}) == []  # bound, no list: no usage


def test_readiness_asks_only_for_servers_the_tenant_has(monkeypatch):
    """AD-5: the tenant has only the ICT server ⇒ no missing LC credential."""
    monkeypatch.setattr(resolve, "usage_strategies",
                        lambda *_a, **_k: {"ict-log-read": resolve.STRATEGY})
    monkeypatch.setattr(resolve, "_usage_state", lambda *_a, **_k: ("missing", None))
    monkeypatch.setattr(resolve, "_message", lambda *_a, **_k: "thiếu")
    missing = resolve.missing_credentials(object(), tenant_id="fptshop", workflow_id="w",
                                          definition=_definition())
    assert [(m["usage_id"], m["server_key"]) for m in missing] == [
        ("s02_search", "ict-log-read")]
