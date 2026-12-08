"""What counts as anaphoric FRAME rather than content, in a Vietnamese follow-up.

Split out of :mod:`kb_rewrite` (which imports the three patterns back under their
original private names, so its standalone gate is byte-identical) to keep that
module inside the 500-LOC budget (rules.md §6.2) and to give this vocabulary one
home for every reader.

"Vậy còn khối Vaccine thì sao?" is an opener + a subject + a trailing ellipsis. The
opener and the ellipsis are the parts a rewrite is SUPPOSED to replace with words
from the thread; the middle is what the employee is asking about.

────────────────────────────────────────────────────────────────────────────────
Why there is no rule here that REJECTS a rewrite for dropping the subject (R-7)
────────────────────────────────────────────────────────────────────────────────
The R-7 defect is real and measured: on golden ``20261017-ci-hardening-s200t``
``g_multi_000106`` t1 asked *"Còn cách tính thưởng **ecom** thì có khác không?"* and
the rewrite answered with *"Cách tính thưởng **gold tập thể** …"* — the thread's
subject in place of the employee's. A deterministic guard ("every content word the
employee introduced must survive the rewrite") was implemented and then **measured
on all 47 rewritten turns of the restore run, and rejected**: it fires on 5 of them
(10.6%), and the words it protects on four of those are artefact fragments, not
subjects — ``xin`` ("please"), ``tính``, ``tiếp``, ``trên``.

The two cases are structurally identical at word level — one token of a multi-token
subject is dropped in both:

=================  =============================  ==================
turn               the employee's new words       dropped by rewrite
=================  =============================  ==================
``g_multi_000106`` ``{ecom, khác}``               ``{ecom}``   ← defect
``g_multi_000160`` ``{xin, chi, tiết, số, tiền}`` ``{xin}``    ← noise
=================  =============================  ==================

Separating them needs a notion of "domain term vs function word", i.e. a curated
word list — per-case tuning that rules.md §13 forbids, and a guard whose false
positives would DISCARD good rewrites (losing the resolved subject retrieval needs).

So the same root cause — *the turn bets everything on one model-generated
question* — is fixed **additively one layer down** instead, where a misjudgement
cannot cost anything: :mod:`kb_formulations` retrieves on the employee's own
wording as well as on the rewrite and merges the pools, so a retargeting rewrite no
longer costs the turn its evidence (measured: five turns' pools go from 0.00–0.32 to
0.76–1.00 coverage of the expected answer). Adding evidence is safe; discarding a
hypothesis on a word-level heuristic is not. A subtractive guard may return only
with a measured definition of a subject term (handed to the orchestrator as debt).

────────────────────────────────────────────────────────────────────────────────
What R-9 added here (wave 3) — and why it is not that guard coming back
────────────────────────────────────────────────────────────────────────────────
Two readers, both STRUCTURAL:

* :func:`self_contained` — the rewrite's gate, now "has this question an anaphoric
  frame, and is there a subject left?" instead of "is it ≥5 words?";
* :func:`question_swapped` — fires only when the candidate IS an earlier question
  (a shape no resolution has). That conjunction is what the rejected guard lacked:
  ``g_multi_000160``/``g_multi_000106`` fail its first condition, so the two rows
  of the table above stay untouched.
"""
from __future__ import annotations

import re
import unicodedata

#: Anaphoric OPENERS ("Vậy còn…", "Thế nếu…", "Còn…") — the thread supplies the
#: subject, so the question is not self-contained.
LEAD = re.compile(
    r"^(vay con|the con|vay thi|the thi|vay neu|the neu|neu vay|vay nen|the nen|"
    r"ngoai ra|voi lai|con lai|vay|the|con|roi)\b")
#: Trailing ELLIPSIS ("… thì sao?", "… thì thế nào?") — the predicate is implied.
TRAIL = re.compile(
    r"(thi sao|thi the nao|thi tinh sao|thi lam sao|thi nhu the nao|ra sao)\s*[?.!]*$")
#: PHRASAL demonstratives referring back into the thread — a head noun pinned to a
#: demonstrative determiner ("cái đó", "trường hợp này") or a two-token
#: demonstrative adverb ("như vậy", "tương tự"). ``nhu the`` and ``nhu vay`` are
#: anaphoric ("like that"), but the interrogative ``nhu the nao`` ("how") is
#: self-contained, so it is excluded by the negative look-ahead — otherwise every
#: "… như thế nào?" question would look like a follow-up and never be gated.
#:
#: Every alternative here is at least two folded tokens, so NONE of them can be the
#: first syllable of an unrelated domain noun after :func:`kb_scope.fold` strips
#: diacritics. The single-token bare pronouns that CAN collide that way ("nó/họ/
#: chúng" → ``no``/``ho``/``chung``, which also spell the first syllables of "nợ",
#: "hồ (sơ)", "chứng (chỉ)") are NOT here — they live in :data:`BARE_DEICTIC` and
#: are read only in an anaphoric POSITION (R-37/TD-0571). This object's identity is
#: load-bearing: :mod:`kb_rewrite` aliases it as ``_GATE_DEICTIC`` and
#: :func:`kb_verify_salvage.opens_with_deictic` searches it, and both want exactly
#: the position-free phrasal set.
DEICTIC = re.compile(
    r"\b(cai (do|nay|kia|tren|ay)|truong hop (do|nay|tren|ay)|dieu (do|nay|ay)|"
    r"viec (do|nay|ay)|muc (do|nay|ay)|phan (do|nay|ay)|loai (do|nay|ay)|"
    r"cho (do|nay|ay)|ben (do|nay|ay)|o (do|day)|nhu vay|nhu the(?! nao)|"
    r"tuong tu|cung vay|cung the)\b")

#: Vietnamese demonstrative determiners, accented — the ONE home of the bare set
#: (``kb_rewrite_slots`` locates "mức «kia»", "người «đó»" with it). :data:`DEICTIC`
#: spells the fixed head+demonstrative phrases folded and stays its own literal.
DEMONSTRATIVES = ("đó", "kia", "này", "ấy", "đấy")
#: The DEICTIC heads that are NOUNS — they name a thing the documents enumerate
#: ("mức tháng", "trường hợp sinh đôi"), so the data can say how many there are
#: (#2850). The other heads ("cái", "điều", "việc", "chỗ", "bên", "ở") are
#: pronominal: they point at the thread's settled subject, not at a value.
DEICTIC_NOUN_HEADS = ("muc", "truong hop", "phan", "loai")
_DEICTIC_NOUN = re.compile(r"\b(%s) \w+$" % "|".join(DEICTIC_NOUN_HEADS))


def deictic_nouns(question: str) -> tuple[str, ...]:
    """Folded noun heads of the :data:`DEICTIC` phrases in ``question`` ("còn mức
    này?" → ``("muc",)``) — what :func:`own_subject` strips as frame, exposed so the
    referent rule can still count that noun's values in the data (#2850)."""
    from . import kb_scope as scope_mod

    folded = " ".join(scope_mod.fold(question or "").split())
    return tuple(m.group(1) for d in DEICTIC.finditer(folded)
                 if (m := _DEICTIC_NOUN.search(d.group(0))))

#: The single-token bare pronouns "nó" / "họ" / "chúng" (folded ``no``/``ho``/
#: ``chung``). After :func:`kb_scope.fold` drops diacritics each of these is ALSO
#: the first syllable of a common domain noun — "nợ (bằng)", "hồ (sơ)", "chứng
#: (chỉ)" — so matching them anywhere in a folded question is the measured defect
#: TD-0571: ``has_frame("… cho hồ sơ nam …")`` was True on ~20% of every golden
#: run's framed turns (``docs/_handoff/kb-harness-wave-4-stage-0-baseline.md`` §f).
#:
#: A bare pronoun is anaphoric only where a REFERENT can stand — it points back at
#: something the thread already named. Structurally (spec R-37 option (a), chosen
#: over (b) by the §f numbers: the diacritics these tokens need are gone by the
#: time ``fold`` runs, so an accented re-match would have to re-parse the raw
#: question) that position is **right after a clause boundary that introduces a
#: fresh predicate** — the folded markers in :data:`_CLAUSE_MARKER` ("… **thì nó**
#: …", "… **còn chúng** …").
#:
#: It is deliberately NOT read sentence-initially: the §f measurement found every
#: one of the ~20%-of-framed-turns false positives was a question OPENING with a
#: domain noun ("Hồ sơ …", "Chứng chỉ …"), whose folded first syllable spells the
#: pronoun, and zero genuine sentence-initial bare-pronoun deictics — so a leading
#: ``ho``/``chung``/``no`` is overwhelmingly a noun, not a referent. After a clause
#: marker the token IS the new clause's subject, which a two-syllable noun's first
#: syllable never is. This is structure, not a curated noun list: "hồ sơ" is caught
#: by no rule here, it simply never occupies this position.
BARE_DEICTIC = re.compile(r"\b(no|ho|chung)\b")

#: Folded clause boundaries after which a fresh predicate — and therefore a bare
#: pronoun subject — can begin. These are the markers named in R-37 option (a).
#: They are read ONLY to position :data:`BARE_DEICTIC`; they are not themselves a
#: frame signal (a question may open "Nếu …" with its own complete subject).
_CLAUSE_MARKER = r"(?:thi|va|con|neu|khi|ma)"

#: A bare pronoun in an anaphoric position: immediately following a clause marker.
#: ``\b`` on both sides keeps "nó" a whole token, so a noun whose first folded
#: syllable is ``no``/``ho``/``chung`` can only match when a clause marker precedes
#: that syllable — which it does not inside "hồ sơ" / "chứng chỉ" / "nợ bằng".
_BARE_DEICTIC_ANAPHORIC = re.compile(
    r"\b%s\s+(no|ho|chung)\b" % _CLAUSE_MARKER)


def bare_deictic_in_position(folded: str) -> bool:
    """``True`` ⇒ ``folded`` carries a bare pronoun ("nó/họ/chúng") in an
    anaphoric POSITION — immediately after a clause marker ("… thì nó …") — rather
    than as the first syllable of a domain noun (R-37/TD-0571).

    ``folded`` is already :func:`kb_scope.fold`-ed; this reads position, not
    vocabulary, so it adds no word list to maintain."""
    return bool(_BARE_DEICTIC_ANAPHORIC.search(folded))


#: A quantity asked in the CONSEQUENT of a condition — "(nếu) đi 3 ngày **thì** tổng
#: được **bao nhiêu**?" (#2861). The condition clause supplies a case, the consequent
#: asks "how much" and leaves out OF WHAT: the thing counted (phụ cấp lưu trú, ngày
#: phép) is the thread's settled subject. Built only from vocabulary this module and
#: ``kb_clarify_terms`` already own — the ``thi`` clause boundary of
#: :data:`_CLAUSE_MARKER` and the quantity interrogatives — with no second ``thì``
#: in between, so the quantity belongs to that consequent.
#:
#: Read on the text AS TYPED (NFC, lower-cased), not folded: a word typed WITH marks
#: must match the marked form and a word typed without them matches the unmarked one
#: (the #2818 policy of :func:`kb_clarify_terms._is_stop_word`). Folding merges
#: "máy" (machine) onto "mấy" (how many), which read "… thì được cấp máy tính …" — a
#: new topic — as an elided quantity. An unmarked "thi" (exam) is still ambiguous;
#: misreading it costs one rewrite call, never a gated follow-up.
_THI = r"\b(?:thì|thi)\b"
_ELIDED_QUANTITY = re.compile(
    r"%s(?:(?!%s).)*\b(?:bao (?:nhiêu|nhieu)|mấy|may)\b" % (_THI, _THI))


def elided_quantity(question: str) -> bool:
    """``True`` ⇒ ``question`` asks a quantity in the consequent of a condition.

    Deliberately NOT part of :func:`has_frame`: on a first turn "Làm 7 năm thì được
    mấy ngày phép?" is complete, and :func:`question_swapped` must stay armed for
    these questions. It is read ONLY by
    :func:`kb_conversation_state.follow_up` on a thread that has settled a subject,
    where it means "the answer is about that subject" (measured on the multi-turn
    golden: the 6 calc_prior follow-ups and "Khối Lyra thì bao nhiêu?", 0 new-topic
    turns)."""
    typed = " ".join(unicodedata.normalize("NFC", question or "").lower().split())
    return bool(_ELIDED_QUANTITY.search(typed))


#: A question whose own subject is this many tokens or more is SUBSTANTIAL enough
#: to be searched as typed (R-9). It replaces the old word-count gate
#: (``kb_rewrite.GATE_MIN_WORDS = 5``), which refused to gate "tôi muốn nghỉ phép"
#: — self-contained but four words — and so handed a complete question to the
#: rewrite model, which answered with the PREVIOUS question (defect #36).
#:
#: Two is the floor the risk note asks for, not a tuned number: it keeps a bare
#: one-word follow-up ("Vaccine?") OUT of the gate, where the deterministic unit
#: switch and then the model can still resolve it against the thread.
MIN_SUBJECT_TOKENS = 2

#: Token-set Jaccard at or above which a rewrite candidate counts as "the same
#: question as an earlier turn" (R-9 (ii)). High on purpose: this rule must
#: recognise an ECHO of a prior question, not a family resemblance to it.
SWAP_JACCARD_TAU = 0.9


def own_subject(question: str) -> str:
    """``question`` with its anaphoric frame removed (folded, pure).

    "Còn cách tính thưởng ecom thì có khác không?" → "cach tinh thuong ecom co khac
    khong". Used by :mod:`kb_formulations` reasoning and by the tests that pin this
    vocabulary; the rewrite's standalone gate uses the patterns directly.
    """
    from . import kb_scope as scope_mod

    folded = " ".join(scope_mod.fold(question or "").split())
    folded = LEAD.sub("", folded).strip()
    folded = TRAIL.sub("", folded).strip()
    folded = DEICTIC.sub(" ", folded).strip()
    # Strip a bare pronoun ONLY where it is anaphoric (clause-leading), so "họ"
    # in "nếu họ …" goes but the "ho" of "hồ sơ" is left intact — otherwise the
    # subject came back mutilated ("… cho   sơ nam …") and condition 3 of
    # :func:`question_swapped` read a wrong subject (R-37/TD-0571).
    folded = _BARE_DEICTIC_ANAPHORIC.sub(" ", folded).strip()
    return " ".join(folded.split())


def has_frame(question: str) -> bool:
    """``True`` ⇒ ``question`` carries an anaphoric frame, so the thread — not the
    question — supplies part of its meaning.

    The bare pronouns ("nó/họ/chúng") are read only in an anaphoric POSITION
    (:func:`bare_deictic_in_position`), so a domain noun whose folded first
    syllable happens to spell one — "hồ sơ", "chứng chỉ", "nợ bằng" — no longer
    counts as a frame (R-37/TD-0571). The phrasal demonstratives in
    :data:`DEICTIC` are position-free, so "cái đó …" stays True.
    """
    from . import kb_scope as scope_mod

    folded = scope_mod.fold(question or "")
    return bool(LEAD.search(folded) or TRAIL.search(folded)
                or DEICTIC.search(folded) or bare_deictic_in_position(folded))


def self_contained(question: str) -> bool:
    """``True`` ⇒ the question can be searched AS TYPED: no anaphoric frame, and
    what is left is a subject of at least :data:`MIN_SUBJECT_TOKENS` tokens.

    STRUCTURAL, not length-based (R-9). The old rule asked "is this question long
    enough?", which is not a question about whether anything is unresolved: a
    complete four-word request failed it, reached the rewrite model, and came back
    as a different question entirely (#36, measured 3/628 turns over 7 days).

    Conservative in the direction that costs least: a false negative buys one
    avoidable model call, while a false positive would search a question that is
    still missing its subject — which is why the subject floor stays.
    """
    return not has_frame(question) and \
        len(_tokens(own_subject(question))) >= MIN_SUBJECT_TOKENS


def _tokens(text: str) -> list[str]:
    """Folded tokens of ``text`` (pure; punctuation is folded away by
    :func:`kb_scope.fold`, so "phép?" and "phép" are one token)."""
    from . import kb_scope as scope_mod

    return [t for t in re.split(r"[^\w]+", scope_mod.fold(text or "")) if t]


def _echoes(candidate: str, prior: str) -> bool:
    """``candidate`` IS ``prior``, byte-for-byte when folded or at
    :data:`SWAP_JACCARD_TAU` token-set overlap."""
    left, right = set(_tokens(candidate)), set(_tokens(prior))
    if not left or not right:
        return False
    if left == right:
        return True
    return len(left & right) / len(left | right) >= SWAP_JACCARD_TAU


def prior_user_questions(
    history: "list[dict[str, str]] | tuple[dict[str, str], ...]",
) -> tuple[str, ...]:
    """The employee's own earlier questions from a model-view ``history``.

    ONE place builds this list, so every caller of
    :func:`kb_rewrite.validate_rewrite` feeds :func:`question_swapped` the same
    thing: ``role == "user"`` rows only, because an assistant reply that quotes the
    question back is not a question the employee asked.
    """
    return tuple(
        text for row in history or ()
        if str(row.get("role")) == "user"
        and (text := str(row.get("content") or "").strip())
    )


def question_swapped(
    candidate: str, *, question: str, prior_user_turns: "list[str] | tuple[str, ...]",
) -> bool:
    """``True`` ⇒ ``candidate`` REPLACED the employee's question with an earlier
    one instead of resolving it (R-9 (2)) — the defect behind #36.

    All three conditions must hold together:

    1. ``question`` carries NO anaphoric frame — the employee asked something
       complete, so there was nothing for the thread to supply;
    2. ``candidate`` echoes one of ``prior_user_turns`` (:func:`_echoes`) — the
       rewrite IS an earlier question, not a resolution of this one;
    3. the employee's own subject does not survive into ``candidate``.

    Why this is NOT the subtractive word-level guard that was measured and
    rejected (see the header above): that guard fired on condition 3 ALONE, which
    cannot tell a retargeted subject from a dropped artefact fragment ("xin"), and
    so discarded good rewrites. Here condition 3 is only ever read once the
    candidate has already been identified as a COPY of an earlier question — a
    shape no legitimate resolution has. ``g_multi_000160`` and ``g_multi_000106``
    both fail condition 1 (both open with "Còn…"), so neither is touched.

    Pure, and the detection is additive: a positive verdict discards the model's
    hypothesis and the RAW question is searched — the pre-rewrite behaviour, never
    an ask-back and never a guess.
    """
    if has_frame(question):
        return False
    if not any(_echoes(candidate, prior) for prior in prior_user_turns or ()):
        return False
    # Both sides through :func:`_tokens`: comparing a punctuation-bearing subject
    # ("phep?") against stripped candidate tokens ("phep") would call a SURVIVING
    # subject missing and reject a legitimate resolution.
    return not set(_tokens(own_subject(question))) <= set(_tokens(candidate))


__all__ = [
    "BARE_DEICTIC", "DEICTIC", "DEICTIC_NOUN_HEADS", "DEMONSTRATIVES", "LEAD",
    "MIN_SUBJECT_TOKENS", "SWAP_JACCARD_TAU", "TRAIL", "bare_deictic_in_position",
    "deictic_nouns", "elided_quantity", "has_frame", "own_subject",
    "prior_user_questions", "question_swapped", "self_contained",
]
