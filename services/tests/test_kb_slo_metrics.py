"""SLO metrics for the KB turn (spec enterprise-scale-25k R-1/R-2/R-4, R-14 / T-8).

Asserts the three properties the SLO instrumentation promises, mirroring the R-10
observability test style (``prometheus_client.REGISTRY.get_sample_value``):

1. **Instrumented** — the first-frame / full-turn / error recorders (and the
   :class:`KbTurnTimer` the route uses) move the right series.
2. **Bounded cardinality** — labels are exactly {tenant,tier} / {tenant,code}; an
   unknown tenant or tier folds to ``other`` (never the raw value), so a malformed
   token can never grow the series space; no PII/high-cardinality label leaks.
3. **Exposed** — the families register on the default registry (== what /metrics
   scrapes).
"""
from __future__ import annotations

import pytest
from prometheus_client import REGISTRY

from services.runtime.knowledge import metrics as m


def _count(name: str, labels: dict[str, str]) -> float:
    val = REGISTRY.get_sample_value(name, labels)
    return val if val is not None else 0.0


# ── 1. Instrumented ──────────────────────────────────────────────────────────

class TestRecorders:
    def test_record_first_frame_moves_histogram(self):
        lbl = {"tenant": "fptshop", "tier": "T1_faq"}
        before = _count("agentops_kb_first_frame_seconds_count", lbl)
        m.record_first_frame("fptshop", "T1_faq", 0.3)
        assert _count("agentops_kb_first_frame_seconds_count", lbl) == before + 1

    def test_record_turn_moves_histogram(self):
        lbl = {"tenant": "long_chau", "tier": "T2"}
        before = _count("agentops_kb_turn_seconds_count", lbl)
        m.record_turn("long_chau", "T2", 5.0)
        assert _count("agentops_kb_turn_seconds_count", lbl) == before + 1

    def test_record_turn_error_increments_counter(self):
        lbl = {"tenant": "fptshop", "code": "STREAM_FAILED"}
        before = _count("agentops_kb_turn_errors_total", lbl)
        m.record_turn_error("fptshop", "STREAM_FAILED")
        assert _count("agentops_kb_turn_errors_total", lbl) == before + 1

    def test_negative_elapsed_clamped_to_zero(self):
        # A clock skew must never record a negative latency (histogram would reject).
        m.record_turn("fptshop", "T1_faq", -3.0)  # must not raise


# ── 2. Bounded cardinality ───────────────────────────────────────────────────

class TestBoundedLabels:
    def test_unknown_tenant_folds_to_other(self):
        lbl = {"tenant": "other", "tier": "T2"}
        before = _count("agentops_kb_turn_seconds_count", lbl)
        m.record_turn("acme-evil-corp", "T2", 1.0)  # not a known chain
        assert _count("agentops_kb_turn_seconds_count", lbl) == before + 1

    def test_none_tenant_folds_to_other(self):
        lbl = {"tenant": "other", "code": "X"}
        before = _count("agentops_kb_turn_errors_total", lbl)
        m.record_turn_error(None, "X")
        assert _count("agentops_kb_turn_errors_total", lbl) == before + 1

    def test_unknown_tier_folds_to_other(self):
        lbl = {"tenant": "fptshop", "tier": "other"}
        before = _count("agentops_kb_first_frame_seconds_count", lbl)
        m.record_first_frame("fptshop", "NOT_A_REAL_TIER", 0.1)
        assert _count("agentops_kb_first_frame_seconds_count", lbl) == before + 1

    def test_known_tenants_match_the_canonical_chain_set(self):
        # Mirrors migrations.teams_tenant_backfill._VALID_CHAINS / tenant_registry.
        assert m.KNOWN_TENANTS == ("fptshop", "long_chau")

    _FORBIDDEN = {"user", "user_sub", "question", "conversation_id", "turn_id",
                  "query", "text", "message"}

    @pytest.mark.parametrize("metric, expected", [
        (m.FIRST_FRAME_LATENCY, {"tenant", "tier"}),
        (m.TURN_LATENCY, {"tenant", "tier"}),
        (m.TURN_ERRORS, {"tenant", "code"}),
    ])
    def test_label_set_is_exactly_bounded(self, metric, expected):
        labels = set(metric._labelnames)
        assert labels == expected
        assert not (labels & self._FORBIDDEN), (
            f"{metric._name} leaks a high-cardinality/PII label: {labels & self._FORBIDDEN}")


# ── 3. KbTurnTimer (the Stage-2 route wiring handle) ─────────────────────────

class TestKbTurnTimer:
    def test_finish_records_first_frame_and_turn_with_resolved_tier(self):
        ff = {"tenant": "fptshop", "tier": "T2"}
        tt = {"tenant": "fptshop", "tier": "T2"}
        ff0 = _count("agentops_kb_first_frame_seconds_count", ff)
        tt0 = _count("agentops_kb_turn_seconds_count", tt)
        timer = m.KbTurnTimer("fptshop")
        timer.mark_first_frame()
        timer.mark_first_frame()  # idempotent — records the FIRST frame only
        timer.finish("T2")
        assert _count("agentops_kb_first_frame_seconds_count", ff) == ff0 + 1
        assert _count("agentops_kb_turn_seconds_count", tt) == tt0 + 1

    def test_finish_without_first_frame_records_turn_only(self):
        ff = {"tenant": "long_chau", "tier": "S_scope"}
        tt = {"tenant": "long_chau", "tier": "S_scope"}
        ff0 = _count("agentops_kb_first_frame_seconds_count", ff)
        tt0 = _count("agentops_kb_turn_seconds_count", tt)
        timer = m.KbTurnTimer("long_chau")
        timer.finish("S_scope")  # never saw a first frame (e.g. immediate refusal)
        assert _count("agentops_kb_first_frame_seconds_count", ff) == ff0  # unchanged
        assert _count("agentops_kb_turn_seconds_count", tt) == tt0 + 1

    def test_error_increments_error_counter_only(self):
        err = {"tenant": "fptshop", "code": "STREAM_FAILED"}
        e0 = _count("agentops_kb_turn_errors_total", err)
        timer = m.KbTurnTimer("fptshop")
        timer.mark_first_frame()
        timer.error("STREAM_FAILED")
        assert _count("agentops_kb_turn_errors_total", err) == e0 + 1

    def test_timer_bounds_unknown_tenant(self):
        tt = {"tenant": "other", "tier": "T2_cache"}
        t0 = _count("agentops_kb_turn_seconds_count", tt)
        m.KbTurnTimer("mystery").finish("T2_cache")
        assert _count("agentops_kb_turn_seconds_count", tt) == t0 + 1


# ── 4. Exposed on the default registry (== /metrics) ─────────────────────────

def test_families_present_on_default_registry():
    names = {fam.name for fam in REGISTRY.collect()}
    for family in ("agentops_kb_first_frame_seconds", "agentops_kb_turn_seconds",
                   "agentops_kb_turn_errors"):
        assert family in names, f"{family} not exposed on default registry"
