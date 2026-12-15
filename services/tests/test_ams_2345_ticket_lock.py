"""#2345 (K4b) — lock a use case by TICKET: once a ticket was handed to a use case, only the
REQUESTER (or a Re-Open) re-runs it (spec ams-use-case-contract R-4; evidence FADS-52361: an
assignee edit ⇒ W1-01 run_15bd1eedb7c74c1f s07c ``reused:false`` ⇒ duplicate INC-08.1 + W1-02 card).

* ``requester_version`` op (one rule with ``comment_staleness``: ``_requester_activity``).
* W1-01: every ``workflow_handoff`` step passes the version of ``s03v_requester_version``.
* Engine (PG): a degraded / partially_failed hand that carries an ``item_version`` is deduped.

Red when reverted: the version back on ``ticket.updated`` (composition test), the status filter
of ``latest_hand`` (degraded tests), a copy of the requester rule in the op (identity test).
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.operations import comment_staleness, requester_version
from services.runtime.operations._requester_activity import requester_activity
from services.runtime.operations.base import OpContext
from services.runtime.specs.expr_engine import ExprEngine
from services.tests.test_dwf_handoff import (  # noqa: F401  (store = fixture)
    T_END, _audits, _finish, _handoff, _run, _wf, store,
)

PACKS = Path(__file__).resolve().parents[1] / "runtime" / "workforce_seed" / "packs"
C = "2026-11-17T09:00:00.000+0700"          # ticket created
REQ_AT = "2026-11-17T09:20:00.000+0700"     # the requester's last comment (before the chain ended)
AMS_AT = "2026-11-17T09:40:00.000+0700"     # an AMS / AgentOS comment
EDIT_AT = "2026-11-17T11:00:00.000+0700"    # assignee edit AFTER the chain ended (T_END = 10:00)
ATTACH_AT = "2026-11-17T11:30:00.000+0700"  # the requester attaches the missing image
REOPEN_CFG = [{"status": "8. Re-Open"}]


def _ticket(**kw) -> dict:
    base = {"key": "FADS-1", "reporter_name": "req", "created": C, "updated": EDIT_AT,
            "status": "0. OPEN", "reopen_cfg": REOPEN_CFG,
            "comments": [{"author_name": "req", "created": REQ_AT, "body": "x"},
                         {"author_name": "ams.bot", "created": AMS_AT, "body": "y"}],
            "attachments": []}
    return {**base, **kw}


# ── the op ─────────────────────────────────────────────────────────────────────────────────

def test_an_edit_by_ams_never_moves_the_version():
    assert requester_version.pick_version(_ticket()) == (REQ_AT, "requester_activity")


def test_a_comment_or_an_attachment_of_the_requester_moves_it():
    t = _ticket(attachments=[{"author_name": "req", "created": ATTACH_AT}])
    assert requester_version.pick_version(t) == (ATTACH_AT, "requester_activity")
    t = _ticket(comments=[{"author_name": "req", "created": ATTACH_AT, "body": "z"}])
    assert requester_version.pick_version(t) == (ATTACH_AT, "requester_activity")


def test_someone_elses_attachment_and_ams_comments_do_not_count_before_any_requester_action():
    t = _ticket(comments=[{"author_name": "ams.bot", "created": AMS_AT, "body": "y"}],
                attachments=[{"author_name": "nv.ams", "created": ATTACH_AT}])
    assert requester_version.pick_version(t) == (C, "created")


def test_a_reopened_ticket_takes_updated():
    assert requester_version.pick_version(_ticket(status="8. Re-Open")) == (EDIT_AT, "reopen")
    # the Open group's first status is NOT a Re-Open: an Open ticket stays locked
    assert requester_version.pick_version(_ticket(status="0. OPEN"))[1] == "requester_activity"


@pytest.mark.parametrize("patch", [
    {"attachments": [{"created": ATTACH_AT}]},        # no author ⇒ treated as the requester's
    {"attachments": [{"author_name": "nv.ams"}]},     # no time
    {"reporter_name": "", "reporter": ""},             # nobody to wait for
    {"comments": [], "created": ""},                   # nothing dated at all
])
def test_what_cannot_be_determined_falls_back_to_updated(patch):
    assert requester_version.pick_version(_ticket(**patch)) == (EDIT_AT, "updated_fallback")


def test_the_op_adds_the_columns_and_keeps_the_rows():
    out = asyncio.run(requester_version.execute(
        {}, pd.DataFrame([_ticket(), _ticket(key="FADS-2", status="8. Re-Open")]),
        OpContext(expr=ExprEngine())))
    assert list(out["key"]) == ["FADS-1", "FADS-2"]
    assert list(out["version_reason"]) == ["requester_activity", "reopen"]


def test_one_rule_for_what_the_requester_did():
    """Not a copy: ``comment_staleness`` (awaiting-requester) and ``requester_version`` import
    the SAME function."""
    assert comment_staleness.requester_activity is requester_activity
    assert requester_version.requester_activity is requester_activity


# ── the packs ──────────────────────────────────────────────────────────────────────────────

def _w1_01() -> dict:
    pack = json.loads((PACKS / "ams-w1-ticket-coordination.json").read_text("utf-8"))
    return next(w for w in pack["workflows"] if w["id"] == "wf_ams_w1_01")


def test_every_w1_01_handoff_passes_the_requesters_version():
    """Generic over the steps: a new hand-off step that kept ``ticket.updated`` would re-open
    the lock for its use case."""
    steps = {s["id"]: s for s in _w1_01()["definition"]["steps"]}
    handoffs = [s for s in steps.values()
                if (s.get("skill_ref") or {}).get("skill_id") == "workflow_handoff"]
    assert {s["id"] for s in handoffs} >= {"s07c_action", "s07e_fields_handoff",
                                           "s07f_transition_handoff"}
    for s in handoffs:
        version = s["params"]["item_version"]
        assert version.startswith("${s03v_requester_version.rows_derived.0.version"), s["id"]
        assert "s03v_requester_version" in s["depends_on"], s["id"]
    v = steps["s03v_requester_version"]
    # #2375: 1.1.0 (mode content); the requester rule stays the op's default mode
    assert v["skill_ref"] == {"skill_id": "ams_requester_version", "version": "1.1.0"}
    assert v["inputs"]["rows"][0]["reopen_cfg"] == "${table.ams_reopen_statuses}"


def test_versions_and_the_re_open_table_follow_the_change():
    pack = json.loads((PACKS / "ams-w1-ticket-coordination.json").read_text("utf-8"))
    tables = {t["name"]: t for t in pack["tables"]}
    assert tables["ams_reopen_statuses"]["rows"] == [{"status": "8. Re-Open"}]
    assert tables["ams_reopen_statuses"]["version"] == "1.0.0"
    assert tables["ams_open_statuses"]["rows"][0] == {"status": "0. OPEN"}   # untouched
    lib = json.loads((PACKS / "library-ams-intake.json").read_text("utf-8"))
    assert lib["pack_version"] == "1.17.0"   # #3149 (1.16.0 = #2993): reply_approval_classify@1.0.0; #2938: ask_text@1.2.0 (re-ask rule); #2830: ams_reply_opinion@1.0.0 (W7 classifier); #2841: fields_plan@1.4.0 (1.11.0); #2681: route@1.3.0 (variants by issue type); #2618: route@1.2.2 (1.8.0 = #2688); #2688: ask_text@1.1.0 (reask_after_reply); #2613: required_check@1.3.0, use_case_detect@1.1.0; #2412/#2413: route@1.1.0, fields_plan@1.3.0; #2375: ams_requester_version@1.1.0
    skill = next(s for s in lib["skills"] if s["skill_id"] == "ams_requester_version")
    assert skill["version"] == "1.1.0"
    assert [p["name"] for p in skill["parameters"]] == ["mode", "evidence_file_pattern"]
    assert all(p["required"] is False for p in skill["parameters"])   # absent ⇒ #2345 rule
    assert skill["spec"]["operations"][0]["kind"] == "requester_version"
    assert _w1_01()["version"] == "1.153.1"  # #2618: W1-01 1.100.4 (s07a ghim route@1.2.2 — nhận nhóm use case từ mã trước, +input route_keys; ghép ci: W1-01 1.99.2 của #2641); #2579: W1-01 1.91.0 (INC-12.2 route 1.18.0, fields 1.34.0); #2536: W1-01 1.87.0 (INC-24.1 route 1.17.0, keywords 1.28.0, fields 1.32.0, ams_required_fields 1.5.0, allowed target); #2321: W1-01 1.82.0 (INC-02.1 published: five FADS keyword rows, keywords 1.25.0, allowed target); 2559: W1-01 1.81.0 (route readiness); #2502: W1-01 1.70.2 (ams_use_case_fields 1.29.0, SR-22.1 monitor_ams_required); #2524: W1-01 1.70.1 (ams_required_fields 1.1.12); #2521: W1-01 1.69.0 (phiếu chat ghi use case + PL theo cấu hình); #2517: W1-01 1.68.0 / W1-02 1.50.0 (on_no_handback); #2515: W1-01 1.67.0 (ams_use_case_routes 1.14.0 concludes → pl_classify_only); #2171: W1-01 1.63.2 (INC-14.1 rows); #2488: W1-01 1.63.1 (bỏ dòng «mã user thao tác» SR-22.2); #2465: W1-01 1.63.0 (SR-04.2 confirm); #2469: W1-01 1.62.1 (ams_use_case_fields 1.26.0, SR-24.01 monitor_ams_required); #2389: W1-01 1.62.0 (INC-02.2 allowed target); #2450: W1-01 1.61.0 (Oshin không chặn Re-Open); #2389: W1-01 1.60.1 (INC-02.2 fields row, ghép ci); #2420 (s08d image shrink); #2413 R-11; #2411-#2413; #2367 (code in name); #2414; #2375


# ── the engine (PG): the lock, end to end ───────────────────────────────────────────────────

def _hand(store, tmp_path, version, **kw):
    return _handoff(store, _run(store, "wf_ho_a", tmp_path), "wf_ho_b", item_key="FADS-1",
                    item_version=version, **kw)


def _setup(store, tmp_path, status="succeeded"):
    _wf(store, "wf_ho_a")
    _wf(store, "wf_ho_b")
    first = _hand(store, tmp_path, REQ_AT)
    _finish(store, first["run_id"], status=status)
    return first


@pytest.mark.parametrize("status", ["succeeded", "degraded", "partially_failed"])
def test_an_assignee_edit_after_the_chain_ended_does_not_hand_the_ticket_again(
        store, tmp_path, status):
    """FADS-52361: the version is the requester's moment, so Jira ``updated`` (the edit) is
    invisible. Red when the version goes back to ``ticket.updated`` or degraded hands retry."""
    first = _setup(store, tmp_path, status)
    version, _ = requester_version.pick_version(_ticket())          # edit at 11:00 ignored
    again = _hand(store, tmp_path, version)
    assert again["run_id"] == first["run_id"] and again["reused"] is True
    assert _audits(store, "run.handoff.reused")[-1]["reuse_reason"] == "same_version"
    # the OLD key, red when reverted: ticket.updated is after the chain's end ⇒ a new hand
    assert _hand(store, tmp_path, EDIT_AT)["run_id"] != first["run_id"]


@pytest.mark.parametrize("status", ["succeeded", "degraded", "partially_failed"])
def test_the_requester_attaching_or_a_re_open_hands_the_ticket_again(store, tmp_path, status):
    first = _setup(store, tmp_path, status)
    version, reason = requester_version.pick_version(
        _ticket(attachments=[{"author_name": "req", "created": ATTACH_AT}]))
    assert reason == "requester_activity"
    second = _hand(store, tmp_path, version)
    assert second["run_id"] != first["run_id"]
    _finish(store, second["run_id"], at="2026-11-17T05:00:00+00:00", status=status)  # 12:00 VN
    version, reason = requester_version.pick_version(
        _ticket(status="8. Re-Open", updated="2026-11-17T13:00:00.000+0700"))
    assert reason == "reopen"
    assert _hand(store, tmp_path, version)["run_id"] != second["run_id"]


def test_a_degraded_hand_without_a_version_is_still_retried(store, tmp_path):
    """The old behaviour is kept for steps that pass no ``item_version``."""
    _wf(store, "wf_ho_a")
    _wf(store, "wf_ho_b")
    first = _hand(store, tmp_path, "")
    _finish(store, first["run_id"], status="degraded")
    assert _hand(store, tmp_path, "")["run_id"] != first["run_id"]


@pytest.mark.parametrize("status", ["failed", "cancelled"])
def test_a_failed_or_cancelled_hand_is_retried_even_with_a_version(store, tmp_path, status):
    """Nothing was concluded, so the same version may be handed again."""
    first = _setup(store, tmp_path, status)
    assert _hand(store, tmp_path, REQ_AT)["run_id"] != first["run_id"]
