"""T-9 / R-26 (spec kb-harness-wave-4): the near-duplicate FAQ τ is SETTLED FROM
MEASUREMENT, not loosened.

Q24 = (a): re-measure the near-duplicate signal on the whole CI FAQ corpus, settle the
default, and record the measurement — the distribution lives in
``docs/_handoff/kb-harness-wave-4-stage-0-baseline.md`` §(a). The measurement outcome:
the nearest-neighbour cosine is heavily skewed toward 1.0 (median 0.937), there are NO
human "is this pair a true duplicate?" labels, and the signal (cosine
question↔question) cannot point at WHICH words collide. So a lower τ cannot separate
"same words, different entitlement" from "redundant" — that needs a NEW signal
(span/keyword), which is a separate requirement, opened as OQ-25 / TD-0580.

This suite is the command-verifiable gate on that decision (no DB, no model — the
settlement is a fact about configuration + provenance, which is exactly what T-9
produced). It pins:

* the flag threshold stayed at 0.90 and did not drift;
* τ is NOT in the release-gate file ``ai/eval/thresholds.yaml`` (a review-noise flag
  is not a release criterion — spec R-26 forbids it there);
* the measurement + the "structural FP ⇒ OQ, not loosen" reasoning are RECORDED where
  a future reader settling τ would look (the constant comment + the owning module's
  docstring + the ledger pointer), so the conclusion cannot be silently undone by a
  later tweak with no evidence.

The near-duplicate FLAGGING behaviour itself (≥ τ ⇒ ``needs_dup_review`` on the newer
row, both rows keep answering, degenerate vectors raise no flag, …) is pinned by
``test_kb_faq_near_dup.py`` and is intentionally not re-tested here — T-9 changed the
JUSTIFICATION of the default, not the mechanism.
"""
from __future__ import annotations

import re
from pathlib import Path

from services.api import config_flags_extra
from services.api.config_flags_extra import (
    KB_FAQ_NEAR_DUP_TAU_DEFAULT,
    kb_faq_near_dup_threshold,
)

_REPO_ROOT = Path(__file__).resolve().parents[2]
_THRESHOLDS = _REPO_ROOT / "services/runtime/ai/eval/thresholds.yaml"
_CONFIG_SRC = Path(config_flags_extra.__file__)
_FAQ_DERIVED_SRC = _REPO_ROOT / "services/runtime/knowledge/faq_derived.py"


# ── the default settled from measurement ─────────────────────────────────────


def test_the_near_dup_threshold_is_still_0_90():
    """Q24=(a) settled τ AT 0.90 (not lowered): the measurement gave no labelled P/R
    to justify any other value, so the flag default must not have drifted."""
    assert KB_FAQ_NEAR_DUP_TAU_DEFAULT == 0.90


def test_the_accessor_returns_the_settled_default_with_no_env_override(monkeypatch):
    monkeypatch.delenv("AGENTOS_KB_FAQ_NEAR_DUP_TAU", raising=False)
    assert kb_faq_near_dup_threshold() == 0.90


def test_an_operator_can_still_override_tau_per_environment(monkeypatch):
    """Keeping the default is not freezing the knob: it stays an env accessor so an
    operator CAN raise it per environment without a code change (§6.3)."""
    monkeypatch.setenv("AGENTOS_KB_FAQ_NEAR_DUP_TAU", "0.95")
    assert kb_faq_near_dup_threshold() == 0.95
    monkeypatch.setenv("AGENTOS_KB_FAQ_NEAR_DUP_TAU", "junk")
    assert kb_faq_near_dup_threshold() == 0.90, "junk falls back to the default"


# ── τ is NOT a release-gate criterion ────────────────────────────────────────


def test_tau_is_not_in_the_release_gate_thresholds_file():
    """R-26: τ stays in ``config_flags_extra``; it MUST NOT enter
    ``ai/eval/thresholds.yaml`` (the R-17 release gate). A near-duplicate flag is
    review noise for HR, never a ship/no-ship criterion — folding it into the gate
    would block a release on a suspicion the system itself cannot confirm."""
    text = _THRESHOLDS.read_text(encoding="utf-8")
    assert re.search(r"near_dup|tau", text, re.IGNORECASE) is None, (
        "neither 'near_dup' nor 'tau' may appear in thresholds.yaml")


# ── the measurement + reasoning are recorded (so it cannot be silently undone) ─


def test_the_constant_comment_records_the_ci_measurement_and_why_tau_stays():
    """R-26 deliverable: 'default mới ghi trong docstring + 1 row ledger', with the
    distribution numbers. A future reader must find WHY 0.90 stayed right next to the
    constant, so a later 'just lower it a bit' cannot happen without meeting the
    evidence."""
    src = _CONFIG_SRC.read_text(encoding="utf-8")
    # v3 (T-3) reworded the v2 comment; the v2 spec pointer survives as R-11.
    assert "kb-harness-hardening R-11" in src
    assert "0.9372" in src, "the measured median must be on record at the constant"
    assert "TD-0580" in src and "OQ-25" in src, "the OQ/ledger pointer must be present"
    assert "thresholds.yaml" in src, "must say τ stays out of the release gate"


def test_the_owning_module_docstring_records_the_r26_settlement():
    """The near-dup logic's own home (``faq_derived``) carries the R-26 note, because
    that is where someone changing the flag's behaviour reads first."""
    src = _FAQ_DERIVED_SRC.read_text(encoding="utf-8")
    assert "R-26" in src and "T-9" in src
    assert "span/keyword" in src, (
        "must name the NEW SIGNAL a real fix needs — not a τ move")
    assert "TD-0580" in src, "ledger pointer so the deferred work is traceable"
