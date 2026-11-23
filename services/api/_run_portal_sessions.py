"""Run start × portal sessions read as the RUNNER (HR-07b R-5, AD-8) — bind, gate, refuse.

A live fetch op whose capability has ``session_role == fetch.portal_api`` reads the
portal in its ``params.portal`` with the runner's OWN login session. The pick is one
function (``session_binding_resolver.own_portal_session_key`` via
``owner_portal_sessions``) used here at three moments of ``POST /runs``:

* the session gate (``_run_session_gate.assert_sessions_live``) adds the initiator's
  key to the keys it probes, and refuses ``SESSION_REQUIRED`` (409) naming the portal
  when the initiator has none — before any run row exists;
* ``bind_run_sessions`` binds that key to the portal's fetch worker, owner-authorized
  (the initiator IS the owner; never another person's session, not even for an admin);
* ``assert_required_sessions_bound`` counts the portal as resolved only when that key
  was bound for this run.

Also home of the ONE ``SESSION_REQUIRED`` refusal of the run door (moved out of
``_run_start_service`` to keep that module inside its LOC budget). Harness: **Context**
(which login a read uses) · **Security** (owner-only) · **Validation** (fail-loud 409).
"""
from __future__ import annotations

from typing import Any

from .errors import AppException, workflow_problem


def session_required_problem(workflow_id: str, source_systems: list[str]) -> AppException:
    """409 ``SESSION_REQUIRED`` — ``required_sessions`` lists the portals still missing."""
    return workflow_problem(
        "SESSION_REQUIRED",
        detail="Một hoặc nhiều phiên đăng nhập cổng cần thiết cho lượt chạy này chưa sẵn sàng.",
        detail_en="One or more portal login sessions required for this run are not available.",
        resolution="Mở trang Phiên đăng nhập, đăng nhập vào các cổng được liệt kê, rồi thử chạy lại.",
        resolution_en="Open the Sessions page, log in to the listed portals, then retry the run.",
        scope="run", phase="start",
        phase_label="Khởi chạy", phase_label_en="Run start",
        step_name="Kiểm tra phiên", step_name_en="Session check",
        step_task="Xác minh phiên đăng nhập cổng đã sẵn sàng.",
        step_task_en="Verify the portal login sessions are ready.",
        resource_id=workflow_id,
        extensions={"required_sessions": [{"source_system": s} for s in source_systems]},
    )


def _owner_sessions(store: Any, defn: Any, inputs: dict | None, *,
                    tenant_id: str | None, initiator: str | None) -> list[dict]:
    from ..runtime.session_binding_resolver import owner_portal_sessions

    return owner_portal_sessions(store, defn, inputs, tenant_id=tenant_id, owner=initiator)


def portal_gate_keys(store: Any, defn: Any, inputs: dict | None, *, tenant_id: str,
                     initiator: str | None, workflow_id: str) -> set[str]:
    """The initiator's portal session keys the session gate must probe; raises
    ``SESSION_REQUIRED`` naming every portal the initiator has no session of."""
    needs = _owner_sessions(store, defn, inputs, tenant_id=tenant_id, initiator=initiator)
    missing = [n["source_system"] for n in needs if not n["session_key"]]
    if missing:
        raise session_required_problem(workflow_id, missing)
    return {n["session_key"] for n in needs}


def bind_owner_portal_sessions(store: Any, vault: Any, defn: Any, inputs: dict | None, *,
                               initiator: str, tenant_id: str) -> dict[str, str]:
    """Bind the initiator's own session of each needed portal to its fetch worker;
    returns ``{session_key: worker_id}`` of what was bound."""
    bound: dict[str, str] = {}
    for need in _owner_sessions(store, defn, inputs, tenant_id=tenant_id,
                                initiator=initiator):
        key, worker_id = need["session_key"], need["worker_id"]
        if key and worker_id:
            vault.bind_worker(key, worker_id, bound_by=initiator)
            bound[key] = worker_id
    return bound


def bound_portal_sources(store: Any, defn: Any, inputs: dict | None, bound_keys: list[str],
                         *, tenant_id: str | None, initiator: str | None) -> set[str]:
    """Portals whose initiator-owned session key was bound for this run."""
    return {n["source_system"] for n in _owner_sessions(
        store, defn, inputs, tenant_id=tenant_id, initiator=initiator)
        if n["session_key"] and n["session_key"] in bound_keys}


__all__ = [
    "bind_owner_portal_sessions",
    "bound_portal_sources",
    "portal_gate_keys",
    "session_required_problem",
]
