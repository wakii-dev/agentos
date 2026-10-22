"""Deterministic (non-kNN) half of the T0 intent decision.

Split out of :mod:`services.runtime.ai.kb_answer_router` on 2026-10-15 for the
500-LOC guardrail (rules.md §6.2); the router re-exports both predicates, so
``kb_answer_router.*`` stays the ONE import surface and the T0 decision still has
a single owner (:func:`kb_answer_router.decide_intent` is the only caller).

Why these rules are NOT embeddings (rules.md §0 — engineer the harness, not
the model):

* :func:`asks_for_information` — "log nghỉ phép ở đâu em?" and "đăng ký nghỉ phép
  giúp em" share every content word and differ only in MOOD, which the embedding
  puts ~0.02 apart. A closed marker set decides it the same way every time.
* :func:`is_greeting_only` — a two-word greeting has almost no lexical surface, so
  it cannot reach the short-circuit bar (which must NOT be lowered: see
  ``kb_answer_router.BACKLOG_INTENTS``). The decidable property is not "does this
  look like a greeting" but "is there anything to look up".
* :func:`off_corpus_class` / :func:`asks_about_own_record` (R-15, added
  2026-10-16) — the two classes that can never be a DOCUMENTATION gap. Read only
  once a turn has already failed to answer, never to decide whether to answer;
  the long comment above them records why that cost asymmetry, and not a better
  classifier, is what licenses a deterministic recogniser here.

All of them are pure, folded through :func:`services.runtime.ai.kb_scope.fold`,
and fail in the SAFE direction: a miss costs the previous behaviour, a false
positive would answer a real question with a canned line.
"""
from __future__ import annotations

import re

from .kb_scope import fold

#: Markers of an INFORMATION-SEEKING question ("where / how / what procedure"),
#: folded so diacritics and casing do not matter. A question carrying one of these
#: asks us to EXPLAIN something; it is never a request to perform an action on the
#: employee's behalf. Deliberately excludes polite request tails ("được không",
#: "giúp em"), which are how a real action request is phrased.
_INFORMATIONAL = (
    "o dau", "dau ra", "the nao", "nhu the nao", "ra sao", "lam sao", "cach nao",
    "bang cach nao", "quy trinh", "thu tuc", "huong dan", "khi nao", "bao lau",
    "bao nhieu", "may ngay", "gom nhung gi", "can gi", "can nhung gi", "duong link",
    "o trang nao", "trang nao", "he thong nao", "cho ai", "ai duyet", "la gi",
)
#: v3 merge (``1fc34da``, pinned by ``test_intent_router.py::
#: test_what_questions_read_as_questions_wherever_the_object_sits``): a whole-word
#: "gì" also marks a question — "gồm những BƯỚC gì" puts the object between "những"
#: and "gì", which no fixed phrase covers; ``\bgi\b`` never matches "giúp".
_INFORMATIONAL_RE = re.compile(
    "|".join(re.escape(marker) for marker in _INFORMATIONAL) + r"|\bgi\b")

#: Folded GREETING / interjection openers. A message made of these and nothing
#: else carries no question at all — see :func:`is_greeting_only`.
_GREETING_WORDS = frozenset({
    "hi", "hey", "hello", "helo", "hallo", "halo", "chao", "xin", "alo", "allo",
    "yo", "morning", "dear", "tim",
})

#: Folded contentless INTERJECTIONS ("ủa", "hmm", "ok"). Kept apart from the
#: greetings because one of the two groups must be PRESENT (see below); these are
#: also what makes "ủa" a greeting-class turn rather than a policy question.
#:
#: Follow-up POINTERS ("thế", "vậy", "đây", "còn") are deliberately absent: a bare
#: "thế?" is a follow-up the R-29 rewrite can resolve against the thread, and
#: answering it with a greeting would take that away.
_INTERJECTIONS = frozenset({
    "ua", "u", "uh", "uk", "um", "umm", "uhm", "hm", "hmm", "hix",
    "hihi", "haha", "hehe", "ok", "oke", "okay", "oki", "oh", "ui", "oi",
})

#: Folded ADDRESS / politeness words that may accompany a greeting without making
#: it a question ("chào anh", "hi em ơi", "hello Tím nhé"). Never sufficient on
#: their own — a message of only these has no greeting marker and is left to the
#: kNN, because "anh chị" alone is more likely a truncated question.
_GREETING_FILLER = frozenset({
    "anh", "chi", "em", "ban", "minh", "ad", "admin", "bot", "tro", "ly",
    "nhe", "nha", "nhi", "nhen", "voi", "cho", "ha", "ak", "ah", "aa", "oi",
    "cai", "gi",
})


def asks_for_information(question: str) -> bool:
    """``True`` when ``question`` asks HOW/WHERE/WHEN something works.

    Deterministic, closed marker set — the Validation half of the T0 decision
    (rules.md §0: reliability comes from the harness, not from hoping the
    embedding separates two sentence MOODS that share every content word).
    """
    return bool(_INFORMATIONAL_RE.search(fold(question)))


def is_greeting_only(question: str) -> bool:
    """``True`` when ``question`` is ONLY a greeting / contentless interjection.

    R-8 (spec ``kb-clarify-intent-first``): "Hi Tím", "hello" and "ủa" came back
    from the 2026-10-15 CI run as ``abstained`` "Tím chưa thấy chỗ nào nói rõ việc
    này" + a ``kb_unanswered`` row — 0 of 3 greetings handled. The kNN tier cannot
    fix that by itself: a two-word greeting lands under ``TAU_SHORT_CIRCUIT``
    (which must NOT be lowered) and falls through to retrieval, which finds
    nothing.

    The rule: every word must be a greeting, an interjection or an address word,
    AND at least one must be an actual greeting/interjection. So "hi em" is
    smalltalk while "hi em, nghỉ phép năm mấy ngày" (content words) and a bare
    "anh chị" (no greeting marker, possibly a truncated question) both go on to
    the normal cascade. Numbers count as content, so "ủa 300.000 là sao" is not a
    greeting either.
    """
    found = [word for word in re.findall(r"[0-9a-z]+", fold(question or "")) if word]
    if not found:
        return False
    if any(word not in _GREETING_WORDS and word not in _INTERJECTIONS
           and word not in _GREETING_FILLER for word in found):
        return False
    return any(word in _GREETING_WORDS or word in _INTERJECTIONS for word in found)


# ── R-15 / N15: what is NOT a documentation gap ───────────────────────────────
#
# A ``kb_unanswered`` row means "a document SHOULD exist and does not". Two whole
# classes of question can never satisfy that, and both were being filed as
# documentation holes (measured on the retrieval bench 2026-10-16: 6/6 and 2/2
# ``out_of_scope`` turns, 4/5 and 3/4 ``transactional`` turns, with the pack's
# per-kind pass-rate at 1.0 — the defect was completely invisible in the score):
#
#   * **off-corpus** — the REFERENT lives outside the company: a market price, the
#     weather, a consumer recommendation, a text-service request. No internal
#     policy will ever carry it.
#   * **own record** — the answer is a fact about ONE employee (leave balance,
#     this month's payslip) or a WRITE on their behalf. That is a TOOL
#     (``leave_balance`` / ``leave_request``, spec D-4), not a document; filing it
#     as a missing document hides the real gaps and, worse, a retrieval answer to
#     "how many days do I have left" quotes the POLICY entitlement as if it were
#     the asker's balance (2 bench turns did exactly that — D-4 "tuyệt đối không
#     bịa số").
#
# **Why a closed marker set and not the kNN.** ``kb_answer_router`` already owns
# ``out_of_scope`` and ``action:leave_request`` as DATA (``kb_intent_example``),
# and its ``TAU_SHORT_CIRCUIT = 0.88`` bar must NOT be lowered — two attempts were
# measured and rejected (see that module), because a false positive there REFUSES
# an answerable policy question. These predicates are read at a different
# decision with the opposite cost structure: they are consulted only once the turn
# has ALREADY failed to answer, where a false positive costs the wording of a
# refusal and one unwritten backlog row, and a miss costs exactly today's
# behaviour. That asymmetry — not a better classifier — is what makes a
# deterministic recogniser the right tool here, and it is why these must never be
# used to decide whether to ANSWER.
#
# Both fail in the SAFE direction and both are factored so a single stray word
# cannot trigger them: an off-corpus class needs its own two-word idiom, and an
# own-record read needs a self-reference AND a record noun AND (for a balance) a
# "how much is left" idiom.

#: Off-corpus classes → the folded idioms that name one. The CLASS is the unit of
#: design: a new member is added only with a real failing turn behind it, and a
#: class nobody can name does not belong here (it degrades to today's behaviour).
_OFF_CORPUS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("market", ("gia vang", "gia co phieu", "gia chung khoan", "ty gia",
                "gia usd", "gia bitcoin", "gia dau")),
    ("weather", ("thoi tiet", "troi mua", "troi nang", "du bao thoi tiet",
                 "bao so", "co mua khong", "mua khong ta")),
    ("consumer", ("goi y quan", "quan ca phe", "quan an", "nha hang nao",
                  "phim gi", "phim nao", "bai hat", "nhac gi", "an gi ngon",
                  "o dau ngon")),
    ("text_service", ("dich giup", "dich ho", "dich sang tieng", "dich doan",
                      "dich cau", "viet ho", "lam tho", "chuyen cuoi",
                      "ke chuyen")),
)

#: The asker refers to THEMSELVES — a possessive or a "do it for me" tail. Never
#: sufficient alone (every polite Vietnamese question says "em").
_SELF_REFERENCE = ("cua em", "cua toi", "cua minh", "em con", "toi con",
                   "minh con", "giup em", "giup toi", "cho em xem", "cho toi xem",
                   "em xem", "cua ban than")

#: "How much do I have LEFT" — the idiom that separates a balance enquiry from a
#: question about the RULE ("phép năm được mấy ngày" is a policy question and must
#: stay one).
_REMAINING = ("con lai", "con bao nhieu", "con may", "chua dung", "da dung bao nhieu",
              "con du", "so du")

#: Per-employee records: the document only exists for one person.
_OWN_RECORD_NOUN = ("ngay phep", "phep nam", "ngay nghi phep", "bang luong",
                    "phieu luong", "bang cong", "so bao hiem", "ngay phep con",
                    "phep")

#: A WRITE on the asker's behalf — a request to DO something, not to explain it.
_WRITE_REQUEST = ("tao don", "gui don", "nop don", "lam don xin", "lam don nghi",
                  "dang ky nghi phep", "dat don", "xin nghi phep giup",
                  "tao giup don", "duyet don giup")

#: Per-employee DOCUMENTS (no "how much is left" idiom — the request is the file).
_OWN_DOCUMENT = ("bang luong", "phieu luong", "bang cong", "so bao hiem")

#: The PROCEDURE/LOCATION half of :data:`_INFORMATIONAL` — derived from that one
#: list so the two cannot drift. The QUANTITY markers are excluded on purpose:
#: "bao nhiêu" / "mấy ngày" are how a BALANCE is asked as much as how a RULE is
#: ("tôi còn bao nhiêu ngày phép" vs "phép năm được mấy ngày"), so vetoing on them
#: hid every balance question behind the policy path. What actually separates the
#: two is the self-reference plus the "còn lại" idiom below, not the question word.
_QUANTITY_MARKERS = frozenset({"bao nhieu", "may ngay", "bao lau"})
_PROCEDURE_RE = re.compile("|".join(
    re.escape(marker) for marker in _INFORMATIONAL
    if marker not in _QUANTITY_MARKERS))


def off_corpus_class(question: str) -> str:
    """The off-corpus class ``question`` belongs to, or ``""`` (R-15).

    The class name travels so the log and the metric can say WHICH class fired —
    a bare boolean would make the rule unfalsifiable in production.
    """
    folded = fold(question or "")
    for name, markers in _OFF_CORPUS:
        if any(marker in folded for marker in markers):
            return name
    return ""


def asks_about_own_record(question: str) -> bool:
    """``True`` when the answer is the ASKER's own HR record, or a write on it.

    Routes to the leave tools' contract (spec D-4) instead of the document
    backlog. Checked in this order, each step needing more than one signal:

    1. a PROCEDURE/LOCATION question wins outright — "log đơn nghỉ phép thì làm ở
       đâu" and "làm đơn xin nghỉ phép thế nào" ask how a process works, which a
       document can and should answer, so the turn stays on the policy path and
       still files a gap when nothing covers it;
    2. a WRITE request ("tạo đơn xin nghỉ phép giúp tôi");
    3. a BALANCE read — self-reference + a "how much is left" idiom + a record
       noun ("em còn bao nhiêu ngày phép");
    4. an OWN-DOCUMENT read — self-reference + a per-employee document
       ("cho em xem bảng lương tháng này của em").

    Step 1 reuses the router's own definition of "this asks how something works"
    (:data:`_INFORMATIONAL`, minus the quantity markers — see
    :data:`_PROCEDURE_RE`), so there is ONE such definition rather than a second,
    drifting copy.
    """
    folded = fold(question or "")
    if _PROCEDURE_RE.search(folded):
        return False
    if any(marker in folded for marker in _WRITE_REQUEST):
        return True
    if not any(marker in folded for marker in _SELF_REFERENCE):
        return False
    if any(marker in folded for marker in _REMAINING):
        return any(noun in folded for noun in _OWN_RECORD_NOUN)
    return any(noun in folded for noun in _OWN_DOCUMENT)


#: The cascade tier a transactional / own-record turn ends on. Defined HERE, with
#: the guard that recognises those questions (:func:`asks_about_own_record`), and
#: re-exported as ``kb_answer_frames.TIER_ACTION`` so the string exists once.
ACTION_TIER = "T0_action"


def leave_next_step(tier: str, turn: object) -> dict[str, object] | None:
    """``next_step`` for a turn that ended on :data:`ACTION_TIER` — v3: always ``None``.

    Spec D-4 / R-15: these turns are the ones the KB must NOT answer from a document
    (the asker wants a fact about themselves, or a write). In v2 the next step came
    from the HR leave tool (``tools/hr_leave_tools.answer_next_step``). v3 does NOT
    port that tool (spec kb-v2-port: "v2's leave card in chat" is out of scope): an
    action or own-record request belongs to the **Intent Gateway**
    (``services/runtime/intent/gateway.py``, ADR-0064), which routes ``workflow:*`` /
    Cowork / MCP turns before the ``kb:*`` branch is ever entered. A second, KB-side
    path to an HR source would be exactly the "second path" rules §13.1 forbids.

    ``None`` keeps v2's documented meaning — "say nothing extra": the refusal copy of
    :data:`ACTION_TIER` still goes out, it just carries no connection hint, because
    the answer path cannot observe an HR source and must not claim one. The function
    stays (one gate, so neither T0 branch can forget it and no other tier acquires a
    next step); ``turn`` is not read.
    """
    del tier, turn  # v3: the Intent Gateway, not the KB turn, owns the action path
    return None


__all__ = ["ACTION_TIER", "asks_about_own_record", "asks_for_information",
           "is_greeting_only", "leave_next_step", "off_corpus_class"]
