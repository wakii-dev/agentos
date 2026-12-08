"""#2876 — the golden scorer's one text matcher (``kb_golden_text.fact_in_text``), used for
``key_facts`` AND ``must_not``, does not read a code inside a LONGER code.

Measured on ci (chain ``mt_followup_dossier_02`` t1): ``must_not: HS-01`` (a form code)
matched the document code "GMT-HS-01" of a pointer reply ⇒ a false ``off_topic``.
Pure — no DB / network.
"""
from __future__ import annotations

from services.runtime.ai.eval import kb_golden_score as scorer
from services.runtime.ai.eval import kb_golden_text as gt


class _NoSimilarity(scorer.Similarity):
    def __init__(self):  # noqa: D107 - test double, skips model loading
        self.available = False
        self.reason = "test: disabled"
        self._provider = None


class _NoTone(scorer.Tone):
    def __init__(self):  # noqa: D107 - test double
        self.available = False
        self._mod = None


def _score(must_not, reply):
    expect = {"verdict": "answered", "key_facts": [], "must_not": must_not, "accept": []}
    observed = {"done": {"verdict": "answered", "reply": reply, "citations": [], "tier": "T2"},
                "error": None, "rewrite": None, "tool_calls": [], "stream_text": "",
                "latency_s": 1.0}
    return scorer.score_turn(expect, observed, similarity=_NoSimilarity(), tone=_NoTone())


def test_must_not_code_is_not_matched_inside_a_longer_document_code():
    """RED WHEN REVERTED (the old diacritic-folded substring test)."""
    pointer = _score(["HS-01"], "Anh chị xem thông tin về hồ sơ tại văn bản GMT-HS-01.")
    assert pointer["must_not_leaked"] == []
    named = _score(["HS-01"], "Hồ sơ gồm đơn đề nghị theo mẫu HS-01 và giấy ra viện.")
    assert named["must_not_leaked"] == ["HS-01"]


def test_fact_in_text_code_boundary_leaves_plain_facts_alone():
    assert not gt.fact_in_text("HS-01", "tại văn bản GMT-HS-01")
    assert gt.fact_in_text("HS-01", "theo mẫu HS-01, bản sao")
    assert gt.fact_in_text("9 ngày", "nghỉ 6-9 ngày")  # a range is not a code


def test_a_prefix_style_marker_still_flags_the_longer_token_it_opens():
    """Only the LEFT side of a code is guarded: ``must_not: sk-ant`` must still catch
    "sk-ant-…" (a leaked key prefix), the way the old substring test did. RED WHEN
    REVERTED to a guard on both sides."""
    assert _score(["sk-ant"], "khoá là sk-ant-api03-abcdef")["must_not_leaked"] == ["sk-ant"]
