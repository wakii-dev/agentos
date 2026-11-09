"""``for_each.actor_fallback: "approver"`` (spec ams-w1-auto-access-monitor R-13).

Offline (no PG): the stamp, the validation and the hub's strategy switch.

Red when reverted:
  * blank actor + opt-in ⇒ approver identity  → test_blank_actor_with_fallback_acts_as_approver
  * blank actor, no opt-in ⇒ unchanged (final) → test_blank_actor_without_fallback_stays_item_actor
  * named actor ⇒ never falls back             → test_named_actor_never_falls_back
  * stamp / validation                         → test_child_step_* / test_actor_fallback_*
"""
from __future__ import annotations

import asyncio
import dataclasses

import pytest

from services.runtime.step_for_each import (
    ITEM_ACTOR_FALLBACK_INPUT, child_step, config_problems,
)
from services.runtime.tools import mcp_client_hub, mcp_person_pat
from services.runtime.tools.mcp_actor_subject import approver_fallback
from services.runtime.tools.mcp_client_hub import CallIdentity, McpCallError
from services.runtime.tools.mcp_gate import RESERVED_CALL_INPUTS


@dataclasses.dataclass(frozen=True)
class _Policy:
    token_strategy: str = "item_actor_pat"
    server_key: str = "jira-write"
    tool_name: str = "jira_add_comment"
    tenant_id: str = "fptshop"
    transport: str = "aegis"
    zone: str = "internal"


def _step(fallback=None):
    fe = {"over": "${s.rows}", "as": "item", "actor_from": "${item.monitor_email}"}
    if fallback is not None:
        fe["actor_fallback"] = fallback
    return {"id": "s05", "type": "mcp", "for_each": fe,
            "inputs": {"step_id": "s05", "server": "jira-write", "tool": "x"}}


def test_child_step_stamps_fallback_only_for_a_blank_actor():
    blank = child_step(_step("approver"), 0, {"key": "A-1", "monitor_email": ""})
    assert blank["inputs"][ITEM_ACTOR_FALLBACK_INPUT] == "approver"
    assert "_item_actor_sub" not in blank["inputs"]
    named = child_step(_step("approver"), 0, {"key": "A-1", "monitor_email": "m@x.vn"})
    assert ITEM_ACTOR_FALLBACK_INPUT not in named["inputs"]
    assert named["inputs"]["_item_actor_sub"] == "m@x.vn"


def test_child_step_without_opt_in_stamps_no_fallback():
    child = child_step(_step(), 0, {"monitor_email": ""})
    assert ITEM_ACTOR_FALLBACK_INPUT not in child["inputs"]


def test_actor_fallback_validation():
    assert config_problems(_step("approver")) == []
    assert any("actor_fallback" in p for p in config_problems(_step("runner")))
    no_actor = _step("approver")
    del no_actor["for_each"]["actor_from"]
    assert any("actor_fallback" in p for p in config_problems(no_actor))


def test_fallback_input_is_reserved():
    assert ITEM_ACTOR_FALLBACK_INPUT in RESERVED_CALL_INPUTS


def test_named_actor_never_falls_back():
    p = _Policy()
    out = approver_fallback(p, {"item_actor_sub": "m@x.vn", "item_actor_fallback": "approver"})
    assert out.token_strategy == "item_actor_pat"


@pytest.fixture
def seen(monkeypatch):
    calls = []

    def _person(policy, **kw):
        calls.append(("person", policy.token_strategy))
        return CallIdentity(kind="user", sub="approver.one")

    def _item(policy, **kw):
        calls.append(("item", policy.token_strategy))
        raise mcp_person_pat._final("no actor named")

    monkeypatch.setattr(mcp_person_pat, "person_identity", _person)
    monkeypatch.setattr(mcp_person_pat, "item_actor_identity", _item)
    return calls


def _resolve(usage):
    return asyncio.run(mcp_client_hub._resolve_token(
        _Policy(), principal_token=None, vault=object(), worker_id="w", conn=object(),
        usage=usage))


def test_blank_actor_with_fallback_acts_as_approver(seen):
    ident = _resolve({"run_id": "r", "usage_id": "s05", "item_actor_sub": None,
                      "item_actor_fallback": "approver"})
    assert ident.sub == "approver.one" and seen == [("person", "approver_pat")]


def test_blank_actor_without_fallback_stays_item_actor(seen):
    with pytest.raises(McpCallError):
        _resolve({"run_id": "r", "usage_id": "s05", "item_actor_sub": None})
    assert seen == [("item", "item_actor_pat")]


def test_named_actor_without_pat_is_not_rerouted(seen):
    with pytest.raises(McpCallError):
        _resolve({"item_actor_sub": "m@x.vn", "item_actor_fallback": "approver"})
    assert seen == [("item", "item_actor_pat")]
