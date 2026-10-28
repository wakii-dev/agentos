"""kb-doc-faq-lifecycle v2 T-13: schema + vocab (R-25 R-36 R-40 R-42 R-53, D-17 D-18 D-19 D-22).

What these tests pin (each goes RED when the thing it guards is removed):

1. the kill-switch tables exist with RLS, every tenant has an ``on`` row, the probe is
   complete and applying twice changes nothing (one ``kb_job_run`` marker);
2. the CHECKs refuse what the spec forbids (off without reason, blank notice, unknown
   state / action, ``HR_GO_LE``, a category without a department) and admit the new
   shapes (``GO_LE``, outcome ``paused``, the ``eval`` department);
3. an UPGRADED database (v1-shape CHECKs + rows) converges: ``HR_GO_LE`` rows rewritten,
   CHECKs re-created from their one writer, golden category → ``eval``, a tenant
   override of an active shared dictionary row → ``rejected`` + note + audit (never
   deleted), the counts journalled; the category CHECK is ``NOT VALID``;
4. the vocabulary (``_kb_vocab``) and the removed membership table.

PG-only (``pg_conn`` = a clone of the migrated template); no SQLite, no mocks.
"""
from __future__ import annotations

import pytest

psycopg = pytest.importorskip("psycopg")

from services.runtime.migrations import _kb_vocab as vocab  # noqa: E402
from services.runtime.migrations import kb_doc_faq_lifecycle as v1  # noqa: E402
from services.runtime.migrations import kb_lifecycle_v2 as mig  # noqa: E402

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


def _condef(conn, name: str) -> str | None:
    return _scalar(conn, "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                         "WHERE conname = %s", (name,))


def _reset_one_shot(conn) -> None:
    conn.execute("DELETE FROM kb_job_run WHERE job = %s", (mig.MIGRATION_JOB,))


def _faq(conn) -> int:
    coll = _scalar(conn, "INSERT INTO kb_collection (tenant_id, name) VALUES (%s, 'v2') "
                         "RETURNING id", (TENANT,))
    doc = _scalar(conn, "INSERT INTO kb_document (collection_id, title, status) "
                        "VALUES (%s, 't', 'ready') RETURNING id", (coll,))
    return _scalar(conn, "INSERT INTO kb_faq (tenant_id, question, answer, "
                         "source_document_id, origin, status) VALUES (%s, 'q', 'a', %s, "
                         "'generated', 'retracted') RETURNING id", (TENANT, doc))


# ── 1. presence + idempotence ────────────────────────────────────────────────


def test_switch_tables_exist_with_rls_and_types(pg_conn):
    for table in mig._NEW_TABLES:
        assert _scalar(pg_conn, "SELECT relrowsecurity FROM pg_class WHERE oid = "
                                "to_regclass(%s)", (table,)), f"{table}: missing or no RLS"
    types = {(r["table_name"], r["column_name"]): r["data_type"] for r in _all(
        pg_conn, "SELECT table_name, column_name, data_type FROM information_schema.columns "
                 "WHERE table_name IN ('kb_chat_switch', 'kb_chat_switch_log')")}
    assert types[("kb_chat_switch", "changed_at")] == "timestamp with time zone"
    assert types[("kb_chat_switch", "row_version")] == "bigint"
    assert types[("kb_chat_switch_log", "created_at")] == "timestamp with time zone"
    assert {c for t, c in types if t == "kb_chat_switch"} == {
        "tenant_id", "state", "message", "contact", "reason", "changed_by", "changed_at",
        "row_version"}
    assert {c for t, c in types if t == "kb_chat_switch_log"} == {
        "id", "tenant_id", "action", "actor", "created_at", "reason", "note"}


def test_every_tenant_has_an_active_switch_row(pg_conn):
    tenants = {r["slug"] for r in _all(pg_conn, "SELECT slug FROM tenants")}
    assert tenants, "the template seeds tenants"
    rows = {r["tenant_id"]: r for r in _all(pg_conn, "SELECT * FROM kb_chat_switch")}
    assert tenants <= set(rows)
    for t in tenants:
        assert rows[t]["state"] == vocab.CHAT_SWITCH_ON
        assert rows[t]["message"] == mig.DEFAULT_PAUSE_MESSAGE
        assert rows[t]["row_version"] == 1


def test_probe_complete_and_apply_twice_changes_nothing(pg_conn):
    assert mig.schema_complete(pg_conn)
    switch = _all(pg_conn, "SELECT * FROM kb_chat_switch ORDER BY tenant_id")
    sets = _all(pg_conn, "SELECT id, key, value FROM kb_lifecycle_setting ORDER BY id")
    _reset_one_shot(pg_conn)
    pg_conn.commit()
    mig.apply_postgres(pg_conn)          # full path: DDL re-issued, one-shot re-run
    mig.apply_postgres(pg_conn)          # probe path
    assert mig.schema_complete(pg_conn)
    assert _all(pg_conn, "SELECT * FROM kb_chat_switch ORDER BY tenant_id") == switch
    assert _all(pg_conn, "SELECT id, key, value FROM kb_lifecycle_setting ORDER BY id") == sets
    assert _scalar(pg_conn, "SELECT count(*) FROM kb_job_run WHERE job = %s",
                   (mig.MIGRATION_JOB,)) == 1


def test_a_db_already_at_v2_gains_the_upload_category_column(pg_conn):
    """S11: kind already had v2 when ``kb_ingest_job.category_id`` was added — the probe
    must see it missing, else the fast path skips the DDL and every upload 500s."""
    pg_conn.execute("ALTER TABLE kb_ingest_job DROP COLUMN category_id")
    pg_conn.commit()
    assert not mig.schema_complete(pg_conn)
    mig.apply_postgres(pg_conn)
    assert mig.schema_complete(pg_conn)
    assert _scalar(pg_conn, "SELECT count(*) FROM information_schema.columns WHERE "
                            "table_name = 'kb_ingest_job' AND column_name = 'category_id'") == 1


def test_a_tenant_without_a_row_is_seeded_and_an_admin_state_is_kept(pg_conn):
    pg_conn.execute("INSERT INTO tenants (slug, display_name) VALUES ('t-new', 'T new')")
    pg_conn.execute("UPDATE kb_chat_switch SET state = 'off', reason = 'sự cố', "
                    "row_version = 2 WHERE tenant_id = %s", (TENANT,))
    pg_conn.commit()
    assert not mig.schema_complete(pg_conn)
    mig.apply_postgres(pg_conn)
    assert mig.schema_complete(pg_conn)
    assert _scalar(pg_conn, "SELECT state FROM kb_chat_switch WHERE tenant_id = 't-new'") \
        == "on"
    kept = _all(pg_conn, "SELECT state, reason, row_version FROM kb_chat_switch "
                         "WHERE tenant_id = %s", (TENANT,))[0]
    assert kept == {"state": "off", "reason": "sự cố", "row_version": 2}


def test_v2_settings_are_seeded_per_department(pg_conn):
    got = {(r["department_slug"], r["key"]): r["value"] for r in _all(
        pg_conn, "SELECT department_slug, key, value FROM kb_lifecycle_setting "
                 "WHERE tenant_id IS NULL")}
    assert got[(None, "faq_review_sla_business_days")] == 2
    assert got[(None, "role_label_author")] == "Nhân viên soạn"
    assert got[(None, "role_label_lead")] == "Trưởng bộ phận"
    assert got[("hr", "role_label_author")] == "NV"
    assert got[("hr", "role_label_lead")] == "HR Lead"


# ── 2. CHECKs ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("sql", [
    "UPDATE kb_chat_switch SET state = 'paused' WHERE tenant_id = %(t)s",
    "UPDATE kb_chat_switch SET state = 'off' WHERE tenant_id = %(t)s",
    "UPDATE kb_chat_switch SET state = 'off', reason = '  ' WHERE tenant_id = %(t)s",
    "UPDATE kb_chat_switch SET message = ' ' WHERE tenant_id = %(t)s",
    "UPDATE kb_chat_switch SET row_version = 0 WHERE tenant_id = %(t)s",
    "UPDATE kb_chat_switch SET reason = repeat('x', 501) WHERE tenant_id = %(t)s",
    "INSERT INTO kb_chat_switch_log (tenant_id, action, actor) VALUES (%(t)s, 'off', 'a')",
    "INSERT INTO kb_chat_switch_log (tenant_id, action, actor) VALUES (%(t)s, 'pause', 'a')",
    "INSERT INTO kb_chat_switch_log (tenant_id, action, actor) VALUES (%(t)s, 'on', ' ')",
    "UPDATE kb_faq SET removal_code = 'HR_GO_LE' WHERE id = %(faq)s",
    "INSERT INTO kb_category (tenant_id, slug, label) VALUES (%(t)s, 'no-dept', 'x')",
    "INSERT INTO kb_category (tenant_id, slug, label, owner_department_slug) "
    "VALUES (%(t)s, 'bad-dept', 'x', 'Phòng HR')",
])
def test_checks_refuse_what_the_spec_forbids(pg_conn, sql):
    faq = _faq(pg_conn)
    with pytest.raises(psycopg.errors.CheckViolation):
        pg_conn.execute(sql, {"t": TENANT, "faq": faq})
    pg_conn.rollback()


def test_checks_admit_the_new_shapes(pg_conn):
    faq = _faq(pg_conn)
    pg_conn.execute("UPDATE kb_faq SET removal_code = 'GO_LE', removal_note = 'lý do' "
                    "WHERE id = %s", (faq,))
    pg_conn.execute("UPDATE kb_chat_switch SET state = 'off', reason = 'sự cố', "
                    "row_version = row_version + 1 WHERE tenant_id = %s", (TENANT,))
    pg_conn.execute("INSERT INTO kb_chat_switch_log (tenant_id, action, actor, reason) "
                    "VALUES (%s, 'off', 'admin', 'sự cố')", (TENANT,))
    pg_conn.execute("INSERT INTO kb_chat_switch_log (tenant_id, action, actor) "
                    "VALUES (%s, 'message', 'admin')", (TENANT,))
    pg_conn.execute("INSERT INTO kb_category (tenant_id, slug, label, owner_department_slug) "
                    "VALUES (%s, 'v2-hr', 'x', 'hr')", (TENANT,))
    pg_conn.execute("INSERT INTO kb_conversation (id, tenant_id, user_sub) "
                    "VALUES ('v2-conv', %s, 'u')", (TENANT,))
    pg_conn.execute("INSERT INTO kb_message (id, conversation_id, tenant_id, role, content, "
                    "outcome) VALUES ('v2-msg', 'v2-conv', %s, 'user', 'q', 'paused')",
                    (TENANT,))
    pg_conn.rollback()


def test_category_check_is_required_and_not_valid(pg_conn):
    d = _condef(pg_conn, "kb_category_owner_department_chk")
    assert d and "IS NOT NULL" in d and "IS NULL OR" not in d and "NOT VALID" in d
    assert _scalar(pg_conn, "SELECT convalidated FROM pg_constraint WHERE conname = "
                            "'kb_category_owner_department_chk'") is False


# ── 3. upgrade path ──────────────────────────────────────────────────────────


def _make_v1_shape(conn) -> dict:
    """Turn the clone back into a database v1 left behind (old CHECKs + rows)."""
    old_removal = tuple(c if c != "GO_LE" else "HR_GO_LE" for c in vocab.FAQ_REMOVAL_CODES)
    old_outcomes = tuple(o for o in vocab.HARDENING_TURN_OUTCOMES if o != "paused")
    conn.execute("ALTER TABLE kb_faq DROP CONSTRAINT kb_faq_removal_code_chk")
    conn.execute("ALTER TABLE kb_faq ADD CONSTRAINT kb_faq_removal_code_chk CHECK "
                 "(removal_code IS NULL OR removal_code IN ("
                 + ", ".join(f"'{c}'" for c in old_removal) + "))")
    conn.execute("ALTER TABLE kb_message DROP CONSTRAINT kb_message_outcome_chk")
    conn.execute("ALTER TABLE kb_message ADD CONSTRAINT kb_message_outcome_chk CHECK "
                 "(outcome IS NULL OR (role = 'user' AND outcome IN ("
                 + ", ".join(f"'{o}'" for o in old_outcomes) + ")))")
    conn.execute("ALTER TABLE kb_category DROP CONSTRAINT kb_category_owner_department_chk")
    conn.execute("ALTER TABLE kb_category ADD CONSTRAINT kb_category_owner_department_chk "
                 "CHECK (owner_department_slug IS NULL OR owner_department_slug ~ "
                 "'^[a-z0-9]+(-[a-z0-9]+)*$')")
    faq = _faq(conn)
    conn.execute("UPDATE kb_faq SET removal_code = 'HR_GO_LE' WHERE id = %s", (faq,))
    conn.execute("INSERT INTO kb_gate_log (tenant_id, subject_kind, subject_id, decision, "
                 "reason_code) VALUES (%s, 'faq', %s, 'retracted', 'HR_GO_LE')", (TENANT, faq))
    golden = _scalar(conn, "INSERT INTO kb_category (tenant_id, slug, label) VALUES "
                           "(%s, %s, 'golden') RETURNING id", (TENANT, vocab.EVAL_CATEGORY_SLUG))
    conn.execute("INSERT INTO kb_category (tenant_id, slug, label) "
                 "VALUES (%s, 'legacy-none', 'x')", (TENANT,))
    conn.execute("INSERT INTO kb_shorthand (tenant_id, term, expansion, kind, status, source) "
                 "VALUES (NULL, 'v2zz', 'shared meaning', 'abbreviation', 'active', 'seed')")
    over = _scalar(conn, "INSERT INTO kb_shorthand (tenant_id, term, expansion, kind, status, "
                         "source) VALUES (%s, 'v2zz', 'tenant meaning', 'abbreviation', "
                         "'active', 'admin') RETURNING id", (TENANT,))
    prop = _scalar(conn, "INSERT INTO kb_shorthand (tenant_id, term, expansion, kind, status, "
                         "source) VALUES ('longchau', 'v2zz', 'proposal', 'abbreviation', "
                         "'proposed', 'admin') RETURNING id")
    _reset_one_shot(conn)
    conn.commit()
    return {"faq": faq, "golden": golden, "override": over, "proposed": prop}


def test_upgraded_db_converges_and_reapplies_cleanly(pg_conn):
    ids = _make_v1_shape(pg_conn)
    assert not mig.schema_complete(pg_conn)
    mig.apply_postgres(pg_conn)
    mig.apply_postgres(pg_conn)
    assert mig.schema_complete(pg_conn)
    # R-36: rows rewritten, CHECK re-created from the v1 writer's vocabulary
    assert _scalar(pg_conn, "SELECT removal_code FROM kb_faq WHERE id = %s",
                   (ids["faq"],)) == "GO_LE"
    assert _scalar(pg_conn, "SELECT count(*) FROM kb_gate_log WHERE reason_code = "
                            "'HR_GO_LE'") == 0
    assert vocab.constraint_admits(pg_conn, "kb_faq_removal_code_chk",
                                   vocab.FAQ_REMOVAL_CODES) == []
    assert "HR_GO_LE" not in _condef(pg_conn, "kb_faq_removal_code_chk")
    # R-40: paused admitted
    assert vocab.constraint_admits(pg_conn, "kb_message_outcome_chk", ("paused",)) == []
    # D-17: golden → eval; required CHECK, NOT VALID (the legacy row is not scanned)
    assert _scalar(pg_conn, "SELECT owner_department_slug FROM kb_category WHERE id = %s",
                   (ids["golden"],)) == vocab.EVAL_DEPARTMENT
    assert "IS NULL OR" not in _condef(pg_conn, "kb_category_owner_department_chk")
    # ADR-0098 §5: the active override is retired (kept), the proposal untouched
    over = _all(pg_conn, "SELECT status, note FROM kb_shorthand WHERE id = %s",
                (ids["override"],))[0]
    assert over["status"] == "rejected" and mig.OVERRIDE_NOTE in over["note"]
    assert _scalar(pg_conn, "SELECT status FROM kb_shorthand WHERE id = %s",
                   (ids["proposed"],)) == "proposed"
    assert _scalar(pg_conn, "SELECT count(*) FROM audit_events WHERE event_type = %s "
                            "AND actor = %s AND tenant_id = %s",
                   (mig.AUDIT_SHORTHAND_REVIEW, mig.MIGRATION_JOB, TENANT)) == 1
    # the counts are journalled once
    runs = _all(pg_conn, "SELECT detail FROM kb_job_run WHERE job = %s", (mig.MIGRATION_JOB,))
    assert len(runs) == 1
    detail = runs[0]["detail"]
    assert detail["faq_go_le"] == 1 and detail["gate_log_go_le"] == 1
    assert detail["outcome_chk"] == 1 and detail["eval_category_assigned"] == 1
    assert detail["shorthand_overrides_retired"] == 1
    assert detail["categories_without_department"] >= 1
    assert "synonym_sets_over_max" in detail


# ── 4. vocabulary + removed table ────────────────────────────────────────────


def test_vocabulary():
    assert vocab.REMOVAL_LEAD_SINGLE == "GO_LE"
    assert "HR_GO_LE" not in vocab.FAQ_REMOVAL_CODES
    assert "paused" in vocab.HARDENING_TURN_OUTCOMES
    assert vocab.CANCEL_BY_CODES == {1: "AUTHOR", 2: "LEAD"}
    assert vocab.CANCEL_LEVEL_CODES == {1: "CAP_1", 2: "CAP_2"}
    assert set(vocab.CANCEL_BY_CODES) == set(vocab.APPROVAL_LEVELS)
    assert vocab.CHAT_SWITCH_STATES == ("on", "off")
    assert vocab.CHAT_SWITCH_LOG_ACTIONS == ("off", "on", "message")
    from services.runtime.ai.eval.kb_faq_golden_run import EVAL_PREFIX

    assert vocab.EVAL_CATEGORY_SLUG == EVAL_PREFIX


def test_the_membership_table_is_no_longer_created(pg_conn):
    assert "kb_department_member" not in v1._NEW_TABLES
    assert _scalar(pg_conn, "SELECT to_regclass('public.kb_department_member')") is None
