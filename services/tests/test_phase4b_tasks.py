"""Phase 4B — tasks, contributions, and Inbox API PostgreSQL tests.

The suite exercises migrations, repository transitions, authorization, foreign
keys, and HTTP integration on isolated real PostgreSQL databases. The API client
is function-scoped so the application singleton always follows the current
per-test database clone and can never retain a database after fixture teardown.
"""
from __future__ import annotations

import os
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from psycopg.errors import ForeignKeyViolation

from services.api.repos import tasks as tasks_repo
from services.runtime.migrations_phase4b import apply_down, apply_up, ensure_phase4b


# ── Helpers ─────────────────────────────────────────────────────────────────


@pytest.fixture
def store(pg_store):
    """Real ``PgStore`` on an isolated cloned PG DB (Phase 4B already applied)."""
    return pg_store


def _login_token(client: TestClient, username: str) -> str:
    resp = client.post(
        "/auth/login", json={"username": username, "password": "demo"},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


@pytest.fixture
def app_client():
    """Build a client against the live per-test PostgreSQL app singleton.

    The autouse PG harness creates a fresh clone and rebinds ``app._store`` before
    each test. Function scope is mandatory: a module-scoped client would retain
    the first clone after teardown and later fail with ``database does not exist``.
    """
    with patch.dict(os.environ, {"AGENTOPS_DEV_AUTH": "1"}, clear=False):
        import services.api.app as app_mod
        ensure_phase4b(app_mod._store)
        client = TestClient(app_mod.app)
        try:
            yield client
        finally:
            client.close()


def test_app_singleton_uses_live_per_test_postgres(app_client: TestClient):
    """The API singleton and current harness DSN identify one reachable database."""
    from urllib.parse import urlsplit

    import services.api.app as app_mod

    expected_dsn = os.environ["AGENTOPS_DB_URL"]
    assert app_mod._store.dsn == expected_dsn
    expected_database = urlsplit(expected_dsn).path.removeprefix("/")
    with app_mod._store._conn() as c:
        row = app_mod._store._fetchone(c, "SELECT current_database() AS name")
    assert row["name"] == expected_database


# ── 1. Migration up + down idempotent ───────────────────────────────────────


def test_migration_up_creates_tasks_table(store):
    """Phase 4B (applied in the template) created ``tasks`` and extended
    ``contributions`` — verify the columns exist on PostgreSQL."""
    with store._conn() as c:
        rows = store._fetchall(
            c,
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = 'tasks'",
        )
        cols = {r["column_name"] for r in rows}
    for required in (
        "id", "parent_task_id", "title", "description", "status",
        "assigned_agent_id", "creator_role", "priority", "due_at",
        "payload", "created_at", "updated_at", "completed_at",
    ):
        assert required in cols, f"tasks.{required} missing"
    # contributions extended
    with store._conn() as c:
        rows = store._fetchall(
            c,
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = 'contributions'",
        )
        cols = {r["column_name"] for r in rows}
    assert "task_id" in cols
    assert "payload" in cols


def test_migration_up_idempotent(store):
    """Re-applying Phase 4B (already applied in the template) must not raise and
    leaves the schema (e.g. the ``idx_tasks_status`` index) intact."""
    with store._conn() as c:
        apply_up(c)  # second application — idempotent, must not raise
    with store._conn() as c:
        rows = store._fetchall(
            c,
            "SELECT indexname FROM pg_indexes WHERE indexname = 'idx_tasks_status'",
        )
    assert len(rows) == 1


def test_migration_down_then_up_idempotent(store):
    """down drops tasks; second down is a no-op; up restores (on PostgreSQL).

    Safe to mutate the schema here: ``pg_store`` gives each test its own cloned
    database, so dropping/recreating ``tasks`` does not affect other tests.
    """
    def _tasks_exists() -> bool:
        with store._conn() as c:
            rows = store._fetchall(
                c,
                "SELECT 1 FROM information_schema.tables WHERE table_name = 'tasks'",
            )
        return len(rows) > 0

    with store._conn() as c:
        apply_down(c)
    assert not _tasks_exists()
    with store._conn() as c:
        apply_down(c)  # second down — no-op
    with store._conn() as c:
        apply_up(c)
    assert _tasks_exists()


# ── 2. Create → list ────────────────────────────────────────────────────────


def test_create_task_appears_in_list(store):
    row = tasks_repo.create_task(
        store, title="reconcile invoices", creator_role="finance.tax_lead",
    )
    assert row["id"]
    assert row["status"] == "pending"
    listed = tasks_repo.list_tasks(store)
    assert listed["total"] == 1
    assert listed["items"][0]["id"] == row["id"]


# ── 3. Pagination boundary ──────────────────────────────────────────────────


def test_pagination_page_size_two_with_three_tasks(store):
    for i in range(3):
        tasks_repo.create_task(
            store, title=f"task-{i}", creator_role="finance.tax_lead",
        )
    page1 = tasks_repo.list_tasks(store, page=1, page_size=2)
    page2 = tasks_repo.list_tasks(store, page=2, page_size=2)
    assert page1["total"] == 3
    assert len(page1["items"]) == 2
    assert page2["total"] == 3
    assert len(page2["items"]) == 1
    # No overlap.
    ids1 = {i["id"] for i in page1["items"]}
    ids2 = {i["id"] for i in page2["items"]}
    assert not (ids1 & ids2)


# ── 4. Claim transitions + double-claim fails ───────────────────────────────


def test_claim_pending_to_claimed_then_second_claim_fails(store):
    # Seed a real agent so the FK is satisfied.
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO agents (agent_id, archetype) VALUES (?, ?) "
            "ON CONFLICT (agent_id) DO NOTHING",
            ("agent_x", "tax_calc"),
        )
    row = tasks_repo.create_task(
        store, title="claim me", creator_role="finance.tax_lead",
    )
    claimed = tasks_repo.claim_task(store, row["id"], "agent_x")
    assert claimed["status"] == "claimed"
    assert claimed["assigned_agent_id"] == "agent_x"
    # Second claim must fail.
    with pytest.raises(ValueError):
        tasks_repo.claim_task(store, row["id"], "agent_x")


# ── 5. Complete inserts contribution + updates status ───────────────────────


def test_complete_inserts_contribution_and_updates_status(store):
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO agents (agent_id, archetype) VALUES (?, ?) "
            "ON CONFLICT (agent_id) DO NOTHING",
            ("agent_z", "tax_calc"),
        )
    row = tasks_repo.create_task(
        store, title="do it", creator_role="finance.tax_lead",
    )
    completed = tasks_repo.complete_task(
        store,
        row["id"],
        agent_id="agent_z",
        role="accountable",
        action="closed_reconciliation",
        evidence_uri="s3://bucket/key",
        contribution_payload={"hash": "abc123"},
    )
    assert completed["status"] == "completed"
    assert completed["completed_at"] is not None
    contribs = tasks_repo.list_contributions_for_task(store, row["id"])
    assert len(contribs) == 1
    assert contribs[0]["role"] == "accountable"
    assert contribs[0]["action"] == "closed_reconciliation"
    assert contribs[0]["evidence_uri"] == "s3://bucket/key"
    assert contribs[0]["payload"] == {"hash": "abc123"}


# ── 6. Filter by status / by assigned_agent_id ──────────────────────────────


def test_filter_by_status_and_assigned_agent(store):
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO agents (agent_id, archetype) VALUES (?, ?) "
            "ON CONFLICT (agent_id) DO NOTHING",
            ("agent_a", "tax_calc"),
        )
    t1 = tasks_repo.create_task(
        store, title="pending t1", creator_role="finance.operator",
    )
    t2 = tasks_repo.create_task(
        store, title="in-progress t2", creator_role="finance.operator",
    )
    tasks_repo.update_task(store, t2["id"], status="in_progress")
    tasks_repo.claim_task(store, t1["id"], "agent_a")

    pending = tasks_repo.list_tasks(store, status="pending")
    in_prog = tasks_repo.list_tasks(store, status="in_progress")
    assert pending["total"] == 0  # t1 is now claimed (not pending)
    assert in_prog["total"] == 1
    assert in_prog["items"][0]["id"] == t2["id"]

    by_agent = tasks_repo.list_tasks(store, assigned_agent_id="agent_a")
    assert by_agent["total"] == 1
    assert by_agent["items"][0]["id"] == t1["id"]


# ── 7. Auth: 401 unauthed; 403 wrong role ───────────────────────────────────


def test_unauthed_list_returns_401(app_client: TestClient):
    r = app_client.get("/inbox/tasks")
    assert r.status_code == 401


def test_wrong_role_create_returns_403(app_client: TestClient):
    # workflow.publisher has only ``workflow.publish``; not in write allow-set.
    tok = _login_token(app_client, "workflow.publisher")
    headers = {"Authorization": f"Bearer {tok}"}
    r = app_client.post(
        "/inbox/tasks",
        json={"title": "should not pass"},
        headers=headers,
    )
    assert r.status_code == 403


def test_correct_role_create_returns_201(app_client: TestClient):
    tok = _login_token(app_client, "finance.lead")
    headers = {"Authorization": f"Bearer {tok}"}
    r = app_client.post(
        "/inbox/tasks",
        json={"title": "happy path", "priority": 1},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["title"] == "happy path"
    assert body["priority"] == 1


# ── 8. Foreign-key constraint on assigned_agent_id ──────────────────────────


def test_foreign_key_constraint_assigned_agent_id(store):
    """assigned_agent_id must exist in agents → FK violation at the DB layer."""
    # On PostgreSQL the FK is always enforced (no PRAGMA needed). Let the
    # violation propagate OUT of the connection block so the transaction is
    # rolled back cleanly by the store's context manager.
    with pytest.raises(ForeignKeyViolation):
        with store._conn() as c:
            store._exec(
                c,
                "INSERT INTO tasks (id, title, status, assigned_agent_id, "
                "creator_role, priority, payload, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    "00000000-0000-0000-0000-000000000001",
                    "bad fk", "pending", "ghost_agent",
                    "finance.tax_lead", 0, "{}", "2026-01-01", "2026-01-01",
                ),
            )


# ── 9. Inbox API integration — claim + complete round-trip via HTTP ─────────


def test_inbox_api_claim_then_complete_flow(app_client: TestClient):
    """End-to-end: create → claim → complete via the HTTP surface."""
    tok = _login_token(app_client, "finance.lead")
    headers = {"Authorization": f"Bearer {tok}"}
    # Seed an agent so the FK is satisfied.
    # Use platform.admin to call directly into the store via a debug path:
    # we cheat by calling the repo through the live app's _store singleton.
    import services.api.app as app_mod
    with app_mod._store._conn() as c:
        app_mod._store._exec(
            c,
            "INSERT INTO agents (agent_id, archetype) VALUES (?, ?) "
            "ON CONFLICT (agent_id) DO NOTHING",
            ("agent_inbox", "tax_calc"),
        )
    # Create.
    r = app_client.post(
        "/inbox/tasks",
        json={"title": "e2e-flow", "priority": 2},
        headers=headers,
    )
    assert r.status_code == 201
    tid = r.json()["id"]
    # Claim.
    r = app_client.post(
        f"/inbox/tasks/{tid}/claim",
        json={"agent_id": "agent_inbox"},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "claimed"
    # Second claim → 409.
    r = app_client.post(
        f"/inbox/tasks/{tid}/claim",
        json={"agent_id": "agent_inbox"},
        headers=headers,
    )
    assert r.status_code == 409
    # Complete.
    r = app_client.post(
        f"/inbox/tasks/{tid}/complete",
        json={
            "contribution": {
                "role": "accountable",
                "action": "closed",
                "payload": {"note": "ok"},
            }
        },
        headers=headers,
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "completed"
    # Get reflects completion.
    r = app_client.get(f"/inbox/tasks/{tid}", headers=headers)
    assert r.status_code == 200
    assert r.json()["status"] == "completed"
    assert r.json()["completed_at"] is not None


# ── 10. Inbox API list with pagination via HTTP ─────────────────────────────


def test_inbox_api_list_with_filters_and_pagination(app_client: TestClient):
    tok = _login_token(app_client, "finance.lead")
    headers = {"Authorization": f"Bearer {tok}"}
    # Create 3 tasks with distinct titles.
    for i in range(3):
        r = app_client.post(
            "/inbox/tasks",
            json={"title": f"page-test-{i}", "priority": i},
            headers=headers,
        )
        assert r.status_code == 201
    # page_size=2
    r = app_client.get(
        "/inbox/tasks?page=1&page_size=2", headers=headers,
    )
    assert r.status_code == 200
    body = r.json()
    assert body["page"] == 1
    assert body["page_size"] == 2
    assert len(body["items"]) == 2
    # Status filter.
    r = app_client.get(
        "/inbox/tasks?status=pending", headers=headers,
    )
    assert r.status_code == 200
    # The function-scoped app client is bound to a fresh per-test clone.
    assert r.json()["total"] == 3


# ── 11. PATCH endpoint updates status + priority ────────────────────────────


def test_inbox_api_patch_updates_fields(app_client: TestClient):
    tok = _login_token(app_client, "finance.lead")
    headers = {"Authorization": f"Bearer {tok}"}
    r = app_client.post(
        "/inbox/tasks", json={"title": "patch-me"}, headers=headers,
    )
    tid = r.json()["id"]
    r = app_client.patch(
        f"/inbox/tasks/{tid}",
        json={"priority": 9, "status": "in_progress"},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    assert r.json()["priority"] == 9
    assert r.json()["status"] == "in_progress"
