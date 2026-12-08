"""Release seeded FAQ through the approval chain (kb-v2-port AD-S2-1, R-12).

Since R-12 (v2 R-19 #15) every gate-passed FAQ enters the chain's first stage as
``candidate`` and reaches T1 only when the FINAL stage approves it. A seed loader
(``kb_pack``) must not shortcut that: no status write, no bypass flag. It walks the
chain through the SAME engine the HTTP surface uses (:func:`faq_approval.approve` /
:func:`faq_approval.approve_document`), stage by stage, as a clearly marked system
approver. Every step lands in ``kb_gate_log`` with ``actor = "seed:<name>"``, the
stage, and the stage's role as ``actor_role``. The approval trail of a seeded FAQ
reads exactly like a human one, except for who signed it.

Fail-loud: a stage the seed cannot pass (SoD ``no_prev_actor``, a refused verdict, or
a chain that does not converge) raises :class:`SeedReleaseError`, and the FAQ stays
``candidate``. A seed never weakens a tenant's governance configuration.
"""
from __future__ import annotations

import logging
from typing import Any, Sequence

from . import faq_approval, faq_store
from .approval_chain import (
    GRANULARITY_PER_DOCUMENT, category_of_document, resolve_chain,
)

logger = logging.getLogger(__name__)

#: Prefix that marks a seed approver in the journal (never a real user name: user
#: names come from the IdP and contain no ``:``).
SEED_ACTOR_PREFIX = "seed:"


class SeedReleaseError(RuntimeError):
    """The chain could not be walked to ``published`` by the seed approver."""


def seed_actor(name: str) -> str:
    """``seed:<name>``. The one spelling of a seed approver."""
    name = str(name or "").strip()
    return name if name.startswith(SEED_ACTOR_PREFIX) else f"{SEED_ACTOR_PREFIX}{name}"


def _pending(conn: Any, tenant_id: str, faq_ids: Sequence[int]) -> list[dict[str, Any]]:
    """Rows the seed releases. A gate's "Đề xuất huỷ" (#2769) never triggers a seed release
    and is not "stuck"; the final release always leaves it waiting (``approve_document``
    holds it back, ``approve`` needs an override). A per-document NON-final step still
    passes the whole document on, flagged rows included, as for any decision there."""
    from .faq_gate_proposal import is_proposed_cancel

    rows = (faq_store.get_faq(conn, tenant_id, int(i)) for i in faq_ids)
    return [r for r in rows if r is not None and faq_approval.is_pending(r)
            and not is_proposed_cancel(r)]


def release_through_chain(conn: Any, tenant_id: str, document_id: int,
                          faq_ids: Sequence[int], *, actor: str) -> list[int]:
    """Approve ``faq_ids`` stage by stage until none is pending. Returns the ids now
    ``published``. ``faq_ids`` that are already published, or outside the chain, are left
    untouched. Caller commits."""
    who = seed_actor(actor)
    chain = resolve_chain(conn, tenant_id, category_id=category_of_document(
        conn, document_id)).require()
    for _ in range(len(chain) + 1):        # one pass per stage; +1 proves convergence
        pending = _pending(conn, tenant_id, faq_ids)
        if not pending:
            break
        for row in pending:
            stage = faq_approval.pending_stage(chain, row)
            if stage is None:
                continue
            roles = [stage.role]           # the seed acts AS the stage's role, journalled
            if stage.granularity == GRANULARITY_PER_DOCUMENT:
                faq_approval.approve_document(conn, tenant_id, int(document_id),
                                              actor=who, roles=roles,
                                              stage_key=stage.stage_key, note="seed")
                break                      # one release moved the whole document
            faq_approval.approve(conn, tenant_id, int(row["id"]), actor=who,
                                 roles=roles, note="seed")
    else:
        stuck = [int(r["id"]) for r in _pending(conn, tenant_id, faq_ids)]
        if stuck:
            raise SeedReleaseError(
                f"chuỗi duyệt không hội tụ cho FAQ {stuck} của văn bản #{document_id}")
    released = [int(i) for i in faq_ids
                if (row := faq_store.get_faq(conn, tenant_id, int(i))) is not None
                and row.get("status") == faq_store.STATUS_PUBLISHED]
    logger.info("kb seed release: document=%s actor=%s published=%s", document_id, who,
                released)
    return released


__all__ = ["SEED_ACTOR_PREFIX", "SeedReleaseError", "release_through_chain", "seed_actor"]
