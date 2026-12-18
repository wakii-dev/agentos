"""insights-ticket-dashboard T-1, T-3 — the ``insights`` pack block and the four routes, offline.

No PostgreSQL: the row builders of ``runtime.insights_tickets`` are answered from data (their
SQL runs in ``test_insights_tickets_pg.py``); everything above them is REAL — the pack parser,
``snapshot`` / ``summary_of`` / ``items`` / ``select``, the export renderer, the permission
gate (``insights.view_domain`` at its code default), the department rule (``principal_pairs``
rank "lead", answered by ``virtual_assignments``) and the route plumbing.

Two departments are configured (``ams`` and ``legal``, each with its OWN workflow ids) plus an
unconfigured ``hr`` pack — so the frame is shown to know no department by name.

Red when reverted:
  * an unknown key of the ``insights`` block accepted                  → test_schema_*
  * a department not read from ``principal_pairs`` rank "lead"         → test_role_matrix
  * ``can_pick`` not "admin, or more than one department"   → test_role_matrix, test_an_admin_*
  * a non-admin read across tenants                                    → test_a_lead_reads_*
  * a service principal let in                                         → test_role_matrix
  * an unknown query parameter / value not a 422 naming the field      → test_unknown_*
  * a summary number not ``len`` of the rows ``items`` returns          → test_every_cell_*
  * the export cut silently over the cap                               → test_export_over_*
  * a file name without the exported period's dates                    → test_export_file_name_*
  * the whole-screen file holding a raw-data sheet                     → test_export_whole_screen_*
  * a broken reminder report shown as 0                                → test_broken_source_*
  * a sync pool acquire inside an ``async def`` of the route           → test_no_sync_*
  * the AMS workflow named in platform code                            → test_no_department_*
  * a ``from`` / ``to`` pair ignored, half a pair accepted             → test_range_*
  * a Monitor / Jira / timing / reason number not ``len`` of its rows   → test_every_cell_*
  * Jira failing taking the other blocks down, or "unread" miscounted   → test_jira_failing_*
  * the column "Trạng thái" not renamed "Kết quả"; no Jira / Monitor /
    reason / worker-time column; a ticket link not blue and underlined   → test_export_ticket_list_*
  * a block of §Design 9 missing from the overview file                 → test_export_overview_*
"""
from __future__ import annotations

import io
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.api import routes_insights_tickets as routes
from services.api.auth import Principal, current_principal
from services.api.legacy_role_map import virtual_assignments
from services.api.permissions import PERMISSIONS
from services.runtime import insights_export as ix
from services.runtime import insights_jira_store as jstore
from services.runtime import insights_tickets as it
from services.runtime import insights_tickets_enrich as en
from services.runtime import insights_tickets_jira as jira
from services.runtime import insights_tickets_read as rd
from services.runtime import insights_tickets_timing as tm
from services.runtime.domain_packs.registry import load_pack_files
from services.runtime.domain_packs.schema import DomainPackError, parse
from services.tests.test_approval_scope import _p

TENANT, OTHER_TENANT = "fptshop", "long_chau"
NOW = datetime(2026, 12, 17, 5, 0, tzinfo=timezone.utc)  # 12:00 Asia/Ho_Chi_Minh

AMS_INTAKE = {"workflow": "wf_t_in", "ticket_step": "s_read", "title_field": "summary",
              "type_path": ["s_type", "rows"], "type_field": "use_case"}
AMS_REMINDER = {"workflow": "wf_t_rm", "items_path": ["s_scan", "stale"], "key_field": "key",
                "title_field": "summary", "write_step": "s_write"}
AMS_PACK = {"slug": "ams", "name": "AMS pack", "department": {"slug": "ams", "name": "AMS"},
            "insights": {"intake": AMS_INTAKE, "conclude": {"workflow": "wf_t_done"},
                         "reminder": AMS_REMINDER,
                         "transitions": {"write_skill": "w_move", "list_skill": "w_list"}}}
LEGAL_PACK = {"slug": "legal", "name": "Legal", "insights": {
    "intake": {"workflow": "wf_l_in", "ticket_step": "s_get", "title_field": "title"}}}
HR_PACK = {"slug": "hr", "name": "HR"}
PACKS = [parse(AMS_PACK), parse(HR_PACK), parse(LEGAL_PACK)]

ADMIN = _p("ops", "platform.admin")
AMS_LEAD = _p("lead.ams", "ams.lead")
AMS_LEAD_LC = _p("lead.ams.lc", "ams.lead", tenant=OTHER_TENANT)
HR_LEAD = _p("lead.hr", "hr.lead")
TWO_LEAD = _p("lead.two", "ams.lead", "legal.lead")
FIN_LEAD = _p("lead.fin", "finance.tax_lead")


def _row(key, state, *, rt=None, tenant=TENANT, **extra) -> dict:
    return {"ticket_key": key, "title": f"Tiêu đề {key}",
            "ticket_url": f"https://jira.test/{key}",
            "project": it.project_of(key), "request_type": rt, "state": state,
            "at": "2026-12-16T03:00:00+00:00", "run_id": f"r_{key}", "approval_id": None,
            "workflow_name": "w", "step": None, "decided_by": None, "reason_code": None,
            "tenant_id": tenant, "monitor": None, "created_at": "2026-12-15T09:00:00+07:00",
            "created_unknown": False, "reason": None, **extra}


CURRENT = [_row("FADS-1", "auto_done", rt="UC1", monitor="Mon A"),
           _row("FADS-2", "system_error", rt="UC1", monitor="Mon A"),
           _row("TADS-3", "needs_review", rt="UC2", monitor="Mon B"),
           _row("TADS-4", "running"),
           _row("VADS-5", "unconcluded", monitor="Mon B", reason="no_handoff"),
           _row("FADS-8", "auto_done", tenant=OTHER_TENANT, monitor="Mon A")]
PREVIOUS = [_row("FADS-10", "unconcluded", rt="UC1", reason="other")]
REMINDERS = [_row("FADS-1", "succeeded", bucket="2026-12-16"),
             _row("TADS-3", "succeeded", bucket="2026-12-16"),
             _row("FADS-2", "failed", bucket="2026-12-16"),
             _row("LC-1", "succeeded", bucket="2026-12-16", tenant=OTHER_TENANT)]
APPROVALS = {"current": [_row("FADS-1", "approved", kind="auto", approval_id="a1"),
                         _row("FADS-2", "rejected", kind="human", approval_id="a2")],
             "previous": [_row("FADS-10", "approved", kind="human", approval_id="a4")]}
READ_AT = "2026-12-17T05:00:00+00:00"
#: What Jira says now; TADS-4 is not answered (its read fails).
JIRA = {"FADS-1": "Done", "FADS-2": "In Progress", "TADS-3": "In Progress", "VADS-5": "Open",
        "FADS-8": "Done", "FADS-10": "Open"}


def _moved(*arrivals, total, last, wait=0.0):
    return {"moved_by_worker": True, "total_seconds": total, "last_status": last,
            "waiting_seconds": wait,
            "moves": [{"status": s, "at": NOW, "seconds": sec} for s, sec in arrivals]}


#: The digital worker moved FADS-1 to Confirm then Testing, FADS-2 to Confirm; nobody else.
MOVES = {"FADS-1": _moved(("Confirm", 60.0), ("Testing", 600.0), total=600.0, last="Testing",
                          wait=120.0),
         "FADS-2": _moved(("Confirm", 30.0), total=30.0, last="Confirm")}


class Builders:
    """The three row builders, answered from data; scoped like the SQL (tenant only). The Jira
    read and the timing read are doubled the same way (their own tests run them for real)."""

    def __init__(self):
        self.scopes: list[tuple[str, tuple | None]] = []
        self.source_broken = False
        self.jira_down = False        # every ticket unreadable (the read answers with errors)
        self.jira_raises = False      # the whole read raises
        self.jira_reads: list[list[tuple[str, str]]] = []
        self.timing_reads: list[list[dict]] = []

    @staticmethod
    def _keep(rows, scope):
        return [dict(r) for r in rows if scope.tenants is None or r["tenant_id"] in scope.tenants]

    def jira_read(self, store, tickets):
        """The stored statuses (``insights_jira_store.load``): a ticket the table has no row for
        is simply absent — the screen then shows it "unread"."""
        self.jira_reads.append(list(tickets))
        if self.jira_raises:
            raise RuntimeError("db down")
        return {t: (jira.JiraStatus(JIRA[t[1]], READ_AT) if t[1] in JIRA and not self.jira_down
                    else jira.JiraStatus(None, READ_AT, "timeout")) for t in tickets}

    def timings(self, store, *, tickets, write_skill, list_skill, write_tool=None,
                list_tool=None):
        self.timing_reads.append(list(tickets))
        return {(t["tenant_id"], t["item_key"]): MOVES[t["item_key"]]
                for t in tickets if t["item_key"] in MOVES}

    def tickets(self, store, dept, scope, period, link):
        self.scopes.append((dept.id, scope.tenants))
        return self._keep(CURRENT if period.last == NOW.date() else PREVIOUS, scope)

    def reminders(self, store, dept, scope, period, link):
        if self.source_broken:
            raise it.InsightsSourceError("reminders", "scan run r9: report index 4 matches nothing")
        return it.Reminders(self._keep(REMINDERS, scope), frozenset({"2026-12-16"}),
                            "2026-12-16T01:00:00+00:00")

    def approvals(self, store, dept, scope, period, link):
        return self._keep(APPROVALS["current" if period.last == NOW.date() else "previous"],
                          scope)


@pytest.fixture
def api(monkeypatch):
    from services.api import authz_evaluator
    from services.api.error_handlers import app_exception_handler
    from services.api.errors import AppException

    b = Builders()
    monkeypatch.setattr(it, "_packs", lambda: PACKS)
    monkeypatch.setattr(it, "_fetch", lambda store, sql, params: [{"name": "UC1 Cấp quyền"}])
    monkeypatch.setattr(it, "ticket_rows", b.tickets)
    monkeypatch.setattr(it, "reminder_rows", b.reminders)
    monkeypatch.setattr(it, "approval_rows", b.approvals)
    monkeypatch.setattr(jstore, "load", b.jira_read)
    monkeypatch.setattr(tm, "timing_rows", b.timings)
    monkeypatch.setattr(authz_evaluator, "authorize", lambda p, key, *a, **k: SimpleNamespace(
        allow=p.has_any(list(PERMISSIONS[key].default_roles))))
    monkeypatch.setattr(routes, "_pairs", lambda p: virtual_assignments(list(p.roles)))
    monkeypatch.setattr(routes, "_get_store", lambda: object())
    monkeypatch.setattr(routes, "_now", lambda: NOW)
    app = FastAPI()
    app.include_router(routes.router)
    app.add_exception_handler(AppException, app_exception_handler)
    who: dict[str, Principal] = {"p": AMS_LEAD}
    app.dependency_overrides[current_principal] = lambda: who["p"]
    client = TestClient(app, raise_server_exceptions=False)

    def get(path, p=None, **params):
        who["p"] = p or AMS_LEAD
        return client.get(path, params=params)

    return SimpleNamespace(get=get, builders=b)


# ── T-1: the pack block ──────────────────────────────────────────────────────

def test_schema_builtin_pack_declares_the_three_roles():
    ams = {p.slug: p for p in load_pack_files()}["ams"]
    cfg = ams.insights
    assert cfg is not None and cfg.intake and cfg.conclude and cfg.reminder
    assert cfg.intake.type_path and cfg.intake.type_field
    assert cfg.reminder.items_path and cfg.reminder.write_step
    # every other built-in pack declares nothing ⇒ "chưa có dashboard"
    assert all(p.insights is None for p in load_pack_files() if p.slug != "ams")


@pytest.mark.parametrize("block,needle", [
    ({"intake": {**AMS_INTAKE, "title": "x"}}, "unknown key"),
    ({"intake": AMS_INTAKE, "summary": {}}, "unknown key"),
    ({"conclude": {"workflow": ""}}, "non-empty string"),
    ({"reminder": {**AMS_REMINDER, "items_path": []}}, "non-empty list"),
    ({"intake": {"workflow": "w", "ticket_step": "s", "title_field": "t",
                 "type_path": ["a"]}}, "together"),
    ([], "must be an object"),
])
def test_schema_rejects_a_bad_insights_block(block, needle):
    with pytest.raises(DomainPackError, match=needle):
        parse({**HR_PACK, "insights": block})


def test_schema_roles_left_out_are_none():
    cfg = parse(LEGAL_PACK).insights
    assert cfg.intake.workflow == "wf_l_in" and cfg.conclude is None and cfg.reminder is None
    assert cfg.intake.type_path is None and parse(HR_PACK).insights is None


# ── T-3: who sees what ───────────────────────────────────────────────────────

@pytest.mark.parametrize("viewer,departments,summary_status", [
    (ADMIN, ["ams", "legal"], 422),                 # several ⇒ department required
    (AMS_LEAD, ["ams"], 200),
    (AMS_LEAD_LC, ["ams"], 200),
    (TWO_LEAD, ["ams", "legal"], 422),
    (HR_LEAD, ["hr"], 200),                         # their own (unconfigured) department
    (FIN_LEAD, ["finance"], 200),
    (_p("op.ams", "ams.operator"), None, 403),
    (_p("appr.ams", "ams.approver"), None, 403),
    (_p("audit.ams", "ams.auditor"), None, 403),
    (_p("fin.op", "finance.operator"), None, 403),
    (_p("svc", "ams.lead", kind="service"), None, 403),
], ids=lambda v: v.username if isinstance(v, Principal) else None)
def test_role_matrix(api, viewer, departments, summary_status):
    got = api.get("/insights/departments", viewer)
    if departments is None:
        assert got.status_code == 403
        for path in ("/insights/tickets/summary", "/insights/tickets/items",
                     "/insights/tickets/export"):
            assert api.get(path, viewer, department="ams").status_code == 403, path
        return
    assert got.status_code == 200, got.text
    assert sorted(d["id"] for d in got.json()["items"]) == departments
    assert got.json()["can_pick"] is (viewer is ADMIN or len(departments) > 1)
    resp = api.get("/insights/tickets/summary", viewer)
    assert resp.status_code == summary_status, resp.text
    if summary_status == 422:
        assert resp.json()["detail"]["error"] == "DEPARTMENT_REQUIRED"
    allowed_ams = "ams" in departments
    for path, extra in (("/insights/tickets/summary", {}),
                        ("/insights/tickets/items", {"metric": "status", "value": "all"}),
                        ("/insights/tickets/export", {})):
        code = api.get(path, viewer, department="ams", **extra).status_code
        assert code == (200 if allowed_ams else 403), (path, code)


def test_hr_lead_sees_no_dashboard_and_no_numbers_of_another_department(api):
    got = api.get("/insights/departments", HR_LEAD).json()
    assert got == {"can_pick": False, "can_all": False,
                   "items": [{"id": "hr", "name": "HR", "configured": False}]}
    body = api.get("/insights/tickets/summary", HR_LEAD).json()
    assert body["department"] == "hr"
    assert [body[k] for k in ("status", "projects", "request_types", "reminders")] == [None] * 4
    assert api.get("/insights/tickets/summary", HR_LEAD, department="ams").status_code == 403


def test_an_admin_can_pick_even_with_one_department(api, monkeypatch):
    monkeypatch.setattr(it, "_packs", lambda: [parse(AMS_PACK), parse(HR_PACK)])
    got = api.get("/insights/departments", ADMIN).json()
    assert got == {"can_pick": True, "can_all": True,
                   "items": [{"id": "ams", "name": "AMS", "configured": True}]}
    assert api.get("/insights/departments", AMS_LEAD).json()["can_pick"] is False


def test_a_lead_reads_their_tenant_only_and_admin_reads_all(api):
    api.get("/insights/tickets/summary", AMS_LEAD_LC)
    api.get("/insights/tickets/summary", ADMIN, department="ams")
    assert ("ams", (OTHER_TENANT,)) in api.builders.scopes and ("ams", None) in api.builders.scopes
    body = api.get("/insights/tickets/summary", AMS_LEAD_LC).json()
    assert body["status"]["total"] == 1                 # FADS-8 only
    assert api.get("/insights/tickets/summary", ADMIN,
                   department="ams").json()["status"]["total"] == len(CURRENT)


# ── T-3: the contract ────────────────────────────────────────────────────────

def test_summary_shape(api):
    body = api.get("/insights/tickets/summary").json()
    assert body["department"] == "ams" and body["window"] == "7"
    assert body["period"] == {"from": "2026-12-11", "to": "2026-12-17"}
    assert body["previous"] == {"from": "2026-12-04", "to": "2026-12-10"}
    assert [g["id"] for g in body["status"]["groups"]] == list(it.STATUS_IDS)
    assert sum(g["count"] for g in body["status"]["groups"]) == body["status"]["total"]
    assert body["projects"][0] == {"key": "FADS", "count": 2, "previous": 1}
    types = body["request_types"]
    assert types["top"][0] == {"code": "UC1", "name": "UC1 Cấp quyền", "count": 2, "previous": 1}
    assert types["top"][1]["name"] is None
    assert types["classified"] + types["unclassified"] == body["status"]["total"]
    rem = body["reminders"]
    assert rem["granularity"] == "day" and len(rem["points"]) == 7
    by_day = {pt["at"]: pt for pt in rem["points"]}
    assert by_day["2026-12-16"] == {"at": "2026-12-16", "tickets": 2, "failed": 1}
    assert by_day["2026-12-15"]["tickets"] is None      # no scan ran ⇒ null, not 0
    assert body["approvals"] == {"auto": 1, "human": 1, "previous": {"auto": 0, "human": 1}}


def test_today_window_is_hourly_and_compares_with_yesterday(api):
    body = api.get("/insights/tickets/summary", window="today").json()
    assert body["period"] == {"from": "2026-12-17", "to": "2026-12-17"}
    assert body["previous"] == {"from": "2026-12-16", "to": "2026-12-16"}
    assert body["reminders"]["granularity"] == "hour"
    assert [p["at"] for p in body["reminders"]["points"]][-1] == "2026-12-17T12:00"


def _cells(body):
    for g in body["status"]["groups"]:
        yield "status", g["id"], "current", g["count"]
    yield "status", "all", "current", body["status"]["total"]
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
    for m in body["monitors"]:
        who = en.NO_MONITOR if m["monitor"] is None else m["monitor"]
        yield "monitor", who, "current", m["total"]
        for state, count in m["groups"].items():
            yield "monitor", f"{who}|{state}", "current", count
    for g in body["jira_status"]["groups"]:
        yield "jira_status", g["status"], "current", g["count"]
    yield "jira_status", en.UNREAD, "current", body["jira_status"]["unread"]
    yield "timing", en.TIMING_TOTAL, "current", body["timing"]["total"]["count"]
    for s in body["timing"]["statuses"]:
        yield "timing", s["status"], "current", s["count"]
    for r in body["status"]["reasons"]:
        yield "reason", r["id"], "current", r["count"]


def _xlsx_rows(content: bytes) -> int:
    from openpyxl import load_workbook

    return load_workbook(io.BytesIO(content)).active.max_row - ix.LIST_HEADER_ROW


def test_every_cell_count_equals_items_total_and_xlsx_rows(api):
    body = api.get("/insights/tickets/summary").json()
    for metric, value, period, count in _cells(body):
        q = {"metric": metric, "value": value, "period": period}
        page = api.get("/insights/tickets/items", limit=200, **q).json()
        assert page["total"] == len(page["items"]) == count, q
        assert _xlsx_rows(api.get("/insights/tickets/export", **q).content) == count, q
    statuses = [api.get("/insights/tickets/items", metric="status", value=g).json()["items"]
                for g in it.STATUS_IDS]
    keys = [r["ticket_key"] for rows in statuses for r in rows]
    assert len(keys) == len(set(keys)) == body["status"]["total"]  # no ticket in two groups
    # the new blocks cover every ticket once: Monitors, Jira statuses (+ unread), reasons
    total = body["status"]["total"]
    assert sum(m["total"] for m in body["monitors"]) == total
    assert all(sum(m["groups"].values()) == m["total"] for m in body["monitors"])
    assert sum(g["count"] for g in body["jira_status"]["groups"]) + body["jira_status"][
        "unread"] == total
    unconcluded = next(g["count"] for g in body["status"]["groups"] if g["id"] == "unconcluded")
    assert [r["id"] for r in body["status"]["reasons"]] == list(rd.REASONS)
    assert sum(r["count"] for r in body["status"]["reasons"]) == unconcluded


def test_items_shape_and_paging(api):
    page = api.get("/insights/tickets/items", metric="status", value="all", limit=2).json()
    assert page["total"] == 5 and page["next_cursor"] == "2"
    assert set(page["items"][0]) == set(it.ITEM_KEYS)
    rest = api.get("/insights/tickets/items", metric="status", value="all",
                   cursor=page["next_cursor"], limit=50).json()
    assert rest["next_cursor"] is None and len(rest["items"]) == 3


@pytest.mark.parametrize("path,params,field", [
    ("/insights/tickets/summary", {"window": "5"}, "window"),
    ("/insights/tickets/summary", {"days": "7"}, "days"),
    ("/insights/departments", {"x": "1"}, "x"),
    ("/insights/tickets/items", {"metric": "bogus", "value": "x"}, "metric"),
    ("/insights/tickets/items", {"metric": "status", "value": "done"}, "value"),
    ("/insights/tickets/items", {"metric": "approval", "value": "robot"}, "value"),
    ("/insights/tickets/items", {"metric": "reminder", "value": "2026-11-01"}, "value"),
    ("/insights/tickets/items", {"metric": "status", "value": "all", "period": "last"}, "period"),
    ("/insights/tickets/items", {"metric": "status", "value": "all", "cursor": "x"}, "cursor"),
    ("/insights/tickets/items", {"metric": "status", "value": "all", "limit": "0"}, "limit"),
    ("/insights/tickets/export", {"value": "all"}, "metric"),
])
def test_unknown_query_is_a_422_naming_the_field(api, path, params, field):
    resp = api.get(path, **params)
    assert resp.status_code == 422, resp.text
    assert resp.json()["detail"]["field"] == field


def test_a_role_not_configured_is_a_422(api):
    resp = api.get("/insights/tickets/items", TWO_LEAD, department="legal", metric="status",
                   value="all")
    assert resp.status_code == 422 and resp.json()["detail"]["field"] == "metric"
    body = api.get("/insights/tickets/summary", TWO_LEAD, department="legal").json()
    assert body["status"] is None and body["reminders"] is None and body["projects"] is not None


# ── T-4: the files ───────────────────────────────────────────────────────────

def test_export_whole_screen_is_one_sheet_of_numbers(api):
    from openpyxl import load_workbook

    resp = api.get("/insights/tickets/export")
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"] == ix.MEDIA_TYPE
    assert resp.headers["content-disposition"] == (
        'attachment; filename="ams-overview-20261211-20261217.xlsx"')
    assert resp.headers["cache-control"] == "no-store"
    wb = load_workbook(io.BytesIO(resp.content))
    assert wb.sheetnames == [ix.OVERVIEW_SHEET]            # no raw-data sheet
    text = " ".join(str(c.value) for row in wb.active.iter_rows() for c in row if c.value)
    assert "AMS" in text and "11/12/2026 – 17/12/2026" in text and "04/12/2026 – 10/12/2026" in text
    assert "FADS-1" not in text                             # numbers only, no ticket row
    body = api.get("/insights/tickets/summary").json()
    rows = {str(r[0].value): r for r in wb.active.iter_rows() if isinstance(r[0].value, str)}
    assert rows["Ticket tiếp nhận"][1].value == body["status"]["total"]
    assert rows["Phiếu tự duyệt"][1].value == body["approvals"]["auto"]


@pytest.mark.parametrize("query,name", [
    ({"metric": "status", "value": "all"}, "ams-status-20261211-20261217.xlsx"),
    ({"metric": "status", "value": "all", "period": "previous"},
     "ams-status-20261204-20261210.xlsx"),
    ({"metric": "request_type", "value": "UC1"},
     "ams-request-type-20261211-20261217.xlsx"),
    ({"metric": "project", "value": "FADS"}, "ams-project-20261211-20261217.xlsx"),
    ({"metric": "approval", "value": "auto"}, "ams-approval-20261211-20261217.xlsx"),
    ({"metric": "reminder", "value": "2026-12-16"}, "ams-reminder-20261216-20261216.xlsx"),
    ({"metric": "reminder", "value": "2026-12-16|failed"},
     "ams-reminder-20261216-20261216.xlsx"),
])
def test_export_file_name_carries_the_exported_dates(api, query, name):
    resp = api.get("/insights/tickets/export", **query)
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-disposition"] == f'attachment; filename="{name}"'


def test_export_one_list_header_block_names_the_department_and_the_period(api):
    from openpyxl import load_workbook

    ws = load_workbook(io.BytesIO(api.get("/insights/tickets/export", metric="status",
                                          value="system_error").content)).active
    assert ws.cell(row=1, column=1).value == "Ticket: Lỗi hệ thống"
    assert ws.cell(row=2, column=2).value == "AMS"
    assert [c.value for c in ws[3][:2]] == ["Kỳ này", "11/12/2026 – 17/12/2026"]
    assert ws.cell(row=5, column=2).value == 1 == ws.max_row - ix.LIST_HEADER_ROW


def test_export_over_the_cap_fails_loud_with_the_row_count(api, monkeypatch):
    monkeypatch.setattr(ix, "MAX_ROWS", 2)
    resp = api.get("/insights/tickets/export", metric="status", value="all")
    assert resp.status_code == 422
    detail = resp.json()["detail"]
    assert detail["error"] == "INSIGHTS_EXPORT_TOO_LARGE" and detail["rows"] == 5
    assert detail["sheet"] == ix.TICKET_SHEET and detail["max_rows"] == 2
    assert api.get("/insights/tickets/export").status_code == 200   # the overview has no cap


def test_broken_source_is_an_error_never_zero(api):
    api.builders.source_broken = True
    resp = api.get("/insights/tickets/summary")
    assert resp.status_code == 500
    assert resp.json()["detail"] == {"error": "INSIGHTS_SOURCE_BROKEN", "block": "reminders",
                                     "message": "scan run r9: report index 4 matches nothing"}


def _groups(**counts) -> dict[str, int]:
    return {g: counts.get(g, 0) for g in it.STATUS_IDS}


def _sheet(api, who=None, **query):
    from openpyxl import load_workbook

    resp = api.get("/insights/tickets/export", who, **query)
    assert resp.status_code == 200, resp.text
    return load_workbook(io.BytesIO(resp.content)).active


def _by_text(ws) -> dict[str, tuple]:
    return {str(r[0].value): r for r in ws.iter_rows() if isinstance(r[0].value, str)}


def _seconds(value) -> float:
    """A duration cell as seconds (openpyxl reads a ``[h]:mm`` cell back as a ``timedelta``)."""
    return value.total_seconds() if isinstance(value, timedelta) else value * 86400


# ── #3370 slice D: Monitor, Jira status, worker time, reasons, from / to ──────

def test_summary_new_blocks(api):
    body = api.get("/insights/tickets/summary", ADMIN, department="ams").json()
    assert body["monitors"] == [
        {"monitor": "Mon A", "total": 3,
         "groups": _groups(auto_done=2, system_error=1)},
        {"monitor": "Mon B", "total": 2,
         "groups": _groups(needs_review=1, unconcluded=1)},
        {"monitor": None, "total": 1, "groups": _groups(running=1)}]      # "not yet" last
    assert body["jira_status"] == {
        "read_at": READ_AT, "unread": 1,
        "groups": [{"status": "Done", "count": 2}, {"status": "In Progress", "count": 2},
                   {"status": "Open", "count": 1}]}
    assert body["timing"] == {"total": {"avg_seconds": 315.0, "count": 2}, "statuses": [
        {"status": "Confirm", "avg_seconds": 45.0, "count": 2},
        {"status": "Testing", "avg_seconds": 600.0, "count": 1}]}
    assert body["status"]["reasons"] == [
        {"id": r, "count": 1 if r == "no_handoff" else 0} for r in rd.REASONS]
    assert [g["id"] for g in body["status"]["groups"]] == list(it.STATUS_IDS)   # shape kept


def test_one_jira_read_and_one_timing_read_cover_both_periods(api):
    api.get("/insights/tickets/summary", ADMIN, department="ams")
    (read,), (timed,) = api.builders.jira_reads, api.builders.timing_reads
    assert sorted(k for _, k in read) == sorted(r["ticket_key"] for r in CURRENT + PREVIOUS)
    assert sorted(t["item_key"] for t in timed) == sorted(k for _, k in read)
    assert all(isinstance(t["received_at"], datetime) and t["received_at"].tzinfo for t in timed)


def test_items_carry_the_jira_status_the_monitor_and_the_worker_time(api):
    page = api.get("/insights/tickets/items", metric="timing", value="Testing").json()
    (row,) = page["items"]
    assert (row["ticket_key"], row["jira_status"], row["jira_error"]) == ("FADS-1", "Done", None)
    assert (row["jira_read_at"], row["monitor"], row["moved_by_worker"]) == (
        READ_AT, "Mon A", True)
    assert (row["total_seconds"], row["last_status"], row["waiting_seconds"]) == (
        600.0, "Testing", 120.0)
    assert row["moves"] == [{"status": "Confirm", "at": NOW.isoformat(), "seconds": 60.0},
                            {"status": "Testing", "at": NOW.isoformat(), "seconds": 600.0}]
    moved = api.get("/insights/tickets/items", metric="timing", value="total").json()
    assert [r["ticket_key"] for r in moved["items"]] == ["FADS-1", "FADS-2"]
    unread = api.get("/insights/tickets/items", metric="jira_status", value=en.UNREAD).json()
    (lost,) = unread["items"]
    assert (lost["ticket_key"], lost["jira_status"], lost["jira_error"]) == (
        "TADS-4", None, "timeout")
    assert lost["moved_by_worker"] is False and lost["moves"] == [] and lost["total_seconds"] is None


@pytest.mark.parametrize("metric,value", [
    ("reason", "bogus"), ("reason", ""), ("monitor", ""), ("monitor", "|auto_done"),
    ("jira_status", ""), ("timing", "")])
def test_a_value_that_is_no_cell_of_the_new_metrics_is_a_422(api, metric, value):
    resp = api.get("/insights/tickets/items", metric=metric, value=value)
    assert resp.status_code == 422 and resp.json()["detail"]["field"] == "value"


def test_the_new_metrics_need_their_role_in_the_pack(api):
    for metric, value in (("timing", "total"), ("reason", "other")):   # legal: no transitions
        resp = api.get("/insights/tickets/items", TWO_LEAD, department="legal", metric=metric,
                       value=value)                                    # nor a conclusion
        assert resp.status_code == 422 and resp.json()["detail"]["field"] == "metric", metric
    body = api.get("/insights/tickets/summary", TWO_LEAD, department="legal").json()
    assert body["timing"] is None and body["status"] is None
    assert body["jira_status"]["unread"] == 1 and body["monitors"][0]["groups"] == {}
    page = api.get("/insights/tickets/items", TWO_LEAD, department="legal", metric="monitor",
                   value="Mon A").json()
    assert page["total"] == 2                      # FADS-1, FADS-2 (own tenant)


def test_a_monitor_name_may_hold_the_separator(api, monkeypatch):
    monkeypatch.setattr(it, "ticket_rows", lambda *a: [
        _row("FADS-1", "auto_done", monitor="Ca A|B"), _row("FADS-2", "running", monitor="Ca A|B")])
    body = api.get("/insights/tickets/summary").json()
    assert [(m["monitor"], m["total"]) for m in body["monitors"]] == [("Ca A|B", 2)]
    for value, count in (("Ca A|B", 2), ("Ca A|B|auto_done", 1), ("Ca A|B|running", 1),
                         ("Ca A|B|system_error", 0)):
        page = api.get("/insights/tickets/items", metric="monitor", value=value).json()
        assert page["total"] == count, value


def test_jira_failing_keeps_every_other_block_and_counts_unread(api):
    ok = api.get("/insights/tickets/summary").json()
    for fail in ("jira_down", "jira_raises"):
        setattr(api.builders, fail, True)
        resp = api.get("/insights/tickets/summary")
        assert resp.status_code == 200, (fail, resp.text)
        body = resp.json()
        total = body["status"]["total"]
        assert body["jira_status"]["groups"] == []
        assert body["jira_status"]["unread"] == total == ok["status"]["total"]
        for block in ("status", "projects", "request_types", "monitors", "timing", "reminders",
                      "approvals"):
            assert body[block] == ok[block], (fail, block)          # nothing else changed
        page = api.get("/insights/tickets/items", metric="jira_status", value=en.UNREAD).json()
        assert page["total"] == total
        assert {r["jira_error"] for r in page["items"]} == {
            "timeout" if fail == "jira_down" else en.READ_FAILED}
        assert all(r["jira_status"] is None for r in page["items"])
        sheet = _sheet(api, metric="status", value="all")
        heads = [c.value for c in sheet[ix.LIST_HEADER_ROW]]
        col = heads.index("Trạng thái Jira") + 1
        shown = {sheet.cell(row=r, column=col).value
                 for r in range(ix.LIST_HEADER_ROW + 1, sheet.max_row + 1)}
        assert shown == {"Không đọc được"}                            # never an older status
        setattr(api.builders, fail, False)


def test_range_replaces_the_window(api):
    body = api.get("/insights/tickets/summary", window="5", **{"from": "2026-12-15",
                                                              "to": "2026-12-17"}).json()
    assert body["window"] is None                                    # a range, so no window
    assert body["period"] == {"from": "2026-12-15", "to": "2026-12-17"}
    assert body["previous"] == {"from": "2026-12-12", "to": "2026-12-14"}
    assert body["reminders"]["granularity"] == "day" and len(body["reminders"]["points"]) == 3
    assert body["status"]["total"] == 5
    page = api.get("/insights/tickets/items", metric="status", value="all", period="previous",
                   **{"from": "2026-12-15", "to": "2026-12-17"}).json()
    assert [r["ticket_key"] for r in page["items"]] == ["FADS-10"]
    for query, name in (({}, "ams-overview-20261215-20261217.xlsx"),
                        ({"metric": "status", "value": "all"}, "ams-status-20261215-20261217.xlsx"),
                        ({"metric": "status", "value": "all", "period": "previous"},
                         "ams-status-20261212-20261214.xlsx")):
        resp = api.get("/insights/tickets/export", **query, **{"from": "2026-12-15",
                                                              "to": "2026-12-17"})
        assert resp.headers["content-disposition"] == f'attachment; filename="{name}"', query
    ws = _sheet(api, metric="status", value="all", **{"from": "2026-12-15", "to": "2026-12-17"})
    assert ws.cell(row=3, column=2).value == "15/12/2026 – 17/12/2026"


@pytest.mark.parametrize("path,extra", [
    ("/insights/tickets/summary", {}),
    ("/insights/tickets/items", {"metric": "status", "value": "all"}),
    ("/insights/tickets/export", {})])
@pytest.mark.parametrize("params,field", [
    ({"from": "2026-12-15"}, "to"), ({"to": "2026-12-17"}, "from"),
    ({"from": "2026-12-18", "to": "2026-12-17"}, "from"),
    ({"from": "2026-13-40", "to": "2026-12-17"}, "from"),
    ({"from": "2026-12-15", "to": "soon"}, "to"), ({"from": "", "to": ""}, "from")])
def test_range_half_a_pair_or_a_bad_date_is_a_422_naming_the_field(api, path, extra, params,
                                                                   field):
    resp = api.get(path, **extra, **params)
    assert resp.status_code == 422, resp.text
    assert resp.json()["detail"]["field"] == field


def test_range_is_not_an_unknown_parameter_and_a_long_range_runs(api):
    resp = api.get("/insights/tickets/summary", **{"from": "2025-01-01", "to": "2026-12-17"})
    assert resp.status_code == 200 and resp.json()["period"]["from"] == "2025-01-01"
    assert api.get("/insights/departments", x="1").status_code == 422    # still strict elsewhere


def test_export_ticket_list_has_the_new_columns_and_a_blue_underlined_link(api):
    ws = _sheet(api, metric="status", value="all")
    heads = [c.value for c in ws[ix.LIST_HEADER_ROW]]
    assert heads == [
        "Mã ticket", "Tiêu đề", "Dự án", "Loại yêu cầu", "Trạng thái Jira", "Monitor", "Ngày tạo",
        "Kết quả", "Lý do", "Lần đầu thấy", "Thời gian xử lý tự động (tổng)",
        "Trạng thái Nhân viên số chuyển tới", "Trong đó chờ duyệt", "Tới Confirm", "Tới Testing",
        "Nguyên nhân lỗi", "Bước lỗi", "Quy trình", "Ca làm"]
    assert "Trạng thái" not in heads
    assert "Kết quả = kết quả xử lý của Nhân viên số" in ws.cell(row=4, column=2).value
    rows = {ws.cell(row=r, column=1).value: r
            for r in range(ix.LIST_HEADER_ROW + 1, ws.max_row + 1)}

    def at(key, head):
        return ws.cell(row=rows[key], column=heads.index(head) + 1)

    assert at("FADS-1", "Trạng thái Jira").value == "Done"
    assert (at("FADS-1", "Monitor").value, at("FADS-1", "Kết quả").value) == ("Mon A", "Trọn luồng")
    assert at("FADS-1", "Ngày tạo").value == datetime(2026, 12, 15, 9, 0)
    for head, seconds in (("Thời gian xử lý tự động (tổng)", 600), ("Trong đó chờ duyệt", 120),
                          ("Tới Confirm", 60), ("Tới Testing", 600)):
        cell = at("FADS-1", head)
        assert _seconds(cell.value) == pytest.approx(seconds) and cell.number_format == "[h]:mm"
    assert at("FADS-1", "Trạng thái Nhân viên số chuyển tới").value == "Testing"
    assert at("FADS-2", "Tới Testing").value is None            # moved, but not to Testing
    assert at("TADS-4", "Trạng thái Jira").value == "Không đọc được"
    assert at("TADS-4", "Monitor").value == "Chưa gắn"
    for head in ("Thời gian xử lý tự động (tổng)", "Trạng thái Nhân viên số chuyển tới", "Trong đó chờ duyệt"):
        assert at("TADS-4", head).value == "Chưa có Nhân viên số chuyển"
    assert at("TADS-4", "Tới Confirm").value is None
    assert at("VADS-5", "Lý do").value == "Chưa có quy trình cho loại yêu cầu"
    assert at("FADS-1", "Lý do").value is None                   # only "unconcluded" has one
    code = at("FADS-1", "Mã ticket")
    assert code.hyperlink.target == "https://jira.test/FADS-1"
    assert code.font.u == "single" and code.font.color.rgb.endswith("0563C1")
    assert [ws.cell(row=r, column=1).hyperlink is not None for r in rows.values()] == [True] * 5


def test_export_ticket_list_without_transitions_has_no_worker_time_columns(api):
    ws = _sheet(api, TWO_LEAD, department="legal", metric="project", value="FADS")
    heads = [c.value for c in ws[ix.LIST_HEADER_ROW]]
    assert "Trạng thái Jira" in heads and "Monitor" in heads and "Kết quả" in heads
    assert not [h for h in heads if h.startswith(("Thời gian xử lý tự động", "Tới ", "Trong đó"))]
    other = _sheet(api, metric="approval", value="all")
    assert "Kết quả = kết quả xử lý của Nhân viên số" not in other.cell(row=4, column=2).value


def test_export_overview_has_the_blocks_of_design_9(api):
    ws = _sheet(api, ADMIN, department="ams")
    rows = _by_text(ws)
    body = api.get("/insights/tickets/summary", ADMIN, department="ams").json()
    for title in ("Ticket theo Monitor", "Trạng thái Jira", "Thời gian xử lý tự động",
                  "Lý do chưa có kết luận"):
        assert title in rows, title
    for m in body["monitors"]:
        who = "Chưa gắn Monitor" if m["monitor"] is None else m["monitor"]
        assert rows[who][1].value == m["total"]
    assert rows["    Trọn luồng"][1].value == 2                         # under "Mon A" only
    assert rows["Không đọc được"][1].value == body["jira_status"]["unread"] == 1
    assert [rows[g["status"]][1].value for g in body["jira_status"]["groups"]] == [2, 2, 1]
    assert rows["Tổng số ticket"][1].value == body["status"]["total"]
    note = next(str(c.value) for r in ws.iter_rows() for c in r
                if isinstance(c.value, str) and c.value.startswith("Trạng thái Jira của ticket"))
    assert "17/12/2026 12:00" in note                              # when Jira was read
    total = rows["Tổng (tới lần chuyển cuối)"]
    assert _seconds(total[1].value) == pytest.approx(315) and total[2].value == 2
    assert total[1].number_format == "[h]:mm"
    assert _seconds(rows["Tới Confirm"][1].value) == pytest.approx(45)
    assert rows["Tới Testing"][2].value == 1
    assert rows["Chưa có quy trình cho loại yêu cầu"][1].value == 1
    assert rows["Tổng chưa có kết luận"][1].value == 1


def test_export_overview_says_not_configured_for_the_blocks_a_pack_left_out(api):
    rows = _by_text(_sheet(api, TWO_LEAD, department="legal"))
    assert "Ticket theo Monitor" in rows and "Thời gian xử lý tự động" in rows
    flat = [c.value for r in _sheet(api, TWO_LEAD, department="legal").iter_rows() for c in r]
    assert flat.count("Chưa cấu hình") >= 3        # status bar, request types, reminders, …
    assert api.get("/insights/tickets/export", HR_LEAD).status_code == 200


# ── structure ────────────────────────────────────────────────────────────────

def test_no_sync_store_acquire_in_async_defs():
    from services.tests.test_api_pool_no_loop_block import _async_defs_with_sync_acquire

    path = Path(__file__).resolve().parents[1] / "api" / "routes_insights_tickets.py"
    assert _async_defs_with_sync_acquire(path) == []


def test_no_department_is_named_in_platform_code():
    root = Path(__file__).resolve().parents[1]
    for rel in ("runtime/insights_tickets.py", "runtime/insights_tickets_sql.py",
                "runtime/insights_tickets_read.py", "runtime/insights_tickets_enrich.py",
                "runtime/insights_export.py",
                "runtime/insights_export_style.py", "runtime/insights_export_overview.py",
                "runtime/insights_export_labels.py", "api/routes_insights_tickets.py"):
        text = (root / rel).read_text("utf-8")
        assert not re.search(r"\bams\b|wf_ams|\bAMS\b|FADS|TADS|VADS", text), rel


def test_the_permission_is_lead_roles_plus_admin_and_not_admin_class():
    perm = PERMISSIONS["insights.view_domain"]
    assert "platform.admin" in perm.default_roles and "ams.lead" in perm.default_roles
    assert not {"ams.operator", "ams.approver", "ams.auditor"} & set(perm.default_roles)
    assert not perm.admin_floor and not perm.open_to_all
