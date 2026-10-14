"""T-1/T-2 behavior tests for entity_store (resolution + relation gate).

Real PostgreSQL (``pg_conn``) so the folded alias lookup, the UNIQUE clash path and
the span gate run against the actual schema + the shared fold authority.
"""
from __future__ import annotations

import pytest

from services.runtime.knowledge import entity_store

TENANT = "fptshop"

SECTION_TEXT = "Nhân viên được nghỉ 12 ngày phép mỗi năm theo quy định QĐ-2026-015."


# ── entity resolution ────────────────────────────────────────────────────────


def test_resolve_by_folded_canonical_and_alias(pg_conn):
    e = entity_store.ensure_entity(pg_conn, TENANT, type="chuc_danh",
                                   canonical_name="Giám đốc", aliases=["GĐ"])
    pg_conn.commit()
    # canonical, diacritic-insensitive + case-insensitive
    r1 = entity_store.resolve_entity(pg_conn, TENANT, type="chuc_danh", name="giam doc")
    assert r1.status == entity_store.STATUS_RESOLVED
    assert r1.entity["id"] == e["id"]
    # by alias, folded
    r2 = entity_store.resolve_entity(pg_conn, TENANT, type="chuc_danh", name="gđ")
    assert r2.status == entity_store.STATUS_RESOLVED and r2.entity["id"] == e["id"]
    # a different type does not resolve
    r3 = entity_store.resolve_entity(pg_conn, TENANT, type="van_ban", name="Giám đốc")
    assert r3.status == entity_store.STATUS_NONE


def test_ensure_entity_reuses_existing_folded(pg_conn):
    a = entity_store.ensure_entity(pg_conn, TENANT, type="chuc_danh", canonical_name="Trưởng nhóm")
    b = entity_store.ensure_entity(pg_conn, TENANT, type="chuc_danh", canonical_name="TRUONG NHOM")
    pg_conn.commit()
    assert a["id"] == b["id"]  # same folded canonical → reused, not duplicated
    with pg_conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM kb_entity WHERE tenant_id = %s AND type = 'chuc_danh' "
                    "AND name_folded = 'truong nhom'", (TENANT,))
        assert int(cur.fetchone()["n"]) == 1


def test_shared_alias_clash_flags_needs_review_never_merges(pg_conn):
    """OQ-3: two different entities sharing an alias make resolution ambiguous;
    ensure_entity flags BOTH needs_review and refuses — it never merges them."""
    e1 = entity_store.ensure_entity(pg_conn, TENANT, type="chuc_danh",
                                    canonical_name="Giám đốc Kinh doanh", aliases=["GĐ"])
    e2 = entity_store.ensure_entity(pg_conn, TENANT, type="chuc_danh",
                                    canonical_name="Giám đốc Nhân sự", aliases=["GĐ"])
    pg_conn.commit()
    res = entity_store.resolve_entity(pg_conn, TENANT, type="chuc_danh", name="GĐ")
    assert res.status == entity_store.STATUS_AMBIGUOUS
    assert {c["id"] for c in res.candidates} == {e1["id"], e2["id"]}

    with pytest.raises(entity_store.EntityClash):
        entity_store.ensure_entity(pg_conn, TENANT, type="chuc_danh", canonical_name="GĐ")
    pg_conn.commit()
    with pg_conn.cursor() as cur:
        cur.execute("SELECT id, status FROM kb_entity WHERE id = ANY(%s::bigint[])",
                    ([e1["id"], e2["id"]],))
        statuses = {int(r["id"]): r["status"] for r in cur.fetchall()}
        # still TWO rows (never merged), both flagged for a human
        cur.execute("SELECT count(*) AS n FROM kb_entity WHERE tenant_id = %s AND type = 'chuc_danh' "
                    "AND 'gd' = ANY(aliases_folded)", (TENANT,))
        assert int(cur.fetchone()["n"]) == 2
    assert statuses[e1["id"]] == "needs_review"
    assert statuses[e2["id"]] == "needs_review"


# ── relation admission gate (span reuses faq_gate.verify_span) ───────────────


def _subject(pg_conn):
    e = entity_store.ensure_entity(pg_conn, TENANT, type="van_ban",
                                   canonical_name="QĐ-2026-015")
    pg_conn.commit()
    return int(e["id"])


def test_admit_relation_accepts_verbatim_span(pg_conn):
    sid = _subject(pg_conn)
    adm = entity_store.admit_relation(
        pg_conn, TENANT, subject_entity_id=sid, predicate="co_gia_tri",
        evidence_span="Nhân viên được nghỉ 12 ngày phép", section_text=SECTION_TEXT,
        object_literal="12 ngày")
    pg_conn.commit()
    assert adm.admitted and adm.relation_id is not None
    with pg_conn.cursor() as cur:
        cur.execute("SELECT predicate, status FROM kb_relation WHERE id = %s", (adm.relation_id,))
        row = cur.fetchone()
    assert row["predicate"] == "co_gia_tri" and row["status"] == "published"


def test_admit_relation_refuses_non_verbatim_span(pg_conn):
    sid = _subject(pg_conn)
    adm = entity_store.admit_relation(
        pg_conn, TENANT, subject_entity_id=sid, predicate="co_gia_tri",
        evidence_span="Nhân viên có 12 ngày nghỉ phép",  # paraphrase, not in source
        section_text=SECTION_TEXT, object_literal="12 ngày")
    assert not adm.admitted and adm.reason == entity_store.REASON_SPAN_NOT_VERBATIM
    with pg_conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM kb_relation WHERE subject_entity_id = %s", (sid,))
        assert int(cur.fetchone()["n"]) == 0  # refused → no row


def test_admit_relation_refuses_object_absent_from_span(pg_conn):
    sid = _subject(pg_conn)
    adm = entity_store.admit_relation(
        pg_conn, TENANT, subject_entity_id=sid, predicate="co_gia_tri",
        evidence_span="Nhân viên được nghỉ 12 ngày phép", section_text=SECTION_TEXT,
        object_literal="450000")  # not in the span
    assert not adm.admitted and adm.reason == entity_store.REASON_OBJECT_NOT_IN_SPAN


def test_admit_relation_refuses_unknown_predicate_and_missing_object(pg_conn):
    sid = _subject(pg_conn)
    bad_pred = entity_store.admit_relation(
        pg_conn, TENANT, subject_entity_id=sid, predicate="lam_viec_tai",
        evidence_span="x", section_text=SECTION_TEXT, object_literal="y")
    assert not bad_pred.admitted and bad_pred.reason == entity_store.REASON_UNKNOWN_PREDICATE
    no_obj = entity_store.admit_relation(
        pg_conn, TENANT, subject_entity_id=sid, predicate="thuoc_ve",
        evidence_span="Nhân viên được nghỉ 12 ngày phép", section_text=SECTION_TEXT)
    assert not no_obj.admitted and no_obj.reason == entity_store.REASON_NO_OBJECT
