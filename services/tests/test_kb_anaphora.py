"""R-37 / TD-0571 — ``DEICTIC`` must not fire on a domain noun after diacritic fold.

Pure unit tests (no PG, no model): :mod:`kb_anaphora` is deterministic and these
exercise it directly.

The measured defect (``docs/_handoff/kb-harness-wave-4-stage-0-baseline.md`` §f,
replayed on both golden runs ``20261020-w3-kind-final-s200-seed{11,23}``):
``kb_anaphora.DEICTIC`` carried a BARE-pronoun arm ``\b(no|ho|chung)\b``, and
:func:`kb_scope.fold` strips diacritics, so

====================  ===============  ==================================
question               folds to         bare arm matched
====================  ===============  ==================================
"hồ sơ …"              "ho so …"        ``ho``   (meant "họ", "they")
"chứng chỉ …"          "chung chi …"    ``chung`` (meant "chúng", "they")
"nợ bằng …"            "no bang …"      ``no``   (meant "nó", "it")
====================  ===============  ==================================

so ``has_frame`` was True on ~20 % of every run's framed turns (17/80 seed 11,
13/68 seed 23) — a wasted model call on EVERY "hồ sơ"/"chứng chỉ" question, and
an ``own_subject`` with a syllable chewed out of it ("… cho   sơ nam …"), which
is the subject condition 3 of :func:`question_swapped` reads (the R-9 side).

The fix (spec R-37 option (a), chosen over (b) by the §f numbers — the diacritics
those tokens need are gone by the time ``fold`` runs) is STRUCTURAL: a bare
pronoun is anaphoric only where a referent can stand, i.e. right after a clause
marker (``thì/và/còn/nếu/khi/mà``). It is read nowhere else, so a two-syllable
noun whose folded first syllable spells ``ho``/``chung``/``no`` never matches —
and this is NOT a curated noun list (the banned per-case fix, rules.md §0): "hồ
sơ" is named by no rule, it simply never occupies that position.
"""
from __future__ import annotations

import pathlib

import pytest

from services.runtime.ai import kb_anaphora as anaphora
from services.runtime.ai import kb_scope as scope_mod


# ── the measured false positives: verbatim golden questions that flipped ──────
#: Real turns from the §f replay whose ``has_frame`` was True ONLY because the
#: bare arm matched a folded noun. Every one must now be False.
FP_DOMAIN_NOUNS = [
    "Hồ sơ đăng ký Giảm trừ gia cảnh gồm những gì?",
    "Chứng chỉ hoàn thành đào tạo nội bộ có giá trị sử dụng như thế nào?",
    "Cách tạo ticket chế độ BHXH cho hồ sơ nam nghỉ vợ sinh con/ thai sản nam như thế nào ạ?",
    "hồ sơ gồm những gì",
    "chứng chỉ có bắt buộc không",
    "nợ bằng là gì",                       # no TRAIL, no clause marker → a noun
    "Em muốn đăng ký làm hồ sơ xin cấp CCHN nha",
    "Tôi có thể đề xuất tham gia các khoá học tập đoàn được cấp chứng chỉ gì",
]

#: Questions that genuinely carry an anaphoric frame — none of them a bare pronoun
#: sitting inside a noun. These must stay True (``has_frame`` also decides R-9's
#: first condition, so a regression here costs retrieval, not just a model call).
GENUINE_FRAMES = [
    ("cái đó áp dụng thế nào", "DEICTIC phrasal"),
    ("trường hợp đó thì tính sao", "DEICTIC phrasal + TRAIL"),
    ("việc này như thế nào", "DEICTIC phrasal 'việc này' (nhu the nao excluded)"),
    ("nợ bằng thì xử lý ra sao", "TRAIL ('… thì … ra sao') — NOT the bare arm"),
    ("nếu họ thì sao", "bare pronoun 'họ' after clause marker 'nếu'"),
    ("còn chúng thì tính sao", "bare pronoun 'chúng' after clause marker 'còn'"),
    ("thủ tục đó thì nó ra sao", "bare pronoun 'nó' after clause marker 'thì'"),
    ("vậy còn khối vaccine thì sao", "LEAD + TRAIL"),
]


# ══════════════════════════════════════════════════════════════════════════
# 1 · the defect is closed — a folded domain noun is no longer a frame
# ══════════════════════════════════════════════════════════════════════════


@pytest.mark.parametrize("question", FP_DOMAIN_NOUNS)
def test_a_domain_noun_is_not_mistaken_for_an_anaphoric_frame(question):
    """RED WHEN REVERTED: put ``no|ho|chung`` back into ``DEICTIC`` (matched
    anywhere) and every one of these is True — the measured false positive."""
    assert anaphora.has_frame(question) is False


def test_the_bare_pronoun_syllable_survives_in_own_subject():
    """``own_subject`` must not chew a syllable out of the subject — condition 3 of
    :func:`question_swapped` reads it, and "… cho   sơ nam …" is a wrong subject.

    RED WHEN REVERTED: the old ``DEICTIC.sub`` deleted the ``ho`` of "hồ sơ"."""
    subject = anaphora.own_subject(
        "Cách tạo ticket chế độ BHXH cho hồ sơ nam")
    assert "ho so" in subject
    assert "   " not in subject                      # no hole left behind


def test_own_subject_is_clean_folded_whitespace():
    for q in FP_DOMAIN_NOUNS:
        s = anaphora.own_subject(q)
        assert s == " ".join(s.split()), f"ragged whitespace in {s!r}"


# ══════════════════════════════════════════════════════════════════════════
# 2 · genuine anaphora is untouched (has_frame also gates R-9 condition 1)
# ══════════════════════════════════════════════════════════════════════════


@pytest.mark.parametrize("question,why", GENUINE_FRAMES,
                         ids=[w for _, w in GENUINE_FRAMES])
def test_a_genuine_anaphoric_frame_stays_true(question, why):
    assert anaphora.has_frame(question) is True, why


def test_the_bare_pronoun_is_positional_not_a_word_ban():
    """The SAME token "nó/họ/chúng" is a frame after a clause marker and content
    anywhere else — so the rule reads POSITION, not the word."""
    assert anaphora.has_frame("thủ tục này thì nó ra sao") is True   # positional
    assert anaphora.has_frame("nó là gì") is False                   # subject noun
    # a noun that merely CONTAINS the folded syllable, never in position
    assert anaphora.has_frame("hồ sơ nợ bằng gồm gì") is False


def test_a_clause_marker_without_a_pronoun_is_not_a_frame():
    """The clause markers position the pronoun; they are not a frame by
    themselves (a question may open "Nếu …" with its own complete subject)."""
    assert anaphora.bare_deictic_in_position(
        scope_mod.fold("nếu nhân viên thử việc thì sao")) is False


def test_bare_deictic_in_position_reads_the_marker_boundary():
    fold = scope_mod.fold
    assert anaphora.bare_deictic_in_position(fold("... thì nó ...")) is True
    assert anaphora.bare_deictic_in_position(fold("... còn họ ...")) is True
    assert anaphora.bare_deictic_in_position(fold("... và chúng ...")) is True
    # "ho"/"chung"/"no" as a noun's first syllable, never after a marker
    assert anaphora.bare_deictic_in_position(fold("hồ sơ chứng chỉ nợ bằng")) is False


# ══════════════════════════════════════════════════════════════════════════
# 3 · the fix is STRUCTURE, not a curated business-word list (rules.md §0)
# ══════════════════════════════════════════════════════════════════════════


def test_the_module_names_no_business_word():
    """No folded domain noun ("ho so"/"chung chi"/"no bang") anywhere in the
    source — the fix is a per-case noun list only if one of these appears as a
    literal, so this is the spec's own acceptance check
    (``grep -ci 'ho so|chung chi|no bang'`` = 0)."""
    source = pathlib.Path(anaphora.__file__).read_text(encoding="utf-8").lower()
    for banned in ("ho so", "chung chi", "no bang"):
        assert banned not in source, f"business word leaked into the module: {banned!r}"


def test_the_bare_arm_left_the_position_free_pattern():
    """``DEICTIC`` is the position-free PHRASAL set now; the single-token pronouns
    moved to :data:`BARE_DEICTIC`, read only positionally.

    RED WHEN REVERTED: ``no|ho|chung`` back in ``DEICTIC`` makes it match a bare
    "ho" anywhere, which is the defect."""
    assert anaphora.DEICTIC.search("ho") is None
    assert anaphora.DEICTIC.search("chung") is None
    assert anaphora.DEICTIC.search("no") is None
    assert anaphora.BARE_DEICTIC.fullmatch("ho")
    assert anaphora.BARE_DEICTIC.fullmatch("chung")
    assert anaphora.BARE_DEICTIC.fullmatch("no")
    # the phrasal demonstratives are still in DEICTIC, position-free
    assert anaphora.DEICTIC.search("cai do")
    assert anaphora.DEICTIC.search("truong hop nay")


def test_no_single_syllable_noun_head_is_left_in_the_position_free_pattern():
    """Nothing single-token and collision-prone is left in ``DEICTIC``: a bare
    one-syllable token (a noun's first syllable) never fully matches it. Guards
    against a one-token pronoun creeping back into the position-free pattern."""
    for one_syllable_noun_head in ("ho", "chung", "no", "ban", "chi", "so"):
        assert anaphora.DEICTIC.fullmatch(one_syllable_noun_head) is None


def test_the_interrogative_how_is_still_self_contained():
    """"… như thế nào?" ("how") must NOT look like a follow-up (the negative
    look-ahead that predates this change)."""
    assert anaphora.has_frame("việc này như thế nào ạ") is True       # 'việc này' phrasal
    assert anaphora.has_frame("nghỉ phép tính như thế nào") is False  # only 'nhu the nao'
