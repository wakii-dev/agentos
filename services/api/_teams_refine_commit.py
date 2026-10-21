"""Commit a chat-refined analysis through the ONE draft write door (TD-0570).

``POST /teach/{sid}/refine`` used to ``store.update(session_id, analysis=…)``
directly, bypassing ``teams_draft_mutations.mutate_draft``: no row lock, no
``draft_version`` bump, no op re-grounding against the new analysis, no trial
invalidation and no stale-write guard. Kept out of ``routes_teams`` (at its LOC
ceiling) so the route only calls in here.
"""
from __future__ import annotations

from fastapi import HTTPException

from ._teams_helpers import _emit_sse
from .teams_draft_mutations import DraftMutationError, DraftNoChangeError, mutate_draft


def commit_refined_analysis(store, session_id: str, tenant_id: str, sess: dict,
                            analysis: dict) -> None:
    """Write ``analysis`` via ``mutate_draft``; 409 when the draft moved under the refiner.

    The refiner ran on ``sess`` OUTSIDE the row lock, so ``expect_version`` is the
    version it observed — a concurrent commit in the gap fails loud instead of being
    clobbered. An identical analysis is a no-op (nothing written, no event).
    """
    try:
        receipt = mutate_draft(
            store, session_id, tenant_id, action="refine_analysis", target="analysis",
            build_patch=lambda _fresh: ({"analysis": analysis}, ["analysis"]),
            expect_version=int(sess.get("draft_version") or 0))
    except DraftNoChangeError:
        return
    except DraftMutationError as exc:
        raise HTTPException(409, {"error": exc.code, "detail": str(exc)}) from exc
    _emit_sse(session_id, "draft_updated", {
        "fields": list(receipt.changed_fields), "version": receipt.after_version,
        "action_id": receipt.action_id})


__all__ = ["commit_refined_analysis"]
