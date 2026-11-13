"""Accepting a ``map_fold`` proposal — ``POST /teach/{sid}/propose`` with
``{"accept_map_folds": ["<recording id>", …]}`` (spec ``teach-recorded-workflow-e2e``
R-2 / R-7, D-2; ADR map-step fan-out addendum 2026-10-22).

Harness mapping (rules §0): **Governance** (the person accepts a proposal the draft read
surfaced — ``_teams_trial_binding.bind_recordings_into_proposal`` → ``fold_proposals``; a
recording id that is not a CURRENT proposal is refused, never guessed) + **Context** (the
acceptance is written as DATA on the analysis — ``bound_recording_id`` on the sources —
through the ONE draft writer ``mutate_draft``; the analysis hash then changes and the
ordinary deterministic recompose of ``/propose`` folds the steps into one map, INV-1).

Not a second compose path: this module only rewrites the analysis; composing stays in
``routes_teams_propose`` → ``team_compose.compose_team_from_analysis``.
"""
from __future__ import annotations

import copy
import json
from typing import Any

from fastapi import Request

from .errors import workflow_problem

ACCEPT_KEY = "accept_map_folds"
MAX_ACCEPTED = 20


def _refuse(detail: str, detail_en: str, session_id: str):
    return workflow_problem(
        "WORKFLOW_CONTRACT_INVALID", detail=detail, detail_en=detail_en,
        resolution="Tải lại bản nháp rồi chọn lại đề xuất gộp bước.",
        resolution_en="Reload the draft and choose the merge proposal again.",
        scope="team_creation", phase="propose", phase_label="Đề xuất đội",
        phase_label_en="Propose team", resource_id=session_id)


async def requested_folds(request: Request, session_id: str) -> list[str]:
    """The recording ids the person accepts (``[]`` when the body does not say). A body
    that names the key with a malformed value is refused (422-class), never ignored."""
    raw = await request.body()
    if not raw or not raw.strip():
        return []
    try:
        body = json.loads(raw)
    except ValueError:
        return []  # not JSON: the propose body carries no directive (historic behaviour)
    if not isinstance(body, dict) or ACCEPT_KEY not in body:
        return []
    ids = body[ACCEPT_KEY]
    if not isinstance(ids, list) or not ids or len(ids) > MAX_ACCEPTED \
            or not all(isinstance(i, str) and i.strip() for i in ids):
        raise _refuse("Danh sách bước cần gộp không hợp lệ.",
                      "accept_map_folds must be a non-empty list of recording ids.", session_id)
    return list(dict.fromkeys(i.strip() for i in ids))


def accept_map_folds(store: Any, session_id: str, tenant_id: str, sess: dict,
                     recording_ids: list[str]) -> None:
    """Stamp the accepted proposals onto the analysis (one ``mutate_draft``,
    ``accept_map_fold``, trial invalidated). Proposals are re-derived from the session
    as it is now — a stale or unknown recording id is refused."""
    from services.runtime.ai._bound_recording_fold import (
        MapFoldNotApplicable, stamp_bound_recordings,
    )

    from ._teams_trial_binding import bind_recordings_into_proposal
    from .teams_draft_mutations import DraftNoChangeError, mutate_draft

    bound = copy.deepcopy(sess.get("team_proposal") or {})
    bind_recordings_into_proposal(bound, team_session_id=session_id, tenant_id=tenant_id,
                                  reconcile_provisional=False)
    current = {p["recording_id"]: p for p in bound.get("fold_proposals") or []}
    missing = [r for r in recording_ids if r not in current]
    if missing:
        raise _refuse("Đề xuất gộp bước không còn áp dụng cho bản nháp này.",
                      f"No current map_fold proposal for {missing}.", session_id)
    accepted = [current[r] for r in recording_ids]

    def build_patch(fresh: dict) -> tuple[dict, list[str]]:
        analysis = fresh.get("analysis") if isinstance(fresh.get("analysis"), dict) else {}
        return {"analysis": stamp_bound_recordings(analysis, accepted)}, ["analysis"]

    try:
        mutate_draft(store, session_id, tenant_id, action="accept_map_fold",
                     target="analysis", build_patch=build_patch, invalidate_trial=True)
    except DraftNoChangeError:
        return  # already stamped: the recompose below folds it
    except MapFoldNotApplicable as exc:
        raise _refuse("Các bước trong đề xuất gộp đã đổi tên hoặc bị xoá.",
                      f"map_fold {exc} no longer matches the analysis sources.",
                      session_id) from exc


__all__ = ["ACCEPT_KEY", "accept_map_folds", "requested_folds"]
