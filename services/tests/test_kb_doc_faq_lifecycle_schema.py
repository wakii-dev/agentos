"""kb-doc-faq-lifecycle T-1: the lifecycle data layer (D-1 D-3 D-5 D-6 D-7 D-12 R-21 R-23).

What these tests pin (each goes RED when the thing it guards is removed):

1. the new columns / tables exist, the migration is idempotent (twice ⇒ no change) and its
   lock-free probe reports complete on a migrated database;
2. the CHECKs refuse what the spec forbids (bad vocabulary, the two document axes
   contradicting on OCR review, ``KHAC`` without a note, an override without a reason…);
3. the 2-level chain: on a fresh DB every active chain is ``author-review`` (kb.author) →
   ``lead-review`` (kb.lead); on an UPGRADED DB the legacy 3-step chains (floor and a
   category override) converge and ``director-release`` is archived (never deleted);
4. NO mapping of existing rows (B 2026-10-27, R-23 dropped): the migration applies twice
   over old-shape documents / FAQs without error and without rewriting them; display
   numbers are never reused (R-21); kb.author / kb.lead hold the KB rights hr.operator /
   hr.lead hold (D-3).

PG-only (``pg_conn`` = a clone of the migrated template); no SQLite, no mocks.
"""
from __future__ import annotations

import pytest

psycopg = pytest.importorskip("psycopg")

from services.runtime.migrations import kb_doc_faq_lifecycle as mig  # noqa: E402
from services.runtime.migrations import kb_doc_faq_lifecycle_data as data  # noqa: E402

TENANT = "fptshop"


def _scalar(conn, sql: str, params=()):
    with conn.cursor() as cur:
        cur.execute(sql, params)
        row = cur.fetchone()
    return None if row is None else next(iter(row.values()))


def _all(conn, sql: str, params=()) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def _active_chain(conn, *, tenant=None, category=None) -> list[tuple[str, str]]:
    return [(r["stage_key"], r["role"]) for r in _all(
        conn, "SELECT stage_key, role FROM kb_approval_stage WHERE status = 'active' "
              "AND tenant_id IS NOT DISTINCT FROM %s AND category_id IS NOT DISTINCT FROM %s "
              "ORDER BY ord", (tenant, category))]


def _collection(conn) -> int:
    return _scalar(conn, "INSERT INTO kb_collection (tenant_id, name) VALUES (%s, 'lc-test') "
                         "RETURNING id", (TENANT,))


def _doc(conn, coll: int, *, status="ready", eff_from=None, eff_to=None, provenance=None,
         category=None, created_at=None) -> int:
    return _scalar(conn, "INSERT INTO kb_document (collection_id, title, status, "
                         "effective_from, effective_to, provenance, category_id, created_at) "
                         "VALUES (%s, 't', %s, %s, %s, %s, %s, coalesce(%s, NOW())) "
                         "RETURNING id",
                   (coll, status, eff_from, eff_to, provenance, category, created_at))


def _faq(conn, doc: int | None, *, status="candidate", origin="generated", stage=None,
         published_at=None) -> int:
    return _scalar(conn, "INSERT INTO kb_faq (tenant_id, question, answer, source_document_id, "
                         "origin, status, approval_stage_id, published_at) "
                         "VALUES (%s, 'q', 'a', %s, %s, %s, %s, %s) RETURNING id",
                   (TENANT, doc, origin, status, stage, published_at))


def _row(conn, table: str, rid: int) -> dict:
    return _all(conn, f"SELECT * FROM {table} WHERE id = %s", (rid,))[0]


def _reset_one_shot(conn) -> None:
    """Make the clone look like a database the lifecycle migration never ran on."""
    conn.execute("DELETE FROM kb_job_run WHERE job = %s", (data.MIGRATION_JOB,))


# ── 1. presence + idempotence ────────────────────────────────────────────────


def test_tables_and_columns_exist_with_rls(pg_conn):
    for table in mig._NEW_TABLES:
        assert _scalar(pg_conn, "SELECT relrowsecurity FROM pg_class WHERE oid = "
                                "to_regclass(%s)", (table,)), f"{table}: missing or no RLS"
    have = {(r["table_name"], r["column_name"]): r["data_type"] for r in _all(
        pg_conn, "SELECT table_name, column_name, data_type FROM information_schema.columns "
                 "WHERE table_schema = 'public' AND table_name IN ('kb_document', 'kb_faq', "
                 "'kb_ingest_job')")}
    for table, column in mig._EXPECTED_COLUMNS:
        assert (table, column) in have, f"{table}.{column}"
    assert have[("kb_document", "serving_since")] == "timestamp with time zone"
    assert have[("kb_faq", "gate_override")] == "jsonb"
    assert have[("kb_faq", "row_version")] == "bigint"


def test_probe_complete_and_apply_twice_changes_nothing(pg_conn):
    assert mig.schema_complete(pg_conn)
    before = _all(pg_conn, "SELECT id, stage_key, role, status, ord FROM kb_approval_stage "
                           "ORDER BY id")
    mig.apply_postgres(pg_conn)
    _reset_one_shot(pg_conn)
    pg_conn.commit()
    mig.apply_postgres(pg_conn)          # full path: DDL re-issued, one-shot re-run
    mig.apply_postgres(pg_conn)          # probe path
    assert mig.schema_complete(pg_conn)
    assert _all(pg_conn, "SELECT id, stage_key, role, status, ord FROM kb_approval_stage "
                         "ORDER BY id") == before
    assert _scalar(pg_conn, "SELECT count(*) FROM kb_job_run WHERE job = %s",
                   (data.MIGRATION_JOB,)) == 1


# ── 2. CHECKs ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("sql", [
    "UPDATE kb_document SET lifecycle_status = 'archived' WHERE id = %(doc)s",
    # D-1 pairing: both directions of the OCR-review contradiction
    "UPDATE kb_document SET lifecycle_status = 'ocr_review', status = 'ready' WHERE id = %(doc)s",
    "UPDATE kb_document SET lifecycle_status = 'effective', status = 'ocr_review' "
    "WHERE id = %(doc)s",
    "UPDATE kb_document SET serving = TRUE WHERE id = %(doc)s",
    "UPDATE kb_document SET display_code = 'VB-26-1' WHERE id = %(doc)s",
    "UPDATE kb_faq SET origin_kind = 'HR_LEAD' WHERE id = %(faq)s",
    "UPDATE kb_faq SET source_kind = 'PDF' WHERE id = %(faq)s",
    "UPDATE kb_faq SET removal_code = 'GO' WHERE id = %(faq)s",
    "UPDATE kb_faq SET first_decision = 'published' WHERE id = %(faq)s",
    "UPDATE kb_faq SET cancel_reason_code = 'KHAC' WHERE id = %(faq)s",
    "UPDATE kb_faq SET cancel_note = 'x' WHERE id = %(faq)s",
    "UPDATE kb_faq SET cancel_reason_code = 'THIEU_Y', cancel_by_level = 3 WHERE id = %(faq)s",
    "UPDATE kb_faq SET gate_override = '{\"by\": \"u\", \"at\": \"t\", \"verdict\": {}}' "
    "WHERE id = %(faq)s",
    "UPDATE kb_faq SET gate_override = '{\"by\": \"u\", \"at\": \"t\", \"reason\": \" \", "
    "\"verdict\": {}}' WHERE id = %(faq)s",
    "INSERT INTO kb_cancel_reason (code, label) VALUES ('khac', 'x')",
    "INSERT INTO kb_quality_threshold (metric, period, max_ratio) VALUES ('M1', 'day', 0.2)",
    "INSERT INTO kb_job_run (job, outcome) VALUES ('daily', 'ok')",
])
def test_checks_refuse_what_the_spec_forbids(pg_conn, sql):
    doc = _doc(pg_conn, _collection(pg_conn))
    faq = _faq(pg_conn, doc)
    with pytest.raises(psycopg.errors.CheckViolation):
        pg_conn.execute(sql, {"doc": doc, "faq": faq})
    pg_conn.rollback()


def test_checks_admit_the_valid_shapes(pg_conn):
    doc = _doc(pg_conn, _collection(pg_conn), status="ocr_review")
    faq = _faq(pg_conn, doc, status="rejected")
    pg_conn.execute("UPDATE kb_document SET lifecycle_status = 'ocr_review', "
                    "display_code = 'VB-2026-123456' WHERE id = %s", (doc,))
    pg_conn.execute("UPDATE kb_faq SET cancel_reason_code = 'KHAC', cancel_note = 'lý do', "
                    "cancel_by_level = 2, cancel_stage = 1, first_decision = 'rejected', "
                    "first_decided_at = NOW(), gate_override = %s WHERE id = %s",
                    ('{"by": "u", "at": "t", "reason": "OCR sai", "verdict": {}}', faq))
    pg_conn.rollback()


def test_uploader_levels_columns_exist(pg_conn):
    """T-12 / ADR-0097: the uploader's token levels at upload time (job → document)."""
    rows = _all(pg_conn, "SELECT table_name, data_type FROM information_schema.columns "
                         "WHERE (table_name, column_name) IN (('kb_document', "
                         "'uploader_levels'), ('kb_ingest_job', 'created_by_levels'))")
    assert {(r["table_name"], r["data_type"]) for r in rows} == {
        ("kb_document", "jsonb"), ("kb_ingest_job", "jsonb")}


def test_seeded_catalogues(pg_conn):
    reasons = {r["code"]: r for r in _all(
        pg_conn, "SELECT * FROM kb_cancel_reason WHERE tenant_id IS NULL")}
    assert set(reasons) == {c[0] for c in data.SEED_CANCEL_REASONS}
    assert len(reasons) == 9
    assert not reasons["LOI_OCR"]["counts_for_ai"] and reasons["LOI_OCR"]["ocr_only"]
    assert not reasons["NHAY_CAM"]["counts_for_ai"]
    assert reasons["KHAC"]["requires_note"]
    settings = {r["key"]: r["value"] for r in _all(
        pg_conn, "SELECT key, value FROM kb_lifecycle_setting WHERE tenant_id IS NULL "
                 "AND department_slug IS NULL AND key = ANY(%s)",
        ([k for k, _ in data.SEED_LIFECYCLE_SETTINGS],))}  # v2 keys: test_kb_lifecycle_v2_schema
    assert settings == {"ocr_sla_business_days": 2, "expiry_notice_days": 7,
                        "daily_job_cron": "5 0 * * *",
                        "daily_job_timezone": "Asia/Ho_Chi_Minh"}
    assert _scalar(pg_conn, "SELECT count(*) FROM kb_quality_threshold "
                            "WHERE tenant_id IS NULL") == len(data.SEED_QUALITY_THRESHOLDS)


# ── 3. the 2-level chain ─────────────────────────────────────────────────────


def test_fresh_db_floor_is_the_two_level_chain(pg_conn):
    assert _active_chain(pg_conn) == [("author-review", "kb.author"), ("lead-review", "kb.lead")]
    archived = {r["stage_key"] for r in _all(
        pg_conn, "SELECT stage_key FROM kb_approval_stage WHERE tenant_id IS NULL "
                 "AND status = 'archived'")}
    assert archived == {"draft-review", "director-release"}
    author = _all(pg_conn, "SELECT * FROM kb_approval_stage WHERE tenant_id IS NULL "
                           "AND stage_key = 'author-review'")[0]
    assert (author["ord"], author["granularity"], author["can_edit"], author["sod_mode"]) == (
        10, "per_question", True, "off")


def _legacy_chain(conn) -> tuple[int, dict[str, int]]:
    """Rewind the floor to the v2 3-step seed and add a category override chain."""
    conn.execute("DELETE FROM kb_approval_stage WHERE stage_key = 'author-review'")
    conn.execute("UPDATE kb_approval_stage SET status = 'active', ord = 10 "
                 "WHERE tenant_id IS NULL AND stage_key = 'draft-review'")
    conn.execute("UPDATE kb_approval_stage SET status = 'active', role = 'hr.lead' "
                 "WHERE tenant_id IS NULL AND stage_key IN ('lead-review', 'director-release')")
    cat = _scalar(conn, "INSERT INTO kb_category (tenant_id, slug, label, "
                        "owner_department_slug) VALUES (%s, 'af-docs', 'AF', 'hr') "
                        "RETURNING id", (TENANT,))
    ids = {}
    for key, role, ord_ in (("draft-review", "hr.operator", 1),
                            ("director-release", "hr.approver", 5)):
        ids[key] = _scalar(conn, "INSERT INTO kb_approval_stage (tenant_id, category_id, "
                                 "stage_key, label, role, ord) VALUES (%s, %s, %s, 'L', %s, %s) "
                                 "RETURNING id", (TENANT, cat, key, role, ord_))
    _reset_one_shot(conn)
    return cat, ids


def test_upgraded_db_chains_converge(pg_conn):
    cat, ids = _legacy_chain(pg_conn)
    floor = {r["stage_key"]: r["id"] for r in _all(
        pg_conn, "SELECT id, stage_key FROM kb_approval_stage WHERE tenant_id IS NULL")}
    pg_conn.commit()

    mig.apply_postgres(pg_conn)

    assert _active_chain(pg_conn) == [("author-review", "kb.author"), ("lead-review", "kb.lead")]
    # the category's own draft step is replaced by its OWN author-review at the same ord;
    # its release step is archived ⇒ lead-review comes from the floor.
    assert _active_chain(pg_conn, tenant=TENANT, category=cat) == [("author-review", "kb.author")]
    assert _scalar(pg_conn, "SELECT ord FROM kb_approval_stage WHERE category_id = %s "
                            "AND stage_key = 'author-review'", (cat,)) == 1
    for rid in (floor["director-release"], ids["director-release"], floor["draft-review"],
                ids["draft-review"]):
        assert _row(pg_conn, "kb_approval_stage", rid)["status"] == "archived"  # never deleted
    # converged once: an admin re-activating the release step survives a re-boot
    pg_conn.execute("UPDATE kb_approval_stage SET status = 'active' WHERE id = %s",
                    (floor["director-release"],))
    pg_conn.commit()
    mig.apply_postgres(pg_conn)
    assert _row(pg_conn, "kb_approval_stage", floor["director-release"])["status"] == "active"


def test_legacy_seeder_rerun_does_not_resurrect_the_draft_step(pg_conn):
    from services.runtime.migrations.kb_quality_wave2 import _seed_stages

    assert _seed_stages(pg_conn) == 0
    assert _active_chain(pg_conn) == [("author-review", "kb.author"), ("lead-review", "kb.lead")]


# ── 4. old-shape rows (no mapping, B 2026-10-27) + roles ─────────────────────


def test_applies_twice_over_old_shape_rows_without_rewriting_them(pg_conn):
    """B dropped R-23: the migration must apply cleanly on a DB that still holds
    pre-lifecycle documents / FAQs of every legacy status, and leave them untouched."""
    coll = _collection(pg_conn)
    docs = [_doc(pg_conn, coll, status=s) for s in
            ("ready", "superseded", "archived", "ocr_review", "failed", "processing")]
    faqs = [_faq(pg_conn, docs[0], status=s) for s in
            ("candidate", "published", "rejected", "retracted", "archived", "deleted",
             "changes_requested")]
    stage = _scalar(pg_conn, "SELECT id FROM kb_approval_stage WHERE tenant_id IS NULL "
                             "AND stage_key = 'draft-review'")
    waiting = _faq(pg_conn, docs[0], stage=stage)
    snapshot = lambda: (  # noqa: E731
        _all(pg_conn, "SELECT * FROM kb_document WHERE collection_id = %s ORDER BY id",
             (coll,)),
        _all(pg_conn, "SELECT * FROM kb_faq WHERE source_document_id = %s ORDER BY id",
             (docs[0],)))
    before = snapshot()
    _reset_one_shot(pg_conn)
    pg_conn.commit()
    mig.apply_postgres(pg_conn)
    _reset_one_shot(pg_conn)
    pg_conn.commit()
    mig.apply_postgres(pg_conn)
    assert mig.schema_complete(pg_conn)
    assert snapshot() == before
    row = _row(pg_conn, "kb_document", docs[0])
    assert (row["lifecycle_status"], row["serving"], row["row_version"], row["display_code"],
            row["file_revision"]) == (None, False, 1, None, 1)
    assert _row(pg_conn, "kb_faq", faqs[2])["cancel_reason_code"] is None
    assert _row(pg_conn, "kb_faq", waiting)["approval_stage_id"] == stage   # not moved


def test_a_display_number_is_never_handed_twice(pg_conn):
    coll = _collection(pg_conn)
    a, b = _doc(pg_conn, coll), _doc(pg_conn, coll)
    pg_conn.execute("UPDATE kb_document SET display_code = 'VB-2026-00001' WHERE id = %s",
                    (a,))
    with pytest.raises(psycopg.errors.UniqueViolation):
        pg_conn.execute("UPDATE kb_document SET display_code = 'VB-2026-00001' "
                        "WHERE id = %s", (b,))
    pg_conn.rollback()
    a = _doc(pg_conn, _collection(pg_conn))
    f1, f2 = _faq(pg_conn, a), _faq(pg_conn, a)
    pg_conn.execute("UPDATE kb_faq SET display_seq = 1 WHERE id = %s", (f1,))
    with pytest.raises(psycopg.errors.UniqueViolation):
        pg_conn.execute("UPDATE kb_faq SET display_seq = 1 WHERE id = %s", (f2,))
    pg_conn.rollback()


def test_kb_levels_are_role_identities_with_the_hr_kb_rights(pg_conn):
    from services.api.auth import VALID_ROLES

    assert {"kb.author", "kb.lead"} <= VALID_ROLES
    assert data.LEGACY_ROLE_EQUIVALENTS == {"hr.operator": "kb.author", "hr.lead": "kb.lead"}
    for key in ("kb.admin", "kb.faq.edit"):
        roles = set(_scalar(pg_conn, "SELECT roles FROM rbac_permissions "
                                     "WHERE permission_key = %s", (key,)))
        assert {"kb.author", "kb.lead", "hr.operator", "hr.lead"} <= roles, key
    assert {"kb.author", "kb.lead"} <= set(_scalar(
        pg_conn, "SELECT roles FROM rbac_permissions WHERE permission_key = 'kb.read'"))
