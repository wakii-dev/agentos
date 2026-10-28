"""kb-v2-port T-2 (R-19, R-26): the 11 v2 KB migrations + ``tenants.parent_slug``.

What these tests pin (each goes RED when the thing it guards is removed):

1. every v2-only table and every Δ column the v2→v3 data diff lists exists on a migrated
   database (``docs/_handoff/kb-v2-v3-diff-data.md`` §a) — drop one of the eleven steps
   from ``migrations._apply_all`` and the template rebuild loses its objects;
2. the post-migrate canary (``assert_required_schema``) fails LOUD on a missing KB
   object and on a CHECK narrower than its final vocabulary;
3. ONE final writer per widened CHECK (spec R-26): structurally (only the owning module
   writes the constraint) and live (the definition admits the whole vocabulary);
4. the two verify-only waves (governance-wave-4, faq-delete-wave-4) fail loud;
5. the behaviours the schema itself enforces: FRT parent (self-parent / unknown parent
   refused, one-shot seed that never re-parents an admin edit), per-chain approval keys,
   role-id / sod_mode CHECKs, shorthand fail-loud expansion, soft-delete vocabularies.

PG-only (``pg_conn`` = a clone of the migrated template); no SQLite, no mocks.
"""
from __future__ import annotations

import pathlib
import re

import pytest

psycopg = pytest.importorskip("psycopg")

_MIGRATIONS = pathlib.Path(__file__).resolve().parents[1] / "runtime" / "migrations"

#: The six v2-only tables (+ the table-row child) — diff-data §a "v2-only".
V2_ONLY_TABLES = (
    "kb_approval_stage", "kb_category", "kb_category_suggestion", "kb_faq_variant",
    "kb_shorthand", "kb_table", "kb_table_row",
)

#: The Δ columns on the shared tables — diff-data §a, column for column.
V2_DELTA_COLUMNS = {
    "kb_document": ("provenance", "allow_download", "external_url", "category_id",
                    "quality_flags", "broken_space_ratio"),
    "kb_faq": ("review_note", "approval_stage_id", "section_ord", "source_unanswered_id",
               "near_dup_of", "near_dup_score", "needs_dup_review"),
    "kb_intent_example": ("text_folded", "embedding_folded"),
    "kb_message": ("feedback_reason", "outcome", "outcome_reason", "next_step",
                   "category_id", "department_codes"),
    "kb_unanswered": ("category_id",),
    "kb_gate_log": ("approval_stage_id", "actor_role"),
    "tenants": ("parent_slug",),
}

#: v2 column types for the Δ columns (``information_schema.columns.data_type``).
V2_DELTA_TYPES = {
    ("kb_document", "allow_download"): "boolean",
    ("kb_document", "quality_flags"): "jsonb",
    ("kb_document", "broken_space_ratio"): "real",
    ("kb_faq", "needs_dup_review"): "boolean",
    ("kb_faq", "near_dup_score"): "real",
    ("kb_intent_example", "embedding_folded"): "USER-DEFINED",
    ("kb_message", "next_step"): "jsonb",
    ("kb_message", "department_codes"): "ARRAY",
    ("kb_gate_log", "actor_role"): "text",
}


def _scalar(conn, sql: str, params=()):
    with conn.cursor() as cur:
        cur.execute(sql, params)
        row = cur.fetchone()
    if row is None:
        return None
    return next(iter(row.values())) if isinstance(row, dict) else row[0]


def _columns(conn, table: str) -> dict[str, str]:
    with conn.cursor() as cur:
        cur.execute("SELECT column_name, data_type FROM information_schema.columns "
                    "WHERE table_schema = 'public' AND table_name = %s", (table,))
        return {r["column_name"]: r["data_type"] for r in cur.fetchall()}


def _condef(conn, name: str) -> str | None:
    return _scalar(conn, "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                         "WHERE conname = %s", (name,))


# ── 1. presence ──────────────────────────────────────────────────────────────


def test_v2_only_tables_exist_with_rls(pg_conn):
    for table in V2_ONLY_TABLES:
        assert _scalar(pg_conn, "SELECT to_regclass(%s) IS NOT NULL", (table,)), table
        assert _scalar(pg_conn, "SELECT relrowsecurity FROM pg_class WHERE oid = "
                                "to_regclass(%s)", (table,)), f"{table}: RLS not enabled"


def test_v2_delta_columns_exist_with_v2_types(pg_conn):
    for table, columns in V2_DELTA_COLUMNS.items():
        have = _columns(pg_conn, table)
        missing = [c for c in columns if c not in have]
        assert not missing, f"{table} lacks {missing}"
    for (table, column), dtype in V2_DELTA_TYPES.items():
        assert _columns(pg_conn, table)[column] == dtype, (table, column)


def test_timestamps_are_timestamptz(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute("SELECT table_name, column_name, data_type FROM information_schema.columns"
                    " WHERE table_schema = 'public' AND table_name = ANY(%s)"
                    " AND column_name IN ('created_at', 'updated_at')",
                    (list(V2_ONLY_TABLES),))
        rows = cur.fetchall()
    assert rows
    assert {r["data_type"] for r in rows} == {"timestamp with time zone"}


def test_kb_steps_registered_in_v2_order():
    from services.runtime import migrations
    import inspect

    body = inspect.getsource(migrations._apply_all)
    order = ["kb_shorthand", "kb_feedback_wave", "kb_quality_wave2", "kb_harness_hardening",
             "kb_table", "kb_intent_folded", "kb_governance_wave3", "kb_governance_wave4",
             "kb_faq_delete_wave4", "kb_shorthand_group", "kb_category_wave4",
             "kb_chunk_status", "kb_retire_status"]
    positions = [body.index(f"_apply_{name}_postgres(conn)") for name in order]
    assert positions == sorted(positions), "KB steps must run in the v2 order"
    # AFTER the KB layer, rbac_permissions and tenants they depend on.
    for dep in ("_apply_knowledge_layer_postgres(conn)", "_apply_rbac_permissions_postgres(conn)",
                "_apply_tenants_postgres(conn)"):
        assert body.index(dep) < positions[0], dep


# ── 2. canary ────────────────────────────────────────────────────────────────


def test_schema_canary_passes_on_a_complete_schema(pg_conn):
    from services.runtime import migrations

    migrations.assert_required_schema(pg_conn)


def test_schema_canary_fails_loud_on_missing_kb_layer_table(pg_conn):
    from services.runtime import migrations

    pg_conn.execute("DROP TABLE kb_table_row")
    with pytest.raises(RuntimeError, match="kb_table_row"):
        migrations.assert_required_schema(pg_conn)
    pg_conn.rollback()


def test_schema_canary_fails_loud_on_missing_standalone_column(pg_conn):
    from services.runtime import migrations

    pg_conn.execute("ALTER TABLE tenants DROP COLUMN parent_slug")
    with pytest.raises(RuntimeError, match="tenants.parent_slug"):
        migrations.assert_required_schema(pg_conn)
    pg_conn.rollback()


def test_schema_canary_fails_loud_on_a_narrowed_final_check(pg_conn):
    from services.runtime import migrations

    pg_conn.execute("ALTER TABLE kb_gate_log DROP CONSTRAINT kb_gate_log_decision_chk")
    pg_conn.execute("ALTER TABLE kb_gate_log ADD CONSTRAINT kb_gate_log_decision_chk "
                    "CHECK (decision IN ('published', 'rejected'))")
    with pytest.raises(RuntimeError, match="kb_gate_log_decision_chk admits"):
        migrations.assert_required_schema(pg_conn)
    pg_conn.rollback()


# ── 3. one final writer per widened CHECK ────────────────────────────────────


def _writers(name: str) -> set[str]:
    """Migration modules that ADD the named constraint (``_check(..., "<name>", ...)`` or
    a literal ``ADD CONSTRAINT <name>``)."""
    pat = re.compile(rf'_check\(\s*[^,]+,\s*"{name}"|ADD CONSTRAINT {name}\b')
    return {p.stem for p in _MIGRATIONS.glob("*.py") if pat.search(p.read_text("utf-8"))}


def test_each_widened_check_has_exactly_one_writer():
    from services.runtime.migrations._kb_vocab import FINAL_CHECKS

    for name, (_t, _c, writer, _v) in FINAL_CHECKS.items():
        assert _writers(name) == {writer}, f"{name}: writers {_writers(name)} != {{{writer}}}"


def test_final_checks_admit_the_whole_vocabulary(pg_conn):
    from services.runtime.migrations._kb_vocab import FINAL_CHECKS, constraint_admits

    for name, (table, column, _w, vocab) in FINAL_CHECKS.items():
        assert constraint_admits(pg_conn, name, vocab) == [], name
        assert column in _columns(pg_conn, table)
    # the inline auto-named forms the writers replace are gone
    for stale in ("kb_faq_status_check", "kb_faq_revision_status_check",
                  "kb_gate_log_decision_check", "kb_applicability_subject_kind_check",
                  "kb_gate_log_subject_kind_check"):
        assert _condef(pg_conn, stale) is None, stale


def test_wave_constants_keep_the_v2_import_surface():
    from services.runtime.migrations import (
        kb_faq_delete_wave4 as fd,
        kb_feedback_wave as fw,
        kb_governance_wave4 as g4,
        kb_harness_hardening as hh,
        kb_quality_wave2 as q2,
        knowledge_policy_kb as kp,
    )

    assert "deleted" not in fw.FAQ_STATUSES  # stores validate against this one
    assert fd.STATUS_DELETED in fd.FAQ_STATUSES_WITH_DELETE
    assert set(g4.DOC_LIFECYCLE_DECISIONS) <= set(g4.WAVE4_GATE_DECISIONS)
    assert set(q2.WAVE2_GATE_DECISIONS) <= set(fd.GATE_DECISIONS_WITH_DELETE)
    assert hh.INFRA_ERROR in hh.HARDENING_VERDICTS and "aborted" in q2.TURN_OUTCOMES
    assert set(q2.WAVE2_DOC_STATUSES) == set(kp.DOC_STATUSES) | {"incomplete", "link_only"}


# ── 4. verify-only waves fail loud ───────────────────────────────────────────


def test_governance_wave4_fails_loud_when_doc_verbs_not_admitted(pg_conn):
    from services.runtime.migrations import kb_governance_wave4

    kb_governance_wave4.apply_postgres(pg_conn)  # complete schema ⇒ no-op
    pg_conn.execute("ALTER TABLE kb_gate_log DROP CONSTRAINT kb_gate_log_decision_chk")
    pg_conn.execute("ALTER TABLE kb_gate_log ADD CONSTRAINT kb_gate_log_decision_chk "
                    "CHECK (decision IN ('published'))")
    with pytest.raises(RuntimeError, match="recategorized"):
        kb_governance_wave4.apply_postgres(pg_conn)
    pg_conn.rollback()


def test_faq_delete_wave4_fails_loud_when_deleted_not_admitted(pg_conn):
    from services.runtime.migrations import kb_faq_delete_wave4

    kb_faq_delete_wave4.apply_postgres(pg_conn)
    pg_conn.execute("ALTER TABLE kb_faq DROP CONSTRAINT kb_faq_status_chk")
    pg_conn.execute("ALTER TABLE kb_faq ADD CONSTRAINT kb_faq_status_chk "
                    "CHECK (status IN ('candidate', 'published'))")
    with pytest.raises(RuntimeError, match="kb_faq_status_chk:deleted"):
        kb_faq_delete_wave4.apply_postgres(pg_conn)
    pg_conn.rollback()


# ── 5. behaviour the schema enforces ─────────────────────────────────────────


def test_parent_slug_seed_and_constraints(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute("SELECT slug, parent_slug FROM tenants WHERE slug IN "
                    "('frt', 'fptshop', 'long_chau') ORDER BY slug")
        assert {r["slug"]: r["parent_slug"] for r in cur.fetchall()} == {
            "fptshop": "frt", "frt": None, "long_chau": "frt"}
    with pytest.raises(psycopg.errors.CheckViolation):
        pg_conn.execute("UPDATE tenants SET parent_slug = slug WHERE slug = 'frt'")
    pg_conn.rollback()
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        pg_conn.execute("UPDATE tenants SET parent_slug = 'no_such_tenant' "
                        "WHERE slug = 'fptshop'")
    pg_conn.rollback()


def test_parent_slug_seed_never_overrides_an_admin_unparent(pg_conn):
    from services.runtime.migrations import tenants

    pg_conn.execute("UPDATE tenants SET parent_slug = NULL WHERE slug = 'fptshop'")
    pg_conn.commit()
    tenants.apply_postgres(pg_conn)
    tenants.apply_postgres(pg_conn)
    assert _scalar(pg_conn, "SELECT parent_slug FROM tenants WHERE slug = 'fptshop'") is None


def test_approval_chain_keys_are_per_category(pg_conn):
    pg_conn.execute("SELECT set_config('app.tenant', 'fptshop', false)")
    cat = [_scalar(pg_conn, "INSERT INTO kb_category (tenant_id, slug, label, "
                            "owner_department_slug) VALUES ('fptshop', %s, %s, 'hr') "
                            "RETURNING id", (s, s))
           for s in ("cat-a", "cat-b")]
    for cid in cat:  # two chains may each own a draft-review at ord 10 (R-13)
        pg_conn.execute("INSERT INTO kb_approval_stage (tenant_id, category_id, stage_key, "
                        "label, role, ord) VALUES ('fptshop', %s, 'draft-review', 'L', "
                        "'hr.operator', 10)", (cid,))
    with pytest.raises(psycopg.errors.UniqueViolation):
        pg_conn.execute("INSERT INTO kb_approval_stage (tenant_id, category_id, stage_key, "
                        "label, role, ord) VALUES ('fptshop', %s, 'draft-review', 'L', "
                        "'hr.operator', 20)", (cat[0],))
    pg_conn.rollback()


def test_approval_stage_role_and_sod_checks(pg_conn):
    from services.runtime.migrations.kb_governance_wave3 import SOD_OFF

    default = _scalar(pg_conn, "SELECT column_default FROM information_schema.columns "
                               "WHERE table_name = 'kb_approval_stage' "
                               "AND column_name = 'sod_mode'")
    assert default == f"'{SOD_OFF}'::text"
    # the seeded shared chain, converged to 2 levels (kb-doc-faq-lifecycle D-3)
    assert _scalar(pg_conn, "SELECT count(*) FROM kb_approval_stage "
                            "WHERE tenant_id IS NULL AND status = 'active'") == 2
    for bad in ("role = 'Trưởng phòng HR'", "sod_mode = 'sometimes'"):
        with pytest.raises(psycopg.errors.CheckViolation):
            pg_conn.execute(f"UPDATE kb_approval_stage SET {bad} WHERE tenant_id IS NULL")
        pg_conn.rollback()


def test_shorthand_active_row_needs_expansion_and_seed_matches_code(pg_conn):
    from services.runtime.ai.kb_query_norm import SHORTHAND

    seeded = _scalar(pg_conn, "SELECT count(*) FROM kb_shorthand WHERE tenant_id IS NULL "
                              "AND source = 'seed' AND kind = 'abbreviation'")
    assert seeded == len(SHORTHAND)
    with pytest.raises(psycopg.errors.CheckViolation):
        pg_conn.execute("INSERT INTO kb_shorthand (tenant_id, term, expansion, status) "
                        "VALUES (NULL, 'zzq', '', 'active')")
    pg_conn.rollback()


def test_soft_delete_and_infra_error_vocabularies_are_writable(pg_conn):
    for table, column, value in (("kb_faq", "status", "deleted"),
                                 ("kb_gate_log", "decision", "recategorized"),
                                 ("kb_message", "verdict", "infra_error"),
                                 ("kb_document", "status", "link_only")):
        definition = _condef(pg_conn, {"kb_faq": "kb_faq_status_chk",
                                       "kb_gate_log": "kb_gate_log_decision_chk",
                                       "kb_message": "kb_message_verdict_check",
                                       "kb_document": "kb_document_status_chk"}[table])
        assert f"'{value}'" in definition, (table, column, value)
    assert "'infra_error'" in _condef(pg_conn, "kb_message_outcome_chk")
    assert "'table'" in _condef(pg_conn, "kb_applicability_subject_kind_chk")
