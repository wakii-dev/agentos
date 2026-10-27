"""Filter vocabulary of the AI-quality tab (spec kb-doc-faq-lifecycle R-19, R-20, D-11):
the distinct model versions, prompt versions, source kinds and departments the caller
may slice M1–M9 by.

Read-only, parameterised. Values come from the rows the metrics count (FAQ with a first
decision — ``faq_quality_sql``'s population) inside the caller's visible departments
(same scope rule: categories without an owner department stay visible), so a dropdown
never offers a value that can only answer "—". Departments = owner departments of the
tenant's (and shared) categories, narrowed to the visible set.
"""
from __future__ import annotations

from typing import Any, Collection

_VALUES_SQL = """
SELECT array_remove(array_agg(DISTINCT f.ai_model_version ORDER BY f.ai_model_version), NULL)
         AS model_versions,
       array_remove(array_agg(DISTINCT f.prompt_version ORDER BY f.prompt_version), NULL)
         AS prompt_versions,
       array_remove(array_agg(DISTINCT f.source_kind ORDER BY f.source_kind), NULL)
         AS source_kinds
  FROM kb_faq f
  LEFT JOIN kb_document d ON d.id = f.source_document_id
  LEFT JOIN kb_category c ON c.id = d.category_id
 WHERE f.tenant_id = %(t)s AND f.first_decided_at IS NOT NULL
   AND (%(depts)s::text[] IS NULL OR c.owner_department_slug IS NULL
        OR c.owner_department_slug = ANY(%(depts)s::text[]))
"""

_DEPTS_SQL = """
SELECT DISTINCT owner_department_slug AS slug FROM kb_category
 WHERE (tenant_id IS NULL OR tenant_id = %(t)s)
   AND coalesce(owner_department_slug, '') <> ''
   AND (%(depts)s::text[] IS NULL OR owner_department_slug = ANY(%(depts)s::text[]))
 ORDER BY 1
"""


def facets(conn: Any, tenant_id: str, *,
           departments: Collection[str] | None) -> dict[str, list[str]]:
    """``{model_versions, prompt_versions, source_kinds, departments}`` (sorted)."""
    params = {"t": tenant_id,
              "depts": sorted(departments) if departments is not None else None}
    with conn.cursor() as cur:
        cur.execute(_VALUES_SQL, params)
        row = dict(cur.fetchone() or {})
        cur.execute(_DEPTS_SQL, params)
        depts = [str(r["slug"]) for r in cur.fetchall()]
    return {"model_versions": list(row.get("model_versions") or []),
            "prompt_versions": list(row.get("prompt_versions") or []),
            "source_kinds": list(row.get("source_kinds") or []),
            "departments": depts}


__all__ = ["facets"]
