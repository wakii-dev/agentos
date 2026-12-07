"""approval-policy-admin — the policy decision without a database
(``services/runtime/approval_step_policy.py``).

The SQL (store, migration, RLS, the engine branch) is covered by
``test_approval_step_policy.py`` (PG harness); here the store and the reads are stubbed so
every decision rule runs anywhere.

Red when reverted:
  * R-2 flow key of a tenant instance        → ``test_flow_key_*``
  * R-11 step fingerprint                     → ``test_fingerprint_*``
  * R-3 mode/fallback pairs                   → ``test_check_mode_*``
  * R-4 inherit_parent + fallback, AD-7       → ``test_inherit_*``
  * R-7 admin checked only for approver_pat   → ``test_auto_*``
  * R-11 changed step ⇒ needs_review          → ``test_changed_step_*``
  * R-13 metric                               → ``test_metric_counts_each_outcome``
"""
from __future__ import annotations

from contextlib import contextmanager

import pytest
from prometheus_client import REGISTRY

from services.runtime import approval_auto_rules as rules
from services.runtime import approval_step_policy as policy
from services.runtime.tools import mcp_external_call

TENANT, WORKFLOW, RUN, STEP = "long_chau", "wf_flow.long_chau", "run_c", "s03_approval"
FLOW = "wf_flow"
DEFINITION = {"_pack_ref": {"pack_id": "p", "workflow_id": FLOW}, "steps": [
    {"id": "s01_read", "type": "activity"},
    {"id": STEP, "type": "approval", "title": "Xác nhận", rules.ALLOW_FLAG: True,
     "depends_on": ["s01_read"]},
    {"id": "s04_write", "type": "activity", "activity": "mcp_call", "depends_on": [STEP],
     "inputs": {"step_id": "s04_write", "server": "tracker-write", "tool": "comment"},
     "mcp_for": {"skill_id": "tracker-comment"}},
]}


# ── pure ─────────────────────────────────────────────────────────────────────

def test_flow_key_is_the_pack_workflow_id_of_a_tenant_instance():
    assert policy.flow_key_of(WORKFLOW, DEFINITION) == FLOW


@pytest.mark.parametrize("definition", [None, {}, {"_pack_ref": "x"},
                                        {"_pack_ref": {"workflow_id": "  "}}])
def test_flow_key_falls_back_to_the_workflow_id(definition):
    assert policy.flow_key_of("wf_own", definition) == "wf_own"


def _copy(definition: dict) -> dict:
    import copy

    return copy.deepcopy(definition)


def test_fingerprint_is_stable_across_an_unrelated_change():
    other = _copy(DEFINITION)
    other["version"] = "9.9.9"
    other["steps"][0]["title"] = "khác"
    assert policy.step_fingerprint(other, STEP) == policy.step_fingerprint(DEFINITION, STEP)
    assert policy.step_fingerprint(DEFINITION, STEP)


def test_fingerprint_changes_with_the_step_or_its_writes():
    base = policy.step_fingerprint(DEFINITION, STEP)
    titled = _copy(DEFINITION)
    titled["steps"][1]["title"] = "Xác nhận lại"
    guarded = _copy(DEFINITION)
    guarded["steps"][1]["guard"] = "x == 1"
    moved = _copy(DEFINITION)
    moved["steps"][2]["inputs"]["server"] = "tracker-admin"
    for changed in (titled, guarded, moved):
        assert policy.step_fingerprint(changed, STEP) != base


def test_fingerprint_of_a_removed_step_is_none():
    gone = _copy(DEFINITION)
    gone["steps"].pop(1)
    assert policy.step_fingerprint(gone, STEP) is None


@pytest.mark.parametrize("mode, fallback", [
    ("require", None), ("auto", None), ("inherit_parent", "require"),
    ("inherit_parent", "auto")])
def test_check_mode_accepts_the_valid_pairs(mode, fallback):
    policy.check_mode(mode, fallback)


@pytest.mark.parametrize("mode, fallback, reason", [
    ("inherit_parent", None, "bad_fallback"), ("auto", "require", "bad_fallback"),
    ("require", "auto", "bad_fallback"), ("inherit_parent", "inherit_parent", "bad_fallback"),
    ("sometimes", None, "bad_mode")])
def test_check_mode_refuses_a_bad_pair(mode, fallback, reason):
    with pytest.raises(policy.PolicyError) as err:
        policy.check_mode(mode, fallback)
    assert err.value.reason == reason


def test_uses_admin_pat_only_when_the_admin_can_be_decided_for():
    assert policy.uses_admin_pat("auto", None)
    assert policy.uses_admin_pat("inherit_parent", "auto")
    assert not policy.uses_admin_pat("inherit_parent", "require")
    assert not policy.uses_admin_pat("require", None)


# ── rule_for_run ─────────────────────────────────────────────────────────────

class _Store:
    def __init__(self):
        self.audits: list[tuple[str, dict]] = []

    def get_run(self, run_id):
        return {"run_id": run_id, "tenant_id": TENANT, "workflow_id": WORKFLOW,
                "parent_run_id": "run_p", "initiator": "user:r"}

    @contextmanager
    def _conn(self):
        yield None

    def find_open_approval(self, run_id, step_id, include_terminal=False):
        return None

    def audit(self, *, run_id, event_type, payload, **_kw):
        self.audits.append((event_type, payload))


def _policy(mode: str, fallback: str | None = None, **extra) -> dict:
    return {"id": 3, "tenant_id": TENANT, "flow_key": FLOW, "step_id": STEP, "mode": mode,
            "fallback": fallback, "set_by": "admin.sub", "setter_departments": [],
            "status": policy.ACTIVE,
            "step_fingerprint": policy.step_fingerprint(DEFINITION, STEP), **extra}


@pytest.fixture
def world(monkeypatch):
    """The run's definition, its policy, no parent approver, no PAT-attributed rows."""
    state = {"policy": None, "parent": (None, None), "pat_servers": [], "person": None,
             "current": True, "flagged": [], "asked": [], "keys": []}
    monkeypatch.setattr(mcp_external_call, "run_definition",
                        lambda conn, run_id: (DEFINITION, ()))

    def current(conn, *, tenant_id, flow_key, step_id):
        state["keys"].append((tenant_id, flow_key, step_id))
        return state["policy"]

    def person(store, conn, **k):
        state["asked"].append(k["person"])
        return state["person"]

    monkeypatch.setattr(policy, "current_policy", current)
    monkeypatch.setattr(policy, "initiator_may_decide", lambda *a, **k: False)
    from services.runtime.tools import mcp_credentials_resolve
    monkeypatch.setattr(mcp_credentials_resolve, "usage_strategies", lambda *a, **k: {})
    monkeypatch.setattr(rules, "_parent_rule", lambda *a, **k: state["parent"])
    monkeypatch.setattr(rules, "_approver_pat_servers", lambda conn, **k: state["pat_servers"])
    monkeypatch.setattr(rules, "_person_refusal", person)
    monkeypatch.setattr(policy, "_runs_current_version", lambda conn, **k: state["current"])
    monkeypatch.setattr(policy, "mark_status",
                        lambda conn, *, tenant_id, policy_id, status, reason:
                        state["flagged"].append((status, reason)))
    return state


@pytest.mark.parametrize("found", [None, "require", "needs_attention", "needs_review"])
def test_no_live_active_policy_waits_for_a_human(world, found):
    if found == "require":
        world["policy"] = _policy("require")
    elif found:
        world["policy"] = _policy("auto", status=found)
    assert policy.rule_for_run(_Store(), RUN, STEP, planned_actions=[]) is None


def test_the_policy_is_read_by_flow_key_for_a_tenant_instance(world):
    world["policy"] = _policy("auto")
    rule = policy.rule_for_run(_Store(), RUN, STEP, planned_actions=[])
    assert world["keys"] == [(TENANT, FLOW, STEP)]
    assert rule == {"id": "policy:3", "enabled_by": "admin.sub", "mode": "auto",
                    "tenant_id": TENANT, "workflow_id": WORKFLOW, "step_id": STEP,
                    "status": policy.ACTIVE}


def test_auto_with_item_actor_writes_never_checks_the_admin(world):
    world["policy"] = _policy("auto")
    world["person"] = rules.PAT_MISSING  # would refuse if asked
    assert policy.rule_for_run(_Store(), RUN, STEP, planned_actions=[])["id"] == "policy:3"
    assert world["asked"] == [] and world["flagged"] == []


def test_auto_with_an_approver_pat_write_checks_the_admin_and_flags(world):
    world["policy"] = _policy("auto")
    world["pat_servers"] = ["tracker-admin"]
    world["person"] = rules.PAT_MISSING
    store = _Store()
    assert policy.rule_for_run(store, RUN, STEP, planned_actions=[]) is None
    assert world["asked"] == ["admin.sub"]
    assert world["flagged"] == [(policy.NEEDS_ATTENTION, rules.PAT_MISSING)]
    assert [e for e, _ in store.audits] == ["approval.step_policy.needs_attention"]


def test_auto_with_a_directory_outage_waits_without_flagging(world):
    world["policy"] = _policy("auto")
    world["pat_servers"] = ["tracker-admin"]
    world["person"] = rules.DIRECTORY_UNAVAILABLE
    assert policy.rule_for_run(_Store(), RUN, STEP, planned_actions=[]) is None
    assert world["flagged"] == []


def test_inherit_uses_the_parents_human_approver(world):
    world["policy"] = _policy("inherit_parent", "require")
    world["parent"] = ({"id": "parent:a1", "enabled_by": "w6.approver"}, None)
    rule = policy.rule_for_run(_Store(), RUN, STEP, planned_actions=[])
    assert rule["id"] == "parent:a1" and rule["enabled_by"] == "w6.approver"
    assert rule["mode"] == policy.INHERIT_PARENT


def test_inherit_without_a_human_parent_applies_fallback_require(world):
    world["policy"] = _policy("inherit_parent", "require")
    assert policy.rule_for_run(_Store(), RUN, STEP, planned_actions=[]) is None


def test_inherit_without_a_human_parent_applies_fallback_auto(world):
    world["policy"] = _policy("inherit_parent", "auto")
    rule = policy.rule_for_run(_Store(), RUN, STEP, planned_actions=[])
    assert rule["enabled_by"] == "admin.sub" and rule["mode"] == policy.FALLBACK_AUTO


def test_inherit_with_a_refused_parent_approver_never_falls_back(world):
    """AD-7 (OQ-3): a person upstream who may not stand behind the run ⇒ a human."""
    world["policy"] = _policy("inherit_parent", "auto")
    world["parent"] = (None, rules.INITIATOR)
    store = _Store()
    assert policy.rule_for_run(store, RUN, STEP, planned_actions=[]) is None
    assert store.audits[-1][0] == "approval.parent_approver.refused"


@pytest.mark.parametrize("current, flagged", [(True, 1), (False, 0)])
def test_changed_step_needs_review_and_flags_only_on_the_current_version(world, current,
                                                                          flagged):
    world["policy"] = _policy("auto", step_fingerprint="old")
    world["current"] = current
    store = _Store()
    assert policy.rule_for_run(store, RUN, STEP, planned_actions=[]) is None
    assert len(world["flagged"]) == flagged
    assert [e for e, _ in store.audits] == ["approval.step_policy.needs_review"]


def test_changed_step_that_lost_eligibility_needs_review(world, monkeypatch):
    world["policy"] = _policy("auto")
    monkeypatch.setattr(rules, "step_refusal", lambda d, s: rules.NOT_ALLOWED)
    assert policy.rule_for_run(_Store(), RUN, STEP, planned_actions=[]) is None
    assert world["flagged"] == [(policy.NEEDS_REVIEW, rules.NOT_ALLOWED)]


def _sample(mode: str, outcome: str) -> float:
    return REGISTRY.get_sample_value("agentos_approval_step_policy_total",
                                     {"mode": mode, "outcome": outcome}) or 0.0


def test_metric_counts_each_outcome(world):
    before = _sample("inherit_parent", "fallback_require")
    world["policy"] = _policy("inherit_parent", "require")
    policy.rule_for_run(_Store(), RUN, STEP, planned_actions=[])
    assert _sample("inherit_parent", "fallback_require") == before + 1
    before = _sample("auto", "auto_approved")
    world["policy"] = _policy("auto")
    policy.rule_for_run(_Store(), RUN, STEP, planned_actions=[])
    assert _sample("auto", "auto_approved") == before + 1
