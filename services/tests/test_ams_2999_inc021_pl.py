"""#2999 (spec ams-inc-02-1-aegis AD-26) — step 5 of INC-02.1: an error conclusion carries PL ICT2.1
from ``ams_w4_conclusions`` to WF-W1-02, which looks the assignee up in ``ams_assignee_by_pl``.

Offline, no DB: the pack's own derivations, the resolved hand-offs of the golden and W1-02's own
``s00_run_inputs``. Red when reverted: the four rows, ``handoff_pl`` / ``handoff_epic``.
"""
from __future__ import annotations

import pytest

from services.runtime.executor import _resolve_value
from services.runtime.workforce_seed import load_pack
from services.tests.test_ams_2321_inc021_monitor import PACK_ID, _derive, _golden_runs, _steps
from services.tests.test_ams_2393_uc_unassigned import _s00

ERRORS = ("payment_error_logged", "promo_not_found", "promo_not_loaded_on_web",
          "promo_condition_mismatch")
OTHERS = ("config_ok", "need_media", "need_input", "input_unresolved", "lookup_error",
          "no_monitor", "ticket_unreadable")


def _table(pack_id: str, name: str) -> list[dict]:
    return next(t for t in load_pack(pack_id)["tables"] if t["name"] == name)["rows"]


def _note(check_id: str, *, project: str = "FADS", pl_in: str = "",
          rows: list[dict] | None = None) -> dict:
    return _derive("s08d_ticket_note", {
        "check_id": check_id, "has_promo": True, "status_label": "Nhãn", "detail": "Chi tiết.",
        "missing_lines": [], "error_lines": [], "evidence_ref": "", "project_key": project,
        "pl_in": pl_in, "conclusions_cfg": rows or _table(PACK_ID, "ams_w4_conclusions")})


def test_the_step_reads_the_conclusion_table_and_the_runs_own_pl():
    row = _steps()["s08d_ticket_note"]["inputs"]["rows"][0]
    assert (row["conclusions_cfg"], row["pl_in"], row["project_key"]) == (
        "${table.ams_w4_conclusions}", "${pl?}", "${project_key}")


@pytest.mark.parametrize("check_id", ERRORS)
def test_an_error_conclusion_takes_the_pl_of_the_table(check_id):
    got = _note(check_id)
    assert (got["handoff_pl"], got["handoff_epic"]) == ("ICT2.1", "")
    assert _note(check_id, pl_in="ICT5")["handoff_pl"] == "ICT5"  # a PL AMS typed still wins


@pytest.mark.parametrize("check_id", OTHERS)
def test_a_conclusion_without_a_row_carries_no_pl(check_id):
    assert _note(check_id)["handoff_pl"] == ""


def test_the_row_is_for_fads_only():
    for project in ("TADS", ""):
        assert _note("promo_not_found", project=project)["handoff_pl"] == "", project


def test_an_epic_filled_in_the_table_reaches_the_hand_off():
    rows = [{**r, "epic": "FADS-1"} if r["use_case"] == "INC-02.1" else r
            for r in _table(PACK_ID, "ams_w4_conclusions")]
    assert _note("promo_not_found", rows=rows)["handoff_epic"] == "FADS-1"
    card = _steps()["s08e_handoff"]["params"]
    assert card["handoff_inputs"]["epic"] == "${s08d_ticket_note.rows_derived.0.handoff_epic}"
    assert "epic" in card["business_keys"]


def test_the_golden_cards_name_a_pl_that_w1_02_can_assign(tmp_path):
    """Across the boundary: resolved payload → W1-02 treats it as a conclusion run and its assignee
    table knows the (project, PL)."""
    assignees = {(r["project"], r["pl"]) for r in
                 _table("ams-w1-ticket-coordination", "ams_assignee_by_pl")}
    seen = set()
    for vars_, steps, case in _golden_runs(tmp_path):
        if not vars_.get("s08e_handoff", {}).get("target_workflow"):
            continue
        sent = _resolve_value(steps["s08e_handoff"]["inputs"], vars_)["inputs"]
        typed = case["trigger"]["inputs"].get("pl")
        assert sent["pl"] == (typed or "ICT2.1") and sent["epic"] == "", case["id"]
        assert (sent["project_key"], sent["pl"]) in assignees or typed, case["id"]
        run = _s00({"pl": sent["pl"], "assignee_team": sent["assignee_team"],
                    "monitor": sent["monitor"], "handoff_parent": "run-1"})
        assert run["conclusion_run"] is True and run["uc_unassigned"] is False, case["id"]
        seen.add(vars_["s08a_detect"]["decisions"][0]["check_id"])
    assert seen == set(ERRORS)
