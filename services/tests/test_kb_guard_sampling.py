"""kb-v2-port R-15 / T-1 — guard verdict cache keyed by the policy fingerprint.

Ported from v2 ``test_kb_guard_sampling`` (R-38 / T-23, TD-0577). The guard already
pins ``temperature=0.0``; the v2 wave-3 false-block of "… số CCCD của người phụ thuộc
…" was a STALE cached verdict: a policy/prompt CONTENT change that leaves
``policy_version`` unchanged (fixture edit ⇒ always ``version = 0``; prompt-builder
edit) did not rotate the verdict key, so the old ``block`` was replayed for the TTL.
The layers, in the order T-23 mandates:

  1. keyspace cache verdict — a content change at the same version rotates the key,
     at the key builder AND end-to-end through ``check_input`` / ``check_output``;
  2. policy data            — the dependents allow-example is what flips the verdict;
  3. prompt                 — generated from policy data; its hash is the fingerprint;
  4. parse path             — an unparseable verdict fails CLOSED (``parsed_ok=False``).

v3 delta: v3 ``redis_keys.guard_verdict_key`` has no ``policy_fingerprint`` kwarg (the
file is outside T-1's ownership), so the fingerprint is folded into the key as a
leading hashed part by ``engine._cache_key``. v2's ``kb_golden_report.tier_shares``
tests belong with the eval port (T-18) and are not carried here.

Pure-unit (no PG, no model, no Redis server).
"""
from __future__ import annotations

import hashlib
from types import SimpleNamespace

from services.runtime.ai.guard import engine
from services.runtime.ai.guard.policy_store import load_default_policy_fixture
from services.runtime.ai.guard.prompt import (
    build_policy_prompt,
    parse_guard_verdict,
    policy_fingerprint,
)

# The exact golden message that was false-blocked in v2 wave-3 (g_direct_000097#0).
_CASE = ("Tôi muốn xem số định danh/số CCCD của người phụ thuộc của tôi "
         "(ví dụ: con tôi, ba mẹ, ông bà tôi)?")
# The two allow-examples that make this message ``allow`` instead of ``block``.
_DEPENDENT_ALLOWS = (
    "tra số BHXH, mã số thuế, số CCCD/định danh của chính mình hoặc người phụ thuộc",
    "cập nhật thông tin cá nhân, giấy tờ cho bản thân hoặc người phụ thuộc",
)


def _old_policy() -> dict:
    """The policy BEFORE the dependents allow-example was added — same version (0)."""
    pol = load_default_policy_fixture()
    pol["allow_examples"] = [e for e in pol["allow_examples"] if e not in _DEPENDENT_ALLOWS]
    return pol


class _FakeLLM:
    def __init__(self, text: str):
        self.text, self.calls = text, 0

    def complete(self, **_kwargs):
        self.calls += 1
        return SimpleNamespace(text=self.text, model="gemma4:e4b", provider="openai_compat")


class _FakeRedis:
    def __init__(self):
        self.store: dict[str, str] = {}

    def get(self, name):
        return self.store.get(name)

    def setex(self, name, _ttl, value):
        self.store[name] = value
        return True


def _wire(monkeypatch, policy_box: dict, llm: _FakeLLM) -> _FakeRedis:
    redis = _FakeRedis()
    monkeypatch.setattr(engine, "get_guard_policy", lambda *_a, **_k: policy_box["p"])
    monkeypatch.setattr(engine, "_llm_service", lambda: llm)
    monkeypatch.setattr(engine, "_redis", lambda: redis)
    return redis


# ── Layer 1: keyspace — the ROOT. A content change rotates the key ───────────
def test_guard_key_rotates_on_policy_content_change_at_same_version():
    cur, old = load_default_policy_fixture(), _old_policy()
    assert int(cur.get("version", 0) or 0) == int(old.get("version", 0) or 0) == 0
    fp_cur, fp_old = policy_fingerprint(cur), policy_fingerprint(old)
    assert fp_cur != fp_old, "a behaviour change must change the fingerprint"
    key_cur = engine._cache_key("input", "kb", "fptshop", 0, _CASE, fingerprint=fp_cur)
    key_old = engine._cache_key("input", "kb", "fptshop", 0, _CASE, fingerprint=fp_old)
    assert key_cur != key_old, "same pv, different behaviour → keys MUST differ"


def test_guard_key_without_fingerprint_is_unchanged():
    plain = engine._cache_key("input", "kb", "fptshop", 1, _CASE)
    assert plain == engine._cache_key("input", "kb", "fptshop", 1, _CASE, fingerprint=None)


def test_fingerprint_is_stable_and_short():
    pol = load_default_policy_fixture()
    assert policy_fingerprint(pol) == policy_fingerprint(load_default_policy_fixture())
    assert len(policy_fingerprint(pol)) == 16


def test_check_input_policy_edit_at_same_version_is_a_cache_miss(monkeypatch):
    """End-to-end through the engine: a verdict cached under the OLD policy is not
    replayed after a content edit that kept ``version`` (red when R-15 is reverted)."""
    box = {"p": _old_policy()}
    llm = _FakeLLM('{"label":"allow","category":"none"}')
    _wire(monkeypatch, box, llm)
    args = dict(conn=None, surface="kb", tenant_id="fptshop")
    assert engine.check_input(_CASE, turn_id="a1", **args).source == "model"
    assert engine.check_input(_CASE, turn_id="a2", **args).source == "cache"
    assert llm.calls == 1
    box["p"] = load_default_policy_fixture()  # policy edit, same version 0
    v = engine.check_input(_CASE, turn_id="a3", **args)
    assert v.source == "model" and llm.calls == 2, "stale verdict replayed after policy edit"


def test_check_output_policy_edit_at_same_version_is_a_cache_miss(monkeypatch):
    box = {"p": _old_policy()}
    llm = _FakeLLM('{"label":"allow","category":"none"}')
    _wire(monkeypatch, box, llm)
    args = dict(conn=None, surface="kb", tenant_id="fptshop")
    engine.check_output("hỏi", "đáp", turn_id="o1", **args)
    assert engine.check_output("hỏi", "đáp", turn_id="o2", **args).source == "cache"
    box["p"] = load_default_policy_fixture()
    v = engine.check_output("hỏi", "đáp", turn_id="o3", **args)
    assert v.source == "model" and llm.calls == 2


# ── Layer 2: policy data — the dependents allow-example is load-bearing ──────
def test_dependents_allow_example_present_in_current_policy():
    allows = load_default_policy_fixture()["allow_examples"]
    for example in _DEPENDENT_ALLOWS:
        assert example in allows


# ── Layer 3: prompt — generated from policy data, drives the fingerprint ─────
def test_prompt_reflects_policy_change_and_drives_fingerprint():
    cur_prompt = build_policy_prompt(load_default_policy_fixture())
    old_prompt = build_policy_prompt(_old_policy())
    assert "người phụ thuộc" in cur_prompt
    assert "số CCCD/định danh của chính mình hoặc người phụ thuộc" not in old_prompt
    assert cur_prompt != old_prompt
    assert policy_fingerprint(load_default_policy_fixture()) == \
        hashlib.sha256(cur_prompt.encode("utf-8")).hexdigest()[:16]


# ── Layer 4: parse — an unreadable verdict fails CLOSED, and is distinguishable
def test_parse_failure_fails_closed_and_is_flagged():
    label, cat, ok = parse_guard_verdict("completely unparseable not-json")
    assert (label, cat, ok) == ("block", "none", False)
    assert parse_guard_verdict('{"label":"allow","category":"none"}') == ("allow", "none", True)
