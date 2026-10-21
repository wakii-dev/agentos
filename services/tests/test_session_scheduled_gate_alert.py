"""Pins for the scheduled (Autopilot) session-gate owner alert — 2026-07-27 batch.

The scheduled lane refuses a firing BEFORE ``store.create_run``, so a refusal creates no
run row: without an alert the failure is completely invisible. The batch added that alert;
these pin the four properties that make it safe, none of which had any coverage:

1. only OWNER-ACTIONABLE rows are alerted (a ``retry`` row is infra degradation);
2. it is bounded — this lane fires on CRON, so the same dead session must not alert on
   every tick (senior review: a 5-minute schedule would send ~288 messages a day);
3. an alert failure can never mask the refusal;
4. the alert names the workflow the OWNER recognises, not the internal definition id.

No database: the gate is exercised with doubles for the producer it delegates to.
"""
from __future__ import annotations

import pytest

from services.runtime import session_scheduled_gate as gate
from services.runtime.session_probe_types import (
    EvidenceKind,
    ProbeReason,
    TargetSource,
    make_outcome,
)
from services.runtime.session_run_gate import SESSION_EXPIRED
from services.runtime.session_run_outcome import RecommendedAction, run_session_outcome

_TENANT = "fptshop"
_WF_ID = "wf_951b733d8617"


def _row(session_key: str, reason: ProbeReason, *, evidence=EvidenceKind.METADATA):
    return run_session_outcome(
        make_outcome(
            session_key,
            reason=reason,
            target_source=TargetSource.CATALOG,
            evidence_kind=evidence,
        )
    )


class _Verdict:
    """The shape ``evaluate_session_gate`` returns for a refusal."""

    code = SESSION_EXPIRED

    def __init__(self, rows):
        self.blocking = tuple(rows)

    @property
    def blocked(self) -> bool:
        return bool(self.blocking)

    def payload(self):
        return [row.model_dump(mode="json") for row in self.blocking]


@pytest.fixture(autouse=True)
def _clean_suppression_state(monkeypatch):
    # These pins exercise the per-process (degraded, no-Redis) window; the shared Redis
    # window (TD-0141) is pinned in test_session_scheduled_gate_shared_suppression.py.
    monkeypatch.setattr(gate, "_suppression_client", lambda: None)
    gate._alerted_at.clear()
    yield
    gate._alerted_at.clear()


@pytest.fixture
def sent(monkeypatch):
    """Capture what the gate would send, and stub the producer it delegates to."""
    calls: list[dict] = []

    def _alert(dead, *, workflow_name):
        calls.append({"dead": dead, "workflow_name": workflow_name})

    monkeypatch.setattr("services.runtime.session_gate.alert_sessions_dead", _alert)
    monkeypatch.setattr(
        "services.runtime.session_reconcile.session_owner",
        lambda vault, key, tenant_id: "owner@example.com",
    )
    monkeypatch.setattr(
        "services.runtime.session_run_gate.required_session_keys",
        lambda store, inputs, defn, *, tenant_id: {"sess_a"},
    )
    return calls


async def _fire(monkeypatch, rows, *, definition=None):
    """Run the gate once against a refusing verdict; returns the raised error."""
    from temporalio.exceptions import ApplicationError

    async def _evaluate(vault, keys, *, tenant_id, lane):
        return _Verdict(rows)

    monkeypatch.setattr(
        "services.runtime.session_run_gate.evaluate_session_gate", _evaluate
    )
    with pytest.raises(ApplicationError) as err:
        await gate.assert_scheduled_sessions_live(
            object(),
            definition if definition is not None else {},
            {},
            tenant_id=_TENANT,
            workflow_def_id=_WF_ID,
            vault=object(),
        )
    return err.value


@pytest.mark.asyncio
async def test_a_refused_firing_alerts_the_owner_and_still_raises(monkeypatch, sent):
    error = await _fire(monkeypatch, [_row("sess_a", ProbeReason.EXPIRED)])

    assert len(sent) == 1
    assert sent[0]["dead"] == [
        {"session_key": "sess_a", "reason": "expired", "owner": "owner@example.com"}
    ]
    assert SESSION_EXPIRED in str(error)
    assert error.non_retryable is True


@pytest.mark.asyncio
async def test_an_infra_retry_row_is_refused_but_never_alerted(monkeypatch, sent):
    rows = [_row("sess_a", ProbeReason.PROBE_UNAVAILABLE, evidence=EvidenceKind.INFRA)]
    assert rows[0].recommended_action is RecommendedAction.RETRY

    await _fire(monkeypatch, rows)

    assert sent == [], "a browser-pool outage must not page the session owner"


@pytest.mark.asyncio
async def test_cron_cadence_is_bounded_to_one_alert_per_window(monkeypatch, sent):
    """The refusal repeats on every tick; the ALERT must not."""
    rows = [_row("sess_a", ProbeReason.EXPIRED)]

    for _ in range(5):
        await _fire(monkeypatch, rows)

    assert len(sent) == 1, "a cron-driven lane must not re-alert on every firing"

    # …and the window really is a window: once it lapses, the owner is told again.
    monkeypatch.setattr(gate, "_ALERT_SUPPRESSION_SECONDS", 0.0)
    await _fire(monkeypatch, rows)
    assert len(sent) == 2


@pytest.mark.asyncio
async def test_a_different_session_or_reason_is_not_suppressed(monkeypatch, sent):
    await _fire(monkeypatch, [_row("sess_a", ProbeReason.EXPIRED)])
    await _fire(monkeypatch, [_row("sess_b", ProbeReason.EXPIRED)])
    await _fire(monkeypatch, [_row("sess_a", ProbeReason.REVOKED)])

    assert len(sent) == 3, "suppression is per (workflow, session, reason), not global"


@pytest.mark.asyncio
async def test_a_failing_alert_cannot_mask_the_refusal(monkeypatch, sent):
    def _boom(dead, *, workflow_name):
        raise RuntimeError("FPTChat down")

    monkeypatch.setattr("services.runtime.session_gate.alert_sessions_dead", _boom)

    error = await _fire(monkeypatch, [_row("sess_a", ProbeReason.EXPIRED)])

    assert SESSION_EXPIRED in str(error)
    assert gate._alerted_at == {}, "a failed alert must retry on the next firing, not be "\
                                   "suppressed for a whole window"


@pytest.mark.asyncio
async def test_the_alert_names_the_workflow_the_owner_recognises(monkeypatch, sent):
    await _fire(
        monkeypatch,
        [_row("sess_a", ProbeReason.EXPIRED)],
        definition={"name": "KhangVD4 test check doanh thu"},
    )
    assert sent[0]["workflow_name"] == "KhangVD4 test check doanh thu"


@pytest.mark.asyncio
async def test_the_label_falls_back_to_the_definition_id(monkeypatch, sent):
    await _fire(monkeypatch, [_row("sess_a", ProbeReason.EXPIRED)], definition={})
    assert sent[0]["workflow_name"] == _WF_ID


@pytest.mark.asyncio
async def test_a_passing_verdict_neither_alerts_nor_raises(monkeypatch, sent):
    class _Pass:
        blocked = False
        code = None
        blocking: list = []

    async def _evaluate(vault, keys, *, tenant_id, lane):
        return _Pass()

    monkeypatch.setattr(
        "services.runtime.session_run_gate.evaluate_session_gate", _evaluate
    )
    await gate.assert_scheduled_sessions_live(
        object(), {}, {}, tenant_id=_TENANT, workflow_def_id=_WF_ID, vault=object()
    )
    assert sent == []


def test_the_suppression_table_stays_bounded():
    """A long-lived worker must not accumulate fingerprints without limit."""
    gate._remember_alerts(
        [(f"wf_{i}", f"sess_{i}", "EXPIRED") for i in range(gate._ALERT_TRACKING_CAP + 40)],
        now=1.0,
    )
    assert len(gate._alerted_at) <= gate._ALERT_TRACKING_CAP


@pytest.mark.asyncio
async def test_no_required_session_means_no_gate_work(monkeypatch, sent):
    monkeypatch.setattr(
        "services.runtime.session_run_gate.required_session_keys",
        lambda store, inputs, defn, *, tenant_id: set(),
    )

    async def _explode(*a, **k):  # pragma: no cover - must never be reached
        raise AssertionError("the producer must not be called without required keys")

    monkeypatch.setattr(
        "services.runtime.session_run_gate.evaluate_session_gate", _explode
    )
    await gate.assert_scheduled_sessions_live(
        object(), {}, {}, tenant_id=_TENANT, workflow_def_id=_WF_ID, vault=object()
    )
    assert sent == []


# ── TD-0124: owner enrichment (a BLOCKING vault read) must run OFF the event loop ──

@pytest.mark.asyncio
async def test_owner_resolution_runs_off_the_event_loop(monkeypatch):
    """TD-0124: ``session_owner`` (a sync ``vault.read_meta`` DB read) used to be
    evaluated in the list-comprehension that BUILT the ``asyncio.to_thread`` argument —
    so it ran on the EVENT-LOOP thread. The fix resolves owners INSIDE the thread; this
    pins that the resolution executes on a NON-main thread AND still enriches the alert."""
    import threading

    main_thread = threading.current_thread()
    seen: dict = {}
    captured: list = []

    def _owner(vault, key, tenant_id):
        seen["thread"] = threading.current_thread()
        return "owner@example.com"

    monkeypatch.setattr("services.runtime.session_reconcile.session_owner", _owner)
    monkeypatch.setattr(
        "services.runtime.session_gate.alert_sessions_dead",
        lambda dead, *, workflow_name: captured.append(dead),
    )
    monkeypatch.setattr(
        "services.runtime.session_run_gate.required_session_keys",
        lambda store, inputs, defn, *, tenant_id: {"sess_a"},
    )

    await _fire(monkeypatch, [_row("sess_a", ProbeReason.EXPIRED)])

    # Enrichment resolved — the owner flowed into the alert payload …
    assert captured and captured[0][0]["owner"] == "owner@example.com"
    # … and it happened OFF the event-loop (main) thread (the TD-0124 fix).
    assert seen.get("thread") is not None
    assert seen["thread"] is not main_thread


def test_resolve_and_alert_dead_sessions_enriches_owner(monkeypatch):
    """TD-0124: the shared helper both gate lanes hand to ``asyncio.to_thread`` resolves
    each row's owner and passes the enriched payload to ``alert_sessions_dead`` — a
    synchronous unit that runs entirely in the worker thread."""
    from services.runtime import session_gate

    captured: list = []
    monkeypatch.setattr(
        "services.runtime.session_reconcile.session_owner",
        lambda vault, key, tenant_id: f"owner-of-{key}",
    )
    monkeypatch.setattr(
        session_gate, "alert_sessions_dead",
        lambda dead, *, workflow_name: captured.append({"dead": dead, "wf": workflow_name}),
    )
    rows = [_row("sess_a", ProbeReason.EXPIRED), _row("sess_b", ProbeReason.REVOKED)]

    session_gate.resolve_and_alert_dead_sessions(
        object(), rows, tenant_id=_TENANT, workflow_name="My Flow")

    assert captured == [{
        "dead": [
            {"session_key": "sess_a", "reason": "expired", "owner": "owner-of-sess_a"},
            {"session_key": "sess_b", "reason": "revoked", "owner": "owner-of-sess_b"},
        ],
        "wf": "My Flow",
    }]
