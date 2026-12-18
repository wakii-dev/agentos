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
"""
from __future__ import annotations

import io
import re
from datetime import datetime, timezone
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
from services.runtime import insights_tickets as it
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
                         "reminder": AMS_REMINDER}}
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
            "tenant_id": tenant, **extra}


CURRENT = [_row("FADS-1", "auto_done", rt="UC1"), _row("FADS-2", "system_error", rt="UC1"),
           _row("TADS-3", "needs_review", rt="UC2"), _row("TADS-4", "running"),
           _row("VADS-5", "unconcluded"),
           _row("FADS-8", "auto_done", tenant=OTHER_TENANT)]
PREVIOUS = [_row("FADS-10", "unconcluded", rt="UC1")]
REMINDERS = [_row("FADS-1", "succeeded", bucket="2026-12-16"),
             _row("TADS-3", "succeeded", bucket="2026-12-16"),
             _row("FADS-2", "failed", bucket="2026-12-16"),
             _row("LC-1", "succeeded", bucket="2026-12-16", tenant=OTHER_TENANT)]
APPROVALS = {"current": [_row("FADS-1", "approved", kind="auto", approval_id="a1"),
                         _row("FADS-2", "rejected", kind="human", approval_id="a2")],
             "previous": [_row("FADS-10", "approved", kind="human", approval_id="a4")]}


class Builders:
    """The three row builders, answered from data; scoped like the SQL (tenant only)."""

    def __init__(self):
        self.scopes: list[tuple[str, tuple | None]] = []
        self.source_broken = False

    @staticmethod
    def _keep(rows, scope):
        return [dict(r) for r in rows if scope.tenants is None or r["tenant_id"] in scope.tenants]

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
    assert got == {"can_pick": False,
                   "items": [{"id": "hr", "name": "HR", "configured": False}]}
    body = api.get("/insights/tickets/summary", HR_LEAD).json()
    assert body["department"] == "hr"
    assert [body[k] for k in ("status", "projects", "request_types", "reminders")] == [None] * 4
    assert api.get("/insights/tickets/summary", HR_LEAD, department="ams").status_code == 403


def test_an_admin_can_pick_even_with_one_department(api, monkeypatch):
    monkeypatch.setattr(it, "_packs", lambda: [parse(AMS_PACK), parse(HR_PACK)])
    got = api.get("/insights/departments", ADMIN).json()
    assert got == {"can_pick": True, "items": [{"id": "ams", "name": "AMS", "configured": True}]}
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


# ── structure ────────────────────────────────────────────────────────────────

def test_no_sync_store_acquire_in_async_defs():
    from services.tests.test_api_pool_no_loop_block import _async_defs_with_sync_acquire

    path = Path(__file__).resolve().parents[1] / "api" / "routes_insights_tickets.py"
    assert _async_defs_with_sync_acquire(path) == []


def test_no_department_is_named_in_platform_code():
    root = Path(__file__).resolve().parents[1]
    for rel in ("runtime/insights_tickets.py", "runtime/insights_tickets_sql.py",
                "runtime/insights_tickets_read.py", "runtime/insights_export.py",
                "runtime/insights_export_style.py", "runtime/insights_export_overview.py",
                "runtime/insights_export_labels.py", "api/routes_insights_tickets.py"):
        text = (root / rel).read_text("utf-8")
        assert not re.search(r"\bams\b|wf_ams|\bAMS\b|FADS|TADS|VADS", text), rel


def test_the_permission_is_lead_roles_plus_admin_and_not_admin_class():
    perm = PERMISSIONS["insights.view_domain"]
    assert "platform.admin" in perm.default_roles and "ams.lead" in perm.default_roles
    assert not {"ams.operator", "ams.approver", "ams.auditor"} & set(perm.default_roles)
    assert not perm.admin_floor and not perm.open_to_all
