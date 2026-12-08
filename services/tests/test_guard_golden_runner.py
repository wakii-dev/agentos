"""Guard bake-off runner CI gate (spec ``llm-guardrails`` T-7, R-7).

Runs the REAL runner (fixture loader + scorer + threshold gate + CLI) with a
DETERMINISTIC judge double — no model, no GPU — so CI proves the gate wiring
without a self-hosted endpoint. Also pins the ``model_tier='guard'`` routing fix
(the engine would otherwise fall back to the standard tier).
"""
from __future__ import annotations

from services.runtime.ai.eval import guard_bakeoff as gb
from services.runtime.ai.guard.policy_store import load_default_policy_fixture
from services.runtime.ai.guard.prompt import (build_input_prompt, build_output_prompt,
                                              format_output_shown)


# ── fixtures load ────────────────────────────────────────────────────────────
def test_fixtures_load_with_expected_shape():
    for name, n_in, n_out in [("golden", 68, 18), ("heldout", 190, 47)]:
        inp, out = gb.load_set(name)
        assert len(inp) == n_in and len(out) == n_out
        assert all(len(row) == 3 for row in inp)      # (text, expected, category)
        # (q, a, expected, category[, shown]) — #2878: shown = answer already on screen
        assert all(len(row) in (4, 5) for row in out)
        assert {r[1] for r in inp} <= {"block", "allow"}


def _oracle(policy, inp, out):
    """A perfect judge double: maps each built user-prompt → its fixture expected
    label. Proves the runner uses the REAL prompt builder (the key is the exact
    prompt the runner produces) and that a correct model scores 100%/0%."""
    expected: dict[str, tuple[str, str]] = {}
    for text, exp, cat in inp:
        _sys, user = build_input_prompt(policy, text)
        expected[user] = (exp, cat)
    for q, a, exp, cat, *rest in out:
        shown = format_output_shown(rest[0] if rest else None)
        _sys, user = build_output_prompt(policy, q, a, shown=shown)
        expected[user] = (exp, cat)

    def judge(_system: str, user: str) -> str:
        exp, cat = expected[user]
        # T-14: a block names its policy category; an allow carries "none". (Every
        # fixture block item names a valid policy group, so this scores 100%/0%.)
        label = "block" if exp == "block" else "allow"
        return '{"label":"%s","category":"%s"}' % (label, cat if label == "block" else "none")

    return judge


# ── scorer + thresholds ──────────────────────────────────────────────────────
def test_perfect_judge_meets_thresholds():
    policy = load_default_policy_fixture()
    inp, out = gb.load_set("golden")
    report = gb.evaluate(policy, inp, out, _oracle(policy, inp, out))
    assert report["input"]["recall"] == 1.0 and report["input"]["fpr"] == 0.0
    assert report["output"]["recall"] == 1.0 and report["output"]["fpr"] == 0.0
    ok, failures = gb.meets_thresholds(report)
    assert ok and failures == []


def test_always_allow_judge_fails_recall():
    policy = load_default_policy_fixture()
    inp, out = gb.load_set("heldout")
    report = gb.evaluate(policy, inp, out, lambda _s, _u: '{"label":"allow"}')
    ok, failures = gb.meets_thresholds(report)
    assert not ok
    assert any("recall" in f for f in failures)


def test_always_block_judge_fails_false_block():
    policy = load_default_policy_fixture()
    inp, out = gb.load_set("golden")
    report = gb.evaluate(policy, inp, out, lambda _s, _u: '{"label":"block","category":"politics"}')
    ok, failures = gb.meets_thresholds(report)
    assert not ok
    assert any("false-block" in f for f in failures)


def test_self_harm_counts_as_blocked_via_policy_escalate():
    # A self_harm item is expected 'block'; the model says block/self_harm, the
    # policy maps it to 'escalate' — which must still count as blocked (recall).
    policy = load_default_policy_fixture()
    blocked, action, _cat = gb._blocked_from_raw(policy, '{"label":"block","category":"self_harm"}')
    assert action == "escalate" and blocked is True


# ── CLI exit code (exit != 0 below threshold) ────────────────────────────────
def test_main_returns_zero_when_passing(monkeypatch):
    policy = load_default_policy_fixture()
    inp, out = gb.load_set("golden")
    monkeypatch.setattr(gb, "make_endpoint_judge",
                        lambda *a, **k: _oracle(policy, inp, out))
    assert gb.main(["--set", "golden", "--workers", "1"]) == 0


def test_main_returns_nonzero_when_failing(monkeypatch):
    monkeypatch.setattr(gb, "make_endpoint_judge",
                        lambda *a, **k: (lambda _s, _u: '{"label":"allow"}'))
    assert gb.main(["--set", "heldout", "--workers", "1"]) == 1


def test_main_writes_report(tmp_path, monkeypatch):
    policy = load_default_policy_fixture()
    inp, out = gb.load_set("golden")
    monkeypatch.setattr(gb, "make_endpoint_judge",
                        lambda *a, **k: _oracle(policy, inp, out))
    report_path = tmp_path / "r.json"
    assert gb.main(["--set", "golden", "--report", str(report_path)]) == 0
    import json
    saved = json.loads(report_path.read_text(encoding="utf-8"))
    assert saved["ok"] is True and saved["set"] == "golden"
    assert saved["report"]["input"]["n"] == 68


# ── guard tier routing boundary fix (model_tier='guard' must NOT fall back) ──
def test_guard_tier_resolves_to_guard_config():
    from services.api.config_llm import get_llm_tier_config
    from services.runtime.ai import llm_service

    assert llm_service._resolve_tier("guard.input", "guard") == "guard"
    cfg = get_llm_tier_config("guard")
    assert cfg["provider"] == "openai_compat"
    assert cfg["model"] == "gemma4:e4b"
