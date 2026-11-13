"""teach-recorded-workflow-e2e S2-L B-2: schedule preview ``count``/``firings`` + activation timezone.

* ONE preview computation (``services/api/_schedule_preview.py``) behind
  ``POST /workflows/{wf_id}/schedule/preview-dates`` (owned workflow) and the
  workflow-less ``POST /v2/setup/schedule/preview-dates`` (teach activation panel).
  ``count`` (1..5) lists the next firings, each resolved against ITS OWN instant.
* ``ActivateBody.timezone``: a non-empty value must be an IANA zone (422
  ``VALIDATION_ERROR`` naming ``timezone``) and, when given, WINS over the tenant zone
  for ``next_run``, ``workflow_schedules.timezone`` and the Temporal ScheduleSpec.
"""
from __future__ import annotations

import importlib
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from services.tests._teams_flow_helpers import _refine_scaffolds
from services.tests._teams_route_fixtures import (  # noqa: F401 — pytest fixtures by import
    _env_setup,
    _upload_requirement,
    auth_headers,
    client,
)
from services.tests._workflow_owner_support import activate_owner

_WF = "test.s2l.preview.v1"
_D1 = {"report_date": {"relative": "D-1"}, "literal": "x"}


@pytest.fixture
def api(pg_store):
    """Logged-in client (admin.platform → tenant long_chau) + one owned workflow."""
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("AGENTOS_DB_URL", pg_store.dsn)
        mp.setenv("AGENTOS_DEV_AUTH", "1")
        import services.api.app as app_mod
        importlib.reload(app_mod)
        app_mod._store = pg_store
        c = TestClient(app_mod.app)
        resp = c.post("/auth/login", json={"username": "admin.platform", "password": "demo"})
        c.headers["Authorization"] = f"Bearer {resp.json().get('access_token', '')}"
        with pg_store._conn() as conn:
            pg_store._exec(
                conn,
                "INSERT INTO workflows (id, name, version, status, created_by, tenant_id) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                (_WF, "Preview", "1.0.0", "published", "seed", "long_chau"))
        yield c


def _day_before(iso_instant: str) -> str:
    return (date.fromisoformat(iso_instant[:10]) - timedelta(days=1)).isoformat()


# ── preview: count + firings ────────────────────────────────────────────────

def test_preview_lists_count_firings_each_resolved_at_its_own_instant(api):
    r = api.post(f"/workflows/{_WF}/schedule/preview-dates", json={
        "default_inputs": _D1, "cron_expression": "0 7 * * *",
        "timezone": "Asia/Ho_Chi_Minh", "count": 3})
    assert r.status_code == 200, r.text
    data = r.json()
    firings = data["firings"]
    assert len(firings) == 3
    days = [f["at"][:10] for f in firings]
    assert len(set(days)) == 3 and days == sorted(days)
    for f in firings:
        assert f["at"].endswith("+07:00") and "T07:00:00" in f["at"]
        # only relative keys are surfaced, each the firing day's D-1
        assert f["resolved"] == {"report_date": _day_before(f["at"])}
    # back-compat: resolved/next_fire are the FIRST firing
    assert data["next_fire"] == firings[0]["at"]
    assert data["resolved"] == firings[0]["resolved"]
    assert data["timezone"] == "Asia/Ho_Chi_Minh"


def test_preview_default_count_is_one_and_no_cron_is_one_firing_at_now(api):
    r = api.post(f"/workflows/{_WF}/schedule/preview-dates",
                 json={"default_inputs": _D1, "cron_expression": "0 7 * * *"})
    assert r.status_code == 200, r.text
    assert len(r.json()["firings"]) == 1
    r = api.post(f"/workflows/{_WF}/schedule/preview-dates",
                 json={"default_inputs": _D1, "count": 4})
    assert r.status_code == 200, r.text
    assert len(r.json()["firings"]) == 1


@pytest.mark.parametrize("count", [0, 6])
def test_preview_count_out_of_range_is_422(api, count):
    r = api.post("/v2/setup/schedule/preview-dates",
                 json={"cron_expression": "0 7 * * *", "count": count})
    assert r.status_code == 422, r.text


def test_preview_keeps_owner_check(api):
    r = api.post("/workflows/no.such.workflow/schedule/preview-dates", json={"count": 2})
    assert r.status_code == 404, r.text


# ── workflow-less facade ────────────────────────────────────────────────────

def test_setup_preview_needs_no_workflow_and_matches_per_workflow_shape(api):
    body = {"default_inputs": _D1, "cron_expression": "30 8 * * 1-5",
            "timezone": "Asia/Ho_Chi_Minh", "count": 5}
    facade = api.post("/v2/setup/schedule/preview-dates", json=body)
    per_wf = api.post(f"/workflows/{_WF}/schedule/preview-dates", json=body)
    assert facade.status_code == 200 and per_wf.status_code == 200, facade.text
    assert facade.json() == per_wf.json()
    assert len(facade.json()["firings"]) == 5
    for f in facade.json()["firings"]:
        assert date.fromisoformat(f["at"][:10]).weekday() < 5


@pytest.mark.parametrize("body,code", [
    ({"timezone": "Not/AZone"}, "INVALID_TIMEZONE"),
    ({"cron_expression": "every day"}, "INVALID_SCHEDULE"),
    ({"default_inputs": {"d": {"relative": "bogus"}}}, "INVALID_DATE_RANGE"),
])
def test_setup_preview_fails_loud(api, body, code):
    r = api.post("/v2/setup/schedule/preview-dates", json=body)
    assert r.status_code == 422, r.text
    assert r.json()["code"] == code


def test_setup_preview_requires_auth(api):
    api.headers.pop("Authorization")
    r = api.post("/v2/setup/schedule/preview-dates", json={})
    assert r.status_code == 401, r.text


# ── activation timezone ─────────────────────────────────────────────────────

def _activate_session(client, auth_headers, **extra):
    upload = _upload_requirement(client, auth_headers)
    sid = upload["data"]["session_id"]
    client.post(f"/teach/{sid}/propose", headers=auth_headers)
    _refine_scaffolds(sid)
    body = {"schedule": "0 9 * * 1-5", "workflow_name": "TZ Workflow",
            "worker_id": activate_owner(), **extra}
    return sid, client.post(f"/teach/{sid}/activate", json=body, headers=auth_headers)


@pytest.mark.parametrize("bad", ["Not/AZone", "America", "../etc"])
def test_activate_rejects_a_non_iana_timezone(client, auth_headers, bad):
    sid, resp = _activate_session(client, auth_headers, timezone=bad)
    assert resp.status_code == 422, resp.text
    body = resp.json()
    assert body["code"] == "VALIDATION_ERROR"
    assert [e["location"]["field"] for e in body["errors"]] == ["timezone"]
    detail = client.get(f"/teach/{sid}", headers=auth_headers).json()["data"]
    assert detail["status"] == "draft" and detail["activation"] is None


def test_activate_explicit_timezone_drives_schedule_row_and_next_run(client, auth_headers):
    _sid, resp = _activate_session(client, auth_headers, timezone="Europe/London")
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["next_run"].endswith(("+00:00", "+01:00")), data["next_run"]
    from services.api.app import get_store
    store = get_store()
    with store._conn() as conn:
        row = store._fetchone(
            conn, "SELECT timezone FROM workflow_schedules WHERE workflow_id = ?",
            (data["workflow_id"],))
    assert row["timezone"] == "Europe/London"


def test_activate_without_timezone_keeps_tenant_zone(client, auth_headers):
    _sid, resp = _activate_session(client, auth_headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["next_run"].endswith("+07:00")


def test_activate_flow_explicit_zone_wins_over_tenant_zone(monkeypatch):
    """Unit seam: next_run, the schedule row AND the Temporal registration all use
    the explicit ``schedule_timezone`` even when the tenant zone differs."""
    from services.runtime.ai import activate_flow
    from services.tests.test_activate_flow import (
        _RecordingStore, _default_session_specs, _valid_graph,
    )

    class _SessStore:
        def get(self, sid):
            return {"analysis": {}, "skill_specs": _default_session_specs()}

    monkeypatch.setattr("services.api.teams_session_store.get_teams_session_store",
                        lambda: _SessStore())
    monkeypatch.setattr("services.api.config.tenant_timezone", lambda tenant_id=None: "Asia/Tokyo")
    seen: dict = {}

    def _spy(workflow_id, cron, **kwargs):
        seen.update(kwargs)
        return None  # dev: no Temporal (graceful); prod would fail loud

    monkeypatch.setattr(activate_flow, "_create_temporal_schedule", _spy)
    store = _RecordingStore()
    r = activate_flow.activate_workflow(
        "s1", _valid_graph(), "daily at 9:00", ["dept"], [], "user1",
        tenant_id="t1", store=store, schedule_timezone="America/New_York")
    assert r["ok"] is True, r
    assert r["data"]["next_run"].endswith(("-04:00", "-05:00")), r["data"]["next_run"]
    sched = [c for c in store.calls if "INTO workflow_schedules" in c[0]]
    assert sched[0][1][3] == "America/New_York"
    # the schedule row carries its tenant (review PB debt): explicit → workflow's → head
    # office (TD-1207 inherited_tenant_params = (explicit, parent_id, head office))
    assert sched[0][1][-3:-1] == ("t1", sched[0][1][1])
    assert seen["time_zone_name"] == "America/New_York"
