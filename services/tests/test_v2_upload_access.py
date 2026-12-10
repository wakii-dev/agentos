"""Portal-v2 run upload ownership boundary."""
from __future__ import annotations

from contextlib import nullcontext
from types import SimpleNamespace
import asyncio

import pytest
from fastapi import HTTPException

from services.api._v2_upload_access import register_upload, require_owned_uploads


class _Store:
    def __init__(self, owned: set[str]):
        self.owned = owned

    def _conn(self):
        return nullcontext(self)

    def _fetchall(self, _conn, _sql, params):
        keys, tenant, owner = params
        assert tenant == "tenant-a" and owner == "alice"
        return [{"object_key": key} for key in keys if key in self.owned]


def _principal():
    return SimpleNamespace(username="alice", tenant_id="tenant-a")


def test_run_accepts_only_registered_keys_for_all_file_inputs(monkeypatch):
    from services.api import _v2_upload_access as access

    monkeypatch.setattr(access, "_get_store", lambda: _Store({"own.csv", "own2.csv"}))
    declarations = [{"name": "files", "type": "file[]", "source": "upload"}]
    require_owned_uploads({"files": ["own.csv", "own2.csv"]}, declarations, _principal())

    with pytest.raises(HTTPException) as exc:
        require_owned_uploads({"files": ["own.csv", "foreign.csv"]}, declarations, _principal())
    assert exc.value.status_code == 403


def test_run_rejects_invalid_file_value_before_dispatch(monkeypatch):
    declarations = [{"name": "file", "type": "file", "source": "upload"}]
    with pytest.raises(HTTPException) as exc:
        require_owned_uploads({"file": ["own.csv", None]}, declarations, _principal())
    assert exc.value.status_code == 422


def test_upload_registry_is_idempotent_and_scoped_on_postgres(pg_store, monkeypatch):
    from services.api import _v2_upload_access as access
    from services.runtime.migrations.v2_upload_objects import apply_postgres

    with pg_store._conn() as conn:
        apply_postgres(conn)
        apply_postgres(conn)
    monkeypatch.setattr(access, "_get_store", lambda: pg_store)
    alice = _principal()
    key = "tenants/tenant-a/uploads/test-owner/file.csv"
    register_upload(key, alice)
    register_upload(key, alice)
    declared = [{"name": "file", "source": "upload", "type": "file"}]
    require_owned_uploads({"file": key}, declared, alice)

    with pytest.raises(HTTPException) as exc:
        require_owned_uploads({"file": key}, declared,
                              SimpleNamespace(username="bob", tenant_id="tenant-a"))
    assert exc.value.status_code == 403
    with pytest.raises(HTTPException) as exc:
        require_owned_uploads({"file": key}, declared,
                              SimpleNamespace(username="alice", tenant_id="tenant-b"))
    assert exc.value.status_code == 403


def test_v2_run_rejects_foreign_key_before_engine_dispatch(monkeypatch):
    from services.api import _v2_upload_access as access
    from services.api import routes_runs, routes_workflows, routes_v2_workflows

    monkeypatch.setattr("services.runtime.workers.membership.has_permission",
                        lambda *_a, **_k: True)  # a runs.trigger holder (R-9 gate: non-holders)
    monkeypatch.setattr(access, "_get_store", lambda: _Store(set()))

    async def workflow(_id, _principal):
        return {"inputs": [{"name": "file", "source": "upload", "type": "file"}]}

    async def forbidden_dispatch(*_args, **_kwargs):
        raise AssertionError("engine dispatch must not run")

    monkeypatch.setattr(routes_workflows, "get_workflow", workflow)
    monkeypatch.setattr(routes_runs, "start_run", forbidden_dispatch)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(routes_v2_workflows.v2_run_workflow(
            "workflow-1", routes_v2_workflows.V2RunBody(inputs={"file": "foreign.csv"}), _principal(),
        ))
    assert exc.value.status_code == 403
