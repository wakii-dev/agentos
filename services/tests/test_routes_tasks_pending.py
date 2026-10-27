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
