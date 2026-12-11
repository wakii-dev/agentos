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
import unicodedata

#: Folded nouns that NAME a procedure (or the document describing one) rather than
#: ask about one: "tìm file HƯỚNG DẪN nhập kho" names a document; "hướng dẫn em
#: cách …" opens with it and stays a question (only a leading verb makes it an object).
TOPIC_NOUNS: tuple[str, ...] = ("quy trinh", "thu tuc", "huong dan")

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
    turn opens with an imperative or request verb ("chạy quy trình …", "tìm văn bản
    quy trình …") — a command naming a procedure, the noun is its object."""
    folded = _fold(text)
    if not _has_marker(folded):
        return False
    without_topic = _TOPIC_RE.sub(" ", folded)
    if _has_marker(without_topic):
        return False
    return leads_with_imperative(folded) or bool(_REQUEST_HEAD_RE.match(strip_leads(folded)))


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
#: ENDS on "chưa" (+ a closing particle): "… được duyệt chưa?", "… có chưa ạ?". A "chưa"
#: MID-turn is a negation ("đơn đã hủy nhưng hệ thống chưa hoàn điểm"), not a question (#2174).
_DONE_YET_RE = re.compile(r"\bda\b.*\bchua(?:\s+(?:a|nhi|vay|ha|em|anh|chi|nhe))*$")
_YET_END_RE = re.compile(r"\bchua(?:\s+(?:a|nhi|vay|ha|em|anh|chi|nhe))*$")


def asks_status(text: str) -> bool:
    """``True`` when the turn asks how far a run has got (read-only)."""
    from .grounding import is_question

    folded = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", _fold(text)))
    return bool(_STATUS_RE.search(folded) or _DONE_YET_RE.search(folded)
                or _YET_END_RE.search(folded.strip())
                or _AT_STEP_RE.search(folded)
                or (_RUN_NOUN_RE.search(folded) and is_question(text)))


#: Vietnamese INDEFINITE frames inside a request: "gì"/"nào" after "có" mean "any"
#: ("check sao kê xem CÓ LỖI GÌ không" = any error), and a closing "xem nào"/"đi nào" is a
#: hortative particle ("kéo dữ liệu về xem nào" = let's see). Neither asks the KB
#: anything; in a turn that is a REQUEST they are part of the work's object.
_INDEFINITE_RE = re.compile(r"\bco\b(?:\s+\w+){0,4}?\s+(?:gi|nao)\b")
_HORTATIVE_END_RE = re.compile(r"\b(?:xem|di)\s+nao(?:\s+(?:a|nhe|nha))*$")


def request_object(text: str) -> str:
    """The folded turn with its indefinite / hortative frames removed (pure)."""
    folded = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", _fold(text))).strip()
    return _HORTATIVE_END_RE.sub(" ", _INDEFINITE_RE.sub(" ", folded)).strip()


def asks_how(text: str) -> bool:
    """``True`` when the turn asks HOW/WHERE/WHEN something works.

    The gateway's reading of the shared marker set: identical to
    ``asks_for_information`` except that (1) a command naming a procedure
    (:func:`imperative_over_topic`) is NOT a question, and (2) in a turn that is a
    REQUEST (:func:`asks_to_do`) the indefinite "có … gì/nào" and hortative "… nào"
    frames are read as the object of the request, not as a question
    (:func:`request_object`) — "rà lại hoá đơn xem có sai sót gì ko" is work.
    """
    if not _has_marker(text):
        return False
    if imperative_over_topic(text):
        return False
    if asks_to_do(text):
        return _has_marker(request_object(text))
    return True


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
    "check", "ra soat", "ra lai", "soat", "keo", "lay", "tai", "load", "xuat", "ket xuat",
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


#: The only SURFACE spellings each folded marker syllable stands for (TD-2200). Folding
#: merges distinct words: "hồ sơ" / "hỗ trợ" / "họ tên" all fold to "ho", like the
#: particle "hộ". A token typed WITH diacritics is read as written; an unaccented token
#: cannot be told apart and keeps its folded reading.
MARKER_SURFACES: dict[str, tuple[str, ...]] = {
    "giup": ("giúp",), "ho": ("hộ",), "gium": ("giùm",), "nho": ("nhờ",),
    "lam": ("làm",), "on": ("ơn",), "xin": ("xin",),
    "nhe": ("nhé", "nhe"), "nha": ("nha",), "di": ("đi",), "voi": ("với",),
}
#: Vietnamese topic–comment "X thì <question>?": X names the situation asked about
#: ("xin nghỉ việc … thì sao?", "… thì có khác không?"), so a request word inside X
#: is not a request. Only the comment after the LAST "thì" is read for markers.
_TOPIC_THI_RE = re.compile(r"\bthi\b")
#: Surface check of the topic particle itself ("thì", not "thị trường" / "thí sinh").
_SURFACES: dict[str, tuple[str, ...]] = {**MARKER_SURFACES, "thi": ("thì",)}

#: REQUEST POSITION (spec kb-chat-answer-integrity R-3). Two request words are also a
#: plain syllable of nouns — "xin" ("vắc xin") and "hộ" ("thu hộ tiền", "bảo hộ", and
#: unaccented "ho so" = hồ sơ) — so they count only where Vietnamese puts a request,
#: read per clause:
#: * "xin" at the HEAD of a clause after politeness / a want-need modal
#:   (:data:`_HEAD_LEADS`), or right AFTER the person asking or such a modal
#:   (:data:`XIN_SUBJECTS`, or a name the gateway masked — «NAME_1»): "xin nghỉ phép",
#:   "chiều mai em xin off", "cho mình xin …", "«NAME_1» xin nghỉ phép";
#: * "hộ" FOLLOWED by the person helped / an object pronoun (:data:`REQUEST_ADDRESSEES`):
#:   "rà hộ t …", "thu hộ em khoản này". A turn that only ENDS on it is a request through
#:   its closing particle (:data:`REQUEST_FINALS`: "làm hộ nhé"), never bare — "đồ bảo
#:   hộ", "phí thu hộ" end a clause too.
#: "giúp", "giùm", "nhờ" and "làm ơn" are no syllable of another word (a differently
#: accented spelling is already masked by :data:`MARKER_SURFACES`) and count anywhere.
#: Word classes (pronouns, modals), not a list of nouns. When unsure the reading is
#: "no request": a missed request costs a KB answer, a false one hides the KB (R-7).
POSITIONAL_MARKERS: tuple[str, ...] = ("xin", "ho")
#: Folded first/second-person address terms, incl. chat spellings ("tớ", "t", "e", "c").
REQUEST_PERSONS: tuple[str, ...] = (
    "em", "anh", "chi", "minh", "toi", "tui", "tao", "to", "ban", "t", "e", "c")
REQUEST_ADDRESSEES: tuple[str, ...] = (*REQUEST_PERSONS, "cai", "voi")
#: Folded want/need modals a request follows ("muốn xin …", "cần xin …", "cho xin …").
_WANT_MODALS: tuple[str, ...] = ("muon", "can", "dinh", "cho")
XIN_SUBJECTS: tuple[str, ...] = (*REQUEST_PERSONS, *_WANT_MODALS)
#: Folded politeness / want-need modals that may open a clause before "xin …" ("em ơi
#: cho em xin …", "tôi muốn xin …"): :data:`_LEADS` minus the leads that ARE a request word.
_HEAD_LEADS: tuple[tuple[str, ...], ...] = tuple(sorted(
    {tuple(lead.split()) for lead in _LEADS if not {"giup", "nho"} & set(lead.split())}
    | {("cho", "minh"), ("cho", "toi")} | {(w,) for w in XIN_SUBJECTS},
    key=len, reverse=True))
#: Punctuation that closes a clause (a bracketed prefix "[FADS] Xin …" too).
_CLAUSE_SEP = r"[,;:.!?\n—–\[\](){}|]"
_CLAUSE_SEP_RE = re.compile(_CLAUSE_SEP)
#: One token: a masked identity (``redactor`` «TYPE_N», read as :data:`_IDENTITY`), a
#: number with its inner punctuation ("2.5 ngày", "8:30" close no clause), a word, or
#: clause punctuation.
_IDENTITY = "«»"
_TOKEN_RE = re.compile(r"«[a-z_]+_\d+»|\d+(?:[.,:/]\d+)+|\w+|" + _CLAUSE_SEP)
_FREE_RE = re.compile(r"\b(?:" + "|".join(
    re.escape(t) for t in REQUEST_MARKERS if t not in POSITIONAL_MARKERS) + r")\b")
#: Surface spellings of the address terms, so "tổ" / "bán" / "chỉ" are not read as one.
_SURFACES.update({"chi": ("chị",), "minh": ("mình",), "toi": ("tôi",), "to": ("tớ",),
                  "ban": ("bạn",), "cai": ("cái",)})


def _surface_folded(text: str) -> str:
    """The folded turn with every marker syllable whose SURFACE spelling is another word
    masked out (``_``); clause punctuation kept as its own token."""
    out = []
    raw = unicodedata.normalize("NFC", text or "").lower()
    for token in _TOKEN_RE.findall(raw):
        if token.startswith("«"):
            out.append(_IDENTITY)
            continue
        folded = token if _CLAUSE_SEP_RE.fullmatch(token) else _fold(token)
        forms = _SURFACES.get(folded)
        out.append("_" if forms and token != folded and token not in forms else folded)
    return " ".join(out)


def _request_scope(text: str, folded: str) -> str:
    """The part of the turn a request marker must sit in: the comment of a topic–comment
    question ("<topic> thì <question>"), else the whole turn."""
    from .grounding import is_question

    heads = [m.end() for m in _TOPIC_THI_RE.finditer(folded)]
    if not heads:
        return folded
    tail = folded[heads[-1]:].strip()
    words = _CLAUSE_SEP_RE.sub(" ", tail).strip()
    return tail if words and ("?" in (text or "") or is_question(words)) else folded


def _marker_in_position(words: list[str]) -> bool:
    """``True`` when one clause carries "xin" / "hộ" in REQUEST POSITION (R-3)."""
    for i, word in enumerate(words[:-1]):
        if words[i + 1] == "xin" and (word in XIN_SUBJECTS or word == _IDENTITY):
            return True
        if word == "ho" and i and words[i + 1] in REQUEST_ADDRESSEES:
            return True
    while words and (lead := next((x for x in _HEAD_LEADS if len(words) > len(x)
                                   and tuple(words[:len(x)]) == x), None)):
        words = words[len(lead):]
    return bool(words) and words[0] == "xin"


def has_request_marker(text: str) -> bool:
    """``True`` when the turn carries a request particle (:data:`REQUEST_MARKERS`) in
    REQUEST POSITION and no information/courtesy verb (:data:`INFO_VERBS`).

    A marker counts only as the word it is spelled (:data:`MARKER_SURFACES`); "xin" and
    "hộ" only in request position (:func:`_marker_in_position`: "xin nghỉ phép", "rà hộ
    em …", not "vắc xin", "thu hộ tiền", "hồ sơ"); and only outside the topic of a
    "… thì <question>" turn."""
    folded = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", _fold(text))).strip()
    scope = _request_scope(text, _surface_folded(text))
    flat = re.sub(r"\s+", " ", _CLAUSE_SEP_RE.sub(" ", scope)).strip()
    marked = bool(_FREE_RE.search(flat) or _FINAL_RE.search(flat))
    marked = marked or any(
        _marker_in_position(clause.split()) for clause in _CLAUSE_SEP_RE.split(scope))
    return marked and not _INFO_RE.search(folded)


def asks_to_do(text: str) -> bool:
    """``True`` when the turn REQUESTS work: opens with a work verb, or carries a
    request marker (:data:`REQUEST_MARKERS`) and no information/courtesy verb
    (:data:`INFO_VERBS`). Says nothing about WHICH work."""
    from .grounding import leads_with_work_verb

    if leads_with_work_verb(text) or _REQUEST_HEAD_RE.match(strip_leads(text)):
        return True
    return has_request_marker(text)


#: Folded nouns that name a RULE SET rather than a piece of work (spec
#: kb-chat-intent-access R-4): "quy định / chính sách / chế độ nghỉ phép" asks what the
#: rule says. A closed class of Vietnamese policy nouns, not phrasings of a workflow.
POLICY_NOUNS: tuple[str, ...] = ("quy dinh", "chinh sach", "che do", "quy che", "noi quy")
#: Folded objects that make a REQUEST one for information ("tìm thông tin về quy định …").
INFO_OBJECTS: tuple[str, ...] = ("thong tin", "tim hieu", "tra cuu")
#: Folded verbs that APPLY under a policy ("đăng ký chế độ thai sản", "nộp đơn …"): the
#: policy noun is then the object of work, so the turn is not a policy question.
APPLY_VERBS: tuple[str, ...] = ("dang ky", "nop", "lam don", "de nghi", "yeu cau")
_POLICY_RE = re.compile(r"\b(?:" + "|".join(re.escape(t) for t in POLICY_NOUNS) + r")\b")
_INFO_OBJ_RE = re.compile(r"\b(?:" + "|".join(re.escape(t) for t in INFO_OBJECTS) + r")\b")
_APPLY_RE = re.compile(r"\b(?:" + "|".join(re.escape(t) for t in APPLY_VERBS) + r")\b")


def asks_about_policy(text: str) -> bool:
    """``True`` when the turn asks what a POLICY says, not to do work under it (R-4).

    A policy noun (:data:`POLICY_NOUNS`), no apply verb (:data:`APPLY_VERBS`), and either
    no request at all ("tôi muốn hỏi quy định chế độ nghỉ phép", "chính sách nghỉ không
    lương") or a request whose object is information ("hãy tìm thông tin về quy định …").
    "xin nghỉ phép theo chế độ …" / "tạo đơn …" stay work. Pure, deterministic.
    """
    folded = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", _fold(text))).strip()
    if not _POLICY_RE.search(folded) or _APPLY_RE.search(folded):
        return False
    return not asks_to_do(text) or bool(_INFO_OBJ_RE.search(folded))


#: Closed classes of folded words that carry NO topic: greetings, acknowledgements,
#: address terms, closing particles, meta verbs about the conversation itself ("hỏi",
#: "giải thích"), deictics ("cái này", "vụ đó"), bare interrogatives and degree words
#: ("chút", "tí"). Word classes of Vietnamese chat, not phrasings of any capability.
CONTENTLESS_WORDS: dict[str, tuple[str, ...]] = {
    "greeting": ("chao", "alo", "oi", "hello", "hi"),
    "ack": ("ok", "oke", "okay", "okela", "vang", "da", "u", "uh", "uhm", "um", "duoc",
            "roi", "cam", "on", "thanks"),
    "address": ("anh", "chi", "em", "ban", "sep", "minh", "tui", "toi", "tao", "may",
                "moi", "nguoi", "ca", "nha", "ad", "admin", "he", "thong"),
    "particle": ("a", "nhe", "nha", "nhi", "ha", "vay", "the", "ak", "ah", "hen", "voi",
                 "di", "nao", "ta", "ma", "thi", "la", "ve"),
    "meta_verb": ("hoi", "giai", "thich", "noi", "biet", "luu", "y", "xem", "giup", "cho"),
    "deictic": ("cai", "nay", "vu", "chuyen", "do", "day", "kia"),
    "interrogative": ("sao", "gi", "khong", "ko", "k", "co", "can"),
    "degree": ("chut", "xiu", "ti", "teo"),
}
_CONTENTLESS = frozenset(w for words in CONTENTLESS_WORDS.values() for w in words)


def topic_free(text: str) -> bool:
    """``True`` when EVERY folded word of the turn is in :data:`CONTENTLESS_WORDS`.

    "anh ơi cho em hỏi chút được ko ạ", "chị giải thích giúp em cái này với?", "oke em
    nhé": a meta-turn about the conversation, with nothing a KB passage or a capability
    could match — the embedding still lands near SOME example (often a seed row of the
    same shape), so the decision must not come from cosine (OQ-R2-3). Pure.

    A turn the mood markers already read ("sao rồi?" = progress, a teach verb) is not
    topic-free: those markers name the topic by themselves.
    """
    words = re.sub(r"[^\w\s]", " ", _fold(text)).split()
    if not words or not all(w in _CONTENTLESS for w in words):
        return False
    return not (asks_status(text) or asks_to_teach(text))


__all__ = [
    "APPLY_VERBS", "INFO_OBJECTS", "POLICY_NOUNS", "asks_about_policy",
    "CONTENTLESS_WORDS", "request_object", "topic_free",
    "AUTOMATION_NOUNS", "INFO_VERBS", "REQUEST_FINALS", "REQUEST_HEADS",
    "REQUEST_MARKERS", "asks_to_do", "has_request_marker", "CREATE_VERBS", "IMPERATIVE_HEADS", "STATUS_MARKERS",
    "TEACH_MARKERS", "TOPIC_NOUNS", "asks_beyond_topic", "asks_how",
    "asks_status", "asks_to_teach", "imperative_over_topic", "leads_with_imperative",
    "strip_leads",
]
