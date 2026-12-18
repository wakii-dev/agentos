"""#2503 — FADS · ICT5 names ONE person (owner decision 2026-11-26, sheet Masterdata Assignee).

``ams_assignee_by_pl`` 1.5.0 carried two rows for FADS · ICT5 (VanLTB8, VietHQ3). W1-02 assigns
by PL only when the PL has exactly one row (#2139), so a conclusion run with PL ICT5 wrote PL,
due date, label and Monitor but no Assignee (FADS-52649, INC-12.1). 1.6.0 drops the VietHQ3 row;
the W1-02 rule itself is unchanged (1.47.1 only re-reads the table, #2066).

Offline, no DB: the rows ``s01_mapping`` joins (its own ``left_on`` / ``right_on``) fed to the
pack's ``s02e_transform`` / ``s02f_assignee_line`` expressions. Red when the row comes back.
"""
from __future__ import annotations

import json
from pathlib import Path

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W1 = PACKS / "ams-w1-ticket-coordination.json"
OVERLAY = PACKS / "authoring" / "ams-w1-ticket-coordination.json"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden" / "wf_ams_w1_02.jsonl"
TABLE = "ams_assignee_by_pl"
CASE = "conclusion_run_fads_ict5_assigns_the_one_pl_person"
MONITOR = "39668"
DUE = "2026-12-03"
DATE_COLUMNS = ("sla_days", "base_date", "train_days", "due_date_rule", "due_date")  # #3343: no start_write any more


def _pack() -> dict:
    return json.loads(W1.read_text("utf-8"))


def _step(sid: str) -> dict:
    return next(s for w in _pack()["workflows"] if w["id"] == "wf_ams_w1_02"
                for s in w["definition"]["steps"] if s["id"] == sid)


def _derive(step: dict, col: dict, skip: tuple[str, ...] = ()) -> dict:
    """The step's derivations in order on one row, like ``column_derive`` does."""
    from services.runtime.specs.expr_engine import evaluate

    for d in step["params"]["derivations"]:
        if d["as"] not in skip:
            col[d["as"]] = evaluate(d["expr"], {"col": col})
    return col


def _s02e(project: str, pl: str, pl_rows: list[dict]) -> dict:
    """``s02e_transform`` on a conclusion run that names a PL only (no team, no assignee): every
    input the pack binds, blank unless given; the date columns are preset (not under test)."""
    step = _step("s02e_transform")
    col: dict = dict.fromkeys(step["inputs"]["rows"][0], "")
    col.update(project_key=project, pl=pl, pl_all=pl, pl_rows=pl_rows, monitor=MONITOR,
               priority="High", edit_fields=[], chain_map=[], labels=[], ticket_labels=[],
               tracking_cfg=[], due_date=DUE)
    return _derive(step, col, DATE_COLUMNS)


def _s02f(s02e: dict, pl_rows: list[dict]) -> dict:
    return _derive(_step("s02f_assignee_line"),
                   {"assignee_given": s02e["assignee"], "fields": s02e["fields"],
                    "monitor_only_on": s02e["monitor_only_on"], "pl_rows": pl_rows,
                    "team_given": s02e["team_given"], "team_role": ""})


def _table() -> dict:
    return next(t for t in _pack()["tables"] if t["name"] == TABLE)


def _pl_rows(project: str, pl: str) -> list[dict]:
    """What ``s01_mapping`` hands ``s02e_transform``: the table rows its join keys match."""
    step = _step("s01_mapping")
    assert (step["inputs"]["reference"], step["params"]["left_on"], step["params"]["right_on"]) == (
        "${table." + TABLE + "}", ["project_key", "pl"], ["project", "pl"])
    return [r for r in _table()["rows"] if (r["project"], r["pl"]) == (project, pl)]


def test_fads_ict5_has_one_row_and_the_table_version_moved():
    table = _table()
    assert table["version"] == "1.7.0"  # #2991 resync: 1.7.0 adds FADS · «8.ICT - Hệ thống khác», no assignee (#2757)
    assert [r["assignee"] for r in _pl_rows("FADS", "ICT5")] == ["VanLTB8"]
    assert len(table["rows"]) == 38
    assert [r["assignee"] for r in _pl_rows("FADS", "8.ICT - Hệ thống khác")] == [""]
    overlay = json.loads(OVERLAY.read_text("utf-8"))
    authored = next(t for t in overlay["pack"]["tables"] if t["name"] == TABLE)
    assert (authored["version"], authored["rows"]) == (table["version"], table["rows"])


def test_w1_02_sends_vanltb8_for_fads_ict5():
    rows = _pl_rows("FADS", "ICT5")
    s02e = _s02e("FADS", "ICT5", rows)
    assert (s02e["pl_people"], s02e["assignee_final"]) == (["VanLTB8"], "VanLTB8")
    assert s02e["fields"] == {"duedate": DUE, "assignee": {"name": "VanLTB8"}}
    assert _s02f(s02e, rows)["assignee_written"] == "VanLTB8"


def test_the_rule_is_unchanged_two_people_on_a_pl_still_assign_nobody():
    """The 1.5.0 rows of FADS · ICT5, and a PL that still has several people today."""
    old = _pl_rows("FADS", "ICT5") + [{"assignee": "VietHQ3", "pl": "ICT5", "project": "FADS"}]
    assert "assignee" not in _s02e("FADS", "ICT5", old)["fields"]
    many = _pl_rows("TADS", "PL1.1")
    assert len(many) == 3 and "assignee" not in _s02e("TADS", "PL1.1", many)["fields"]


def test_the_golden_pins_the_jira_write_of_the_conclusion_run():
    cases = [json.loads(x) for x in GOLDEN.read_text("utf-8").splitlines()[1:]]
    case = next(c for c in cases if c["id"] == CASE)
    sent = case["trigger"]["inputs"]
    assert (sent["project_key"], sent["pl"]) == ("FADS", "ICT5")
    assert "assignee" not in sent and "assignee_team" not in sent  # the PL row decides
    assert sent["_handoff"]["parent_run_id"]  # a use case's conclusion, not a run by hand
    d = case["expect"]["decisions"]
    assert d["outputs.s02h_ticket_state.rows_derived.0.conclusion_lane"] is True
    assert d["outputs.s02e_transform.rows_derived.0.fields"]["assignee"] == {"name": "VanLTB8"}
    assert d["outputs.s02f_assignee_line.rows_derived.0.assignee_written"] == "VanLTB8"
    assert d["calls.jira-write.jira_update_issue"] == 1 and d["writes_before_approval"] == 0
    assert case["approvals"] == [{"step_id": "s05c_conclusion_approval", "decision": "approved",
                                  "as_user": "approver"}]
