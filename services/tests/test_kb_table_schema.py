"""T-5 of ``docs/specs/kb-harness-wave-3.html`` — the ``kb_table`` migration (R-1).

Runs on REAL PostgreSQL (the autouse per-test clone of the migrated template), so every
assertion below executes against the DDL a boot produces: the CHECK vocabularies, the
FK delete action, the NULL-safe uniqueness and the RLS shape are enforced by Postgres,
not by a Python guard a route could skip.

Red-when-removed map:

* ``TestIdempotent`` — applying twice is a no-op and :func:`schema_complete` is HONEST
  (a false positive would skip the DDL forever). Covers the stage-1 exit gate
  "migration apply 2 lần không lỗi + ``schema_complete()`` true".
* ``TestApplicabilityWidened`` — the inline ``('document','faq','fact')`` CHECK is
  REPLACED. Revert it and every ``subject_kind='table'`` row is rejected forever, i.e.
  tables silently lose scope while ``kb_fact`` keeps it.
* ``TestTableVocabulary`` — one status vocabulary shared with
  :mod:`knowledge.table_verify`, the quarantine-reason PAIRING, the generic
  ``table_key`` rule (§3.2), and ``archived`` as the soft-delete.
* ``TestRowShape`` — verbatim ``value_text``, ``NUMERIC`` ``value_num``, the
  ``jsonb_path_ops`` coordinate index, CASCADE.
* ``TestNullSafeUniqueness`` — a table whose ``section_id`` pointer was degraded
  (R-23) must not accumulate unlimited duplicate rows.
* ``TestRls`` / ``TestTimestamps`` — the floor under the read predicate, and §5
  TIMESTAMPTZ.
* ``TestRewoundOldDb`` — a pre-wave DB is detected as incomplete rather than erroring.
"""
from __future__ import annotations

import psycopg
import pytest

from services.api._kb_db import kb_connection
from services.runtime.knowledge import table_verify as tv
from services.runtime.migrations import kb_table as migration

TENANT = "fptshop"


# ── helpers ──────────────────────────────────────────────────────────────────


def _rows(sql: str, params: tuple = ()) -> list[dict]:
    """Catalog/DDL read on a FRESH pooled connection. Catalog state is committed by
    the migration, so it is visible from anywhere."""
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def _rows_on(conn, sql: str, params: tuple = ()) -> list[dict]:
    """DATA read on the CALLER's connection.

    Required wherever a test inserts and then reads back: the helpers below do not
    commit, so a second pooled connection cannot see those rows — and an assertion
    like ``== []`` would pass for the wrong reason.
    """
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def _one(sql: str, params: tuple = ()) -> dict:
    rows = _rows(sql, params)
    assert rows, f"expected a row for: {sql}"
    return rows[0]


def _constraint_def(conn, name: str) -> str:
    with conn.cursor() as cur:
        cur.execute("SELECT pg_get_constraintdef(oid) AS def FROM pg_constraint "
                    "WHERE conname = %s", (name,))
        row = cur.fetchone()
    assert row, f"missing constraint {name}"
    return str(row["def"])


def _insert_table(conn, **cols) -> int:
    """Insert straight into ``kb_table`` so Postgres (not the Python gate) answers."""
    cols = {"tenant_id": TENANT, "table_key": "tbl_rate", "title": "Mức",
            "source_hash": "h", **cols}
    with conn.cursor() as cur:
        cur.execute(
            f"INSERT INTO kb_table ({', '.join(cols)}) "
            f"VALUES ({', '.join(['%s'] * len(cols))}) RETURNING id",
            tuple(cols.values()))
        return int(cur.fetchone()["id"])


def _insert_row(conn, table_id: int, **cols) -> int:
    cols = {"table_id": table_id, "tenant_id": TENANT, "keys": '{"cap":"Cấp 4"}',
            "keys_folded": '{"cap":"cap 4"}', "value_text": "200.000",
            "evidence_span": "Cấp 4 … 200.000", "row_ord": 0, **cols}
    with conn.cursor() as cur:
        cur.execute(
            f"INSERT INTO kb_table_row ({', '.join(cols)}) "
            f"VALUES ({', '.join(['%s'] * len(cols))}) RETURNING id",
            tuple(cols.values()))
        return int(cur.fetchone()["id"])


# ── tests ────────────────────────────────────────────────────────────────────


class TestIdempotent:
    """§5.3 idempotent — and this module runs on EVERY ``Store()`` construction."""

    def test_apply_twice_changes_nothing(self):
        with kb_connection() as conn:
            migration.apply_postgres(conn)
            migration.apply_postgres(conn)
            tables = {r["table_name"] for r in _rows(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'public' AND table_name = ANY(%s)",
                (list(migration._EXPECTED_TABLES),))}
            constraints = {r["conname"] for r in _rows(
                "SELECT conname FROM pg_constraint WHERE contype = 'c' "
                "AND conname = ANY(%s)",
                (list(migration._EXPECTED_CONSTRAINTS),))}
            indexes = {r["indexname"] for r in _rows(
                "SELECT indexname FROM pg_indexes WHERE schemaname = 'public' "
                "AND indexname = ANY(%s)", (list(migration._EXPECTED_INDEXES),))}
        assert tables == set(migration._EXPECTED_TABLES)
        assert constraints == set(migration._EXPECTED_CONSTRAINTS)
        assert indexes == set(migration._EXPECTED_INDEXES)

    def test_schema_complete_is_true_on_a_migrated_db(self):
        """The gate must be HONEST: a false positive skips the DDL forever, a false
        negative re-issues AccessExclusiveLock DDL on every pod boot."""
        with kb_connection() as conn:
            assert migration.schema_complete(conn) is True

    def test_the_probe_lists_cover_every_object_the_ddl_creates(self):
        """Not three lists that can drift from the statements."""
        ddl = " ".join([*migration._applicability_ddl(), *migration._table_ddl(),
                        *migration._table_row_ddl()])
        for name in (*migration._EXPECTED_CONSTRAINTS, *migration._EXPECTED_INDEXES):
            assert name in ddl, name
        for table in migration._EXPECTED_TABLES:
            assert f"CREATE TABLE IF NOT EXISTS {table}" in ddl, table


class TestApplicabilityWidened:
    """Scope goes through the EXISTING table — the only schema cost is one more value
    in a vocabulary that was created inline and can never be widened in place."""

    def test_the_stale_inline_check_is_gone(self):
        assert _rows("SELECT 1 FROM pg_constraint WHERE conname = %s",
                     (migration._STALE_APPLICABILITY_CHK,)) == []

    def test_the_named_check_admits_table_and_keeps_the_other_three(self):
        with kb_connection() as conn:
            definition = _constraint_def(conn, "kb_applicability_subject_kind_chk")
        for kind in migration.APPLICABILITY_SUBJECT_KINDS:
            assert f"'{kind}'" in definition, kind

    def test_a_table_applicability_row_is_accepted(self):
        with kb_connection() as conn:
            table_id = _insert_table(conn)
            with conn.cursor() as cur:
                cur.execute("INSERT INTO kb_scope (tenant_id, business_unit, label) "
                            "VALUES (%s, 'dien_may', 'Điện máy') "
                            "ON CONFLICT (coalesce(tenant_id, ''), "
                            "coalesce(business_unit, '')) DO UPDATE "
                            "SET label = EXCLUDED.label RETURNING id", (TENANT,))
                scope_id = int(dict(cur.fetchone())["id"])
                cur.execute(
                    "INSERT INTO kb_applicability (subject_kind, subject_id, scope_id,"
                    " tenant_id) VALUES ('table', %s, %s, %s) RETURNING subject_kind",
                    (table_id, scope_id, TENANT))
                assert dict(cur.fetchone())["subject_kind"] == "table"

    def test_an_unknown_subject_kind_is_still_rejected(self):
        """Widening must not open the column to anything."""
        with kb_connection() as conn:
            with conn.cursor() as cur, pytest.raises(psycopg.errors.CheckViolation):
                cur.execute(
                    "INSERT INTO kb_applicability (subject_kind, subject_id, scope_id,"
                    " tenant_id) VALUES ('grid', 1, 1, %s)", (TENANT,))
            conn.rollback()


class TestTableVocabulary:
    """One vocabulary, declared in :mod:`knowledge.table_verify` and enforced here."""

    def test_the_status_check_is_exactly_the_gates_vocabulary(self):
        with kb_connection() as conn:
            definition = _constraint_def(conn, "kb_table_status_chk")
        for status in tv.TABLE_STATUSES:
            assert f"'{status}'" in definition, status

    def test_archived_is_available_so_nothing_is_ever_hard_deleted(self):
        """Soft-delete (§5.3): the unit that is retired is the TABLE."""
        assert tv.STATUS_ARCHIVED in tv.TABLE_STATUSES
        with kb_connection() as conn:
            assert _insert_table(conn, status="archived") > 0

    def test_a_status_the_gate_cannot_produce_is_rejected(self):
        with kb_connection() as conn:
            with conn.cursor() as cur, pytest.raises(psycopg.errors.CheckViolation):
                cur.execute("INSERT INTO kb_table (tenant_id, table_key, title, "
                            "source_hash, status) VALUES (%s, 'tbl_x', 't', 'h', "
                            "'approved')", (TENANT,))
            conn.rollback()

    def test_quarantined_requires_a_reason_and_a_reason_requires_quarantined(self):
        """The pairing is what makes the HITL worklist answerable: "why?" always has
        an answer, and a reason can never sit on a row that is being served."""
        with kb_connection() as conn:
            for cols in ({"status": "quarantined"},
                         {"status": "published",
                          "quarantine_reason": tv.REASON_DUPLICATE_RUN}):
                with pytest.raises(psycopg.errors.CheckViolation):
                    _insert_table(conn, **cols)
                conn.rollback()
            assert _insert_table(conn, status="quarantined",
                                 quarantine_reason=tv.REASON_NOISE_TOKEN) > 0

    def test_the_reason_vocabulary_is_the_gates_rules_and_not_free_text(self):
        with kb_connection() as conn:
            definition = _constraint_def(conn, "kb_table_quarantine_reason_chk")
            for reason in tv.QUARANTINE_REASONS:
                assert f"'{reason}'" in definition, reason
            with pytest.raises(psycopg.errors.CheckViolation):
                _insert_table(conn, status="quarantined",
                              quarantine_reason="looked wrong to me")
            conn.rollback()

    @pytest.mark.parametrize("key", ["Mức công tác phí", "tbl rate", "TBL_RATE",
                                     "cong_tac_phi_2026!"])
    def test_a_table_key_must_be_a_folded_machine_identifier(self, key):
        """§3.2: ``table_key`` is DATA and generic. A Vietnamese title pasted in would
        make the unique index case- and diacritic-sensitive."""
        with kb_connection() as conn:
            with pytest.raises(psycopg.errors.CheckViolation):
                _insert_table(conn, table_key=key)
            conn.rollback()

    def test_a_generic_key_is_accepted(self):
        with kb_connection() as conn:
            for key in ("tbl_rate", "tbl_rate.v2", "tbl-rate-02"):
                assert _insert_table(conn, table_key=key) > 0


class TestRowShape:
    """``kb_table_row`` is the layer a tool reads a number out of (T-14)."""

    def test_value_text_is_verbatim_and_value_num_is_numeric(self):
        with kb_connection() as conn:
            table_id = _insert_table(conn)
            _insert_row(conn, table_id, value_text="200.000", value_num=200000)
            row = _rows_on(conn, "SELECT value_text, value_num FROM kb_table_row "
                                 "WHERE table_id = %s", (table_id,))[0]
        assert row["value_text"] == "200.000", "the source's own characters"
        assert int(row["value_num"]) == 200000
        column = _one("SELECT data_type FROM information_schema.columns "
                      "WHERE table_name = 'kb_table_row' AND column_name = 'value_num'")
        assert column["data_type"] == "numeric", "money must not go through a float"

    def test_an_empty_value_is_refused(self):
        """A row with no value could only ever ground nothing while still occupying a
        lookup hit — it is a parse artefact, not data."""
        with kb_connection() as conn:
            table_id = _insert_table(conn)
            with pytest.raises(psycopg.errors.CheckViolation):
                _insert_row(conn, table_id, value_text="   ")
            conn.rollback()

    def test_the_coordinate_index_is_a_jsonb_path_ops_gin(self):
        index = _one("SELECT indexdef FROM pg_indexes "
                     "WHERE indexname = 'kb_table_row_keys_gin'")
        assert "gin" in index["indexdef"].lower()
        assert "jsonb_path_ops" in index["indexdef"]

    def test_a_containment_lookup_finds_the_row_through_folded_keys(self):
        with kb_connection() as conn:
            table_id = _insert_table(conn)
            _insert_row(conn, table_id, keys='{"cap":"Cấp 4","nhom":"Nhóm 3"}',
                        keys_folded='{"cap":"cap 4","nhom":"nhom 3"}')
            found = _rows_on(conn, "SELECT value_text FROM kb_table_row "
                                   "WHERE table_id = %s AND keys_folded @> %s::jsonb",
                             (table_id, '{"cap":"cap 4"}'))
        assert [r["value_text"] for r in found] == ["200.000"]

    def test_rows_cascade_with_their_table(self):
        """Rows are DERIVED data; the soft-delete unit above them is the table."""
        with kb_connection() as conn:
            table_id = _insert_table(conn)
            _insert_row(conn, table_id)
            assert _rows_on(conn, "SELECT 1 FROM kb_table_row WHERE table_id = %s",
                            (table_id,)), "precondition: the row is there to lose"
            with conn.cursor() as cur:
                cur.execute("DELETE FROM kb_table WHERE id = %s", (table_id,))
            assert _rows_on(conn, "SELECT 1 FROM kb_table_row WHERE table_id = %s",
                            (table_id,)) == []
        action = _one("SELECT confdeltype FROM pg_constraint WHERE contype = 'f' "
                      "AND conrelid = 'kb_table_row'::regclass "
                      "AND confrelid = 'kb_table'::regclass")
        assert action["confdeltype"] == "c"


class TestNullSafeUniqueness:
    """Spec §1.2 asks for one table per (tenant, key, section). ``section_id`` is
    nullable, and in Postgres NULLs are distinct — so a plain UNIQUE would let a table
    whose section pointer was degraded (R-23) accumulate unlimited duplicates."""

    def test_the_same_key_twice_with_no_section_collides(self):
        with kb_connection() as conn:
            _insert_table(conn, table_key="tbl_rate")
            with pytest.raises(psycopg.errors.UniqueViolation):
                _insert_table(conn, table_key="tbl_rate")
            conn.rollback()

    def test_the_index_is_the_null_safe_expression_the_upsert_infers(self):
        index = _one("SELECT indexdef FROM pg_indexes "
                     "WHERE indexname = 'kb_table_tenant_key'")
        assert "UNIQUE" in index["indexdef"]
        assert "COALESCE(section_id" in index["indexdef"].replace("coalesce",
                                                                  "COALESCE")

    def test_two_tenants_may_hold_the_same_table_key(self):
        with kb_connection() as conn:
            assert _insert_table(conn, table_key="tbl_rate") > 0
            assert _insert_table(conn, table_key="tbl_rate",
                                 tenant_id="longchau") > 0


class TestRls:
    """The floor under ``table_verify.served_rows``: a query that forgets the visible-
    tenant predicate returns nothing instead of another tenant's rate table."""

    @pytest.mark.parametrize("table", ["kb_table", "kb_table_row"])
    def test_rls_is_enabled_with_the_uniform_tenant_policy(self, table):
        with kb_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT c.relrowsecurity FROM pg_class c "
                        "JOIN pg_namespace n ON n.oid = c.relnamespace "
                        "WHERE n.nspname = 'public' AND c.relname = %s", (table,))
            assert dict(cur.fetchone())["relrowsecurity"] is True
            cur.execute("SELECT qual, with_check FROM pg_policies "
                        "WHERE tablename = %s AND policyname = %s",
                        (table, f"{table}_tenant"))
            policy = dict(cur.fetchone())
        # Same posture as kb_fact (tenant_id NOT NULL ⇒ no shared rows).
        for clause in (policy["qual"], policy["with_check"]):
            assert "app.tenant" in clause
            assert "tenant_id" in clause


class TestTimestamps:
    """§5: time is TIMESTAMPTZ everywhere, never a naive timestamp."""

    def test_kb_table_timestamps_are_timezone_aware_with_defaults(self):
        columns = {r["column_name"]: r for r in _rows(
            "SELECT column_name, data_type, column_default FROM information_schema."
            "columns WHERE table_name = 'kb_table' "
            "AND column_name IN ('created_at', 'updated_at')")}
        assert set(columns) == {"created_at", "updated_at"}
        for name, column in columns.items():
            assert column["data_type"] == "timestamp with time zone", name
            assert "now()" in (column["column_default"] or "").lower(), name


class TestRewoundOldDb:
    """A pre-wave database must be DETECTED, not crashed on."""

    def test_a_rewound_db_is_reported_incomplete_and_then_lifted(self):
        with kb_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("DROP TABLE IF EXISTS kb_table_row")
                cur.execute("DROP TABLE IF EXISTS kb_table")
            assert migration.schema_complete(conn) is False
            assert migration._schema_complete_safe(conn) is False
            migration.apply_postgres(conn)
            assert migration.schema_complete(conn) is True

    def test_a_missing_relation_is_read_as_incomplete_rather_than_an_error(self):
        with kb_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("DROP TABLE IF EXISTS kb_table_row")
                cur.execute("DROP TABLE IF EXISTS kb_table")
                cur.execute("ALTER TABLE kb_applicability DROP CONSTRAINT IF EXISTS "
                            "kb_applicability_subject_kind_chk")
            assert migration._schema_complete_safe(conn) is False

    def test_the_kb_layer_being_absent_skips_instead_of_failing(self, monkeypatch):
        """A dev DB without pgvector has no ``kb_section``; the module must warn and
        return, never raise and take the whole boot with it."""
        monkeypatch.setattr(migration, "_schema_complete_safe", lambda conn: False)
        monkeypatch.setattr(migration, "_kb_base_present", lambda conn: False)
        with kb_connection() as conn:
            migration.apply_postgres(conn)      # must not raise
