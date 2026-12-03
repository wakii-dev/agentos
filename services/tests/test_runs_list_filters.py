"""``GET /runs`` + ``GET /v2/runs`` optional filters (spec ui-ux-polish-wave-1
R-B1, R-B2, R-B3, R-B7) through the real app on a real cloned PostgreSQL DB.

Dev-auth seed users: ``finance.lead`` (A) and ``finance.approver`` (B) are non-admin in
tenant ``fptshop``; ``admin.platform`` is admin.
"""
from __future__ import annotations

import importlib

import pytest
from fastapi.testclient import TestClient
from pytest import MonkeyPatch

A, B, ADMIN = "finance.lead", "finance.approver", "admin.platform"
TENANT = "fptshop"


@pytest.fixture
def app_client(pg_store):
    with MonkeyPatch.context() as mp:
        mp.setenv("AGENTOS_DB_URL", pg_store.dsn)
        mp.setenv("AGENTOS_DEV_AUTH", "1")
        mp.delenv("AGENTOS_TEMPORAL_HOST", raising=False)
        mp.delenv("AGENTOS_REQUIRE_TEMPORAL", raising=False)
        import services.api.app as app_mod
        importlib.reload(app_mod)
        app_mod._store = pg_store
        try:
            yield TestClient(app_mod.app, raise_server_exceptions=False), pg_store
        finally:
            importlib.reload(app_mod)


def _auth(client: TestClient, username: str) -> dict:
    r = client.post("/auth/login", json={"username": username, "password": "demo"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _wf(store, wf_id: str, name: str = "WF", owner: str | None = None) -> None:
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name, owner_sub) VALUES (%s, %s, %s) "
                       "ON CONFLICT (id) DO NOTHING", (wf_id, name, owner or ""))


def _run(store, tmp_path, wf_id: str, initiator: str | None, days_old: int = 0) -> str:
    rid = store.create_run(wf_id, "1.0", {"chain": TENANT}, str(tmp_path),
                           initiator=initiator)
    if days_old:
        with store._conn() as c:
            store._exec(c, "UPDATE runs SET started_at = NOW() - make_interval(days => %s) "
                           "WHERE run_id=%s", (days_old, rid))
    return rid


def _ids(resp) -> set[str]:
    assert resp.status_code == 200, resp.text
    return {r["run_id"] for r in resp.json()["items"]}


@pytest.mark.parametrize("prefix", ["/runs", "/v2/runs"])
def test_since_filters_total_and_items_before_paging(app_client, tmp_path, prefix):
    """25 runs, 1 within 7 days -> total==1 and exactly 1 item (no 20-row page)."""
    client, store = app_client
    _wf(store, "wf.x")
    fresh = _run(store, tmp_path, "wf.x", A)
    for _ in range(24):
        _run(store, tmp_path, "wf.x", A, days_old=30)
    h = _auth(client, A)
    plain = client.get(prefix, headers=h)
    assert plain.status_code == 200 and plain.json()["total"] == 25     # unchanged
    assert len(plain.json()["items"]) == 20
    r = client.get(prefix, params={"since": "2000-01-01T00:00:00Z"}, headers=h)
    assert r.json()["total"] == 25
    import datetime as dt
    cut = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=7)).isoformat()
    r = client.get(prefix, params={"since": cut}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["total"] == 1 and len(r.json()["items"]) == 1
    assert _ids(r) == {fresh}


def test_status_workflow_and_q_filters(app_client, tmp_path):
    client, store = app_client
    _wf(store, "wf.a", "Alpha")
    _wf(store, "wf.b", "Beta")
    ok = _run(store, tmp_path, "wf.a", A)
    bad = _run(store, tmp_path, "wf.b", A)
    store.set_run_status(ok, "succeeded")
    store.set_run_status(bad, "failed", error="x")
    h = _auth(client, A)
    assert _ids(client.get("/runs", params={"status": ["failed", "succeeded"]},
                           headers=h)) == {ok, bad}
    assert _ids(client.get("/runs", params={"status": "failed"}, headers=h)) == {bad}
    assert _ids(client.get("/runs", params={"workflow_id": "wf.a"}, headers=h)) == {ok}
    assert _ids(client.get("/runs", params={"q": "beta"}, headers=h)) == {bad}


def test_q_percent_is_literal(app_client, tmp_path):
    client, store = app_client
    _wf(store, "wf.pct", "Giáº£m 50% phÃ­")
    _wf(store, "wf.big", "Giáº£m 500 phÃ­")
    pct = _run(store, tmp_path, "wf.pct", A)
    _run(store, tmp_path, "wf.big", A)
    h = _auth(client, A)
    assert _ids(client.get("/runs", params={"q": "50%"}, headers=h)) == {pct}


def test_user_never_sees_other_users_runs_for_any_filter(app_client, tmp_path):
    """R-B2: A (non-admin) with q=B's name, mine=False still sees none of B's runs;
    admin mine=False sees both; admin mine=True only the admin's own."""
    client, store = app_client
    _wf(store, "wf.x")
    mine_a = _run(store, tmp_path, "wf.x", A)
    mine_b = _run(store, tmp_path, "wf.x", B)
    mine_admin = _run(store, tmp_path, "wf.x", ADMIN)
    ha, hadm = _auth(client, A), _auth(client, ADMIN)
    for prefix in ("/runs", "/v2/runs"):
        assert _ids(client.get(prefix, params={"q": B}, headers=ha)) == set()
        assert _ids(client.get(prefix, params={"q": B, "mine": "false"}, headers=ha)) == set()
        assert _ids(client.get(prefix, params={"q": "finance"}, headers=ha)) == {mine_a}
        assert _ids(client.get(prefix, params={"workflow_id": "wf.x"}, headers=ha)) == {mine_a}
        assert _ids(client.get(prefix, params={"mine": "true"}, headers=ha)) == {mine_a}
        assert {mine_a, mine_b, mine_admin} <= _ids(client.get(prefix, headers=hadm))
        assert _ids(client.get(prefix, params={"mine": "true"}, headers=hadm)) == {mine_admin}


def test_mine_includes_scheduler_runs_of_owned_workflow(app_client, tmp_path):
    client, store = app_client
    _wf(store, "wf.owned", "Owned", owner=A)
    _wf(store, "wf.other", "Other", owner=B)
    sched = _run(store, tmp_path, "wf.owned", "scheduler")
    other = _run(store, tmp_path, "wf.other", "scheduler")
    h = _auth(client, A)
    got = _ids(client.get("/runs", params={"mine": "true"}, headers=h))
    assert sched in got and other not in got


@pytest.mark.parametrize("prefix", ["/runs", "/v2/runs"])
@pytest.mark.parametrize("params", [
    {"since": "2026-01-31T00:00:00"},          # naive (no timezone)
    {"since": "not-a-date"},
    {"status": "bogus"},
    {"status": ["failed", "bogus"]},
    {"q": "x" * 201},
    {"workflow_id": "w" * 201},
])
def test_bad_filter_is_422(app_client, prefix, params):
    client, _ = app_client
    r = client.get(prefix, params=params, headers=_auth(client, A))
    assert r.status_code == 422, r.text


def test_filter_422_shape_and_boundary_ok(app_client):
    client, _ = app_client
    h = _auth(client, A)
    r = client.get("/runs", params={"status": "bogus"}, headers=h)
    assert r.status_code == 422
    body = r.json()
    assert "INVALID_RUN_FILTER" in str(body) and "status" in str(body)
    assert client.get("/runs", params={"q": "x" * 200}, headers=h).status_code == 200
