"""Spec kb-doc-faq-lifecycle D-5 / D-7 / D-15 / R-4 (S3-H): the lifecycle CONFIG API.

Runs on the per-test PostgreSQL clone through the REAL router tree (``routes_kb_faq`` →
``routes_kb_faq_lifecycle`` → ``routes_kb_lifecycle_admin``). Each block is red when
its rule is removed: permission (``kb.admin``), tenant override of shared defaults,
soft delete, the KHAC / seeded-code rules, value validation per setting key, the audit
row of every write — and (ADR-0097, T-12) that department membership is NOT managed
here: the member routes are gone, the old table is unused, ``GET /kb/me/permissions``
shows what the identity token grants.
"""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.api._kb_db import kb_connection
from services.api.auth import Principal, current_principal

TENANT = "fptshop"
BASE = "/kb/admin"


def _client(*roles: str, user: str = "root") -> TestClient:
    from services.api import routes_kb_faq

    app = FastAPI()
    app.include_router(routes_kb_faq.router)
    principal = Principal(username=user, email="t@local", name="T", roles=list(roles),
                          groups=list(roles), tenant_id=TENANT)
    app.dependency_overrides[current_principal] = lambda: principal
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture()
def admin() -> TestClient:
    return _client("platform.admin")


class _Schedules:
    """Temporal double: the job hour re-arms ``kb-lifecycle-daily`` in the same write
    (spec v2 R-32); the failure path is pinned in ``test_kb_lifecycle_v2_rules``."""

    async def create_schedule(self, schedule_id, schedule):
        return None


@pytest.fixture(autouse=True)
def _temporal(monkeypatch):
    from services.api import app as app_module

    async def client():
        return _Schedules()

    monkeypatch.setattr(app_module, "_get_temporal_client", client)


def _audits(event: str) -> list[dict]:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT actor, tenant_id, payload_json FROM audit_events "
                    "WHERE event_type = %s ORDER BY id", (event,))
        return [dict(r) for r in cur.fetchall()]


def _error(res) -> str:
    return res.json()["detail"]["error"]


# ── permission ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize("path", ["cancel-reasons", "quality-thresholds",
                                  "lifecycle-settings"])
def test_reads_and_writes_need_the_kb_admin_permission(path):
    """Through the REAL app (its auth + error handlers): kb.read only ⇒ 403 on read and
    write, a platform admin ⇒ 200 (configuration is open to admins, D-15)."""
    from services.api.app import app
    from services.api.auth import make_dev_token

    client = TestClient(app, raise_server_exceptions=False)

    def hdr(user: str) -> dict:
        return {"Authorization": f"Bearer {make_dev_token(user)}"}

    assert client.get(f"{BASE}/{path}").status_code == 401
    assert client.get(f"{BASE}/{path}", headers=hdr("finance.approver")).status_code == 403
    write = client.put if path == "lifecycle-settings" else client.post
    target = f"{BASE}/{path}/expiry_notice_days" if path == "lifecycle-settings" \
        else f"{BASE}/{path}"
    assert write(target, headers=hdr("finance.approver"), json={}).status_code == 403
    assert client.get(f"{BASE}/{path}", headers=hdr("admin.platform")).status_code == 200


# ── department membership is NOT AgentOS data (ADR-0097, T-12) ──────────────


@pytest.mark.parametrize("method,path", [
    ("get", f"{BASE}/department-members"), ("post", f"{BASE}/department-members"),
    ("patch", f"{BASE}/department-members/1")])
def test_the_membership_admin_routes_are_gone(admin, method, path):
    res = getattr(admin, method)(path, **({} if method == "get" else {"json": {}}))
    assert res.status_code in (404, 405), res.text


def test_the_membership_table_is_deprecated_and_unused():
    """The table stays (no drop in this change) but NO code reads or writes it: only the
    migration that creates it (and its deprecation note) names it."""
    import pathlib

    root = pathlib.Path(__file__).resolve().parents[2]
    users = sorted(str(p.relative_to(root)) for p in (root / "services").rglob("*.py")
                   if "tests" not in p.parts and "kb_department_member" in p.read_text())
    assert users == ["services/runtime/migrations/kb_doc_faq_lifecycle.py"]
    scripts = [p.name for p in (root / "scripts").glob("*.py")
               if "kb_department_member" in p.read_text()]
    assert scripts == []


def test_my_permissions_show_what_the_token_grants_read_only():
    """``GET /kb/me/permissions`` (kb.read): source + per-department level + admin
    read-only + the "rights come from SSO/IAM" notice; nothing stored."""
    from services.runtime.knowledge.department_access import PERMISSIONS_NOTICE
    # #1672: the stable code the portal translates (the VI text stays for old clients).
    from services.runtime.knowledge.department_access import PERMISSIONS_NOTICE_CODE
    assert PERMISSIONS_NOTICE_CODE == "permissions_from_sso"

    from ._kb_identity import principal

    def me(**kwargs) -> dict:
        from services.api import routes_kb_faq

        app = FastAPI()
        app.include_router(routes_kb_faq.router)
        app.dependency_overrides[current_principal] = lambda: principal(**kwargs)
        res = TestClient(app, raise_server_exceptions=False).get("/kb/me/permissions")
        assert res.status_code == 200, res.text
        return res.json()

    grouped = me(user="hr.lead", roles=["kb.author"], tenant_id=TENANT,
                 groups=["/kb/hr/lead", "kb/hr/author", "/kb/finance-accounting/author",
                         "/chains/fptshop", "kb/HR/lead"], departments=["legal"])
    assert grouped == {"source": "groups", "admin_read_only": False,
                       "notice": PERMISSIONS_NOTICE, "notice_code": PERMISSIONS_NOTICE_CODE,
                       "departments": [{"department": "finance-accounting", "level": "author"},
                                       {"department": "hr", "level": "lead"}]}
    fallback = me(user="sso", roles=["hr.lead"], tenant_id=TENANT, departments=["hr", "qa"])
    assert fallback["source"] == "roles_departments"
    assert fallback["departments"] == [{"department": "hr", "level": "lead"},
                                       {"department": "qa", "level": "lead"}]
    admin = me(user="root", roles=["platform.admin"], tenant_id=TENANT)
    assert (admin["source"], admin["departments"], admin["admin_read_only"]) == (
        "none", [], True)
    reader = me(user="nv", roles=["finance.approver", "tenant.member"], tenant_id=TENANT)
    assert (reader["source"], reader["admin_read_only"]) == ("none", False)



# ── cancel reasons (R-7, D-7) ────────────────────────────────────────────────


def _reason(admin, code: str) -> dict:
    rows = admin.get(f"{BASE}/cancel-reasons", params={"include_archived": True}).json()
    return next(r for r in rows["reasons"] if r["code"] == code and not r["shared"])


def test_the_nine_seeded_codes_are_listed_as_shared_defaults(admin):
    body = admin.get(f"{BASE}/cancel-reasons").json()
    assert len(body["seeded_codes"]) == 9 and body["always_active"] == "KHAC"
    shared = {r["code"] for r in body["reasons"] if r["shared"]}
    assert shared == set(body["seeded_codes"])


def test_a_shared_default_is_overridden_per_unit_never_edited_in_place(admin):
    from services.runtime.knowledge import faq_delete

    shared = next(r for r in admin.get(f"{BASE}/cancel-reasons").json()["reasons"]
                  if r["code"] == "NHAY_CAM")
    res = admin.patch(f"{BASE}/cancel-reasons/{shared['id']}", json={"label": "x"})
    assert res.status_code == 409 and _error(res) == "ROW_IS_SHARED"
    # Disable it for THIS unit: an override row, archived — the reader then refuses it.
    res = admin.post(f"{BASE}/cancel-reasons", json={
        "code": "NHAY_CAM", "label": "Nhạy cảm", "counts_for_ai": False,
        "status": "archived"})
    assert res.status_code == 200 and res.json()["shared"] is False
    with kb_connection() as conn:
        assert faq_delete.cancel_reason(conn, TENANT, "NHAY_CAM") is None
        assert faq_delete.cancel_reason(conn, "long_chau", "NHAY_CAM") is not None
    # The override's code is immutable; its label / flags / status are not.
    own = _reason(admin, "NHAY_CAM")
    res = admin.patch(f"{BASE}/cancel-reasons/{own['id']}",
                      json={"status": "active", "label": "Không nên công bố", "code": "X"})
    assert res.status_code == 200, res.text
    assert (res.json()["code"], res.json()["label"]) == ("NHAY_CAM", "Không nên công bố")
    assert _audits("kb.cancel_reason.write")[-1]["payload_json"]["code"] == "NHAY_CAM"


@pytest.mark.parametrize("body", [
    {"code": "KHAC", "label": "Lý do khác", "status": "archived", "requires_note": True},
    {"code": "KHAC", "label": "Lý do khác", "requires_note": False},
    {"code": "sai noi dung", "label": "x"},
])
def test_khac_stays_usable_with_its_note_and_codes_keep_their_shape(admin, body):
    res = admin.post(f"{BASE}/cancel-reasons", json=body)
    assert res.status_code == 422 and _error(res) == "VALIDATION_ERROR", res.text


def test_a_unit_adds_its_own_code_and_cancel_accepts_it(admin):
    from services.runtime.knowledge import faq_delete

    res = admin.post(f"{BASE}/cancel-reasons", json={
        "code": "SAI_BIEU_MAU", "label": "Sai biểu mẫu", "ord": 95})
    assert res.status_code == 200, res.text
    with kb_connection() as conn:
        assert faq_delete.cancel_reason(conn, TENANT, "SAI_BIEU_MAU")["label"] == "Sai biểu mẫu"
    archived = admin.patch(f"{BASE}/cancel-reasons/{res.json()['id']}",
                           json={"status": "archived"})
    assert archived.status_code == 200
    with kb_connection() as conn:
        assert faq_delete.cancel_reason(conn, TENANT, "SAI_BIEU_MAU") is None


# ── thresholds + settings (D-7) ──────────────────────────────────────────────


def test_a_threshold_is_overridden_per_department_and_validated(admin):
    res = admin.post(f"{BASE}/quality-thresholds", json={
        "metric": "M1", "period": "week", "max_ratio": 0.3, "min_count": 40,
        "department_slug": "hr"})
    assert res.status_code == 200, res.text
    row = res.json()
    assert (row["department_slug"], row["max_ratio"], row["shared"]) == ("hr", 0.3, False)
    patched = admin.patch(f"{BASE}/quality-thresholds/{row['id']}", json={"max_ratio": 0.2})
    assert patched.status_code == 200 and patched.json()["max_ratio"] == 0.2
    for bad in ({"metric": "M10", "period": "week", "max_ratio": 0.2},
                {"metric": "M1", "period": "month", "max_ratio": 0.2},
                {"metric": "M1", "period": "week", "max_ratio": 1.5}):
        assert admin.post(f"{BASE}/quality-thresholds", json=bad).status_code == 422, bad
    shared = next(r for r in admin.get(f"{BASE}/quality-thresholds").json()["thresholds"]
                  if r["shared"])
    res = admin.patch(f"{BASE}/quality-thresholds/{shared['id']}", json={"max_ratio": 0.1})
    assert res.status_code == 409


@pytest.mark.parametrize("key,value,ok", [
    ("ocr_sla_business_days", 3, True), ("ocr_sla_business_days", 0, False),
    ("ocr_sla_business_days", "2", False), ("expiry_notice_days", 14, True),
    ("expiry_notice_days", 400, False), ("daily_job_cron", "30 1 * * 1-5", True),
    ("daily_job_cron", "61 0 * * *", False), ("daily_job_cron", "5 0 * *", False),
    ("daily_job_timezone", "Asia/Bangkok", True), ("daily_job_timezone", "Mars/Base", False),
    ("unknown_key", 1, False),
    ("ai_quality_recipients", ["ai.lead", "Quality.Owner@frt.vn"], True),
    ("ai_quality_recipients", [], True), ("ai_quality_recipients", "ai.lead", False),
    ("ai_quality_recipients", ["ai lead"], False), ("ai_quality_recipients", [7], False),
    ("ai_quality_recipients", [f"u{i}" for i in range(51)], False),
])
def test_settings_are_validated_by_key(admin, key, value, ok):
    res = admin.put(f"{BASE}/lifecycle-settings/{key}", json={"value": value})
    assert (res.status_code == 200) is ok, res.text
    if not ok:
        assert _error(res) == "VALIDATION_ERROR"


def test_a_setting_override_is_what_the_daily_job_reads(admin):
    from services.runtime.knowledge import kb_warnings

    res = admin.put(f"{BASE}/lifecycle-settings/expiry_notice_days",
                    json={"value": 10, "department_slug": "hr"})
    assert res.status_code == 200, res.text
    assert admin.put(f"{BASE}/lifecycle-settings/daily_job_cron",
                     json={"value": "5 0 * * *", "department_slug": "hr"}).status_code == 422
    with kb_connection() as conn:
        assert kb_warnings.lifecycle_setting(conn, TENANT, "expiry_notice_days",
                                              department="hr") == 10
        assert kb_warnings.lifecycle_setting(conn, TENANT, "expiry_notice_days",
                                              department="it") == 7
    settings = admin.get(f"{BASE}/lifecycle-settings").json()
    # Every key but the unseeded AI-quality recipients (TD-2160) has a shared default —
    # the v2 keys (FAQ review SLA, role labels) included: ``SETTING_KEYS`` lists them.
    assert {s["key"] for s in settings["settings"]} | {"ai_quality_recipients"} == set(
        settings["keys"])
    assert _audits("kb.lifecycle_setting.write")[-1]["payload_json"]["value"] == 10


def test_ai_quality_recipients_are_a_tenant_wide_audited_list_never_seeded(admin):
    """TD-2160: the AI-quality notice routing list is business config — written by
    ``kb.config`` only, lower-cased + de-duplicated, one value for the whole unit,
    audited, and NOT seeded (empty ⇒ the notice records ``not_configured``)."""
    from services.runtime.knowledge import kb_notify, kb_warnings

    listing = admin.get(f"{BASE}/lifecycle-settings").json()
    assert "ai_quality_recipients" in listing["keys"]
    assert "ai_quality_recipients" in listing["tenant_wide_keys"]
    assert all(s["key"] != "ai_quality_recipients" for s in listing["settings"])
    url = f"{BASE}/lifecycle-settings/ai_quality_recipients"
    # kb.config gate (403 for kb.admin-only): test_kb_config_permission.CONFIG_WRITES.
    assert admin.put(url, json={"value": ["ai.lead"], "department_slug": "hr"}
                     ).status_code == 422
    res = admin.put(url, json={"value": [" AI.Lead ", "ai.lead", "qa.owner"]})
    assert res.status_code == 200, res.text
    assert res.json()["value"] == ["ai.lead", "qa.owner"]
    with kb_connection() as conn:
        assert kb_notify.resolve_recipients(conn, TENANT, kb_notify.EVENT_QUALITY_BREACH,
                                            payload={}) == ["ai.lead", "qa.owner"]
        assert kb_warnings.lifecycle_setting(conn, TENANT, "ai_quality_recipients") == [
            "ai.lead", "qa.owner"]
    assert _audits("kb.lifecycle_setting.write")[-1]["payload_json"]["value"] == [
        "ai.lead", "qa.owner"]


# ── kind / demo seed (T-10 precondition) ─────────────────────────────────────


def test_the_demo_seed_names_owner_departments_once_and_never_undoes_an_admin_edit():
    """``scripts/seed_db.seed_kb_departments`` (kind/demo only): categories owned by
    ``hr`` / ``finance-accounting`` (the department ids of the kind realm's KB groups) —
    and NO authorization data (ADR-0097). A re-run after an admin re-pointed a category
    changes nothing."""
    from scripts.seed_db import seed_kb_departments

    with kb_connection() as conn:
        first = seed_kb_departments(conn)
    # spec v2 R-25 / T-14: the migration already owns every shared seed category (the
    # same hr / finance-accounting mapping), so the demo seed has nothing left to name.
    assert first == {"categories": 0}
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT slug, owner_department_slug AS d FROM kb_category WHERE slug IN "
                    "('human-resources', 'payroll-benefits', 'finance-accounting')")
        owners = {r["slug"]: r["d"] for r in cur.fetchall()}
        # R-53: the membership table is not created any more (ADR-0097: no authorization
        # data in AgentOS), so nothing can be seeded into it.
        cur.execute("SELECT to_regclass('public.kb_department_member') IS NULL AS gone")
        assert cur.fetchone()["gone"], "no membership table on a fresh database"
    assert owners == {"human-resources": "hr", "payroll-benefits": "hr",
                      "finance-accounting": "finance-accounting"}
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("UPDATE kb_category SET owner_department_slug = 'people' "
                    "WHERE slug = 'payroll-benefits'")
        conn.commit()
    with kb_connection() as conn:
        assert seed_kb_departments(conn) == {"categories": 0}
        cur = conn.cursor()
        cur.execute("SELECT owner_department_slug AS d FROM kb_category "
                    "WHERE slug = 'payroll-benefits'")
        assert {r["d"] for r in cur.fetchall()} == {"people"}
