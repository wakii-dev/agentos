"""Unit tests for the composite bottleneck scorer (R-01..R-04).

Pure-compute — no DB. Proves deterministic ranking, min-max normalization, the
low_confidence flag on thin samples, and each signal's aggregation contract.
"""
from __future__ import annotations

from services.runtime.analytics.bottleneck_scorer import (
    BottleneckRow,
    DEFAULT_WEIGHTS,
    SignalWeights,
    aggregate_blocked,
    aggregate_escalations,
    aggregate_gates,
    aggregate_handoffs,
    aggregate_retries,
    rank_bottlenecks,
)


# ── R-02 gate wait ────────────────────────────────────────────────────────────
def test_aggregate_gates_percentiles_and_pending():
    samples = [
        {"approver_role": "finance.approver", "step_id": "gate_a", "run_id": "r1",
         "approval_id": "a1", "status": "approved", "created_at": None,
         "decided_at": "2026-05-01T00:00:00+00:00", "wait_ms": 1000.0},
        {"approver_role": "finance.approver", "step_id": "gate_a", "run_id": "r2",
         "approval_id": "a2", "status": "approved", "created_at": None,
         "decided_at": "2026-05-01T00:00:00+00:00", "wait_ms": 3000.0},
        {"approver_role": "finance.approver", "step_id": "gate_a", "run_id": "r3",
         "approval_id": "a3", "status": "pending", "created_at": None,
         "decided_at": None, "wait_ms": None},
    ]
    rows = aggregate_gates(samples)
    assert len(rows) == 1
    g = rows[0]
    assert g.kind == "gate"
    assert g.ref == "finance.approver::gate_a"
    assert g.p50_wait_ms == 2000.0  # linear interp midpoint
    assert g.max_wait_ms == 3000.0
    assert g.pending_n == 1
    assert g.sample_n == 2  # decided count
    assert g.evidence  # at least one evidence ref


# ── R-03 escalation density ──────────────────────────────────────────────────
def test_aggregate_escalations_density_and_reasons():
    rows = [
        {"policy_name": "p", "worker_id": "ag1", "effect": "escalate",
         "reason": "low confidence", "run_id": "r1", "invocation_id": "i1", "step_id": "s"},
        {"policy_name": "p", "worker_id": "ag1", "effect": "allow",
         "reason": "", "run_id": "r2", "invocation_id": "i2", "step_id": "s"},
        {"policy_name": "p", "worker_id": "ag1", "effect": "require_human",
         "reason": "amount over threshold", "run_id": "r3", "invocation_id": "i3", "step_id": "s"},
    ]
    out = aggregate_escalations(rows)
    assert len(out) == 1
    a = out[0]
    assert a.kind == "worker"
    assert abs(a.escalation_density - (2 / 3)) < 1e-9
    assert a.sample_n == 3
    assert "low confidence" in a.top_reasons


# ── R-04 retry rate ───────────────────────────────────────────────────────────
def test_aggregate_retries_groups_by_correlation():
    rows = [
        # group 1: max attempt 2 → retried
        {"worker_id": "ag", "step_id": "s1", "run_id": "r1", "correlation_id": "c1",
         "attempt": 1, "error_code": "TIMEOUT"},
        {"worker_id": "ag", "step_id": "s1", "run_id": "r1", "correlation_id": "c1",
         "attempt": 2, "error_code": "TIMEOUT"},
        # group 2: single attempt → not retried
        {"worker_id": "ag", "step_id": "s1", "run_id": "r2", "correlation_id": "c2",
         "attempt": 1, "error_code": ""},
    ]
    out = aggregate_retries(rows)
    assert len(out) == 1
    s = out[0]
    assert s.kind == "step"
    assert s.retry_rate == 0.5
    assert s.sample_n == 2  # two attempt-groups
    assert s.dominant_error_code == "TIMEOUT"


# ── R-04 blocked blast radius ─────────────────────────────────────────────────
def test_aggregate_blocked_blast_radius():
    rows = [
        {"run_id": "r1", "step_id": "down_a", "status": "blocked",
         "error": "blocked by upstream failure: origin_x"},
        {"run_id": "r1", "step_id": "down_b", "status": "blocked",
         "error": "blocked by upstream failure: origin_x"},
        {"run_id": "r1", "step_id": "ok", "status": "succeeded", "error": ""},
    ]
    blocked = aggregate_blocked(rows)
    assert blocked["origin_x"]["radius"] == 2
    assert len(blocked["origin_x"]["evidence"]) == 2


# ── R-04 handoff friction ─────────────────────────────────────────────────────
def test_aggregate_handoffs_failure_rate():
    rows = [
        {"from_worker_id": "a", "to_worker_id": "b", "status": "failed",
         "created_at": None, "run_id": "r1"},
        {"from_worker_id": "a", "to_worker_id": "b", "status": "completed",
         "created_at": None, "run_id": "r2"},
    ]
    out = aggregate_handoffs(rows)
    assert len(out) == 1
    assert out[0].handoff_failure_rate == 0.5
    assert out[0].ref == "a->b"


# ── R-01 deterministic ranking + low_confidence ──────────────────────────────
def test_rank_is_deterministic_and_flags_low_confidence():
    rows = [
        BottleneckRow(kind="gate", ref="g_low", label="g_low",
                      p95_wait_ms=1000.0, sample_n=10),
        BottleneckRow(kind="gate", ref="g_high", label="g_high",
                      p95_wait_ms=9000.0, sample_n=2),  # thin sample
        BottleneckRow(kind="worker", ref="ag", label="ag",
                      escalation_density=0.9, sample_n=20),
    ]
    ranked = rank_bottlenecks(rows, weights=DEFAULT_WEIGHTS, min_sample=5)
    # highest p95 gate has the biggest wait contribution (w_wait dominates).
    assert ranked[0].ref == "g_high"
    assert ranked[0].rank == 1
    # the thin-sample row is flagged but kept (not hidden).
    assert ranked[0].low_confidence is True
    assert any(r.ref == "g_low" for r in ranked)
    # re-ranking the same input yields the identical order (determinism).
    again = rank_bottlenecks(list(rows), weights=DEFAULT_WEIGHTS, min_sample=5)
    assert [r.ref for r in again] == [r.ref for r in ranked]


def test_signal_weights_normalize():
    w = SignalWeights(wait=2, escalation=1, retry=1, blocked=0).normalized()
    assert abs((w.wait + w.escalation + w.retry + w.blocked) - 1.0) < 1e-9
    assert abs(w.wait - 0.5) < 1e-9


def test_constant_signal_does_not_differentiate():
    # Two rows with identical p95 → min-max maps both to 0 (no spurious split).
    rows = [
        BottleneckRow(kind="gate", ref="a", label="a", p95_wait_ms=5.0, sample_n=10),
        BottleneckRow(kind="gate", ref="b", label="b", p95_wait_ms=5.0, sample_n=10),
    ]
    ranked = rank_bottlenecks(rows, weights=DEFAULT_WEIGHTS, min_sample=5)
    assert ranked[0].composite == ranked[1].composite == 0.0
    # tie-break is deterministic by (kind, ref) → 'a' before 'b'.
    assert [r.ref for r in ranked] == ["a", "b"]
