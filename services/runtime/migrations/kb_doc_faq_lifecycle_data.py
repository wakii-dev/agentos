"""Data half of ``kb_doc_faq_lifecycle`` (spec ``kb-doc-faq-lifecycle`` T-1, 500-LOC split).

Two jobs, both idempotent:

* :func:`seed_catalogs` — the shared default rows of the D-7 catalogues (9 cancel reasons
  of the requirement doc §6.3, §11.3 thresholds, lifecycle settings). ``WHERE NOT
  EXISTS`` per key: never resurrects an archived row, never overwrites an admin edit.
* :func:`converge_chain` — D-3 / OQ-2: EVERY approval chain (the shared floor and every
  tenant / category override) becomes the same 2 levels, ``author-review``
  (``kb.author``) → ``lead-review`` (``kb.lead``). ``draft-review`` and
  ``director-release`` are ARCHIVED (soft-delete, their ids stay valid for
  ``kb_gate_log``); an archived ``draft-review`` keeps its key so the legacy seeder
  (``kb_quality_wave2._seed_stages``, ``WHERE NOT EXISTS`` by key) never re-inserts it,
  and gives its ``ord`` to ``author-review`` (the per-chain ord key covers archived rows).
  Stage keys other than these three are an admin's own and are left alone.

:func:`run_one_shot` runs the convergence ONCE per database, in one transaction, and
records it as a ``kb_job_run`` row (job :data:`MIGRATION_JOB`, ``detail`` = the
counts): a later admin edit to a chain is never reverted by a re-boot.

**No mapping of existing rows (B decision 2026-10-27, drops R-23 / OQ-4):** the HR KB
documents and FAQs on local and CI are wiped and re-uploaded, so this migration rewrites
NO ``kb_document`` / ``kb_faq`` data. Every new column is nullable or has a safe
default, and every new CHECK admits a pre-lifecycle row as it is (NULL lifecycle /
origin / codes), so the migration applies cleanly on a database that still holds
old-shape rows. FAQ waiting on a retired step are not moved either (re-upload).
"""
from __future__ import annotations

import json
from typing import Any

#: ``kb_job_run.job`` of this migration's one-shot (marker + audit of what it changed).
MIGRATION_JOB = "migration.kb_doc_faq_lifecycle"

#: D-3: the 2-level chain every department runs (stage_key, label, role, ord).
STAGE_AUTHOR = "author-review"
STAGE_LEAD = "lead-review"
ROLE_AUTHOR = "kb.author"
ROLE_LEAD = "kb.lead"
LABEL_AUTHOR = "Nhân viên soạn duyệt"
LABEL_LEAD = "Trưởng bộ phận kiểm duyệt"
TWO_LEVEL_CHAIN: tuple[tuple[str, str, str, int], ...] = (
    (STAGE_AUTHOR, LABEL_AUTHOR, ROLE_AUTHOR, 10),
    (STAGE_LEAD, LABEL_LEAD, ROLE_LEAD, 20),
)
#: Legacy keys (``kb_quality_wave2.SEED_STAGES``) the convergence retires.
LEGACY_DRAFT = "draft-review"
LEGACY_RELEASE = "director-release"
#: How far an archived ``draft-review`` moves its ``ord`` to free its slot.
_ARCHIVED_ORD_OFFSET = 1000

#: D-3 "keep hr.* working": the HR role each level replaces. For ``department_access``
#: (T-2) — a token holding the legacy role counts as the level role.
LEGACY_ROLE_EQUIVALENTS: dict[str, str] = {"hr.operator": ROLE_AUTHOR, "hr.lead": ROLE_LEAD}


def converged_stage(row: dict[str, Any]) -> dict[str, Any]:
    """D-3 for ONE stage row arriving from outside the database (the v2 → v3 ETL): the
    same shape :func:`converge_chain` gives a row already here — an active
    ``draft-review`` becomes Cấp 1 ``author-review`` at its ``ord``, ``lead-review`` is
    Cấp 2, ``director-release`` is archived. Returns the columns to override; an
    archived row or any other key is returned unchanged (``{}``)."""
    if str(row.get("status") or "active") != "active":
        return {}
    key = row.get("stage_key")
    if key == LEGACY_DRAFT:
        return {"stage_key": STAGE_AUTHOR, "role": ROLE_AUTHOR, "label": LABEL_AUTHOR,
                "can_edit": True, "granularity": "per_question"}
    if key == STAGE_LEAD:
        return {"role": ROLE_LEAD, "label": LABEL_LEAD, "can_edit": True,
                "granularity": "per_question"}
    if key == LEGACY_RELEASE:
        return {"status": "archived"}
    return {}

#: ``kb_cancel_reason`` shared seed — requirement doc §6.3, kept verbatim as data codes:
#: ``(code, label, counts_for_ai, ocr_only, requires_note, ord)``.
SEED_CANCEL_REASONS: tuple[tuple[str, str, bool, bool, bool, int], ...] = (
    ("SAI_NOI_DUNG", "Câu trả lời sai so với văn bản gốc", True, False, False, 10),
    ("KHONG_CO_TRONG_VB", "Có thông tin không có trong văn bản (AI tự suy diễn)",
     True, False, False, 20),
    ("THIEU_Y", "Câu trả lời chưa đủ ý, thiếu điều kiện / ngoại lệ quan trọng",
     True, False, False, 30),
    ("KHONG_HUU_ICH", "Câu hỏi không liên quan nghiệp vụ, người dùng sẽ không hỏi",
     True, False, False, 40),
    ("TRUNG_LAP", "Trùng ý với FAQ khác trong cùng bộ hoặc FAQ đang tra cứu",
     True, False, False, 50),
    ("DIEN_DAT_KEM", "Diễn đạt khó hiểu, sai chính tả, văn phong không phù hợp",
     True, False, False, 60),
    ("LOI_OCR", "Sai do nội dung OCR sai", False, True, False, 70),
    ("NHAY_CAM", "Nội dung không nên công bố trong bộ tra cứu", False, False, False, 80),
    ("KHAC", "Lý do khác", True, False, True, 90),
)

#: ``kb_quality_threshold`` shared seed — requirement doc §11.3:
#: ``(metric, period, max_ratio, min_count)``. ``REASON_SHARE`` = one cancel code > 50%.
SEED_QUALITY_THRESHOLDS: tuple[tuple[str, str, float, int], ...] = (
    ("M8", "document", 0.40, 5),
    ("M1", "week", 0.25, 50),
    ("M3", "week", 0.10, 50),
    ("REASON_SHARE", "week", 0.50, 1),
    ("M9", "week", 0.30, 20),
)

#: ``kb_lifecycle_setting`` shared seed (D-7 / D-8 / R-14).
SEED_LIFECYCLE_SETTINGS: tuple[tuple[str, Any], ...] = (
    ("ocr_sla_business_days", 2),
    ("expiry_notice_days", 7),
    ("daily_job_cron", "5 0 * * *"),
    ("daily_job_timezone", "Asia/Ho_Chi_Minh"),
)


def _rows(conn: Any, sql: str, params: Any = ()) -> list[dict]:
    from psycopg.rows import dict_row

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def _exec(conn: Any, sql: str, params: Any = ()) -> int:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return int(cur.rowcount or 0)


def seed_catalogs(conn: Any) -> int:
    """Insert the shared default rows that are missing (by key). Returns rows inserted."""
    n = 0
    for code, label, counts, ocr_only, needs_note, ord_ in SEED_CANCEL_REASONS:
        n += _exec(conn,
                   "INSERT INTO kb_cancel_reason (tenant_id, code, label, counts_for_ai, "
                   "ocr_only, requires_note, ord) SELECT NULL, %s, %s, %s, %s, %s, %s "
                   "WHERE NOT EXISTS (SELECT 1 FROM kb_cancel_reason "
                   "WHERE tenant_id IS NULL AND code = %s)",
                   (code, label, counts, ocr_only, needs_note, ord_, code))
    for metric, period, ratio, min_count in SEED_QUALITY_THRESHOLDS:
        n += _exec(conn,
                   "INSERT INTO kb_quality_threshold (tenant_id, department_slug, metric, "
                   "period, max_ratio, min_count) SELECT NULL, NULL, %s, %s, %s, %s "
                   "WHERE NOT EXISTS (SELECT 1 FROM kb_quality_threshold WHERE tenant_id "
                   "IS NULL AND department_slug IS NULL AND metric = %s AND period = %s)",
                   (metric, period, ratio, min_count, metric, period))
    for key, value in SEED_LIFECYCLE_SETTINGS:
        n += _exec(conn,
                   "INSERT INTO kb_lifecycle_setting (tenant_id, department_slug, key, value) "
                   "SELECT NULL, NULL, %s, %s::jsonb WHERE NOT EXISTS (SELECT 1 FROM "
                   "kb_lifecycle_setting WHERE tenant_id IS NULL AND department_slug IS NULL "
                   "AND key = %s)", (key, json.dumps(value), key))
    conn.commit()
    return n


# ── D-3: every chain → 2 levels ───────────────────────────────────────────────


def _insert_stage(conn: Any, group: tuple, key: str, label: str, role: str,
                  ord_: int) -> None:
    _exec(conn,
          "INSERT INTO kb_approval_stage (tenant_id, category_id, stage_key, label, role, "
          "granularity, can_edit, ord, status, sod_mode) "
          "VALUES (%s, %s, %s, %s, %s, 'per_question', TRUE, %s, 'active', 'off')",
          (group[0], group[1], key, label, role, ord_))


def converge_chain(conn: Any) -> dict[str, int]:
    """Make every chain the 2-level chain (D-3). Caller owns the transaction."""
    stages = _rows(conn, "SELECT id, tenant_id, category_id, stage_key, ord, status "
                         "FROM kb_approval_stage ORDER BY id")
    groups: dict[tuple, list[dict]] = {}
    for s in stages:
        groups.setdefault((s["tenant_id"], s["category_id"]), []).append(s)
    groups.setdefault((None, None), [])          # the floor always exists after this
    out = {"author_added": 0, "draft_archived": 0, "release_archived": 0, "lead_set": 0}
    for group, rows in groups.items():
        keys = {r["stage_key"] for r in rows}
        top = max((int(r["ord"]) for r in rows), default=0)
        for r in rows:
            if r["stage_key"] != LEGACY_DRAFT or r["status"] != "active":
                continue
            top += _ARCHIVED_ORD_OFFSET
            _exec(conn, "UPDATE kb_approval_stage SET status = 'archived', ord = %s, "
                        "updated_at = NOW() WHERE id = %s", (top, r["id"]))
            out["draft_archived"] += 1
            if STAGE_AUTHOR not in keys:
                _insert_stage(conn, group, STAGE_AUTHOR, LABEL_AUTHOR, ROLE_AUTHOR,
                              int(r["ord"]))
                keys.add(STAGE_AUTHOR)
                out["author_added"] += 1
        if group == (None, None):                # the floor: both levels must exist
            used = {int(r["ord"]) for r in rows}
            for key, label, role, ord_ in TWO_LEVEL_CHAIN:
                if key in keys:
                    continue
                while ord_ in used:
                    ord_ += 10
                _insert_stage(conn, group, key, label, role, ord_)
                used.add(ord_)
                keys.add(key)
                out["author_added" if key == STAGE_AUTHOR else "lead_set"] += 1
    out["release_archived"] = _exec(
        conn, "UPDATE kb_approval_stage SET status = 'archived', updated_at = NOW() "
              "WHERE stage_key = %s AND status = 'active'", (LEGACY_RELEASE,))
    out["lead_set"] += _exec(
        conn, "UPDATE kb_approval_stage SET role = %s, label = %s, can_edit = TRUE, "
              "granularity = 'per_question', updated_at = NOW() "
              "WHERE stage_key = %s AND status = 'active' AND role <> %s",
        (ROLE_LEAD, LABEL_LEAD, STAGE_LEAD, ROLE_LEAD))
    return out


def run_one_shot(conn: Any) -> dict[str, int]:
    """Chain convergence ONCE per database, in one transaction, journalled as a
    ``kb_job_run`` row. Returns the counts ({} when it had already run)."""
    done = _rows(conn, "SELECT 1 FROM kb_job_run WHERE job = %s AND outcome = 'ok' LIMIT 1",
                 (MIGRATION_JOB,))
    if done:
        return {}
    detail = converge_chain(conn)
    _exec(conn, "INSERT INTO kb_job_run (tenant_id, job, finished_at, outcome, detail) "
                "VALUES (NULL, %s, NOW(), 'ok', %s::jsonb)", (MIGRATION_JOB, json.dumps(detail)))
    conn.commit()
    return detail


__all__ = ["LABEL_AUTHOR", "LABEL_LEAD", "converged_stage", "LEGACY_ROLE_EQUIVALENTS", "MIGRATION_JOB",
           "ROLE_AUTHOR", "ROLE_LEAD", "SEED_CANCEL_REASONS", "SEED_LIFECYCLE_SETTINGS",
           "SEED_QUALITY_THRESHOLDS", "STAGE_AUTHOR", "STAGE_LEAD", "TWO_LEVEL_CHAIN",
           "converge_chain", "run_one_shot", "seed_catalogs"]
