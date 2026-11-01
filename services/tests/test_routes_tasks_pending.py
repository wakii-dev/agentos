"""``GET /tasks`` (``routes_tasks.list_pending_tasks``) carries each task's
``source_system`` — the Portal's PAT task card reads it to say "Đăng ký PAT Jira" and to
deep-link ``/my-connections?system=jira`` (spec mcp-aegis-jira-confluence, stage 3b).
Red when the column is dropped from the SELECT."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

from services.api import routes_tasks
from services.runtime.human_inbox import create_task


def test_pending_tasks_carry_their_source_system(pg_store, monkeypatch):
    monkeypatch.setattr(routes_tasks, "_get_store", lambda: pg_store)
    monkeypatch.setattr(routes_tasks, "_vault_tenant", lambda p: "fptshop")
    task_id = asyncio.run(create_task(
        task_type="login_required", title="Cần đăng ký PAT Jira", tenant_id="fptshop",
        worker_id="wk_test", source_system="mcp-pat:jira", store=pg_store))
    rows = asyncio.run(routes_tasks.list_pending_tasks(p=SimpleNamespace()))
    (row,) = [r for r in rows if r["id"] == task_id]
    assert row["source_system"] == "mcp-pat:jira"


def _expire(store, task_id):
    with store._conn() as c:
        store._exec(c, "UPDATE human_tasks SET expires_at = NOW() - INTERVAL '4 days' "
                       "WHERE id=%s", (task_id,))


def test_pending_list_drops_tasks_whose_ttl_passed(pg_store, monkeypatch):
    """#1655: a task whose TTL passed without a waiter (abandoned chat confirmation,
    unanswered notice) keeps status='pending' — the actionable list must not offer it.
    Red when the list filters on ``status='pending'`` alone."""
    monkeypatch.setattr(routes_tasks, "_get_store", lambda: pg_store)
    monkeypatch.setattr(routes_tasks, "_vault_tenant", lambda p: "fptshop")
    live = asyncio.run(create_task(task_type="confirmation", title="live", tenant_id="fptshop",
                                   worker_id="wk_test", timeout_seconds=600, store=pg_store))
    stale = asyncio.run(create_task(task_type="confirmation", title="stale",
                                    tenant_id="fptshop", worker_id="wk_test", store=pg_store))
    future = asyncio.run(create_task(task_type="confirmation", title="future",
                                     tenant_id="fptshop", worker_id="wk_test",
                                     timeout_seconds=600, store=pg_store))
    _expire(pg_store, stale)
    with pg_store._conn() as c:  # a row with no TTL stays actionable
        pg_store._exec(c, "UPDATE human_tasks SET expires_at = NULL WHERE id=%s", (live,))
    ids = {r["id"] for r in asyncio.run(routes_tasks.list_pending_tasks(p=SimpleNamespace()))}
    assert live in ids
    assert future in ids  # TTL still ahead ⇒ actionable
    assert stale not in ids
    with pg_store._conn() as c:  # read-only: the row keeps its status for chat_confirm
        row = pg_store._fetchone(c, "SELECT status FROM human_tasks WHERE id=%s", (stale,))
    assert dict(row)["status"] == "pending"


def test_complete_refuses_a_task_whose_ttl_passed(pg_store, monkeypatch):
    import pytest
    from services.api.errors import AppException
    monkeypatch.setattr(routes_tasks, "_get_store", lambda: pg_store)
    monkeypatch.setattr(routes_tasks, "_vault_tenant", lambda p: "fptshop")
    stale = asyncio.run(create_task(task_type="confirmation", title="stale",
                                    tenant_id="fptshop", worker_id="wk_test", store=pg_store))
    _expire(pg_store, stale)
    body = routes_tasks.TaskCompleteBody(response_data={"ok": True})
    with pytest.raises(AppException) as exc:
        asyncio.run(routes_tasks.complete_task_endpoint(
            stale, body, p=SimpleNamespace(username="u")))
    assert (exc.value.definition.code, exc.value.definition.status) == ("TASK_EXPIRED", 409)
    with pg_store._conn() as c:
        row = pg_store._fetchone(c, "SELECT status FROM human_tasks WHERE id=%s", (stale,))
    assert dict(row)["status"] == "pending"


def test_expired_complete_is_a_canonical_problem_with_a_code(monkeypatch):
    """The portal (``approvalsApi.taskErrorMessage``) only shows the server's words for a
    problem that carries ``code``; a bare ``{"detail"}`` 409 became "try again", which never
    helps for an expired task. No DB: a fake store answers the route's one SELECT, and the
    route runs behind the PRODUCTION error handlers (``isolated_app``)."""
    import contextlib

    from fastapi.testclient import TestClient

    from services.tests._isolated_app import isolated_app

    class _Store:
        @contextlib.contextmanager
        def _conn(self):
            yield None

        def _fetchone(self, c, sql, params):
            return {"id": params[0], "status": "pending", "expired": True}

    monkeypatch.setattr(routes_tasks, "_get_store", lambda: _Store())
    monkeypatch.setattr(routes_tasks, "_vault_tenant", lambda p: "fptshop")
    app = isolated_app()

    @app.post("/probe")
    async def _probe() -> dict:  # the route body, authorisation already granted
        return await routes_tasks.complete_task_endpoint(
            "htask_x", routes_tasks.TaskCompleteBody(), p=SimpleNamespace(username="u"))

    res = TestClient(app, raise_server_exceptions=False).post("/probe")
    assert res.status_code == 409, res.text
    body = res.json()
    assert body["code"] == "TASK_EXPIRED"
    assert body["detail"]
    assert body["resolution"]["detail"]
