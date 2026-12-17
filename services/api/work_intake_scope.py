"""Domains of a caller for work-intake (spec work-intake D44, #3358): the ONE reader is
``authz_evaluator.principal_pairs`` (JWT roles ∪ the tenant's assignment rows) — the same
source as ``routes_feedback._domains``; never a second role→domain table."""
from __future__ import annotations

from .auth import Principal


def domains_of(p: Principal, *, skill_type: str | None = None) -> frozenset[str]:
    """The caller's domains (only those at ``skill_type`` rank when given)."""
    from .authz_evaluator import principal_pairs
    return frozenset(dom for dom, rank in principal_pairs(p)
                     if skill_type is None or rank == skill_type)


__all__ = ["domains_of"]
