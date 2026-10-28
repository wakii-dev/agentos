"""kb-v2-port T-9b — KB ETL through ``etl_id_map`` + per-entity watermark, on PostgreSQL.

ADR-0069 §4.1 (AD-S1-1 revised, B 2026-10-21): every KB entity gets a NEW v3 id on
first sight (or is adopted by natural key), is looked up on later passes, and every
reference is rewritten through the map — so the ETL can run into a v3 KB that already
has rows. Pinned here, each red when its mechanism is reverted:

(a) first pass into a populated v3 KB: no collision, native rows untouched;
(b) second pass: a no-op (no writes, no new ids, sequences untouched);
(c) incremental pass: only the v2 rows that changed are read;
(d) reconcile: counts + checksums match, and a rewritten reference is checked.

Fixtures (private writable source + migrated v3 clone) come from the T-9 suite.
"""
from __future__ import annotations

import dataclasses
import datetime as _dt

import pytest

from services.runtime.etl_v2 import idmap, job
from services.runtime.etl_v2.ownership import IdCollisionError
from services.runtime.etl_v2.plan import PLAN, spec_by_entity
from services.runtime.etl_v2.reconcile import reconcile_entity
from services.tests.test_etl_v2_kb_port import (  # noqa: F401 — pytest fixtures
    _dst,
    _dst_id,
    _one,
    _recon,
    _src,
    env,
    source,
)

#: v3-native rows created at the SAME ids the v2 sample uses (T-9's collision case).
_NATIVE = (
    ("kb_category", 11, "INSERT INTO kb_category (id, tenant_id, slug, label, "
                        "owner_department_slug) VALUES (11, 'fptshop', 'v3-native', "
                        "'v3 row', 'hr')"),
    ("kb_collection", 1, "INSERT INTO kb_collection (id, tenant_id, name) "
                         "VALUES (1, 'fptshop', 'v3 collection')"),
    ("kb_document", 11, "INSERT INTO kb_document (id, collection_id, title, status) "
                        "VALUES (11, 1, 'v3 document', 'ready')"),
    ("kb_section", 21, "INSERT INTO kb_section (id, document_id, tenant_id, content_hash, ord) "
                       "VALUES (21, 11, 'fptshop', 'v3', 0)"),
    ("kb_chunk", 31, "INSERT INTO kb_chunk (id, document_id, ord, text) "
                     "VALUES (31, 11, 0, 'v3 chunk')"),
    ("kb_faq", 41, "INSERT INTO kb_faq (id, tenant_id, question, answer) "
                   "VALUES (41, 'fptshop', 'v3 question', 'v3 answer')"),
)


def _seq_state(conn, table: str):
    seq = _one(conn, "SELECT pg_get_serial_sequence(%s, 'id')", (table,))[0]
    return _one(conn, f"SELECT last_value, is_called FROM {seq}")


def _native(env) -> dict[str, object]:
    """Insert the native rows, move each sequence past them (as the app would)."""
    with _dst(env) as conn:
        for table, _id, sql in _NATIVE:
            conn.execute(sql)
            conn.execute(f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
                         f"(SELECT max(id) FROM {table}))")
        conn.commit()
    return _snapshot(env)


def _snapshot(env) -> dict[str, object]:
    with _dst(env) as conn:
        return {table: _one(conn, f"SELECT row_to_json(t)::text FROM {table} t WHERE id = %s",
                            (row_id,))[0] for table, row_id, _sql in _NATIVE}


def _entity(body, entity):
    return next(e for e in body["entities"] if e["entity"] == entity)


# ── (a) first pass into a v3 KB that already has rows ────────────────────────


def test_first_pass_into_a_populated_kb_collides_with_nothing(env):
    before = _native(env)
    body = job.run().body
    assert body["verdict"]["ok"], body["verdict"]
    assert _snapshot(env) == before, "a native v3 row was overwritten"
    doc, faq = _dst_id(env, "kb_document", 11), _dst_id(env, "kb_faq", 41)
    chunk, section = _dst_id(env, "kb_chunk", 31), _dst_id(env, "kb_section", 21)
    assert {doc, faq, chunk, section} & {11, 41, 31, 21} == set(), "a v2 id was carried"
    with _dst(env) as conn:
        # every reference lands on the MIGRATED parent, never the native one
        assert _one(conn, "SELECT document_id, section_id FROM kb_chunk WHERE id = %s",
                    (chunk,)) == (doc, section)
        assert _one(conn, "SELECT source_document_id, section_id, source_unanswered_id "
                          "FROM kb_faq WHERE id = %s", (faq,)) == (
            doc, section, _dst_id(env, "kb_unanswered", 51))
        assert _one(conn, "SELECT subject_id FROM kb_gate_log WHERE id = %s",
                    (_dst_id(env, "kb_gate_log", 81),))[0] == faq  # (kind, id) pair
        citations = _one(conn, "SELECT citations FROM kb_message WHERE id = %s",
                         (_dst_id(env, "kb_message", "m-2"),))[0]
        assert citations[0]["chunk_id"] == chunk  # id inside JSON
        assert _one(conn, "SELECT count(*) FROM kb_document_audience WHERE document_id = %s",
                    (doc,))[0] == 1
        # the chat thread keeps its random ids (v3 had none of them)
        assert _dst_id(env, "kb_conversation", "conv-in") == "conv-in"
    assert _entity(body, "kb_chunk")["new_ids"] == 2


def test_text_id_already_used_in_v3_gets_a_fresh_one(env):
    with _dst(env) as conn:
        conn.execute("INSERT INTO kb_conversation (id, tenant_id, user_sub) "
                     "VALUES ('conv-in', 'fptshop', 'someone-else')")
        conn.commit()
    assert job.run().body["verdict"]["ok"]
    minted = _dst_id(env, "kb_conversation", "conv-in")
    assert minted != "conv-in" and minted.startswith("etl_")  # app shape <prefix>_<hex>
    with _dst(env) as conn:
        assert _one(conn, "SELECT user_sub FROM kb_conversation WHERE id = 'conv-in'")[0] \
            == "someone-else"
        assert _one(conn, "SELECT count(*) FROM kb_message WHERE conversation_id = %s",
                    (minted,))[0] == 2


def test_same_natural_key_is_adopted_not_duplicated(env):
    with _dst(env) as conn:
        conn.execute("INSERT INTO kb_category (id, tenant_id, slug, label, "
                     "owner_department_slug) VALUES (500, 'frt', 'leave-policy', 'v3 row', "
                     "'hr')")
        conn.commit()
    body = job.run().body
    assert body["verdict"]["ok"], body["verdict"]
    assert _dst_id(env, "kb_category", 11) == 500
    with _dst(env) as conn:
        assert _one(conn, "SELECT count(*) FROM kb_category WHERE slug = 'leave-policy'")[0] == 1
        assert _one(conn, "SELECT category_id FROM kb_document WHERE id = %s",
                    (_dst_id(env, "kb_document", 11),))[0] == 500


def test_entity_type_pham_vi_lands_as_admin_area_and_folded_name_is_adopted(env):
    with _src(env) as conn:
        conn.execute("INSERT INTO kb_entity_type (type, label, status, created_at) "
                     "VALUES ('pham_vi', 'Phạm vi', 'active', now())")
        conn.execute("INSERT INTO kb_entity (id, tenant_id, type, canonical_name, name_folded, "
                     "aliases, aliases_folded, status, created_at, updated_at) VALUES "
                     "(201, 'frt', 'pham_vi', 'Quận  Một', 'quan mot', '{}', '{}', "
                     "'published', now(), now()), "
                     "(202, 'frt', 'pham_vi', 'Bình Dương', 'binh duong', '{}', '{}', "
                     "'published', now(), now())")
        conn.commit()
    with _dst(env) as conn:
        native = _one(conn, "INSERT INTO kb_entity (tenant_id, type, canonical_name) "
                            "VALUES ('frt', 'admin_area', 'quận một') RETURNING id")[0]
        conn.commit()
    body = job.run().body
    assert body["verdict"]["ok"], body["verdict"]
    assert _dst_id(env, "kb_entity", 201) == native, "folded natural key not adopted"
    with _dst(env) as conn:
        assert _one(conn, "SELECT type FROM kb_entity WHERE id = %s",
                    (_dst_id(env, "kb_entity", 202),))[0] == "admin_area"
        assert _one(conn, "SELECT count(*) FROM kb_entity WHERE type = 'pham_vi'")[0] == 0


# ── (b) second pass is a no-op ───────────────────────────────────────────────


def test_second_pass_is_a_no_op(env):
    before = _native(env)
    job.run()
    with _dst(env) as conn:
        mapped = conn.execute("SELECT entity, src_id, dst_id FROM etl_id_map "
                              "ORDER BY 1, 2").fetchall()
        seqs = {t: _seq_state(conn, t) for t in ("kb_document", "kb_faq", "kb_chunk")}
    body = job.run().body
    assert body["verdict"]["ok"], body["verdict"]
    kb = [e for e in body["entities"] if e["group"] == "knowledge"]
    assert sum(e["inserted"] + e["updated"] + e["new_ids"] for e in kb) == 0, [
        (e["entity"], e["inserted"], e["updated"], e["new_ids"]) for e in kb
        if e["inserted"] or e["updated"] or e["new_ids"]]
    with _dst(env) as conn:
        assert conn.execute("SELECT entity, src_id, dst_id FROM etl_id_map "
                            "ORDER BY 1, 2").fetchall() == mapped
        assert {t: _seq_state(conn, t) for t in seqs} == seqs, "pass two allocated ids"
    assert _snapshot(env) == before


def test_dry_run_into_a_populated_kb_writes_and_allocates_nothing(env):
    before = _native(env)
    with _dst(env) as conn:
        seqs = {t: _seq_state(conn, t) for t in ("kb_document", "kb_faq", "kb_chunk")}
    body = job.run(dry_run=True).body
    assert _entity(body, "kb_document")["read"] == 1
    with _dst(env) as conn:
        assert {t: _seq_state(conn, t) for t in seqs} == seqs
        assert _one(conn, "SELECT to_regclass('etl_id_map') IS NULL "
                          "OR NOT EXISTS (SELECT 1 FROM etl_id_map)")[0]
    assert _snapshot(env) == before


# ── (c) incremental pass ─────────────────────────────────────────────────────


def test_incremental_pass_reads_only_changed_rows(env):
    job.run()
    with _src(env) as conn:
        conn.execute("UPDATE kb_faq SET answer = '14 ngày/năm', updated_at = now() WHERE id = 41")
        conn.execute("INSERT INTO kb_faq (id, tenant_id, question, answer, source_document_id, "
                     "status, created_at, updated_at) VALUES (42, 'frt', 'Phép năm?', "
                     "'14 ngày', 11, 'published', now(), now())")
        conn.commit()
    body = job.run(incremental=True).body
    assert body["verdict"]["ok"], body["verdict"]
    faq = _entity(body, "kb_faq")
    assert (faq["read"], faq["inserted"], faq["updated"], faq["new_ids"]) == (2, 1, 1, 1)
    for entity in ("kb_document", "kb_category", "kb_approval_stage", "kb_table"):
        assert _entity(body, entity)["read"] == 0, entity  # watermarked, unchanged
    with _dst(env) as conn:
        assert _one(conn, "SELECT answer FROM kb_faq WHERE id = %s",
                    (_dst_id(env, "kb_faq", 41),))[0] == "14 ngày/năm"
        # the new row's reference resolves through the map persisted by pass one
        assert _one(conn, "SELECT source_document_id FROM kb_faq WHERE id = %s",
                    (_dst_id(env, "kb_faq", 42),))[0] == _dst_id(env, "kb_document", 11)


# ── (d) reconcile ────────────────────────────────────────────────────────────


def test_reconcile_counts_and_checksums_match_and_catch_a_bad_reference(env):
    _native(env)
    body = job.run().body
    for spec in PLAN:
        if spec.group != "knowledge":
            continue
        r = _recon(body, spec.entity)
        assert r["ok"] and r["expected_keys"] == r["destination_rows"], r
        assert r["expected_checksum"] == r["actual_checksum"], r
    # point the migrated chunk at the NATIVE document: rows still match by count, the
    # checksum must not (the reference is verified in v3 ids, not v2 ids).
    with _dst(env) as conn:
        conn.execute("UPDATE kb_chunk SET document_id = 11 WHERE id = %s",
                     (_dst_id(env, "kb_chunk", 31),))
        conn.commit()
    now = _dt.datetime.now(_dt.timezone.utc)
    with _src(env) as src, _dst(env) as dst:
        verdict = reconcile_entity(src, dst, spec_by_entity("kb_chunk"),
                                   cutoff=now - _dt.timedelta(days=90), now=now)
    assert verdict.dst_rows == verdict.expected_keys
    assert not verdict.ok and any("checksum" in p for p in verdict.problems)


# ── plan validation ──────────────────────────────────────────────────────────


def test_an_undeclared_reference_to_a_remapped_table_stops_the_pass(env):
    broken = [dataclasses.replace(s, id_refs={"section_id": "kb_section"})
              if s.entity == "kb_chunk" else s for s in PLAN]
    with _dst(env) as conn, pytest.raises(idmap.IdMapError, match="kb_chunk.document_id"):
        idmap.check_plan(broken, conn)
    reordered = [s for s in PLAN if s.entity != "kb_document"] + [spec_by_entity("kb_document")]
    with pytest.raises(idmap.IdMapError, match="does not migrate before it"):
        idmap.check_plan(reordered)


def test_natural_key_taken_by_another_v3_row_later_fails_loud(env):
    job.run()
    with _src(env) as conn:
        conn.execute("UPDATE kb_category SET updated_at = now() WHERE id = 11")
        conn.commit()
    with _dst(env) as conn:  # a native row now claims the migrated row's natural key
        conn.execute("UPDATE kb_category SET slug = 'renamed' WHERE id = %s",
                     (_dst_id(env, "kb_category", 11),))
        conn.execute("INSERT INTO kb_category (tenant_id, slug, label, owner_department_slug) "
                     "VALUES ('frt', 'leave-policy', 'v3 row', 'hr')")
        conn.commit()
    with pytest.raises(IdCollisionError, match="different id"):
        job.run()
