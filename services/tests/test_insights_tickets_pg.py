"""insights-ticket-dashboard T-2 — the row builders of ``runtime.insights_tickets`` on PostgreSQL.

PG-only (run via ``scripts/test-eks.sh services/tests/test_insights_tickets_pg.py``). Every row
is written straight into ``runs`` / ``run_spawns`` / ``auto_run_failures`` / ``approvals`` with
explicit times, so the statements of ``insights_tickets_sql`` run for real. Two departments are
configured with their OWN workflow ids (``ams`` and ``legal``): nothing in the frame is tied to
one department. ``NOW`` = 2026-12-17 12:00 in Asia/Ho_Chi_Minh; window 7 = 11/12…17/12.

Red when reverted:
  * a status rule out of order / missing                              → test_each_ticket_*
  * "received" not the FIRST sighting, or the period not 00:00 VN     → test_period_edges_*
  * a run spawned for the ticket by a handoff not in its tree         → test_each_ticket_* (VADS-6)
  * a recursive walk that does not stop on a parent cycle             → the fixture (TADS-4)
  * only one of the two stored frame shapes read                      → test_both_frame_shapes
  * a reminder ticket counted twice in a day / "no scan" shown as 0   → test_reminder_points
  * a failed / cancelled scan making its bucket 0 or ``last_run_at``  → test_reminder_points
  * a report index without a scanned ticket dropped                   → test_a_broken_report_*
  * a summary number not ``len`` of items / of the xlsx rows          → test_every_cell_*
  * a summary number missing from the overview file                   → test_the_overview_file_*
  * another tenant or department leaking into a lead's rows           → test_scope_*
  * a ticket of no known department shown to an admin                 → test_a_ticket_of_no_*
  * a newer unfinished intake run winning over a finished one         → test_the_newest_*
  * a ticket dated by its first sighting, not by Jira's ``created``   → test_period_by_jira_*
  * ``created`` taken from the newest read, not the first             → test_period_by_jira_*
  * a from / to range ignored, or the previous period not as long     → test_date_range_*
  * a ticket with no readable ``created`` dropped / not flagged       → test_created_unknown_*
  * the Monitor from the first read, a blank or a failed read         → test_monitor_*
  * a run that only asked the requester back counted as concluded     → test_a_conclusion_that_*
  * an "unconcluded" ticket with no / a wrong reason                  → test_each_unconcluded_*
"""
from __future__ import annotations

import io
import json
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest

from services.runtime import insights_export as ix
from services.runtime import insights_export_labels as lb
from services.runtime import insights_export_overview as ov
from services.runtime import insights_tickets as it
from services.runtime import insights_tickets_read as rd
from services.runtime.domain_packs.schema import parse

FPT, LC = "fptshop", "long_chau"
VN = timezone(timedelta(hours=7))
NOW = datetime(2026, 12, 17, 12, 0, tzinfo=VN)

AMS = it.Department("ams", "AMS", parse({"slug": "ams", "name": "AMS", "insights": {
    "intake": {"workflow": "wf_it_in", "ticket_step": "s_read", "title_field": "summary",
               "type_path": ["s_type", "rows"], "type_field": "use_case"},
    "conclude": {"workflow": "wf_it_done"},
    "reminder": {"workflow": "wf_it_rm", "items_path": ["s_scan", "stale"], "key_field": "key",
                 "title_field": "summary", "write_step": "s_write"}}}).insights)
LEGAL = it.Department("legal", "Legal", parse({"slug": "legal", "name": "Legal", "insights": {
    "intake": {"workflow": "wf_lg_in", "ticket_step": "s_get", "title_field": "title"}}}).insights)
ADMIN_AMS = it.Scope("ams", None)
LEAD_AMS = it.Scope("ams", (FPT,))
READ = "mcp_jira_jira_get_issue"
#: Dated by Jira's ``created``, with a Monitor and a "hold" flag on the conclusion (the pack
#: block of §Design 9b; the workflows are the same fake ones as AMS).
DATED = it.Department("ams", "AMS", parse({"slug": "ams", "name": "AMS", "insights": {
    "intake": {"workflow": "wf_it_in", "ticket_step": "s_read", "title_field": "summary",
               "read_skill": READ, "created_field": "created", "monitor_field": "monitor_name"},
    "conclude": {"workflow": "wf_it_done", "hold_path": ["s_reply", "rows", "0", "keep"]}}}
).insights)


def link(key: str) -> str:
    return f"https://jira.test/browse/{key}"


def vn(day: int, hour: int = 0, minute: int = 0, second: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, second, tzinfo=VN)


class Seed:
    def __init__(self, store):
        self.store = store

    def sql(self, sql: str, params: tuple) -> None:
        with self.store._conn() as c:
            self.store._exec(c, sql, params)

    def workflow(self, wf: str, domain: str, name: str | None = None) -> None:
        self.sql("INSERT INTO workflows (id, name, status, domain) "
                 "VALUES (%s, %s, 'published', %s) ON CONFLICT (id) DO NOTHING",
                 (wf, name or f"name {wf}", domain))

    def run(self, run_id: str, wf: str, *, tenant: str = FPT, status: str = "succeeded",
            parent: str | None = None, outputs: dict | None = None,
            started: datetime | None = None) -> str:
        started = started or vn(16, 9)
        self.sql("INSERT INTO runs (run_id, tenant_id, workflow_id, parent_run_id, status, "
                 "outputs_json, started_at, finished_at) VALUES (%s,%s,%s,%s,%s,%s::jsonb,%s,%s)",
                 (run_id, tenant, wf, parent, status, json.dumps(outputs or {}), started,
                  started + timedelta(minutes=5)))
        return run_id

    def spawn(self, key: str, run_id: str | None, wf: str, *, tenant: str = FPT,
              origin: str = "ticket", claimed: datetime | None = None) -> None:
        self.sql("INSERT INTO run_spawns (spawn_key, tenant_id, origin, source_ref, item_key, "
                 "workflow_id, run_id, claimed_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                 (uuid.uuid4().hex, tenant, origin, f"{wf}#ticket0", key, wf, run_id,
                  claimed or vn(16, 9)))

    def ticket(self, key: str, run_id: str, *, wf: str = "wf_it_in", tenant: str = FPT,
               claimed: datetime | None = None, status: str = "succeeded",
               outputs: dict | None = None) -> str:
        self.run(run_id, wf, tenant=tenant, status=status, started=claimed,
                 outputs=outputs if outputs is not None else {
                     "s_read": {"summary": f"Tiêu đề {key}"}})
        self.spawn(key, run_id, wf, tenant=tenant, claimed=claimed)
        return run_id

    def failure(self, key: str, run_id: str, status: str, *, kind: str = "system",
                tenant: str = FPT) -> None:
        self.sql("INSERT INTO auto_run_failures (tenant_id, item_key, source_ref, run_id, "
                 "workflow_id, run_status, summary_code, summary_step, status, kind) "
                 "VALUES (%s,%s,'wf_it_in#ticket0',%s,'wf_it_in','failed','tool_timeout',"
                 "'s02',%s,%s)", (tenant, key, run_id, status, kind))

    def approval(self, aid: str, run_id: str, status: str, by: str, decided: datetime) -> None:
        self.sql("INSERT INTO approvals (approval_id, run_id, step_id, status, payload_json, "
                 "decided_by, decided_at, created_at) "
                 "VALUES (%s,%s,'s_ok',%s,'{}'::jsonb,%s,%s,%s)",
                 (aid, run_id, status, by, decided, decided - timedelta(hours=1)))

    def read(self, run_id: str, key: str, step: str, finished: datetime, output: dict, *,
             status: str = "succeeded", skill: str = "mcp_jira_jira_get_issue") -> None:
        """One call of the ticket-read skill for ``key``: ledger row + the step with ``output``."""
        self.sql("INSERT INTO tool_invocations (idempotency_key, tenant_id, run_id, step_id, "
                 "server_key, tool_name, status, skill_id, request_redacted, started_at, "
                 "finished_at) VALUES (%s,%s,%s,%s,'jira','jira_get_issue',%s,%s,%s::jsonb,%s,%s)",
                 (f"k-{uuid.uuid4().hex}", FPT, run_id, step, status, skill,
                  json.dumps({"issue_key": key}), finished - timedelta(seconds=1), finished))
        self.sql("INSERT INTO run_steps (run_id, tenant_id, step_id, step_type, status, "
                 "outputs_json) VALUES (%s,%s,%s,'activity','succeeded',%s::jsonb)",
                 (run_id, FPT, step, json.dumps(output)))


EXPECTED_STATES = {
    "FADS-1": "auto_done", "FADS-2": "system_error", "TADS-3": "needs_review",
    "TADS-4": "running", "VADS-5": "manual_done", "VADS-6": "rerun_done",
    "VADS-7": "unconcluded", "FADS-9": "unconcluded", "FADS-8": "auto_done"}


@pytest.fixture
def seeded(pg_store):
    s = Seed(pg_store)
    for wf in ("wf_it_in", "wf_it_in.fptshop", "wf_it_done", "wf_it_rm"):
        s.workflow(wf, "ams")
    s.workflow("wf_it_uc1", "ams", "UC1 Cấp quyền")
    s.workflow("wf_lg_in", "legal")
    # FADS-1: list frame, concluded by a child run ⇒ auto_done
    s.ticket("FADS-1", "r1", outputs={"s_read": {"summary": "=HYPERLINK(\"x\")"},
                                      "s_type": {"rows": [{"use_case": "UC1"}]}})
    s.run("c1", "wf_it_done", parent="r1")
    s.ticket("FADS-2", "r2", outputs={"s_read": {"summary": "t2"},
                                      "s_type": {"rows": [{"use_case": "UC1"}]}})
    s.failure("FADS-2", "r2", "open")
    # TADS-3: the newer {"columns", "records"} frame, fields under the activity envelope
    s.ticket("TADS-3", "r3", outputs={
        "s_read": {"output": {"summary": "t3"}},
        "s_type": {"output": {"rows": {"columns": ["use_case"],
                                       "records": [{"use_case": "UC2"}]}}}})
    s.failure("TADS-3", "r3", "open", kind="needs_review")
    # TADS-4: still running; its tree carries a parent cycle (x ↔ y) the walk must survive
    s.ticket("TADS-4", "r4", status="running")
    s.run("x4", "wf_it_done", parent="r4")
    s.run("y4", "wf_it_done", parent="x4", status="failed")
    s.sql("UPDATE runs SET parent_run_id = 'y4' WHERE run_id = 'x4'", ())
    s.spawn("TADS-4", "x4", "wf_it_done", origin="handoff")
    s.ticket("VADS-5", "r5")
    s.failure("VADS-5", "r5", "superseded")
    s.failure("VADS-5", "r5", "resolved_manual")
    # a LATER intake run of VADS-5 that failed with nothing stored: the finished r5 stays newest
    s.run("r5b", "wf_it_in", status="failed", started=vn(16, 10))
    s.spawn("VADS-5", "r5b", "wf_it_in", claimed=vn(16, 10))
    # VADS-6: re-run ok; the conclusion was spawned for the ticket by a handoff (no parent)
    s.ticket("VADS-6", "r6")
    s.failure("VADS-6", "r6", "resolved_rerun")
    s.run("c6", "wf_it_done")
    s.spawn("VADS-6", "c6", "wf_it_done", origin="handoff")
    s.ticket("VADS-7", "r7", wf="wf_it_in.fptshop")          # the per-tenant copy of the intake
    s.ticket("FADS-8", "r8", tenant=LC)
    s.run("c8", "wf_it_done", parent="r8", tenant=LC)
    s.ticket("FADS-9", "r9", claimed=vn(11))                  # 00:00 VN, first day of the period
    s.spawn("FADS-9", None, "wf_it_in", claimed=vn(16))       # a later (held) sighting
    s.ticket("FADS-10", "r10", claimed=vn(10, 23, 59, 59))    # previous period
    s.ticket("TADS-13", "r13", claimed=vn(5), outputs={"s_type": {"rows": [{"use_case": "UC1"}]}})
    s.ticket("FADS-11", "r11", claimed=vn(3))                 # first seen before both periods
    s.spawn("FADS-11", None, "wf_it_in", claimed=vn(15))
    s.ticket("LG-1", "rl", wf="wf_lg_in", outputs={"s_get": {"title": "legal"}})
    # FADS-12: an intake copy with no domain and no pinned definition ⇒ no department's
    s.workflow("wf_it_in.long_chau", "")
    s.ticket("FADS-12", "r12", wf="wf_it_in.long_chau", tenant=LC)
    # reminders: 16/12 two scans (list + records shape, FADS-1 written twice), 15/12 a degraded
    # scan (ran to its end) with no write, 14/12 nothing, long_chau one write
    s.run("rm1", "wf_it_rm", started=vn(16, 8), outputs={
        "s_scan": {"stale": [{"key": "FADS-1", "summary": "a"}, {"key": "FADS-2"},
                             {"key": "TADS-3", "summary": "c"}]},
        "s_write": {"count": 3, "items": [], "report": [
            {"index": 0, "status": "succeeded"}, {"index": 1, "status": "failed"},
            {"index": 2, "status": "succeeded"}]}})
    s.run("rm2", "wf_it_rm", started=vn(16, 14), outputs={
        "s_scan": {"output": {"stale": {"columns": ["key"], "records": [{"key": "FADS-1"}]}}},
        "s_write": {"output": {"count": 1, "report": [{"index": 0, "status": "succeeded"}]}}})
    s.run("rm3", "wf_it_rm", status="degraded", started=vn(15, 8),
          outputs={"s_scan": {"stale": []}})
    s.run("rm4", "wf_it_rm", tenant=LC, started=vn(16, 8), outputs={
        "s_scan": {"stale": [{"key": "LC-1"}]},
        "s_write": {"report": [{"index": 0, "status": "succeeded"}]}})
    # approvals: auto + human in the period, a cancelled one (never counted), one before
    s.approval("a1", "r1", "approved", "system:auto", vn(16, 10))
    s.approval("a5", "c1", "approved", "system:auto", vn(16, 11))   # ticket through lineage
    s.approval("a2", "r2", "rejected", "alice", vn(15, 10))
    s.approval("a3", "r2", "cancelled", "system:run_ended", vn(15, 11))
    s.approval("a4", "r10", "approved", "bob", vn(8, 10))
    s.approval("a6", "rl", "approved", "system:auto", vn(16, 10))   # another department
    return pg_store


def _keys(rows) -> list[str]:
    return sorted(r["ticket_key"] for r in rows)


def _period(name: str = "current", window: str = "7") -> it.Period:
    return it.periods(window, NOW)[it.PERIODS.index(name)]


def test_each_ticket_lands_in_exactly_its_status_group(seeded):
    rows = it.ticket_rows(seeded, AMS, ADMIN_AMS, _period(), link)
    assert {r["ticket_key"]: r["state"] for r in rows} == EXPECTED_STATES
    fads2 = next(r for r in rows if r["ticket_key"] == "FADS-2")
    assert (fads2["reason_code"], fads2["step"], fads2["run_id"]) == ("tool_timeout", "s02", "r2")
    assert fads2["ticket_url"] == link("FADS-2") and fads2["project"] == "FADS"


def test_period_edges_are_00_00_in_vietnam_and_the_first_sighting(seeded):
    cur = _keys(it.ticket_rows(seeded, AMS, ADMIN_AMS, _period(), link))
    prev = _keys(it.ticket_rows(seeded, AMS, ADMIN_AMS, _period("previous"), link))
    assert "FADS-9" in cur and "FADS-10" not in cur and "FADS-11" not in cur
    assert prev == ["FADS-10", "TADS-13"]
    assert _period().start == vn(11) and _period().end == vn(18)


def test_both_frame_shapes(seeded):
    rows = {r["ticket_key"]: r for r in it.ticket_rows(seeded, AMS, ADMIN_AMS, _period(), link)}
    assert (rows["FADS-1"]["request_type"], rows["TADS-3"]["request_type"]) == ("UC1", "UC2")
    assert rows["TADS-3"]["title"] == "t3" and rows["VADS-5"]["request_type"] is None


def test_reminder_points(seeded):
    s = Seed(seeded)
    # 13/12: a scan that FAILED after one write ⇒ the write counts, the bucket is not "scanned"
    s.run("rm6", "wf_it_rm", status="failed", started=vn(13, 8), outputs={
        "s_scan": {"stale": [{"key": "VADS-7"}]},
        "s_write": {"report": [{"index": 0, "status": "succeeded"}]}})
    # 17/12: a cancelled scan with no write ⇒ still "no scan" (null), not 0, and not the last run
    s.run("rm5", "wf_it_rm", status="cancelled", started=vn(17, 10),
          outputs={"s_scan": {"stale": []}})
    rem = it.reminder_rows(seeded, AMS, LEAD_AMS, _period(), link)
    day16 = it.select(rem.rows, "reminder", "2026-12-16")
    assert _keys(day16) == ["FADS-1", "TADS-3"]                       # FADS-1 once
    assert _keys(it.select(rem.rows, "reminder", "2026-12-16|failed")) == ["FADS-2"]
    assert "2026-12-15" in rem.scanned and "2026-12-14" not in rem.scanned
    assert "2026-12-13" not in rem.scanned and "2026-12-17" not in rem.scanned
    assert _keys(it.select(rem.rows, "reminder", "2026-12-13")) == ["VADS-7"]
    body = it.summary_of(it.snapshot(seeded, AMS, LEAD_AMS, "7", NOW, link))
    points = {p["at"]: p for p in body["reminders"]["points"]}
    assert points["2026-12-16"] == {"at": "2026-12-16", "tickets": 2, "failed": 1}
    assert points["2026-12-15"]["tickets"] == 0 and points["2026-12-14"]["tickets"] is None
    assert points["2026-12-13"]["tickets"] == 1 and points["2026-12-17"]["tickets"] is None
    assert datetime.fromisoformat(body["reminders"]["last_run_at"]) == vn(16, 14)
    admin = it.reminder_rows(seeded, AMS, ADMIN_AMS, _period(), link)
    assert len(it.select(admin.rows, "reminder", "2026-12-16")) == 3      # + long_chau


def test_today_is_by_the_hour(seeded):
    rem = it.reminder_rows(seeded, AMS, LEAD_AMS, _period("previous", "today"), link)
    assert _keys(it.select(rem.rows, "reminder", "2026-12-16T08:00")) == ["FADS-1", "TADS-3"]
    assert _keys(it.select(rem.rows, "reminder", "2026-12-16T14:00")) == ["FADS-1"]


def test_a_broken_report_fails_loud(seeded):
    Seed(seeded).run("rm9", "wf_it_rm", started=vn(17, 8), outputs={
        "s_scan": {"stale": [{"key": "FADS-1"}]},
        "s_write": {"report": [{"index": 3, "status": "succeeded"}]}})
    with pytest.raises(it.InsightsSourceError) as err:
        it.reminder_rows(seeded, AMS, LEAD_AMS, _period(), link)
    assert err.value.block == "reminders" and "index 3" in str(err.value)


def test_approvals_auto_human_and_their_ticket(seeded):
    cur = it.approval_rows(seeded, AMS, ADMIN_AMS, _period(), link)
    assert sorted(r["approval_id"] for r in cur) == ["a1", "a2", "a5"]
    by_id = {r["approval_id"]: r for r in cur}
    assert (by_id["a5"]["kind"], by_id["a5"]["ticket_key"]) == ("auto", "FADS-1")
    assert by_id["a2"]["kind"] == "human" and by_id["a2"]["title"] == "t2"
    prev = it.approval_rows(seeded, AMS, ADMIN_AMS, _period("previous"), link)
    assert [r["approval_id"] for r in prev] == ["a4"]


def test_a_ticket_of_no_known_department_is_on_no_dashboard_not_even_an_admins(seeded):
    for scope in (ADMIN_AMS, it.Scope("ams", (LC,))):
        assert "FADS-12" not in _keys(it.ticket_rows(seeded, AMS, scope, _period(), link))


def test_the_newest_intake_run_is_a_finished_one_before_a_later_unfinished_one(seeded):
    rows = {r["ticket_key"]: r for r in it.ticket_rows(seeded, AMS, ADMIN_AMS, _period(), link)}
    assert (rows["VADS-5"]["run_id"], rows["VADS-5"]["title"]) == ("r5", "Tiêu đề VADS-5")
    titles = rd.titles(seeded, AMS.config.intake, [(FPT, "VADS-5"), (FPT, "TADS-13")])
    assert titles == {(FPT, "VADS-5"): "Tiêu đề VADS-5"}        # no title stored ⇒ none


def test_scope_tenant_and_department(seeded):
    lead = _keys(it.ticket_rows(seeded, AMS, LEAD_AMS, _period(), link))
    assert "FADS-8" not in lead and "LG-1" not in lead
    legal = it.ticket_rows(seeded, LEGAL, it.Scope("legal", (FPT,)), _period(), link)
    assert [(r["ticket_key"], r["title"]) for r in legal] == [("LG-1", "legal")]
    legal_appr = it.approval_rows(seeded, LEGAL, it.Scope("legal", (FPT,)), _period(), link)
    assert [r["approval_id"] for r in legal_appr] == ["a6"]
    body = it.summary_of(it.snapshot(seeded, LEGAL, it.Scope("legal", (FPT,)), "7", NOW, link))
    assert body["status"] is None and body["reminders"] is None
    assert body["projects"] == [{"key": "LG", "count": 1, "previous": 0}]


def _cells(body):
    for g in body["status"]["groups"]:
        yield "status", g["id"], "current", g["count"]
    for p in body["projects"]:
        yield "project", p["key"], "current", p["count"]
        yield "project", p["key"], "previous", p["previous"]
    for t in body["request_types"]["top"]:
        yield "request_type", t["code"], "current", t["count"]
        yield "request_type", t["code"], "previous", t["previous"]
    yield "request_type", it.UNCLASSIFIED, "current", body["request_types"]["unclassified"]
    for pt in body["reminders"]["points"]:
        yield "reminder", pt["at"], "current", pt["tickets"] or 0
        yield "reminder", pt["at"] + it.FAILED_SUFFIX, "current", pt["failed"]
    for kind in ("auto", "human"):
        yield "approval", kind, "current", body["approvals"][kind]
        yield "approval", kind, "previous", body["approvals"]["previous"][kind]


@pytest.mark.parametrize("scope", [ADMIN_AMS, LEAD_AMS, it.Scope("ams", (LC,))],
                         ids=["admin", "lead_fptshop", "lead_long_chau"])
def test_every_cell_count_equals_items_and_xlsx_rows(seeded, scope):
    from openpyxl import load_workbook

    body = it.summary_of(it.snapshot(seeded, AMS, scope, "7", NOW, link))
    groups = body["status"]["groups"]
    assert sum(g["count"] for g in groups) == body["status"]["total"]
    types = body["request_types"]
    assert types["classified"] + types["unclassified"] == body["status"]["total"]
    seen: list[str] = []
    for metric, value, period, count in _cells(body):
        rows = it.items(seeded, AMS, scope, "7", metric, value, period, NOW, link)
        assert len(rows) == count, (metric, value, period)
        span = it.periods("7", NOW)[it.PERIODS.index(period)]
        content, _ = ix.list_workbook(metric, value, period, rows, department=AMS.name,
                                      span=span, now=NOW)
        ws = load_workbook(io.BytesIO(content)).active
        assert ws.max_row - ix.LIST_HEADER_ROW == count
        assert ws.cell(row=5, column=2).value == count          # "Tổng số dòng"
        if metric == "status":
            seen += [r["ticket_key"] for r in rows]
    assert len(seen) == len(set(seen)) == body["status"]["total"]   # no ticket in two groups


def test_the_overview_file_holds_the_summary_numbers_of_real_rows(seeded):
    from openpyxl import load_workbook

    snap = it.snapshot(seeded, AMS, ADMIN_AMS, "7", NOW, link)
    body = it.summary_of(snap)
    content, _ = ix.screen_workbook(snap, body)
    wb = load_workbook(io.BytesIO(content))
    assert wb.sheetnames == [ix.OVERVIEW_SHEET]
    ws = wb.active
    rows = {str(r[0].value): r for r in ws.iter_rows() if isinstance(r[0].value, str)}
    assert rows["Ticket tiếp nhận"][1].value == body["status"]["total"]
    for p in body["projects"]:
        assert (rows[p["key"]][1].value, rows[p["key"]][2].value) == (p["count"], p["previous"])
    for pt in body["reminders"]["points"]:
        row = rows[lb.bucket_text(pt["at"])]
        assert row[1].value == pt["tickets"]   # no scan ⇒ empty cell + note, never 0
        assert (row[3].value == ov.NO_SCAN) is (pt["tickets"] is None)


def test_request_type_name_comes_from_the_departments_workflows(seeded):
    body = it.summary_of(it.snapshot(seeded, AMS, ADMIN_AMS, "7", NOW, link))
    top = {t["code"]: t for t in body["request_types"]["top"]}
    assert top["UC1"] == {"code": "UC1", "name": "UC1 Cấp quyền", "count": 2, "previous": 1}
    assert top["UC2"]["name"] is None


def test_export_cap_on_real_rows(seeded, monkeypatch):
    monkeypatch.setattr(ix, "MAX_ROWS", 2)
    snap = it.snapshot(seeded, AMS, ADMIN_AMS, "7", NOW, link)
    rows = it.items(seeded, AMS, ADMIN_AMS, "7", "status", "all", "current", NOW, link)
    with pytest.raises(ix.ExportTooLarge) as err:
        ix.list_workbook("status", "all", "current", rows, department=AMS.name,
                         span=it.periods("7", NOW)[0], now=NOW)
    assert err.value.rows == len(rows) > 2
    assert ix.screen_workbook(snap, it.summary_of(snap))[0]   # the overview has no row cap


# ── #3370 T-15: dated by Jira's ``created``, the Monitor, why "unconcluded" ───

DONE, OTHER = "wf_it_done", "wf_it_other"


def jira_at(day: int, hour: int = 0, minute: int = 0, second: int = 0, off: str = "+0700") -> str:
    """A ``created`` as Jira writes it."""
    return f"2026-12-{day:02d}T{hour:02d}:{minute:02d}:{second:02d}.000{off}"


@pytest.fixture
def dated(pg_store):
    s = Seed(pg_store)
    for wf in ("wf_it_in", DONE, OTHER):
        s.workflow(wf, "ams")
    return s


def put(s: Seed, key: str, run_id: str, claimed: datetime, created: str | None = None,
        monitor: str | None = None, **kw) -> None:
    """A ticket seen at ``claimed`` whose intake run read it once (a blank output = no field)."""
    s.ticket(key, run_id, claimed=claimed, **kw)
    out = {k: v for k, v in (("created", created), ("monitor_name", monitor)) if v}
    s.read(run_id, key, "s_get", claimed + timedelta(seconds=5), out)


def dated_rows(seed: Seed, period: it.Period, scope: it.Scope = ADMIN_AMS) -> dict[str, dict]:
    """The ticket rows of ``DATED`` keyed by ticket (``seed`` = the fixture, its store is read)."""
    return {r["ticket_key"]: r for r in it.ticket_rows(seed.store, DATED, scope, period, link)}


def seed_dated(s: Seed) -> None:
    put(s, "DT-1", "d1", vn(16, 9), jira_at(11))                    # 00:00 VN of the first day
    s.read("d1", "DT-1", "s_get2", vn(17, 9), {"created": jira_at(17, 8)})   # a later read
    put(s, "DT-2", "d2", vn(11, 1), jira_at(10, 23, 59, 59))         # last second of previous
    put(s, "DT-3", "d3", vn(17, 9), "2026-12-17T04:59:59.000+0000")  # 11:59:59 VN on the last day
    put(s, "DT-4", "d4", vn(12, 9), "2026-12-10T17:00:00.000+0000")  # = 11/12 00:00 VN
    put(s, "DT-5", "d5", vn(12, 9), jira_at(3))                      # old ticket seen only now
    put(s, "DT-6", "d6", vn(3, 9), jira_at(3))


def test_period_by_jira_created_edges_and_the_first_read(dated):
    seed_dated(dated)
    cur, prev = dated_rows(dated, _period()), dated_rows(dated, _period("previous"))
    assert sorted(cur) == ["DT-1", "DT-3", "DT-4"] and sorted(prev) == ["DT-2"]
    assert cur["DT-1"]["created_at"] == vn(11).isoformat()   # the FIRST read, not the later one
    assert cur["DT-4"]["created_at"] == vn(11).isoformat()   # +0000 read as Vietnam time
    assert datetime.fromisoformat(cur["DT-1"]["at"]) == vn(16, 9)    # ``at`` = first sighting
    assert not any(r["created_unknown"] for r in (*cur.values(), *prev.values()))


def test_date_range_replaces_the_window_and_the_previous_period_is_as_long(dated):
    seed_dated(dated)
    cur, prev = it.periods_for("bogus", "2026-12-11", date(2026, 12, 12), NOW)
    assert (cur.first, cur.last, prev.first, prev.last) == (
        date(2026, 12, 11), date(2026, 12, 12), date(2026, 12, 9), date(2026, 12, 10))
    assert not cur.hourly and not prev.hourly
    assert sorted(dated_rows(dated, cur)) == ["DT-1", "DT-4"]
    assert sorted(dated_rows(dated, prev)) == ["DT-2"]
    big, before = it.periods_for(None, date(2026, 1, 1), date(2026, 12, 17), NOW)
    assert not big.hourly and len(big.buckets(NOW)) == 351          # by day, however long
    assert before.last == date(2025, 12, 31)
    assert (before.last - before.first) == (big.last - big.first)
    assert it.periods_for(None, None, None, NOW) == it.periods("7", NOW)
    assert it.periods_for("today", None, None, NOW)[0].hourly


@pytest.mark.parametrize("args,field", [
    (("2026-12-12", "2026-12-11"), "from"), (("2026-12-12", None), "to"),
    ((None, "2026-12-12"), "from"), (("12/12", "2026-12-12"), "from"),
    (("2026-12-12", "x"), "to")])
def test_a_bad_date_range_names_its_field(args, field):
    with pytest.raises(it.InsightsQueryError) as err:
        it.periods_for("7", *args, NOW)
    assert err.value.field == field
    with pytest.raises(it.InsightsQueryError) as err:
        it.periods("bogus", NOW)
    assert err.value.field == "window"


def test_created_unknown_keeps_the_first_sighting_and_is_flagged(dated):
    seed_dated(dated)
    dated.ticket("DU-1", "u1", claimed=vn(15, 9))                    # never read
    put(dated, "DU-2", "u2", vn(15, 10))                             # a read holding no created
    put(dated, "DU-3", "u3", vn(15, 11), "not a date")               # a created nobody can read
    dated.ticket("DU-4", "u4", claimed=vn(8, 9))                     # previous period
    dated.ticket("DU-5", "u5", claimed=vn(2, 9))                     # before both periods
    dated.ticket("DU-6", "u6", claimed=vn(18, 1))                    # first seen after the period
    cur, prev = dated_rows(dated, _period()), dated_rows(dated, _period("previous"))
    for key in ("DU-1", "DU-2", "DU-3"):
        assert (cur[key]["created_unknown"], cur[key]["created_at"], cur[key]["monitor"]) == (
            True, None, None), key
    assert cur["DT-1"]["created_unknown"] is False
    assert prev["DU-4"]["created_unknown"] is True
    assert not {"DU-4", "DU-5", "DU-6"} & set(cur) and "DU-5" not in prev
    assert not {"DU-1", "DU-2", "DU-3", "DU-6"} & set(prev)


def test_monitor_comes_from_the_newest_read_that_holds_one(dated):
    s = dated
    s.ticket("DM-1", "m1", claimed=vn(16, 9))
    for step, hour, out, status in [
            ("s_g1", 9, {"created": jira_at(16, 8)}, "succeeded"),
            ("s_g2", 10, {"monitor_name": "Old Monitor"}, "succeeded"),
            ("s_g3", 11, {"monitor_name": "New Monitor"}, "succeeded"),
            ("s_g4", 12, {"monitor_name": "   "}, "succeeded"),            # blank: skipped
            ("s_g5", 13, {"monitor_name": "Failed Read"}, "failed")]:     # failed: skipped
        s.read("m1", "DM-1", step, vn(16, hour, 1), out, status=status)
    put(s, "DM-2", "m2", vn(16, 9), jira_at(16, 8))                       # no Monitor yet
    s.read("m2", "DM-2", "s_x", vn(16, 12), {"monitor_name": "Wrong Skill"}, skill="mcp_other")
    s.ticket("DM-3", "m3", claimed=vn(16, 9))                            # the activity envelope
    s.read("m3", "DM-3", "s_g", vn(16, 9, 1),
           {"output": {"created": jira_at(16, 8), "monitor_name": "Under Output"}})
    rows = dated_rows(s, _period())
    assert (rows["DM-1"]["monitor"], rows["DM-2"]["monitor"], rows["DM-3"]["monitor"]) == (
        "New Monitor", None, "Under Output")
    assert rows["DM-1"]["created_at"] == rows["DM-3"]["created_at"] == vn(16, 8).isoformat()


def hold(keep) -> dict:
    return {"s_reply": {"rows": [{"keep": keep}]}}


def seed_trees(s: Seed) -> None:
    """One ticket per case: ``(workflow, status, outputs, hour)`` runs hang off its intake run."""
    cases = {
        "RH-1": [(DONE, "succeeded", hold(True), 10)],
        "RH-2": [(DONE, "succeeded", hold(False), 10)],
        "RH-3": [(DONE, "succeeded", hold(True), 10), (DONE, "succeeded", hold(False), 11)],
        "RH-4": [(DONE, "succeeded", {"s_reply": {"output": {"rows": [{"keep": "true"}]}}}, 10)],
        "RH-5": [(DONE, "succeeded", hold("false"), 10)],
        "RH-6": [(DONE, "succeeded", {}, 10)],
        "RN-1": [],
        "RN-2": [(OTHER, "succeeded", {}, 10)],
        "RN-3": [(OTHER, "succeeded", {}, 10), (DONE, "failed", hold(True), 11)],
    }
    for n, (key, runs) in enumerate(cases.items()):
        put(s, key, f"t{n}", vn(16, 9), jira_at(16, 8))
        for i, (wf, status, outputs, hour) in enumerate(runs):
            s.run(f"t{n}c{i}", wf, status=status, parent=f"t{n}", outputs=outputs,
                  started=vn(16, hour))


def test_a_conclusion_that_only_asks_the_requester_back_is_not_a_conclusion(dated):
    seed_trees(dated)
    rows = dated_rows(dated, _period())
    got = {k: (r["state"], r["reason"]) for k, r in rows.items() if k.startswith("RH-")}
    assert got == {"RH-1": ("unconcluded", "asking_requester"), "RH-2": ("auto_done", None),
                   "RH-3": ("auto_done", None),                # a later run did conclude
                   "RH-4": ("unconcluded", "asking_requester"),   # under the envelope, "true"
                   "RH-5": ("auto_done", None),                # the text "false" does not hold
                   "RH-6": ("auto_done", None)}                # nothing stored = not held


def test_each_unconcluded_ticket_has_exactly_one_reason_the_others_none(dated):
    seed_trees(dated)
    rows = dated_rows(dated, _period())
    want = {"RH-1": "asking_requester", "RN-1": "no_handoff", "RN-2": "no_conclusion_run",
            "RN-3": "other"}                    # RN-3: a FAILED run that held never "asks"
    assert {k: r["reason"] for k, r in rows.items() if r["state"] == "unconcluded"
            } == {**want, "RH-4": "asking_requester"}
    assert set(want.values()) | {"other"} <= set(it.REASONS) and len(it.REASONS) == 4
    assert all(r["reason"] is None for r in rows.values() if r["state"] != "unconcluded")
    body = it.summary_of(it.snapshot(dated.store, DATED, ADMIN_AMS, "7", NOW, link))
    assert {g["id"]: g["count"] for g in body["status"]["groups"]}["unconcluded"] == 5


def test_without_a_created_field_the_old_rule_holds_and_nothing_extra_is_read(seeded):
    rows = {r["ticket_key"]: r for r in it.ticket_rows(seeded, AMS, ADMIN_AMS, _period(), link)}
    assert all((r["created_at"], r["monitor"], r["created_unknown"]) == (None, None, False)
               for r in rows.values())
    assert (rows["VADS-7"]["reason"], rows["FADS-9"]["reason"]) == ("no_handoff", "no_handoff")
    assert rows["FADS-1"]["reason"] is None and rows["FADS-1"]["state"] == "auto_done"
