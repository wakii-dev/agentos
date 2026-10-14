"""T-3/T-4 tests: deterministic normalization, the served-facts read path, and the
conflict re-scan (fake vs real).

Pure classifier cases need no DB; the backfill / served-facts / rescan cases use
``pg_conn`` (a freshly-migrated clone) with the attribute registry already seeded by
the ``kb_entity_layer`` migration.
"""
from __future__ import annotations

import pytest

from services.runtime.knowledge import attribute_registry as ar
from services.runtime.knowledge import fact_normalize as fn
from services.runtime.knowledge import fact_store
from services.runtime.knowledge.faq_publish import record_value_conflict

TENANT = "fptshop"


# ── pure classifier (no DB) ──────────────────────────────────────────────────


@pytest.mark.parametrize("attribute,expected_class,expected_key", [
    ("ngay_hieu_luc", fn.CLASS_MAPPED, "ngay_hieu_luc"),
    ("stt", fn.CLASS_MAPPED, "so_thu_tu"),                     # synonym
    ("ma_hieu_quy_dinh", fn.CLASS_MAPPED, "ma_hieu_van_ban"),  # synonym
    ("ngay_hieu_luc_cua_chinh_sach", fn.CLASS_MAPPED, "ngay_hieu_luc"),  # synonym beats length
    ("luong_cung_thu_viec", fn.CLASS_MAPPED, "luong_cung_thu_viec"),     # distinct, not merged
    ("cot_7", fn.CLASS_JUNK, None),
    ("gia_tri_cot_12", fn.CLASS_JUNK, None),
    ("so_phong_ngu_cot_14", fn.CLASS_JUNK, None),
    ("chinh_sach_ho_tro_luan_chuyen_khoi_nha_thuoc", fn.CLASS_JUNK, None),  # sentence
    ("ten_chinh_sach", fn.CLASS_UNMAPPED, None),
    ("phien_ban", fn.CLASS_UNMAPPED, None),
])
def test_classify_attribute(attribute, expected_class, expected_key):
    cls, key, _reason = fn.classify_attribute(attribute)
    assert cls == expected_class
    assert key == expected_key


def test_junk_reasons_are_specific():
    assert fn.classify_attribute("cot_7")[2] == fn.JUNK_REASON_COLUMN
    assert fn.classify_attribute("a_b_c_d_e_f_g_h")[2] == fn.JUNK_REASON_SENTENCE
    assert fn.classify_attribute("x" * 50)[2] == fn.JUNK_REASON_LONG


def test_every_synonym_target_is_a_registry_key():
    keys = {r["key"] for r in ar.registry_rows()}
    assert set(ar.synonym_map().values()) <= keys


# ── registry seed + map ──────────────────────────────────────────────────────


def test_registry_seeded_and_map_resolves(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM kb_attribute_registry")
        assert int(cur.fetchone()["n"]) == len(ar.registry_rows())
    assert ar.map_attribute("STT") == "so_thu_tu"       # folded
    assert ar.map_attribute("khong_biet_la_gi") is None  # never guesses


# ── fact fixtures ────────────────────────────────────────────────────────────


def _doc_section(conn, label: str, ord: int = 0) -> tuple[int, int]:
    with conn.cursor() as cur:
        cur.execute("INSERT INTO kb_collection (tenant_id, name) VALUES (%s, 'policy') "
                    "ON CONFLICT (tenant_id, name) DO UPDATE SET name = EXCLUDED.name RETURNING id",
                    (TENANT,))
        coll = int(cur.fetchone()["id"])
        cur.execute("INSERT INTO kb_document (collection_id, title) VALUES (%s, %s) RETURNING id",
                    (coll, label))
        doc = int(cur.fetchone()["id"])
        cur.execute("INSERT INTO kb_section (document_id, tenant_id, content_hash, ord) "
                    "VALUES (%s, %s, %s, %s) RETURNING id", (doc, TENANT, "h" + label, ord))
        sec = int(cur.fetchone()["id"])
    conn.commit()
    return doc, sec


def _fact(conn, *, attribute: str, value: str, section_id: int, value_type: str = "text") -> int:
    fid = fact_store.insert_fact(conn, TENANT, attribute=attribute, value=value,
                                 value_type=value_type, evidence_span="…",
                                 section_id=section_id, status="published")
    conn.commit()
    return fid


# ── T-3 backfill ─────────────────────────────────────────────────────────────


def test_normalize_maps_rejects_junk_keeps_history(pg_conn):
    _doc, sec = _doc_section(pg_conn, "D1")
    m = _fact(pg_conn, attribute="ngay_hieu_luc", value="2026-10-01", section_id=sec, value_type="date")
    j = _fact(pg_conn, attribute="cot_7", value="x", section_id=sec)
    u = _fact(pg_conn, attribute="ten_chinh_sach", value="y", section_id=sec)

    dry = fn.normalize_facts(pg_conn, TENANT, apply=False)
    assert dry.mapped == 1 and dry.junk == 1 and dry.unmapped == 1
    with pg_conn.cursor() as cur:  # dry-run wrote nothing
        cur.execute("SELECT attribute_key, status FROM kb_fact WHERE id = %s", (m,))
        row = cur.fetchone()
        assert row["attribute_key"] is None and row["status"] == "published"

    fn.normalize_facts(pg_conn, TENANT, apply=True)
    pg_conn.commit()
    with pg_conn.cursor() as cur:
        cur.execute("SELECT attribute_key, status FROM kb_fact WHERE id = %s", (m,))
        row = cur.fetchone()
        assert row["attribute_key"] == "ngay_hieu_luc" and row["status"] == "published"
        cur.execute("SELECT status, attribute FROM kb_fact WHERE id = %s", (j,))
        row = cur.fetchone()
        assert row["status"] == "rejected" and row["attribute"] == "cot_7"  # raw kept (history)
        cur.execute("SELECT attribute_key, status FROM kb_fact WHERE id = %s", (u,))
        row = cur.fetchone()
        assert row["attribute_key"] is None and row["status"] == "published"  # left untouched


def test_served_facts_excludes_unmapped_and_unpublished(pg_conn):
    _doc, sec = _doc_section(pg_conn, "D2")
    mapped = _fact(pg_conn, attribute="ngay_hieu_luc", value="2026-10-01", section_id=sec, value_type="date")
    unmapped = _fact(pg_conn, attribute="ten_chinh_sach", value="y", section_id=sec)
    fn.normalize_facts(pg_conn, TENANT, apply=True)
    pg_conn.commit()

    served = fact_store.served_facts(pg_conn, TENANT)
    ids = {f["id"] for f in served}
    assert mapped in ids and unmapped not in ids
    assert all(f["attribute_key"] is not None and f["status"] == "published" for f in served)


# ── T-4 conflict re-scan ─────────────────────────────────────────────────────


def test_rescan_classifies_fake_vs_real(pg_conn):
    doc1, sec1 = _doc_section(pg_conn, "DOC1")
    doc2, sec2 = _doc_section(pg_conn, "DOC2")
    f1 = _fact(pg_conn, attribute="ngay_hieu_luc", value="2026-01-01", section_id=sec1, value_type="date")
    f2 = _fact(pg_conn, attribute="ngay_hieu_luc", value="2026-02-02", section_id=sec1, value_type="date")
    _f3 = _fact(pg_conn, attribute="ngay_hieu_luc", value="2026-03-03", section_id=sec2, value_type="date")

    # REAL: both sides resolve to the SAME document (doc1) under the entity key.
    record_value_conflict(pg_conn, TENANT, attribute="fact:ngay_hieu_luc",
                          subject_a=f"document:{doc1}", subject_b=f"fact:{f2}",
                          detail="same doc", scope_id=None)
    # FAKE different_subject: doc2 vs a fact in doc1.
    record_value_conflict(pg_conn, TENANT, attribute="fact:ngay_hieu_luc",
                          subject_a=f"document:{doc2}", subject_b=f"fact:{f1}",
                          detail="cross doc", scope_id=None)
    # FAKE junk: the attribute is a column-position name.
    record_value_conflict(pg_conn, TENANT, attribute="fact:cot_7",
                          subject_a=f"document:{doc1}", subject_b=f"fact:{f1}",
                          detail="junk", scope_id=None)
    # faq-level conflict: counted separately, out of entity re-key scope.
    record_value_conflict(pg_conn, TENANT, attribute="faq:câu hỏi x",
                          subject_a="faq:1", subject_b="faq:2", detail="faq", scope_id=None)
    pg_conn.commit()

    rep = fn.rescan_conflicts(pg_conn, TENANT)
    assert rep.before_open == 4
    assert rep.before_fact == 3 and rep.before_faq == 1
    assert rep.real == 1
    assert rep.fake == 2
    assert rep.by_fake_reason.get(fn.FAKE_REASON_DIFF_SUBJECT) == 1
    assert rep.by_fake_reason.get(fn.FAKE_REASON_JUNK) == 1
    # fresh detection: f1,f2 share (doc1, ngay_hieu_luc) with different values → 1 real group.
    assert rep.after_detected == 1
