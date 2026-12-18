"""``/work-intake/{intake_id}/teach-brief`` + ``/teach-link`` — the bridge to "Dạy việc"
(spec work-intake T-21, P4, §Design "Cầu nối sang Dạy việc"; contract operations
``get_work_intake_teach_brief`` · ``link_work_intake_teach_session``).

The Portal drives the four steps under the person's own identity: (1) the brief here
(``bridge.render_brief``, deterministic), (2) ``POST /teach/from-requirement``, (3)
``POST /uploads`` per sample, (4) the link here. The BE never calls teach itself.

Callers (both routes, :func:`_bridge_ticket`): the ONE read rule first (``store._load``:
outside it ⇒ 404, no existence oracle), then the bridge rule — a ``work_intake.manage``
holder, or the ticket's teacher / submitter (the read rule already pins them to the
ticket's tenant); any other reader (PIC, ``view_all`` alone) ⇒ 403. Teach creates the
session in the CALLER's tenant (``routes_teams.py`` owner = caller), so a caller of
another tenant than the ticket's ⇒ ``409 WORK_INTAKE_TENANT_MISMATCH`` (OQ-9). Only an
``approved`` ticket with lane ``teach`` bridges (else 409).

The link (lineage): the session must exist IN THE CALLER'S TENANT and be OWNED by the
caller (``teams_session_store.get_scoped`` + ``owner``), else 404 — the same answer as a
missing session. The move ``approved → in_build`` goes through the one transition table
(``store._move``) with a ``teach_linked`` timeline event, under the row lock. Idempotent
only on an ``in_build`` row with the same session (unchanged: no new revision, no event);
another session on ``in_build`` ⇒ 409; an ``approved`` row (e.g. moved back from
``in_build``) links again with any session through this same door (D40). Audited
``work_intake.teach_linked``.
"""
from __future__ import annotations

from typing import Any, Mapping

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict

import services.runtime.work_intake as wi
from services.runtime.work_intake import bridge as wi_bridge
from services.runtime.work_intake import store as wi_store
from services.runtime.work_intake import story as wi_story
from services.runtime.work_intake.listing import as_json, serialize

from .config_run_limits import work_intake_teach_bridge_enabled
from .errors import permission_denied
from .routes_work_intake import _errors, _feature_gate, _get_store, require_reader

router = APIRouter(prefix="/work-intake", tags=["work-intake"],
                   dependencies=[Depends(_feature_gate)])

#: The only ticket a bridge starts from.
BRIDGE_STATUS, BRIDGE_LANE = "approved", "teach"


class WorkIntakeTeachLinkBody(BaseModel):
    """Contract ``WorkIntakeTeachLinkPost``."""

    model_config = ConfigDict(extra="forbid")

    session_id: str


def _bridge_caller(row: Mapping[str, Any], viewer: wi_store.Viewer) -> None:
    """Manage, or the ticket's teacher / submitter; then the caller's tenant must be the
    ticket's (teach creates the session there)."""
    mine = viewer.sub in (row.get("teacher_sub"), row["submitter_sub"]) \
        and viewer.tenant_id == row["tenant_id"]
    if not (viewer.manage or mine):
        raise permission_denied("work_intake.manage")
    if viewer.tenant_id != row["tenant_id"]:
        raise wi.WorkIntakeTenantMismatch(
            "phiên Dạy việc được tạo trong tenant của người bấm, khác tenant của phiếu — "
            "hãy giao cho người dạy thuộc tenant của phiếu")


def _need_bridgeable(row: Mapping[str, Any]) -> None:
    if (row["status"], row.get("lane")) != (BRIDGE_STATUS, BRIDGE_LANE):
        raise wi.WorkIntakeConflict(
            f"chỉ phiếu {BRIDGE_STATUS} với lane {BRIDGE_LANE} mới bắt đầu dạy việc "
            f"(phiếu đang {row['status']}, lane {row.get('lane')})")


def _bridge_ticket(store, intake_id: str, viewer: wi_store.Viewer) -> dict:
    row = wi_store._load(store, intake_id, viewer)
    if not work_intake_teach_bridge_enabled():  # D43: after the read rule, before the bridge rule
        raise wi.WorkIntakeConflict("Dạy việc từ phiếu đang tạm đóng.")
    _bridge_caller(row, viewer)
    return row


@router.get("/{intake_id}/teach-brief")
def get_work_intake_teach_brief(intake_id: str,
                                viewer: wi_store.Viewer = Depends(require_reader)) -> dict:
    """``TeachBrief`` ``{name, description, samples}`` of an approved teach-lane ticket."""
    store = _get_store()
    with _errors():
        row = _bridge_ticket(store, intake_id, viewer)
        _need_bridgeable(row)
        with store._conn() as c:
            files = wi_store._files(store, c, intake_id)
        return wi_bridge.render_brief(
            code=row.get("code"), title=row["title"], mode=row["workplace_mode"],
            story=as_json(row["story"], {}), askback=wi_store._askback(row),
            six_ro_form=wi_store._form(row, files), files=files,
            workplace_chain_name=row.get("workplace_chain_name"),
            hub=wi_story.chain_of(row) != row["tenant_id"])


def _owned_session(session_id: str, viewer: wi_store.Viewer) -> None:
    """The session exists in the caller's tenant AND the caller owns it, else 404."""
    from .teams_session_store import get_teams_session_store

    session = get_teams_session_store().get_scoped(session_id, viewer.tenant_id or "")
    if not session or session.get("owner") != viewer.sub:
        raise wi.WorkIntakeNotFound(f"Không tìm thấy phiên Dạy việc {session_id}")


@router.post("/{intake_id}/teach-link")
def link_work_intake_teach_session(intake_id: str, body: WorkIntakeTeachLinkBody,
                                   viewer: wi_store.Viewer = Depends(require_reader)) -> dict:
    """Record the teach session started from the ticket → ``WorkIntake`` (``in_build``)."""
    store = _get_store()
    session_id = body.session_id.strip()
    with _errors():
        if not session_id:
            raise wi.WorkIntakeValidationError("session_id không được để trống")
        _bridge_ticket(store, intake_id, viewer)
        _owned_session(session_id, viewer)
        with store._conn() as c:
            row = wi_store._load(store, intake_id, viewer, c=c, for_update=True)
            _bridge_caller(row, viewer)
            if (row["status"], row.get("teach_session_id")) == ("in_build", session_id):
                return serialize(row)  # the same session again: unchanged
            _need_bridgeable(row)  # D40: an `approved` row (re)links with any session
            now = store._now()
            kind = "submitter" if viewer.sub == row["submitter_sub"] and not viewer.manage \
                else "team"
            wi_store._move(store, c, row, "in_build", actor_sub=viewer.sub, actor_kind=kind,
                           now=now)
            wi_store._event(store, c, row, actor_sub=viewer.sub, actor_kind=kind,
                            kind="teach_linked", now=now + wi_store._TICK,
                            payload={"session_id": session_id})
            row = wi_store._update(store, c, row, now, status="in_build",
                                   teach_session_id=session_id)
    store.audit(event_type="work_intake.teach_linked", actor=viewer.sub,
                tenant_id=row["tenant_id"],
                payload={"intake_id": intake_id, "session_id": session_id})
    return serialize(row)


__all__ = ["BRIDGE_LANE", "BRIDGE_STATUS", "WorkIntakeTeachLinkBody",
           "get_work_intake_teach_brief", "link_work_intake_teach_session", "router"]
