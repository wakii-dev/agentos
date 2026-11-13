"""``require_table`` names a missing SELECT grant instead of a missing table.

Found on kind (kb-v2-port T-20): v2 local's ``kb_category_suggestion`` is owned by
``postgres`` with no grant to the app role, so ``information_schema`` hid it and the
ETL said "does not exist" — sending the operator after the wrong DSN.
"""
from __future__ import annotations

import uuid

import psycopg
import pytest

from services.runtime.etl_v2.schema import SchemaError, require_table


def test_unreadable_table_is_reported_as_a_grant_problem(pg_store):
    role = f"etl_nopriv_{uuid.uuid4().hex[:8]}"
    table = f"etl_priv_probe_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(pg_store.dsn) as conn:
        conn.execute(f'CREATE TABLE "{table}" (id int PRIMARY KEY)')
        conn.execute(f'CREATE ROLE "{role}" NOLOGIN')
        conn.execute(f'GRANT USAGE ON SCHEMA public TO "{role}"')
        conn.execute(f'SET LOCAL ROLE "{role}"')
        with pytest.raises(SchemaError, match="cannot read it") as err:
            require_table(conn, table, side="source (v2)")
        assert "does not exist" not in str(err.value)
        conn.rollback()


def test_absent_table_still_says_it_does_not_exist(pg_store):
    with psycopg.connect(pg_store.dsn) as conn:
        with pytest.raises(SchemaError, match="does not exist"):
            require_table(conn, "etl_no_such_table_xyz", side="source (v2)")


# ── check_vocabulary: numeric CHECKs (T-20, kb_message.feedback IN (-1, 1)) ──
from services.runtime.etl_v2.schema import check_vocabulary  # noqa: E402


def test_numeric_vocabulary_keeps_the_unquoted_elements(pg_store):
    """PostgreSQL renders ``IN (-1, 1)`` as ``ARRAY['-1'::integer, 1]``; reading only
    quoted literals made the ETL refuse every 👍 (1) as outside the vocabulary."""
    table = f"etl_vocab_probe_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(pg_store.dsn) as conn:
        conn.execute(
            f'CREATE TABLE "{table}" (feedback SMALLINT CHECK (feedback IS NULL OR '
            f"feedback IN (-1, 1)), feedback_reason TEXT CHECK (feedback_reason IS NULL OR "
            f"(feedback IS NOT NULL AND feedback_reason IN ('wrong_info', 'other'))))")
        assert check_vocabulary(conn, table, "feedback") == frozenset({"-1", "1"})
        assert check_vocabulary(conn, table, "feedback_reason") == frozenset(
            {"wrong_info", "other"})
        conn.rollback()
