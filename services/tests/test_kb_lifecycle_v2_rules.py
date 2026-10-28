"""Spec kb-doc-faq-lifecycle v2, T-14 (part 1): permissions + configuration rules.

Per-test PostgreSQL clone, the REAL router tree and the REAL governance modules. Each
block is red when its rule is removed:

* **R-25 / D-17** no "no department ⇒ by role" branch in ``department_access``; the
  technical department ``eval`` grants nothing (a ``kb/eval/lead`` group included);
  category writes without a valid department ⇒ 422 ``DEPARTMENT_REQUIRED``; the shared
  seed categories own a department (an UPDATE of them is no longer a 500).
* **R-26** ``/kb/categories`` and ``/kb/scopes`` writes need ``kb.config``.
* **R-27 / D-16** the 2-level chain's shape is fixed (409 ``CHAIN_FIXED``); role labels
  are per-department settings, audited old / new.
* **R-32** FAQ review SLA setting; the job hour re-arms the Temporal Schedule in the
  same operation, and a schedule failure keeps the old value (503).
* **R-34** historical FAQ doors under a chain ⇒ 409; ``allowed_actions`` never offers them.
* **R-35** every ``/kb/sources`` write ⇒ 409 ``SOURCE_SYNC_DISABLED``.
* **R-36** ``cancel_by`` / ``cancel_level`` on the FAQ read.
"""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.api._kb_db import kb_connection
from services.api.auth import current_principal
from services.runtime.knowledge import department_access as access
from services.runtime.knowledge.kb_claims import KbClaims, resolve
from services.runtime.migrations._kb_vocab import EVAL_DEPARTMENT

from ._kb_identity import fake_idp, principal  # noqa: F401 - autouse fixture

TENANT = "fptshop"
ADMIN_ROLES = ("platform.admin",)


def _client(user: str, *roles: str, groups: tuple[str, ...] = ()) -> TestClient:
    from services.api import routes_kb_admin, routes_kb_faq

    app = FastAPI()
    app.include_router(routes_kb_faq.router)
    app.include_router(routes_kb_admin.router)
    app.dependency_overrides[current_principal] = lambda: principal(
        user, roles, TENANT, groups=groups)
    return TestClient(app, raise_server_exceptions=False)


def _sql(statement: str, params: tuple | dict = ()) -> list[dict]:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(statement, params)
        rows = [dict(r) for r in cur.fetchall()] if cur.description else []
        conn.commit()
    return rows


def _err(res) -> str:
    return res.json()["detail"]["error"]


@pytest.fixture()
def admin() -> TestClient:
    return _client("plat.admin", *ADMIN_ROLES)


# ── R-25 / D-17: department_access ───────────────────────────────────────────


def test_no_department_is_refused_not_governed_by_role_alone():
    """The old branch let any kb.lead act on a category without an owner (by role)."""
    claims = KbClaims(["kb.lead"], groups=["/kb/hr/lead"])
    with kb_connection() as conn, pytest.raises(access.DepartmentDenied) as refused:
        access.scope_roles(conn, TENANT, actor="hr.lead9", roles=claims, department=None)
    assert refused.value.code == access.CODE_DEPARTMENT_REQUIRED


@pytest.mark.parametrize("token", [
    KbClaims(["kb.lead"], groups=["/kb/eval/lead"]),
    KbClaims(["kb.lead"], departments=[EVAL_DEPARTMENT]),
    KbClaims(["platform.admin", "kb.lead"], groups=["/kb/eval/lead", "/kb/hr/lead"]),
])
def test_eval_grants_nothing_and_every_write_there_is_403(token):
    assert EVAL_DEPARTMENT not in resolve(token).departments()
    with kb_connection() as conn, pytest.raises(access.DepartmentDenied) as refused:
        access.scope_roles(conn, TENANT, actor="someone", roles=token,
                           department=EVAL_DEPARTMENT)
    assert refused.value.code == access.CODE_FORBIDDEN_DEPARTMENT
    assert EVAL_DEPARTMENT not in (access.visible_departments(
        None, TENANT, actor="someone", roles=KbClaims(["kb.lead"],
                                                      groups=["/kb/eval/lead"])) or ())


def test_a_floor_read_sees_the_levels_of_any_token_department():
    """``/kb/approval/chain`` without a category (the floor): ``can_act`` reflects the
    caller's levels in ANY of its departments — display only (writes re-check the row)."""
    with kb_connection() as conn:
        lead = access.scope_roles_any(conn, TENANT, actor="x",
                                      roles=KbClaims(["kb.lead"], departments=["hr"]))
        nobody = access.scope_roles_any(conn, TENANT, actor="y",
                                        roles=KbClaims(["platform.admin"]))
    assert "kb.lead" in lead and nobody == ()


def test_pending_counts_have_no_unowned_branch():
    """The badge SQL counted rows of owner-less categories for everyone."""
    import inspect

    assert "= ''" not in inspect.getsource(access.pending_counts)


def test_an_in_chain_faq_without_department_is_neither_counted_nor_queued():
    """S12 review: the badge left owner-less rows out (R-25) but the queue read still
    listed them to every department — a count lower than its rows, and work nobody may
    do (DEPARTMENT_REQUIRED). Both now leave them out; the admin (all departments)
    still sees them in both. Red with the queue predicate's ``pending`` guard removed."""
    from services.runtime.knowledge import approval_chain
    from services.tests.test_kb_doc_lifecycle import category_id, faq, ingest

    category_id()
    document_id = ingest()
    _sql("UPDATE kb_document SET category_id = NULL WHERE id = %s", (document_id,))
    faq_id = faq(document_id, "candidate")
    with kb_connection() as conn:
        step = approval_chain.resolve_chain(conn, TENANT, category_id=None).stages[0]
        _sql("UPDATE kb_faq SET approval_stage_id = %s WHERE id = %s", (step.id, faq_id))
        hr = frozenset({"hr"})
        queued = [int(r["id"]) for r in access.pending_for_stage(
            conn, TENANT, step, departments=hr)]
        counted = access.pending_counts(conn, TENANT, departments=hr).get(step.id, 0)
        admin_queue = [int(r["id"]) for r in access.pending_for_stage(conn, TENANT, step)]
        admin_count = access.pending_counts(conn, TENANT).get(step.id, 0)
    assert faq_id not in queued and counted == len(queued)
    assert faq_id in admin_queue and admin_count >= 1


def test_every_shared_seed_category_owns_a_department_and_updates_cleanly():
    from services.runtime.migrations.kb_feedback_wave import SEED_CATEGORIES
    from services.runtime.migrations.kb_lifecycle_v2 import seed_category_department

    rows = {r["slug"]: r["owner_department_slug"] for r in _sql(
        "SELECT slug, owner_department_slug FROM kb_category WHERE tenant_id IS NULL")}
    for slug, _label, _ord in SEED_CATEGORIES:
        assert rows[slug] == seed_category_department(slug), slug
    assert rows["human-resources"] == rows["payroll-benefits"] == "hr"
    # an UPDATE re-checks the NOT VALID CHECK: a shared row without owner was a 500
    _sql("UPDATE kb_category SET ord = ord WHERE tenant_id IS NULL")


# ── R-25 / R-26: categories + scopes are configuration ──────────────────────


def _real():
    """The REAL app (auth + RBAC matrix + problem handlers) — a 403 ``PERMISSION_DENIED``
    carries ``permission``; ``kb_admin`` = finance.lead (kb.admin, NOT kb.config)."""
    from services.api.app import app

    from ._kb_doc_fixtures import ADMIN as KB_ADMIN, CONFIG, hdr

    return TestClient(app, raise_server_exceptions=False), hdr(KB_ADMIN), hdr(CONFIG)


def test_category_writes_need_kb_config():
    client, kb_admin, config = _real()
    body = {"slug": "hr-onboarding", "label": "Tiếp nhận", "owner_department_slug": "hr"}
    res = client.post("/kb/categories", json=body, headers=kb_admin)
    assert res.status_code == 403 and res.json()["permission"] == "kb.config", res.text
    created = client.post("/kb/categories", json=body, headers=config)
    assert created.status_code == 200, created.text
    assert created.json()["owner_department_slug"] == "hr"
    patched = client.patch(f"/kb/categories/{created.json()['id']}", json={"label": "X"},
                           headers=kb_admin)
    assert patched.status_code == 403
    assert client.get("/kb/categories", headers=kb_admin).status_code == 200


@pytest.mark.parametrize("owner", [None, "", "  ", "Phòng HR", "hr_policy"])
def test_category_without_a_valid_department_is_422(admin, owner):
    body = {"slug": "brand-new-slug", "label": "Mới"}
    if owner is not None:
        body["owner_department_slug"] = owner
    res = admin.post("/kb/categories", json=body)
    assert res.status_code == 422 and _err(res) == "DEPARTMENT_REQUIRED", res.text


def test_category_patch_cannot_clear_the_department(admin):
    created = admin.post("/kb/categories", json={
        "slug": "hr-leave", "label": "Nghỉ", "owner_department_slug": "hr"}).json()
    res = admin.patch(f"/kb/categories/{created['id']}", json={"owner_department_slug": ""})
    assert res.status_code == 422 and _err(res) == "DEPARTMENT_REQUIRED"
    ok = admin.patch(f"/kb/categories/{created['id']}",
                     json={"owner_department_slug": "finance-accounting"})
    assert ok.status_code == 200 and ok.json()["owner_department_slug"] == "finance-accounting"


def test_a_shared_seed_slug_keeps_its_owner_when_reworded(admin):
    res = admin.post("/kb/categories", json={"slug": "human-resources", "label": "Nhân sự FS"})
    assert res.status_code == 200, res.text
    assert res.json()["owner_department_slug"] == "hr"


def test_scope_writes_need_kb_config():
    client, kb_admin, config = _real()
    assert client.post("/kb/scopes", json={"label": "Toàn quốc"},
                       headers=kb_admin).status_code == 403
    created = client.post("/kb/scopes", json={"label": "Toàn quốc"}, headers=config)
    assert created.status_code == 200, created.text
    assert client.patch(f"/kb/scopes/{created.json()['id']}", json={"label": "Y"},
                        headers=kb_admin).status_code == 403
    assert client.get("/kb/scopes", headers=kb_admin).status_code == 200


# ── R-27 / D-16: the chain's shape is fixed ──────────────────────────────────


def _stages() -> dict[str, dict]:
    return {r["stage_key"]: r for r in _sql(
        "SELECT id, stage_key, role, sod_mode, status, tenant_id FROM kb_approval_stage "
        "WHERE status = 'active' AND category_id IS NULL ORDER BY id")}


@pytest.mark.parametrize("body", [
    {"stage_key": "director-check", "label": "Giám đốc", "role": "kb.lead"},   # add
    {"stage_key": "lead-review", "label": "Cấp 2", "role": "kb.author"},       # role
    {"stage_key": "lead-review", "label": "Cấp 2", "role": "kb.lead",
     "sod_mode": "no_prev_actor"},                                             # sod
    {"stage_key": "author-review", "label": "Cấp 1", "role": "kb.author",
     "status": "archived"},                                                    # remove
])
def test_stage_post_that_changes_the_shape_is_409(admin, body):
    res = admin.post("/kb/approval/stages", json={"ord": 30, **body})
    assert res.status_code == 409 and _err(res) == "CHAIN_FIXED", res.text


def test_stage_patch_shape_is_409_but_a_label_reword_passes(admin):
    from services.runtime.migrations.kb_doc_faq_lifecycle_data import STAGE_LEAD

    own = admin.post("/kb/approval/stages", json={
        "stage_key": STAGE_LEAD, "label": "Trưởng bộ phận (FS)", "role": "kb.lead",
        "ord": 20})
    assert own.status_code == 200, own.text
    stage_id = own.json()["id"]
    # S12: ord (Cấp 2 ahead of Cấp 1), granularity and can_edit are shape too.
    for patch in ({"role": "kb.author"}, {"sod_mode": "no_prev_actor"},
                  {"status": "archived"}, {"ord": 5}, {"granularity": "per_document"},
                  {"can_edit": True}):
        res = admin.patch(f"/kb/approval/stages/{stage_id}", json=patch)
        assert res.status_code == 409 and _err(res) == "CHAIN_FIXED", (patch, res.text)
    assert admin.patch(f"/kb/approval/stages/{stage_id}",
                       json={"label": "Duyệt cấp 2"}).status_code == 200


def test_stage_repost_that_only_rewords_passes_and_reorder_is_409(admin):
    """Only the fields a request SENDS are compared: a re-post with a new label passes
    (no default ``ord`` / ``granularity`` is read as a change); sending another order —
    Cấp 2 before Cấp 1 — is 409 ``CHAIN_FIXED``."""
    from services.runtime.migrations.kb_doc_faq_lifecycle_data import STAGE_LEAD

    reword = admin.post("/kb/approval/stages", json={
        "stage_key": STAGE_LEAD, "label": "Trưởng bộ phận (đổi chữ)", "role": "kb.lead"})
    assert reword.status_code == 200, reword.text
    reorder = admin.post("/kb/approval/stages", json={
        "stage_key": STAGE_LEAD, "label": "Cấp 2", "role": "kb.lead", "ord": 1})
    assert reorder.status_code == 409 and _err(reorder) == "CHAIN_FIXED", reorder.text


def test_a_tenant_without_the_fixed_chain_keeps_the_configurable_one(admin):
    """D-16: the table and its code stay for a tenant with another chain shape."""
    _sql("UPDATE kb_approval_stage SET status = 'archived' WHERE tenant_id IS NULL")
    res = admin.post("/kb/approval/stages", json={
        "stage_key": "only-step", "label": "Một bước", "role": "kb.lead", "ord": 10})
    assert res.status_code == 200, res.text


def _audit_payloads(event: str) -> list[dict]:
    return [r["payload_json"] for r in _sql(
        "SELECT payload_json FROM audit_events WHERE event_type = %s ORDER BY id", (event,))]


def test_role_labels_are_per_department_and_audited_old_new(admin):
    from services.runtime.knowledge.kb_warnings import lifecycle_setting

    res = admin.put("/kb/admin/lifecycle-settings/role_label_lead",
                    json={"value": "Trưởng phòng Nhân sự", "department_slug": "hr"})
    assert res.status_code == 200, res.text
    audit = _audit_payloads("kb.lifecycle_setting.write")[-1]
    assert audit["value"] == "Trưởng phòng Nhân sự" and audit["previous_value"] is None
    again = admin.put("/kb/admin/lifecycle-settings/role_label_lead",
                      json={"value": "HR Lead 2", "department_slug": "hr"})
    assert again.json()["previous_value"] == "Trưởng phòng Nhân sự"
    with kb_connection() as conn:
        assert lifecycle_setting(conn, TENANT, "role_label_lead", department="hr") == "HR Lead 2"
        assert lifecycle_setting(conn, TENANT, "role_label_lead",
                                 department="finance") == "Trưởng bộ phận"
    for bad in ("", "x" * 61, 3):
        res = admin.put("/kb/admin/lifecycle-settings/role_label_author", json={"value": bad})
        assert res.status_code == 422, bad


@pytest.mark.parametrize("value,ok", [(2, True), (1, True), (30, True), (0, False),
                                      (31, False), ("2", False)])
def test_faq_review_sla_is_a_validated_setting(admin, value, ok):
    res = admin.put("/kb/admin/lifecycle-settings/faq_review_sla_business_days",
                    json={"value": value, "department_slug": "hr"})
    assert (res.status_code == 200) is ok, res.text


class _Handle:
    def __init__(self, owner):
        self.owner = owner

    async def update(self, updater):
        if self.owner.fail:
            raise RuntimeError("temporal down")
        self.owner.updates.append(updater(None).schedule)


class _Temporal:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail, self.updates = fail, []

    async def create_schedule(self, schedule_id, schedule):
        from temporalio.client import ScheduleAlreadyRunningError

        raise ScheduleAlreadyRunningError()

    def get_schedule_handle(self, schedule_id):
        assert schedule_id == "kb-lifecycle-daily"
        return _Handle(self)


def _patch_temporal(monkeypatch, fake) -> None:
    from services.api import app as app_module

    async def client():
        return fake

    monkeypatch.setattr(app_module, "_get_temporal_client", client)


def _shared(key: str):
    return _sql("SELECT value FROM kb_lifecycle_setting WHERE tenant_id IS NULL AND "
                "department_slug IS NULL AND key = %s", (key,))[0]["value"]


def test_changing_the_job_hour_rearms_the_schedule(admin, monkeypatch):
    fake = _Temporal()
    _patch_temporal(monkeypatch, fake)
    res = admin.put("/kb/admin/lifecycle-settings/daily_job_cron", json={"value": "30 6 * * *"})
    assert res.status_code == 200, res.text
    assert _shared("daily_job_cron") == "30 6 * * *"   # the deployment's ONE value
    assert fake.updates and fake.updates[-1].spec.cron_expressions == ["30 6 * * *"]


def test_a_schedule_failure_keeps_the_old_hour(admin, monkeypatch):
    before = _shared("daily_job_cron")
    _patch_temporal(monkeypatch, _Temporal(fail=True))
    res = admin.put("/kb/admin/lifecycle-settings/daily_job_cron", json={"value": "45 7 * * *"})
    assert res.status_code == 503 and _err(res) == "SCHEDULE_UPDATE_FAILED", res.text
    assert _shared("daily_job_cron") == before


# ── R-34: historical FAQ doors are closed under a chain ─────────────────────


def _chain_faq() -> int:
    from services.tests.test_kb_doc_lifecycle import faq, ingest

    return faq(ingest(), "published")


@pytest.mark.parametrize("door,code", [("retract", "RETRACT_DISABLED"),
                                       ("restore", "RESTORE_DISABLED"),
                                       ("acknowledge", "ACKNOWLEDGE_DISABLED"),
                                       ("request-changes", "SEND_BACK_DISABLED")])
def test_historical_doors_answer_409_under_a_chain(door, code):
    from services.tests._kb_identity import grant
    from services.tests.test_kb_doc_lifecycle import category_id

    category_id()
    grant("hr.lead9", "hr", "kb.lead")
    faq_id = _chain_faq()
    version = _sql("SELECT row_version FROM kb_faq WHERE id = %s", (faq_id,))[0]
    client = _client("hr.lead9", "kb.lead")
    body = {"row_version": int(version["row_version"]), "note": "x", "reason": "x"}
    res = client.post(f"/kb/faq/{faq_id}/{door}", json=body)
    assert res.status_code == 409 and _err(res) == code, res.text


def test_allowed_actions_under_a_chain_never_offer_the_historical_doors():
    from services.runtime.knowledge.faq_actions import allowed_actions

    class _Stage:
        role = "kb.lead"

    row = {"status": "retracted", "published_at": "2026-01-01", "needs_review": True}
    acts = allowed_actions(row, [_Stage()], ("kb.lead",), is_editor=True)
    assert not {"restore", "acknowledge", "retract", "request_changes"} & set(acts)


# ── R-36: huy_boi on the wire ────────────────────────────────────────────────


@pytest.mark.parametrize("by,stage,expected", [
    (1, 1, ("AUTHOR", "CAP_1")), (2, 1, ("LEAD", "CAP_1")), (2, 2, ("LEAD", "CAP_2")),
    (None, None, (None, None))])
def test_cancel_codes_map_levels_once(by, stage, expected):
    from services.runtime.knowledge.faq_actions import cancel_codes

    out = cancel_codes({"cancel_by_level": by, "cancel_stage": stage})
    assert (out["cancel_by"], out["cancel_level"]) == expected


# ── R-35: source sync is off ─────────────────────────────────────────────────


@pytest.mark.parametrize("method,path,body", [
    ("post", "/kb/sources", {"name": "s", "config": {}}),
    ("patch", "/kb/sources/1", {"name": "s"}),
    ("put", "/kb/sources/1/credential", {"auth_kind": "bearer", "secret": "x"}),
    ("post", "/kb/sources/1/sync", None),
])
def test_every_source_write_is_409(admin, method, path, body):
    res = getattr(admin, method)(path, **({"json": body} if body is not None else {}))
    assert res.status_code == 409 and _err(res) == "SOURCE_SYNC_DISABLED", res.text


def test_nothing_but_the_refused_route_starts_a_sync():
    """No schedule / trigger starts ``KbSyncSourceWorkflow`` (R-35): the only starter is
    ``routes_kb_sources.sync_now``, which refuses first."""
    import pathlib
    import re

    starts = re.compile(r"(start_workflow|ScheduleActionStartWorkflow)\(\s*KB_SYNC_WORKFLOW")
    root = pathlib.Path(__file__).resolve().parents[1]
    starters = sorted(p.name for p in root.rglob("*.py") if "tests" not in p.parts
                      and starts.search(p.read_text(encoding="utf-8")))
    assert starters == ["routes_kb_sources.py"]
