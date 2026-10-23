"""The FAQ approval chain — ONE engine, the chain itself read from DATA (R-19 R-26b).

Governance component of the harness: the gate between "an FAQ was written" and
"employees are answered with it". Nothing here judges *content* — :mod:`faq_gate`
already proved the answer is verbatim-grounded; this decides **who must say yes, in
what order, before it may serve**.

* **The chain is DATA** — ``kb_approval_stage`` rows (ordered ``ord``, each with a
  ``role``, ``granularity`` ∈ ``per_question|per_document`` and ``can_edit``) are its only
  description. No code may count stages, name one or assume three: moving HR from 3 levels
  to 2 is archiving a row. A row with the same ``stage_key`` + a concrete ``tenant_id``
  OVERRIDES the shared (``NULL``) one, ``archived`` included — that is how one tenant drops
  a stage the others keep. **R-13** adds the second axis, business CATEGORY, and moved the
  resolution itself to :mod:`approval_chain` (which this module re-exports in full, so
  ``faq_approval.load_chain`` / ``.Stage`` are unchanged for every caller). A verdict is
  judged against the chain of the FAQ's OWN category — ``faq_store`` already projects it
  from ``source_document_id → kb_document.category_id``, so there is no new column and no
  new join.
* **The serving boundary stays ONE condition** — no new FAQ *status* was invented:
  ``kb_answer_router._FAQ_SQL`` serves ``f.status = 'published'`` and nothing else, so an
  unapproved FAQ cannot serve BY CONSTRUCTION, not via a second check somebody could
  forget (``kb-quality-wave-2-stage-1-schema.md`` §3).
* **Forward needs the stage's role, backward does not** — ``approve``/``reject`` are a
  stage's verdict and require its ``role`` (``platform.admin`` overrides, journalled as
  such); ``request_changes`` only moves content OUT of service, so it stays open to any
  holder of ``kb.faq.edit``. Never gate the conservative direction harder.
* **No chain ⇒ historical behaviour** — :func:`entry_state` answers
  ``('published', None)`` with no active stage (degrade-to-resolvable, not fail-shut).

Every transition appends to ``kb_gate_log`` with the stage + acting ROLE (R-19: role,
person, time) through :func:`faq_store.log_gate` — the single journal writer. Callers
own the transaction (the API's ``kb_connection`` commits on clean exit).
"""
from __future__ import annotations

import logging
from typing import Any, Sequence

from . import faq_gate as gate, faq_store
from .approval_chain import (
    ADMIN_ROLE, CODE_STAGE_AMBIGUOUS, DECISION_STAGE_APPROVED, DECISION_SUBMITTED,
    GRANULARITY_PER_DOCUMENT, GRANULARITY_PER_QUESTION, SOD_MODES, SOD_NO_PREV_ACTOR,
    SOD_NO_SELF_EDIT, SOD_OFF, Ambiguity, Chain, ChainRoleError, ChainStateError, Stage,
    acting_role, assert_four_eyes, assert_sod, category_of_document, category_of_row,
    first_stage, is_final, load_chain, may_act, may_edit, next_stage, previous_stage,
    resolve_chain, sod_blocking_stage, stage_by_id, stage_by_key,
)

logger = logging.getLogger(__name__)

#: "Inside the chain, waiting for a stage to act". ``changes_requested`` belongs here:
#: the row sits in the PREVIOUS stage's queue with the note, waiting to be fixed.
IN_CHAIN_STATUSES: tuple[str, ...] = (faq_store.STATUS_CANDIDATE, faq_store.STATUS_CHANGES_REQUESTED)


def chain_for_row(conn: Any, tenant_id: str,
                   row: dict[str, Any]) -> tuple[Stage, ...]:
    """The chain that governs THIS FAQ — resolved by the row's own category (R-13).

    ``faq_store`` already projects ``category_id`` through
    ``source_document_id → kb_document`` (no new column, no new join), so a verdict is
    always judged against the chain the content actually belongs to. ``require()``
    because this is a VERDICT path: a step that cannot be resolved must refuse with
    ``STAGE_AMBIGUOUS``, never quietly shorten the chain.
    """
    return resolve_chain(conn, tenant_id,
                         category_id=category_of_row(row)).require()


def entry_state(conn: Any, tenant_id: str, *, category_id: int | None = None,
                document_id: Any = None) -> tuple[str, int | None]:
    """(status, approval_stage_id) every NEW FAQ starts in (R-19 #15): with a chain
    ``('candidate', <first stage>)`` ⇒ unservable; without one ⇒ ``('published', None)``.

    ``category_id`` / ``document_id`` name the chain to enter (R-13); a caller that
    knows the source document should pass it, and a caller that passes neither enters
    the FLOOR chain — its first verdict then re-resolves by the row's real category
    (``pending_stage`` keeps the row inside the chain across that move, which is the
    same degrade-to-resolvable rule an archived stage already uses).
    """
    resolved = (category_id if category_id is not None
                else category_of_document(conn, document_id))
    stage = first_stage(resolve_chain(conn, tenant_id,
                                      category_id=resolved).require())
    return ((faq_store.STATUS_PUBLISHED, None) if stage is None
            else (faq_store.STATUS_CANDIDATE, stage.id))



def is_pending(row: dict[str, Any]) -> bool:
    """Waiting somewhere in the chain (status-only probe) — used where the stage identity
    does not matter: re-running the generator over an unchanged document must not rewrite
    a mid-approval row (it would reset the row to stage 1 on every ingest)."""
    return (str(row.get("status") or "") in IN_CHAIN_STATUSES
            and row.get("approval_stage_id") is not None)


def pending_stage(chain: Sequence[Stage], row: dict[str, Any]) -> Stage | None:
    """The stage this row waits on; ``None`` only when the row is not pending.

    A pending row whose stage was ARCHIVED out of the chain falls back to the FIRST
    active stage: it is still unreleased content, so it must stay inside the chain. The
    alternative — treating it as "outside" — would turn archiving a stage into a publish
    bypass (an edit would release it), and freezing it would need an admin per row."""
    if not is_pending(row):
        return None
    return stage_by_id(chain, row.get("approval_stage_id")) or first_stage(chain)

def assert_may_edit(chain: Sequence[Stage], row: dict[str, Any], roles: Sequence[str]) -> Stage | None:
    # raise unless ``roles`` may edit ``row`` where it sits; returns the pending stage
    stage = pending_stage(chain, row)
    if stage is None or may_edit(stage, roles):
        return stage
    if not stage.can_edit:
        raise ChainRoleError(
            f"Bước duyệt “{stage.label}” không được sửa nội dung FAQ — hãy duyệt, từ "
            "chối, hoặc yêu cầu chỉnh sửa để gửi lại bước trước.",
            stage=stage, code="STAGE_NOT_EDITABLE")
    raise ChainRoleError(
        f"FAQ đang chờ ở bước “{stage.label}” — chỉ vai {stage.role} được sửa ở bước này.",
        stage=stage, code="FORBIDDEN_APPROVAL_STAGE")


def _assert_may_act(stage: Stage, roles: Sequence[str]) -> None:
    if not may_act(stage, roles):
        raise ChainRoleError(
            f"Bước “{stage.label}” do vai {stage.role} quyết định — bạn không có vai này.",
            stage=stage, code="FORBIDDEN_APPROVAL_STAGE")


def _require_pending(chain: Sequence[Stage], row: dict[str, Any]) -> Stage:
    stage = pending_stage(chain, row)
    if stage is None:
        raise ChainStateError(
            "FAQ này không nằm trong chuỗi phê duyệt (đã phát hành, đã gỡ hoặc bị từ "
            "chối) — hãy gửi duyệt lại trước khi quyết định.",
            code="NOT_IN_CHAIN", status=str(row.get("status") or ""))
    return stage


def _required_text(value: Any, message: str) -> str:
    # collapse whitespace; refuse an empty mandatory field (fail-loud)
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
    """Validate the ``kb_unanswered`` row an FAQ is created FROM (R-26b) — at creation, not at publish: a typo'd id must be refused while the author still sees the form."""
    with conn.cursor() as cur:
        cur.execute("SELECT id FROM kb_unanswered WHERE id = %s AND tenant_id = %s",
                    (int(unanswered_id), tenant_id))
        if cur.fetchone() is None:
            raise ValueError(
                f"Không tìm thấy câu chưa trả lời #{unanswered_id} trong tenant này.")
    return int(unanswered_id)


def resolve_unanswered(conn: Any, tenant_id: str, unanswered_id: int) -> bool:
    """Mark the backlog question handled — ONLY when its FAQ goes live (R-26b), idempotently: a question is not answered because somebody drafted a reply."""
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_unanswered SET resolved_at = NOW() "
            "WHERE id = %s AND tenant_id = %s AND resolved_at IS NULL RETURNING id",
            (int(unanswered_id), tenant_id))
        return cur.fetchone() is not None


def pending_counts(conn: Any, tenant_id: str) -> dict[int, int]:  # per-stage badges
    with conn.cursor() as cur:
        cur.execute(
            "SELECT approval_stage_id AS stage_id, count(*) AS total FROM kb_faq "
            "WHERE tenant_id = %s AND approval_stage_id IS NOT NULL "
            "  AND status = ANY(%s::text[]) GROUP BY 1",
            (tenant_id, list(IN_CHAIN_STATUSES)))
        return {int(r["stage_id"]): int(r["total"]) for r in cur.fetchall()}


def pending_for_stage(conn: Any, tenant_id: str, stage: Stage, *, document_id: int | None = None, limit: int = 100) -> list[dict[str, Any]]:
    # rows waiting at ``stage`` — via faq_store.list_faq, never a second query
    # ``stage.ids``: rows still waiting on a superseded row of the SAME step count too
    return faq_store.list_faq(conn, tenant_id, approval_stage_ids=stage.ids, pending=True,
                              document_id=document_id, limit=limit)


# ── transitions ──────────────────────────────────────────────────────────────


def _gate_version() -> str:
    from services.api.config_flags_extra import kb_gate_version

    return kb_gate_version()


def _journal(conn: Any, tenant_id: str, row: dict[str, Any], *, decision: str,
             stage: Stage | None, actor: str, roles: Sequence[str], reason: str, detail: str = "") -> None:
    faq_store.log_gate(
        conn, tenant_id, subject_kind=gate.SUBJECT_FAQ, decision=decision,
        subject_id=int(row["id"]), document_id=row.get("source_document_id"),
        section_path=str(row.get("section_path") or ""), reason_code=reason,
        detail=detail, gate_version=_gate_version(), actor=actor,
        approval_stage_id=stage.id if stage else None,
        actor_role=acting_role(stage, roles) if stage else "")


def _publish(conn: Any, tenant_id: str, row: dict[str, Any], *, actor: str) -> None:
    """Cross the serving boundary: the FINAL stage said yes (R-19). ``needs_review`` is NOT
    cleared — it carries only FACT flags approval does not resolve (tone is observe-only,
    kb-golden-90 R-2). A failed creation-time embedding is retried: live-but-unservable."""
    faq_id = int(row["id"])
    fields: dict[str, Any] = {
        "status": faq_store.STATUS_PUBLISHED, "review_note": None,
        "reject_reason": None, "retract_reason": None, "bump_revision": True,
    }
    # ``published_by`` is PRODUCTION provenance (``gate:<version>`` / ``manual:<user>`` /
    # ``cache-promote``) — WHO released is the journal's job (stage + actor + actor_role),
    # so only an empty value is stamped and the chain never erases where it came from.
    if not str(row.get("published_by") or "").strip():
        fields["published_by"] = f"approval:{actor}"[:120]
    if not row.get("has_embedding"):
        fields["embedding"] = faq_store.embed_question(str(row.get("question") or ""))
    faq_store.update_faq(conn, tenant_id, faq_id, **fields)
    backlog_id = row.get("source_unanswered_id")
    if backlog_id and resolve_unanswered(conn, tenant_id, int(backlog_id)):
        logger.info("kb approval: backlog question %s resolved by faq %s",
                    backlog_id, faq_id)


def _advance(conn: Any, tenant_id: str, row: dict[str, Any], chain: Sequence[Stage],
             stage: Stage, *, actor: str, roles: Sequence[str], note: str) -> str:
    # pass one row through ``stage``; returns the journalled decision
    faq_id = int(row["id"])
    following = next_stage(chain, stage)
    faq_store.add_revision(conn, tenant_id, faq_id,
                           note=f"duyệt bước {stage.stage_key}", edited_by=actor)
    if following is None:
        _publish(conn, tenant_id, row, actor=actor)
        decision = gate.DECISION_PUBLISHED
    else:
        faq_store.update_faq(conn, tenant_id, faq_id, status=faq_store.STATUS_CANDIDATE,
                             approval_stage_id=following.id, review_note=None,
                             bump_revision=True)
        decision = DECISION_STAGE_APPROVED
    _journal(conn, tenant_id, row, decision=decision, stage=stage, actor=actor,
             roles=roles, reason=gate.REASON_OK, detail=(note or stage.label)[:500])
    return decision


def submit(conn: Any, tenant_id: str, faq_id: int, *, actor: str,
           roles: Sequence[str]) -> dict[str, Any] | None:
    """(Re-)enter the chain at stage 1 — the "gửi duyệt" door, for a row that fell OUT of it (rejected, or never in it); a row created today enters via :func:`entry_state`."""
    row = faq_store.get_faq(conn, tenant_id, faq_id)
    if row is None:
        return None
    stage = first_stage(chain_for_row(conn, tenant_id, row))
    status = str(row.get("status") or "")
    if stage is None:
        raise ChainStateError("Tenant này chưa cấu hình chuỗi phê duyệt — không có bước "
                              "nào để gửi tới.", code="NO_CHAIN", status=status)
    if status == faq_store.STATUS_PUBLISHED:
        raise ChainStateError("FAQ đang phát hành — hãy gỡ (retract) hoặc yêu cầu chỉnh "
                              "sửa trước khi gửi duyệt lại.", code="ALREADY_PUBLISHED",
                              status=status)
    _assert_may_act(stage, roles)
    faq_store.add_revision(conn, tenant_id, int(faq_id), note="gửi duyệt", edited_by=actor)
    faq_store.update_faq(conn, tenant_id, int(faq_id), status=faq_store.STATUS_CANDIDATE,
                         approval_stage_id=stage.id, reject_reason=None,
                         retract_reason=None, bump_revision=True)
    _journal(conn, tenant_id, row, decision=DECISION_SUBMITTED, stage=stage, actor=actor,
             roles=roles, reason=gate.REASON_MANUAL,
             detail=f"gửi vào bước {stage.stage_key}")
    return faq_store.get_faq(conn, tenant_id, faq_id)


def approve(conn: Any, tenant_id: str, faq_id: int, *, actor: str, roles: Sequence[str],
            note: str = "") -> dict[str, Any] | None:
    """One question, one stage (``per_question``). The last stage's yes IS the publish, so a row reaches T1 through no other door."""
    row = faq_store.get_faq(conn, tenant_id, faq_id)
    if row is None:
        return None
    chain = chain_for_row(conn, tenant_id, row)
    stage = _require_pending(chain, row)
    _require_granularity(stage, GRANULARITY_PER_QUESTION)
    _assert_may_act(stage, roles)
    assert_four_eyes(row, stage=stage, actor=actor)
    assert_sod(conn, tenant_id, faq_id=int(faq_id), chain=chain, stage=stage,
               actor=actor)
    _advance(conn, tenant_id, row, chain, stage, actor=actor, roles=roles, note=note)
    return faq_store.get_faq(conn, tenant_id, faq_id)


def approve_document(conn: Any, tenant_id: str, document_id: int, *, actor: str,
                     roles: Sequence[str], stage_key: str = "", note: str = "") -> dict[str, Any]:
    """One decision for EVERY waiting question of a document (``per_document``) — the
    director's release: a policy's whole FAQ set goes live together in one transaction, so
    a half-released document cannot exist. ``stage_key`` pins the stage (what the screen
    sends); without it, the lowest-``ord`` waiting stage the caller may act on."""
    chain = resolve_chain(conn, tenant_id, category_id=category_of_document(
        conn, document_id)).require()
    if not chain:
        raise ChainStateError("Tenant này chưa cấu hình chuỗi phê duyệt.", code="NO_CHAIN")
    stage = (stage_by_key(chain, stage_key) if stage_key else
             next((s for s in chain if may_act(s, roles) and pending_for_stage(
                 conn, tenant_id, s, document_id=document_id, limit=1)), None))
    if stage is None:
        raise ChainStateError(
            f"Không có bước duyệt {stage_key!r} đang hoạt động." if stage_key else
            "Không có FAQ nào của văn bản này đang chờ bạn duyệt.",
            code="STAGE_NOT_FOUND" if stage_key else "NOTHING_PENDING")
    _require_granularity(stage, GRANULARITY_PER_DOCUMENT)
    _assert_may_act(stage, roles)
    published: list[int] = []
    advanced: list[int] = []
    # The read is capped (``list_faq`` ≤ 500), so the release drains the stage page by
    # page until nothing of this document waits there — a capped single read would
    # leave the rest behind: a half-released document (T-22). Every moved row leaves
    # the stage, so each page is new; SoD is checked per page BEFORE that page is
    # written, and a refusal raises inside the caller's ONE transaction, which rolls
    # back the pages already moved — the release stays all-or-nothing.
    while rows := [r for r in pending_for_stage(conn, tenant_id, stage,
                                                document_id=document_id, limit=500)
                   if int(r["id"]) not in published and int(r["id"]) not in advanced]:
        for row in rows:
            assert_four_eyes(row, stage=stage, actor=actor)
            assert_sod(conn, tenant_id, faq_id=int(row["id"]), chain=chain, stage=stage,
                       actor=actor)
        for row in rows:
            decision = _advance(conn, tenant_id, row, chain, stage, actor=actor,
                                roles=roles, note=note)
            (published if decision == gate.DECISION_PUBLISHED
             else advanced).append(int(row["id"]))
    if not published and not advanced:
        raise ChainStateError(f"Không có FAQ nào của văn bản #{document_id} đang chờ ở "
                              f"bước “{stage.label}”.", code="NOTHING_PENDING")
    following = next_stage(chain, stage)
    logger.info("kb approval: document %s stage=%s published=%s advanced=%s actor=%s", document_id, stage.stage_key, len(published), len(advanced), actor)
    return {"document_id": int(document_id), "stage": stage.as_dict(),
            "published_faq_ids": published, "advanced_faq_ids": advanced,
            "next_stage": following.as_dict() if following else None}


def reject(conn: Any, tenant_id: str, faq_id: int, *, actor: str, roles: Sequence[str],
           reason: str) -> dict[str, Any] | None:
    """This stage refuses the FAQ outright. The reason is MANDATORY ("từ chối" with none
    is indistinguishable from a lost row); the embedding is dropped, as the automatic gate
    does, so it cannot serve even if its status were flipped."""
    text = _required_text(reason, "Hãy ghi rõ lý do từ chối — lý do là bắt buộc.")
    row = faq_store.get_faq(conn, tenant_id, faq_id)
    if row is None:
        return None
    chain = chain_for_row(conn, tenant_id, row)
    stage = _require_pending(chain, row)
    _assert_may_act(stage, roles)
    faq_store.add_revision(conn, tenant_id, int(faq_id),
                           note=f"từ chối ở bước {stage.stage_key}", edited_by=actor)
    faq_store.update_faq(conn, tenant_id, int(faq_id), status="rejected",
                         reject_reason=text[:500], embedding=None, bump_revision=True)
    _journal(conn, tenant_id, row, decision=gate.DECISION_REJECTED, stage=stage,
             actor=actor, roles=roles, reason=gate.REASON_MANUAL, detail=text)
    return faq_store.get_faq(conn, tenant_id, faq_id)


def request_changes(conn: Any, tenant_id: str, faq_id: int, *, actor: str, note: str,
                    roles: Sequence[str] = ()) -> dict[str, Any] | None:
    """Send the FAQ back ONE stage with a mandatory note (R-6 + R-19). Caller commits.
    The single implementation of "Yêu cầu chỉnh sửa" (``POST /kb/faq/{id}/request-changes``
    delegates here): in the chain ⇒ ``changes_requested`` in the PREVIOUS stage's queue (at
    the first stage it stays); published / no chain ⇒ it leaves T1 by status alone and keeps
    its stage, so the releasing stage re-approves the fix."""
    text = _required_text(note, "Hãy ghi rõ cần chỉnh sửa gì — ghi chú là bắt buộc.")
    row = faq_store.get_faq(conn, tenant_id, faq_id)
    if row is None:
        return None
    status = str(row.get("status") or "")
    if status not in faq_store.REQUEST_CHANGES_FROM:
        raise ChainStateError(f"FAQ đang ở trạng thái {status!r} — không yêu cầu chỉnh sửa "
                              "được. Hãy khôi phục (restore) trước nếu muốn đưa FAQ trở "
                              "lại.", code="INVALID_TRANSITION", status=status)
    chain = chain_for_row(conn, tenant_id, row)
    stage = pending_stage(chain, row)
    target = (previous_stage(chain, stage) or stage) if stage else None
    fields: dict[str, Any] = {"status": faq_store.STATUS_CHANGES_REQUESTED,
                              "review_note": text[:1000], "bump_revision": True}
    if target is not None:
        fields["approval_stage_id"] = target.id
    faq_store.add_revision(conn, tenant_id, int(faq_id), note="yêu cầu chỉnh sửa",
                           edited_by=actor)
    faq_store.update_faq(conn, tenant_id, int(faq_id), **fields)
    _journal(conn, tenant_id, row, decision=faq_store.STATUS_CHANGES_REQUESTED,
             stage=target, actor=actor, roles=roles, reason=gate.REASON_MANUAL,
             detail=text)
    return faq_store.get_faq(conn, tenant_id, faq_id)


__all__ = [
    # ── re-exported from ``approval_chain`` (the resolver + SoD + the vocabulary).
    # Listed so ``faq_approval.<name>`` stays the ONE import path callers already use:
    # R-13 split the module along "resolve / configure" vs "decide", not the API.
    "ADMIN_ROLE", "CODE_STAGE_AMBIGUOUS", "DECISION_STAGE_APPROVED",
    "DECISION_SUBMITTED", "GRANULARITY_PER_DOCUMENT", "GRANULARITY_PER_QUESTION",
    "SOD_MODES", "SOD_NO_PREV_ACTOR", "SOD_NO_SELF_EDIT", "SOD_OFF", "Ambiguity", "Chain",
    "ChainRoleError", "ChainStateError", "Stage", "acting_role", "assert_four_eyes",
    "assert_sod",
    "category_of_document", "category_of_row", "first_stage", "is_final", "load_chain",
    "may_act", "may_edit", "next_stage", "previous_stage", "resolve_chain",
    "sod_blocking_stage", "stage_by_id", "stage_by_key",
    # ── owned here: entry + transitions.
    "IN_CHAIN_STATUSES", "approve", "approve_document", "assert_may_edit", "chain_for_row",
    "assert_unanswered_exists", "entry_state", "is_pending", "pending_counts",
    "pending_for_stage", "pending_stage", "reject", "request_changes",
    "resolve_unanswered", "submit",
]
