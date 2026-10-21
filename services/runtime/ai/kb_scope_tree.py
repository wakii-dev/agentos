"""Pure helpers under the applicability protocol: candidate scope reading +
catalogue TREE predicates (ADR-0068, amending ADR-0054 §2).

``kb_scope.parent_id`` (written by ``migrations/kb_entity_layer._scope_alter_ddl``)
links each BU scope to its tenant's whole-company scope. ADR-0054 §2 treats every
label as a PEER ("no more-specific-wins"), which is right for two SIBLING units —
nobody may elect one of them for the asker — and wrong for a NESTED pair: a
document applicable to the whole tenant is applicable to every unit inside it, so
the ancestor label is a statement that also holds for the child, not a competing
guess.

This module owns the two tree questions the resolver asks:

* :func:`containing_scope_id` — "is one of these candidates an ancestor of all the
  others?" ⇒ answer at that level instead of asking back;
* :func:`deepest_nested_scope_id` — "is one of these the most specific one on a
  single chain?" ⇒ the asker's own unit, when their account maps to several scopes
  that turn out to be nested.

…plus the two readers that turn retrieval candidates into scope facts
(:func:`hit_scope_ids`, :func:`scope_documents`). Everything is pure and takes
rows duck-typed on ``id`` / ``parent_id``, so nothing here imports
:mod:`kb_scope` (the dependency runs one way — no cycle). Both tree predicates
answer ``None`` for anything that is not provably ONE chain, which is what keeps
the ask-back protocol intact: an unknown relationship is NOT containment. A scope
whose ``parent_id`` is NULL, or points at a row the asker cannot see, is a root
here — exactly how ADR-0054 read the catalogue before this amendment.
"""
from __future__ import annotations

from typing import Any, Iterable, Mapping, Sequence


def hit_scope_ids(hit: dict[str, Any]) -> set[int]:
    """One candidate's applicability scope ids; unparseable entries are skipped."""
    out: set[int] = set()
    for raw in hit.get("scope_ids") or ():
        try:
            out.add(int(raw))
        except (TypeError, ValueError):
            continue
    return out


def scope_documents(
    candidates: Sequence[dict[str, Any]],
) -> dict[int, frozenset[int]]:
    """``{scope_id: {document_id, …}}`` over the retrieval candidates."""
    acc: dict[int, set[int]] = {}
    for hit in candidates or ():
        try:
            document_id = int(hit.get("document_id"))
        except (TypeError, ValueError):
            continue
        for scope_id in hit_scope_ids(hit):
            acc.setdefault(scope_id, set()).add(document_id)
    return {sid: frozenset(docs) for sid, docs in acc.items()}


def ancestor_chain(scope_id: int, by_id: Mapping[int, Any]) -> tuple[int, ...]:
    """``(scope_id, parent, grandparent, …)`` for as long as the row is VISIBLE.

    The walk stops at the first id missing from ``by_id``: a parent the asker
    cannot see (another tenant's, or archived) is no proof of containment, so the
    chain ends there instead of widening applicability through a row nobody may
    read. ``seen`` makes a corrupted self/loop reference terminate — a loop is
    reported as a short chain, never as a hang.
    """
    chain: list[int] = []
    seen: set[int] = set()
    current: int | None = int(scope_id)
    while current is not None and current in by_id and current not in seen:
        seen.add(current)
        chain.append(current)
        raw = getattr(by_id[current], "parent_id", None)
        current = int(raw) if raw is not None else None
    return tuple(chain)


def containing_scope_id(
    scope_ids: Iterable[int], by_id: Mapping[int, Any],
) -> int | None:
    """The candidate that is ancestor-or-self of EVERY candidate — else ``None``.

    ``{5, 6}`` with 5 ⊃ 6 ⇒ 5; ``{5, 6, 7}`` with 6 and 7 both under 5 ⇒ 5 (the
    one label whose documents are valid for every candidate). Two siblings with no
    candidate parent (``{6, 7}``) have no such scope ⇒ ``None`` ⇒ ask back, which
    is still ADR-0054 §2: electing one sibling would be a guess.

    In a tree at most ONE candidate can satisfy this, so finding several means the
    ``parent_id`` data is not a tree (a cycle) — answered ``None`` as well, because
    picking one of two mutual "ancestors" would be exactly the arbitrary election
    the protocol forbids.
    """
    wanted = {int(s) for s in scope_ids}
    if len(wanted) < 2:
        return None
    chains = {sid: set(ancestor_chain(sid, by_id)) for sid in wanted}
    found = [c for c in sorted(wanted) if all(c in chains[sid] for sid in wanted)]
    return found[0] if len(found) == 1 else None


def deepest_nested_scope_id(
    scope_ids: Iterable[int], by_id: Mapping[int, Any],
) -> int | None:
    """The candidate that is descendant-or-self of EVERY candidate — else ``None``.

    The mirror question: ``{5, 6}`` ⇒ 6 ("the asker sits in Tiêm chủng, which is
    inside Long Châu", so the child is the most specific TRUE statement about
    them); ``{6, 7}`` ⇒ ``None`` — two sibling units are a genuine ambiguity that
    nobody may resolve on the asker's behalf. Several matches ⇒ ``None`` too, for
    the same not-a-tree reason as :func:`containing_scope_id`.
    """
    wanted = {int(s) for s in scope_ids}
    if len(wanted) < 2:
        return None
    found = [c for c in sorted(wanted) if wanted <= set(ancestor_chain(c, by_id))]
    return found[0] if len(found) == 1 else None


__all__ = ["ancestor_chain", "containing_scope_id", "deepest_nested_scope_id",
           "hit_scope_ids", "scope_documents"]
