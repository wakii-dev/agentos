"""TD-0163: record-confirm probes a REUSED (``body.session_ref``) login capture for
liveness BEFORE recording against it.

``recording_start`` now calls ``ensure_reused_session_alive`` on the reused session, which
reuses the ONE keyed probe producer (``session_outcome.probe_session_outcome_for_key``). A
DEAD/expired/revoked verdict FAILS LOUD (HTTP 409, clear reason) instead of silently
recording against a logged-out portal; an UNKNOWN verdict (probe infra unavailable)
DEGRADES to resolvable so an infra hiccup never blocks interactive teaching.

(E2E with a live portal + a real expired session = PENDING human verify — see TD-0163.)
"""
from __future__ import annotations

import pytest
from fastapi import HTTPException

from services.api._recording_shared import ensure_reused_session_alive
from services.runtime.session_probe_types import (
    EvidenceKind,
    ProbeReason,
    ProbeStatus,
    TargetSource,
    make_outcome,
)


def _outcome(reason, *, ts=TargetSource.CAPTURED, ev=EvidenceKind.METADATA):
    return make_outcome("sess_x", reason=reason, target_source=ts, evidence_kind=ev)


def _patch_probe(monkeypatch, outcome):
    async def _fake(vault, key, *, tenant_id=None, **kw):
        return outcome

    # ensure_reused_session_alive imports the producer from session_outcome at call time,
    # so patching the source-module attribute is what it resolves.
    monkeypatch.setattr(
        "services.runtime.session_outcome.probe_session_outcome_for_key", _fake
    )


@pytest.mark.asyncio
async def test_expired_session_blocks_record_confirm(monkeypatch):
    _patch_probe(monkeypatch, _outcome(ProbeReason.EXPIRED))
    with pytest.raises(HTTPException) as ei:
        await ensure_reused_session_alive(object(), "sess_x", tenant_id="fptshop")
    assert ei.value.status_code == 409
    assert ei.value.detail["error"] == "SESSION_NOT_ALIVE"
    assert ei.value.detail["reason"] == "EXPIRED"


@pytest.mark.asyncio
async def test_revoked_session_blocks_record_confirm(monkeypatch):
    _patch_probe(monkeypatch, _outcome(ProbeReason.REVOKED))
    with pytest.raises(HTTPException) as ei:
        await ensure_reused_session_alive(object(), "sess_x", tenant_id="fptshop")
    assert ei.value.status_code == 409
    assert ei.value.detail["reason"] == "REVOKED"


@pytest.mark.asyncio
async def test_auth_required_session_blocks_record_confirm(monkeypatch):
    # A live login-bounce verdict (dead/AUTH_REQUIRED) must also fail loud.
    _patch_probe(monkeypatch, _outcome(ProbeReason.AUTH_REQUIRED, ev=EvidenceKind.AUTH_URL))
    with pytest.raises(HTTPException) as ei:
        await ensure_reused_session_alive(object(), "sess_x", tenant_id="fptshop")
    assert ei.value.detail["reason"] == "AUTH_REQUIRED"


@pytest.mark.asyncio
async def test_alive_session_proceeds(monkeypatch):
    _patch_probe(monkeypatch, _outcome(ProbeReason.VERIFIED, ev=EvidenceKind.SUCCESS_PATTERN))
    out = await ensure_reused_session_alive(object(), "sess_x", tenant_id="fptshop")
    assert out.is_alive


@pytest.mark.asyncio
async def test_unknown_session_degrades_to_resolvable(monkeypatch):
    # Probe infra unavailable → UNKNOWN → teaching proceeds (no raise); the downstream
    # test-run / replay liveness gate remains the backstop.
    _patch_probe(
        monkeypatch,
        _outcome(ProbeReason.PROBE_UNAVAILABLE, ts=TargetSource.NONE, ev=EvidenceKind.INFRA),
    )
    out = await ensure_reused_session_alive(object(), "sess_x", tenant_id="fptshop")
    assert out.status is ProbeStatus.UNKNOWN
