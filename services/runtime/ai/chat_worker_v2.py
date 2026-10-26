"""The chat doors of compose-v2 / v3 sessions (spec teach-compose-v2 R-9, R-14, D-20, D-29, D-36).

Split out of ``chat_worker_tools`` (500-LOC guardrail): the v1 executor hands every session
that is not v1 to :func:`exec_build_team_v2` before the v1 composer is reached.

* ``element_id`` in the tool input (or ``answer: true``) ⇒ the person's message of THIS
  turn is the answer to an open IR question ⇒ ``process_ir.clarify.answer_v2`` (IR patch →
  re-validate → recompose). The answer text is the person's own sanitized words
  (``TurnState.user_message``), never the model's paraphrase.
* otherwise ⇒ the D-20 v2 propose entry (``version.v2_propose_for``).
* an unknown compose version ⇒ the refusal of ``version.v1_compose_refusal``.

The turn already passed the ``teams_chat`` input guard (``chat_worker_guard.guard_input_frame``)
and its final reply passes the output guard — this module adds no new conversational
surface. The tool result carries ids / reasons / counts only (no customer text), so it needs
no redaction on its way back to the model.

**v3 lesson turns** (:func:`lesson_turn`, D-29/D-36): from the skills phase on, a chat turn of
a v3 session never reaches the agentic loop. It is stored redacted and booked to ONE skill by
the deterministic topic router BEFORE any model call; then exactly one skill-loop act follows:
a correction of that skill (bounded context, evidence gate, lock rule), the confirmation of a
pending route ("Bước C"), an unlock the teacher confirmed ("Có" to Tím's unlock question —
never inferred; any other answer declines it: cleared, the skill stays locked), "Bước này
không cần." ⇒ remove, "Thêm bước …" ⇒ add, a wiring sentence ⇒ a
pending wiring proposal, or nothing (a question / navigation, answered from the IR). Tím's
reply is platform copy (deterministic) and passes the same ``teams_chat`` output guard.
"""
from __future__ import annotations

import copy
import logging
from typing import Any, Iterator, Mapping

from ._op_grounding import fold
from .process_ir import clarify, lesson_state, refs, skill_correct, skill_loop, topic_router, wiring
from .process_ir.clarify import ClarifyError, answer_v2
from .process_ir.compose import STATE_KEY, session_samples
from .process_ir.context import ContextBudgetExceeded
from .process_ir.enums import LoopPhase, RouteKind
from .process_ir.exam import ExamRefused
from .process_ir.field_grounding import IrUngroundedError
from .process_ir.ir_edit import IrEditInvalid
from .process_ir.version import (
    REFUSAL_CODE,
    ComposeVersionUnsupported,
    is_lesson,
    is_v1,
    session_compose_version,
    v1_compose_refusal,
    v2_propose_for,
)

logger = logging.getLogger("agentos.runtime.ai.chat_worker_v2")


def _receipt(result: dict[str, Any], *, action: str, before: int, after: int,
             fields: list[str]) -> dict[str, Any] | None:
    """The committed mutation's receipt: the composer's own when it returns one, else one
    read from the durable ``draft_version`` move (no move ⇒ nothing was committed)."""
    given = result.get("mutation_receipt")
    if isinstance(given, dict):
        return given
    if after <= before:
        return None
    return {"action_id": f"{action}_v{after}", "action": action, "target": "team",
            "changed": True, "changed_fields": fields, "before_version": before,
            "after_version": after, "validation": "ok"}


def exec_build_team_v2(tool_input: dict[str, Any], sess: dict[str, Any], *, store: Any,
                       state: Any) -> tuple[dict[str, Any], bool]:
    """``build_team`` on a non-v1 session → ``(tool_result, is_error)`` (module docstring)."""
    from services.api.errors import AppException

    from .chat_worker_tools import _audit_mutation, _queue_receipt

    try:
        session_compose_version(sess)
    except ComposeVersionUnsupported:
        return v1_compose_refusal(sess) or {"error": REFUSAL_CODE}, True
    session_id, tenant_id = str(sess.get("session_id") or ""), str(sess.get("tenant_id") or "")
    element_id = str(tool_input.get("element_id") or "").strip() or None
    answering = element_id is not None or tool_input.get("answer") is True
    before = store.draft_version(session_id)   # the row's version (what update() bumps)
    try:
        if answering:
            result = answer_v2(sess, element_id=element_id, text=state.user_message,
                               tenant_id=tenant_id, locale="vi", actor=state.actor)
        else:
            result = v2_propose_for(sess)(sess, tenant_id=tenant_id, locale="vi")
    except ClarifyError as exc:
        return {"error": exc.code, "message_vi": exc.message_vi}, True
    except AppException as exc:   # the composer's named refusal (stale draft, not runnable…)
        issue = (exc.errors or [None])[0]
        return {"error": getattr(issue, "code", None) or str(exc),
                "message_vi": exc.safe_detail}, True
    except ComposeVersionUnsupported as exc:
        return {"error": REFUSAL_CODE, "compose_version": exc.version,
                "message_vi": "Bộ soạn quy trình mới chưa sẵn sàng trên máy chủ này."}, True
    action = "answer_question" if answering else "build_team"
    receipt = _receipt(result, action=action, before=before,
                       after=store.draft_version(session_id),
                       fields=["team_proposal", "current_graph", "skill_specs"])
    if receipt is None:
        return {"error": "DRAFT_NO_CHANGE",   # e.g. an idempotent re-propose (same request)
                "message_vi": "Bản nháp đã là đội mới nhất — không có gì thay đổi."}, True
    clarify = result.get("clarify") if isinstance(result.get("clarify"), dict) else None
    _audit_mutation(tenant_id, session_id, state.actor, f"chat_{action}_v2",
                    state.phase or "propose", before_state={"version": before},
                    after_state={"version": receipt["after_version"], "via": "chat",
                                 "outcome": (clarify or {}).get("outcome")})
    # R-3 (teach-unpivot-honest-build): the reply is written from the team the composer
    # just PERSISTED (re-read — the result is the response shape, not the stored row).
    from .chat_build_summary import record_build

    fresh = store.get(session_id) or {}
    out: dict[str, Any] = {"ok": True, "applied": "answer" if answering else "team",
                           "skill_count": len(result.get("skills") or []),
                           # no skills in the result (a clarify answer that only patched
                           # the process) ⇒ no team was (re)built ⇒ nothing to summarise.
                           **record_build(state, fresh.get("team_proposal")
                                          if result.get("skills") else None,
                                          fresh.get("current_graph")),
                           "version": receipt["after_version"],
                           "mutation_receipt": _queue_receipt(state, _Receipt(receipt))}
    if clarify:
        out["clarify"] = clarify
        if clarify.get("outcome") == "gap":
            out["message_vi"] = ("Đã hỏi đủ số lần cho phần này mà vẫn chưa rõ — đã ghi là "
                                 "«chưa biểu diễn được». Báo người dùng, không hỏi thêm.")
    return out, False


class _Receipt:
    """Adapter so ``chat_worker_tools._queue_receipt`` (expects ``to_dict`` /
    ``after_version`` / ``action_id``) queues a receipt dict unchanged."""

    def __init__(self, data: dict[str, Any]) -> None:
        self._data = data
        self.after_version = data["after_version"]
        self.action_id = data["action_id"]

    def to_dict(self) -> dict[str, Any]:
        return dict(self._data)


# ── v3 lesson turns (D-29, D-36) ─────────────────────────────────────────────────────────

#: Phases whose chat turns belong to the skill loop (the plan phase is ``propose_v2``).
LESSON_TURN_PHASES = frozenset({LoopPhase.SKILLS.value, LoopPhase.WIRING.value,
                                LoopPhase.EXAM.value, LoopPhase.READY.value})
#: Folded words a navigation turn may hold besides skill references ("Bước C", "quay lại").
NAV_WORDS = frozenset({"buoc", "quay", "lai", "ve", "tro", "sang", "xem", "a", "nhe", "nha",
                       "oi", "di", "voi"})
CORRECTED_VI = "Em đã sửa bước {label} — bài kiểm tra: {result}. Anh/chị xem bảng trước/sau giúp em."
REMOVED_VI = "Dạ, em đã bỏ bước {label}."
ADDED_VI = "Em đã thêm bước {label} — anh/chị xem lời giải thích và chạy kiểm tra giúp em."
EXPLAIN_VI = "Bước {label}: {rule}"
KEEP_LOCKED_VI = "Dạ, em giữ nguyên bước {label} (vẫn khoá)."
NOTED_VI = "Dạ, em ghi nhận."
UNCHANGED_VI = ("Dạ, em ghi nhận — câu này em chưa thấy yêu cầu sửa gì ở bước {label}, nên bước "
                "giữ nguyên. Muốn sửa, anh/chị nói rõ điều cần đổi giúp em.")
#: Whole-turn answers that confirm Tím's unlock question ("…có muốn mở khoá … không ạ?"): the
#: router's yes-words + "có" / "mở khoá". Anything else never unlocks (D-35).
UNLOCK_YES = topic_router.YES | {("co",), ("co", "a"), ("mo", "khoa"), ("co", "mo", "khoa"),
                                 ("mo", "khoa", "di")}
WHICH_REMOVE_VI = "Anh/chị muốn bỏ bước nào ạ? Nói giúp em chữ cái của bước đó."
_RESULT_VI = {"pass": "đạt", "fail": "chưa đạt", "no_rows": "không có dòng mẫu",
              "pending": "còn câu hỏi", "no_effect": "không dòng nào bị ảnh hưởng",
              "explain_mismatch": "chưa giải thích được từng dòng"}
#: Named refusals of the lesson doors → HTTP status (D-29). One table for the routes and
#: the chat door (:func:`lesson_error`).
_STATUS = {"SKILL_NOT_FOUND": 404, "SKILL_ADD_EMPTY": 422, "ANSWER_EMPTY": 422,
           "CONTEXT_BUDGET_EXCEEDED": 422, "EXAM_OUTPUT_AMBIGUOUS": 422,
           "WIRING_NOT_CONFIRMABLE": 422, "WIRING_UNPARSED": 422, "APPROVAL_UNNAMED": 422}
#: Teacher-facing copy of refusals whose module message is technical (English).
_MESSAGE_VI = {
    "EXAM_OUTPUT_AMBIGUOUS": "Quy trình có nhiều đầu ra — em chưa biết chấm bài thi trên đầu ra nào.",
    "EXAM_DAG_NOT_RUNNABLE": "Quy trình còn bước chưa dựng được nên chưa chạy bài thi được.",
    "IR_UNGROUNDED": "Quy trình còn giá trị anh/chị chưa nói tới — trả lời các câu hỏi trên thẻ "
                     "bước rồi chạy bài thi lại.",
}
_LESSON_ERRORS = (skill_loop.SkillLoopError, lesson_state.LockedElementTouched,
                  lesson_state.LessonStateInvalid, IrEditInvalid, ContextBudgetExceeded,
                  IrUngroundedError, ExamRefused, wiring.WiringError, ClarifyError,
                  topic_router.RouteError)


def lesson_error(exc: BaseException) -> tuple[int, str, str] | None:
    """``(status, code, message_vi)`` of a named lesson refusal, ``None`` for anything else
    (a real defect: the caller re-raises). ``LOCKED_ELEMENT_TOUCHED`` is surfaced as
    ``SKILL_LOCKED`` (D-35); a stale write (either writer's shape) is ``DRAFT_VERSION_STALE``."""
    from services.api.errors import AppException
    from services.api.teams_draft_mutations import DraftStaleError

    if isinstance(exc, DraftStaleError):
        return 409, "DRAFT_VERSION_STALE", "Bản nháp vừa được sửa ở nơi khác — em tải lại nhé."
    if isinstance(exc, AppException):
        codes = [getattr(i, "code", None) for i in exc.errors or []]
        if "DRAFT_VERSION_STALE" in codes:
            return 409, "DRAFT_VERSION_STALE", exc.safe_detail
        return None
    if not isinstance(exc, _LESSON_ERRORS):
        return None
    if isinstance(exc, lesson_state.LockedElementTouched):
        return 409, "SKILL_LOCKED", "Bước đã khoá không được sửa — mở khoá trước."
    if isinstance(exc, ContextBudgetExceeded):
        return 422, exc.code, str(exc.question.get("text") or exc)
    code = str(getattr(exc, "code", "") or type(exc).__name__)
    message = _MESSAGE_VI.get(code) or getattr(exc, "message_vi", None) or str(exc)
    return _STATUS.get(code, 409), code, str(message)


def _label(card: Mapping[str, Any]) -> str:
    return f"{card['letter']} «{card['name']}»"


def _card(view: Mapping[str, Any], eid: str | None) -> dict[str, Any] | None:
    return next((c for c in view.get("skills") or [] if c["element_id"] == eid), None)


def _after_correction(view: Mapping[str, Any], eid: str) -> str:
    """Tím's line after a correction: the unlock question / split offer, the open question,
    else the test verdict (platform copy from the view, never model text)."""
    card = _card(view, eid)
    if card is None:
        return NOTED_VI
    follow = skill_loop.follow_up(view, eid)
    if follow:
        return follow
    if card.get("question"):
        return str(card["question"].get("text") or NOTED_VI)
    result = (card.get("test") or {}).get("result")
    return CORRECTED_VI.format(label=_label(card), result=_RESULT_VI.get(result, "chưa chạy"))


def _ref_ids(text: str, ir: Mapping[str, Any]) -> tuple[str, ...]:
    return refs.resolve(text, ir).element_ids


def _navigation_only(text: str, ir: Mapping[str, Any]) -> bool:
    """The turn only points somewhere ("Bước C", "quay lại"): references + :data:`NAV_WORDS`."""
    res = refs.resolve(text, ir)
    keep = str(text)
    for ref in sorted(res.refs, key=lambda r: r.start, reverse=True):
        keep = f"{keep[:ref.start]} {keep[ref.end:]}"
    words = fold(keep).split()
    return bool(res.refs or words) and all(w in NAV_WORDS for w in words)


def _wants_remove(words: tuple[str, ...]) -> bool:
    """"Bước này không cần." / "Bỏ bước C" / "Xoá bước C" — a closed phrase set."""
    pairs = set(zip(words, words[1:]))
    return ("buoc" in words and ("khong", "can") in pairs) or words[:2] in (
        ("bo", "buoc"), ("xoa", "buoc"))


def _wants_add(words: tuple[str, ...]) -> bool:
    return words[:2] == ("them", "buoc") or words[:3] == ("con", "thieu", "buoc")


def _commit(sess: Mapping[str, Any], before: Mapping[str, Any], state: dict[str, Any], *,
            tenant_id: str, actor: str) -> dict[str, Any]:
    skill_loop._commit(sess, before, state, tenant_id=tenant_id, actor=actor,
                       expect_version=int(sess.get("draft_version") or 0), action="lesson_chat")
    return skill_loop.view(skill_loop._fresh(sess))


def _routed(sess: Mapping[str, Any], text: str, *, tenant_id: str, actor: str,
            message_id: str | None, llm: Any) -> tuple[str, list[str]]:
    """Store + book the turn (topic router, before any model call), then act on its route."""
    state, ir, loop = skill_loop._parts(sess)
    before = copy.deepcopy(state)
    base, stored, red = skill_correct._redact_turn(sess, state, text, tenant_id)
    turn, samples = len(stored), session_samples(sess)
    decision = topic_router.route(ir, loop, [*stored, red], turn=turn,
                                  message_id=message_id, samples=samples)
    state.update({"ir": ir, clarify.TURNS: [*stored, red], clarify.SOURCE_TURNS: [*base, text],
                  lesson_state.LOOP_KEY: decision.loop})
    ask = decision.ask or {}
    options = [f"Bước {x}" for x in ask.get("options") or []]
    target = decision.skill_ids[0] if len(decision.skill_ids) == 1 else None
    if decision.needs_classifier:  # booked ambiguous + SAVED before the classifier (D-36)
        _commit(sess, before, state, tenant_id=tenant_id, actor=actor)
        fresh = skill_loop._fresh(sess)
        saved, fresh_ir = lesson_state.load(fresh), fresh[STATE_KEY]["ir"]
        fresh_turns = list(fresh[STATE_KEY][clarify.TURNS])
        choice = topic_router.classify(fresh_ir, saved, fresh_turns, turn=turn, samples=samples,
                                       tenant_id=tenant_id, llm=llm)
        proposed = topic_router.propose(fresh_ir, saved, turn=turn, choice=choice,
                                        candidates=decision.candidates)
        lesson_state.save(fresh, proposed.loop, tenant_id=tenant_id, actor=actor or None,
                          expect_version=int(fresh.get("draft_version") or 0),
                          action="lesson_route")
        p_ask = proposed.ask or {}
        return str(p_ask.get("text") or NOTED_VI), [f"Bước {x}" for x in p_ask.get("options") or []]
    if decision.route is RouteKind.WIRING:
        try:
            plan = wiring.propose_plan(sess, text, tenant_id=tenant_id, llm=llm)
        except wiring.WiringError as exc:
            _commit(sess, before, state, tenant_id=tenant_id, actor=actor)
            return exc.message_vi, []
        state[lesson_state.LOOP_KEY] = lesson_state.set_wiring_pending(decision.loop, plan.state())
        _commit(sess, before, state, tenant_id=tenant_id, actor=actor)
        return str(plan.proposal.get("readback") or NOTED_VI), []
    if decision.answered is not None and decision.unlock is None:
        entry = next(e for e in decision.loop["turn_index"] if e["turn"] == decision.answered)
        if entry["route"] == RouteKind.CLASSIFIER_CONFIRMED.value:
            return _correct_into(sess, before, state, entry["skill_ids"][0], decision.answered,
                                 tenant_id=tenant_id, actor=actor, llm=llm), []
    correction = (decision.route in (RouteKind.CURSOR, RouteKind.EXPLICIT) and target
                  and not ask and not topic_router.is_question(text)
                  and not topic_router.is_confirmation(text) and not _navigation_only(text, ir))
    if correction:
        return _correct_into(sess, before, state, target, turn, tenant_id=tenant_id,
                             actor=actor, llm=llm), []
    view = _commit(sess, before, state, tenant_id=tenant_id, actor=actor)
    if ask:
        return str(ask.get("text") or NOTED_VI), options
    card = _card(view, target)
    if card is not None and topic_router.is_question(text):
        return EXPLAIN_VI.format(label=_label(card), rule=card["explanation"]["rule_text"]), []
    return NOTED_VI, []


def _correct_into(sess: Mapping[str, Any], before: Mapping[str, Any], state: dict[str, Any],
                  eid: str, turn: int, *, tenant_id: str, actor: str, llm: Any) -> str:
    """The stored, booked turn ``turn`` corrects ``eid`` (one save). Over budget ⇒ the turn
    stays booked, nothing is extracted, Tím asks to split (D-33, degrade-to-resolvable)."""
    edits = len(state.get("patches") or [])
    try:
        state = skill_correct._correct(sess, state, eid, turn, tenant_id=tenant_id, llm=llm,
                                       actor=actor)
    except ContextBudgetExceeded as exc:
        _commit(sess, before, state, tenant_id=tenant_id, actor=actor)
        return str(exc.question.get("text") or NOTED_VI)
    view = _commit(sess, before, state, tenant_id=tenant_id, actor=actor)
    card = _card(view, eid)
    if len(state.get("patches") or []) == edits and card is not None:  # no change asked (K11)
        return UNCHANGED_VI.format(label=_label(card))
    return _after_correction(view, eid)


def _apply_turn(sess: Mapping[str, Any], text: str, *, tenant_id: str, actor: str,
                message_id: str | None, llm: Any) -> tuple[str, list[str]]:
    """One lesson turn → ``(Tím's reply, reply chips)`` (module docstring)."""
    loop = lesson_state.load(sess)
    from .process_ir.assemble import upgrade_ir
    ir = upgrade_ir(sess[STATE_KEY]["ir"])
    words = tuple(fold(text).split())
    version = int(sess.get("draft_version") or 0)
    pending = loop.get("pending_unlock")
    if pending and words in UNLOCK_YES:  # the teacher's explicit "yes" to the unlock question
        view = skill_loop.confirm_unlock(sess, tenant_id=tenant_id, expect_version=version,
                                         actor=actor, llm=llm)
        return _after_correction(view, pending["element_id"]), []
    if pending:  # "không" — or any other turn — declines it (D-35): cleared + recorded
        # (``lesson_keep`` save), the skill stays locked; a later "đúng rồi" cannot unlock it
        lesson_state.save(sess, {**loop, "pending_unlock": None}, tenant_id=tenant_id,
                          actor=actor or None, expect_version=version, action="lesson_keep")
        sess = skill_loop._fresh(sess)
        if words in topic_router.NO:
            card = _card(skill_loop.view(sess), pending["element_id"])
            return KEEP_LOCKED_VI.format(label=_label(card) if card else
                                         pending["element_id"]), []
        loop, version = lesson_state.load(sess), int(sess.get("draft_version") or 0)
    if _wants_remove(words) and not topic_router.is_question(text):
        ids = _ref_ids(text, ir)
        target = ids[0] if len(ids) == 1 else (loop.get("cursor") if not ids else None)
        if target is None:
            return WHICH_REMOVE_VI, []
        card = _card(skill_loop.view(sess), target)
        skill_loop.remove(sess, target, expect_version=version, actor=actor, tenant_id=tenant_id)
        return REMOVED_VI.format(label=_label(card) if card else target), []
    if _wants_add(words):
        had = {c["element_id"] for c in skill_loop.view(sess)["skills"]}
        view = skill_loop.add(sess, text, tenant_id=tenant_id, actor=actor, llm=llm,
                              message_id=message_id)
        new = next((c for c in view["skills"] if c["element_id"] not in had), None)
        return (ADDED_VI.format(label=_label(new)) if new else NOTED_VI), []
    return _routed(sess, text, tenant_id=tenant_id, actor=actor, message_id=message_id, llm=llm)


def _message_id(session_id: str, tenant_id: str, turn_id: str) -> str | None:
    """The ``team_chat_messages`` id of this turn's user row (the route wrote it first)."""
    from services.api.teams_chat_store import get_teams_chat_store

    for row in reversed(get_teams_chat_store().list_messages(session_id, tenant_id, limit=5)):
        if row.get("turn_id") == turn_id and row.get("role") == "user":
            return str(row["id"])
    return None


def build_team_tool(session_id: str, tenant_id: str) -> dict[str, Any]:
    """The ``build_team`` tool the chat offers for this session: :data:`BUILD_TEAM_TOOL_V2`
    (with ``element_id``) for a compose-v2/v3 session, the unchanged v1 tool otherwise."""
    from .chat_worker_contract import BUILD_TEAM_TOOL, BUILD_TEAM_TOOL_V2
    from .chat_worker_tools import _get_session

    _store, sess = _get_session(session_id, tenant_id)
    return BUILD_TEAM_TOOL if not sess or is_v1(sess) else BUILD_TEAM_TOOL_V2


def lesson_turn(session_id: str, tenant_id: str, user_message: str, *, actor: str,
                turn_id: str, llm: Any = None) -> Iterator[dict[str, Any]] | None:
    """The chat turn of a v3 lesson past its plan phase → contract events; ``None`` = not a
    lesson turn (v1/v2 session, or the plan phase), the caller runs its agentic turn."""
    from .chat_worker_tools import _get_session

    store, sess = _get_session(session_id, tenant_id)
    if not sess or not is_lesson(sess):
        return None
    state = sess.get(STATE_KEY)
    loop = state.get(lesson_state.LOOP_KEY) if isinstance(state, Mapping) else None
    if not isinstance(loop, Mapping) or loop.get("phase") not in LESSON_TURN_PHASES:
        return None
    return _lesson_events(store, sess, user_message, tenant_id=tenant_id, actor=actor,
                          turn_id=turn_id, llm=llm)


def _lesson_events(store: Any, sess: dict[str, Any], user_message: str, *, tenant_id: str,
                   actor: str, turn_id: str, llm: Any) -> Iterator[dict[str, Any]]:
    from .chat_worker_guard import guard_output_reply
    from .injection_defense import sanitize_input

    text, _ = sanitize_input(user_message or "")
    sid = str(sess["session_id"])
    try:
        reply, chips = _apply_turn(sess, text.strip(), tenant_id=tenant_id, actor=actor,
                                   message_id=_message_id(sid, tenant_id, turn_id), llm=llm)
    except Exception as exc:  # noqa: BLE001 — named refusals become a reply/error; others re-raise
        from services.api.errors import AppException

        named = lesson_error(exc)
        if named is None and isinstance(exc, AppException):  # the composer's named refusal
            issue = (exc.errors or [None])[0]
            named = 422, getattr(issue, "code", None) or str(exc), exc.safe_detail
        if named is None:
            raise
        status, code, message = named
        if status == 409 and code in ("DRAFT_VERSION_STALE", "SKILL_LOCKED", "TURNS_DRIFT",
                                      "LESSON_STATE_INVALID", "IR_EDIT_STALE"):
            yield {"event": "error", "data": {"error": code, "message_vi": message}}
            return
        reply, chips = message, []  # a refusal Tím can say (not lockable, in use, …)
    reply = guard_output_reply(tenant_id, text, reply, turn_id)
    yield {"event": "delta", "data": {"text": reply}}
    yield {"event": "draft_updated", "data": {"fields": [STATE_KEY],
                                              "version": store.draft_version(sid),
                                              "action_id": f"lesson_{turn_id}"}}
    yield {"event": "done", "data": {"reply": reply, "analysis_changed": False,
                                     "suggested_replies": chips, "clarifying_questions": [],
                                     "mock": False, "turn_id": turn_id}}


__all__ = ["LESSON_TURN_PHASES", "build_team_tool", "exec_build_team_v2", "is_v1", "lesson_error", "lesson_turn"]
