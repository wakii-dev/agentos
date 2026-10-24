"""Turn MOOD for the Intent Gateway: asking HOW vs asking to DO (spec R-2).

Harness component: **Validation** — a closed, diacritic-folded marker set,
deterministic and free, decides what the embedding cannot (two sentences that
share every content word but differ in mood).

The marker set itself is NOT redefined here: it is ``kb_answer_router.
asks_for_information``, measured and tuned on real HR turns (§6.4 — one copy).
This module only fixes ONE generic gap in how the gateway READS it
(spec tax-reconciliation-onboarding G-1 / R-2):

* ``quy trình`` / ``thủ tục`` are NOUNS that name a procedure. In "quy trình
  nghỉ phép thế nào" they sit next to a real question marker, but in
  "chạy quy trình đối soát thuế" they are just the object of an imperative verb.
  Treating the noun alone as "asks how" made every such command look like a
  question and pushed it to the KB.

Rule (pure, no model): a turn ASKS HOW when it carries an informational marker
OTHER than those nouns, or when it carries only the nouns and does NOT open with
an imperative verb. A turn whose only marker is the noun AND which opens with an
imperative verb is a COMMAND about a named procedure — the gateway sends it to
the decision tier (``router.decide`` → ``t1``), which chooses among the
candidates the kNN offered. The marker no longer FORCES the outcome either way.

The KB router (``kb_answer_router.decide_intent``) is deliberately left as it
is: Portal turns now reach it only after the gateway has routed them to
``kb:*`` (R-1), so its closed-label downgrade can no longer swallow a command.
"""
from __future__ import annotations

import re

#: Folded nouns that NAME a procedure rather than ask about one.
TOPIC_NOUNS: tuple[str, ...] = ("quy trinh", "thu tuc")

#: Folded verbs that open a command ("chạy …", "thực hiện …", "run …").
IMPERATIVE_HEADS: tuple[str, ...] = (
    "chay", "thuc hien", "bat dau", "khoi chay", "kich hoat", "tien hanh",
    "run", "start", "lam",
    # Creation verbs are imperatives too: in "dạy em quy trình X" / "tạo quy trình
    # mới …" the procedure noun is their OBJECT, not a question (same rule as "chạy").
    "day", "tao", "them",
)

#: Folded politeness that may precede the verb ("em ơi chạy …", "giúp em chạy …").
#: Longest first so "giup em" is consumed before "giup".
_LEADS: tuple[str, ...] = tuple(sorted((
    "em oi", "anh oi", "chi oi", "tim oi", "ban oi", "oi", "hay", "lam on",
    "giup em", "giup anh", "giup chi", "giup minh", "giup", "cho em", "cho anh",
    "cho chi", "nho em", "nho", "em", "anh", "chi", "minh", "vui long",
), key=len, reverse=True))

#: Folded phrases that ask to CREATE an automation (teach), not run one. A run
#: label on such a turn goes to the decision tier, which sees ``teach`` among the
#: candidates (same pattern as asks-how: the marker routes to T1, never decides).
#: VERB phrases only — the noun "việc tự động" (an automation) names the thing, it
#: does not ask to create one ("tiến độ mấy việc tự động" is a status question).
TEACH_MARKERS: tuple[str, ...] = (
    "day em", "day he thong", "day cho", "day nhan vien so", "day viec",
    "tao quy trinh", "tao viec", "tao nhan vien so", "tao mot nhan vien so",
    "them viec tu dong", "them quy trinh", "tu dong hoa",
)

#: Folded phrases that ask HOW FAR a run has got ("xong chưa", "chạy tới đâu rồi").
#: Read-only by construction: they select the ``status`` twin of a workflow label,
#: never a run (spec tax-reconciliation-onboarding R-1).
STATUS_MARKERS: tuple[str, ...] = (
    "xong chua", "chua xong", "toi dau", "den dau", "sao roi", "tien do",
    "trang thai", "buoc may", "nao roi",
)

#: Folded CREATION verbs and the automation nouns they take as object: "tạo giúp chị
#: một quy trình …", "thiết lập quy trình mới …", "tạo automation …". A verb of this
#: class within a few words of such a noun asks for something NEW (teach). Classes,
#: not phrases: the fixed ``TEACH_MARKERS`` missed every word order but one.
CREATE_VERBS: tuple[str, ...] = ("tao", "them", "thiet lap", "xay dung", "cai dat")
AUTOMATION_NOUNS: tuple[str, ...] = (
    "quy trinh", "viec tu dong", "tu dong", "automation", "workflow", "nhan vien so", "bot",
)
_CREATE_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(v) for v in CREATE_VERBS) + r")\b(?:\s+\w+){0,4}?\s+"
    r"(?:" + "|".join(re.escape(n) for n in AUTOMATION_NOUNS) + r")\b")

#: Run-progress frames beyond ``STATUS_MARKERS``: "lần chạy …" asked as a question,
#: and "đang (ở/chạy/tới) bước …" (which step it is on now). "bước" alone is not one:
#: "gồm những bước gì" asks about the procedure.
_RUN_NOUN_RE = re.compile(r"\blan chay\b")
_AT_STEP_RE = re.compile(r"\bdang (?:o |chay |toi |den )?buoc\b")

_TEACH_RE = re.compile(r"\b(?:" + "|".join(re.escape(t) for t in TEACH_MARKERS) + r")\b")
_STATUS_RE = re.compile(r"\b(?:" + "|".join(re.escape(t) for t in STATUS_MARKERS) + r")\b")
_TOPIC_RE = re.compile(r"\b(?:" + "|".join(re.escape(t) for t in TOPIC_NOUNS) + r")\b")
_HEAD_RE = re.compile(r"^(?:" + "|".join(re.escape(h) for h in IMPERATIVE_HEADS) + r")\b")


def _fold(text: str) -> str:
    from services.runtime.ai.kb_scope import fold

    return fold(text)


def _has_marker(text: str) -> bool:
    from services.runtime.ai.kb_answer_router import asks_for_information

    return asks_for_information(text)


def strip_leads(text: str) -> str:
    """The folded turn with leading politeness removed ("em ơi giúp em chạy …")."""
    rest = re.sub(r"[^\w\s]", " ", _fold(text)).strip()
    rest = re.sub(r"\s+", " ", rest)
    changed = True
    while changed and rest:
        changed = False
        for lead in _LEADS:
            if rest == lead or rest.startswith(lead + " "):
                rest = rest[len(lead):].strip()
                changed = True
                break
    return rest


def leads_with_imperative(text: str) -> bool:
    """``True`` when the folded turn opens with a command verb (after politeness)."""
    return bool(_HEAD_RE.match(strip_leads(text)))


def imperative_over_topic(text: str) -> bool:
    """``True`` when the ONLY informational marker is a procedure noun and the
    turn opens with an imperative verb — a command naming a procedure."""
    folded = _fold(text)
    if not _has_marker(folded):
        return False
    without_topic = _TOPIC_RE.sub(" ", folded)
    return not _has_marker(without_topic) and leads_with_imperative(folded)


def asks_to_teach(text: str) -> bool:
    """``True`` when the turn asks to CREATE / teach an automation."""
    folded = re.sub(r"[^\w\s]", " ", _fold(text))
    folded = re.sub(r"\s+", " ", folded)
    return bool(_TEACH_RE.search(folded) or _CREATE_RE.search(folded))


def asks_beyond_topic(text: str) -> bool:
    """``True`` when the turn carries an informational marker OTHER than a procedure
    noun — the noun is the OBJECT of a create/run verb, not a question."""
    return _has_marker(_TOPIC_RE.sub(" ", _fold(text)))


#: The Vietnamese "has it happened yet?" frame: "đã <verb> … chưa", or a turn that
#: ENDS on "chưa" (+ a closing particle): "… được duyệt chưa?", "… có chưa ạ?".
_DONE_YET_RE = re.compile(r"\bda\b.*\bchua\b")
_YET_END_RE = re.compile(r"\bchua(?:\s+(?:a|nhi|vay|ha|em|anh|chi|nhe))*$")


def asks_status(text: str) -> bool:
    """``True`` when the turn asks how far a run has got (read-only)."""
    from .grounding import is_question

    folded = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", _fold(text)))
    return bool(_STATUS_RE.search(folded) or _DONE_YET_RE.search(folded)
                or _YET_END_RE.search(folded.strip())
                or _AT_STEP_RE.search(folded)
                or (_RUN_NOUN_RE.search(folded) and is_question(text)))


def asks_how(text: str) -> bool:
    """``True`` when the turn asks HOW/WHERE/WHEN something works.

    The gateway's reading of the shared marker set: identical to
    ``asks_for_information`` except that a command naming a procedure
    (:func:`imperative_over_topic`) is NOT a question.
    """
    if not _has_marker(text):
        return False
    return not imperative_over_topic(text)


#: Folded words that make a turn a REQUEST to have something done, anywhere in the
#: turn ("… giúp em", "… hộ cái", "xin nghỉ …"). A closed class of Vietnamese request
#: markers, not phrasings of any workflow.
REQUEST_MARKERS: tuple[str, ...] = ("giup", "ho", "gium", "lam on", "nho", "xin")
#: Closing particles that make a turn a request ONLY at its end ("… đi", "… nhé",
#: "… giúp mình với"): mid-turn "với"/"đi" are a preposition/verb ("áp dụng với ai?").
REQUEST_FINALS: tuple[str, ...] = ("nhe", "nha", "di", "voi")
_TRAILING = r"(?:\s+(?:a|nhe|nha|nhi|nao|em|anh|chi|minh|tui|toi|ha))*$"
_FINAL_RE = re.compile(r"\b(?:" + "|".join(REQUEST_FINALS) + r")" + _TRAILING)
#: Folded verbs that OPEN a request for work beyond :data:`.grounding.WORK_VERBS`
#: (chat shorthand and loan words: "check …", "kéo data …", "xuất file …").
REQUEST_HEADS: tuple[str, ...] = (
    "check", "ra soat", "soat", "keo", "lay", "tai", "load", "xuat", "ket xuat",
    "tim", "search", "cap quyen", "mo quyen", "thu hoi", "reset", "huy", "day",
)
_REQUEST_HEAD_RE = re.compile(r"^(?:" + "|".join(re.escape(h) for h in REQUEST_HEADS) + r")\b")
_REQUEST_RE = re.compile(r"\b(?:" + "|".join(re.escape(t) for t in REQUEST_MARKERS) + r")\b")


#: Folded verbs whose OBJECT is information or courtesy, not work: "cho em hỏi … với",
#: "giải thích giúp em …", "em chào anh nhé". A request marker next to one of these
#: asks for an answer, so the turn is not a work request.
INFO_VERBS: tuple[str, ...] = (
    "hoi", "giai thich", "huong dan", "tu van", "thac mac", "chao", "cam on",
)
_INFO_RE = re.compile(r"\b(?:" + "|".join(re.escape(t) for t in INFO_VERBS) + r")\b")


def has_request_marker(text: str) -> bool:
    """``True`` when the turn carries a request particle (:data:`REQUEST_MARKERS`) and
    no information/courtesy verb (:data:`INFO_VERBS`)."""
    folded = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", _fold(text))).strip()
    marked = bool(_REQUEST_RE.search(folded) or _FINAL_RE.search(folded))
    return marked and not _INFO_RE.search(folded)


def asks_to_do(text: str) -> bool:
    """``True`` when the turn REQUESTS work: opens with a work verb, or carries a
    request marker (:data:`REQUEST_MARKERS`) and no information/courtesy verb
    (:data:`INFO_VERBS`). Says nothing about WHICH work."""
    from .grounding import leads_with_work_verb

    if leads_with_work_verb(text) or _REQUEST_HEAD_RE.match(strip_leads(text)):
        return True
    return has_request_marker(text)


__all__ = [
    "AUTOMATION_NOUNS", "INFO_VERBS", "REQUEST_FINALS", "REQUEST_HEADS",
    "REQUEST_MARKERS", "asks_to_do", "has_request_marker", "CREATE_VERBS", "IMPERATIVE_HEADS", "STATUS_MARKERS",
    "TEACH_MARKERS", "TOPIC_NOUNS", "asks_beyond_topic", "asks_how",
    "asks_status", "asks_to_teach", "imperative_over_topic", "leads_with_imperative",
    "strip_leads",
]
