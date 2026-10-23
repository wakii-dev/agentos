"""Corrections of the skill loop — the only model calls of the skills phase (spec
teach-compose-v2 R-21, R-29…R-32, D-25, D-33…D-35).

Harness mapping (rules §0): **Context** (the teacher's turn is stored redacted and booked to
its skill BEFORE any model call; the model sees only ``context.assemble``'s bounded context —
never the chat transcript, never another skill's turns, a locked skill only as a read-only
summary) · **Validation** (the answer goes through the T-5 pipeline on the target
(``clarify.apply_patch``) and the per-field evidence gate (``field_grounding.ground_edit``);
a CHANGE the model cannot cite in the correcting turn is not stored — that turn asked for no
change and a re-extraction is not idempotent (k9b K11: chatter flipped a rule))
· **Governance** (a locked skill is never re-extracted: the turn waits for the teacher's
unlock; one typed edit, lock rule enforced by :mod:`.ir_edit`).

Split from :mod:`.skill_loop` for the 500-LOC budget (AD-L7-1); the D-29 names stay on
``skill_loop`` (thin wrappers).
"""
from __future__ import annotations

import copy
from typing import Any, Mapping

from services.notifications.channels import CHANNEL_PHRASES

from .._text_provenance import instruction_text
from . import clarify, compose, context, ir_edit, lesson_state, verbalize
from . import field_grounding as fg
from . import metrics as ir_metrics
from .enums import ContextCallKind, IrEditOp, IrEditSource, IrElement, RouteKind, SkillState, \
    SkillTransitionCause
from .extract import RULE_STEP_KINDS, SampleFile, redact_parts
from .skill_loop import _SECTION_KIND, SkillLoopError, _commit, _entry, _fresh, _parts, _propagate, _questions_of, \
    _skill, _unlock_into, _version, _with_questions, view

def _redact_turn(session: Mapping[str, Any], state: Mapping[str, Any], text: str,
                 tenant_id: str) -> tuple[list[str], list[str], str]:
    """``(raw turns, stored redacted turns, the new turn redacted)`` — one pass over every
    turn (one token map, as ``clarify.reextract``); stored turns must come out as stored."""
    base = list(state.get(clarify.SOURCE_TURNS) or compose.request_turns(session))
    stored = list(state.get(clarify.TURNS) or [])
    parts = redact_parts([instruction_text(t) for t in [*base, text]], {}, tenant_id)[0]
    if len(base) != len(stored) or parts[:len(stored)] != stored:
        raise clarify.ClarifyError("TURNS_DRIFT", "Các lượt mô tả gốc đã đổi — cần đề xuất "
                                   "lại bản nháp.")
    return base, stored, parts[-1]


def _files(samples: list[dict[str, Any]]) -> list[SampleFile]:
    return [SampleFile(str(s["file"]), tuple(s["columns"]), tuple(map(tuple, s["rows"])))
            for s in samples]


_NOT_CONTENT = frozenset({"evidence", "review", "letter"})


def _atoms(x: Any) -> list[Any]:
    if isinstance(x, Mapping):
        return [a for v in x.values() for a in _atoms(v)]
    if isinstance(x, list):
        return [a for v in x for a in _atoms(v)]
    return [x] if isinstance(x, (str, int, float)) and not isinstance(x, bool) else []


def _changed(a: Any, b: Any) -> list[Any]:
    """The scalars of every smallest subtree that differs between ``a`` and ``b`` (both
    sides: what the change writes AND what it removes)."""
    if isinstance(a, Mapping) and isinstance(b, Mapping) and a.keys() == b.keys():
        return [x for k in a for x in _changed(a[k], b[k])]
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return [x for p, q in zip(a, b) for x in _changed(p, q)]
    return [] if a == b else [*_atoms(a), *_atoms(b)]


def _turn_grounds(old: Mapping[str, Any], new: Mapping[str, Any] | None,
                  grounding: list[dict[str, Any]], stored: list[str], turn: int) -> bool:
    """K11: turn ``turn`` grounds the change ``old`` → ``new`` — the element cites it, a
    value the edit wrote is grounded in it, or a value / name the change writes or removes
    is said in it (``field_grounding.value_evidence``, the one locator)."""
    if any(e.get("turn") == turn for e in (new or {}).get("evidence") or []) or any(
            g.get("by") == "turn" and g.get("turn") == turn for g in grounding):
        return True
    a, b = ({k: v for k, v in (el or {}).items() if k not in _NOT_CONTENT} for el in (old, new))
    return any(fg.value_evidence("value", v, [turn], turns=stored, samples=())
               for v in _changed(a, b) if str(v).strip())


def _correct(session: Mapping[str, Any], state: dict[str, Any], eid: str, turn: int, *,
             tenant_id: str, llm: Any, actor: str) -> dict[str, Any]:
    """Re-extract ONLY ``eid`` from its bounded context with stored turn ``turn`` as the
    correction → evidence gate → one typed edit → re-open moved locked skills → re-test."""
    from ...notify_recipient_policy import for_tenant_or_closed
    from ..llm_service import LLMService
    ir, loop = state["ir"], state[lesson_state.LOOP_KEY]
    base, stored = list(state[clarify.SOURCE_TURNS]), list(state[clarify.TURNS])
    samples = compose.session_samples(session)
    section, el = _skill(ir, eid)
    rule = section == "steps" and el.get("kind") in RULE_STEP_KINDS
    ctx = context.assemble(ContextCallKind.RULE_CORRECT if rule else ContextCallKind.SKILL_CORRECT,
                           ir=ir, loop=loop, turns=stored, samples=samples, target=eid,
                           current_turn=turn)
    target = clarify.Target(eid, section, ir_edit.position(ir, eid)[1],
                            IrElement.RULE if rule else _SECTION_KIND[section])
    got, asked, sent = clarify.reextract(
        target, {"element_id": eid, "text": ""}, ir=ir, source_turns=base[:turn],
        stored_turns=stored[:turn], answer=base[turn], samples=_files(samples),
        tenant_id=tenant_id, llm=llm or LLMService(), context=ctx)
    if sent != stored[:turn + 1]:
        raise clarify.ClarifyError("TURNS_DRIFT", "Lượt sửa đã đổi — cần gửi lại.")
    patched, _, _ = clarify.apply_patch(ir, target, got, asked, turns=stored,
                                        samples=_files(samples), channels=CHANNEL_PHRASES,
                                        recipient_policy=for_tenant_or_closed(tenant_id))
    if (pos := ir_edit.position(patched, eid)) is not None:  # platform-owned members survive
        mine = patched[pos[0]][pos[1]]
        mine["letter"] = el["letter"]
        mine.pop("review", None)
        if el.get("review"):
            mine["review"] = copy.deepcopy(el["review"])
    grounded = fg.ground_edit(ir, patched, turns=stored, turn_index=loop["turn_index"],
                              samples=samples, target=eid)
    after = _with_questions(grounded.ir, grounded.questions)
    now = ir_edit.element(after, eid)
    if (now is None or lesson_state.element_digest(now) != lesson_state.element_digest(el)) \
            and not _turn_grounds(el, now, grounded.grounding, stored, turn):
        return state  # nothing in this turn grounds a change: the element stays (K11)
    edit = ir_edit.make(IrEditOp.REPLACE_ELEMENT if now else IrEditOp.REMOVE_ELEMENT, eid, ir,
                        after, seq=ir_edit.next_seq(state.get("patches")),
                        source=IrEditSource.TEACHER_TURN, actor=actor, turn=turn,
                        evidence=[e for e in (now or {}).get("evidence") or []
                                  if e.get("turn") == turn], grounding=grounded.grounding)
    entry = _entry(el, loop["skills"].get(eid))
    entry.update(corrections=entry["corrections"] + 1, open_questions=_questions_of(after, eid))
    loop["skills"][eid] = entry
    ir_metrics.observe_skill_corrections(verbalize.skill_kind(section, el), entry["corrections"])
    state, runs = _propagate(ir_edit.commit(state, [edit]), samples, actor)
    if (run := runs.get(eid)) is not None:
        state[lesson_state.LOOP_KEY]["skills"][eid]["last_test"] = {
            "test_digest": run.test_digest, "result": run.result, "at": lesson_state.now_iso()}
        ir_metrics.record_skill_test(run.result)
        ir_metrics.record_skill_transition(SkillState.PROPOSED, SkillState.TESTING,
                                           SkillTransitionCause.CORRECTION)
    return state


def correct(session: Mapping[str, Any], element_id: str, text: str, *, tenant_id: str,
            actor: str, llm: Any = None, message_id: str | None = None,
            route: RouteKind | str | None = None) -> dict[str, Any]:
    """The teacher's correction of ONE skill (D-25). The turn is stored (redacted) and booked
    to the skill BEFORE any model call; a LOCKED skill is never re-extracted — the turn
    waits in ``pending_unlock`` and Tím asks to unlock (D-35)."""
    answer = str(text or "").strip()
    if not answer:
        raise clarify.ClarifyError("ANSWER_EMPTY", "Câu trả lời trống.")
    state, ir, loop = _parts(session)
    _, el = _skill(ir, element_id)
    before = copy.deepcopy(state)
    base, stored, red = _redact_turn(session, state, answer, tenant_id)
    turn = len(stored)
    loop = lesson_state.record_turn(
        loop, turn=turn, message_id=message_id, skill_ids=[element_id],
        route=route or (RouteKind.CURSOR if loop["cursor"] == element_id else RouteKind.EXPLICIT))
    state.update(ir=ir, turns=[*stored, red], source_turns=[*base, answer])
    state[lesson_state.LOOP_KEY] = loop
    if ir_edit.is_locked(el):
        loop["pending_unlock"] = {"element_id": element_id, "turn": turn}
    else:
        if loop["cursor"] not in (None, element_id):
            loop["focus_stack"].append(loop["cursor"])
        loop["cursor"] = element_id
        state = _correct(session, state, element_id, turn, tenant_id=tenant_id, llm=llm,
                         actor=actor)
    _commit(session, before, state, tenant_id=tenant_id, expect_version=_version(session),
            actor=actor, action="lesson_correct")
    return view(_fresh(session))


def confirm_unlock(session: Mapping[str, Any], *, tenant_id: str, expect_version: int,
                   actor: str, llm: Any = None) -> dict[str, Any]:
    """The teacher confirmed Tím's unlock question: unlock + apply the waiting correction
    (two consecutive edits, one save, D-35)."""
    state, ir, loop = _parts(session)
    pending = loop.get("pending_unlock")
    if not pending:
        raise SkillLoopError("NO_PENDING_UNLOCK", "Không có bước nào đang chờ mở khoá.")
    before = copy.deepcopy(state)
    state["ir"], state[lesson_state.LOOP_KEY] = ir, loop
    state = _unlock_into(state, pending["element_id"], actor)
    state = _correct(session, state, pending["element_id"], int(pending["turn"]),
                     tenant_id=tenant_id, llm=llm, actor=actor)
    _commit(session, before, state, tenant_id=tenant_id, expect_version=expect_version,
            actor=actor, action="lesson_unlock")
    return view(_fresh(session))


def add(session: Mapping[str, Any], text: str, *, tenant_id: str, actor: str, llm: Any = None,
        message_id: str | None = None) -> dict[str, Any]:
    """"Thêm bước …" (D-25): extract ONE new step from the bounded ``skill_add`` context, ground
    + validate it (T-5 on the new element only, evidence gate), give it the next letter (never
    a reused one) and add it as one typed ``add_element`` edit."""
    from ...notify_recipient_policy import for_tenant_or_closed
    from ..llm_service import LLMService
    from .assemble import assemble_ir, attach_questions
    from .business_checks import business_issues
    from .governance import apply_governance
    from .validate import QUESTION, validate_ir
    answer = str(text or "").strip()
    if not answer:
        raise clarify.ClarifyError("ANSWER_EMPTY", "Câu trả lời trống.")
    state, ir, loop = _parts(session)
    before = copy.deepcopy(state)
    base, stored, red = _redact_turn(session, state, answer, tenant_id)
    turn, seq = len(stored), ir_edit.next_seq(state.get("patches"))
    new_id = f"stp_added_{seq}"
    loop = lesson_state.record_turn(loop, turn=turn, message_id=message_id, skill_ids=[],
                                    route=RouteKind.EXPLICIT)
    samples = compose.session_samples(session)
    turns = [*stored, red]
    ctx = context.assemble(ContextCallKind.SKILL_ADD, ir=ir, loop=loop, turns=turns,
                           samples=samples, target=None, current_turn=turn)
    target = clarify.Target(new_id, "steps", len(ir.get("steps") or []), IrElement.STEP)
    got, _, sent = clarify.reextract(
        target, {"element_id": new_id, "text": ""}, ir=ir, source_turns=base, stored_turns=stored,
        answer=answer, samples=_files(samples), tenant_id=tenant_id, llm=llm or LLMService(),
        context=ctx)
    built = assemble_ir({"steps": list(got or [])}, turns=sent, samples=samples)
    if not built.ir["steps"]:
        raise SkillLoopError("SKILL_ADD_EMPTY", "Em chưa nhận ra bước mới trong câu này — anh/chị "
                             "mô tả lại bước cần thêm giúp em?")
    step = {**built.ir["steps"][0], "id": new_id, "letter": ir_edit.next_letter(ir, loop)}
    after = copy.deepcopy(ir)
    after["steps"] = [*(after.get("steps") or []), step]
    governed, gov = apply_governance(after, turns=sent, channels=CHANNEL_PHRASES,
                                     recipient_policy=for_tenant_or_closed(tenant_id))
    mine = ir_edit.element(governed, new_id)  # governance judges the new step only
    if mine is None:
        raise SkillLoopError("SKILL_ADD_EMPTY", "Bước mới chưa đủ căn cứ để thêm — anh/chị mô tả "
                             "lại giúp em?")
    after["steps"][-1] = mine
    issues = [*built.issues, *gov, *validate_ir(after, turns=sent, samples=samples),
              *business_issues(after, turns=sent, samples=samples)]
    after = attach_questions(after, [i for i in issues if i.element_id == new_id
                                     and i.action == QUESTION])
    clarify.assert_only_target_changed(ir, after, {new_id}, keep_locked=True)
    loop["turn_index"][-1]["skill_ids"] = [new_id]
    grounded = fg.ground_edit(ir, after, turns=sent, turn_index=loop["turn_index"],
                              samples=samples, target=new_id)
    final = _with_questions(grounded.ir, grounded.questions)
    edit = ir_edit.make(IrEditOp.ADD_ELEMENT, new_id, ir, final, seq=seq,
                        source=IrEditSource.TEACHER_TURN, actor=actor, turn=turn,
                        evidence=[e for e in step.get("evidence") or [] if e.get("turn") == turn],
                        grounding=grounded.grounding)
    loop["skills"][new_id] = _entry(ir_edit.element(final, new_id))
    state.update(ir=ir, turns=sent, source_turns=[*base, answer])
    state[lesson_state.LOOP_KEY] = loop
    state = ir_edit.commit(state, [edit])
    _commit(session, before, state, tenant_id=tenant_id, expect_version=_version(session),
            actor=actor, action="lesson_add")
    return view(_fresh(session))
