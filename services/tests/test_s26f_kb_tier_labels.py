"""TD-0283 / TD-0292 — the KB answer-tier label set is closed AND complete.

``knowledge.metrics.ANSWER_TIERS`` is the bounded label set for the KB cascade
metrics; an unlisted tier silently folds into ``tier="other"`` and loses its own
latency series. Every ``TIER_*`` constant the answer path can emit must be listed.
The R-25 conflict gate also counts each turn it blocks
(``agentos_kb_conflict_blocked_total``).
"""
from __future__ import annotations

from contextlib import contextmanager

from services.runtime.ai import kb_answer_frames
from services.runtime.knowledge import conflict_gate, metrics


def test_every_answer_frame_tier_is_a_known_metric_label():
    tiers = {
        name: value for name, value in vars(kb_answer_frames).items()
        if name.startswith("TIER_") and isinstance(value, str)
    }
    assert tiers, "kb_answer_frames exposes no TIER_* constants"
    missing = {name: value for name, value in tiers.items()
               if value not in metrics.ANSWER_TIERS}
    assert missing == {}, f"tiers folded into 'other': {missing}"


def test_clarify_and_ask_limit_keep_their_own_latency_series():
    for tier in (kb_answer_frames.TIER_CLARIFY, kb_answer_frames.TIER_ASK_LIMIT,
                 kb_answer_frames.TIER_GUARD_INPUT):
        assert metrics._safe_tier(tier) == tier


class _Cursor:
    def __init__(self, results):
        self._results = results
        self._last = []

    def execute(self, sql, _params):
        self._last = self._results["open" if "kb_conflict" in sql else "ready"]

    def fetchall(self):
        return self._last


class _Conn:
    def __init__(self, results):
        self._results = results

    @contextmanager
    def cursor(self):
        yield _Cursor(self._results)


def _blocked_count() -> float:
    return metrics.CONFLICT_BLOCKED_TOTAL._value.get()


def test_conflict_gate_block_increments_the_blocked_counter():
    conn = _Conn({
        "open": [{"id": 7, "kind": "date", "attribute": "rate", "detail": "",
                  "scope_id": None, "subject_a": "document:1", "subject_b": "document:2"}],
        "ready": [{"id": 1}, {"id": 2}],
    })
    before = _blocked_count()
    out = conflict_gate.blocking_conflicts(conn, "tenant-a", document_ids=[1])
    assert [row["conflict_id"] for row in out] == [7]
    assert _blocked_count() == before + 1


def test_conflict_gate_does_not_count_when_nothing_blocks():
    conn = _Conn({
        "open": [{"id": 7, "kind": "date", "attribute": "rate", "detail": "",
                  "scope_id": None, "subject_a": "document:1", "subject_b": "document:2"}],
        "ready": [{"id": 1}],  # one side retired → the pair no longer blocks
    })
    before = _blocked_count()
    assert conflict_gate.blocking_conflicts(conn, "tenant-a", document_ids=[1]) == []
    assert _blocked_count() == before
