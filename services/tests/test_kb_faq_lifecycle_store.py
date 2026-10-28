"""kb-doc-faq-lifecycle D-6/D-12/D-14: the lifecycle-column writer and the row-version check.

RED when: an unknown column is accepted (silent drift), the override JSON is not stored as
an object, or a stale writer is let through instead of refused with who changed it last.
PG-only (``pg_conn``).
"""
from __future__ import annotations

import pytest

psycopg = pytest.importorskip("psycopg")

from services.runtime.knowledge import faq_lifecycle_store as store  # noqa: E402
from services.runtime.knowledge import faq_store  # noqa: E402

TENANT = "fptshop"


def _faq(conn) -> int:
    return faq_store.insert_faq(conn, TENANT, question="Nghỉ phép năm bao nhiêu ngày?",
                                answer="12 ngày", answer_spans=["12 ngày"], edited_by="a.nv")


def _row(conn, faq_id: int) -> dict:
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM kb_faq WHERE id = %s", (faq_id,))
        return dict(cur.fetchone())


def test_lifecycle_fields_are_written_and_unknown_columns_raise(pg_conn):
    faq_id = _faq(pg_conn)
    assert store.set_lifecycle_fields(
        pg_conn, TENANT, faq_id, origin_kind="MANUAL_AUTHOR", source_kind="TEXT",
        gate_override={"by": "b.lead", "at": "2026-10-27T10:00:00Z",
                       "reason": "OCR sai số", "verdict": "claims_ungrounded"})
    row = _row(pg_conn, faq_id)
    assert row["origin_kind"] == "MANUAL_AUTHOR"
    assert row["gate_override"]["reason"] == "OCR sai số"
    with pytest.raises(ValueError):
        store.set_lifecycle_fields(pg_conn, TENANT, faq_id, status="published")


def test_a_stale_row_version_is_refused_with_the_last_writer(pg_conn):
    faq_id = _faq(pg_conn)
    assert store.bump_row_version(pg_conn, TENANT, faq_id, expected=1) == 2
    with pytest.raises(store.StaleVersion) as err:
        store.bump_row_version(pg_conn, TENANT, faq_id, expected=1)
    assert err.value.current == 2
    assert err.value.edited_by == "a.nv"
    with pytest.raises(LookupError):
        store.bump_row_version(pg_conn, TENANT, 987654321, expected=1)
