"""LIVE E2E — harness chạy với ORCA THẬT (không mock RPC).

B chốt 2026-12-23: kiểm chứng harness phải qua orca server thật — unit tests
mock giữ nguyên cho CI nhanh, bộ này là lưới thật. Auto-skip khi Wakii/tắt
(không có socket orca) để suite thường vẫn chạy mọi máy.

Chi phí được chấp nhận: task rác tích tụ trong org live (orca không xoá
task/run được — chuyển blocked là mức sạch nhất).
"""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from services.api import app as app_mod, auth_routes, orgs
from services.api.auth_local import hash_password
from services.api.bot_detail import _WAKII_DIRS
from services.api.config import get_db_url

LIVE_ORG_NAME = "LiveE2E"


def _orca_alive() -> bool:
    try:
        for d in _WAKII_DIRS:
            if (d / "orca-runtime.json").exists():
                return True
    except (OSError, AttributeError):
        pass
    return False


pytestmark = pytest.mark.skipif(
    not _orca_alive(), reason="orca runtime không mở (Wakii tắt) — live test bỏ qua"
)


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    from services.api import harness

    auth_routes._login_attempts.clear()
    monkeypatch.setattr(orgs, "_require_role", auth_routes._require_role)
    monkeypatch.setattr(harness, "_require_role", auth_routes._require_role)
    return TestClient(app_mod.app)


@pytest.fixture(autouse=True)
def _clean_live_tickets() -> None:
    yield
    with psycopg.connect(get_db_url()) as conn, conn.cursor() as cur:
        cur.execute("SELECT id FROM organizations WHERE name=%s", (LIVE_ORG_NAME,))
        org = cur.fetchone()
        if not org:
            return
        cur.execute(
            "DELETE FROM ticket_repos WHERE ticket_id IN "
            "(SELECT id FROM tickets WHERE org_id=%s)", (org[0],))
        cur.execute("DELETE FROM tickets WHERE org_id=%s", (org[0],))
        conn.commit()


def _login(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    email = "live-admin@agentos.local"
    with psycopg.connect(get_db_url()) as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO users (email, password_hash, display_name, role) "
            "VALUES (%s,%s,%s,'admin') ON CONFLICT (email) DO UPDATE SET role='admin'",
            (email, hash_password("pw"), "live-admin"),
        )
        conn.commit()
    auth_routes._login_attempts.clear()
    fetched = {"email": email, "password_hash": hash_password("pw"),
               "display_name": "live-admin", "role": "admin"}
    monkeypatch.setattr(auth_routes, "_fetch_user", lambda e: fetched)
    r = client.post("/auth/login", json={"email": email, "password": "pw"})
    assert r.status_code == 200, r.text


def _live_org(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> str:
    """Org live dùng chung — có run orca THẬT + repo agentos thật."""
    _login(client, monkeypatch)
    rows = orgs._rows("SELECT id FROM organizations WHERE name=%s", (LIVE_ORG_NAME,))
    if rows:
        return rows[0]["id"]
    r = client.post("/orgs", json={"name": LIVE_ORG_NAME})
    assert r.status_code == 200, r.text
    org_id = r.json()["id"]
    from services.api.orca_rpc import get_client

    repos = _run(get_client().call("repo.list", {}, timeout_s=8))
    agentos = next(
        (x for x in (repos.get("repos") or repos.get("list") or [])
         if "agentos" in str(x.get("displayName") or x.get("path") or "").lower()),
        None,
    )
    assert agentos, "repo agentos phải có checkout thật trong orca"
    r2 = client.post(f"/orgs/{org_id}/repos",
                     json={"orcaRepoId": agentos.get("uuid") or agentos.get("id")})
    assert r2.status_code == 200, r2.text
    return org_id


def _run(coro: Any) -> Any:
    import anyio
    return anyio.run(lambda: coro)


def _orch_tasks(prefix: str) -> list[dict]:
    for d in _WAKII_DIRS:
        db = d / "orchestration.db"
        if db.exists():
            con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
            con.row_factory = sqlite3.Row
            rows = [dict(r) for r in con.execute(
                "SELECT id, status FROM tasks WHERE task_title LIKE ?",
                (f"{prefix}%",))]
            con.close()
            return rows
    return []


def test_live_fullflow_dag_orca_thật(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Tạo ticket fullflow (không bot) — task thật trong orchestration.db orca."""
    org_id = _live_org(client, monkeypatch)
    r = client.post("/harness/tickets", json={
        "orgId": org_id, "route": "fullflow",
        "title": "live-e2e DAG thật",
        "spec": "live test — không bot, chỉ kiểm DAG + task thật trên orca\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban",
        "repos": ["agentos"]})
    assert r.status_code == 200, r.text
    body = r.json()
    tid = body["ticketId"]
    assert body["rootTaskId"].startswith("task_")
    assert [p["phase"] for p in body["phases"]] == [
        "shape", "build", "quality_gate", "mr", "review"]
    assert body["dispatched"] is False  # không bot → không dispatch
    # task thật nằm trong orchestration.db của orca — title mang ticket id
    tasks = _orch_tasks(tid)
    statuses = {t["status"] for t in tasks}
    assert "ready" in statuses  # phase đầu ready chờ dispatch
    rows = orgs._rows("SELECT status FROM tickets WHERE id=%s", (tid,))
    assert rows[0]["status"] == "open"


def test_live_cancel_block_task_orca_thật(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Cancel → task chưa chạy chuyển BLOCKED qua RPC orca thật (không DELETE)."""
    org_id = _live_org(client, monkeypatch)
    r = client.post("/harness/tickets", json={
        "orgId": org_id, "route": "quickfix",
        "title": "live-e2e cancel",
        "spec": "live test cancel — task phải chuyển blocked, không xoá\n\n## Verify\nkiem tra duoc\n## Consistency check\nkhong nhan ban",
        "repos": ["agentos"]})
    assert r.status_code == 200, r.text
    tid = r.json()["ticketId"]
    task_ids = [r.json()["rootTaskId"]] + [p["taskId"] for p in r.json()["phases"]]

    r2 = client.post(f"/harness/tickets/{tid}/cancel")
    assert r2.status_code == 200, r2.text
    assert r2.json()["status"] == "cancelled"
    # orchestration db thật: task chưa chạy không còn ready/pending — runtime
    # hoặc giữ 'blocked' hoặc dọn hẳn (cascade khi block task có deps)
    for db_dir in _WAKII_DIRS:
        db = db_dir / "orchestration.db"
        if not db.exists():
            continue
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        con.row_factory = sqlite3.Row
        marks = {dict(x)["id"]: dict(x)["status"] for x in con.execute(
            "SELECT id, status FROM tasks WHERE id IN "
            "({})".format(",".join("?" * len(task_ids))), task_ids)}
        con.close()
        for t in task_ids:
            assert marks.get(t) not in ("ready", "pending", "dispatched"), (t, marks.get(t))
        break
    rows = orgs._rows("SELECT status FROM tickets WHERE id=%s", (tid,))
    assert rows[0]["status"] == "cancelled"
