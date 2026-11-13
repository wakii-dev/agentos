"""Dạy việc v3 — the lesson doors ``/teach/{session_id}/lesson…`` (spec teach-compose-v2 D-29).

A v3 teaching session (``compose_version == "v3"``, D-30) is taught one skill at a time: the
Portal (and the simulated student, D-27) reads the **LoopView** (``teach-skill-loop.schema.json``
root) and acts through these doors. Every door returns the full LoopView, so the client
re-hydrates from ONE shape (R-28: resume on any device is a ``GET``).

Harness (rules §0): **Orchestration** (phase + cursor) · **Validation** (skill tests, exam) ·
**Governance** (lock / unlock / wiring confirmation are the teacher's clicks, carried here as
``authorized`` acts; the activation gate ``EXAM_REQUIRED`` lives at ``POST …/activate``).

* No logic of its own: each door calls the one ``process_ir`` implementation
  (``skill_loop`` · ``wiring`` · ``exam`` · ``field_grounding`` · ``lesson_state``) in a thread.
* Not a lesson (v1/v2 session) or no Process IR yet ⇒ ``404`` (the Portal renders nothing).
* Named refusals carry their code in ``detail.code`` / ``detail.error`` / ``detail.errors[]``
  (one table: ``chat_worker_v2.lesson_error``); ``LOCKED_ELEMENT_TOUCHED`` ⇒ 409 ``SKILL_LOCKED``.
* Writes are version-checked (``expect_version`` = the LoopView's ``draft_version``):
  another device wrote first ⇒ 409 ``DRAFT_VERSION_STALE`` ⇒ the client reloads.
* The ``…/correct`` door is a conversational input (R-27): it passes the ``teams_chat`` input
  guard first; corrections normally arrive through ``POST /teach/{id}/chat`` (routed by the
  topic router in ``chat_worker_v2.lesson_turn``).
"""
from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import Any, Callable

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from services.runtime.ai.chat_worker_v2 import lesson_error
from services.runtime.ai.process_ir import lesson_state, skill_loop, version, wiring
from services.runtime.ai.process_ir.compose import STATE_KEY, session_samples

from ._teams_helpers import _get_store, _get_tenant_id, _record_audit, _require_session
from .auth import Principal, current_principal
from .routes_teach_events import bind_teach_door

#: Mounted under ``routes_teach.router`` (prefix ``/teach``): app.py is at its LOC budget, so
#: the teach door registers its own sub-surface (same prefix, same auth, D-29).
router = APIRouter(tags=["teach-lesson"], dependencies=[Depends(bind_teach_door)])

#: Ids minted by ``POST /uploads`` (``routes_uploads``) — the only shape the exam reads.
_UPLOAD_ID = r"^up_[0-9a-f]{16}$"
#: Sample-sized expected results only (the exam compares on the session's sample rows).
EXAM_MAX_BYTES = 10 * 1024 * 1024
EXAM_MAX_KEYS = 20


class VersionBody(BaseModel):
    expect_version: int = Field(..., ge=0)


class LockBody(VersionBody):
    test_digest: str = Field(..., min_length=1, max_length=128)
    confirm_no_effect: bool = False


class CorrectBody(BaseModel):
    text: str = Field(..., min_length=1, max_length=4000)


class WiringBody(BaseModel):
    text: str | None = Field(None, max_length=4000)


class WiringConfirmBody(VersionBody):
    proposal_digest: str = Field(..., min_length=1, max_length=128)


class ExamBody(BaseModel):
    expected_upload_id: str = Field(..., pattern=_UPLOAD_ID)
    keys: list[str] = Field(default_factory=list, max_length=EXAM_MAX_KEYS)


def _refused(status: int, code: str, message: str, **extra: Any) -> HTTPException:
    return HTTPException(status, {"error": code, "code": code, "message_vi": message,
                                  "errors": [{"code": code, "detail": message}], **extra})


def _lesson(session_id: str, p: Principal, *, read: bool = False) -> tuple[str, dict[str, Any]]:
    """``(tenant_id, session)`` of the caller's v3 lesson; anything else is 404.

    ``read=True`` (the view only) applies the shared draft-read policy of
    ``_teams_session.require_session``: platform.admin may VIEW any lesson; every
    write door stays owner-scoped (#1716)."""
    tenant_id = _get_tenant_id(p)
    sess = _require_session(session_id, tenant_id, _get_store(), actor=p.username,
                            is_admin=read and p.is_admin)
    if not version.is_lesson(sess):
        raise _refused(404, "LESSON_NOT_FOUND", "Phiên này không phải bài dạy từng bước.")
    state = sess.get(STATE_KEY)
    if not isinstance(state, dict) or not isinstance(state.get("ir"), dict):
        raise _refused(404, "LESSON_NOT_STARTED", "Bài dạy chưa có quy trình — đề xuất trước.")
    return tenant_id, sess


def _check_version(sess: dict[str, Any], expect_version: int) -> None:
    if int(sess.get("draft_version") or 0) != expect_version:
        raise _refused(409, "DRAFT_VERSION_STALE", "Bản nháp vừa được sửa ở nơi khác — tải lại.")


async def _door(session_id: str, p: Principal, action: str,
                act: Callable[[str, dict[str, Any]], dict[str, Any]], *,
                read: bool = False) -> dict:
    """Run ``act(tenant_id, session)`` in a thread; map named refusals; audit the write."""
    tenant_id, sess = _lesson(session_id, p, read=read)
    try:
        view = await asyncio.to_thread(act, tenant_id, sess)
    except Exception as exc:  # noqa: BLE001 — named refusals → HTTP; anything else re-raises
        named = lesson_error(exc)
        if named is None:
            raise
        status, code, message = named
        extra = {"question": dict(exc.question)} if code == "CONTEXT_BUDGET_EXCEEDED" else {}
        if getattr(exc, "letters", None):
            extra["letters"] = list(exc.letters)
        raise _refused(status, code, message, **extra) from None
    if not read:
        _record_audit(tenant_id, session_id, p, action, "lesson",
                      after_state={"phase": view.get("phase"), "cursor": view.get("cursor"),
                                   "draft_version": view.get("draft_version")})
    return {"ok": True, "data": view}


@router.get("/{session_id}/lesson")
async def lesson_view(session_id: str, p: Principal = Depends(current_principal)) -> dict:
    """The LoopView (resume on any device, R-28)."""
    return await _door(session_id, p, "lesson_view", lambda _t, s: skill_loop.view(s),
                       read=True)


@router.post("/{session_id}/lesson/next")
async def lesson_next(session_id: str, body: VersionBody,
                      p: Principal = Depends(current_principal)) -> dict:
    """Plan → skills (letters, plan-exit grounding audit), or past a locked cursor."""
    def act(tenant_id: str, sess: dict[str, Any]) -> dict[str, Any]:
        _check_version(sess, body.expect_version)
        return skill_loop.next(sess, tenant_id=tenant_id, actor=p.username)
    return await _door(session_id, p, "lesson_next", act)


@router.post("/{session_id}/lesson/skills/{element_id}/test")
async def lesson_test(session_id: str, element_id: str,
                      p: Principal = Depends(current_principal)) -> dict:
    return await _door(session_id, p, "lesson_test", lambda t, s: skill_loop.test(
        s, element_id, tenant_id=t, actor=p.username))


@router.post("/{session_id}/lesson/skills/{element_id}/lock")
async def lesson_lock(session_id: str, element_id: str, body: LockBody,
                      p: Principal = Depends(current_principal)) -> dict:
    """"Đúng rồi" (R-20): only on the current test digest of a passing test."""
    return await _door(session_id, p, "lesson_lock", lambda t, s: skill_loop.lock(
        s, element_id, test_digest=body.test_digest, expect_version=body.expect_version,
        actor=p.username, tenant_id=t, confirm_no_effect=body.confirm_no_effect))


@router.post("/{session_id}/lesson/skills/{element_id}/unlock")
async def lesson_unlock(session_id: str, element_id: str, body: VersionBody,
                        p: Principal = Depends(current_principal)) -> dict:
    """The teacher's unlock click (D-35). When Tím asked to unlock THIS skill for a waiting
    correction (``pending_unlock``), the click confirms it: unlock + that correction."""
    def act(tenant_id: str, sess: dict[str, Any]) -> dict[str, Any]:
        pending = lesson_state.load(sess).get("pending_unlock") or {}
        if pending.get("element_id") == element_id:
            return skill_loop.confirm_unlock(sess, tenant_id=tenant_id,
                                             expect_version=body.expect_version,
                                             actor=p.username)
        return skill_loop.unlock(sess, element_id, expect_version=body.expect_version,
                                 actor=p.username, tenant_id=tenant_id)
    return await _door(session_id, p, "lesson_unlock", act)


@router.post("/{session_id}/lesson/skills/{element_id}/correct")
async def lesson_correct(session_id: str, element_id: str, body: CorrectBody,
                         p: Principal = Depends(current_principal)) -> dict:
    """One correction of one skill (D-29); guarded like a chat turn (R-27)."""
    from services.runtime.ai.chat_worker_guard import guard_input_frame

    blocked = await asyncio.to_thread(guard_input_frame, _get_tenant_id(p), body.text,
                                      f"lesson_{session_id}")
    if blocked is not None:
        raise _refused(422, "GUARD_BLOCKED", str(blocked["data"]["reply"]))
    return await _door(session_id, p, "lesson_correct", lambda t, s: skill_loop.correct(
        s, element_id, body.text, tenant_id=t, actor=p.username))


@router.post("/{session_id}/lesson/wiring")
async def lesson_wiring(session_id: str, body: WiringBody,
                        p: Principal = Depends(current_principal)) -> dict:
    """Propose the wiring (``text: null`` = Tím reads it off the IR; a sentence = the D-26
    grammar, LLM fallback). Stored as the pending proposal; nothing applied (R-22)."""
    def act(tenant_id: str, sess: dict[str, Any]) -> dict[str, Any]:
        plan = wiring.propose_plan(sess, body.text, tenant_id=tenant_id)
        loop = lesson_state.set_wiring_pending(lesson_state.load(sess), plan.state())
        lesson_state.save(sess, loop, tenant_id=tenant_id, actor=p.username,
                          expect_version=int(sess.get("draft_version") or 0),
                          action="lesson_wiring")
        return skill_loop.view(skill_loop._fresh(sess))
    return await _door(session_id, p, "lesson_wiring", act)


@router.post("/{session_id}/lesson/wiring/confirm")
async def lesson_wiring_confirm(session_id: str, body: WiringConfirmBody,
                                p: Principal = Depends(current_principal)) -> dict:
    """The teacher confirms the pending proposal: unlock + set_inputs edits and the confirmed
    digest in ONE save; nothing re-opened ⇒ the lesson moves on to the exam."""
    def act(tenant_id: str, sess: dict[str, Any]) -> dict[str, Any]:
        from services.runtime.ai.process_ir import ir_edit
        from services.runtime.ai.process_ir.enums import LoopPhase

        _check_version(sess, body.expect_version)
        state = sess[STATE_KEY]
        edits, _ = wiring.confirm_pending(
            state["ir"], lesson_state.load(sess), body.proposal_digest, actor=p.username,
            next_seq=ir_edit.next_seq(state.get("patches")),
            samples=session_samples(sess))
        view = skill_loop.apply_edits(
            sess, edits, tenant_id=tenant_id, expect_version=body.expect_version,
            actor=p.username, action="lesson_wiring_confirm", authorized=True,
            loop_update=lambda lp: lesson_state.mark_wiring_confirmed(lp, body.proposal_digest))
        if view["phase"] != LoopPhase.WIRING.value:
            return view  # a skill re-opened: back to the skills
        fresh = skill_loop._fresh(sess)
        loop = {**lesson_state.load(fresh), "phase": LoopPhase.EXAM.value}
        lesson_state.save(fresh, loop, tenant_id=tenant_id, actor=p.username,
                          expect_version=int(fresh.get("draft_version") or 0),
                          action="lesson_exam_ready")
        return skill_loop.view(skill_loop._fresh(sess))
    return await _door(session_id, p, "lesson_wiring_confirm", act)


@router.post("/{session_id}/lesson/exam")
async def lesson_exam(session_id: str, body: ExamBody,
                      p: Principal = Depends(current_principal)) -> dict:
    """The final exam (R-23): the teacher's expected result (an upload) vs the full-DAG dry
    run, keyed by ``keys``. ``IR_UNGROUNDED`` (409) while a value leaf has no evidence."""
    path = _upload_path(p.username, body.expected_upload_id)
    return await _door(session_id, p, "lesson_exam", lambda t, s: _run_exam(
        s, path, body.keys, tenant_id=t, actor=p.username))


def _upload_path(username: str, upload_id: str) -> Path:
    """The one file of ``upload_id`` under the caller's own upload folder (``routes_uploads``
    layout: ``UPLOAD_DIR/<user>/<upload_id>/<file>``) — never another user's."""
    from .config import UPLOAD_DIR

    if not re.fullmatch(_UPLOAD_ID, upload_id):
        raise _refused(422, "EXAM_UPLOAD_INVALID", "Mã tệp kết quả mong muốn không hợp lệ.")
    folder = UPLOAD_DIR / Path(username).name / upload_id
    files = sorted(f for f in folder.iterdir() if f.is_file()) if folder.is_dir() else []
    if len(files) != 1:
        raise _refused(404, "EXAM_UPLOAD_NOT_FOUND", "Không tìm thấy tệp kết quả mong muốn — "
                       "tải lên lại giúp em.")
    if files[0].stat().st_size > EXAM_MAX_BYTES:
        raise _refused(413, "EXAM_UPLOAD_TOO_LARGE", "Tệp kết quả mong muốn quá lớn.")
    return files[0]


def _read_expected(path: Path) -> dict[str, Any]:
    """``{columns, rows}`` of the expected result through the ONE upload reader (csv_io)."""
    from services.runtime.csv_io import read_csv_robust, read_excel_robust

    reader = read_excel_robust if path.suffix.lower() in (".xlsx", ".xls", ".xlsm") \
        else read_csv_robust
    frame = reader(path)
    frame = frame.astype(object).where(frame.notna(), None)
    return {"columns": [str(c) for c in frame.columns], "rows": frame.values.tolist()}


def _run_exam(sess: dict[str, Any], path: Path, keys: list[str], *, tenant_id: str,
              actor: str) -> dict[str, Any]:
    from services.runtime.ai.process_ir import exam, field_grounding
    from services.runtime.ai.process_ir.assemble import upgrade_ir
    from services.runtime.ai.process_ir.enums import ExamVerdict, LoopPhase

    loop = lesson_state.load(sess)
    if loop["phase"] == LoopPhase.PLAN.value:
        raise skill_loop.SkillLoopError("LESSON_NOT_STARTED", "Bài dạy chưa bắt đầu.")
    state, samples = sess[STATE_KEY], session_samples(sess)
    ir = upgrade_ir(state["ir"])
    grounding = field_grounding.exam_grounding(ir, turns=state.get("turns") or [],
                                               turn_index=loop["turn_index"], samples=samples)
    outcome = exam.grade(ir, samples, _read_expected(path), keys=keys, grounding=grounding,
                         run_clock=skill_loop._clock(state))
    result = outcome.result
    passed = result["result"] == ExamVerdict.PASS.value
    if loop["phase"] in (LoopPhase.WIRING.value, LoopPhase.EXAM.value, LoopPhase.READY.value):
        loop["phase"] = (LoopPhase.READY if passed else LoopPhase.EXAM).value
    loop["exam"] = {"result": result["result"], "ir_digest": result["ir_digest"],
                    "at": lesson_state.now_iso()}
    lesson_state.save(sess, loop, tenant_id=tenant_id, actor=actor,
                      expect_version=int(sess.get("draft_version") or 0), action="lesson_exam",
                      extra={skill_loop.EXAM_RESULT_KEY: dict(result)})  # re-read by GET
    return skill_loop.view(skill_loop._fresh(sess), exam_result=dict(result))


__all__ = ["router"]
