"""The lifecycle filters of the FAQ admin list (spec kb-doc-faq-lifecycle R-50; #3102,
#3112): displayed state, origin, canceller, cancel reason, gate override, proposed
cancel, display code. They run on the SERVER, before the list is cut at ``limit`` — a
filter applied in the browser to the newest page silently loses every older row.

Governance component, pure — no SQL is executed here. :meth:`LifecycleFilter.where` is the
SQL half (parameterized; the text is built from constants only), :meth:`keeps` the half
that needs the row's computed verdicts (``review_state``, ``cancel_proposal`` — stamped by
``faq_actions.actions_for_rows``), which stay derived in ONE place each
(:mod:`faq_review_state`, :func:`faq_gate_proposal.proposal_of`) instead of being
re-spelled in SQL.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from services.runtime.migrations._kb_vocab import CANCEL_BY_CODES, FAQ_ORIGIN_KINDS

from . import faq_review_state
from .faq_gate_proposal import KIND_PROPOSED, MARKER

_CANCEL_LEVELS: dict[str, int] = {code: level for level, code in CANCEL_BY_CODES.items()}


@dataclass(frozen=True)
class LifecycleFilter:
    """All optional, ANDed. ``review_states`` = any of."""

    review_states: tuple[str, ...] = ()
    origin_kind: str | None = None
    cancel_by: str | None = None
    cancel_reason_code: str | None = None
    gate_overridden: bool = False
    proposed_cancel: bool = False
    #: A display-code term (``VB-2026-00015`` or ``VB-2026-00015-F001``, possibly partial).
    display_code: str | None = None

    def invalid(self) -> tuple[str, tuple[str, ...]] | None:
        """``(field, allowed values)`` of the first value outside its vocabulary — the
        caller answers 422 rather than an unfiltered (or silently empty) list."""
        if any(s not in faq_review_state.REVIEW_STATES for s in self.review_states):
            return "review_state", faq_review_state.REVIEW_STATES
        if self.origin_kind and self.origin_kind not in FAQ_ORIGIN_KINDS:
            return "origin_kind", tuple(FAQ_ORIGIN_KINDS)
        if self.cancel_by and self.cancel_by not in _CANCEL_LEVELS:
            return "cancel_by", tuple(_CANCEL_LEVELS)
        return None

    def where(self) -> tuple[str, dict[str, Any]]:
        """``(" AND …", params)`` appended to the list query. Exact for every filter but
        two, which SQL only narrows: the states that share a status (Mở / Chờ duyệt,
        Huỷ / Cổng chặn) and the proposed cancel — :meth:`keeps` finishes those."""
        sql: list[str] = []
        params: dict[str, Any] = {}
        if self.review_states:
            sql.append("f.status = ANY(%(lf_statuses)s::text[])")
            params["lf_statuses"] = list(faq_review_state.statuses_for(self.review_states))
        if self.origin_kind:
            sql.append("f.origin_kind = %(lf_origin_kind)s")
            params["lf_origin_kind"] = self.origin_kind
        if self.cancel_by:
            sql.append("f.cancel_by_level = %(lf_cancel_by)s")
            params["lf_cancel_by"] = _CANCEL_LEVELS[self.cancel_by]
        if self.cancel_reason_code:
            sql.append("f.cancel_reason_code = %(lf_cancel_code)s")
            params["lf_cancel_code"] = self.cancel_reason_code
        if self.gate_overridden:
            sql.append("f.gate_override IS NOT NULL")
        if self.proposed_cancel:
            sql.append("f.needs_review AND starts_with(f.needs_review_reason, %(lf_marker)s)")
            params["lf_marker"] = MARKER
        document_code = _document_part(self.display_code)
        if self.display_code and not document_code:
            sql.append("FALSE")   # ``-F001`` alone names no document: nothing, never everything
        elif document_code:
            # The document half only (the stored ``VB-YYYY-NNNNN``); the ``-Fnnn`` half is
            # formatted in ONE place (``faq_display_code``) and matched by the screen on
            # the few FAQ of the documents this leaves.
            sql.append("d.display_code ILIKE %(lf_document_code)s")
            params["lf_document_code"] = f"%{document_code}%"
        return "".join(f" AND ({s})" for s in sql), params

    @property
    def rechecks(self) -> bool:
        """Whether :meth:`keeps` can drop rows :meth:`where` let through."""
        return bool(self.review_states) or self.proposed_cancel

    def keeps(self, row: dict[str, Any]) -> bool:
        """The verdict on a STAMPED row (``review_state`` + ``cancel_proposal`` on it)."""
        if self.review_states and not faq_review_state.in_states(
                row.get("review_state"), self.review_states):
            return False
        if self.proposed_cancel and (row.get("cancel_proposal") or {}).get("kind") != KIND_PROPOSED:
            return False
        return True


def _document_part(term: str | None) -> str:
    """``VB-2026-00015-F001`` → ``VB-2026-00015`` (the part before ``-F``)."""
    text = (term or "").strip()
    cut = text.lower().find("-f")
    return text if cut < 0 else text[:cut]


__all__ = ["LifecycleFilter"]
