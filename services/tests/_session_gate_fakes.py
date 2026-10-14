"""Shared test seam: declare the bound login sessions ALIVE for the session gate.

MR394 package 2B operation 3 put ONE typed session gate in front of every dispatch lane
(``POST /runs``, the scheduled firing and the Mode-B trial). ``unknown`` blocks like
``dead``, and a unit test has no real browser, so a test that is about something ELSE
(recording binding, service-session wiring, run-input shape) must state the liveness
premise explicitly instead of relying on a fail-open probe.

Use this ONE helper rather than re-stubbing the producer per test — it patches the single
door the gate resolves (``session_reconcile.probe_outcomes``), so it keeps working if the
producer's internals move.

    def test_something(monkeypatch):
        alive_sessions(monkeypatch)          # every probed key is alive/VERIFIED
        ...

Tests that assert the REFUSAL path must NOT use this (see
``test_session_gate_no_dispatch_pg.py``, which exercises the real producer against real
PostgreSQL rows).
"""
from __future__ import annotations

from services.runtime.session_probe_types import (
    EvidenceKind,
    ProbeOutcome,
    ProbeReason,
    TargetSource,
    make_outcome,
)


def alive_outcome(session_key: str) -> ProbeOutcome:
    """A VERIFIED outcome — the only shape that does not block a dispatch lane."""
    return make_outcome(
        session_key,
        reason=ProbeReason.VERIFIED,
        target_source=TargetSource.CATALOG,
        evidence_kind=EvidenceKind.SUCCESS_PATTERN,
    )


def alive_sessions(monkeypatch) -> list[list[str]]:
    """Patch the gate's producer door so every probed key answers ``alive/VERIFIED``.

    Returns a list that receives the key set of each gate evaluation, so a caller can
    assert WHICH sessions the lane actually verified.
    """
    from services.runtime import session_reconcile

    probed: list[list[str]] = []

    async def _probe_outcomes(vault, keys, *, tenant_id=None, browser=None):
        ordered = sorted({k for k in (keys or []) if k})
        probed.append(ordered)
        return {key: alive_outcome(key) for key in ordered}

    monkeypatch.setattr(session_reconcile, "probe_outcomes", _probe_outcomes)
    return probed
