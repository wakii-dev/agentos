"""SQL statements and bind building for hybrid KB retrieval (:mod:`hybrid`).

Split out of :mod:`services.runtime.knowledge.hybrid` (TD-0708) so the statements both
legs run — and the ONE filter they share — sit in one place, apart from the
orchestration and the fusion. Every statement is fully static: only named
placeholders, no user data is ever interpolated.

**Every** filter runs IN SQL so a chunk the caller may not see can never reach a
prompt (ADR-0047 D-6 — the rejected alternative was filtering in Python, which is
fail-open on a bug). The visibility part is the ONE :mod:`kb_acl_predicates` fragment,
shared with the answer-cache re-check (TD-0314):

* collection tenant (``kb_collection.tenant_id``) — the reader's VISIBLE TENANT SET
  from :func:`knowledge.tenant_scope.visible_tenants` (own tenant + active ancestors,
  ADR-0067), derived from identity, never from input. Same-``doc_code`` precedence
  (the subsidiary's own version wins) is applied at fusion by
  :func:`knowledge.tenant_scope.apply_precedence`;
* ``kb_document.status = 'ready'`` — ``processing``/``failed``/``superseded``/
  ``archived`` are invisible (R-02);
* effective window contains the BUSINESS date (``business_date.BUSINESS_DATE_SQL``,
  BR-08 — 00:00 local); NULL bounds are open;
* **document serving** (spec kb-doc-faq-lifecycle D-2, OQ-1): the in-document tier runs
  only over documents "đang tra cứu" — ``kb_document.serving`` (written by
  :mod:`.serving_gate` alone) with ``lifecycle_status='effective'``; the status/window
  checks above are folded into the same :func:`kb_acl_predicates.document_serving`
  fragment the FAQ tier (``ai/kb_faq_sql.FAQ_SQL``) also runs;
* **visibility** (R-03): an ``EXISTS`` over ``kb_document_audience`` matching
  ``kind='all'`` OR a group/role the caller holds. No audience row ⇒ invisible
  (fail-closed);
* **applicability** (R-17, ADR-0054): when ``scope_ids`` is given, an ``EXISTS`` over
  ``kb_applicability``.

This module adds only the optional collection-name filter on top.
"""
from __future__ import annotations

from typing import Any, Sequence

from . import lexical_leg
from .kb_acl_predicates import KB_ACL_PREDICATES, KB_CHUNK_FROM

_SELECT_COLS = (
    "c.id AS chunk_id, c.document_id, c.text, c.section_path, c.page_from, "
    "d.doc_code, d.title, d.effective_from, d.effective_to, col.tenant_id, c.metadata"
)

# Shared, fully static filter predicate (named placeholders only), applied identically
# to BOTH legs. The visibility part is the ONE ``kb_acl_predicates`` fragment the
# answer-cache re-check also runs (TD-0314); it binds ``tenants`` — the visible set
# (ADR-0067), one element for a tenant with no parent (same selectivity as ``=``).
_FILTERS = f"""{KB_CHUNK_FROM}
    WHERE {KB_ACL_PREDICATES}
      AND (%(collection)s::text IS NULL OR col.name = %(collection)s::text)
"""

#: Vector leg: cosine similarity as ``leg_score``; ``c.id`` breaks distance ties so
#: the leg orders deterministically.
_VECTOR_SQL = f"""
    SELECT {_SELECT_COLS},
           1 - (c.embedding <=> %(qvec)s::vector) AS leg_score
    {_FILTERS}
      AND c.embedding IS NOT NULL
    ORDER BY c.embedding <=> %(qvec)s::vector, c.id
    LIMIT %(top_k)s
"""

# The lexical leg's two statements are BUILT by :mod:`lexical_leg` from the
# filters above: the leg itself (entity expansion included) and the
# lexical-support probe that asks the leg's own minimum-should-match rule about a
# candidate the leg did not rank. One owner for the rule ⇒ filter and probe
# cannot drift apart.
_FTS_SQL = lexical_leg.leg_sql(_SELECT_COLS, _FILTERS)
_SUPPORT_SQL = lexical_leg.probe_sql(_SELECT_COLS, _FILTERS)

#: Applicability scopes of the hit documents. The tenant predicate is the SAME visible
#: set as ``_FILTERS`` (ADR-0067): a parent document's ``kb_applicability`` rows live
#: under the PARENT's tenant, so a single-tenant predicate here would return
#: ``scope_ids=[]`` for every parent hit — and ``kb_scope.resolve_from_candidates``
#: reads an unlabelled candidate as "no visible scope" ⇒ ``no_evidence``.
_SCOPE_SQL = """
    SELECT subject_id, array_agg(scope_id ORDER BY scope_id) AS scope_ids
    FROM kb_applicability
    WHERE status = 'active' AND subject_kind = 'document' AND tenant_id = ANY(%(tenants)s::text[])
      AND subject_id = ANY(%(doc_ids)s::bigint[])
    GROUP BY subject_id
"""


def _vector_literal(vector: Sequence[float]) -> str:
    """pgvector text literal (``'[0.1,0.2,…]'``) for the ``qvec`` bind."""
    return "[" + ",".join(str(float(v)) for v in vector) + "]"


def _params(
    *, tenants: Sequence[str], groups: Sequence[str], roles: Sequence[str],
    scope_ids: Sequence[int] | None, collection_name: str | None, top_k: int,
) -> dict[str, Any]:
    """The binds :data:`_FILTERS` needs, normalised to the SQL array/scalar types.

    ``tenants`` must already be the visible set (never caller input); an empty
    ``scope_ids`` means "no applicability filter" (bound as NULL)."""
    return {
        "tenants": [str(t) for t in tenants],
        "groups": [str(g) for g in groups or []],
        "roles": [str(r) for r in roles or []],
        "scope_ids": [int(s) for s in scope_ids] if scope_ids else None,
        "collection": collection_name,
        "top_k": top_k,
    }
