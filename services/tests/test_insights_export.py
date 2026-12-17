"""insights-ticket-dashboard T-4 — the ``xlsx`` renderer (``runtime.insights_export``), offline.

Pure: rows in, workbook out, read back with openpyxl.

Red when reverted:
  * a text cell not through ``cell_safety.safe_text`` (a live formula)  → test_a_formula_*
  * a sheet cut / not refused over the cap                             → test_over_the_cap_*
  * a sheet row count ≠ the rows given                                 → test_one_row_per_*
  * the ticket code not a Jira link                                    → test_the_code_links_*
  * a status group without its label / rule in the file                → test_every_status_*
"""
from __future__ import annotations

import io
from datetime import datetime, timezone

import pytest
from openpyxl import load_workbook

from services.runtime import insights_export as ix
from services.runtime import insights_tickets as it

NOW = datetime(2026, 12, 17, 5, 0, tzinfo=timezone.utc)


def _row(key, state="auto_done", **extra) -> dict:
    return {"ticket_key": key, "title": f"Tiêu đề {key}", "ticket_url": f"https://jira.test/{key}",
            "project": it.project_of(key), "request_type": None, "state": state,
            "at": "2026-12-16T01:30:00+00:00", "run_id": "r1", "approval_id": None,
            "workflow_name": "w", "step": None, "decided_by": None, "reason_code": None,
            "tenant_id": "fptshop", **extra}


def _book(content: bytes):
    return load_workbook(io.BytesIO(content))


def test_a_formula_in_a_title_stays_text():
    body, _ = ix.list_workbook("status", "current", [_row("FADS-1", title="=HYPERLINK(\"x\")")])
    ws = _book(body).active
    assert ws.cell(row=2, column=3).value == "'=HYPERLINK(\"x\")"
    assert ws.cell(row=2, column=7).value == "2026-12-16 08:30"   # business-local time


def test_the_code_links_to_jira_and_a_bad_link_stays_text():
    rows = [_row("FADS-1"), _row("FADS-2", ticket_url="javascript:alert(1)")]
    ws = _book(ix.list_workbook("status", "current", rows)[0]).active
    assert ws.cell(row=2, column=2).value == "FADS-1"
    assert ws.cell(row=2, column=2).hyperlink.target == "https://jira.test/FADS-1"
    assert ws.cell(row=3, column=2).hyperlink is None


@pytest.mark.parametrize("metric,sheet", [("status", ix.TICKET_SHEET),
                                          ("reminder", ix.REMINDER_SHEET),
                                          ("approval", ix.APPROVAL_SHEET)])
def test_one_row_per_row_given(metric, sheet):
    rows = [_row(f"FADS-{i}", bucket="2026-12-16", kind="auto") for i in range(7)]
    body, counts = ix.list_workbook(metric, "previous", rows)
    ws = _book(body)[sheet]
    assert counts == {sheet: 7} and ws.max_row - 1 == 7
    if metric != "reminder":
        assert ws.cell(row=2, column=1).value == "Kỳ trước"


def test_over_the_cap_is_refused_with_the_row_count(monkeypatch):
    monkeypatch.setattr(ix, "MAX_ROWS", 3)
    with pytest.raises(ix.ExportTooLarge) as err:
        ix.list_workbook("status", "current", [_row(f"K-{i}") for i in range(4)])
    assert (err.value.sheet, err.value.rows) == (ix.TICKET_SHEET, 4)
    ix.list_workbook("status", "current", [_row(f"K-{i}") for i in range(3)])  # at the cap: ok


def _snapshot() -> it.Snapshot:
    dept = it.Department("dept_x", "Dept X", None)
    cur, prev = it.periods("7", NOW)
    tickets = {"current": [_row("FADS-1"), _row("FADS-2", "system_error", reason_code="tool")],
               "previous": [_row("FADS-3", "unconcluded")]}
    reminders = it.Reminders([_row("FADS-1", "succeeded", bucket="2026-12-16")],
                             frozenset({"2026-12-16"}), "2026-12-16T01:00:00+00:00")
    approvals = {"current": [_row("FADS-1", "approved", kind="auto")], "previous": []}
    return it.Snapshot(dept, "7", NOW, cur, prev, tickets, reminders, approvals)


def test_the_screen_file_totals_are_the_rows_of_the_snapshot():
    snap = _snapshot()
    summary = {"period": snap.current.as_json(), "previous": snap.previous.as_json(),
               "as_of": NOW.isoformat(), "status": None, "projects": None,
               "request_types": None, "reminders": None,
               "approvals": {"auto": 1, "human": 0, "previous": {"auto": 0, "human": 0}}}
    body, counts = ix.screen_workbook(snap, summary)
    wb = _book(body)
    assert counts == {ix.TICKET_SHEET: 3, ix.REMINDER_SHEET: 1, ix.APPROVAL_SHEET: 1}
    for sheet, n in counts.items():
        assert wb[sheet].max_row - 1 == n
    labels = [wb[ix.OVERVIEW_SHEET].cell(row=r, column=1).value
              for r in range(1, wb[ix.OVERVIEW_SHEET].max_row + 1)]
    assert "Phiếu tự duyệt" in labels and "Kỳ" in labels


def test_every_status_group_has_a_label_and_a_rule():
    assert set(ix.STATUS_LABELS) == set(it.STATUS_IDS) == set(ix._RULES)
