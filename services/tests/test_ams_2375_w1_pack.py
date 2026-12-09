"""#2375 T-3 — W1-01 1.57.0 wires the content version, the tracking-label stop and the daily cap
(spec ams-ticket-content-version R-5, R-7, OQ-6; AD-9…AD-12).

* ``s03v_requester_version``: ``ams_requester_version@1.1.0`` in ``mode: content`` with the SAME
  evidence-file pattern W2 names its evidence images with (#2360), the ticket's summary and
  description in its row.
* ``s01t_tracking``: a ticket carrying a label of ``ams_ticket_tracking_labels`` (Oshin, #2378 —
  data, not text in an expression) AND in a Re-Open status (``ams_reopen_statuses``) is not asked
  back / handed by a scan (#2413 R-11 reversed #2375 R-7 / OQ-6: before, the label alone stopped
  every status but Re-Open); every other status, or a chat run, runs like an unlabelled ticket.
  Run on the REAL interpreter, guards and degrade reasons on the engine's own evaluators.
* ``s07c_action``: ``workflow_handoff@1.6.0`` + ``rerun_limit_per_day: 10`` reaches the compiled
  step and the ``start_handoff`` payload.

Red when reverted: the step's mode back to requester, a guard without the tracking test, the
label written into an expression, the cap dropped from s07c.
"""
from __future__ import annotations

import ast
import asyncio
import json
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.specs.guard import eval_guard_tristate
from services.runtime.specs.interpreter import Interpreter
from services.runtime.specs.run_terminal import degrade_causes
from services.tests._pack_step_params import resolved_spec

PACKS = Path(__file__).resolve().parents[1] / "runtime" / "workforce_seed" / "packs"
W1 = PACKS / "ams-w1-ticket-coordination.json"
W2 = PACKS / "ams-w2-order-payment-investigation.json"
#: the side-effect steps of W1-01 a tracked ticket must not reach on a scan
GATED = ("s04_approval", "s05_jira_add_comment", "s07c_action", "s07c_exam_action", "s07c_order_action",
         "s07e_fields_handoff", "s07f_transition_handoff")
SKIP_TEST = "not s01t_tracking.rows_derived.0.skip"


def _pack() -> dict:
    return json.loads(W1.read_text("utf-8"))


def _w1_01() -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == "wf_ams_w1_01")


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _w1_01()["definition"]["steps"]}


def _table(name: str) -> list[dict]:
    return next(t for t in _pack()["tables"] if t["name"] == name)["rows"]


# ── s03v: the content version ───────────────────────────────────────────────────────────

def _w2_evidence_patterns() -> set[str]:
    """Every literal ``evidence_file_pattern`` derivation of the W2 pack (#2360)."""
    found: set[str] = set()

    def walk(node):
        if isinstance(node, dict):
            if node.get("as") == "evidence_file_pattern" and isinstance(node.get("expr"), str):
                found.add(ast.literal_eval(node["expr"]))
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(json.loads(W2.read_text("utf-8")))
    return found


def test_s03v_runs_the_content_mode_with_the_w2_evidence_pattern():
    step = _steps()["s03v_requester_version"]
    assert step["skill_ref"] == {"skill_id": "ams_requester_version", "version": "1.1.0"}
    assert step["params"]["mode"] == "content"
    w2 = _w2_evidence_patterns()
    assert len(w2) == 1, w2                        # one evidence naming across W2
    assert step["params"]["evidence_file_pattern"] in w2
    row = step["inputs"]["rows"][0]
    assert row["summary"] == "${s01a_jira_get_issue.summary || ''}"
    assert row["description"] == "${s01a_jira_get_issue.description || ''}"
    assert row["reopen_cfg"] == "${table.ams_reopen_statuses}"
    op = resolved_spec(step)["operations"][0]
    assert op["kind"] == "requester_version"
    assert op["params"] == step["params"]          # the library passes both through


def test_every_w1_01_handoff_still_reads_the_s03v_version():
    for sid in ("s07c_action", "s07e_fields_handoff", "s07f_transition_handoff"):
        step = _steps()[sid]
        assert step["params"]["item_version"].startswith(
            "${s03v_requester_version.rows_derived.0.version"), sid
        assert "s03v_requester_version" in step["depends_on"], sid


# ── s01t: the tracking label never stops a scan (#2450, reverses #2413 R-11) ───────────

def _tracking(labels, status="2. IN PROGRESS", chat=0, tracking_cfg=None) -> dict:
    step = _steps()["s01t_tracking"]
    row = {"labels": labels, "status": status, "chat": chat,
           "tracking_cfg": _table("ams_ticket_tracking_labels") if tracking_cfg is None
           else tracking_cfg, "reopen_cfg": _table("ams_reopen_statuses")}
    result = asyncio.run(Interpreter().run_skill_spec(
        resolved_spec(step), {"rows": pd.DataFrame([row])},
        extra={"run_id": "t", "step_id": "s01t_tracking"}))
    return result.outputs["rows_derived"].to_dict("records")[0]


def test_the_tracking_label_is_table_data():
    step = _steps()["s01t_tracking"]
    assert step["inputs"]["rows"][0]["tracking_cfg"] == "${table.ams_ticket_tracking_labels}"
    assert step["inputs"]["rows"][0]["labels"] == "${s01a_jira_get_issue.labels?}"
    assert "Oshin" not in json.dumps(step["params"])      # no label written into an expr
    assert _table("ams_ticket_tracking_labels") == [{"label": "Oshin"}]


@pytest.mark.parametrize(("labels", "status", "chat", "skip"), [
    (["Data_Bravo", "Oshin"], "8. Re-Open", 0, 0),         # #2450: label + Re-Open ⇒ runs too
    (["Oshin"], "2. IN PROGRESS", 0, 0),                    # R-11: label, another status ⇒ runs
    (["Oshin"], "0. OPEN", 0, 0),
    (["Oshin"], "8. Re-Open", 1, 0),                        # a person asked from chat
    (["Oshin"], "2. IN PROGRESS", 1, 0),
    (["Data_Bravo"], "8. Re-Open", 0, 0),                   # another label
    (["Data_Bravo"], "2. IN PROGRESS", 0, 0),
    ([], "8. Re-Open", 0, 0),                               # no label
    ([], "2. IN PROGRESS", 0, 0),
    (None, "8. Re-Open", 0, 0),                             # the read carried no labels
])
def test_who_is_skipped(labels, status, chat, skip):
    out = _tracking(labels, status, chat)
    assert out["skip"] == skip
    assert out["tracked_label"] == ("Oshin" if labels and "Oshin" in labels else "")


def test_an_empty_tracking_table_skips_nothing():
    assert _tracking(["Oshin"], "8. Re-Open", tracking_cfg=[])["skip"] == 0


def test_a_renamed_label_follows_the_table():
    row = _tracking(["Tracked"], "8. Re-Open", tracking_cfg=[{"label": "Tracked"}])
    assert (row["tracked_label"], row["skip"]) == ("Tracked", 0)   # #2450: tracked, never stopped
    assert _tracking(["Oshin"], "8. Re-Open", tracking_cfg=[{"label": "Tracked"}])["tracked_label"] == ""


def _vars(skip: int) -> dict:
    """A scanned, complete, routed ticket with a Monitor — every gated step would run."""
    return {"s01t_tracking": {"rows_derived": [{"skip": skip, "tracked_label": "Oshin"}]},
            "s03_evaluator": {"verdict": {"blocked": 0}},
            "s05a_ask_text": {"rows_derived": [{"posted_before": False}]},
            "s07b_route": {"rows_mapped": [{"workflow_id": "wf_ams_inc_08_1",
                                            "needs_confirmation": 0}]},
            "s07d_fields": {"rows_derived": [{"applies": 0, "monitor": "70480"}]},
            "s01a_jira_get_issue": {"status": "2. IN PROGRESS"}}


@pytest.mark.parametrize("sid", GATED)
def test_every_side_effect_step_waits_for_the_tracking_test(sid):
    step = _steps()[sid]
    assert SKIP_TEST in step["guard"].split(" and "), sid
    assert "s01t_tracking" in step["depends_on"], sid


def test_a_tracked_ticket_is_not_handed_and_the_run_says_why():
    step = _steps()["s07c_action"]
    assert eval_guard_tristate(step["guard"], _vars(0)) is True       # untracked: handed
    assert eval_guard_tristate(step["guard"], _vars(1)) is False      # Oshin: not handed
    causes = degrade_causes([step], {"s07c_action": {"skipped": True}}, vars_=_vars(1))
    assert [text for text, _ in causes] == [
        "Ticket đã giao team dự án (nhãn Oshin) và đang Re-Open — không tự chạy lại; "
        "muốn kiểm lại thì chạy tay từ chat."]


def test_the_other_skip_reasons_stay_silent_for_a_tracked_ticket():
    """Only the tracking sentence: «đã chuyển AMS gắn Monitor» would be false — s07e is gated."""
    step = _steps()["s07c_action"]
    no_monitor = {**_vars(1), "s07d_fields": {"rows_derived": [
        {"applies": 1, "monitor": "", "monitor_reassign": False}]}}
    causes = degrade_causes([step], {"s07c_action": {"skipped": True}}, vars_=no_monitor)
    assert len(causes) == 1 and "Oshin" in causes[0][0]


def test_without_the_tracking_row_the_steps_behave_as_before():
    """AD-10: an absent value (a blackboard without s01t) gates nothing — the step itself
    always runs right after s01a, and if it fails the run fails (loud)."""
    untracked = {k: v for k, v in _vars(0).items() if k != "s01t_tracking"}
    assert eval_guard_tristate(_steps()["s07c_action"]["guard"], untracked) is True


# ── s07c: the daily cap ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("sid", ["s07c_action", "s07c_exam_action", "s07c_order_action"])
def test_s07c_caps_the_automatic_reruns_at_ten_a_day(sid):
    from services.runtime.activities.handoff_compile import compile_handoff_step
    from services.runtime.triggers.workflows import handoff_payload

    step = _steps()[sid]
    assert step["skill_ref"] == {"skill_id": "workflow_handoff", "version": "1.7.0"}  # #2517: on_no_handback
    limit = step["params"]["rerun_limit_per_day"]
    assert limit == 10 and type(limit) is int
    assert step["params"]["rerun_on_target_upgrade"] is True          # #2379 kept
    compiled = compile_handoff_step({"id": step["id"], "type": "ai_generated",
                                     "config": {"skill_spec": resolved_spec(step)}})
    assert compiled["inputs"]["rerun_limit_per_day"] == 10
    resolved = {**compiled["inputs"], "target_workflow": "wf_ams_inc_08_1", "inputs": {},
                "item_key": "FADS-1", "item_version": "sha256:" + "a" * 64}
    assert handoff_payload(compiled, resolved, run_id="run_x")["rerun_limit_per_day"] == 10
    capped = {s["id"] for s in _steps().values() if "rerun_limit_per_day" in (s.get("params") or {})}
    assert capped == {"s07c_action", "s07c_exam_action", "s07c_order_action"}


def test_w1_01_version():
    assert _w1_01()["version"] == "1.110.1"  # #2618: W1-01 1.100.4 (s07a ghim route@1.2.2 — nhận nhóm use case từ mã trước, +input route_keys; ghép ci: W1-01 1.99.2 của #2641); #2579: W1-01 1.91.0 (INC-12.2 route 1.18.0, fields 1.34.0); #2536: W1-01 1.87.0 (INC-24.1 route 1.17.0, keywords 1.28.0, fields 1.32.0, ams_required_fields 1.5.0, allowed target); #2321: W1-01 1.82.0 (INC-02.1 published: five FADS keyword rows, keywords 1.25.0, allowed target); 2559: W1-01 1.81.0 (route readiness); #2502: W1-01 1.70.2 (ams_use_case_fields 1.29.0, SR-22.1 monitor_ams_required); #2524: W1-01 1.70.1 (ams_required_fields 1.1.12); #2521: W1-01 1.69.0 (phiếu chat ghi use case + PL theo cấu hình); #2517: W1-01 1.68.0 / W1-02 1.50.0 (on_no_handback); #2515: W1-01 1.67.0 (ams_use_case_routes 1.14.0 concludes → pl_classify_only); #2171: W1-01 1.63.2 (INC-14.1 rows); #2488: W1-01 1.63.1 (bỏ dòng «mã user thao tác» SR-22.2); #2465: W1-01 1.63.0 (SR-04.2 confirm); #2469: W1-01 1.62.1 (ams_use_case_fields 1.26.0, SR-24.01 monitor_ams_required); #2389: W1-01 1.62.0 (INC-02.2 allowed target); #2450: W1-01 1.61.0 (Oshin không chặn Re-Open); #2389: W1-01 1.60.1 (INC-02.2 fields row, ghép ci); #2420 (s08d image shrink); #2413 R-11 (Oshin stops a Re-Open only); #2411-#2413; #2367 (code in name); #2414 INC-06.1 fields row; #2375: content version, tracking stop, daily cap
