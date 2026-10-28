"""SQL of the AI FAQ-generation quality metrics M1–M9 (spec kb-doc-faq-lifecycle R-19, D-11).

Read-only, parameterised, computed on demand from ``kb_faq`` + ``kb_gate_log`` +
``kb_faq_revision`` — no second aggregate table to keep in sync (D-11). The definitions
are the requirement doc §11.1 / §11.2 (``docs/requirements/Workflow-VanBan-FAQ_final.html``):

* a row counts only once it has a FIRST decision (``first_decided_at`` / ``first_decision``
  — written once by ``faq_approval.mark_first_decision``); a decided row whose
  ``first_decided_at`` is NULL has no metric provenance and is excluded;
* "AI-generated" = ``origin_kind IN ('AI', 'LEAD')``; manual adds (``MANUAL_*``) only feed M9;
* M1–M6 / M8 drop cancels whose code has ``kb_cancel_reason.counts_for_ai = false``
  (``LOI_OCR``, ``NHAY_CAM``; tenant row wins over the shared one); M7 keeps every code;
* **who decided at which level** is read from the facts the engine writes:
  ``cancel_by_level`` / ``cancel_stage`` on a cancel, and a ``stage_approved`` journal row
  (level 1 passed the FAQ on) before the first decision on a release — a release with no
  such row was decided by level 2 directly at "Mở" (skip-ahead);
* "edited before the first decision" = ``cancel_edited_before`` on a cancel; on a release,
  any ``kb_faq_revision`` snapshot taken up to the decision whose question/answer differs
  from the oldest snapshot (the AI original) — the release itself snapshots the content
  it releases, so an edit at any step shows.

Parameters every query takes (``%(name)s``): ``t`` tenant, ``since`` / ``until`` window on
``first_decided_at`` (``[since, until)``), ``dept`` one owner department or NULL, ``depts``
visible departments (``text[]``) or NULL = all (rows of a category without an owner
department stay visible, like ``department_access.filter_visible``), ``xdepts`` departments to LEAVE OUT (``text[]``) or NULL
— §11.3: a department with its own threshold is not also judged by the general one —
``src`` source kind,
``model`` / ``prompt`` (AI rows only — manual adds carry neither).
"""
from __future__ import annotations

#: Every first-decided FAQ in the window (``decided``) → its AI rows sliced by model /
#: prompt (``ai``; §11.1 "nguon_sinh = AI hoặc HR_LEAD") → minus non-AI cancel codes (``scope``).
_DECIDED = """
WITH decided AS (
  SELECT f.id, f.source_document_id AS document_id, f.origin_kind,
         f.origin_kind IN ('AI', 'LEAD') AS is_ai,
         f.first_decision = 'published' AS published,
         f.first_decision = 'rejected' AS cancelled,
         f.cancel_by_level, f.cancel_stage, f.cancel_reason_code,
         f.gate_override IS NOT NULL AS overridden,
         f.ai_model_version, f.prompt_version,
         c.owner_department_slug AS department,
         COALESCE(r.counts_for_ai, TRUE) AS counts_for_ai,
         EXISTS (SELECT 1 FROM kb_gate_log g
                 WHERE g.tenant_id = f.tenant_id AND g.subject_kind = 'faq'
                   AND g.subject_id = f.id AND g.decision = 'stage_approved'
                   AND g.created_at <= f.first_decided_at) AS level1_approved,
         CASE WHEN f.first_decision = 'rejected' THEN COALESCE(f.cancel_edited_before, FALSE)
              ELSE EXISTS (
                SELECT 1 FROM kb_faq_revision v
                JOIN LATERAL (
                  SELECT o.question, o.answer FROM kb_faq_revision o
                  WHERE o.tenant_id = f.tenant_id AND o.faq_id = f.id
                  ORDER BY o.revision, o.id LIMIT 1) orig ON TRUE
                WHERE v.tenant_id = f.tenant_id AND v.faq_id = f.id
                  AND v.created_at <= f.first_decided_at
                  AND (v.question, v.answer) IS DISTINCT FROM (orig.question, orig.answer))
         END AS edited
  FROM kb_faq f
  LEFT JOIN kb_document d ON d.id = f.source_document_id
  LEFT JOIN kb_category c ON c.id = d.category_id
  LEFT JOIN LATERAL (
    SELECT cr.counts_for_ai FROM kb_cancel_reason cr
    WHERE cr.code = f.cancel_reason_code AND (cr.tenant_id = f.tenant_id OR cr.tenant_id IS NULL)
    ORDER BY cr.tenant_id NULLS LAST LIMIT 1) r ON TRUE
  WHERE f.tenant_id = %(t)s AND f.first_decided_at IS NOT NULL
    AND f.first_decision IS NOT NULL
    AND f.first_decided_at >= %(since)s AND f.first_decided_at < %(until)s
    AND (%(dept)s::text IS NULL OR c.owner_department_slug = %(dept)s::text)
    AND (%(depts)s::text[] IS NULL OR c.owner_department_slug IS NULL
         OR c.owner_department_slug = ANY(%(depts)s::text[]))
    AND (%(xdepts)s::text[] IS NULL OR c.owner_department_slug IS NULL
         OR NOT (c.owner_department_slug = ANY(%(xdepts)s::text[])))
    AND (%(src)s::text IS NULL OR f.source_kind = %(src)s::text)
),
ai AS (
  SELECT * FROM decided
  WHERE is_ai AND (%(model)s::text IS NULL OR ai_model_version = %(model)s::text)
    AND (%(prompt)s::text IS NULL OR prompt_version = %(prompt)s::text)
),
scope AS (SELECT * FROM ai WHERE NOT cancelled OR counts_for_ai)
"""

#: Level-1 / level-2 decision predicates over ``scope`` (one spelling, used twice).
_L1_CANCEL = "cancelled AND cancel_by_level = 1"
_L2S2_CANCEL = "cancelled AND cancel_by_level = 2 AND cancel_stage = 2"
_L2S1_CANCEL = "cancelled AND cancel_by_level = 2 AND cancel_stage = 1"
_L1_DECIDED = f"({_L1_CANCEL}) OR (level1_approved)"
_L2S2_DECIDED = f"({_L2S2_CANCEL}) OR (published AND level1_approved)"
_L2S1_DECIDED = f"({_L2S1_CANCEL}) OR (published AND NOT level1_approved)"

TOTALS_SQL = _DECIDED + f"""
SELECT count(*) AS decided,
       count(*) FILTER (WHERE cancelled) AS cancelled,
       count(*) FILTER (WHERE published) AS published,
       count(*) FILTER (WHERE {_L1_CANCEL}) AS m2_num,
       count(*) FILTER (WHERE {_L1_DECIDED}) AS m2_den,
       count(*) FILTER (WHERE {_L2S2_CANCEL}) AS m3_num,
       count(*) FILTER (WHERE {_L2S2_DECIDED}) AS m3_den,
       count(*) FILTER (WHERE ({_L2S2_CANCEL}) AND NOT edited) AS m3a_original_num,
       count(*) FILTER (WHERE ({_L2S2_DECIDED}) AND NOT edited) AS m3a_original_den,
       count(*) FILTER (WHERE ({_L2S2_CANCEL}) AND edited) AS m3a_edited_num,
       count(*) FILTER (WHERE ({_L2S2_DECIDED}) AND edited) AS m3a_edited_den,
       count(*) FILTER (WHERE {_L2S1_CANCEL}) AS m4_num,
       count(*) FILTER (WHERE {_L2S1_DECIDED}) AS m4_den,
       count(*) FILTER (WHERE published AND NOT edited) AS m5_num,
       count(*) FILTER (WHERE published AND edited) AS m6_num,
       count(*) FILTER (WHERE cancelled AND cancel_reason_code = 'KHAC') AS flagged_khac,
       count(*) FILTER (WHERE overridden) AS gate_overridden
FROM scope
"""

#: Rows of ``ai`` left out of M1–M6 / M8 by a non-AI cancel code, per code.
EXCLUDED_SQL = _DECIDED + """
SELECT cancel_reason_code AS code, count(*) AS n FROM ai
WHERE cancelled AND NOT counts_for_ai GROUP BY cancel_reason_code ORDER BY cancel_reason_code
"""

#: KHAC cancels are counted but flagged for a human look (§11.1) — their ids.
FLAGGED_SQL = _DECIDED + """
SELECT id FROM scope WHERE cancelled AND cancel_reason_code = 'KHAC' ORDER BY id LIMIT 200
"""

#: M7 — every AI cancel, every code (incl. the excluded ones).
M7_SQL = _DECIDED + """
SELECT COALESCE(cancel_reason_code, '') AS code, count(*) AS n FROM ai
WHERE cancelled GROUP BY cancel_reason_code ORDER BY count(*) DESC, cancel_reason_code
"""

#: M9 — manual adds released / every release (all origins; model/prompt do not apply).
#: Also the gate-overridden count over every decided row (R-10b: counted apart).
M9_SQL = _DECIDED + """
SELECT count(*) FILTER (WHERE published) AS released,
       count(*) FILTER (WHERE published AND NOT is_ai) AS manual_released,
       count(*) FILTER (WHERE overridden) AS overridden_all
FROM decided
"""

#: M8 (+ M9) per document. ``%(limit)s`` / ``%(offset)s`` page it; ``%(min_decided)s``
#: keeps documents with at least that many decided AI FAQ (0 = all).
DOCUMENTS_SQL = _DECIDED + """
, per_doc AS (
  SELECT document_id,
         count(*) FILTER (WHERE in_scope) AS decided,
         count(*) FILTER (WHERE in_scope AND cancelled) AS cancelled,
         count(*) FILTER (WHERE published) AS released,
         count(*) FILTER (WHERE published AND NOT is_ai) AS manual_released,
         max(department) AS department
  FROM (SELECT d.*, s.id IS NOT NULL AS in_scope
        FROM decided d LEFT JOIN scope s ON s.id = d.id) x
  WHERE document_id IS NOT NULL
  GROUP BY document_id
)
SELECT p.*, doc.title, doc.display_code, count(*) OVER () AS total
FROM per_doc p LEFT JOIN kb_document doc ON doc.id = p.document_id
WHERE p.decided >= %(min_decided)s AND (p.decided > 0 OR p.released > 0)
ORDER BY (CASE WHEN p.decided > 0 THEN p.cancelled::float / p.decided END) DESC NULLS LAST,
         p.decided DESC, p.document_id
LIMIT %(limit)s OFFSET %(offset)s
"""

#: Exclusion §11.1 "Đã gỡ do clear / cascade trước khi có quyết định": AI rows removed
#: with no first decision. They have no decision time, so the window is ``created_at``.
REMOVED_UNDECIDED_SQL = """
SELECT count(*) AS n FROM kb_faq f
LEFT JOIN kb_document d ON d.id = f.source_document_id
LEFT JOIN kb_category c ON c.id = d.category_id
WHERE f.tenant_id = %(t)s AND f.first_decided_at IS NULL AND f.removal_code IS NOT NULL
  AND f.origin_kind IN ('AI', 'LEAD')
  AND f.created_at >= %(since)s AND f.created_at < %(until)s
  AND (%(dept)s::text IS NULL OR c.owner_department_slug = %(dept)s::text)
  AND (%(depts)s::text[] IS NULL OR c.owner_department_slug IS NULL
       OR c.owner_department_slug = ANY(%(depts)s::text[]))
  AND (%(xdepts)s::text[] IS NULL OR c.owner_department_slug IS NULL
       OR NOT (c.owner_department_slug = ANY(%(xdepts)s::text[])))
  AND (%(src)s::text IS NULL OR f.source_kind = %(src)s::text)
  AND (%(model)s::text IS NULL OR f.ai_model_version = %(model)s::text)
  AND (%(prompt)s::text IS NULL OR f.prompt_version = %(prompt)s::text)
"""

#: Active thresholds of one period; the tenant's row wins over the shared one per
#: (department, metric) (``kb_quality_threshold``, seeded by stage 1).
THRESHOLDS_SQL = """
SELECT DISTINCT ON (coalesce(department_slug, ''), metric)
       department_slug, metric, period, max_ratio, min_count
FROM kb_quality_threshold
WHERE status = 'active' AND period = %(period)s AND (tenant_id = %(t)s OR tenant_id IS NULL)
ORDER BY coalesce(department_slug, ''), metric, tenant_id NULLS LAST
"""

__all__ = ["DOCUMENTS_SQL", "EXCLUDED_SQL", "FLAGGED_SQL", "M7_SQL", "M9_SQL",
           "REMOVED_UNDECIDED_SQL", "THRESHOLDS_SQL", "TOTALS_SQL"]
