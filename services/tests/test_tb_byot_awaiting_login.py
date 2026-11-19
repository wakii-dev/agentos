"""BYOT O-5 — "no session of your own" is a RESOLVABLE stop, never a fallback.

Spec: ``docs/specs/v3-teach-byot.html`` O-5. Covers the second half of the outcome:
when the person a run acts for has no usable login session, the shift stops with the
code ``awaiting_login`` naming the system + address to log in to — and never quietly
continues on somebody else's session.

Boundary under test (rules.md §8.5) — the SAME value is traced across all four hops:

    API 403 detail  →  RuntimeSessionError  →  BrowserWorker job result
                    →  the step's SessionNotBoundError(code='awaiting_login')

so a field renamed on one side fails here instead of at run time. Red when reverted:
drop the mapping anywhere along the chain and the hint arrives as ``None``.
"""
from __future__ import annotations

import asyncio

import pytest

from services.runtime.runtime_session_client import RuntimeSessionError
from services.runtime.session_runner_gate import (
    AWAITING_LOGIN_CODE,
    NOT_OWNED_ERROR,
    RUN_ACTOR_INPUT_KEY,
    is_awaiting_login,
    raise_awaiting_login,
    resolve_run_actor,
    session_unavailable_result,
)

_ALICE = "finance.lead"
_BOB = "finance.operator"
_PORTAL = "report_frt"
_LOGIN_URL = "https://report.frt.vn/login"


# ── who the run acts for (both ctx shapes) ───────────────────────────────────

@pytest.mark.parametrize("ctx,expected", [
    ({"inputs": {"initiator": _BOB}}, _BOB),
    ({"inputs": {"_inputs": {"initiator": _BOB}}}, _BOB),
    ({"inputs": {RUN_ACTOR_INPUT_KEY: _ALICE, "initiator": _BOB}}, _ALICE),
    ({"inputs": {"_inputs": {RUN_ACTOR_INPUT_KEY: _ALICE}}}, _ALICE),
    ({"inputs": {"initiator": "scheduler"}}, None),
    ({"inputs": {}}, None),
    ({}, None),
])
def test_resolve_run_actor(ctx, expected):
    """In-process executor and Temporal worker ctx shapes both resolve; the explicit
    stamp wins over ``initiator``; the scheduler sentinel is not a person."""
    assert resolve_run_actor(ctx) == expected


# ── the 4-hop boundary ───────────────────────────────────────────────────────

def test_job_result_carries_the_resolution_hint():
    exc = RuntimeSessionError(403, NOT_OWNED_ERROR,
                              resolution_code=AWAITING_LOGIN_CODE,
                              source_system=_PORTAL, target_url=_LOGIN_URL)
    result = session_unavailable_result("rec_1", exc)
    assert result == {
        "job_id": "rec_1", "ok": False, "mode": "recording",
        "error": "session unavailable", "code": NOT_OWNED_ERROR,
        "resolution_code": AWAITING_LOGIN_CODE,
        "source_system": _PORTAL, "target_url": _LOGIN_URL,
    }


def test_job_result_keeps_the_legacy_error_literal():
    """``recording_fetch`` matches on this literal for the generic bind-a-session CTA —
    the new keys must be ADDITIVE, not a rename."""
    result = session_unavailable_result("rec_2", RuntimeSessionError(404, "SESSION_NOT_FOUND"))
    assert result["error"] == "session unavailable"
    assert result["resolution_code"] is None


def test_raise_awaiting_login_is_deterministic_and_actionable():
    from services.runtime.operations.base import SessionNotBoundError

    with pytest.raises(SessionNotBoundError) as caught:
        raise_awaiting_login(on_behalf_of=_BOB, source_system=_PORTAL,
                             target_url=_LOGIN_URL, worker_id="an_ngan",
                             recording_id="rec_9", session_key="sess_alice")
    exc = caught.value
    assert is_awaiting_login(exc)
    assert exc.code == AWAITING_LOGIN_CODE
    assert exc.source_system == _PORTAL and exc.target_url == _LOGIN_URL
    assert exc.on_behalf_of == _BOB and exc.session_key == "sess_alice"
    # The person reads their name, the system and the address — the whole point of resolvable.
    assert _BOB in exc.user_message and _PORTAL in exc.user_message
    assert _LOGIN_URL in exc.user_message
    # #2327 H-27: str(exc) is what Temporal logs — the person only as an opaque handle.
    from services.runtime.operations.base import opaque_person
    assert _BOB not in str(exc) and opaque_person(_BOB) in str(exc)
    assert _PORTAL in str(exc) and _LOGIN_URL in str(exc)
    # Subclassing SessionNotBoundError is what makes the run fail FAST: workflow.py's
    # _is_deterministic_spec_error marks OperationError non_retryable.
    from services.runtime.operation_errors import OperationError
    assert isinstance(exc, OperationError)


def test_awaiting_login_detail_reads_the_portal_from_the_session_row():
    """The API's 403 body carries source_system + target_url so the runtime can name
    the portal. Uses a stub vault: the lookup contract is ``_read_meta``."""
    from services.runtime.session_runner_gate import awaiting_login_detail

    class _Vault:
        def _read_meta(self, key, *, tenant_id=None):
            assert (key, tenant_id) == ("sess_alice", "fptshop")
            return {"source_system": _PORTAL, "target_url": _LOGIN_URL}

    detail = awaiting_login_detail(_Vault(), "sess_alice", "fptshop", "denied")
    assert detail["error"] == NOT_OWNED_ERROR
    assert detail["code"] == AWAITING_LOGIN_CODE
    assert detail["source_system"] == _PORTAL and detail["target_url"] == _LOGIN_URL


def test_awaiting_login_detail_degrades_without_masking_the_refusal():
    """A metadata miss drops the hint but NEVER turns the 403 into a success."""
    from services.runtime.session_runner_gate import awaiting_login_detail

    class _Broken:
        def _read_meta(self, key, *, tenant_id=None):
            raise RuntimeError("db down")

    detail = awaiting_login_detail(_Broken(), "sess_x", "fptshop", "denied")
    assert detail["error"] == NOT_OWNED_ERROR and detail["source_system"] is None


# ── the replay activity: stop, do not fall back ──────────────────────────────

def _recording_ctx(initiator: str | None) -> dict:
    inputs: dict = {"_session_worker_map": {"sess_alice": "an_ngan"},
                    "_run_chain": "fptshop"}
    if initiator:
        inputs["initiator"] = initiator
    return {"inputs": inputs, "run_id": "run_1", "task_id": "task_1", "store": object()}


def test_recording_job_carries_the_run_actor():
    from services.runtime.activities.recording_fetch import _build_recording_job

    job = _build_recording_job(_recording_ctx(_BOB), "sess_alice", "rec_1", None)
    assert job.on_behalf_of == _BOB
    assert job.worker_id == "an_ngan" and job.tenant_id == "fptshop"


def test_recording_job_without_an_actor_is_not_widened():
    """A run that names nobody still builds a job — with ``on_behalf_of=None``, which
    the vault refuses. The refusal belongs at the ONE gate, not duplicated here."""
    from services.runtime.activities.recording_fetch import _build_recording_job

    job = _build_recording_job(_recording_ctx(None), "sess_alice", "rec_1", None)
    assert job.on_behalf_of is None


def test_replay_raises_awaiting_login_instead_of_using_another_session():
    """End of the chain: the worker reports a not-owned session and the step fails with
    ``awaiting_login`` + the portal — it does NOT retry, and does NOT fetch anything."""
    from services.runtime.activities.recording_fetch import fetch_via_recording
    from services.runtime.operations.base import SessionNotBoundError

    class _Worker:
        """Stands in for BrowserWorker: returns what ``session_unavailable_result``
        produces for a BYOT refusal (same mapper the real one calls)."""

        def __init__(self):
            self.calls = 0

        async def _handle(self, job):
            self.calls += 1
            return session_unavailable_result(job.job_id, RuntimeSessionError(
                403, NOT_OWNED_ERROR, resolution_code=AWAITING_LOGIN_CODE,
                source_system=_PORTAL, target_url=_LOGIN_URL))

    worker = _Worker()
    with pytest.raises(SessionNotBoundError) as caught:
        asyncio.run(fetch_via_recording(
            _recording_ctx(_BOB), session_key="sess_alice", recording_id="rec_1",
            _worker=worker))
    assert is_awaiting_login(caught.value)
    assert caught.value.source_system == _PORTAL
    assert caught.value.on_behalf_of == _BOB
    assert worker.calls == 1  # one attempt; no retry loop, no second identity tried


def test_other_replay_failures_keep_their_existing_classification():
    """Only the BYOT case becomes ``awaiting_login``. A missing binding / generic
    replay failure must keep its current behaviour (no regression for them)."""
    from services.runtime.activities.recording_fetch import fetch_via_recording
    from services.runtime.operations.base import SessionNotBoundError

    class _Worker:
        async def _handle(self, job):
            return session_unavailable_result(
                job.job_id, RuntimeSessionError(404, "SESSION_NOT_FOUND"))

    with pytest.raises(SessionNotBoundError) as caught:
        asyncio.run(fetch_via_recording(
            _recording_ctx(_BOB), session_key="sess_alice", recording_id="rec_1",
            _worker=_Worker()))
    assert not is_awaiting_login(caught.value)
    assert "bound login session" in str(caught.value)
