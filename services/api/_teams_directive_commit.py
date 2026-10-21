"""Commit a directive's graph through the ONE draft write door (TD-0168).

``/teach/{sid}/directive/approve`` and ``/directive/undo`` used to write
``current_graph`` (+ a hand-cleared ``trial_status``) and the proposal's
``config_draft`` with two raw ``store.update`` calls, outside
``teams_draft_mutations.mutate_draft``: no row lock, no ``draft_version`` bump,
the config sync read the PRE-lock session, and the trial reset bypassed
``teams_trial_state``. Now both verbs make ONE locked mutation.

Scope note (B choice, recorded in the handoff): this keeps the directive lane's
membership behaviour as it was — a directive that adds/removes a graph node does
NOT mint/drop a skill spec here (the ``graph-operations`` lane does that through
``build_graph_operations_patch``). Reconciling membership, or retiring this
router (no ui-v2 consumer), is the open decision.
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any

from fastapi import HTTPException

from ._teams_helpers import _emit_sse
from .teams_draft_mutations import DraftMutationError, DraftNoChangeError, mutate_draft


def sync_config_drafts(proposal: dict[str, Any] | None, graph: dict[str, Any]) -> dict | None:
    """Proposal with each card's ``config_draft`` = its graph node's config, or None
    when nothing changed (the Đề xuất view reads ``config_draft``; directives edit
    node config)."""
    if not proposal or not proposal.get("skills"):
        return None
    node_cfg = {node.get("id"): (node.get("data") or {}).get("config", {})
                for node in graph.get("nodes", []) if isinstance(node, dict)}
    projected = deepcopy(proposal)
    changed = False
    for skill in projected["skills"]:
        config = node_cfg.get(skill.get("id"))
        if config is not None and skill.get("config_draft") != config:
            skill["config_draft"] = deepcopy(config)
            changed = True
    return projected if changed else None


def commit_directive_graph(store, session_id: str, tenant_id: str, graph: dict, *,
                           action: str) -> None:
    """Write ``graph`` (+ synced proposal cards) in one ``mutate_draft``; the door
    invalidates the trial verdict (R-11/R-13: a graph change must not reuse a
    green earned by the pre-edit team)."""
    def build(before: dict) -> tuple[dict, list[str]]:
        patch, fields = {"current_graph": graph}, ["current_graph"]
        proposal = sync_config_drafts(before.get("team_proposal"), graph)
        if proposal is not None:
            patch["team_proposal"] = proposal
            fields.append("team_proposal")
        return patch, fields

    try:
        receipt = mutate_draft(store, session_id, tenant_id, action=action,
                               target="team_graph", build_patch=build, invalidate_trial=True)
    except DraftNoChangeError:
        return
    except DraftMutationError as exc:
        raise HTTPException(409, {"error": exc.code, "detail": str(exc)}) from exc
    _emit_sse(session_id, "draft_updated", {
        "fields": list(receipt.changed_fields), "version": receipt.after_version,
        "action_id": receipt.action_id})


__all__ = ["commit_directive_graph", "sync_config_drafts"]
