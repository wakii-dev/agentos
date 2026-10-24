"""Credential readiness gate at the PUBLISH doors (mcp-enabler T-6, factory T-7).

Real PostgreSQL, real DDL, the real ``mcp_credential`` pre-publish hook. Red when
reverted:
  * hook not registered / not lazy-loaded → ``test_publish_without_binding_keeps_tested``,
    ``test_a_cold_process_publishes_only_through_the_gate``
  * ``_errors`` without ``PublishRefused`` → ``test_unarchive_refused_is_409_and_stays_archived``
  * restore message without the sentence → ``test_restore_refused_names_skill_and_system``
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from services.runtime.tools import mcp_credential_gate as gate
from services.runtime.workflow_versions import PublishRefused, set_published

from ._dwf_gate_support import USAGES, bind_all, owner_secret_server, status_of
from ._mcp_credentials_support import (  # noqa: F401 - pytest fixtures
    DEFINITION,
    TENANT,
    WORKFLOW,
    cred_db,
    vault,
)
from .test_workflow_lifecycle_api import (  # noqa: F401 - pytest fixture
    ADMIN_USER,
    api,
    make_workflow,
    publish,
    set_definition,
)

ROOT = Path(__file__).resolve().parents[2]


def _publish(conn) -> None:
    with conn.cursor() as cur:
        set_published(cur, WORKFLOW, tenant_id=TENANT, actor="t", source="test")
    conn.commit()


def test_the_gate_is_registered_on_the_door():
    from services.runtime.workflow_versions.published import pre_publish_hooks

    assert gate.HOOK_NAME in pre_publish_hooks()


def test_a_cold_process_publishes_only_through_the_gate():
    """No boot import needed: ``set_published`` loads the gate itself (api, worker and a
    seed CLI alike)."""
    code = ("from services.runtime.workflow_versions import published as p\n"
            "class C:\n"
            "    rowcount = 1\n"
            "    def execute(self, *a): pass\n"
            "    def fetchone(self): return None\n"
            "assert 'mcp_credential' not in p.pre_publish_hooks()\n"
            "p.set_published(C(), 'wf', tenant_id='t', source='cli')\n"
            "print(','.join(p.pre_publish_hooks()))\n")
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True,
                         text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-2000:]
    assert "mcp_credential" in out.stdout


def test_publish_without_binding_keeps_tested(cred_db):
    with cred_db.cursor() as cur:
        cur.execute("UPDATE workflows SET status = 'tested' WHERE id = %s", (WORKFLOW,))
    cred_db.commit()
    with pytest.raises(PublishRefused) as exc:
        _publish(cred_db)
    cred_db.rollback()
    assert exc.value.reason == "mcp_credential"
    assert "tracker-search" in str(exc.value) and "Tracker" in str(exc.value)
    assert status_of(cred_db) == "tested"


def test_one_missing_usage_is_enough_to_refuse(cred_db, vault):
    bind_all(cred_db, vault, usages=USAGES[:1])
    with pytest.raises(PublishRefused):
        _publish(cred_db)
    cred_db.rollback()


def test_publish_once_every_usage_is_bound(cred_db, vault):
    bind_all(cred_db, vault)
    _publish(cred_db)
    assert status_of(cred_db) == "published"


def test_a_definition_without_mcp_never_touches_the_db():
    class _NoDb:  # a cursor double with no connection: any DB use would raise
        def execute(self, *a, **k):
            raise AssertionError("no query expected")

    ctx = type("C", (), {"tenant_id": TENANT, "workflow_id": "wf", "version_id": None,
                         "definition": {"steps": [{"id": "a", "type": "approval"}]}})
    gate._publish_hook(_NoDb(), ctx)


def test_a_malformed_mcp_step_is_refused_not_skipped(cred_db):
    bad = {"steps": [{"id": "x", "type": "ai_generated", "config": {"skill_spec": {
        "skill_type": "fetch", "operations": [
            {"id": "o1", "kind": "fetch", "params": {"source": "mcp", "server": "tracker",
                                                     "tool": "s"}},
            {"id": "o2", "kind": "fetch", "params": {"source": "mcp", "server": "tracker",
                                                     "tool": "s"}}]}}}]}
    with pytest.raises(gate.CredentialNotReady) as exc:
        gate.assert_run_ready(cred_db, tenant_id=TENANT, workflow_id=WORKFLOW,
                              definition=bad)
    assert exc.value.missing[0]["reason"] == gate.REASON_STEP_INVALID


# ── route doors: unarchive + restore map the refusal to 409 ──────────────────

def _archived_mcp_workflow(api) -> str:
    client, headers, store = api
    wf_id = make_workflow(api)
    publish(api, wf_id)
    with store._conn() as c:
        owner_secret_server(c)
    set_definition(store, wf_id, DEFINITION)
    assert client.delete(f"/{wf_id}", headers=headers()).status_code in (200, 204)
    return wf_id


def test_unarchive_refused_is_409_and_stays_archived(api):
    client, headers, store = api
    wf_id = _archived_mcp_workflow(api)
    resp = client.post(f"/{wf_id}/unarchive", json={"reason": "khôi phục"},
                       headers=headers(ADMIN_USER))
    assert resp.status_code == 409, resp.text
    detail = resp.json()["detail"]
    assert "mcp_credential" in detail and "tracker-search" in detail and "Tracker" in detail
    with store._conn() as c:
        assert status_of(c, wf_id) == "archived"


def test_restore_refused_names_skill_and_system(api):
    client, headers, store = api
    wf_id = make_workflow(api)
    publish(api, wf_id)
    with store._conn() as c:
        owner_secret_server(c)
        c.cursor().execute(
            "INSERT INTO workflow_versions (id, workflow_id, version, definition_json, "
            " published_by, tenant_id) VALUES ('wv_dwf_gate', %s, '9.0.0', %s::jsonb, "
            " 't', %s)", (wf_id, json.dumps(DEFINITION), TENANT))
    resp = client.post(f"/{wf_id}/versions/9.0.0/restore", json={}, headers=headers())
    assert resp.status_code == 409, resp.text
    assert "tracker-search" in resp.json()["detail"]
    with store._conn() as c:
        assert status_of(c, wf_id) == "published"   # the live row did not move


def test_publish_refused_names_skill_and_system(api):
    """E2E-1 (kind, Playwright mcp-credentials): the publish route kept only the reason
    code, so the owner never saw WHICH skill lacks WHICH connection."""
    client, headers, store = api
    wf_id = make_workflow(api)
    with store._conn() as c:
        owner_secret_server(c)
    set_definition(store, wf_id, DEFINITION)
    resp = client.post(f"/{wf_id}/publish", headers=headers())
    assert resp.status_code == 409, resp.text
    detail = resp.json()["detail"]
    assert "mcp_credential" in detail and "tracker-search" in detail and "Tracker" in detail

