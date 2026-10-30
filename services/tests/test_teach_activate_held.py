"""Teach activation degrades to a resolvable ``tested`` workflow (GitLab #1585, G0 inv. 4).

Before: ``activate_flow`` INSERTed the workflow then called ``set_published`` in ONE
transaction; the ``mcp_credential`` gate refused ⇒ everything rolled back ⇒ 409 with no
``workflow_id`` ⇒ the owner had nothing to bind a connection to (bindings are keyed by
``workflow_id``) ⇒ re-activating refused forever.

Real PostgreSQL. Red when reverted:
  * ``_activate_publish.publish_or_hold`` → plain ``set_published`` ⇒ no ``tested`` row,
    no ``workflow_id`` in the 409 (``test_route_*``), the refusal raises instead of being
    returned (``test_real_gate_*``);
  * ``mcp_credential_gate`` registered without ``resolved_on_row`` ⇒ refusal not held;
  * ``missing=`` dropped from the hook's ``PublishRefused`` ⇒ empty ``missing``;
  * ``activate_flow`` not stamping ``workflows.owner_sub`` = the teacher (#1597) ⇒ a
    workflow held on an OWNERLESS worker has no owner ⇒ the connection view 404s for the
    teacher and no binding can ever be made (``test_route_ownerless_worker_*``).
"""
from __future__ import annotations

import pytest

from services.runtime.ai._activate_publish import publish_or_hold
from services.runtime.workflow_versions import (
    PublishRefused,
    is_row_resolvable,
    register_pre_publish_hook,
    unregister_pre_publish_hook,
)

from ._dwf_gate_support import USAGES, bind_all, status_of
from ._mcp_credentials_support import (  # noqa: F401 - pytest fixtures
    TENANT,
    WORKFLOW,
    cred_db,
    vault,
)
from .test_routes_teach import (  # noqa: F401 - pytest fixtures
    OWNER,
    _env,
    _published_count,
    _seed_session,
    _seed_worker,
    _workflow_row,
    auth_headers,
    client,
)


def _tested(conn) -> None:
    with conn.cursor() as cur:
        cur.execute("UPDATE workflows SET status = 'tested' WHERE id = %s", (WORKFLOW,))
    conn.commit()


# ── Runtime: the real ``mcp_credential`` gate ───────────────────────────────


def test_the_owner_credential_refusal_is_resolved_on_the_row():
    assert is_row_resolvable(PublishRefused("mcp_credential"))
    assert not is_row_resolvable(PublishRefused("llm_data_class"))


def test_real_gate_refusal_is_held_with_missing_then_publishes_once_bound(cred_db, vault):
    _tested(cred_db)
    held = publish_or_hold(cred_db, WORKFLOW, tenant_id=TENANT, published_at=None, actor="t")
    assert held is not None and held.reason == "mcp_credential"
    assert held.workflow_id == WORKFLOW
    assert {m["usage_id"] for m in held.missing} == set(USAGES)
    assert all(m.get("message") for m in held.missing)
    cred_db.commit()  # the transaction survived the refusal (savepoint, not abort)
    assert status_of(cred_db) == "tested"

    bind_all(cred_db, vault)
    assert publish_or_hold(cred_db, WORKFLOW, tenant_id=TENANT, published_at=None,
                           actor="t") is None
    cred_db.commit()
    assert status_of(cred_db) == "published"


def test_a_refusal_not_resolved_on_the_row_still_raises(cred_db, vault):
    _tested(cred_db)
    bind_all(cred_db, vault)  # the owner-credential gate passes; only the other one refuses

    def _refuse(_cur, _ctx):
        raise PublishRefused("held_test_other", "không sửa được trên quy trình")

    register_pre_publish_hook("held_test_other", _refuse)
    try:
        with pytest.raises(PublishRefused) as exc:
            publish_or_hold(cred_db, WORKFLOW, tenant_id=TENANT, published_at=None, actor="t")
        assert exc.value.workflow_id == ""
    finally:
        unregister_pre_publish_hook("held_test_other")
        cred_db.rollback()


# ── Route: ``POST /teach/{sid}/activate`` → 409 + bind → publish ────────────

HOOK = "held_test_owner_credential"
MISSING = [{"usage_id": "s_fetch", "server_key": "inside", "skill_id": "fetch-orders",
            "reason": "missing",
            "message": "Kỹ năng 'fetch-orders' chưa có kết nối Inside — chủ sở hữu cần đăng ký."}]


@pytest.fixture
def credential_gate():
    """Stands in for the owner-credential gate on a definition the teach fixtures can
    build: refuses with reason ``mcp_credential`` + ``missing`` until ``bound``."""
    state = {"bound": False}

    def _gate(_cur, _ctx):
        if not state["bound"]:
            raise PublishRefused("mcp_credential", MISSING[0]["message"], missing=MISSING)

    register_pre_publish_hook(HOOK, _gate)
    yield state
    unregister_pre_publish_hook(HOOK)


def _schedule_of(workflow_id: str) -> dict:
    from services.api.app import _store
    with _store._conn() as c:
        row = _store._fetchone(c, "SELECT enabled, schedule_mode FROM workflow_schedules "
                                  "WHERE workflow_id=%s", (workflow_id,))
    return dict(_store._row(row))


def test_route_keeps_a_tested_owned_workflow_and_the_409_names_it(
        client, auth_headers, credential_gate):
    sid, worker_id = _seed_session(), _seed_worker()
    before = _published_count()
    r = client.post(f"/teach/{sid}/activate",
                    json={"workflow_name": "WF chờ kết nối", "schedule_mode": "manual",
                          "worker_id": worker_id}, headers=auth_headers)
    assert r.status_code == 409, r.text
    body = r.json()
    wf_id = body.get("workflow_id")
    assert wf_id, body
    assert body["reason"] == "mcp_credential"
    assert body["missing"] == MISSING
    assert "fetch-orders" in body["detail"]
    assert _published_count() == before

    row = _workflow_row(wf_id)
    assert row["status"] == "tested" and row["worker_id"] == worker_id
    assert _schedule_of(wf_id)["enabled"] is False

    draft = client.get(f"/teach/{sid}", headers=auth_headers).json()["data"]
    assert draft["activation"] is None
    assert draft["activation_pending"]["workflow_id"] == wf_id

    credential_gate["bound"] = True  # the owner bound the connection on THIS workflow
    pub = client.post(f"/workflows/{wf_id}/publish", headers=auth_headers)
    assert pub.status_code == 200, pub.text
    assert _workflow_row(wf_id)["status"] == "published"


def test_route_ownerless_worker_held_workflow_is_resolvable_by_the_teacher(
        client, auth_headers, credential_gate):
    """#1597: owner = COALESCE(worker owner, workflow owner). A worker with no owner used to
    leave the held row with NO owner ⇒ nobody (but an admin) could open its connections
    and every binding read ``owner_changed`` — a dead end at ``tested``. The teacher now
    owns the row, so the 409's resolution ("bind a connection") is actionable by them."""
    from services.api.app import _store

    sid, worker_id = _seed_session(), _seed_worker(display_name="An Vô Chủ")
    with _store._conn() as c:
        _store._exec(c, "UPDATE workers SET owner_sub = NULL WHERE worker_id = %s",
                     (worker_id,))
    r = client.post(f"/teach/{sid}/activate",
                    json={"workflow_name": "WF vô chủ", "schedule_mode": "manual",
                          "worker_id": worker_id}, headers=auth_headers)
    assert r.status_code == 409, r.text
    wf_id = r.json()["workflow_id"]
    assert _workflow_row(wf_id)["status"] == "tested"

    view = client.get(f"/mcp/credentials/workflows/{wf_id}", headers=auth_headers)
    assert view.status_code == 200, view.text
    assert view.json()["owner_sub"] == OWNER
