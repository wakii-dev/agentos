"""#2302 G8 fix4 — wf_ams_inc_12_1 against docs/ams-e2e-flow-standard.md (B duyệt 2026-11-20).

* §3 quy ước 1 — every RSA ICT / PIS read acts as the ticket's Monitor, as INC-03.1: the ticket's
  ``monitor_email`` (s00b) rides on each read item and ``for_each.actor_from`` reads it, the two
  servers are ``item_actor_sso`` for THIS workflow only; the ticket + its images stay on the
  owner's Jira credential (INC-03.1 ``skill_owner_secret``); the Log Center keeps its API key.
* A Monitor without a session: the platform parks the run (``awaiting_login`` for that Monitor) —
  the pack's ``on_item_error: continue`` never turns the wait into an item failure (the golden
  harness does not model sessions, so it is pinned here on the real ``step_for_each.run_items``).
* §4.2 — the W1-02 card carries ``monitor`` (the ticket's ``monitor_name``), ``assignee_team``
  (the conclusion row's team: none in ams_w3_conclusions yet ⇒ empty ⇒ W1-02 assigns by PL) and
  ``business_keys`` assignee_team / pl / monitor.

No Monitor ⇒ 0 reads + degraded is a golden case (``c121_no_monitor_degraded_no_read``). A lookup
error is a system fault since ci #2352 D-2 (AD-64): the platform holds the W1-04 hand-off and the
run is failed («Chạy lỗi», rerun), golden ``c121_pis_lookup_error`` … Red when reverted: each test.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from services.runtime import step_for_each as fe
from services.runtime.executor import _resolve_value
from services.runtime.operations.base import AwaitingLoginError
from services.runtime.session_resume import is_awaiting_login_failure
from services.runtime.workforce_seed import load_pack
from services.tests._golden_fake_engine import compile_workflows, run_golden
from services.tests._w3_inc121_doubles import INC121, doubles

PACK_ID = "ams-w3-finance-reconciliation"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden" / f"{INC121}.jsonl"
AS_MONITOR = ("ict-order-read", "ict-pis-read", "ict-pis-portal-read")
READS = ("s03a_get_order_check_snapshot", "s03b_get_order_by_order_code",
         "s04a_get_transaction_status_by_order_code",
         "s04a2_find_transaction_status_by_code")  # #2783: portal re-lookup, same Monitor
# spec ams-inc-12-1-ncc-log: the log read loops log_items (not lookup_items), same Monitor
LOG_READS = ("s04c_search_pis_partner_call_logs",)
G = "s00b_ticket_facts"


def _wf(pack: dict | None = None) -> dict:
    return next(w for w in (pack or load_pack(PACK_ID))["workflows"] if w["id"] == INC121)


def _steps(pack: dict | None = None) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(pack)["definition"]["steps"]}


def _derivation(step: dict, name: str) -> str:
    return next(d["expr"] for d in step["params"]["derivations"] if d["as"] == name)


def test_every_system_read_acts_as_the_tickets_monitor():
    pack = load_pack(PACK_ID)
    assert _wf(pack)["definition"]["mcp_server_strategies"] == {
        "ict-order-read": "item_actor_sso", "ict-pis-read": "item_actor_sso",
        # #2783: s04a2 re-looks-up the type on the PIM portal as the same Monitor
        "ict-pis-portal-read": "item_actor_sso",
        # spec ams-inc-12-1-ncc-log: the log read keeps its API key (skill-owner secret)
        "ict-log-read": "skill_owner_secret",
        "jira-files": "skill_owner_secret", "jira-requester-read": "skill_owner_secret"}
    servers = {s["server_key"]: s for s in pack["mcp_servers"]}
    # the pack defaults stay: only INC-12.1 overrides them (no other W3 workflow inherits it)
    assert [servers[k]["token_strategy"] for k in AS_MONITOR] == ["user", "user", "user"]
    # spec ams-inc-12-1-ncc-log (OQ-3): the log read is back — API key, no person, Monitor email
    # stamped per item through the step's actor_from
    assert servers["ict-log-read"]["token_strategy"] == "skill_owner_secret"
    assert servers["ict-log-read"]["allow_tools"] == ["searchPisPartnerCallLogs"]
    others = [w["id"] for w in pack["workflows"]
              if w["id"] != INC121 and (w["definition"].get("mcp_server_strategies") or {})]
    assert others == ["wf_ams_inc_12_2"]  # #2579: INC-12.2 reads the PIM list as the Monitor too
    steps = _steps(pack)
    facts = steps[G]
    assert facts["inputs"]["rows"][0]["monitor_email"] == "${s00a_jira_get_issue.monitor_email?}"
    assert "'monitor_email': col['monitor']" in _derivation(facts, "lookup_items")
    assert _derivation(facts, "lookup") == \
        "1 if col['ready'] == 1 and col['has_monitor'] == 1 else 0"
    for sid in READS:
        each = steps[sid]["for_each"]
        assert each["over"] == "${s00b_ticket_facts.rows_derived.0.lookup_items}", sid
        assert each.get("actor_from") == "${%s.monitor_email}" % each["as"], sid
        assert each["on_item_error"] == "continue", sid  # AD-34 kept
    # the snapshot is the hard read: a soft read would degrade the gateway's 401 (no wait)
    assert steps["s03a_get_order_check_snapshot"]["skill_ref"]["version"] == "1.0.0"
    # spec ams-inc-12-1-ncc-log (OQ-1/OQ-3): the log read loops the derived log_items (a ~24 h
    # window per transaction) as the ticket's Monitor; never a hard stop
    each = steps["s04c_search_pis_partner_call_logs"]["for_each"]
    assert each["over"] == "${s04b_pis_facts.rows_derived.0.log_items}"
    assert each["actor_from"] == "${txn.monitor_email}"
    assert each["on_item_error"] == "continue" and each["max_items"] == 5


def _records(value):
    """A table output as rows (a frame envelope carries them under ``records``)."""
    return value["records"] if isinstance(value, dict) and "records" in value else value or []


def _golden_runs(tmp_path, monkeypatch):
    workflows = compile_workflows(load_pack(PACK_ID), "fptshop")
    code, _scores, engine = run_golden(GOLDEN, tmp_path, workflows, tenant="fptshop",
                                       **doubles(monkeypatch))
    assert code == 0
    cases = {}
    for line in GOLDEN.read_text(encoding="utf-8").splitlines()[1:]:
        case = json.loads(line)
        cases[case["trigger"]["inputs"]["issue_key"]] = case
    for state in engine._state.values():
        vars_ = state["vars"]
        if state["compiled"].canonical.split(".")[0] != INC121:
            continue
        issue = cases[vars_["issue_key"]]["mock"]["records"]["jira-requester-read"][0]
        yield vars_, {s["id"]: s for s in state["compiled"].definition["steps"]}, \
            issue["outputs"]["jira_get_issue"]


def test_each_read_item_names_the_tickets_monitor(tmp_path, monkeypatch):
    """The per-item identity the platform stamps (``_item_actor_sub``) is the ticket's Monitor on
    every read of every looked-up run; a run without one has no read item at all."""
    seen = 0
    for vars_, steps, issue in _golden_runs(tmp_path, monkeypatch):
        facts = _records(vars_[G]["rows_derived"])[0]
        email = issue.get("monitor_email") or ""
        if facts["lookup"] == 0:
            assert facts["lookup_items"] == []
            continue
        assert email and facts["monitor"] == email
        for sid in READS + LOG_READS:
            step = steps[sid]
            if vars_.get(sid, {}).get("skipped"):
                continue
            items = fe.resolve_items(step, vars_, _resolve_value)
            if sid in LOG_READS and not items:
                continue  # no PIS transaction code to read the call log for
            assert items, sid
            for i, item in enumerate(items):
                assert fe.child_step(step, i, item)["inputs"].get("_item_actor_sub") == email, sid
                seen += 1
    assert seen > 40


@pytest.mark.parametrize("sid", READS)
def test_a_monitor_without_a_session_parks_the_run_not_the_item(sid):
    """The gateway's 401 for the Monitor becomes the activity's ``AwaitingLoginError``
    (``mcp_item_actor_sso`` → ``park_if_person_wait``, platform-tested); here the pack's own
    ``on_item_error: continue`` must let it through so the run waits for THAT Monitor, and the
    step never produces an output the conclusion could read."""
    compiled = compile_workflows(load_pack(PACK_ID), "fptshop")
    definition = next(c.definition for k, c in compiled.items() if k.startswith(INC121))
    step = next(s for s in definition["steps"] if s["id"] == sid)  # the compiled mcp_call step
    item = {"code": "11201-MOCK-ORDER-1210001", "monitor_email": "monitor.mau01@mock.example"}
    vars_ = {G: {"rows_derived": [{"lookup_items": [item]}]}}
    dialled: list[str] = []

    async def child(c: dict, scope: dict):
        dialled.append(c["inputs"].get("_item_actor_sub"))
        raise AwaitingLoginError("Monitor cần đăng nhập lại")

    with pytest.raises(AwaitingLoginError) as exc:
        asyncio.run(fe.run_items(step, vars_, _resolve_value, child,
                                 propagate=is_awaiting_login_failure))
    assert is_awaiting_login_failure(exc.value)
    assert dialled == ["monitor.mau01@mock.example"]
    assert sid not in vars_

    async def refused(c: dict, scope: dict):  # a plain refusal stays an item error (continue)
        raise RuntimeError("upstream 403")

    out, _ = asyncio.run(fe.run_items(step, vars_, _resolve_value, refused,
                                      propagate=is_awaiting_login_failure))
    assert (out["failed"], out["items"]) == (1, [None])


def test_the_w1_02_card_carries_monitor_team_and_business_keys(tmp_path, monkeypatch):
    """§4.2 on the resolved hand-off of every ICT5 run of the golden."""
    params = _steps()["s06g_handoff"]["params"]
    assert params["business_keys"] == ["assignee_team", "pl", "monitor", "epic", "reply_cause",
                                       "reply_result"]  # +epic #2903, +reply_* #2932
    assert params["handoff_inputs"].get("monitor") == "${s00a_jira_get_issue.monitor_name?}"
    assert params["handoff_inputs"].get("assignee_team") == "${s06b_conclusion.rows_mapped.0.team?}"
    w1 = load_pack("ams-w1-ticket-coordination")
    w102 = next(w for w in w1["workflows"] if w["id"] == "wf_ams_w1_02")
    names = {i["name"] for i in w102["definition"]["inputs"]}
    assert set(params["handoff_inputs"]) <= names and set(params["business_keys"]) <= names
    cards = 0
    for vars_, steps, issue in _golden_runs(tmp_path, monkeypatch):
        if vars_.get("s06g_handoff", {}).get("skipped") or "s06g_handoff" not in vars_:
            continue
        resolved = _resolve_value(steps["s06g_handoff"]["inputs"], vars_)  # compiled: inputs
        assert resolved["business_keys"] == ["assignee_team", "pl", "monitor", "epic", "reply_cause",
                                             "reply_result"]  # +epic #2903, +reply_* #2932
        sent = resolved["inputs"]
        assert sent.get("monitor") == issue["monitor_name"] == "monitor.mau01"
        assert "assignee_team" in sent and not sent["assignee_team"]  # no team column yet ⇒ W1-02 assigns by PL
        assert (sent["pl"], sent["issue_key"]) == ("ICT5", issue["key"])
        cards += 1
    assert cards >= 20
