"""Name grounding for the Intent Gateway: which workflow does a turn NAME?

Harness component: **Context** — the router grounds a turn in the caller's own
workflow NAMES (the rows RBAC already allowed, :mod:`.context`), deterministically
and on diacritic-folded tokens. Nothing here calls a model.

Three generic gaps this closes (overnight-debt-burndown S1, intent golden
2026-10-20 §2.3 + TD-0614):

* **Status granularity.** "sao kê chạy tới đâu rồi" names a workflow ⇒ that
  workflow's runs; "check trạng thái giúp em" names none ⇒ the caller's latest
  runs. The embedding cannot tell the two apart (bare-``status`` and
  ``status:<id>`` examples overlap); token overlap with the allowed names can.
* **Unaccented commands.** "chay quy trinh sao ke ngan hang" and the accented
  title "Đối soát sao kê ngân hàng" fold to the same tokens, so a command that
  names exactly one workflow is grounded here instead of being left to a decision
  tier that reads the unaccented text as a question.
* **Near-duplicate names (TD-0614).** Two workflows whose names share most of
  their words, and a turn that mentions none of the words that tell them apart,
  is ambiguous by construction — the gateway must ASK, never pick one.

A command is recognised by a closed verb CLASS (run verbs + back-office work
verbs, :data:`WORK_VERBS`) and the absence of any interrogative word
(:data:`INTERROGATIVES`) — never by one particular word.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Iterable, Mapping

#: Function words that carry no identity when they appear in a workflow name or a
#: turn (procedure nouns, connectives, calendar words). Folded.
STOP_TOKENS: frozenset[str] = frozenset({
    "quy", "trinh", "thu", "tuc", "viec", "va", "cho", "cua", "theo", "cac",
    "tu", "voi", "la", "moi", "lan", "ngay", "thang", "nam", "tuan", "hom",
    "nay", "qua", "em", "anh", "chi", "minh", "giup", "nhe", "nha", "di", "a",
})

#: Back-office WORK verbs (folded, multi-syllable first so they match whole). A turn
#: that opens with one of these, or with a run verb (``mood.IMPERATIVE_HEADS``),
#: and asks nothing is a command about the work it names.
WORK_VERBS: tuple[str, ...] = (
    "tong hop", "doi soat", "doi chieu", "kiem tra", "cap nhat", "ghi nhan",
    "tra cuu", "bao cao", "tai", "gop", "lap", "xuat", "nhap", "tinh", "gui",
    "lay", "sap",
)

#: Closed class of Vietnamese interrogative words/particles (folded, whole word).
#: Any of them makes the turn a question, so it is never grounded as a command.
INTERROGATIVES: tuple[str, ...] = (
    "nao", "khong", "ko", "chua", "gi", "sao", "ai", "dau", "may", "bao nhieu",
    "bao lau", "ha", "hong", "nhi", "the nao", "vay",
)
#: "sao" asks "why/how" except in the noun "sao kê" (a bank statement).
_NOT_INTERROGATIVE_AFTER = {"sao": "ke"}

#: Minimum overlap (content tokens) for a turn to NAME a workflow, and for two
#: names to be near-duplicates. Two tokens = one Vietnamese two-syllable word
#: ("sao kê", "thuế" + "đối soát"), the smallest unit that names work.
MIN_OVERLAP = 2
#: Two names are near-duplicates when they share at least this share of the
#: SHORTER name's content tokens.
NEAR_DUPLICATE_SHARE = 0.5

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_INTERROGATIVE_RE = re.compile(r"\b(?:" + "|".join(
    re.escape(w) + (rf"(?!\s+{_NOT_INTERROGATIVE_AFTER[w]}\b)"
                    if w in _NOT_INTERROGATIVE_AFTER else "")
    for w in INTERROGATIVES) + r")\b")


def _fold(text: str) -> str:
    from services.runtime.ai.kb_scope import fold

    return fold(text)


def tokens(text: str) -> frozenset[str]:
    """Folded content tokens of ``text`` (stop tokens removed)."""
    return frozenset(t for t in _TOKEN_RE.findall(_fold(text)) if t not in STOP_TOKENS)


def is_question(text: str) -> bool:
    """``True`` when the turn carries a question mark or an interrogative word."""
    return "?" in (text or "") or bool(_INTERROGATIVE_RE.search(
        re.sub(r"[^\w\s]", " ", _fold(text))))


#: The WH-subset of :data:`INTERROGATIVES`: words that ask for information and have no
#: second reading as a negation ("không"/"chưa" also mean "not"/"not yet" in a
#: request — "phiếu thu chưa lên Bravo, đẩy lại giúp em") or a noun ("mấy"/"máy").
WH_INTERROGATIVES: tuple[str, ...] = ("nao", "gi", "ai", "dau", "bao nhieu", "sao")
_WH_RE = re.compile(r"\b(?:" + "|".join(
    re.escape(w) + (rf"(?!\s+{_NOT_INTERROGATIVE_AFTER[w]}\b)"
                    if w in _NOT_INTERROGATIVE_AFTER else "")
    for w in WH_INTERROGATIVES) + r")\b")


def asks_wh(text: str) -> bool:
    """``True`` when the turn carries a question mark or a WH word (:data:`WH_INTERROGATIVES`)."""
    return "?" in (text or "") or bool(_WH_RE.search(re.sub(r"[^\w\s]", " ", _fold(text))))


#: The yes/no frame: a turn that ENDS on "không"/"ko"/"k"/"hông"/"chưa" (+ closing
#: particles) asks; the same words mid-turn are negations ("phiếu thu chưa lên Bravo,
#: hoá đơn không khớp …" — a complaint about work, TD-2205). Folded particle → the
#: only SURFACE spellings it stands for: "hỏng" (broken) also folds to "hong", so an
#: ACCENTED token is read as written; an unaccented one keeps its folded reading
#: (the same rule as :data:`.mood.MARKER_SURFACES`). "ko"/"k" are chat spellings.
YES_NO_SURFACES: dict[str, tuple[str, ...]] = {
    "khong": ("không",), "hong": ("hông",), "chua": ("chưa",), "ko": (), "k": (),
}
#: Closing particles / address terms that may follow the yes/no particle (folded).
_YES_NO_CLOSERS = frozenset(
    ("a", "ah", "nhi", "nhe", "vay", "ha", "ta", "em", "anh", "chi", "ban", "ad"))


def asks_yes_no(text: str) -> bool:
    """``True`` when the turn ends on a yes/no particle (:data:`YES_NO_SURFACES`),
    spelled as that particle, before any closing particles."""
    words = re.findall(r"\w+", unicodedata.normalize("NFC", text or "").lower())
    while words and _fold(words[-1]) in _YES_NO_CLOSERS:
        words.pop()
    if not words:
        return False
    last = words[-1]
    folded = _fold(last)
    forms = YES_NO_SURFACES.get(folded)
    return forms is not None and (last == folded or last in forms)


#: :data:`INTERROGATIVES` without the yes/no particles, which ask only at the END of a turn.
_NOT_YES_NO_RE = re.compile(r"\b(?:" + "|".join(
    re.escape(w) + (rf"(?!\s+{_NOT_INTERROGATIVE_AFTER[w]}\b)"
                    if w in _NOT_INTERROGATIVE_AFTER else "")
    for w in INTERROGATIVES if w not in YES_NO_SURFACES) + r")\b")


def asks_question(text: str) -> bool:
    """:func:`is_question` with "không"/"chưa"/"ko"/"hông" read as a question only at the end.

    Có dấu "?", từ hỏi khác (nào, gì, mấy, thế nào …) ở bất kỳ đâu, hoặc kết thúc bằng tiểu từ
    có/không (:func:`asks_yes_no`); "không"/"chưa" giữa câu là phủ định ("KH nhận được OTP dù
    không thao tác, nhờ team kiểm tra giúp" — #2698, cùng lý do TD-2205).
    """
    # A question mark or a yes/no ending asks / Dấu "?" hoặc tiểu từ hỏi ở cuối câu là hỏi
    if "?" in (text or "") or asks_yes_no(text):
        return True
    # Any other interrogative word anywhere asks / Từ hỏi khác ở bất kỳ đâu vẫn là hỏi
    return bool(_NOT_YES_NO_RE.search(re.sub(r"[^\w\s]", " ", _fold(text))))


def leads_with_work_verb(text: str) -> bool:
    """``True`` when the turn opens (after politeness) with a run or work verb."""
    from .mood import leads_with_imperative, strip_leads

    if leads_with_imperative(text):
        return True
    rest = strip_leads(text)
    return any(rest == verb or rest.startswith(verb + " ") for verb in WORK_VERBS)


def is_command(text: str) -> bool:
    """A command to RUN existing work: opens with a verb of the class (not a creation
    verb — "tạo …" names something NEW), asks nothing, asks no progress."""
    from .mood import CREATE_VERBS, asks_how, asks_status, asks_to_teach, strip_leads

    rest = strip_leads(text)
    if any(rest == verb or rest.startswith(verb + " ") for verb in CREATE_VERBS):
        return False
    return (leads_with_work_verb(text) and not is_question(text)
            and not asks_how(text) and not asks_status(text)
            and not asks_to_teach(text))


def bigrams(text: str) -> frozenset[tuple[str, str]]:
    """Adjacent folded token pairs, skipping pairs made only of stop tokens.

    Vietnamese words are mostly two syllables ("sao kê", "tồn kho", "bảng lương"), so
    a shared PAIR is evidence of a shared word, while shared single syllables are
    often noise ("doanh SỐ … cửa HÀNG" vs "SỔ phụ ngân HÀNG").
    """
    seq = _TOKEN_RE.findall(_fold(text))
    return frozenset((a, b) for a, b in zip(seq, seq[1:])
                     if not (a in STOP_TOKENS and b in STOP_TOKENS))


def overlaps(text: str, names: Mapping[str, str]) -> dict[str, tuple[int, int]]:
    """``{workflow_id: (shared word pairs, shared content tokens)}``, no-evidence dropped.

    A name counts only with at least one shared pair AND :data:`MIN_OVERLAP` shared
    tokens; the tuple orders candidates (pairs first, then tokens).
    """
    said, said_pairs = tokens(text), bigrams(text)
    out: dict[str, tuple[int, int]] = {}
    for wid, name in names.items():
        score = (len(said_pairs & bigrams(name)), len(said & tokens(name)))
        if score[0] >= 1 and score[1] >= MIN_OVERLAP:
            out[wid] = score
    return out


def named_workflow(text: str, names: Mapping[str, str], *,
                   prefer: str | None = None) -> str | None:
    """The ONE workflow id the turn names, or ``None`` (none, or an unresolved tie).

    Unique best score (:func:`overlaps`). A tie is resolved only toward ``prefer``
    (the router's own nearest workflow) when it is one of the tied names; otherwise
    the caller keeps its own, safer path.
    """
    scored = overlaps(text, names)
    if not scored:
        return None
    best = max(scored.values())
    winners = [wid for wid, score in scored.items() if score == best]
    if len(winners) == 1:
        return winners[0]
    return prefer if prefer in winners else None


def status_or_run(label: str, text: str, allowed: Any) -> str:
    """The label a chosen ``status`` / ``status:<id>`` becomes: the workflow the turn
    NAMES (else bare ``status``), or ``workflow:<id>`` when the turn is a COMMAND.

    "Chạy quy trình INC-15.1 cho ticket X" shares every content word with the
    workflow's ``status:`` twin (both are generated from the same name), so whichever
    stage chose the status label, an imperative that asks no progress
    (:func:`is_command`) is the run (#2147) — it still meets the confirm card, the
    near-duplicate check and the S5 gate. Only a workflow the caller may run
    (``allowed``, RBAC) counts; none named ⇒ stays a read.
    """
    ident = label.split(":", 1)[1] if ":" in label else None
    named = named_workflow(text, allowed.names, prefer=ident)
    if named and is_command(text) and f"workflow:{named}" in allowed:
        return f"workflow:{named}"
    return f"status:{named}" if named else "status"


def strip_code(name: str) -> str:
    """``name`` without its leading use-case code (``examples.CODE_RE``) and separator."""
    from .examples import CODE_RE

    m = CODE_RE.match(name or "")
    return (name or "")[m.end():].lstrip(" -–:") if m else (name or "")


def near_duplicate(a: str, b: str) -> bool:
    """``True`` when names ``a`` and ``b`` share most of the shorter one's words.

    The leading use-case code is not a word of the work ("INC-03.1" splits into
    ``inc``/``03``/``1``), so it is dropped first (spec ams-workflow-name-prefix D-5);
    :func:`overlaps` / :func:`separates` keep it — a turn that SAYS the code names one."""
    ta, tb = tokens(strip_code(a)), tokens(strip_code(b))
    shared = ta & tb
    if len(shared) < MIN_OVERLAP or not ta or not tb:
        return False
    return len(shared) / min(len(ta), len(tb)) >= NEAR_DUPLICATE_SHARE


def separates(text: str, chosen: str, other: str) -> bool:
    """``True`` when the turn mentions a word only ``chosen``'s name has, and no
    word only ``other``'s name has — i.e. the turn itself tells them apart."""
    said, tc, to = tokens(text), tokens(chosen), tokens(other)
    return bool(said & (tc - to)) and not (said & (to - tc))


def confusable_with(
    text: str, chosen_id: str, candidate_ids: Iterable[str], names: Mapping[str, str],
) -> tuple[str, ...]:
    """Other candidate workflow ids the turn cannot tell apart from ``chosen_id``.

    Empty ⇒ the choice is safe to route. Non-empty ⇒ the gateway clarifies with
    ``chosen_id`` plus these (TD-0614: near-duplicate names never pick one).
    """
    chosen_name = names.get(chosen_id)
    if not chosen_name:
        return ()
    out: list[str] = []
    for wid in candidate_ids:
        name = names.get(wid)
        if wid == chosen_id or not name or wid in out:
            continue
        if near_duplicate(chosen_name, name) and not separates(text, chosen_name, name):
            out.append(wid)
    return tuple(out)


__all__ = [
    "INTERROGATIVES", "MIN_OVERLAP", "NEAR_DUPLICATE_SHARE", "STOP_TOKENS",
    "WORK_VERBS", "YES_NO_SURFACES", "asks_question", "asks_wh", "asks_yes_no",
    "confusable_with", "is_command", "is_question",
    "bigrams", "leads_with_work_verb", "named_workflow", "near_duplicate", "overlaps",
    "separates", "status_or_run", "tokens",
]
