"""Spec platform-feedback 1c + 1d (T-18, T-19, T-20, T-24) — the parts that need no
database: the ONE domain scope (``authz_evaluator.principal_pairs``), the derived
``feedback.view_domain`` default, the store's read/write rule for a domain lead (SQL
and params captured on a recording store double), the shared list filter, the export
renderer (columns, "Tổng hợp", the ONE formula guard) and the export route's gates.

The same behaviours on real PostgreSQL live in ``test_feedback_api.py`` /
``test_feedback_store.py`` (PG lane, ``scripts/test-eks.sh``).
"""
from __future__ import annotations

import csv
import io
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.api import authz_evaluator
from services.api.auth import Principal, VALID_ROLES
from services.api.legacy_role_map import LEGACY_ROLE_MAP
from services.api.permissions import PERMISSIONS
from services.runtime import feedback as fb
from services.runtime.feedback import export as fb_export
from services.runtime.feedback import listing as fb_listing
from services.runtime.feedback import store as fb_store
from services.runtime.report_delivery.cell_safety import FORMULA_TRIGGERS, safe_text

TENANT = "fptshop"
NOW = datetime(2026, 11, 17, 3, 4, tzinfo=timezone.utc)


def _human(roles, tenant=TENANT, username="u.test") -> Principal:
    return Principal(username=username, email="", name="", roles=list(roles), groups=[],
                     tenant_id=tenant)


class RecordingStore:
    """Captures every SQL + params; ``fetchone`` / ``fetchall`` answer from queues."""

    def __init__(self, one=None, many=None):
        self.calls: list[tuple[str, tuple]] = []
        self.one = list(one or [])
        self.many = list(many or [])
        self.audits: list[dict] = []
        self.conns = 0

    class _C:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def _conn(self):
        self.conns += 1
        return self._C()

    def _fetchone(self, c, sql, params=()):
        self.calls.append((sql, tuple(params)))
        return self.one.pop(0) if self.one else None

    def _fetchall(self, c, sql, params=()):
        self.calls.append((sql, tuple(params)))
        return self.many.pop(0) if self.many else []

    def _exec(self, c, sql, params=()):
        self.calls.append((sql, tuple(params)))

    def _json(self, value):
        import json
        return json.dumps(value)

    def _now(self):
        return NOW

    def audit(self, **kw):
        self.audits.append(kw)


def _report(**over) -> dict:
    row = {"feedback_id": "fb_0000000000000001", "code": "FB-0001", "tenant_id": TENANT,
           "reporter_sub": "hr.op", "category": "bug", "severity": "major",
           "status": "received", "description": "Bấm Lưu thì trắng trang", "context": {},
           "ai_category": None, "ai_summary": None, "jira_key": None,
           "reporter_domains": ["hr"], "created_at": NOW, "updated_at": NOW}
    row.update(over)
    return row


# ── T-18: one domain scope + derived permission ─────────────────────────────

def test_principal_pairs_is_virtual_roles_union_tenant_assignments(monkeypatch):
    from services.runtime import user_domain_assignments_store as uda
    seen = []
    monkeypatch.setattr(uda, "assigned_pairs",
                        lambda user, tenant: seen.append((user, tenant)) or {("legal", "lead")})
    pairs = authz_evaluator.principal_pairs(_human(["hr.operator"]))
    assert pairs == {("hr", "operator"), ("legal", "lead")}
    assert seen == [("u.test", TENANT)]
    # No tenant ⇒ JWT scope only (assignments are tenant rows).
    assert authz_evaluator.principal_pairs(_human(["hr.lead"], tenant=None)) == {("hr", "lead")}


def test_parameterized_verdict_reads_principal_pairs(monkeypatch):
    """``_parameterized_allow`` has no second scope computation (red if it stops
    calling ``principal_pairs``)."""
    monkeypatch.setattr(authz_evaluator, "principal_pairs", lambda p: {("hr", "lead")})
    p = _human([])  # no role at all: only the patched scope can grant
    assert authz_evaluator._parameterized_allow(p, ("hr.lead",), None)
    assert not authz_evaluator._parameterized_allow(p, ("finance.tax_lead",), None)


def test_view_domain_default_is_every_lead_role_of_the_legacy_map():
    perm = PERMISSIONS["feedback.view_domain"]
    derived = tuple(r for r, pair in LEGACY_ROLE_MAP.items()
                    if pair is not None and pair[1] == "lead" and r in VALID_ROLES)
    assert perm.default_roles == derived
    assert {"finance.tax_lead", "hr.lead", "kb.lead"} <= set(perm.default_roles)
    assert "platform.admin" not in perm.default_roles
    assert not perm.admin_floor and not perm.open_to_all


def test_lead_and_reporter_domains_come_from_principal_pairs(monkeypatch):
    from services.api import routes_feedback
    monkeypatch.setattr(authz_evaluator, "principal_pairs",
                        lambda p: {("hr", "lead"), ("finance", "operator")})
    monkeypatch.setattr(routes_feedback, "_allowed", lambda p, key: True)
    p = _human([])
    assert routes_feedback._domains(p) == {"hr", "finance"}
    assert routes_feedback._lead_domains(p) == {"hr"}
    monkeypatch.setattr(routes_feedback, "_allowed", lambda p, key: False)
    assert routes_feedback._lead_domains(p) == frozenset()


# ── T-19: store read rule, write rule, domain list ──────────────────────────

def test_load_lets_a_lead_read_by_domain_overlap_in_the_same_tenant():
    store = RecordingStore(one=[_report()])
    viewer = fb_store.Viewer(sub="hr.boss", tenant_id=TENANT, lead_domains=frozenset({"hr"}))
    fb_store._load(store, "fb_0000000000000001", viewer)
    sql, params = store.calls[-1]
    assert "tenant_id = %s AND (reporter_sub = %s OR reporter_domains && %s::text[])" in sql
    assert params == ("fb_0000000000000001", TENANT, "hr.boss", ["hr"])


def test_a_lead_opening_someone_elses_report_is_audited_the_reporter_is_not():
    lead = fb_store.Viewer(sub="hr.boss", tenant_id=TENANT, lead_domains=frozenset({"hr"}))
    store = RecordingStore(one=[_report(), {"n": 0}])
    fb_store.detail(store, "fb_0000000000000001", lead)
    assert [a["event_type"] for a in store.audits] == ["feedback.viewed_by_domain_lead"]
    assert store.audits[0]["payload"]["action"] == "detail"
    own = RecordingStore(one=[_report(), {"n": 0}])
    fb_store.detail(own, "fb_0000000000000001", fb_store.Viewer(sub="hr.op", tenant_id=TENANT))
    assert own.audits == []


def _reply_store(**report) -> "RecordingStore":
    event = {"event_id": "fbe_x", "feedback_id": "fb_0000000000000001", "actor_kind": "lead",
             "kind": "reply", "from_status": None, "to_status": None, "body": "b",
             "created_at": NOW}
    return RecordingStore(one=[_report(**report), _report(**report), event])


def _event_actor(store) -> str:
    sql, params = next(c for c in store.calls if "INSERT INTO platform_feedback_events" in c[0])
    return params[4]


def test_a_lead_replies_through_the_read_rule_as_lead_without_moving_status(monkeypatch):
    """R-27: whoever may OPEN the report may reply — the reply door is ``_load``."""
    monkeypatch.setattr(fb_store.attachments, "put_all", lambda *a, **k: {})
    lead = fb_store.Viewer(sub="hr.boss", tenant_id=TENANT, lead_domains=frozenset({"hr"}))
    store = _reply_store(status="need_info")
    fb_store.add_reply(store, "fb_0000000000000001", lead, body="để anh xem")
    assert store.calls[0][1][-1] == ["hr"]  # the lead's domains reach the read rule
    assert _event_actor(store) == "lead"
    assert not any("status = %s" in sql and "SET status" in sql for sql, _ in store.calls)
    assert store.audits[-1]["payload"]["actor_kind"] == "lead"


def test_reply_actor_kind_is_reporter_team_or_lead(monkeypatch):
    monkeypatch.setattr(fb_store.attachments, "put_all", lambda *a, **k: {})
    cases = [(fb_store.Viewer(sub="hr.op", tenant_id=TENANT), "reporter"),
             (fb_store.Viewer(sub="ai.team", tenant_id=None, is_triage=True), "team"),
             (fb_store.Viewer(sub="ams.boss", tenant_id=TENANT, view_all=True), "lead")]
    for viewer, kind in cases:
        store = _reply_store()
        fb_store.add_reply(store, "fb_0000000000000001", viewer, body="ok")
        assert _event_actor(store) == kind, viewer


def test_a_lead_outside_the_read_rule_still_gets_404():
    store = RecordingStore(one=[None])
    lead = fb_store.Viewer(sub="hr.boss", tenant_id=TENANT, lead_domains=frozenset({"hr"}))
    with pytest.raises(fb.FeedbackNotFound):
        fb_store.add_reply(store, "fb_0000000000000001", lead, body="để anh xem")


def test_create_freezes_the_sorted_distinct_reporter_domains(monkeypatch):
    monkeypatch.setattr(fb_store.attachments, "put_all", lambda *a, **k: {})
    store = RecordingStore(one=[{"n": 7}, _report()])
    fb_store.create(store, TENANT, reporter_sub="hr.op", category="bug", severity="major",
                    description="trắng trang", reporter_domains={"hr", "finance", ""})
    insert = next(p for s, p in store.calls if s.startswith("INSERT INTO platform_feedback ("))
    assert ["finance", "hr"] in insert


def test_list_domain_without_a_domain_never_queries():
    store = RecordingStore()
    assert fb_listing.list_domain(store, TENANT, set()) == ([], None, False)
    assert store.conns == 0
    with pytest.raises(fb.FeedbackValidationError):
        fb_listing.list_domain(store, TENANT, set(), status="open")


def test_list_domain_filters_tenant_and_domain_overlap_in_sql():
    store = RecordingStore(many=[[]])
    fb_listing.list_domain(store, TENANT, {"hr", "legal"}, status="received", limit=10)
    sql, params = store.calls[-1]
    assert "tenant_id = %s" in sql and "reporter_domains && %s::text[]" in sql
    assert params == ("received", TENANT, ["hr", "legal"], 11)


def test_triage_list_and_export_share_one_filter():
    a, b = RecordingStore(many=[[]]), RecordingStore(many=[[]])
    fb_listing.list_triage(a, status="need_info", category="bug", tenant_id=TENANT)
    fb_listing.export_rows(b, status="need_info", category="bug", tenant_id=TENANT,
                           max_rows=3)
    where, params = fb_listing.filters(status="need_info", category="bug", tenant_id=TENANT)
    assert f"WHERE {where} ORDER" in a.calls[-1][0] and f"WHERE {where} ORDER" in b.calls[-1][0]
    assert b.calls[-1][1] == (*params, 4)  # cap + 1: "over the cap" from the extra row


# ── T-24: renderer ──────────────────────────────────────────────────────────

INJECTIONS = ["=HYPERLINK(\"http://x\",\"y\")", "+1+1", "-2", "@SUM(A1)", "\tx", "\rx"]


def _export_rows() -> list[dict]:
    rows = []
    for i, text in enumerate(INJECTIONS):
        rows.append({"feedback_id": f"fb_{i:016x}", "code": f"FB-{i:04d}", "tenant_id": TENANT,
                     "created_at": NOW, "updated_at": NOW, "category": "bug",
                     "severity": "major", "status": "received" if i % 2 else "triaging",
                     "reporter_domains": ["hr"] if i % 3 else [], "reporter_sub": "=evil",
                     "description": text, "jira_key": None, "route": "/teams/x",
                     "attachment_count": i})
    return rows


def test_csv_has_the_r22_columns_portal_link_and_no_live_formula():
    rows = list(csv.reader(io.StringIO(fb_export.csv_bytes(_export_rows()).decode("utf-8-sig"))))
    assert rows[0] == [h for h, _ in fb_export.COLUMNS]
    first = dict(zip(rows[0], rows[1]))
    assert first["Liên kết"] == "/feedback/fb_0000000000000000"
    assert first["Tạo lúc"] == "2026-11-17 10:04"  # Asia/Ho_Chi_Minh
    assert first["Màn hình"] == "/teams/x"
    for line in rows[1:]:
        assert not any(c[:1] in FORMULA_TRIGGERS for c in line), line
    assert {r[10] for r in rows[1:]} == {f"'{t}" for t in INJECTIONS}


def test_xlsx_has_detail_and_summary_sheets_counted_from_the_same_rows():
    from openpyxl import load_workbook
    data = _export_rows()
    book = load_workbook(io.BytesIO(fb_export.xlsx_bytes(data)))
    assert book.sheetnames == ["Báo cáo", "Tệp đính kèm", "Tổng hợp"]
    detail = list(book["Báo cáo"].iter_rows())
    assert len(detail) == len(data) + 1
    assert all(c.data_type != "f" for row in detail for c in row)
    totals = [[c.value for c in row] for row in book["Tổng hợp"].iter_rows()]
    flat = {(r[0], r[1]) for r in totals if len(r) > 1}
    assert ("received", 3) in flat and ("triaging", 3) in flat
    assert ("hr", 4) in flat and (fb_export.NO_DOMAIN, 2) in flat
    assert ("2026-W47", 6) in flat and (TENANT, 6) in flat


# ── T-30 (R-26): absolute report + file links, sheet "Tệp đính kèm" ──────────

PORTAL = "https://portal.example.com"


def _files() -> list[dict]:
    return [{"attachment_id": f"fba_{i:016x}", "feedback_id": "fb_0000000000000001",
             "kind": "screenshot", "file_name": f"=shot{i}.png", "content_type": "image/png",
             "size_bytes": 10 + i, "created_at": NOW} for i in range(2)] + [
        {"attachment_id": "fba_orphan", "feedback_id": "fb_not_exported", "kind": "file",
         "file_name": "x.pdf", "content_type": "application/pdf", "size_bytes": 1,
         "created_at": NOW}]


def test_with_links_builds_the_authenticated_download_path_per_file():
    rows, files = fb_export.with_links(_export_rows(), _files(), PORTAL + "/")
    assert rows[0]["link"] == f"{PORTAL}/feedback/fb_0000000000000000"
    assert rows[1]["attachment_links"].split("\n") == [
        f"{PORTAL}/bff/api/feedback/fb_0000000000000001/attachments/fba_{i:016x}"
        for i in range(2)]
    assert rows[0]["attachment_links"] == "" and rows[0]["attachment_count"] == 0
    assert rows[1]["attachment_count"] == 2
    assert [f["code"] for f in files] == ["FB-0001", "FB-0001"]  # not-exported file dropped
    relative, _ = fb_export.with_links(_export_rows(), [], "")
    assert relative[0]["link"] == "/feedback/fb_0000000000000000"


def test_xlsx_files_sheet_has_one_clickable_line_per_file_and_guarded_names():
    from openpyxl import load_workbook
    rows, files = fb_export.with_links(_export_rows(), _files(), PORTAL)
    book = load_workbook(io.BytesIO(fb_export.xlsx_bytes(rows, files)))
    sheet = list(book["Tệp đính kèm"].iter_rows())
    assert [c.value for c in sheet[0]] == [h for h, _ in fb_export.FILE_COLUMNS]
    assert len(sheet) == 3
    assert sheet[1][1].value == "'=shot0.png"
    assert sheet[1][-1].hyperlink.target == files[0]["url"]
    link_col = [h for h, _ in fb_export.COLUMNS].index("Liên kết")
    assert list(book["Báo cáo"].iter_rows())[1][link_col].hyperlink.target == rows[0]["link"]
    csv_rows = list(csv.reader(io.StringIO(fb_export.csv_bytes(rows).decode("utf-8-sig"))))
    assert dict(zip(csv_rows[0], csv_rows[2]))["Link tệp"] == rows[1]["attachment_links"]


def test_export_attachments_reads_active_files_of_the_exported_reports_only():
    store = RecordingStore(many=[[_files()[0]]])
    assert fb_listing.export_attachments(store, []) == [] and store.calls == []
    fb_listing.export_attachments(store, ["fb_0000000000000001"])
    sql, params = store.calls[-1]
    assert "feedback_id = ANY(%s) AND status = 'active'" in sql and "object_key" not in sql
    assert params == (["fb_0000000000000001"],)


def test_summary_counts_a_report_once_per_domain():
    out = dict(fb_export.summary([{"reporter_domains": ["hr", "legal"], "created_at": NOW}]))
    assert out["Theo mảng người báo"] == [("hr", 1), ("legal", 1)]
    assert out["Tổng số báo cáo"] == [("", 1)]


def test_safe_text_is_the_one_guard_and_strips_illegal_c0():
    assert safe_text("=1+1\x01") == "'=1+1"
    assert safe_text("ok") == "ok"
    from services.api import routes_kb_unanswered
    assert routes_kb_unanswered._safe_text is safe_text


# ── T-24: route gates (store double; PG lane covers the real rows) ──────────

@pytest.fixture
def export_api(monkeypatch):
    from services.api import routes_feedback, routes_feedback_export
    from services.api.auth import current_principal
    from services.api import config_flags
    # Enforced model = legacy (the default); the per-tenant flag read needs the app DB.
    monkeypatch.setattr(config_flags, "rbac_parameterized_enabled", lambda tenant_id=None: False)
    store = RecordingStore()
    monkeypatch.setattr(routes_feedback, "_get_store", lambda: store)
    monkeypatch.setattr(routes_feedback_export, "_get_store", lambda: store)
    from services.api.error_handlers import app_exception_handler
    from services.api.errors import AppException
    app = FastAPI()
    app.add_exception_handler(AppException, app_exception_handler)
    app.include_router(routes_feedback_export.router)
    app.include_router(routes_feedback.router)
    who = {"p": _human(["platform.admin"], username="admin.platform")}
    app.dependency_overrides[current_principal] = lambda: who["p"]
    return TestClient(app, raise_server_exceptions=False), store, who, monkeypatch


def test_export_is_triage_only_and_refuses_service_principals(export_api):
    client, _, who, _ = export_api
    who["p"] = _human(["finance.tax_lead"])
    assert client.get("/feedback/export").status_code == 403
    who["p"] = Principal(username="svc", email="", name="", roles=["platform.admin"],
                         groups=[], kind="service", scopes=("feedback.triage",))
    assert client.get("/feedback/export").status_code == 403


def test_export_over_the_cap_fails_loud_with_the_matched_count(export_api):
    client, store, _, monkeypatch = export_api
    monkeypatch.setattr(fb_export, "MAX_ROWS", 2)
    store.many = [[_export_rows()[i] for i in range(3)]]
    store.one = [{"n": 9}]
    resp = client.get("/feedback/export", params={"format": "csv"})
    assert resp.status_code == 422, resp.text
    assert resp.json()["detail"]["error"] == "FEEDBACK_EXPORT_TOO_LARGE"
    assert resp.json()["detail"]["total"] == 9
    assert store.audits == []


def test_export_returns_the_file_and_audits_filters_and_count(export_api):
    client, store, _, monkeypatch = export_api
    store.many = [_export_rows()[:2], _files()[:1]]
    monkeypatch.setenv("AGENTOS_PORTAL_PUBLIC_URL", PORTAL)
    resp = client.get("/feedback/export",
                      params={"format": "csv", "status": "received", "tenant_id": TENANT})
    assert resp.status_code == 200, resp.text
    assert f"{PORTAL}/bff/api/feedback/fb_0000000000000001/attachments/" in resp.text
    assert resp.headers["content-type"].startswith("text/csv")
    assert resp.headers["content-disposition"].startswith('attachment; filename="feedback-')
    assert store.audits[-1]["event_type"] == "feedback.exported"
    assert store.audits[-1]["payload"] == {
        "format": "csv", "row_count": 2,
        "filters": {"status": "received", "category": None, "tenant_id": TENANT}}
    assert client.get("/feedback/export", params={"format": "pdf"}).status_code == 422
    assert client.get("/feedback/export", params={"status": "open"}).status_code == 422


def test_export_obeys_the_kill_switch(export_api, monkeypatch):
    client = export_api[0]
    monkeypatch.setenv("AGENTOS_FEEDBACK_ENABLED", "false")
    assert client.get("/feedback/export").status_code == 404


def test_domain_route_refuses_non_leads_and_service_principals(export_api):
    client, _, who, _ = export_api
    who["p"] = _human(["finance.approver"])
    assert client.get("/feedback/domain").status_code == 403
    who["p"] = Principal(username="svc", email="", name="", roles=["hr.lead"], groups=[],
                         kind="service")
    assert client.get("/feedback/domain").status_code == 403


def test_domain_route_lists_the_callers_lead_domains_in_their_tenant(export_api, monkeypatch):
    client, store, who, _ = export_api
    monkeypatch.setattr(authz_evaluator, "principal_pairs",
                        lambda p: {("hr", "lead"), ("finance", "operator")})
    who["p"] = _human(["hr.lead"])
    store.many = [[]]
    resp = client.get("/feedback/domain", params={"category": "bug"})
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"items": [], "next_cursor": None, "has_more": False}
    assert store.calls[-1][1] == ("bug", TENANT, ["hr"], 51)


# ── T-27 (R-24): feedback.view_all — read every report, write nothing ───────

def test_view_all_defaults_to_ams_lead_only():
    perm = PERMISSIONS["feedback.view_all"]
    assert perm.default_roles == ("ams.lead",)
    assert not perm.admin_floor and not perm.open_to_all


def test_load_with_view_all_has_no_tenant_or_domain_filter():
    store = RecordingStore(one=[_report(tenant_id="long_chau", reporter_domains=[])])
    viewer = fb_store.Viewer(sub="ams.boss", tenant_id=TENANT, view_all=True)
    fb_store._load(store, "fb_0000000000000001", viewer)
    sql, params = store.calls[-1]
    assert "tenant_id" not in sql and "reporter_domains" not in sql
    assert params == ("fb_0000000000000001",)


def test_a_view_all_read_is_audited_and_the_reply_uses_the_same_rule():
    viewer = fb_store.Viewer(sub="ams.boss", tenant_id=TENANT, view_all=True)
    store = RecordingStore(one=[_report(), {"n": 0}])
    fb_store.detail(store, "fb_0000000000000001", viewer)
    assert store.audits[0]["event_type"] == "feedback.viewed_by_domain_lead"
    assert store.audits[0]["payload"]["view_all"] is True
    assert store.audits[0]["payload"]["viewer_tenant"] == TENANT
    write = RecordingStore(one=[None])
    with pytest.raises(fb.FeedbackNotFound):
        fb_store.add_reply(write, "fb_0000000000000001", viewer, body="để anh xem")
    assert "reporter_domains" not in write.calls[-1][0]  # view_all reads (and replies) any


def test_viewer_gets_view_all_from_the_permission_only(export_api):
    from services.api import routes_feedback
    assert routes_feedback.require_viewer(_human(["ams.lead"])).view_all is True
    assert routes_feedback.require_viewer(_human(["hr.lead"])).view_all is False
    # The list needs no tenant, so neither does opening a row of it (review P2).
    tenantless = routes_feedback.require_viewer(_human(["ams.lead"], tenant=None))
    assert tenantless.view_all is True and tenantless.tenant_id is None


def test_domain_route_lists_every_tenant_for_view_all(export_api, monkeypatch):
    client, store, who, _ = export_api
    monkeypatch.setattr(authz_evaluator, "principal_pairs", lambda p: {("ams", "lead")})
    who["p"] = _human(["ams.lead"])
    store.many = [[]]
    resp = client.get("/feedback/domain", params={"category": "bug"})
    assert resp.status_code == 200, resp.text
    sql, params = store.calls[-1]
    assert "reporter_domains" not in sql and TENANT not in params
    assert params == ("bug", 51)
    who["p"] = _human(["ams.lead"])
    assert client.get("/feedback/export").status_code == 403
    assert client.get("/feedback/triage").status_code == 403


# ── T-32 (R-28): the status control reads the ONE transition table ───────────

def test_settings_publish_the_server_transition_table(export_api):
    client = export_api[0]
    resp = client.get("/feedback/settings")
    assert resp.status_code == 200, resp.text
    assert resp.json()["transitions"] == {k: list(v) for k, v in fb.TRANSITIONS.items()}
    assert set(resp.json()["transitions"]) == set(fb.STATUSES)


def test_export_router_is_registered_before_the_feedback_router():
    """``/feedback/{feedback_id}`` would capture ``/feedback/export`` otherwise."""
    src = (Path(__file__).resolve().parents[1] / "api" / "_v2_bootstrap.py").read_text()
    assert src.index("include_router(routes_feedback_export.router)") < \
        src.index("include_router(routes_feedback.router)")
