"""The FAQ approval chain — ONE engine, the chain read from DATA (R-19 R-26b), with the
lifecycle rules of spec kb-doc-faq-lifecycle (D-4, D-10, D-12, D-14, R-3, R-17).

Governance: who must say yes, in what order, before an FAQ serves. The chain is
``kb_approval_stage`` (resolved by :mod:`approval_chain`, re-exported here). D-4 for
every chain: skip-ahead, owner-lock, no send-back. Who = stage role ∧ department
(:mod:`department_access`); ``platform.admin`` only reads (D-15). Every write claims
the row version first (D-12); a release that skipped a step runs the grounding gate the
caller passes, which the final stage may override with a reason (D-14); a decision that
can change serving calls :func:`recompute_serving` in the same transaction (D-2). No
chain ⇒ historical direct publish. Every transition is journalled in ``kb_gate_log``
(stage + acting role + person, R-24). Callers own the transaction.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Callable, Sequence

from . import department_access as access
from . import faq_gate as gate, faq_gate_proposal as proposed, faq_store, kb_events
from .approval_chain import (
    ADMIN_ROLE, CODE_ADMIN_READ_ONLY, CODE_FINAL_STAGE_ONLY, CODE_FORBIDDEN_STAGE,
    CODE_STAGE_AMBIGUOUS, DECISION_STAGE_APPROVED, DECISION_SUBMITTED,
    GRANULARITY_PER_DOCUMENT, GRANULARITY_PER_QUESTION, SOD_MODES, SOD_NO_PREV_ACTOR,
    SOD_NO_SELF_EDIT, SOD_OFF, Ambiguity, Chain, ChainRoleError, ChainStateError, Stage,
    acted_through, acting_role, assert_four_eyes, assert_sod, category_of_document,
    category_of_row, entry_after_creator, first_stage, held_roles, holds_final, is_final,
    load_chain, may_act, may_edit, next_stage, passed_stages, previous_stage,
    refusal_code, resolve_chain, sod_blocking_stage, stage_by_id, stage_by_key,
)
from .faq_lifecycle_store import set_lifecycle_fields

logger = logging.getLogger(__name__)

#: "Inside the chain, waiting for a stage to act". ``changes_requested`` belongs here:
#: a pre-lifecycle row an upper stage sent back still waits in the previous queue.
IN_CHAIN_STATUSES: tuple[str, ...] = access.IN_CHAIN_STATUSES
#: The department-aware worklist reads live in :mod:`department_access` (re-exported).
pending_counts = access.pending_counts
pending_for_stage = access.pending_for_stage
CODE_FAQ_TERMINAL = "FAQ_TERMINAL"
CODE_SEND_BACK_DISABLED = "SEND_BACK_DISABLED"
CODE_GATE_BLOCKED = "GATE_BLOCKED"
CODE_OVERRIDE_FORBIDDEN = "OVERRIDE_FORBIDDEN"
#: Max length of a gate-override reason (requirement doc §6.3 / R-10b: 500 characters).
OVERRIDE_REASON_MAX = 500

#: A grounding check the API passes in (``api._kb_faq_db.row_grounding``): row → verdict.
GateCheck = Callable[[dict[str, Any]], gate.GateOutcome]


class GateBlocked(ValueError):
    """422: the grounding gate refused content that would go straight to Đã duyệt
    (D-10 / D-14). ``outcome.detail`` names the mismatch; nothing was saved."""

    code = CODE_GATE_BLOCKED

    def __init__(self, outcome: gate.GateOutcome) -> None:
        super().__init__(outcome.detail or "Nội dung không khớp văn bản nguồn.")
        self.outcome = outcome


def chain_for_row(conn: Any, tenant_id: str, row: dict[str, Any]) -> tuple[Stage, ...]:
    """The chain that governs THIS FAQ — by the row's own category (R-13), strict:
    a step that cannot be resolved refuses with ``STAGE_AMBIGUOUS``."""
    return resolve_chain(conn, tenant_id, category_id=category_of_row(row)).require()


def entry_state(conn: Any, tenant_id: str, *, category_id: int | None = None,
                document_id: Any = None) -> tuple[str, int | None]:
    """(status, approval_stage_id) a NEW generated FAQ starts in: ``('candidate',
    <first stage>)`` with a chain, ``('published', None)`` without one. Hand-added FAQ
    enter by their creator instead (:func:`entry_after_creator`)."""
    resolved = (category_id if category_id is not None
                else category_of_document(conn, document_id))
    stage = first_stage(resolve_chain(conn, tenant_id, category_id=resolved).require())
    return ((faq_store.STATUS_PUBLISHED, None) if stage is None
            else (faq_store.STATUS_CANDIDATE, stage.id))


def is_pending(row: dict[str, Any]) -> bool:
    """Waiting somewhere in the chain (status-only probe)."""
    return (str(row.get("status") or "") in IN_CHAIN_STATUSES
            and row.get("approval_stage_id") is not None)


def pending_stage(chain: Sequence[Stage], row: dict[str, Any]) -> Stage | None:
    """The stage this row waits on; ``None`` only when the row is not pending. A row
    whose stage was ARCHIVED falls back to the FIRST active stage (never a bypass)."""
    if not is_pending(row):
        return None
    return stage_by_id(chain, row.get("approval_stage_id")) or first_stage(chain)


def refusal_error(chain: Sequence[Stage], stage: Stage, roles: Sequence[str], *,
            final_only: bool = False) -> ChainRoleError:
    code = refusal_code(chain, roles)
    if code == CODE_ADMIN_READ_ONLY:
        return ChainRoleError("Quản trị nền tảng chỉ xem và cấu hình — không thao tác FAQ "
                              "thay phòng ban.", stage=stage, code=code)
    if final_only and acted_through(chain, stage, roles) is not None:
        return ChainRoleError(
            f"FAQ này chỉ “{chain[-1].label}” ({chain[-1].role}) được thao tác — văn bản do "
            "cấp cuối tải lên hoặc đang tra cứu; anh chị chỉ xem.",
            stage=chain[-1], code=CODE_FINAL_STAGE_ONLY)
    return ChainRoleError(
        f"Bước “{stage.label}” do vai {stage.role} quyết định — bạn không có vai này.",
        stage=stage, code=CODE_FORBIDDEN_STAGE)


def assert_may_edit(chain: Sequence[Stage], row: dict[str, Any], roles: Sequence[str], *,
                    final_only: bool = False) -> Stage | None:
    """Raise unless ``roles`` may edit ``row`` where it waits (the stage's ``can_edit``
    + its role, or a later one — skip-ahead); returns the pending stage."""
    stage = pending_stage(chain, row)
    if stage is None:
        return None
    if not stage.can_edit:
        raise ChainRoleError(
            f"Bước duyệt “{stage.label}” không được sửa nội dung FAQ — hãy duyệt hoặc huỷ.",
            stage=stage, code="STAGE_NOT_EDITABLE")
    if acted_through(chain, stage, roles, final_only=final_only) is None:
        raise refusal_error(chain, stage, roles, final_only=final_only)
    return stage


def _require_pending(chain: Sequence[Stage], row: dict[str, Any]) -> Stage:
    stage = pending_stage(chain, row)
    if stage is None:
        raise ChainStateError(
            "FAQ này không nằm trong chuỗi phê duyệt (đã duyệt, đã gỡ hoặc đã huỷ).",
            code="NOT_IN_CHAIN", status=str(row.get("status") or ""))
    return stage


def assert_not_terminal(row: dict[str, Any]) -> None:
    """Huỷ / Đã gỡ are final (R-2): no transition, no edit — the cancel attributes stay
    exactly as recorded (R-7 immutability)."""
    if access.is_terminal(row):
        raise ChainStateError(
            "FAQ đã ở trạng thái cuối (Huỷ / Đã gỡ) — không thao tác được nữa; lịch sử "
            "được giữ nguyên.", code=CODE_FAQ_TERMINAL, status=str(row.get("status") or ""))


def _required_text(value: Any, message: str) -> str:
    text = " ".join(str(value or "").split())
    if not text:
        raise ValueError(message)
    return text


def _require_granularity(stage: Stage, wanted: str) -> None:
    if stage.granularity != wanted:
        how = "theo văn bản" if stage.granularity == GRANULARITY_PER_DOCUMENT else "từng câu"
        raise ChainStateError(
            f"Bước “{stage.label}” duyệt {how} — hãy dùng đúng cách duyệt của bước này.",
            code="WRONG_GRANULARITY", status=stage.granularity)


def assert_unanswered_exists(conn: Any, tenant_id: str, unanswered_id: int) -> int:
    """Validate the ``kb_unanswered`` row an FAQ is created FROM (R-26b), at creation."""
    with conn.cursor() as cur:
        cur.execute("SELECT id FROM kb_unanswered WHERE id = %s AND tenant_id = %s",
                    (int(unanswered_id), tenant_id))
        if cur.fetchone() is None:
            raise ValueError(
                f"Không tìm thấy câu chưa trả lời #{unanswered_id} trong tenant này.")
    return int(unanswered_id)


def resolve_unanswered(conn: Any, tenant_id: str, unanswered_id: int) -> bool:
    """Mark the backlog question handled — ONLY when its FAQ goes live (R-26b)."""
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_unanswered SET resolved_at = NOW() "
            "WHERE id = %s AND tenant_id = %s AND resolved_at IS NULL RETURNING id",
            (int(unanswered_id), tenant_id))
        return cur.fetchone() is not None


# ── shared write steps ───────────────────────────────────────────────────────


def _gate_version() -> str:
    from services.api.config_flags_extra import kb_gate_version

    return kb_gate_version()


def journal(conn: Any, tenant_id: str, row: dict[str, Any], *, decision: str,
             stage: Stage | None, actor: str, roles: Sequence[str], reason: str,
             detail: str = "") -> None:
    faq_store.log_gate(
        conn, tenant_id, subject_kind=gate.SUBJECT_FAQ, decision=decision,
        subject_id=int(row["id"]), document_id=row.get("source_document_id"),
        section_path=str(row.get("section_path") or ""), reason_code=reason,
        detail=detail, gate_version=_gate_version(), actor=actor,
        approval_stage_id=stage.id if stage else None,
        actor_role=acting_role(stage, roles) if stage else "")


def recompute_serving(conn: Any, tenant_id: str, document_id: Any, *,
                      actor: str = "SYSTEM") -> None:
    """D-2: after an FAQ decision, same transaction — serving flag, BR-06 (a) notice and a
    deferred cutover the decision completed (``kb_events.after_serving_change``)."""
    if document_id is not None:
        kb_events.after_serving_change(conn, tenant_id, int(document_id), actor=actor)


def mark_first_decision(conn: Any, tenant_id: str, row: dict[str, Any], decision: str) -> None:
    """``first_decided_at`` / ``first_decision`` — written once, on the first release or
    cancel (the M1–M9 denominators), never overwritten."""
    if row.get("first_decided_at") is None:
        set_lifecycle_fields(conn, tenant_id, int(row["id"]), first_decision=decision,
                             first_decided_at=datetime.now(timezone.utc))


def record_gate_override(conn: Any, tenant_id: str, row: dict[str, Any], *, actor: str,
                         roles: Sequence[str], stage: Stage | None, reason: str,
                         outcome: gate.GateOutcome) -> None:
    """D-14: the final stage saved content the grounding gate refused. The gate's own
    verdict is KEPT (``gate_override`` + a ``kb_gate_log`` row ``overridden``) — a
    recorded human decision, never a loosened check."""
    from services.runtime.migrations._kb_vocab import DECISION_OVERRIDDEN

    text = " ".join(str(reason or "").split())
    if not text or len(text) > OVERRIDE_REASON_MAX:
        raise ValueError("Vượt cổng bám văn bản cần lý do (1–500 ký tự).")
    at = datetime.now(timezone.utc)
    set_lifecycle_fields(conn, tenant_id, int(row["id"]), gate_override={
        "by": actor, "at": at.isoformat(), "reason": text,
        "verdict": {"reason": outcome.reason, "detail": outcome.detail}})
    journal(conn, tenant_id, row, decision=DECISION_OVERRIDDEN, stage=stage, actor=actor,
             roles=roles, reason=outcome.reason, detail=f"{text} — cổng: {outcome.detail}")


def run_gate(conn: Any, tenant_id: str, row: dict[str, Any], *, check: GateCheck | None,
             outcome: gate.GateOutcome | None = None, may_override: bool, actor: str,
             roles: Sequence[str], stage: Stage | None, override_reason: str = "") -> None:
    """Grounding gate for content going straight to Đã duyệt (D-10 / D-14).

    Passes ⇒ nothing. Fails ⇒ :class:`GateBlocked`, unless ``override_reason`` is given:
    then the final stage (``may_override``) saves it with the override recorded, and
    anybody else gets 403 ``OVERRIDE_FORBIDDEN`` (Cấp 1 never overrides)."""
    verdict = outcome if outcome is not None else proposed.release_verdict(row, check)
    if verdict is None or verdict.ok:
        return
    if not str(override_reason or "").strip():
        raise GateBlocked(verdict)
    if not may_override:
        raise ChainRoleError("Chỉ cấp duyệt cuối được vượt cổng bám văn bản.",
                             stage=stage, code=CODE_OVERRIDE_FORBIDDEN)
    record_gate_override(conn, tenant_id, row, actor=actor, roles=roles, stage=stage,
                         reason=override_reason, outcome=verdict)


def _publish(conn: Any, tenant_id: str, row: dict[str, Any], *, actor: str,
             stage: Stage) -> None:
    """Cross the serving boundary: the FINAL stage said yes (R-19); the row stays pinned
    to the stage that released it. ``needs_review`` (fact flags) is not cleared; a failed
    creation-time embedding is retried."""
    faq_id = int(row["id"])
    fields: dict[str, Any] = {
        "status": faq_store.STATUS_PUBLISHED, "review_note": None, "approval_stage_id": stage.id,
        "reject_reason": None, "retract_reason": None, "bump_revision": True,
        **proposed.cleared_fields(row),   # #2769: the "Đề xuất huỷ" is decided
    }
    if not str(row.get("published_by") or "").strip():  # production provenance stays
        fields["published_by"] = f"approval:{actor}"[:120]
    if not row.get("has_embedding"):
        fields["embedding"] = faq_store.embed_question(str(row.get("question") or ""))
    faq_store.update_faq(conn, tenant_id, faq_id, **fields)
    mark_first_decision(conn, tenant_id, row, faq_store.STATUS_PUBLISHED)
    backlog_id = row.get("source_unanswered_id")
    if backlog_id and resolve_unanswered(conn, tenant_id, int(backlog_id)):
        logger.info("kb approval: backlog question %s resolved by faq %s", backlog_id, faq_id)


def _advance(conn: Any, tenant_id: str, row: dict[str, Any], chain: Sequence[Stage],
             stage: Stage, target: Stage, *, actor: str, roles: Sequence[str],
             note: str) -> str:
    """Pass one row through ``stage`` … ``target`` (one decision); returns the verdict."""
    faq_id = int(row["id"])
    following = next_stage(chain, target)
    faq_store.add_revision(conn, tenant_id, faq_id,
                           note=f"duyệt bước {target.stage_key}", edited_by=actor)
    if following is None:
        _publish(conn, tenant_id, row, actor=actor, stage=target)
        decision = gate.DECISION_PUBLISHED
    else:
        faq_store.update_faq(conn, tenant_id, faq_id, status=faq_store.STATUS_CANDIDATE,
                             approval_stage_id=following.id, review_note=None,
                             bump_revision=True)
        decision = DECISION_STAGE_APPROVED
    skipped = f" (duyệt thay từ bước {stage.stage_key})" if target.id != stage.id else ""
    journal(conn, tenant_id, row, decision=decision, stage=target, actor=actor,
             roles=roles, reason=gate.REASON_OK,
             detail=((note or target.label) + skipped)[:500])
    kb_events.faq_decided(conn, tenant_id, row, level=kb_events.chain_level(chain, target),
                          decision=decision, actor=actor)
    if decision == gate.DECISION_PUBLISHED:
        recompute_serving(conn, tenant_id, row.get("source_document_id"), actor=actor)
    return decision


def _assert_duties(conn: Any, tenant_id: str, row: dict[str, Any],
                   chain: Sequence[Stage], steps: Sequence[Stage], actor: str) -> None:
    for step in steps:   # SoD / four-eyes hold at EVERY step a skip-ahead covers
        assert_four_eyes(row, stage=step, actor=actor)
        assert_sod(conn, tenant_id, faq_id=int(row["id"]), chain=chain, stage=step,
                   actor=actor)


# ── transitions ──────────────────────────────────────────────────────────────


def submit(conn: Any, tenant_id: str, faq_id: int, *, actor: str,
           roles: Sequence[str]) -> dict[str, Any] | None:
    """(Re-)enter the chain at stage 1 — for a pre-lifecycle row that fell OUT of it.
    Huỷ / Đã gỡ are final and never re-enter (``FAQ_TERMINAL``)."""
    row = access.load_faq(conn, tenant_id, faq_id)
    if row is None:
        return None
    assert_not_terminal(row)
    chain = chain_for_row(conn, tenant_id, row)
    stage = first_stage(chain)
    status = str(row.get("status") or "")
    if stage is None:
        raise ChainStateError("Tenant này chưa cấu hình chuỗi phê duyệt — không có bước "
                              "nào để gửi tới.", code="NO_CHAIN", status=status)
    if status == faq_store.STATUS_PUBLISHED:
        raise ChainStateError("FAQ đang được duyệt và phục vụ — hãy sửa hoặc gỡ.",
                              code="ALREADY_PUBLISHED", status=status)
    scoped = access.scope_roles_for_row(conn, tenant_id, row, actor=actor, roles=roles)
    if acted_through(chain, stage, scoped) is None:
        raise refusal_error(chain, stage, scoped or roles)
    access.claim(conn, tenant_id, int(faq_id), None)
    faq_store.add_revision(conn, tenant_id, int(faq_id), note="gửi duyệt", edited_by=actor)
    faq_store.update_faq(conn, tenant_id, int(faq_id), status=faq_store.STATUS_CANDIDATE,
                         approval_stage_id=stage.id, reject_reason=None,
                         retract_reason=None, bump_revision=True)
    journal(conn, tenant_id, row, decision=DECISION_SUBMITTED, stage=stage, actor=actor,
             roles=scoped, reason=gate.REASON_MANUAL,
             detail=f"gửi vào bước {stage.stage_key}")
    return faq_store.get_faq(conn, tenant_id, faq_id)


def approve(conn: Any, tenant_id: str, faq_id: int, *, actor: str, roles: Sequence[str],
            note: str = "", row_version: int | None = None, gate_check: GateCheck | None = None,
            override_reason: str = "") -> dict[str, Any] | None:
    """One question (``per_question``), skip-ahead included: the FAQ goes past the
    highest stage the actor holds; past the final stage it is released (Đã duyệt). A
    release that skipped a step or is a proposed cancel (#2769) runs ``gate_check`` (D-14)."""
    row = access.load_faq(conn, tenant_id, faq_id)
    if row is None:
        return None
    assert_not_terminal(row)
    chain = chain_for_row(conn, tenant_id, row)
    stage = _require_pending(chain, row)
    _require_granularity(stage, proposed.approve_granularity(row, stage, GRANULARITY_PER_QUESTION))
    scoped = access.scope_roles_for_row(conn, tenant_id, row, actor=actor, roles=roles)
    locked = access.final_stage_only(row)
    target = acted_through(chain, stage, scoped, final_only=locked)
    if target is None:
        raise refusal_error(chain, stage, scoped or roles, final_only=locked)
    if override_reason and not holds_final(chain, scoped):
        raise ChainRoleError("Chỉ cấp duyệt cuối được vượt cổng bám văn bản.",
                             stage=stage, code=CODE_OVERRIDE_FORBIDDEN)
    _assert_duties(conn, tenant_id, row, chain, passed_stages(chain, stage, target), actor)
    access.claim(conn, tenant_id, int(faq_id), row_version)
    if next_stage(chain, target) is None and (target.id != stage.id or proposed.proposal_of(row)):
        run_gate(conn, tenant_id, row, check=gate_check, may_override=True, actor=actor,
                 roles=scoped, stage=target, override_reason=override_reason)
    _advance(conn, tenant_id, row, chain, stage, target, actor=actor, roles=scoped,
             note=note)
    return faq_store.get_faq(conn, tenant_id, faq_id)


def approve_document(conn: Any, tenant_id: str, document_id: int, *, actor: str,
                     roles: Sequence[str], stage_key: str = "", note: str = "",
                     row_versions: dict[int, int] | None = None) -> dict[str, Any]:
    """One decision for EVERY waiting question of a document (``per_document``), all or
    nothing in the caller's transaction. ``stage_key`` pins the stage; without it, the
    lowest waiting stage the caller may act on (skip-ahead counts)."""
    category_id = category_of_document(conn, document_id)
    chain = resolve_chain(conn, tenant_id, category_id=category_id).require()
    if not chain:
        raise ChainStateError("Tenant này chưa cấu hình chuỗi phê duyệt.", code="NO_CHAIN")
    scoped = access.scope_roles(conn, tenant_id, actor=actor, roles=roles,
                                department=access.owner_department(conn, tenant_id, category_id))
    stage = (stage_by_key(chain, stage_key) if stage_key else
             next((s for s in chain if acted_through(chain, s, scoped) and pending_for_stage(
                 conn, tenant_id, s, document_id=document_id, limit=1)), None))
    if stage is None:
        raise ChainStateError(
            f"Không có bước duyệt {stage_key!r} đang hoạt động." if stage_key else
            "Không có FAQ nào của văn bản này đang chờ bạn duyệt.",
            code="STAGE_NOT_FOUND" if stage_key else "NOTHING_PENDING")
    _require_granularity(stage, GRANULARITY_PER_DOCUMENT)
    target = acted_through(chain, stage, scoped)
    if target is None:
        raise refusal_error(chain, stage, scoped or roles)
    versions = {int(k): int(v) for k, v in (row_versions or {}).items()}
    published: list[int] = []
    advanced: list[int] = []
    following = next_stage(chain, target)
    # Page by page until nothing of this document waits there (T-22: a capped single
    # read would half-release it); every check runs before its page is written and a
    # refusal rolls back the caller's ONE transaction — all-or-nothing.
    while rows := [r for r in pending_for_stage(conn, tenant_id, stage,
                                                document_id=document_id, limit=500)
                   if int(r["id"]) not in (*published, *advanced)   # #2769: a final release
                   and not proposed.held_back(r, following is None)]:  # leaves those waiting
        full = [access.load_faq(conn, tenant_id, int(r["id"])) or r for r in rows]
        unversioned = [int(r["id"]) for r in full if row_versions is not None
                       and int(r["id"]) not in versions]
        if unversioned:  # D-12: every FAQ of the batch is version-checked
            raise ValueError(f"Thiếu row_version cho FAQ {unversioned} — hãy tải lại "
                             "danh sách rồi duyệt.")
        for row in full:
            if access.final_stage_only(row) and target is not chain[-1]:
                raise refusal_error(chain, stage, scoped, final_only=True)
            _assert_duties(conn, tenant_id, row, chain, passed_stages(chain, stage, target),
                           actor)
        for row in full:
            access.claim(conn, tenant_id, int(row["id"]), versions.get(int(row["id"])))
            decision = _advance(conn, tenant_id, row, chain, stage, target, actor=actor,
                                roles=scoped, note=note)
            (published if decision == gate.DECISION_PUBLISHED
             else advanced).append(int(row["id"]))
    if not published and not advanced:   # P3 #2769: all held back ⇒ its own code
        raise proposed.nothing_released(pending_for_stage(conn, tenant_id, stage, document_id=
            document_id, limit=500), following is None, document_id, stage.label)
    logger.info("kb approval: document %s stage=%s published=%s advanced=%s actor=%s",
                document_id, target.stage_key, len(published), len(advanced), actor)
    return {"document_id": int(document_id), "stage": stage.as_dict(),
            "published_faq_ids": published, "advanced_faq_ids": advanced,
            "next_stage": following.as_dict() if following else None}


def reject(conn: Any, tenant_id: str, faq_id: int, *, actor: str, roles: Sequence[str],
           reason_code: str = "", note: str = "", reason: str = "",
           row_version: int | None = None) -> dict[str, Any] | None:
    """The old "từ chối" door, kept as an ALIAS of Huỷ (R-7): a cancel reason code is
    mandatory; ``reason`` (legacy free text) becomes the note."""
    from .faq_delete import cancel_faq

    if not str(reason_code or "").strip():
        raise ValueError("Hãy chọn mã lý do huỷ — huỷ FAQ bắt buộc có mã lý do.")
    return cancel_faq(conn, tenant_id, faq_id, actor=actor, roles=roles,
                      reason_code=reason_code, note=note or reason, row_version=row_version)


def request_changes(conn: Any, tenant_id: str, faq_id: int, *, actor: str, note: str,
                    roles: Sequence[str] = ()) -> dict[str, Any] | None:
    """"Yêu cầu chỉnh sửa". REFUSED while a chain is configured (D-4, BR-04: the upper
    level never sends an FAQ back — it edits, approves or cancels). Without a chain the
    historical behaviour stands: the row leaves T1 as ``changes_requested`` + note."""
    text = _required_text(note, "Hãy ghi rõ cần chỉnh sửa gì — ghi chú là bắt buộc.")
    row = faq_store.get_faq(conn, tenant_id, faq_id)
    if row is None:
        return None
    status = str(row.get("status") or "")
    if chain_for_row(conn, tenant_id, row):
        raise ChainStateError(
            "Chuỗi duyệt không có thao tác trả về — cấp trên sửa trực tiếp, duyệt hoặc huỷ "
            "FAQ.", code=CODE_SEND_BACK_DISABLED, status=status)
    if status not in faq_store.REQUEST_CHANGES_FROM:
        raise ChainStateError(f"FAQ đang ở trạng thái {status!r} — không yêu cầu chỉnh sửa "
                              "được.", code="INVALID_TRANSITION", status=status)
    faq_store.add_revision(conn, tenant_id, int(faq_id), note="yêu cầu chỉnh sửa",
                           edited_by=actor)
    faq_store.update_faq(conn, tenant_id, int(faq_id),
                         status=faq_store.STATUS_CHANGES_REQUESTED,
                         review_note=text[:1000], bump_revision=True)
    journal(conn, tenant_id, row, decision=faq_store.STATUS_CHANGES_REQUESTED,
             stage=None, actor=actor, roles=roles, reason=gate.REASON_MANUAL, detail=text)
    return faq_store.get_faq(conn, tenant_id, faq_id)


__all__ = [
    # ── re-exported from ``approval_chain`` (one import path for callers).
    "ADMIN_ROLE", "CODE_ADMIN_READ_ONLY", "CODE_FINAL_STAGE_ONLY", "CODE_FORBIDDEN_STAGE",
    "CODE_STAGE_AMBIGUOUS", "DECISION_STAGE_APPROVED",
    "DECISION_SUBMITTED", "GRANULARITY_PER_DOCUMENT", "GRANULARITY_PER_QUESTION",
    "SOD_MODES", "SOD_NO_PREV_ACTOR", "SOD_NO_SELF_EDIT", "SOD_OFF", "Ambiguity", "Chain",
    "ChainRoleError", "ChainStateError", "Stage", "acted_through", "acting_role",
    "assert_four_eyes", "assert_sod", "category_of_document", "category_of_row",
    "entry_after_creator", "first_stage", "held_roles", "holds_final", "is_final",
    "load_chain", "may_act", "may_edit", "next_stage", "passed_stages", "previous_stage",
    "refusal_code", "resolve_chain", "sod_blocking_stage", "stage_by_id", "stage_by_key",
    # ── owned here: entry, transitions and the shared write steps.
    "CODE_FAQ_TERMINAL", "CODE_GATE_BLOCKED", "CODE_OVERRIDE_FORBIDDEN",
    "CODE_SEND_BACK_DISABLED", "IN_CHAIN_STATUSES", "GateBlocked", "GateCheck", "approve",
    "approve_document", "assert_may_edit", "assert_not_terminal", "assert_unanswered_exists",
    "chain_for_row", "entry_state", "is_pending", "mark_first_decision", "pending_counts",
    "journal", "pending_for_stage", "pending_stage", "recompute_serving",
    "record_gate_override", "refusal_error", "reject", "request_changes", "resolve_unanswered", "run_gate", "submit",
]
