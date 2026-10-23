"""The skill loop of a v3 lesson: one skill at a time (spec teach-compose-v2 R-17…R-21, R-31,
D-21, D-22, D-25, D-29, D-35).

Harness mapping (rules §0): **Orchestration** (phase + cursor, the D-29 doors) ·
**Validation** (every skill is tested on the real sample rows, :mod:`.skill_test`; a lock pins
the test digest) · **Governance** (lock / unlock are the teacher's acts — a Portal click or a
confirmed question, never model output; a locked skill is immutable; an upstream change
re-opens it) · **Context** (a correction reaches the model only through
``context.assemble`` and comes back through the per-field evidence gate, D-33/D-34).

* ``testing`` is derived: the stored ``loop.skills[id].last_test`` matches the current test
  digest, so running a test writes only the loop (``lesson_state.save``).
* Every IR change is a typed :mod:`.ir_edit` edit committed with the lesson state in ONE
  ``compose.persist`` (compile + dry run + ``mutate_draft`` with ``expect_version``); after
  a content edit every locked skill whose test digest moved is re-opened (``invalidate`` /
  ``upstream_changed`` — it cascades, the downstream frames move too).
* Plan → skills (:func:`next`) runs the D-34 audit and demotes ungrounded plan values.
* No cap on corrections in v3 (AD-SPEC4-1); :func:`follow_up` offers the split after
  :data:`SPLIT_AFTER` failed ones. A correction aimed at a locked skill stores the turn and
  asks to unlock (``pending_unlock``); :func:`confirm_unlock` applies it.
"""
from __future__ import annotations

import copy
from typing import Any, Mapping


from . import clarify, compose, ir_edit, lesson_state, verbalize
from . import field_grounding as fg
from . import metrics as ir_metrics
from .assemble import skill_order, upgrade_ir
from .enums import (GroundingAudit, IrEditOp, IrEditSource, IrElement,
                    LoopPhase, RouteKind, SkillStaleReason, SkillState, SkillTestResult,
                    SkillTransitionCause)
from .exam import ir_digest
from .skill_test import SkillRun, run_tests
from .skill_test import skills_of as _skills

#: Failed corrections on one skill after which Tím offers to split it (D-25, AD-SPEC4-1).
SPLIT_AFTER = 3
SPLIT_SUGGESTION_VI = ("Em đã sửa «{name}» {n} lần mà bài kiểm tra vẫn chưa đúng. Anh/chị tách "
                       "bước này thành hai bước nhỏ hơn, hoặc nói lại cả quy tắc một lần giúp em?")
UNLOCK_QUESTION_VI = "Bước {letter} «{name}» đã khoá. Anh/chị muốn mở khoá để sửa không?"
_LOCKABLE = {SkillTestResult.PASS.value}
#: ``process_ir`` key of the last full ``TeachSkillLoopExamResult`` (``loop.exam`` caches
#: only its verdict + digest, D-32); shown by :func:`view` while its digest is current.
EXAM_RESULT_KEY = "exam_result"
_SECTION_KIND = {"sources": IrElement.SOURCE, "steps": IrElement.STEP,
                 "outputs": IrElement.OUTPUT, "notifications": IrElement.NOTIFICATION}


class SkillLoopError(RuntimeError):
    """A named refusal of a loop door (mapped to HTTP by the API, D-29)."""

    def __init__(self, code: str, message_vi: str, element_id: str | None = None) -> None:
        super().__init__(f"{code}: {message_vi}")
        self.code, self.message_vi, self.element_id = code, message_vi, element_id


def _clock(state: Mapping[str, Any]) -> dict:
    clock = state.get("dry_run_clock")
    if not isinstance(clock, dict):
        raise SkillLoopError("DRY_RUN_CLOCK_MISSING", "Bản nháp chưa chạy thử trên file mẫu — "
                             "hãy đề xuất lại quy trình.")
    return clock


# ── the loop view (D-29) ─────────────────────────────────────────────────────────────

def _parts(session: Mapping[str, Any]) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    loop = lesson_state.load(session)
    state = copy.deepcopy(dict(session[compose.STATE_KEY]))
    return state, upgrade_ir(state["ir"]), loop


def _state_of(el: Mapping[str, Any], entry: Mapping[str, Any] | None, run: SkillRun | None
              ) -> str:
    if ir_edit.is_locked(el):
        return SkillState.LOCKED.value
    last = (entry or {}).get("last_test") or {}
    return SkillState.TESTING.value if run is not None and \
        last.get("test_digest") == run.test_digest else SkillState.PROPOSED.value


def view(session: Mapping[str, Any], *, exam_result: Mapping[str, Any] | None = None
         ) -> dict[str, Any]:
    """``TeachSkillLoopLoopView`` of the session (the Portal / student read model)."""
    state, ir, loop = _parts(session)
    samples = compose.session_samples(session)
    runs = run_tests(ir, samples, state["dry_run_clock"]) \
        if loop["phase"] != LoopPhase.PLAN.value and isinstance(state.get("dry_run_clock"), dict) \
        else {}
    skills = _skills(ir)
    cards = []
    for eid in skill_order(ir):
        section, el = skills[eid]
        entry, run = loop["skills"].get(eid), runs.get(eid)
        st = _state_of(el, entry, run)
        questions = [q for q in ir.get("questions") or [] if q.get("element_id") == eid]
        card = {"element_id": eid, "letter": el["letter"],
                "name": verbalize.skill_name(section, el), "kind": verbalize.skill_kind(section, el),
                "state": st, "corrections": int((entry or {}).get("corrections") or 0),
                "explanation": verbalize.explain(ir, eid, samples),
                "element_digest": lesson_state.element_digest(el),
                "open_questions": [dict(q) for q in questions]}
        stale = (el.get("review") or {}).get("stale_reason")
        if stale and st != SkillState.LOCKED.value:
            card["stale_reason"] = stale
        if run is not None and st != SkillState.PROPOSED.value:
            card["test"] = run.view()
        if questions:
            card["question"] = dict(questions[0])
        cards.append(card)
    out = {"phase": loop["phase"], "cursor": loop["cursor"], "ir_digest": ir_digest(ir),
           "draft_version": int(session.get("draft_version") or 0), "skills": cards,
           "resume": dict(loop["resume"]), "pending_route": loop["pending_route"],
           "pending_unlock": loop["pending_unlock"]}
    pending = (loop.get("wiring") or {}).get("pending")
    if pending:
        from . import wiring
        try:
            out["wiring"] = wiring.plan(ir, pending["assign"], source=wiring.WiringSource(
                pending["source"]), approvals=pending["approvals"], samples=samples).proposal
        except wiring.WiringError:
            pass  # a stale plan is not shown; confirm refuses it by name (WIRING_STALE)
    stored = state.get(EXAM_RESULT_KEY)
    if exam_result is None and isinstance(stored, Mapping) and loop.get("exam") and \
            stored.get("ir_digest") == out["ir_digest"] == loop["exam"]["ir_digest"]:
        exam_result = stored  # the last exam, while it still holds for this IR (resume/reload)
    if exam_result is not None:
        out["exam"] = dict(exam_result)
    return out


def follow_up(loop_view: Mapping[str, Any], element_id: str) -> str | None:
    """Tím's platform copy for a skill after a turn: the unlock question (D-35), the split
    offer (D-25), or nothing."""
    card = next_card = None
    for card in loop_view.get("skills") or []:
        if card["element_id"] == element_id:
            next_card = card
    if next_card is None:
        return None
    if (loop_view.get("pending_unlock") or {}).get("element_id") == element_id:
        return UNLOCK_QUESTION_VI.format(letter=next_card["letter"], name=next_card["name"])
    test = next_card.get("test") or {}
    if next_card.get("corrections", 0) >= SPLIT_AFTER and test.get("result") not in _LOCKABLE:
        return SPLIT_SUGGESTION_VI.format(name=next_card["name"], n=next_card["corrections"])
    return None


# ── writing ─────────────────────────────────────────────────────────────────────────

def _next_cursor(ir: Mapping[str, Any], after: str | None) -> str | None:
    """The first skill not locked after ``after`` in proposal order (wrapping around)."""
    order = skill_order(ir)
    start = order.index(after) + 1 if after in order else 0
    for eid in [*order[start:], *order[:start]]:
        if not ir_edit.is_locked(_skills(ir)[eid][1]):
            return eid
    return None


def _settle(loop: dict[str, Any], before: Mapping[str, Any], ir: Mapping[str, Any]) -> None:
    """Phase rules (D-22): an IR change returns to ``skills``; all locked ⇒ ``wiring``."""
    if loop["phase"] in (LoopPhase.WIRING, LoopPhase.EXAM, LoopPhase.READY) \
            and ir_digest(before) != ir_digest(ir):
        loop["phase"] = LoopPhase.SKILLS.value
    if loop["phase"] == LoopPhase.SKILLS.value:
        cur = loop.get("cursor")
        if cur is None or cur not in _skills(ir) or ir_edit.is_locked(_skills(ir)[cur][1]):
            loop["cursor"] = loop["focus_stack"].pop() if loop["focus_stack"] \
                else _next_cursor(ir, cur)
        if loop["cursor"] is None:
            loop["phase"] = LoopPhase.WIRING.value


def _propagate(state: dict[str, Any], samples: list[dict[str, Any]], actor: str
               ) -> tuple[dict[str, Any], dict[str, SkillRun]]:
    """Re-open every locked skill whose test digest moved (``upstream_changed``, R-20)."""
    runs = run_tests(state["ir"], samples, _clock(state))
    edits = []
    seq = ir_edit.next_seq(state.get("patches"))
    for eid, run in runs.items():
        el = _skills(state["ir"])[eid][1]
        if ir_edit.is_locked(el) and el["review"].get("test_digest") != run.test_digest:
            edits.append(ir_edit.review_edit(
                state["ir"], eid, IrEditOp.INVALIDATE,
                ir_edit.open_review(SkillStaleReason.UPSTREAM_CHANGED.value), seq=seq + len(edits),
                source=IrEditSource.UPSTREAM_CHANGE, actor=actor))
            ir_metrics.record_skill_transition(SkillState.LOCKED, SkillState.PROPOSED,
                                               SkillTransitionCause.UPSTREAM_CHANGED)
    return (ir_edit.commit(state, edits) if edits else state), runs


def _audit(session: Mapping[str, Any], tenant_id: str, actor: str, edits: list[dict]) -> None:
    for e in edits:
        clarify._audit(tenant_id, str(session["session_id"]), actor,
                       {"element_id": e["element_id"], "attempt": e["seq"], "outcome": e["op"],
                        "ops": e["patch"]})


def _commit(session: Mapping[str, Any], before: Mapping[str, Any], state: dict[str, Any], *,
            tenant_id: str, expect_version: int, actor: str, action: str) -> dict[str, Any]:
    """IR + lesson state in ONE ``compose.persist`` (compile + dry run + ``mutate_draft``
    with ``expect_version``); the state is validated first (contract + lock digests)."""
    loop = state[lesson_state.LOOP_KEY]
    _settle(loop, before["ir"], state["ir"])
    loop["resume"] = {"updated_at": lesson_state.now_iso(), "updated_by": actor or None,
                      "draft_version": int(expect_version) + 1}
    lesson_state.load({compose.STATE_KEY: state})
    samples = compose.session_samples(session)
    composed = compose.compose_from_ir(state["ir"], turns=state.get("turns") or [],
                                       samples=samples, run_clock=_clock(state),
                                       name=str(session.get("name") or ""))
    state["derived_questions"] = composed.derived_questions
    compose.persist({**session, "draft_version": int(expect_version)}, composed, state,
                    tenant_id=tenant_id, action=action)
    _audit(session, tenant_id, actor, [p for p in state.get("patches") or []
                                       if p not in (before.get("patches") or [])])
    return state


def _fresh(session: Mapping[str, Any]) -> dict[str, Any]:
    from services.api.teams_session_store import get_teams_session_store
    return get_teams_session_store().get(str(session["session_id"])) or dict(session)


def _skill(ir: Mapping[str, Any], eid: str) -> tuple[str, dict[str, Any]]:
    if eid not in _skills(ir):
        raise SkillLoopError("SKILL_NOT_FOUND", "Không có bước này trong quy trình.", eid)
    return _skills(ir)[eid]


def _entry(el: Mapping[str, Any], entry: Mapping[str, Any] | None = None) -> dict[str, Any]:
    return {"element_digest": lesson_state.element_digest(el), "open_questions": [],
            "corrections": 0, "last_test": None, **dict(entry or {})}


def _version(session: Mapping[str, Any]) -> int:
    return int(session.get("draft_version") or 0)


def _questions_of(ir: Mapping[str, Any], eid: str) -> list[str]:
    return [str(q["id"]) for q in ir.get("questions") or [] if q.get("element_id") == eid]


def _with_questions(ir: dict[str, Any], questions: list[dict[str, Any]]) -> dict[str, Any]:
    have = {q.get("id") for q in ir.get("questions") or []}
    ir["questions"] = [*(ir.get("questions") or []),
                       *(q for q in questions if q.get("id") not in have)]
    return ir


# ── doors (D-29) ─────────────────────────────────────────────────────────────────────

def next(session: Mapping[str, Any], *, tenant_id: str, locale: str = "vi",  # noqa: A001
         actor: str = "") -> dict[str, Any]:
    """Plan → skills (letters, D-34 audit + demote, cursor on the first skill), or move the
    cursor past a locked skill. ``next`` is the D-29 name."""
    del locale  # platform copy is vi (D-15)
    state, ir, loop = _parts(session)
    if loop["phase"] != LoopPhase.PLAN.value:
        before = copy.deepcopy(loop)
        _settle(loop, ir, ir)
        if loop != before:
            lesson_state.save(session, loop, tenant_id=tenant_id, actor=actor or None,
                              expect_version=_version(session), action="lesson_next")
        return view(_fresh(session))
    before = copy.deepcopy(state)
    samples = compose.session_samples(session)
    leaves = fg.audit(ir, turns=state.get("turns") or [], turn_index=loop["turn_index"],
                      samples=samples, stage=GroundingAudit.PLAN_EXIT.value)
    state["ir"], state[lesson_state.LOOP_KEY] = ir, loop
    if leaves:
        demoted, questions = fg.demote(ir, leaves)
        edits, cur = [], ir
        for eid in dict.fromkeys(lf.element_id for lf in leaves):
            after = copy.deepcopy(cur)
            sec, i = ir_edit.position(after, eid)
            after[sec][i] = copy.deepcopy(demoted[sec][i])
            _with_questions(after, [q for q in questions if q["element_id"] == eid])
            edits.append(ir_edit.make(IrEditOp.REPLACE_ELEMENT, eid, cur, after,
                                      seq=ir_edit.next_seq(state.get("patches")) + len(edits),
                                      source=IrEditSource.TIM_PROPOSAL, actor=actor or "system"))
            cur = after
        state = ir_edit.commit(state, edits)
    loop = state[lesson_state.LOOP_KEY]
    letters = [el["letter"] for _, el in _skills(state["ir"]).values()]
    loop.update(phase=LoopPhase.SKILLS.value, cursor=None,
                letter_high_water=max(letters, key=lambda x: (len(x), x)) if letters else None)
    _commit(session, before, state, tenant_id=tenant_id, expect_version=_version(session),
            actor=actor, action="lesson_start")
    return view(_fresh(session))


def test(session: Mapping[str, Any], element_id: str, *, tenant_id: str,
         actor: str = "") -> dict[str, Any]:
    """Run the skill test of ``element_id``; stores ``last_test`` (loop only)."""
    state, ir, loop = _parts(session)
    _, el = _skill(ir, element_id)
    run = run_tests(ir, compose.session_samples(session), _clock(state))[element_id]
    entry = _entry(el, loop["skills"].get(element_id))
    was = _state_of(el, entry, run)
    entry["last_test"] = {"test_digest": run.test_digest, "result": run.result,
                          "at": lesson_state.now_iso()}
    loop["skills"][element_id] = entry
    ir_metrics.record_skill_test(run.result)
    if was == SkillState.PROPOSED.value:
        ir_metrics.record_skill_transition(SkillState.PROPOSED, SkillState.TESTING,
                                           SkillTransitionCause.TEST)
    lesson_state.save(session, loop, tenant_id=tenant_id, actor=actor or None,
                      expect_version=_version(session), action="lesson_test")
    return view(_fresh(session))


def lock(session: Mapping[str, Any], element_id: str, *, test_digest: str, expect_version: int,
         actor: str, tenant_id: str, confirm_no_effect: bool = False) -> dict[str, Any]:
    """The teacher's "Đúng rồi" (R-20): only on the CURRENT test digest of a passing test
    (or ``no_effect`` the teacher confirms), no open question; writes ``review`` + the lock
    digest in one save. Refusals: ``SKILL_TEST_STALE`` / ``SKILL_NOT_LOCKABLE`` /
    ``SKILL_LOCKED`` (locked on another test)."""
    state, ir, loop = _parts(session)
    _, el = _skill(ir, element_id)
    if ir_edit.is_locked(el):
        if el["review"].get("test_digest") == test_digest:
            return view(session)
        raise SkillLoopError("SKILL_LOCKED", "Bước này đã khoá.", element_id)
    run = run_tests(ir, compose.session_samples(session), _clock(state))[element_id]
    if run.test_digest != test_digest:
        raise SkillLoopError("SKILL_TEST_STALE", "Bài kiểm tra đã cũ — em chạy lại nhé.",
                             element_id)
    ok = run.result in _LOCKABLE or (confirm_no_effect
                                     and run.result == SkillTestResult.NO_EFFECT.value)
    if not ok or _questions_of(ir, element_id):
        raise SkillLoopError("SKILL_NOT_LOCKABLE", "Bước này chưa khoá được: bài kiểm tra "
                             "chưa đạt hoặc còn câu hỏi.", element_id)
    before = copy.deepcopy(state)
    at = lesson_state.now_iso()
    edit = ir_edit.review_edit(ir, element_id, IrEditOp.LOCK,
                               ir_edit.locked_review(test_digest, actor, at),
                               seq=ir_edit.next_seq(state.get("patches")),
                               source=IrEditSource.TEACHER_TURN, actor=actor, at=at)
    loop["skills"][element_id] = {**_entry(el, loop["skills"].get(element_id)), "last_test": {
        "test_digest": run.test_digest, "result": run.result, "at": at}}
    state["ir"], state[lesson_state.LOOP_KEY] = ir, loop
    state = ir_edit.commit(state, [edit], authorized=True)
    ir_metrics.record_skill_transition(SkillState.TESTING, SkillState.LOCKED,
                                       SkillTransitionCause.CONFIRM)
    _commit(session, before, state, tenant_id=tenant_id, expect_version=expect_version,
            actor=actor, action="lesson_lock")
    return view(_fresh(session))


def _unlock_into(state: dict[str, Any], element_id: str, actor: str) -> dict[str, Any]:
    ir, loop = state["ir"], state[lesson_state.LOOP_KEY]
    edit = ir_edit.review_edit(ir, element_id, IrEditOp.UNLOCK,
                               ir_edit.open_review(SkillStaleReason.UNLOCKED.value),
                               seq=ir_edit.next_seq(state.get("patches")),
                               source=IrEditSource.TEACHER_TURN, actor=actor)
    if loop.get("cursor") not in (None, element_id):
        loop["focus_stack"].append(loop["cursor"])
    loop.update(cursor=element_id, pending_unlock=None, phase=LoopPhase.SKILLS.value)
    ir_metrics.record_skill_transition(SkillState.LOCKED, SkillState.PROPOSED,
                                       SkillTransitionCause.UNLOCK)
    return ir_edit.commit(state, [edit], authorized=True)


def unlock(session: Mapping[str, Any], element_id: str, *, expect_version: int, actor: str,
           tenant_id: str) -> dict[str, Any]:
    """Explicit unlock (Portal click, D-35): the skill goes back to ``proposed``."""
    state, ir, loop = _parts(session)
    _, el = _skill(ir, element_id)
    if not ir_edit.is_locked(el):
        return view(session)
    before = copy.deepcopy(state)
    state["ir"], state[lesson_state.LOOP_KEY] = ir, loop
    state = _unlock_into(state, element_id, actor)
    _commit(session, before, state, tenant_id=tenant_id, expect_version=expect_version,
            actor=actor, action="lesson_unlock")
    return view(_fresh(session))


def apply_edits(session: Mapping[str, Any], edits: list[dict[str, Any]], *, tenant_id: str,
                expect_version: int, actor: str, action: str, authorized: bool = False,
                loop_update: Any = None) -> dict[str, Any]:
    """Commit edits made elsewhere (e.g. ``wiring.confirm_pending``'s unlock + set_inputs)
    through the one path: ``ir_edit.commit`` (lock rule; ``authorized`` = the caller holds
    the teacher's confirmation) → re-open moved locked skills → ``loop_update(loop)`` (e.g.
    ``lesson_state.mark_wiring_confirmed``) → one save. Returns the new view."""
    state, ir, loop = _parts(session)
    before = copy.deepcopy(state)
    state["ir"], state[lesson_state.LOOP_KEY] = ir, loop
    state = ir_edit.commit(state, edits, authorized=authorized)
    state, _ = _propagate(state, compose.session_samples(session), actor)
    if loop_update is not None:
        state[lesson_state.LOOP_KEY] = dict(loop_update(state[lesson_state.LOOP_KEY]))
    _commit(session, before, state, tenant_id=tenant_id, expect_version=expect_version,
            actor=actor, action=action)
    return view(_fresh(session))


def correct(session: Mapping[str, Any], element_id: str, text: str, *, tenant_id: str,
            actor: str, llm: Any = None, message_id: str | None = None,
            route: RouteKind | str | None = None) -> dict[str, Any]:
    """D-29 ``skill_loop.correct`` (implemented in :mod:`.skill_correct`)."""
    from . import skill_correct
    return skill_correct.correct(session, element_id, text, tenant_id=tenant_id, actor=actor,
                                 llm=llm, message_id=message_id, route=route)


def confirm_unlock(session: Mapping[str, Any], *, tenant_id: str, expect_version: int,
                   actor: str, llm: Any = None) -> dict[str, Any]:
    """Unlock + the waiting correction (implemented in :mod:`.skill_correct`)."""
    from . import skill_correct
    return skill_correct.confirm_unlock(session, tenant_id=tenant_id,
                                        expect_version=expect_version, actor=actor, llm=llm)


def add(session: Mapping[str, Any], text: str, *, tenant_id: str, actor: str, llm: Any = None,
        message_id: str | None = None) -> dict[str, Any]:
    """"Thêm bước …" (D-25, implemented in :mod:`.skill_correct`)."""
    from . import skill_correct
    return skill_correct.add(session, text, tenant_id=tenant_id, actor=actor, llm=llm,
                             message_id=message_id)


_READER_SECTIONS = ("steps", "outputs", "notifications", "approvals")


def _dead_end_chain(ir: Mapping[str, Any], element_id: str) -> list[str]:
    """``element_id`` + the sources/steps that would read into nothing once it is gone: an
    upstream skill joins when EVERY skill reading it is in the chain (a producer with another
    consumer stays). Only while another output/notification remains — removing the last one
    keeps its upstream for the replacement ("Thêm bước …"); wiring reports it until then."""
    from .validate import element_index
    from .wiring_checks import refs_of
    index = element_index(ir)
    readers = {eid: [r for sec in _READER_SECTIONS for r in ir.get(sec) or []
                     if eid in refs_of(r, sec)] for eid in index}
    chain, todo = [element_id], [element_id]
    while todo:
        sec, el = index[todo.pop()]
        for up in refs_of(el, sec):
            if up in index and up not in chain and index[up][0] in ("sources", "steps") and \
                    all(r.get("id") in chain for r in readers[up]):
                chain.append(up)
                todo.append(up)
    sinks_left = [e for e, (sec, _) in index.items()
                  if sec in ("outputs", "notifications") and e not in chain]
    return chain if sinks_left else [element_id]


def remove(session: Mapping[str, Any], element_id: str, *, expect_version: int, actor: str,
           tenant_id: str) -> dict[str, Any]:
    """"Bỏ bước C" (D-25): refused while it is locked or another skill reads it; its dead-end
    upstream (:func:`_dead_end_chain`) goes with it in the same save — never orphaned (a
    locked member ⇒ refused, the teacher unlocks or rewires it first)."""
    from .wiring_checks import refs_of
    state, ir, loop = _parts(session)
    _, el = _skill(ir, element_id)
    if ir_edit.is_locked(el):
        raise SkillLoopError("SKILL_LOCKED", "Bước này đã khoá — mở khoá trước khi bỏ.",
                             element_id)
    readers = [e.get("letter") or e["id"] for sec in _READER_SECTIONS
               for e in ir.get(sec) or [] if element_id in refs_of(e, sec)]
    if readers:
        raise SkillLoopError("SKILL_IN_USE", f"Bước {', '.join(readers)} đang đọc bước này — "
                             "nối lại trước khi bỏ.", element_id)
    chain = _dead_end_chain(ir, element_id)
    for eid in chain[1:]:
        up = _skills(ir)[eid][1]
        if ir_edit.is_locked(up):
            mine, theirs = el.get("letter") or element_id, up.get("letter") or eid
            raise SkillLoopError("SKILL_LOCKED", f"Bỏ bước {mine} thì bước {theirs} (đã khoá) "
                                 f"không còn bước nào dùng — mở khoá {theirs} hoặc nối nó vào "
                                 "bước khác trước khi bỏ.", eid)
    before = copy.deepcopy(state)
    state["ir"], state[lesson_state.LOOP_KEY] = ir, loop
    edits, cur = [], ir
    for eid in chain:  # downstream first: no edit leaves a dangling reference
        section = _skills(cur)[eid][0]
        after = copy.deepcopy(cur)
        after[section] = [e for e in after[section] if e.get("id") != eid]
        after["questions"] = [q for q in after.get("questions") or []
                              if q.get("element_id") != eid]
        edits.append(ir_edit.make(IrEditOp.REMOVE_ELEMENT, eid, cur, after,
                                  seq=ir_edit.next_seq(state.get("patches")) + len(edits),
                                  source=IrEditSource.TEACHER_TURN, actor=actor))
        cur = after
    state = ir_edit.commit(state, edits)
    _commit(session, before, state, tenant_id=tenant_id, expect_version=expect_version,
            actor=actor, action="lesson_remove")
    return view(_fresh(session))


__all__ = ["EXAM_RESULT_KEY", "SPLIT_AFTER", "SPLIT_SUGGESTION_VI", "SkillLoopError", "UNLOCK_QUESTION_VI", "add",
           "apply_edits",
           "confirm_unlock", "correct", "follow_up", "lock", "next", "remove", "test", "unlock",
           "view"]
