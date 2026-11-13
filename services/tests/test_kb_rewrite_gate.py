"""T-6 — the deterministic standalone gate + the rewrite cache (R-6).

Pure unit tests: the rewrite model is the ``kb_rewrite._complete`` seam and Redis
is a tiny in-memory double, so no DB / endpoint / network is touched. They prove
the two call-saving mechanisms are SAFE:

* the gate skips a self-contained question but NEVER a real follow-up;
* a cache hit serves a previously-validated rewrite for a byte-identical input and
  skips the model, while an invalid rewrite is never cached (it stays an ask-back);
* the key is (tenant, history+question)-sensitive, so it can never serve a rewrite
  resolved against a different thread (the silent-wrong a question-only key allows).
"""
from __future__ import annotations

import json

import pytest

from services.runtime.ai import kb_rewrite as rw
from services.runtime.ai import kb_rewrite_cache as rwcache
from services.runtime.ai.kb_scope import ScopeRow

SCOPES = [
    ScopeRow(1, "fptshop", "ict", "FPTShop · ICT", ("ICT",)),
    ScopeRow(2, "fptshop", "dien_may", "FPTShop · Điện máy", ("Điện máy",)),
]
HISTORY = [
    {"role": "user", "content": "Nghỉ phép hằng năm được bao nhiêu ngày?"},
    {"role": "assistant", "content": "Nhân viên được nghỉ 12 ngày phép mỗi năm."},
]
#: An anaphoric follow-up: has an opener + trailing ellipsis, names no unit, >7
#: words → it bypasses the unit-switch and the gate, so it reaches the model/cache.
FOLLOWUP = "vậy còn nghỉ phép hằng năm thì sao"
GOOD_REWRITE = "nghỉ phép hằng năm được bao nhiêu ngày mỗi năm"


class FakeRedis:
    """In-memory stand-in for the shared Redis client (get/setex only)."""

    def __init__(self) -> None:
        self.store: dict[str, str] = {}
        self.gets = 0
        self.sets = 0

    def get(self, key):
        self.gets += 1
        return self.store.get(key)

    def setex(self, key, ttl, val):
        self.sets += 1
        self.store[key] = val


def _call(question, **over):
    kw = dict(question=question, history=HISTORY, scopes=SCOPES,
              tenant_id="fptshop", conversation_id="kbc_t", turn_id="kbt_t")
    kw.update(over)
    return rw.rewrite_question(**kw)


# ── the gate ─────────────────────────────────────────────────────────────────


def test_gate_skips_a_standalone_question_without_a_model_call(monkeypatch):
    monkeypatch.setattr(rw, "_complete", lambda **_: pytest.fail(
        "a standalone question must not reach the rewrite model"))
    monkeypatch.setattr(rwcache, "redis_client", lambda: pytest.fail(
        "the gate must short-circuit before the cache"))

    out = _call("chế độ nghỉ thai sản cho nam nhân viên là bao nhiêu ngày")
    assert out.outcome == rw.OUTCOME_GATED
    assert out.standalone_question == ""      # no rewrite frame downstream
    assert not out.needs_clarify              # not an ask-back


def test_gate_keeps_a_real_follow_up(monkeypatch):
    calls = []
    monkeypatch.setattr(rw, "_complete",
                        lambda **_: calls.append(1) or GOOD_REWRITE)
    monkeypatch.setattr(rwcache, "redis_client", lambda: None)  # cache off

    out = _call(FOLLOWUP)
    assert calls == [1]                       # the model WAS called
    assert out.outcome == rw.OUTCOME_APPLIED
    assert out.standalone_question == GOOD_REWRITE


def test_gate_never_skips_a_terse_or_anaphoric_follow_up():
    # Pure predicate: deictic / opener / ellipsis / no-subject all stay follow-ups.
    assert rw.is_standalone_question("vậy còn khối vaccine thì sao") is False
    assert rw.is_standalone_question("thế nếu tôi đã có sổ BHXH thì thế nào ạ") is False
    assert rw.is_standalone_question("còn cái đó thì sao") is False
    assert rw.is_standalone_question("trường hợp đó thì tính sao") is False
    # R-9 (T-9): the gate is STRUCTURAL, not a word count. "nghỉ mấy ngày" carries
    # no anaphoric marker and keeps a 3-token subject, so it IS gated now — the old
    # ``GATE_MIN_WORDS = 5`` floor is what sent a complete 4-word question to the
    # model, which answered with the PREVIOUS question (defect #36, 3/628 turns).
    # The floor that remains is on the SUBJECT, so a bare one-token follow-up is
    # still never gated (see ``test_kb_rewrite_swap.py`` for the measurement).
    assert rw.is_standalone_question("nghỉ mấy ngày") is True
    assert rw.is_standalone_question("Vaccine?") is False      # no subject left
    # …and a self-contained interrogative is standalone (gate fires).
    assert rw.is_standalone_question("quy trình mua sắm tài sản cố định như thế nào")


def test_first_turn_still_skips_before_the_gate(monkeypatch):
    monkeypatch.setattr(rw, "_complete", lambda **_: pytest.fail("no model on turn 1"))
    out = _call(FOLLOWUP, history=[])
    assert out.outcome == rw.OUTCOME_SKIPPED


# ── the cache ────────────────────────────────────────────────────────────────


def test_cache_hit_avoids_the_second_model_call(monkeypatch):
    fake = FakeRedis()
    monkeypatch.setattr(rwcache, "redis_client", lambda: fake)
    monkeypatch.setattr(rwcache, "ttl", lambda: 3600)
    calls = []
    monkeypatch.setattr(rw, "_complete",
                        lambda **_: calls.append(1) or GOOD_REWRITE)

    first = _call(FOLLOWUP, turn_id="t1")
    second = _call(FOLLOWUP, turn_id="t2")   # identical (tenant, history, question)

    assert len(calls) == 1                   # the second turn was served from cache
    assert first.outcome == rw.OUTCOME_APPLIED
    assert second.standalone_question == first.standalone_question
    assert second.outcome == rw.OUTCOME_APPLIED


def test_unchanged_rewrite_is_cached_too(monkeypatch):
    """A model that leaves the question unchanged is still a validated result —
    caching it saves the (wasted) second call.

    Since Stage-5 fix round 2 an echo of a FRAMED question is no longer adopted as
    ``UNCHANGED``: the frame is removed first (:mod:`kb_rewrite_standalone`), so the
    turn gets a searchable standalone question instead of the ellipsis the composer
    abstained on (measured on ``g_multi_000080#2``). What this test is about — a
    validated result is cached, so the second identical turn costs no model call —
    is unchanged.
    """
    fake = FakeRedis()
    monkeypatch.setattr(rwcache, "redis_client", lambda: fake)
    monkeypatch.setattr(rwcache, "ttl", lambda: 3600)
    calls = []
    # The model echoes the question → the frame is repaired, not adopted as-is.
    monkeypatch.setattr(rw, "_complete", lambda **_: calls.append(1) or FOLLOWUP)

    first = _call(FOLLOWUP, turn_id="t1")
    second = _call(FOLLOWUP, turn_id="t2")
    assert first.outcome == rw.OUTCOME_APPLIED
    assert first.standalone_question == "Nghỉ phép hằng năm thì sao?"
    assert len(calls) == 1                   # the validated outcome was cached
    assert second.outcome == first.outcome
    assert second.standalone_question == first.standalone_question


def test_invalid_rewrite_still_asks_back_and_is_not_cached(monkeypatch):
    """An invented number is rejected (deterministic validation) → ask-back; and
    an ask-back is NOT cached, so it is never frozen in."""
    fake = FakeRedis()
    monkeypatch.setattr(rwcache, "redis_client", lambda: fake)
    monkeypatch.setattr(rwcache, "ttl", lambda: 3600)
    # "30" is in neither the question nor the history → REASON_NEW_NUMBER.
    monkeypatch.setattr(rw, "_complete", lambda **_: "nghỉ phép 30 ngày mỗi năm")

    out = _call(FOLLOWUP)
    assert out.needs_clarify                 # OUTCOME_INVALID → ask the user to restate
    assert fake.store == {}                  # nothing cached


def test_cache_is_fail_safe_when_redis_is_down(monkeypatch):
    monkeypatch.setattr(rwcache, "redis_client", lambda: None)
    calls = []
    monkeypatch.setattr(rw, "_complete",
                        lambda **_: calls.append(1) or GOOD_REWRITE)

    _call(FOLLOWUP, turn_id="t1")
    _call(FOLLOWUP, turn_id="t2")
    assert len(calls) == 2                   # no cache → recompute each time, no crash


def test_disabled_ttl_turns_the_cache_off(monkeypatch):
    fake = FakeRedis()
    monkeypatch.setattr(rwcache, "redis_client", lambda: fake)
    monkeypatch.setattr(rwcache, "ttl", lambda: 0)   # disabled
    calls = []
    monkeypatch.setattr(rw, "_complete",
                        lambda **_: calls.append(1) or GOOD_REWRITE)

    _call(FOLLOWUP, turn_id="t1")
    _call(FOLLOWUP, turn_id="t2")
    assert len(calls) == 2
    assert fake.store == {}                  # TTL<=0 ⇒ never consulted / written


# ── key safety (the whole reason the key carries the history) ────────────────


def test_cache_key_is_tenant_scoped():
    assert rwcache.key("t1", HISTORY, "q") != rwcache.key("t2", HISTORY, "q")
    assert rwcache.key("t1", HISTORY, "q") == rwcache.key("t1", HISTORY, "q")


def test_cache_key_depends_on_the_history_window():
    """The same follow-up after a DIFFERENT thread is a different key — so the
    cache can never resolve an anaphor against the wrong conversation."""
    other = [{"role": "user", "content": "Phụ cấp trực cuối tuần là bao nhiêu?"},
             {"role": "assistant", "content": "Phụ cấp trực cuối tuần là 300.000 đồng."}]
    assert rwcache.key("fptshop", HISTORY, FOLLOWUP) != \
        rwcache.key("fptshop", other, FOLLOWUP)


def test_cache_only_serves_accepted_outcomes(monkeypatch):
    """A corrupt / non-accepted payload is ignored (defence in depth)."""
    fake = FakeRedis()
    key = rwcache.key("fptshop", HISTORY, FOLLOWUP)
    fake.store[key] = json.dumps({"q": FOLLOWUP, "sa": "", "o": "error", "d": []})
    monkeypatch.setattr(rwcache, "redis_client", lambda: fake)
    monkeypatch.setattr(rwcache, "ttl", lambda: 3600)
    calls = []
    monkeypatch.setattr(rw, "_complete",
                        lambda **_: calls.append(1) or GOOD_REWRITE)

    out = _call(FOLLOWUP)
    assert len(calls) == 1                   # the "error" payload was not served
    assert out.outcome == rw.OUTCOME_APPLIED
