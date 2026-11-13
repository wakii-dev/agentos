"""Factory GOV2 — retention of workflow uploads and run outputs (one daily sweep with OCR).

* per tenant + retention category of the workflow's declared classes
  (``workflow.artifacts.retention_days.<category>``, audited admin setting, same panel as
  the OCR images);
* run outputs (``runs/<run>/``, ``tenants/<t>/runs/<run>/``) take their run's category;
  uploads the strictest category of the runs that used them, ``unclassified`` otherwise;
* nothing of a run with a PENDING approval is deleted until it closes (OCR images too);
* an unknown run's outputs are kept and counted (never guessed);
* the daily job (``job:workflow-ocr-expiry``) runs OCR + artifacts once a day.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from services.runtime import artifact_retention as ar
from services.runtime.workforce_seed import seed_worker_pack
from services.tests._dwf_lib_support import (  # noqa: F401 — store is a fixture
    TENANT, fetch, install_library, store, worker_pack_v2,
)
from services.tests.test_s2b_ocr_retention import NOW, _audits, _Store

WF = "wf_dwf_lib_main"
URL = "/admin/workflow-ocr-settings"


def _seed(store, classes):
    install_library(store)
    pack = worker_pack_v2(second=False)
    pack["workflows"][0]["data_classes"] = classes
    seed_worker_pack(store, pack, tenant_id=TENANT)


def _run(store, inputs=None) -> str:
    return store.create_run(WF, "", {"chain": TENANT, **(inputs or {})}, "/tmp/ws")


def _classes(store, classes):
    with store._conn() as conn:
        store._exec(conn, "UPDATE workflows SET data_classes = %s WHERE id = %s",
                    (store._json(classes), WF))


def test_run_outputs_expire_by_their_workflows_category(store):
    _seed(store, ["health_data"])                       # sensitive ⇒ 30 days by default
    run = _run(store)
    s3 = _Store()
    s3.add(f"runs/{run}/s1/report.xlsx", 40)            # > 30 ⇒ deleted
    s3.add(f"runs/{run}/steps/s2/documents/a.md", 10)   # kept
    s3.add(f"tenants/{TENANT}/runs/{run}/browser/x.png", 31)  # > 30 ⇒ deleted
    result = ar.expire_artifacts(store, now=NOW, client=s3, bucket="b")
    assert sorted(s3.deleted) == sorted([f"runs/{run}/s1/report.xlsx",
                                         f"tenants/{TENANT}/runs/{run}/browser/x.png"])
    assert result["deleted"] == {TENANT: 2}
    assert result["by_area"][TENANT] == {"run_outputs": {"sensitive": 2}}
    rows = _audits(store, ar.AUDIT_EVENT)
    assert rows[0]["tenant_id"] == TENANT
    assert rows[0]["payload"] == {"action": "expire",
                                  "deleted": {"run_outputs": {"sensitive": 2}}}


def test_a_business_workflow_keeps_its_outputs_longer(store):
    _seed(store, ["fund_report"])                       # business ⇒ 365 days
    run = _run(store)
    s3 = _Store()
    s3.add(f"runs/{run}/s1/report.xlsx", 40)
    assert ar.expire_artifacts(store, now=NOW, client=s3, bucket="b")["deleted"] == {}
    _classes(store, ["customer_personal_data"])         # personal ⇒ 90
    s3.add(f"runs/{run}/s1/old.xlsx", 100)
    ar.expire_artifacts(store, now=NOW, client=s3, bucket="b")
    assert s3.deleted == [f"runs/{run}/s1/old.xlsx"]


def test_outputs_of_a_run_with_an_open_approval_are_kept_until_it_closes(store):
    _seed(store, ["payroll"])
    run = _run(store)
    approval = store.create_approval(run, "s5_approval", "hr.lead", {"summary": "x"})
    s3 = _Store()
    s3.add(f"runs/{run}/s1/report.xlsx", 400)
    s3.add(f"tenants/{TENANT}/workflow-ocr/{run}/h/page-0001.jpg", 400)
    result = ar.expire_all(store, now=NOW, client=s3, bucket="b")
    assert s3.deleted == [] and result["artifacts"]["kept_for_approval"] == 1
    store.decide_approval(approval, "approved", "hr.lead")
    ar.expire_all(store, now=NOW, client=s3, bucket="b")
    assert sorted(s3.deleted) == sorted([f"runs/{run}/s1/report.xlsx",
                                         f"tenants/{TENANT}/workflow-ocr/{run}/h/page-0001.jpg"])


def test_uploads_take_the_strictest_category_of_the_runs_that_used_them(store):
    _seed(store, ["health_data"])
    used = f"tenants/{TENANT}/uploads/up_used/leave.pdf"
    _run(store, {"file": used})
    s3 = _Store()
    s3.add(used, 40)                                                  # sensitive 30 ⇒ deleted
    s3.add(f"tenants/{TENANT}/uploads/up_unused/a.csv", 40)           # unclassified 365 ⇒ kept
    s3.add(f"tenants/{TENANT}/uploads/up_unused/b.csv", 400)          # ⇒ deleted
    result = ar.expire_artifacts(store, now=NOW, client=s3, bucket="b")
    assert sorted(s3.deleted) == sorted([used, f"tenants/{TENANT}/uploads/up_unused/b.csv"])
    assert result["by_area"][TENANT]["uploads"] == {"sensitive": 1, "unclassified": 1}


def test_an_upload_used_by_a_run_awaiting_approval_is_kept(store):
    _seed(store, ["health_data"])
    used = f"tenants/{TENANT}/uploads/up_held/leave.pdf"
    run = _run(store, {"file": used})
    store.create_approval(run, "s5_approval", "hr.lead", {})
    s3 = _Store()
    s3.add(used, 400)
    ar.expire_artifacts(store, now=NOW, client=s3, bucket="b")
    assert s3.deleted == []


def test_outputs_of_an_unknown_run_are_kept_and_counted(store):
    s3 = _Store()
    s3.add("runs/run_gone/s1/report.xlsx", 4000)
    result = ar.expire_artifacts(store, now=NOW, client=s3, bucket="b")
    assert s3.deleted == [] and result["orphans"] == 1


def test_a_tenant_override_shortens_the_retention(store):
    from services.runtime.sot_cache import invalidate

    _seed(store, ["fund_report"])
    run = _run(store)
    ar.set_setting(store, TENANT, f"{ar.KEY_PREFIX}business", 7)
    invalidate("tenant_config")
    s3 = _Store()
    s3.add(f"runs/{run}/s1/report.xlsx", 8)
    ar.expire_artifacts(store, now=NOW, client=s3, bucket="b")
    assert s3.deleted == [f"runs/{run}/s1/report.xlsx"]


def test_the_daily_job_sweeps_ocr_and_artifacts_once(store):
    from services.runtime.migrations.trigger_cursor import apply_postgres
    from services.runtime.triggers import daily_jobs

    with store._conn() as conn:
        apply_postgres(conn)
    _seed(store, ["health_data"])
    run = _run(store)
    s3 = _Store()
    now_old = datetime.now(timezone.utc) - timedelta(days=400)
    s3.objects[f"runs/{run}/s1/report.xlsx"] = now_old
    s3.objects[f"tenants/{TENANT}/workflow-ocr/r9/h/page-0001.jpg"] = now_old
    first = daily_jobs.run_ocr_expiry_for_day(store, "2026-10-26", client=s3)
    assert first["deleted"] == {TENANT: 1} and first["artifacts"]["deleted"] == {TENANT: 1}
    assert daily_jobs.run_ocr_expiry_for_day(store, "2026-10-26", client=s3)["skipped"] \
        == "already_ran"


def test_the_seed_comes_from_config(monkeypatch):
    monkeypatch.setenv("AGENTOS_ARTIFACT_RETENTION_DAYS_PERSONAL", "45")
    assert ar.CATEGORY_SETTINGS["personal"].seed_resolver() == 45
    monkeypatch.setenv("AGENTOS_ARTIFACT_RETENTION_DAYS_PERSONAL", "junk")
    assert ar.CATEGORY_SETTINGS["personal"].seed_resolver() == 90


# ── admin settings (API + audit; panel in ui-v2 vitest) ──────────────────────


@pytest.fixture
def client():
    from services.api.app import app
    from services.runtime.sot_cache import invalidate

    invalidate("tenant_config")
    yield TestClient(app, raise_server_exceptions=False)
    invalidate("tenant_config")


def _hdr(user: str = "admin.platform") -> dict:
    from services.api.auth import make_dev_token

    return {"Authorization": f"Bearer {make_dev_token(user)}"}


def test_the_category_settings_round_trip_with_audit(client):
    from services.api.app import get_store
    from services.runtime.sot_cache import invalidate

    rows = client.get(URL, params={"tenant_id": "fptshop"}, headers=_hdr()).json()["settings"]
    assert [(r["key"], r["value"], r["maximum"]) for r in rows] == [
        ("workflow.ocr.retention_days", 30, 365),
        ("workflow.artifacts.retention_days.sensitive", 30, 3650),
        ("workflow.artifacts.retention_days.personal", 90, 3650),
        ("workflow.artifacts.retention_days.business", 365, 3650),
        ("workflow.artifacts.retention_days.unclassified", 365, 3650)]
    key = "workflow.artifacts.retention_days.personal"
    resp = client.put(URL, json={"tenant_id": "fptshop", "key": key, "value": 60},
                      headers=_hdr())
    assert resp.status_code == 200, resp.text
    invalidate("tenant_config")
    assert ar.retention_days(get_store(), "fptshop", "personal") == 60
    audit = _audits(get_store(), "admin.workflow_ocr_setting.set")[0]["payload"]
    assert (audit["key"], audit["before"], audit["after"]) == (key, 90, 60)
    for bad in (0, 3651, "60", True):
        assert client.put(URL, json={"tenant_id": "fptshop", "key": key, "value": bad},
                          headers=_hdr()).status_code == 422
    assert client.put(URL, json={"tenant_id": "fptshop", "key": key, "value": 10},
                      headers=_hdr("finance.approver")).status_code == 403
