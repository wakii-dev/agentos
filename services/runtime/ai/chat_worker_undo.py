"""Per-turn chat undo: snapshot and restore the WHOLE coherent draft slice (TD-0169).

A chat mutation commits several canonical draft fields at once —
``apply_requirement_change`` writes ``analysis`` + ``intake_spec`` + ``skill_specs`` +
``team_proposal`` in one transaction, and even an analysis-only refine can widen into
re-grounded ops (``_reground_ops.reground_analysis_change``). The undo snapshot used to
hold only the analysis, so undoing such a turn restored the old intent while the NEW
formulas stayed — the exact analysis↔formula drift the atomic tool exists to prevent.

Writer side (:func:`undo_snapshot`): record the pre-turn value of every content field the
turn's receipt reports as changed. Reader side (:func:`restore_undo_snapshot`): write them
back through the ONE transactional door (``mutate_draft``: row lock, version bump, trial
invalidation, canonical ``changed_fields``). Rows written before this envelope existed
hold a bare analysis dict and still restore as ``{"analysis": …}``.
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any

# Envelope marker. A bare analysis dict never carries it, which is what tells the two
# row shapes apart.
UNDO_ENVELOPE_KEY = "__undo__"
UNDO_ENVELOPE_VERSION = "draft_fields_v1"

# Content fields an undo restores. ``trial_status`` is excluded on purpose: the restore
# goes through ``mutate_draft(invalidate_trial=True)``, which owns the trial reset.
UNDO_CONTENT_FIELDS = ("analysis", "intake_spec", "skill_specs", "team_proposal", "current_graph")


def undo_snapshot(
    before: dict[str, Any], changed_fields: tuple[str, ...] | list[str],
) -> dict[str, Any] | None:
    """Pre-turn values of the content fields this turn changed, or None.

    None when there was no prior analysis (a first analysis has nothing to go back to —
    the same rule the analysis-only snapshot had)."""
    if not isinstance(before.get("analysis"), dict):
        return None
    fields = {f: deepcopy(before.get(f)) for f in changed_fields if f in UNDO_CONTENT_FIELDS}
    fields.setdefault("analysis", deepcopy(before["analysis"]))
    return {UNDO_ENVELOPE_KEY: UNDO_ENVELOPE_VERSION, "fields": fields}


def undo_patch(snapshot: dict[str, Any]) -> dict[str, Any]:
    """The draft patch a stored snapshot restores (envelope or legacy bare analysis)."""
    if snapshot.get(UNDO_ENVELOPE_KEY) is None:
        return {"analysis": deepcopy(snapshot)}
    if snapshot.get(UNDO_ENVELOPE_KEY) != UNDO_ENVELOPE_VERSION:
        raise ValueError(f"unknown undo snapshot version {snapshot.get(UNDO_ENVELOPE_KEY)!r}")
    fields = snapshot.get("fields")
    if not isinstance(fields, dict) or not fields:
        raise ValueError("undo snapshot carries no fields")
    unknown = set(fields) - set(UNDO_CONTENT_FIELDS)
    if unknown:
        raise ValueError(f"undo snapshot carries non-content fields: {sorted(unknown)}")
    return deepcopy(fields)


def restore_undo_snapshot(
    store: Any, session_id: str, tenant_id: str, snapshot: dict[str, Any],
) -> tuple[Any, dict[str, Any]]:
    """Write ``snapshot`` back through ``mutate_draft``; returns ``(receipt, patch)``.

    Raises ``DraftMutationError`` subclasses unchanged (``DraftNoChangeError`` when the
    draft already equals the snapshot — the caller decides whether that is idempotent)."""
    from services.api.teams_draft_mutations import mutate_draft

    patch = undo_patch(snapshot)
    receipt = mutate_draft(
        store, session_id, tenant_id, action="chat_undo", target="draft",
        build_patch=lambda _fresh: (deepcopy(patch), list(patch)),
        invalidate_trial=True,
    )
    return receipt, patch


__all__ = [
    "UNDO_CONTENT_FIELDS", "restore_undo_snapshot", "undo_patch", "undo_snapshot",
]
