"""The ONE conditional/exception vocabulary of the claim graph (R-7 (2)).

Moved verbatim out of :mod:`kb_verify_salvage` (500-LOC budget, spec
``kb-learning-loop`` R-10); re-exported there, so ``kb_verify_salvage.*`` and
:mod:`kb_condition_audit` keep reading the same objects.
"""
from __future__ import annotations

import re
import unicodedata

# ── the ONE conditional/exception vocabulary (R-7 (2)) ───────────────────────
# MEASURED, not guessed. Stage-0 T-1 ran three candidate sets over 5 890 real
# answer sentences and hand-labelled a stratified 120-sentence sample
# (``docs/_handoff/kb-harness-wave-3-stage-0-baseline.md`` §c.3/§c.4): the set the
# spec sketched scored P 0.767 / R 0.730, a precision-tuned set P 0.978 / R 0.698,
# and the WIDE set below **P 0.787 / R 0.937**. WIDE is right because this set is a
# fail-closed VETO: a false NEGATIVE drops a condition sentence silently and ships
# a wrong answer, while a false POSITIVE only refuses the salvage — i.e. today's
# behaviour. Recall is the number to maximise.
#
# **BARE "tru" IS BANNED** and must never be added back: measured 335 matches of
# which 305 (91.0 %) are the second syllable of a domain compound — "giảm trừ" 138,
# "cư trú" 46, "khấu trừ" 46, "nội trú" 25, "lưu trú" 15 — so it would veto a fifth
# of all answers for nothing. Entries are FOLDED ASCII (``kb_scope.fold``) matched
# on word boundaries; the probe's longer forms are subsumed by shorter ones here.

CONDITION_MARKERS: tuple[str, ...] = (
    # condition / hypothesis
    "neu", "truong hop", "khi", "tuy", "dieu kien",
    # exception / exclusion
    "khong ap dung", "khong bao gom", "loai tru", "ngoai tru",
    # audience restriction (R-10 calls this out as a condition too)
    "ap dung cho", "chi ap dung", "danh cho", "doi voi", "chi duoc",
    # bound that changes who the figure applies to
    "toi thieu", "toi da", "tro len",
)

CONDITION_RE = re.compile(
    r"\b(?:%s)\b" % "|".join(re.escape(m) for m in CONDITION_MARKERS))

#: A sentence's OPENING clause for the deictic test: up to the first comma — so
#: "Với trường hợp này, anh chị cần…" counts (the deictic is not at character 0),
#: and a comma-less sentence is ONE clause, hence its own opening. A demonstrative
#: inside a single clause does point back, and flagging it only ADDS a veto.
_OPENING_RE = re.compile(r"^[^,]*")


def _fold(text: str) -> str:
    from . import kb_scope as scope_mod

    return scope_mod.fold(text or "")


#: The address pronoun "chị" ("anh chị", the persona's own address — R-32) folds to
#: the same ASCII as "chỉ" ("only"), so "anh chị được 18 ngày" read as the marker
#: "chi duoc" (#2884). The pronoun is masked BEFORE folding; "chỉ" is untouched.
_PRONOUN_CHI_RE = re.compile(r"(?<!\w)chị(?!\w)", re.IGNORECASE)


def is_condition_clause(text: str) -> bool:
    """Does ``text`` state a condition, an exception or an audience restriction?

    The ONE reader-facing door onto :data:`CONDITION_MARKERS`. Pure, folded, and
    deliberately recall-heavy (see the measurement above)."""
    return bool(CONDITION_RE.search(_fold(_PRONOUN_CHI_RE.sub("chij", text or ""))))


#: #2884 — words that NEGATE, RESTRICT or CONTRAST, read on the ACCENTED text:
#: folding would merge "chỉ"/"chị", "dù"/"đủ", "trừ"/"trú". A VETO set like the one
#: above (a false positive keeps today's held answer); "giảm trừ" hitting "trừ" is
#: such a false positive and is accepted.
_RESTRICT_RE = re.compile(
    r"(?<!\w)(?:không|chỉ|chưa|nhưng|dù|riêng|trừ|miễn)(?!\w)", re.IGNORECASE)


def restricts(text: str) -> bool:
    """Does ``text`` condition, negate, restrict or contrast what it says?
    :func:`is_condition_clause` plus :data:`_RESTRICT_RE` — removing such a
    sentence could invert the answer, so a cut that would remove it refuses."""
    composed = unicodedata.normalize("NFC", text or "")  # NFD input must not slip past
    return is_condition_clause(composed) or bool(_RESTRICT_RE.search(composed))


def opens_with_deictic(text: str) -> bool:
    """Does ``text`` OPEN by pointing back into the answer ("Trường hợp này…")?

    Reuses :data:`kb_anaphora.DEICTIC` — the repo's one definition of a
    demonstrative/bare-pronoun reference — over the opening clause."""
    from . import kb_anaphora

    opening = _OPENING_RE.match(_fold(text))
    return bool(opening and kb_anaphora.DEICTIC.search(opening.group(0)))


__all__ = [
    "CONDITION_MARKERS", "CONDITION_RE", "is_condition_clause", "opens_with_deictic",
    "restricts",
]
