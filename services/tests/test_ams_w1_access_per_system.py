"""#2006 — W1-01 checks first sign-in on EACH requested system (Jira / Confluence).

E2E TADS-66845: a Confluence request was asked "never signed in to Jira" and never reached
SR-10.1. W1-01 now reads which systems the ticket asks for, checks Jira by ``last_login``
and Confluence by ``confluence_find_user`` (size 0 = never signed in), asks once for every
system not ready, and stops only when NO requested system is ready (else SR-10.1 grants
the ready part and skips the rest with its reason — spec mcp-aegis-jira-confluence R-25).
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.tests._pack_step_params import effective_steps

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W1, WF = "ams-w1-ticket-coordination", "wf_ams_w1_01"


def _wf() -> dict:
    data = json.loads((PACKS / f"{W1}.json").read_text(encoding="utf-8"))
    return next(w for w in data["workflows"] if w["id"] == WF)


def _step(sid: str) -> dict:
    return next(s for s in effective_steps(_wf()["definition"]["steps"]) if s["id"] == sid)


def _derive(step: dict, row: dict, names: list[str] | None = None) -> dict:
    from services.runtime.specs.expr_engine import evaluate

    col = dict(row)
    for d in step["params"]["derivations"]:
        if names is None or d["as"] in names or d["as"] in ("asks_jira", "asks_confluence"):
            col[d["as"]] = evaluate(d["expr"], {"col": col})
    return col


@pytest.mark.parametrize("text,jira,conf,check_jira", [
    ("[TEST AI] Phân quyền Confluence cho user mới", 0, 1, 0),
    ("Xin quyền conflu space AIX", 0, 1, 0),
    ("Phân quyền Jira project TADS", 1, 0, 1),
    ("Cấp quyền Jira và Confluence cho user 66162", 1, 1, 1),
    ("Xin quyền cho user 66162", 0, 0, 1),           # nothing named ⇒ Jira, as before
    ("link https://jiraxyz.example/foo", 0, 0, 1),   # word boundary: not 'jira'
])
def test_systems_asked_are_read_from_the_ticket(text, jira, conf, check_jira):
    col = _derive(_step("s07a_project_key"), {"text": text},
                  ["asks_jira", "asks_confluence", "check_jira"])
    assert (col["asks_jira"], col["asks_confluence"], col["check_jira"]) == (jira, conf, check_jira)


def _state(**row) -> dict:
    base = {"check_jira": 0, "check_confluence": 0, "jira_name": "", "jira_never": 0,
            "conf_size": None}
    return _derive(_step("s08j_access_login_state"), {**base, **row})


@pytest.mark.parametrize("row,jira,conf,ready", [
    ({"check_confluence": 1, "conf_size": 0}, "skip", "never", 0),           # TADS-66845
    ({"check_confluence": 1, "conf_size": 1}, "skip", "ok", 1),
    ({"check_confluence": 1, "conf_size": None}, "skip", "unknown", 0),      # read failed
    ({"check_jira": 1, "jira_name": "42113", "jira_never": 1}, "never", "skip", 0),
    ({"check_jira": 1, "jira_name": ""}, "absent", "skip", 0),
    ({"check_jira": 1, "jira_name": "42113", "check_confluence": 1, "conf_size": 0},
     "ok", "never", 1),                                                       # Jira goes on
    ({"check_jira": 1, "jira_name": "42113", "jira_never": 1, "check_confluence": 1,
      "conf_size": 0}, "never", "never", 0),                                  # both asked once
])
def test_state_per_system_and_ready_when_any_is(row, jira, conf, ready):
    col = _state(**row)
    assert (col["jira_state"], col["conf_state"], col["any_ready"]) == (jira, conf, ready)


def _checks() -> dict:
    return {c["id"]: c for c in _step("s03_evaluator")["params"]["checks"]}


def _fires(check: dict, facts: dict) -> bool:
    from services.runtime.operations._conditions import compose_conditions
    from services.runtime.specs.expr_engine import evaluate

    return evaluate(compose_conditions(check["conditions"], check["match"]), facts) is True


BASE = {"route_workflow": "wf_ams_sr_10_1", "target_username": "66162"}


def test_confluence_only_never_logged_in_asks_about_confluence_not_jira():
    facts = {**BASE, "jira_state": "skip", "confluence_state": "never", "any_system_ready": 0}
    fired = [cid for cid, c in _checks().items() if cid.startswith("access_user_") and _fires(c, facts)]
    assert fired == ["access_user_never_logged_in_confluence"]
    assert "Confluence" in _checks()["access_user_never_logged_in_confluence"]["reason"]


def test_both_not_ready_are_asked_in_one_pass():
    facts = {**BASE, "jira_state": "never", "confluence_state": "never", "any_system_ready": 0}
    fired = {cid for cid, c in _checks().items() if cid.startswith("access_user_") and _fires(c, facts)}
    assert fired == {"access_user_never_logged_in", "access_user_never_logged_in_confluence"}


def test_one_system_ready_does_not_block_the_hand_over():
    facts = {**BASE, "jira_state": "ok", "confluence_state": "never", "any_system_ready": 1}
    assert not any(_fires(c, facts) for cid, c in _checks().items() if cid.startswith("access_user_"))


def test_reads_are_guarded_by_the_system_asked_and_wired_into_the_check():
    assert "check_jira == 1" in _step("s08g_jira_get_user_access")["guard"]
    conf = _step("s08i_confluence_find_user")
    assert "asks_confluence == 1" in conf["guard"]
    assert conf["skill_ref"]["skill_id"] == "mcp_confluence_confluence_find_user_by_cql"
    ev = _step("s03_evaluator")
    assert {"s08i_confluence_find_user", "s08j_access_login_state"} <= set(ev["depends_on"])
    assert tuple(int(x) for x in _wf()["version"].split(".")) >= (1, 26, 0)
