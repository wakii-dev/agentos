"""Read a page for each row of an attached sheet (spec cowork-sheet-row-enrich O1:
R-1, R-2, R-6, R-8, R-9; contracts H3–H7, H9, H10) — the server half the chat turn calls.

Harness mapping (rules §0): **Context** (the plan is grounded on the file's own profile and
a page-reader profile — :mod:`.page_read_plan_sheet`) · **Orchestration** (the workflow is
built by the GENERIC Process-IR compiler, ``process_ir.compose.compose_from_ir`` →
``op_to_skill`` / ``_device_map.build_map_group`` → ``spec_workflow``; no per-case
composer) · **Tool** (the reader recording is platform-made, :mod:`.page_read_plan_recording`)
· **Governance** (nothing runs before the person granted reads on the reader's origin,
``devices.site_grants``; activation goes through the ONE activation door, which binds the
owning digital worker after every gate, ``routes_teach.activate_taught_workflow``
— the owner is the person's own personal worker, created for them on first use,
:mod:`.page_read_plan_owner`; the run through ``POST /runs``'s own
implementation, ``routes_runs.start_run``). No model is called anywhere here.

API (consumed by the chat turn):

* :func:`propose` → :class:`PageReadProposal` | ``None`` (not applicable: no link column,
  no reader for its majority host, none of the reader's fields is a column of the sheet).
  The proposal is DURABLE in a teach session (``team_sessions``, the canonical draft —
  created with the person as owner, the composed team persisted through
  ``compose.persist`` → ``mutate_draft``, the reader recording bound to the device step
  by ``teach_step_recordings``); the session blob key :data:`PROPOSAL_KEY` holds the
  proposal. ``proposal_id = "prp_" + <12 hex of the session id> + <4 hex of plan_hash>``,
  so :func:`start` finds its session without a second index. Idempotent per
  (person, attachment, plan_hash): the same file + sentence returns the stored proposal.
* :func:`start` (async) → ``{run_id, workflow_id}``: :class:`PermissionRequired` while the
  read grant is missing; else activates the personal workflow (manual, visibility
  ``personal``, owned by the caller's personal worker) once and starts ONE run with the attachment as the upload input.
  Idempotent per proposal: a second call returns the same run.
* :func:`retry` (async, :mod:`.page_read_plan_retry`) → ``{run_id, workflow_id}``: a new
  run of the same workflow over ONLY the failed rows of an earlier run, on that run's
  result copy ("Thử lại các dòng lỗi", R-9).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from dataclasses import asdict, dataclass
from pathlib import PurePath
from typing import Any, Mapping

from . import page_read_plan_cards as cards
from .page_read_plan_sheet import COPY_OUTPUT, PAGES_SOURCE, SHEET_SOURCE, match_sheet, plan_ir

logger = logging.getLogger("agentos.runtime.ai.page_read_plan")

#: Teach-session blob key of the proposal.
PROPOSAL_KEY = "page_read_plan"
#: Rows of the file the compose dry run sees (the upload source's sample frame).
SAMPLE_ROWS = 50
#: How far back an idempotent re-propose looks among the person's drafts.
_RECENT_DRAFTS = 50


class PermissionRequired(PermissionError):
    """The person has not granted page reads on ``origin`` yet (H9, Q1)."""

    def __init__(self, origin: str) -> None:
        self.origin = origin
        super().__init__(f"read grant required for {origin}")


class ProposalNotFound(LookupError):
    """No proposal of this id for this person in this tenant (no oracle on the reason)."""


@dataclass(frozen=True)
class PageReadProposal:
    proposal_id: str
    profile_id: str
    origin: str
    link_column: str
    sheet: str | None
    targets: tuple[dict[str, str], ...]
    stamp_header: str | None
    note_header: str
    row_count: int
    sheet_preview: dict[str, Any]
    work_plan: dict[str, Any]
    plan_hash: str
    teach_session_id: str
    attachment_id: str

    def as_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out["targets"] = [dict(t) for t in self.targets]
        return out

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "PageReadProposal":
        names = cls.__dataclass_fields__
        return cls(**{**{k: raw[k] for k in names if k in raw},
                      "targets": tuple(dict(t) for t in raw.get("targets") or [])})


# ── helpers ──────────────────────────────────────────────────────────────────────

def _app_store() -> Any:
    from services.api.app import get_store

    return get_store()


def _sessions() -> Any:
    from services.api.teams_session_store import get_teams_session_store

    return get_teams_session_store()


def _read_attachment(store: Any, attachment: Mapping[str, Any], tenant_id: str) -> bytes:
    """The attached file's bytes — a key inside the caller's tenant only, bounded."""
    from services.infra.object_key_scope import require_tenant_scoped_key

    from ..report_delivery.template_writer import TEMPLATE_MAX_BYTES
    from ..specs.artifact_data import resolve_artifact_bytes

    key = require_tenant_scoped_key(str(attachment.get("object_key") or ""), tenant_id)
    body, _type = resolve_artifact_bytes(store, key, max_bytes=TEMPLATE_MAX_BYTES)
    return body


def _sample_rows(data: bytes, filename: str, profile: Mapping[str, Any]) -> list[list[Any]]:
    """The first rows of the profiled sheet in its column order (``csv_io``, §6.4)."""
    import io

    from ..csv_io import read_csv_robust, read_excel_robust

    if PurePath(filename).suffix.lower() in (".csv", ".tsv"):
        frame = read_csv_robust(io.BytesIO(data), dtype=str)
    else:
        frame = read_excel_robust(data, dtype=str, max_rows=SAMPLE_ROWS,
                                  sheet_name=profile.get("sheet") or 0)
    names = [str(c["name"]) for c in profile.get("columns") or []]
    by_name = {str(c).strip(): c for c in frame.columns}

    def cell(value: Any) -> Any:
        return None if isinstance(value, float) and value != value else value  # NaN → None

    return [[cell(row.get(by_name[n])) if n in by_name else None for n in names]
            for _i, row in frame.head(SAMPLE_ROWS).iterrows()]


def _plan_hash(ir: Mapping[str, Any], attachment: Mapping[str, Any]) -> str:
    """Stable digest of the canonical plan: the IR + the exact file it reads."""
    blob = {"ir": ir, "file": {"object_key": attachment.get("object_key"),
                               "sha256": attachment.get("sha256")}}
    text = json.dumps(blob, sort_keys=True, ensure_ascii=False, separators=(",", ":"),
                      default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _granted(store: Any, conn: Any, *, tenant_id: str, user_sub: str, origin: str) -> bool:
    """The ONE "may the person's machines read ``origin``" predicate the chat turn uses
    (tenant catalog ∪ live read grants — what the signed pack carries), so the plan's
    badge, ``start`` and the ``permission_request`` card cannot disagree (review pass 1)."""
    from ..intent.sheet_page_read import needs_read_grant

    del store  # the predicate reads through the caller's connection
    return not needs_read_grant(conn, tenant_id=tenant_id, user_sub=user_sub, origin=origin)


def _folder_missing(store: Any, *, tenant_id: str, user_sub: str) -> str | None:
    """Why none of the person's machines can save a captured page, else ``None``.

    ``capture_page`` lands like a download (H1): the job needs a ``read_write`` folder
    grant on a machine that may write files — decided by the SAME
    ``replay_payload.download_target`` the run's dispatch calls, so readiness and the run
    cannot disagree. Readiness only: the refusal code (``MACHINE_STATE_REASONS``) is
    returned; a recording-side refusal is not this check's to report."""
    from ..devices.replay_payload import (
        MACHINE_STATE_REASONS, ReplayPayloadError, download_target,
    )

    try:
        with store._conn() as c:  # noqa: SLF001 — runtime store boundary
            download_target(store, c, tenant_id=tenant_id, user_sub=user_sub,
                            device_id=None, job_kind="replay_web")
    except ReplayPayloadError as exc:
        if exc.reason in MACHINE_STATE_REASONS:
            return exc.reason
        raise
    return None


def _workflow_name(filename: str) -> str:
    return f"Cập nhật chỉ số – {PurePath(filename).stem}"[:120]


def _node_of(composed: Any, element: str) -> str:
    return next(str(n["id"]) for n in composed.current_graph["nodes"]
                if (n.get("data") or {}).get("ir_element") == element
                and n.get("type") not in ("map", "pending") and not
                (n.get("data") or {}).get("map_fan_in"))


def _stored(tenant_id: str, user_sub: str, attachment_id: str, plan_hash: str
            ) -> dict[str, Any] | None:
    rows, _total = _sessions().list_by_owner(tenant_id, user_sub, limit=_RECENT_DRAFTS)
    for blob in rows:
        held = blob.get(PROPOSAL_KEY)
        if isinstance(held, dict) and held.get("attachment_id") == attachment_id \
                and held.get("plan_hash") == plan_hash:
            return held
    return None


# ── propose ──────────────────────────────────────────────────────────────────────

def propose(conn: Any, *, tenant_id: str, user_sub: str, attachment: dict,
            text: str | None) -> PageReadProposal | None:
    """Plan "open each row's link, read the fields, write them into a copy" for an
    attached sheet — or ``None`` when that is not what the file supports. ``conn`` is
    the chat surface's ``dict_row`` connection (grant read). An unreadable / refused
    workbook raises ``sheet_profile.WorkbookUnsupportedError`` (``ValueError``)."""
    from .. import page_readers, sheet_profile
    from ..devices import step_recordings
    from .trial_runner import trial_clock
    from . import page_read_plan_recording as recording
    from .process_ir.compile_input import run_input_of
    from .process_ir.compose import compose_from_ir, persist, run_now

    store = _app_store()
    filename = PurePath(str(attachment.get("filename") or "")).name
    data = _read_attachment(store, attachment, tenant_id)
    profile = sheet_profile.profile_sheet(data, filename)
    found = match_sheet(profile, reader_for=page_readers.match_profile,
                        load_reader=page_readers.load_profile)
    if found is None:
        return None
    match, reader = found
    columns = [str(c["name"]) for c in profile.get("columns") or []]
    ir = plan_ir(match, filename=filename, sheet=profile.get("sheet"), columns=columns,
                 text=text)
    plan_hash = _plan_hash(ir, attachment)
    attachment_id = str(attachment["attachment_id"])
    granted = _granted(store, conn, tenant_id=tenant_id, user_sub=user_sub, origin=match.origin)
    folder = _folder_missing(store, tenant_id=tenant_id, user_sub=user_sub)
    held = _stored(tenant_id, user_sub, attachment_id, plan_hash)
    if held is not None:
        proposal = PageReadProposal.from_dict(held)
        return _with_readiness(proposal, granted, folder, profile, attachment, match)

    rows = _sample_rows(data, filename, profile)
    sample = {"file": filename, "columns": columns, "rows": rows, "total_rows": len(rows),
              "truncated": int(profile.get("row_count") or 0) > len(rows)}
    name = _workflow_name(filename)
    clock = trial_clock(run_now())
    turns = [(text or "").strip() or filename]
    composed = compose_from_ir(ir, turns=turns, samples=[sample], run_clock=clock, name=name)
    device_step = _node_of(composed, PAGES_SOURCE)
    run_input = run_input_of(_node_of(composed, SHEET_SOURCE), composed.skill_specs)
    sessions = _sessions()
    sid = sessions.create_session(tenant_id, owner=user_sub, name=name)
    with store._conn() as c:  # noqa: SLF001 — the recording + its step binding, one tx
        recording_id = recording.provision(store, c, tenant_id=tenant_id, user_sub=user_sub,
                                           profile=reader, origin=match.origin)
        step_recordings.bind(store, c, tenant_id=tenant_id, teach_session_id=sid,
                             step_key=device_step, recording_id=recording_id,
                             actor=user_sub, recorded_here=False)
    state = {"ir": ir, "patches": [], "turns": turns, "dry_run_clock": clock,
             "derived_questions": composed.derived_questions, "issues": [],
             "split": {}, "security_events": [], "origin": "page_read_plan"}
    persist(sessions.get(sid), composed, state, tenant_id=tenant_id)
    proposal_id = f"prp_{sid.removeprefix('ts_')[:12]}{plan_hash[:4]}"
    preview = cards.sheet_preview(attachment=attachment, profile=profile,
                                  link_column=match.link_column, sample_rows=rows)
    plan = cards.work_plan(plan_id=proposal_id, plan_hash=plan_hash, attachment=attachment,
                           profile=profile, match=match, device_step=device_step,
                           granted=granted, folder_missing=folder)
    proposal = PageReadProposal(
        proposal_id=proposal_id, profile_id=match.profile_id, origin=match.origin,
        link_column=match.link_column, sheet=profile.get("sheet"), targets=match.targets,
        stamp_header=match.stamp_header, note_header=match.note_header,
        row_count=int(profile.get("row_count") or 0), sheet_preview=preview,
        work_plan=plan, plan_hash=plan_hash, teach_session_id=sid,
        attachment_id=attachment_id)
    sessions.update(sid, **{PROPOSAL_KEY: {
        **proposal.as_dict(), "object_key": str(attachment["object_key"]),
        "run_input": run_input, "device_step": device_step, "recording_id": recording_id,
        "workflow_name": name, "output": COPY_OUTPUT}})
    logger.info("page-read plan %s proposed (session=%s profile=%s rows=%s)", proposal_id,
                sid, match.profile_id, proposal.row_count)
    return proposal


def _with_readiness(proposal: PageReadProposal, granted: bool, folder: str | None,
                    profile: Mapping[str, Any], attachment: Mapping[str, Any], match: Any
                    ) -> PageReadProposal:
    """A stored proposal with its ``work_plan`` re-derived for TODAY's grant state."""
    plan = cards.work_plan(
        plan_id=proposal.proposal_id, plan_hash=proposal.plan_hash, attachment=attachment,
        profile=profile, match=match, device_step=str(proposal.work_plan["steps"][1]
                                                      ["step_key"]), granted=granted,
        folder_missing=folder)
    return PageReadProposal(**{**asdict(proposal), "targets": proposal.targets,
                               "work_plan": plan})


# ── start ────────────────────────────────────────────────────────────────────────

def _held(tenant_id: str, user_sub: str, proposal_id: str) -> tuple[str, dict[str, Any]]:
    """``(teach session id, stored proposal)`` of the caller's own proposal, else
    :class:`ProposalNotFound` — someone else's / malformed / unknown look the same."""
    import re

    if not re.fullmatch(r"prp_[0-9a-f]{16}", str(proposal_id or "")):
        raise ProposalNotFound(proposal_id)
    sid = f"ts_{proposal_id[4:16]}"
    sess = _sessions().get_scoped(sid, tenant_id)
    held = (sess or {}).get(PROPOSAL_KEY)
    if not sess or sess.get("owner") != user_sub or not isinstance(held, dict) \
            or held.get("proposal_id") != proposal_id:
        raise ProposalNotFound(proposal_id)
    return sid, held


async def start(conn: Any, *, principal: Any, tenant_id: str, proposal_id: str
                ) -> dict[str, str]:
    """Activate the proposal's personal workflow (once) and start ONE run of it with the
    attached file as its upload input. Raises :class:`PermissionRequired` (no read grant
    on the reader's origin), :class:`ProposalNotFound`, or the canonical problem+json the
    activate / run-start doors raise (a gate that refuses)."""
    from services.api._workflow_owner import assign_workflow_owner
    from services.api.routes_runs import RunRequest, start_run
    from services.api.routes_teach import TeachActivateBody, activate_taught_workflow

    from .page_read_plan_owner import personal_owner

    user_sub = str(getattr(principal, "username", "") or "")
    sid, held = _held(tenant_id, user_sub, proposal_id)
    store = _app_store()
    if not _granted(store, conn, tenant_id=tenant_id, user_sub=user_sub,
                    origin=str(held["origin"])):
        raise PermissionRequired(str(held["origin"]))
    if isinstance(held.get("run"), dict):
        return dict(held["run"])
    sessions = _sessions()
    # The ONE activation door (routes_teach: owner checked BEFORE, bound AFTER, back to
    # draft if the bind fails) with the owner chosen for the person — never ownerless.
    worker_id = await asyncio.to_thread(personal_owner, principal)
    activation = (sessions.get(sid) or {}).get("activation") or {}
    workflow_id = str(activation.get("workflow_id") or "")
    if workflow_id:  # activated earlier, run not started: (re)bind, as the v2 facade does
        await asyncio.to_thread(assign_workflow_owner, workflow_id, worker_id, principal,
                                tenant_id)
    else:
        result = await activate_taught_workflow(sid, TeachActivateBody(
            schedule_mode="manual", workflow_name=str(held["workflow_name"]),
            worker_id=worker_id), principal)
        workflow_id = str(result["data"]["workflow_id"])
    started = await start_run(RunRequest(
        workflow_id=workflow_id, inputs={str(held["run_input"]): str(held["object_key"])}),
        principal, None)
    run = {"run_id": str(started["run_id"]), "workflow_id": workflow_id}
    sessions.update(sid, **{PROPOSAL_KEY: {**held, "run": run}})
    logger.info("page-read plan %s started run %s (workflow %s)", proposal_id,
                run["run_id"], workflow_id)
    return run


# R-9 "Thử lại các dòng lỗi" lives next door (size budget); one public API for the turn.
from .page_read_plan_retry import RetryNotFound, RetryUnavailable, retry  # noqa: E402

__all__ = ["PROPOSAL_KEY", "PageReadProposal", "PermissionRequired", "ProposalNotFound",
           "RetryNotFound", "RetryUnavailable", "propose", "retry", "start"]
