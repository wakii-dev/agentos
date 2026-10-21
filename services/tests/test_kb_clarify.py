"""R-33 (Q6) / R-7 — the ask-back gate: never ask back without real choices.

Spec ``docs/specs/kb-harness-wave-4.html`` R-33 asks whether to raise
:data:`~services.runtime.ai.kb_clarify.MIN_REAL_OPTIONS` from 2 to 3.

**Verdict (measured, T-1(b), Stage 0 baseline):** of the 16 real
``clarify_asked`` turns persisted on CI, **13 (81 %) carry EXACTLY 2 real
options** — raising the threshold to 3 would strip the ask-back from the absolute
majority of turns and push them into ``composer_no_answer``. Per OQ-4 that is a
TRADE-OFF, not an improvement, so the constant is **held at 2** and the flip is
deferred to B. These tests therefore PIN ``MIN_REAL_OPTIONS == 2`` and the
behaviour that depends on it: a 2-option turn still asks back, a 1-option turn
never does, and the R-4 escape ("none of these") is not counted as a choice.

Every test here is a pure function of hit dicts / option lists — no DB, no model,
no turn — so they run in the fast per-file lane and are red when the gate is
loosened. ``test_never_asks_back_without_options`` is the exit-gate case named in
the spec (R-33 verification row).
"""
from __future__ import annotations

from services.runtime.ai import kb_clarify as clarify
from services.runtime.ai.kb_clarify import ClarifyOption


# --- helpers ---------------------------------------------------------------

def _opt(section_id: int, label: str = "case") -> ClarifyOption:
    """A real (non-escape) choice."""
    return ClarifyOption(section_id, label, "Quy chế X")


def _hit(
    section_id: int,
    *,
    score: float,
    text: str,
    path: str,
    title: str = "Quy chế phụ cấp",
    document_id: int = 1,
    chunk_id: int | None = None,
) -> dict:
    return {
        "section_id": section_id,
        "chunk_id": chunk_id if chunk_id is not None else section_id,
        "score": score,
        "section_path": path,
        "text": text,
        "title": title,
        "document_id": document_id,
    }


# A two-case ambiguity inside one scope (the canonical ``detect`` shape):
# same topic ("phụ cấp trực"), score-tied, each heading carries a word the other
# lacks ("chính thức" vs "cộng tác viên"), neither word is in the question.
_Q = "phụ cấp trực cuối tuần bao nhiêu"
_HITS_TWO_CASES = [
    _hit(
        10,
        score=0.90,
        path="Điều 4",
        text="Điều 4. Phụ cấp trực cuối tuần cho nhân sự chính thức là 300.000đ/ca.",
    ),
    _hit(
        11,
        score=0.88,
        path="Điều 5",
        text="Điều 5. Phụ cấp trực cuối tuần cho cộng tác viên là 150.000đ/ca.",
    ),
]


# --- R-33: the threshold is 2, held by measurement -------------------------

def test_min_real_options_is_two_held_by_measurement():
    """R-33 verdict: constant stays at 2 (13/16 clarify turns have exactly 2).

    If someone flips it to 3 without B's decision, this red test is the stop.
    """
    assert clarify.MIN_REAL_OPTIONS == 2


def test_two_real_options_still_ask_back():
    """A turn with EXACTLY 2 real choices is still allowed to ask back.

    This is the 81 % set from T-1(b); at MIN_REAL_OPTIONS=2 it keeps its
    ask-back, at 3 it would lose it (the OQ-4 trade-off this verdict rejects).
    """
    options = [_opt(1), _opt(2)]
    assert clarify.may_ask(options) is True
    assert len(clarify.real_options(options)) == 2


def test_three_real_options_ask_back_under_both_thresholds():
    """R-33 verification: a turn with 3 real choices asks back either way."""
    options = [_opt(1), _opt(2), _opt(3)]
    assert clarify.may_ask(options) is True


# --- R-7: never ask back without real choices (exit-gate case) -------------

def test_never_asks_back_without_options():
    """R-7 / R-33 exit gate — the gate is False with nothing real to choose.

    The wave-2 defect (9 of 23 ``clarify_asked`` turns went out with
    ``clarify_options = []``): "which one do you mean?" and no buttons. The gate
    must reject an empty list AND a one-item list (one option is the same defect
    wearing a button).
    """
    assert clarify.may_ask(None) is False
    assert clarify.may_ask([]) is False
    assert clarify.may_ask([_opt(1)]) is False  # one choice is not a choice


def test_escape_option_does_not_count_as_a_real_choice():
    """The R-4 escape ("none of these") is a way out, not a case.

    A single real case + the escape is still a one-case turn — counting the
    escape would let it masquerade as a two-option ask-back.
    """
    one_case_plus_escape = [_opt(1), clarify.escape_option()]
    assert clarify.real_options(one_case_plus_escape) == (one_case_plus_escape[0],)
    assert clarify.may_ask(one_case_plus_escape) is False


def test_real_options_strips_only_the_escape():
    """``real_options`` removes the escape and keeps every genuine choice."""
    options = [_opt(1), _opt(2), clarify.escape_option()]
    kept = clarify.real_options(options)
    assert len(kept) == 2
    assert all(not clarify.is_escape(o.section_id) for o in kept)


# --- detect(): the gate wired to the real option builder -------------------

def test_detect_two_cases_yields_two_real_options_plus_escape():
    """The canonical 2-case ambiguity produces 2 real choices + 1 escape, and
    the gate opens — the exact 81 % T-1(b) population at threshold 2."""
    options = clarify.detect(_HITS_TWO_CASES, question=_Q)
    real = clarify.real_options(options)
    assert len(real) == 2
    assert any(clarify.is_escape(o.section_id) for o in options)  # R-4 escape present
    assert clarify.may_ask(options) is True


def test_detect_single_section_does_not_ask_back():
    """One labelled section is below MIN_SECTIONS — no ambiguity, no ask-back."""
    hits = [_HITS_TWO_CASES[0]]
    options = clarify.detect(hits, question=_Q)
    assert options == ()
    assert clarify.may_ask(options) is False


def test_detect_question_names_the_case_answers_instead():
    """When the question already contains a distinguishing word the turn answers
    (empty option list), so the gate stays shut — the ambiguity is resolved."""
    options = clarify.detect(_HITS_TWO_CASES, question="phụ cấp trực cộng tác viên")
    assert options == ()
    assert clarify.may_ask(options) is False
