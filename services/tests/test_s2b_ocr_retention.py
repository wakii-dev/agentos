"""Factory S2b (P2) — workflow OCR page images: tenant workflow area, retention, daily expiry.

* the KB OCR path writes a workflow attachment's page images under
  ``tenants/<t>/workflow-ocr/<run_id>/<hash>/`` (never ``kb/…``) — ``workflow_ocr.page_key``;
* ``workflow.ocr.retention_days`` (per tenant, default 30, 1–365) is an audited admin
  setting (``/admin/workflow-ocr-settings``, panel "Ảnh OCR chứng từ");
* the daily job (``triggers.daily_jobs`` ``job:workflow-ocr-expiry``) deletes images older
  than the tenant's retention, at most once a day; OCR + expiry are audited ``workflow.ocr``.
The object store is an in-memory double with ``LastModified`` (no MinIO; kind covers it).
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from services.infra.object_key_scope import ObjectKeyScopeError
from services.runtime import workflow_ocr

NOW = datetime(2026, 10, 25, 3, 0, tzinfo=timezone.utc)
URL = "/admin/workflow-ocr-settings"
ADMIN, NON_ADMIN = "admin.platform", "finance.approver"


class _Store:
    """S3 double: put / list_objects_v2 (prefix, delimiter, paging) / delete_object."""

    def __init__(self, page_size: int = 2):
        self.objects: dict[str, datetime] = {}
        self.deleted: list[str] = []
        self.page_size = page_size

    def add(self, key: str, age_days: float) -> None:
        self.objects[key] = NOW - timedelta(days=age_days)

    def list_objects_v2(self, *, Bucket, Prefix, Delimiter=None, ContinuationToken=None):
        keys = sorted(k for k in self.objects if k.startswith(Prefix))
        if Delimiter:
            prefixes = sorted({Prefix + k[len(Prefix):].split(Delimiter, 1)[0] + Delimiter
                               for k in keys if Delimiter in k[len(Prefix):]})
            return {"CommonPrefixes": [{"Prefix": p} for p in prefixes], "IsTruncated": False}
        start = int(ContinuationToken or 0)
        chunk = keys[start:start + self.page_size]
        more = start + self.page_size < len(keys)
        return {"Contents": [{"Key": k, "LastModified": self.objects[k]} for k in chunk],
                "IsTruncated": more, "NextContinuationToken": str(start + self.page_size)}

    def delete_object(self, *, Bucket, Key):
        self.deleted.append(Key)
        self.objects.pop(Key)


def test_the_page_key_is_the_tenants_workflow_area_never_kb():
    key = workflow_ocr.page_key("long_chau", "run-1", "abc123", 2)
    assert key == "tenants/long_chau/workflow-ocr/run-1/abc123/page-0002.jpg"
    for tenant, run in (("", "run-1"), ("a/b", "run-1"), ("long_chau", "..")):
        with pytest.raises(ObjectKeyScopeError):
            workflow_ocr.page_key(tenant, run, "abc123", 1)


def _audits(store, event: str) -> list[dict]:
    rows = store.list_audit(page_size=200)[0]
    out = []
    for r in rows:
        if r.get("event_type") == event:
            p = r.get("payload") or r.get("payload_json")
            out.append({**r, "payload": json.loads(p) if isinstance(p, str) else p})
    return out


def test_the_daily_expiry_deletes_only_expired_images_per_tenant_retention(pg_store):
    from services.runtime.sot_cache import invalidate

    workflow_ocr.set_setting(pg_store, "long_chau", workflow_ocr.KEY_RETENTION_DAYS, 7)
    invalidate("tenant_config")
    s3 = _Store()
    old_fs = "tenants/fptshop/workflow-ocr/r1/h/page-0001.jpg"
    s3.add(old_fs, 40)                                                   # > 30 ⇒ deleted
    s3.add("tenants/fptshop/workflow-ocr/r2/h/page-0001.jpg", 10)        # kept (30 days)
    s3.add("tenants/long_chau/workflow-ocr/r3/h/page-0001.jpg", 10)      # > 7 ⇒ deleted
    s3.add("tenants/long_chau/workflow-ocr/r3/h/page-0002.jpg", 8)       # > 7 ⇒ deleted
    s3.add("tenants/long_chau/workflow-ocr/r4/h/page-0001.jpg", 3)       # kept
    s3.add("tenants/fptshop/uploads/u1/file.xlsx", 400)                  # other area: kept
    s3.add("kb/fptshop/hash/ocr/page-0001.jpg", 400)                     # KB: not ours
    result = workflow_ocr.expire_page_images(pg_store, now=NOW, client=s3, bucket="b")
    assert result == {"deleted": {"fptshop": 1, "long_chau": 2}, "tenants_checked": 2}
    assert sorted(s3.deleted) == sorted([old_fs,
                                         "tenants/long_chau/workflow-ocr/r3/h/page-0001.jpg",
                                         "tenants/long_chau/workflow-ocr/r3/h/page-0002.jpg"])
    rows = {a["tenant_id"]: a["payload"] for a in _audits(pg_store, "workflow.ocr")}
    assert rows["long_chau"] == {"action": "expire", "deleted": 2, "retention_days": 7}
    assert rows["fptshop"] == {"action": "expire", "deleted": 1, "retention_days": 30}


def test_the_daily_job_runs_at_most_once_a_day(pg_store):
    from services.runtime.migrations.trigger_cursor import apply_postgres
    from services.runtime.triggers import daily_jobs, workflows

    with pg_store._conn() as conn:
        apply_postgres(conn)
    s3 = _Store()
    s3.add("tenants/fptshop/workflow-ocr/r1/h/page-0001.jpg", 400)
    first = daily_jobs.run_ocr_expiry_for_day(pg_store, "2026-10-25", client=s3)
    again = daily_jobs.run_ocr_expiry_for_day(pg_store, "2026-10-25", client=s3)
    assert first["deleted"] == {"fptshop": 1} and again == {"day": "2026-10-25",
                                                            "skipped": "already_ran"}
    act = daily_jobs.run_workflow_ocr_expiry_daily.__temporal_activity_definition.name
    assert act == workflows.OCR_EXPIRY_ACTIVITY == daily_jobs.OCR_EXPIRY_ACTIVITY
    assert workflows.WorkflowOcrExpiryWorkflow in workflows.TRIGGER_WORKFLOWS
    assert daily_jobs.run_workflow_ocr_expiry_daily in daily_jobs.DAILY_JOB_ACTIVITIES
    schedule = daily_jobs.build_ocr_expiry_schedule()
    assert schedule.spec.time_zone_name == "Asia/Ho_Chi_Minh"


def test_an_ocr_is_audited_as_workflow_ocr_without_text():
    calls = []

    class _Audit:
        def audit(self, **kw):
            calls.append(kw)

    workflow_ocr.audit_ocr(_Audit(), tenant_id="long_chau", run_id="r1", pages=2)
    assert calls == [{"event_type": "workflow.ocr", "tenant_id": "long_chau", "run_id": "r1",
                      "payload": {"action": "ocr", "pages": 2}}]


# ── the admin setting (API + audit; the panel is tested in ui-v2 vitest) ─────


@pytest.fixture
def client():
    from services.api.app import app
    from services.runtime.sot_cache import invalidate

    invalidate("tenant_config")
    yield TestClient(app, raise_server_exceptions=False)
    invalidate("tenant_config")


def _hdr(user: str = ADMIN) -> dict:
    from services.api.auth import make_dev_token

    return {"Authorization": f"Bearer {make_dev_token(user)}"}


def _put(client, value, user: str = ADMIN, key: str = workflow_ocr.KEY_RETENTION_DAYS):
    return client.put(URL, json={"tenant_id": "fptshop", "key": key, "value": value},
                      headers=_hdr(user))


def test_the_retention_setting_round_trips_with_audit(client):
    from services.api.app import get_store
    from services.runtime.sot_cache import invalidate

    rows = client.get(URL, params={"tenant_id": "fptshop"}, headers=_hdr()).json()["settings"]
    # GOV2: the panel also lists the artifact retention categories after the OCR row
    assert [(r["key"], r["value"], r["source"], r["minimum"], r["maximum"])
            for r in rows[:1]] == [(workflow_ocr.KEY_RETENTION_DAYS, 30, "default", 1, 365)]
    n0 = len(_audits(get_store(), "admin.workflow_ocr_setting.set"))
    resp = _put(client, 14)
    assert resp.status_code == 200, resp.text
    assert resp.json()["settings"][0]["value"] == 14
    invalidate("tenant_config")
    assert workflow_ocr.retention_days(get_store(), "fptshop") == 14  # the job's reader
    audits = _audits(get_store(), "admin.workflow_ocr_setting.set")
    assert len(audits) == n0 + 1
    assert {k: audits[0]["payload"][k] for k in ("key", "before", "after", "after_source")} == {
        "key": workflow_ocr.KEY_RETENTION_DAYS, "before": 30, "after": 14, "after_source": "db"}
    assert _put(client, None).status_code == 200
    invalidate("tenant_config")
    assert workflow_ocr.retention_days(get_store(), "fptshop") == 30


@pytest.mark.parametrize("value", [0, 366, "30", True, 1.5])
def test_a_bad_retention_is_refused_and_nothing_is_written(client, value):
    from services.api.app import get_store

    assert _put(client, value).status_code == 422
    assert workflow_ocr.list_settings(get_store(), "fptshop")[0]["source"] == "default"


def test_the_setting_is_admin_only_and_keyed(client):
    assert client.get(URL, params={"tenant_id": "fptshop"},
                      headers=_hdr(NON_ADMIN)).status_code == 403
    assert _put(client, 10, user=NON_ADMIN).status_code == 403
    assert _put(client, 10, key="workflow.ocr.unknown").status_code == 400
