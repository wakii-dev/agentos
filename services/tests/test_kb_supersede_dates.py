"""T-20 (spec kb-policy-chatbot R-27): supersede by the date WRITTEN IN the document.

Runs on the PG fidelity lane (``pg_conn``). What must hold (ADR-0054 amendment):

* later in-document date supersedes the earlier one for the same ``doc_code`` + same
  applicability scope;
* **upload order is irrelevant** — ingesting an older version after a newer one
  retires the NEW row, not the live one;
* a missing date on either side, or two equal dates, produces a ``kb_conflict``
  (kind ``doc_date``) and supersedes NOTHING;
* different scope ⇒ not the same subject ⇒ neither supersede nor conflict;
* ``created_at`` is never consulted (the tests insert in "wrong" chronological order
  on purpose).
"""
from __future__ import annotations

from datetime import date

import pytest

from services.runtime.knowledge import supersede
from services.runtime.knowledge.doc_dates import extract_doc_date
from services.runtime.knowledge.ingest import KnowledgeIngestor

TENANT = "fptshop"
COLL = "policy"

DOC_TEMPLATE = """Quyết định số {code} về chế độ nghỉ phép.

Điều 1. Hiệu lực
Quyết định này có hiệu lực thi hành kể từ ngày {day} tháng {month} năm {year}.

Điều 2. Nội dung
Nhân viên được nghỉ {days} ngày phép mỗi năm.
"""


def _scope(conn, tenant=TENANT, business_unit=None) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_scope (tenant_id, business_unit, label) VALUES (%s, %s, %s) "
            "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
            "DO UPDATE SET label = EXCLUDED.label RETURNING id",
            (tenant, business_unit, f"{tenant}·{business_unit or 'all'}"))
        scope_id = int(cur.fetchone()["id"])
    conn.commit()
    return scope_id


def _ingest(conn, *, code: str, markdown: str, scope_ids: list[int],
            title: str = "Quy định nghỉ phép") -> int:
    result = KnowledgeIngestor(conn, TENANT).ingest_document(
        collection_name=COLL, markdown=markdown, title=title, doc_code=code,
        scope_ids=scope_ids, audience=[{"kind": "all"}])
    conn.commit()
    return int(result["document_id"])


def _ingest_dated(conn, *, code: str, day: int, month: int, year: int, days: int,
                  scope_ids: list[int]) -> int:
    """Ingest a document AND apply the real extract → store → supersede chain.

    Mirrors ``activities.kb_ingest._apply_dates_and_supersede`` so the tests exercise
    the production order of operations, not a shortcut.
    """
    markdown = DOC_TEMPLATE.format(code=code, day=f"{day:02d}", month=f"{month:02d}",
                                   year=year, days=days)
    doc_id = _ingest(conn, code=code, markdown=markdown, scope_ids=scope_ids)
    with conn.cursor() as cur:
        cur.execute("SELECT content FROM kb_document WHERE id = %s", (doc_id,))
        content = cur.fetchone()["content"]
    found = extract_doc_date(content)
    assert found is not None, "fixture must carry an extractable effective date"
    supersede.store_doc_date(conn, doc_id, found)
    supersede.apply_date_supersede(conn, TENANT, doc_id)
    conn.commit()
    return doc_id


def _status(conn, doc_id: int) -> str:
    with conn.cursor() as cur:
        cur.execute("SELECT status FROM kb_document WHERE id = %s", (doc_id,))
        return str(cur.fetchone()["status"])


def _conflicts(conn, kind: str = "doc_date") -> list[dict]:
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM kb_conflict WHERE tenant_id = %s AND kind = %s "
                    "ORDER BY id", (TENANT, kind))
        return [dict(r) for r in cur.fetchall()]


def test_stored_date_carries_kind_and_verbatim_span(pg_conn):
    scope = _scope(pg_conn)
    doc = _ingest_dated(pg_conn, code="QD-A-1", day=1, month=10, year=2026, days=12,
                        scope_ids=[scope])
    with pg_conn.cursor() as cur:
        cur.execute("SELECT doc_date, doc_date_kind, doc_date_span, content "
                    "FROM kb_document WHERE id = %s", (doc,))
        row = dict(cur.fetchone())
    assert row["doc_date"] == date(2026, 10, 1)
    assert row["doc_date_kind"] == "effective"
    # The schema CHECK guarantees a span exists; assert it is really verbatim.
    assert row["doc_date_span"] and row["doc_date_span"] in row["content"]


def test_later_date_supersedes_earlier(pg_conn):
    scope = _scope(pg_conn)
    old = _ingest_dated(pg_conn, code="QD-B", day=1, month=1, year=2026, days=12,
                        scope_ids=[scope])
    new = _ingest_dated(pg_conn, code="QD-B", day=1, month=10, year=2026, days=14,
                        scope_ids=[scope])
    assert _status(pg_conn, old) == "superseded"
    assert _status(pg_conn, new) == "ready"
    assert _conflicts(pg_conn) == []
    with pg_conn.cursor() as cur:
        cur.execute("SELECT supersedes_id FROM kb_document WHERE id = %s", (new,))
        assert int(cur.fetchone()["supersedes_id"]) == old


def test_uploading_an_older_version_keeps_the_newer_one_live(pg_conn):
    """Upload order must not matter: the OLD arrival is retired, not the live row."""
    scope = _scope(pg_conn)
    new = _ingest_dated(pg_conn, code="QD-C", day=1, month=10, year=2026, days=14,
                        scope_ids=[scope])
    old = _ingest_dated(pg_conn, code="QD-C", day=1, month=1, year=2026, days=12,
                        scope_ids=[scope])
    assert _status(pg_conn, new) == "ready", "the newer in-document date stays live"
    assert _status(pg_conn, old) == "superseded", "the late-arriving older version retires"
    assert _conflicts(pg_conn) == []


def test_missing_date_on_either_side_conflicts_without_superseding(pg_conn):
    scope = _scope(pg_conn)
    dated = _ingest_dated(pg_conn, code="QD-D", day=1, month=10, year=2026, days=14,
                          scope_ids=[scope])
    undated = _ingest(pg_conn, code="QD-D",
                      markdown="Quyết định số QD-D.\n\nĐiều 1. Nhân viên nghỉ 11 ngày phép.",
                      scope_ids=[scope])
    result = supersede.apply_date_supersede(pg_conn, TENANT, undated)
    pg_conn.commit()
    assert result["superseded_ids"] == [] and result["self_superseded"] is False
    assert _status(pg_conn, dated) == "ready" and _status(pg_conn, undated) == "ready"
    rows = _conflicts(pg_conn)
    assert len(rows) == 1
    assert rows[0]["attribute"] == "doc_code:QD-D"
    assert "không trích được ngày" in rows[0]["detail"]
    assert rows[0]["status"] == "open"


def test_equal_dates_conflict_without_superseding(pg_conn):
    scope = _scope(pg_conn)
    first = _ingest_dated(pg_conn, code="QD-E", day=1, month=10, year=2026, days=12,
                          scope_ids=[scope])
    second = _ingest_dated(pg_conn, code="QD-E", day=1, month=10, year=2026, days=13,
                           scope_ids=[scope])
    assert _status(pg_conn, first) == "ready" and _status(pg_conn, second) == "ready"
    rows = _conflicts(pg_conn)
    assert len(rows) == 1 and "cùng ngày" in rows[0]["detail"]


def test_conflict_row_is_not_duplicated_on_reingest(pg_conn):
    scope = _scope(pg_conn)
    _ingest_dated(pg_conn, code="QD-F", day=1, month=10, year=2026, days=12,
                  scope_ids=[scope])
    second = _ingest_dated(pg_conn, code="QD-F", day=1, month=10, year=2026, days=13,
                           scope_ids=[scope])
    supersede.apply_date_supersede(pg_conn, TENANT, second)
    supersede.apply_date_supersede(pg_conn, TENANT, second)
    pg_conn.commit()
    assert len(_conflicts(pg_conn)) == 1


def test_different_scope_is_a_different_subject(pg_conn):
    """No "more specific wins" rule: a BU document and a tenant one never order."""
    tenant_scope = _scope(pg_conn)
    bu_scope = _scope(pg_conn, business_unit="ict")
    wide = _ingest_dated(pg_conn, code="QD-G", day=1, month=1, year=2026, days=12,
                         scope_ids=[tenant_scope])
    narrow = _ingest_dated(pg_conn, code="QD-G", day=1, month=10, year=2026, days=14,
                           scope_ids=[bu_scope])
    assert _status(pg_conn, wide) == "ready"
    assert _status(pg_conn, narrow) == "ready"
    assert _conflicts(pg_conn) == []


def test_no_doc_code_never_supersedes(pg_conn):
    scope = _scope(pg_conn)
    first = _ingest(pg_conn, code=None, markdown="Nội dung A.\n\nĐiều 1. Mục A.",
                    scope_ids=[scope])
    result = supersede.apply_date_supersede(pg_conn, TENANT, first)
    pg_conn.commit()
    assert result["skipped"] == [{"document_id": first, "reason":
                                 supersede.REASON_NO_DOC_CODE}]
    assert _status(pg_conn, first) == "ready"


def test_cross_tenant_document_is_rejected(pg_conn):
    scope = _scope(pg_conn)
    doc = _ingest_dated(pg_conn, code="QD-H", day=1, month=10, year=2026, days=12,
                        scope_ids=[scope])
    with pytest.raises(ValueError):
        supersede.apply_date_supersede(pg_conn, "long_chau", doc)
    pg_conn.rollback()
