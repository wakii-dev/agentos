"""Shared setup for the R-13 form-submit confirmation tests (spec mcp-enablement).

Builds on ``_de_support`` (the device suite's seeds) and the R-8 onboarding-style
recording of ``test_device_action_step``: a run whose definition names the submit
step, the recording it replays, the real ``edge_dispatch`` that queues the job,
and a lease so the job is on a machine — the state in which the machine asks.
"""
from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from services.runtime.activities import edge_dispatch as dispatch
from services.runtime.ai.device_step import ACTION_JOB_LEVEL
from services.runtime.devices import jobs as jobs_module
from services.tests._de_support import (
    OWNER, TENANT, VERSION_ID, WORKFLOW_ID, device_env, seed_device, seed_recording, seed_run,
)

FORM_REC = "rec_ppxform13"
STEP_ID = "act_ppx"
STEP_TITLE = "Tạo tài khoản PPX"
WORKFLOW_NAME = "Onboarding nhân sự mới"
FORM_STEPS: list[dict[str, Any]] = [
    {"seq": 0, "action": "navigate", "url": "https://ppx.example.test/accounts/new"},
    {"seq": 1, "action": "input", "value": "${full_name}",
     "selectors": [{"strategy": "aria-label", "value": "Họ tên"}]},
    {"seq": 2, "action": "input", "value": "${password}", "sensitive": True,
     "selectors": [{"strategy": "role-name", "value": "textbox|Mật khẩu"}]},
    {"seq": 3, "action": "click", "selectors": [{"strategy": "text", "value": "Tạo tài khoản"}]},
    {"seq": 4, "action": "read_text", "result_field": "account_id",
     "selectors": [{"strategy": "data-testid", "value": "ppx-account-id"}]},
]
DEFINITION = {"id": WORKFLOW_ID, "steps": [
    {"id": STEP_ID, "title": STEP_TITLE, "type": "activity", "activity": "edge_dispatch",
     "inputs": {"kind": "replay_web", "recording_id": FORM_REC}}]}
PARAMS = {"full_name": "Nguyễn Văn Thử", "password": "x"}


@pytest.fixture
def form_env(pg_store, monkeypatch):
    """Signing key configured, dispatch does not wait, workflow + recording seeded."""
    device_env(monkeypatch)
    monkeypatch.setattr(dispatch, "MAX_WAIT_SECONDS", 0)
    monkeypatch.setattr(dispatch, "POLL_INTERVAL_SECONDS", 0.01)
    now = pg_store._now()
    with pg_store._conn() as c:
        pg_store._exec(
            c, "INSERT INTO workflows (id, name, domain, status, tenant_id, owner_sub, "
            "created_by, definition_json, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (WORKFLOW_ID, WORKFLOW_NAME, "hr", "published", TENANT, OWNER, OWNER,
             pg_store._json(DEFINITION), now, now))
        pg_store._exec(
            c, "INSERT INTO workflow_versions (id, workflow_id, tenant_id, version, "
            "definition_json, published_by) VALUES (?,?,?,?,?,?)",
            (VERSION_ID, WORKFLOW_ID, TENANT, "1.0.0", pg_store._json(DEFINITION), OWNER))
        # effect NULL: an unclassified recording is a write (TD-0674, fail-closed).
        seed_recording(pg_store, c, recording_id=FORM_REC, steps=FORM_STEPS,
                       target_url="https://ppx.example.test/accounts/new", effect=None)
    return pg_store


def dispatch_form(pg_store, run_id: str, *, seed: bool = True, drop_level: bool = False) -> dict:
    """Seed the run, run the REAL ``edge_dispatch`` once (it queues and parks), and
    return the queued job's payload."""
    if seed:
        seed_run(pg_store, run_id=run_id, initiator=f"user:{OWNER}")
    ctx = {"store": pg_store, "run_id": run_id, "vars": {}, "inputs": {}}
    inputs = {"kind": "replay_web", "recording_id": FORM_REC, "step_id": STEP_ID,
              "level": ACTION_JOB_LEVEL, "expect": "result", "filename": "result.json",
              "content_type": "application/json", "_run_id": run_id,
              "dynamic_params": dict(PARAMS)}
    if drop_level:
        inputs.pop("level")
    with pytest.raises(dispatch.EdgeStepWaiting):
        asyncio.run(dispatch.edge_dispatch(ctx, **inputs))
    return job_payload(pg_store, run_id)


def job_payload(pg_store, run_id: str) -> dict:
    with pg_store._conn() as c:
        job = jobs_module.job_for_step(pg_store, c, run_id=run_id, step_id=STEP_ID)
    payload = job["payload"]
    return json.loads(payload) if isinstance(payload, str) else payload


def lease(pg_store, device_id: str) -> dict:
    with pg_store._conn() as c:
        job = jobs_module.lease_next(pg_store, c, device_id=device_id, lease_id="lease-1")
        c.commit()
    assert job is not None
    return job


def form_job_on_machine(pg_store, run_id: str, device_id: str | None = None) -> tuple[dict, str]:
    """``(job, device_id)`` — a dispatched form job leased to the owner's machine."""
    device_id = device_id or seed_device(pg_store)
    dispatch_form(pg_store, run_id)
    return lease(pg_store, device_id), device_id


def request_frame(job: dict, **overrides: Any) -> dict:
    """The ``approval_request`` the host raises (minus v/t/seq)."""
    payload = job["payload"] if isinstance(job["payload"], dict) else json.loads(job["payload"])
    frame = {"job_id": job["job_id"], "kind": "replay_web", "level": payload["level"],
             "effect": "write", "summary": "Gửi biểu mẫu PPX",
             "decision_hash": payload["confirm"]["summary_hash"]}
    frame.update(overrides)
    return frame


def seed_roles(username: str) -> list[str]:
    """The roles a seed user's token carries — what ``decide`` stores on a standing
    approval (``principal_roles=list(p.roles)``, TD-0676)."""
    from services.api.auth import SEED_USERS

    return list(SEED_USERS[username]["roles"])


def audit_events(pg_store, prefix: str = "edge.write.") -> list[str]:
    with pg_store._conn() as c:
        rows = pg_store._fetchall(
            c, "SELECT event_type FROM audit_events WHERE event_type LIKE ? ORDER BY id",
            (prefix + "%",))
    return [dict(r)["event_type"] for r in rows]


def confirmation_rows(pg_store, job_id: str | None = None) -> list[dict]:
    with pg_store._conn() as c:
        sql = "SELECT * FROM edge_write_confirmations"
        params: tuple = ()
        if job_id:
            sql += " WHERE job_id = ?"
            params = (job_id,)
        rows = pg_store._fetchall(c, sql + " ORDER BY created_at", params)
    return [dict(r) for r in rows]


__all__ = [
    "FORM_REC", "FORM_STEPS", "PARAMS", "STEP_ID", "STEP_TITLE", "WORKFLOW_NAME",
    "audit_events", "confirmation_rows", "dispatch_form", "form_env", "form_job_on_machine",
    "job_payload", "lease", "request_frame", "seed_roles",
]
