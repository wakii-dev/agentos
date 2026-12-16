"""AD-S4-5 — ETL soft-retire for every KB row v2 rebuilds; archived rows are never served.

``kb_retire_status`` adds ``status active|archived`` to sections, audience, intent
examples, FAQ variants, table rows and scope links, and admits ``archived`` on
``kb_conflict``. Each test is red when its mechanism is reverted:

* the migration (idempotent, constrained vocabulary);
* a CONTRACT scan: every reader of a retirable table in ``services/`` composes the status
  predicate, except a documented allowlist of maintenance/audit readers — so a new
  serving reader cannot silently serve archived rows;
* behaviour: an archived audience row / scope link hides the document from retrieval; an
  archived variant does not match and is re-added by v3's own sync; an archived section
  is not a FAQ-gate candidate; an archived conflict leaves the admin list and is
  re-opened when v3 detects it again.
"""
from __future__ import annotations

import pathlib
import re

import psycopg
import pytest
from psycopg.types.json import Jsonb

from services.runtime.knowledge import faq_conflict_store, faq_derived, faq_gate, hybrid
from services.runtime.knowledge.ingest import _embed_text
from services.runtime.migrations import kb_retire_status
from services.tests.test_kb_faq_evidence import (
    FAQ_Q,
    FAQ_SPAN,
    GROUPS,
    LEAVE_DOC,
    ROLES,
    TENANT,
    _fixture,
)

ROOT = pathlib.Path(__file__).resolve().parents[2]
_RETIRABLE = ("kb_chunk", *kb_retire_status.STATUS_TABLES, "kb_conflict")
#: Renderings of the status rule a reader may compose (one predicate per table). A
#: literal ``status`` only counts when it is the READ table's own column (alias-qualified
#: or unqualified) — T-22 pass 3: a bare "status" anywhere nearby (``d.status = 'ready'``)
#: let an unfiltered ``kb_chunk`` read pass.
_MARKS = ("row_active(", "chunk_servable(", "_SERVABLE", "_ACTIVE_",
          "KB_ACL_PREDICATES", "conflict_live(")
_SQL_WORDS = {"WHERE", "JOIN", "ON", "LEFT", "INNER", "USING", "GROUP", "ORDER", "LIMIT",
              "AND", "SET", "RETURNING", "FOR", "CROSS", "LATERAL", "AS"}


def _filters_own_status(window: str, alias: str | None) -> bool:
    if any(mark in window for mark in _MARKS):
        return True
    if alias:
        return re.search(rf"\b{re.escape(alias)}\.status\b", window) is not None
    return re.search(r"(?<![.\w])status\b", window) is not None
#: Readers that deliberately see archived rows — maintenance, audit or v3's own
#: delete/re-create path; never a serving surface. ``path → tables``.
_ALLOWED = {
    # dependents count mirrors fact_store's retract, which acts on every section
    "services/api/_kb_docs_db.py": {"kb_section"},
    "services/runtime/ai/eval/kb_golden_synth_pack.py": {"kb_chunk"},   # eval fixtures
    "services/runtime/ai/kb_answer_store.py": {"kb_chunk"},   # ids from filtered retrieval
    "services/runtime/knowledge/citations.py": {"kb_chunk"},  # audit of past runs
    "services/runtime/knowledge/fact_normalize.py": {"kb_section"},  # dry-run report
    # R-4 reconcile: must SEE a retired section to report "section_retired", not restore
    "services/runtime/knowledge/fact_conflict_reconcile.py": {"kb_section"},
    "services/runtime/knowledge/fact_store.py": {"kb_section"},   # retract: all sections
    "services/runtime/knowledge/faq_publish.py": {"kb_section"},  # retract cascade
    # scan stamps: an archived chunk keeps a current stamp, so restoring it serves a scanned one
    "services/runtime/knowledge/guard_plane_backfill.py": {"kb_chunk"},
    "services/runtime/knowledge/kb_reingest.py": {"kb_chunk", "kb_section"},  # counts
    "services/runtime/knowledge/sheet_relabel.py": {"kb_chunk", "kb_section"},  # tool
    "services/runtime/knowledge/table_ingest.py": {"kb_section"},  # v3 re-ingest delete
}


# ── migration ────────────────────────────────────────────────────────────────


def test_migration_is_idempotent_and_constrains_the_vocabulary(pg_conn):
    kb_retire_status.apply_postgres(pg_conn)
    kb_retire_status.apply_postgres(pg_conn)
    assert kb_retire_status.schema_complete(pg_conn)
    with pg_conn.cursor() as cur:
        cur.execute("SELECT table_name FROM information_schema.columns WHERE "
                    "column_name = 'status' AND table_name = ANY(%s)",
                    (list(kb_retire_status.STATUS_TABLES),))
        assert {r["table_name"] for r in cur.fetchall()} == set(kb_retire_status.STATUS_TABLES)
    fx = _fixture(pg_conn, embed_as=FAQ_Q)
    with pytest.raises(psycopg.errors.CheckViolation):
        with pg_conn.cursor() as cur:
            cur.execute("UPDATE kb_section SET status = 'gone' WHERE id = %s",
                        (fx["section_id"],))
    pg_conn.rollback()


# ── contract: every serving reader filters ───────────────────────────────────


def _unfiltered_readers() -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    for path in sorted((ROOT / "services").rglob("*.py")):
        rel = path.relative_to(ROOT).as_posix()
        if "/tests/" in rel or "/etl_v2/" in rel or "/migrations/" in rel:
            continue
        text = path.read_text(encoding="utf-8")
        for table in _RETIRABLE:
            for m in re.finditer(rf"\b(FROM|JOIN)\s+{table}\b(?:\s+(?:AS\s+)?(\w+))?", text):
                if text[max(0, m.start() - 8):m.start()].strip().endswith("DELETE"):
                    continue
                alias = m.group(2) if m.group(2) and m.group(2).upper() not in _SQL_WORDS \
                    else None
                if not _filters_own_status(text[m.start():m.start() + 400], alias):
                    found.setdefault(rel, set()).add(table)
    return found


def test_every_reader_of_a_retirable_table_filters_or_is_allowlisted():
    unfiltered = _unfiltered_readers()
    new = {p: t - _ALLOWED.get(p, set()) for p, t in unfiltered.items()}
    assert not {p: t for p, t in new.items() if t}, (
        "a reader of a soft-retirable KB table serves archived rows; compose "
        "kb_acl_predicates.row_active / conflict_live, or allowlist it with a reason")
    stale = {p: t - unfiltered.get(p, set()) for p, t in _ALLOWED.items()}
    assert not {p: t for p, t in stale.items() if t}, "allowlist entry no longer needed"


# ── behaviour ────────────────────────────────────────────────────────────────


def _hits(conn, scope_ids=None) -> list[int]:
    return [int(h["chunk_id"]) for h in hybrid.hybrid_search(
        conn, tenant_id=TENANT, query_text=FAQ_SPAN,
        query_vector=_embed_text(FAQ_SPAN, kind="query"), groups=GROUPS, roles=ROLES,
        scope_ids=scope_ids, top_n=20)]


def _set(conn, sql, params) -> None:
    with conn.cursor() as cur:
        cur.execute(sql, params)


def test_an_archived_audience_row_hides_the_document(pg_conn):
    fx = _fixture(pg_conn, embed_as=FAQ_Q)
    assert fx["chunk_id"] in _hits(pg_conn)
    _set(pg_conn, "UPDATE kb_document_audience SET status = 'archived' "
                  "WHERE document_id = %s", (fx["document_id"],))
    assert fx["chunk_id"] not in _hits(pg_conn)


def test_an_archived_scope_link_drops_the_document_from_that_scope(pg_conn):
    fx = _fixture(pg_conn, embed_as=FAQ_Q)
    assert fx["chunk_id"] in _hits(pg_conn, [fx["scope_id"]])
    _set(pg_conn, "UPDATE kb_applicability SET status = 'archived' WHERE "
                  "subject_kind = 'document' AND subject_id = %s", (fx["document_id"],))
    assert fx["chunk_id"] not in _hits(pg_conn, [fx["scope_id"]])


def test_an_archived_variant_is_re_added_by_v3_sync(pg_conn):
    fx = _fixture(pg_conn, embed_as=FAQ_Q)
    para = "Phép năm được mấy ngày?"
    _set(pg_conn, "UPDATE kb_faq SET paraphrases = %s WHERE id = %s",
         (Jsonb([para]), fx["faq_id"]))
    faq_derived.sync_variants(pg_conn, TENANT, fx["faq_id"])
    assert faq_derived.plan(pg_conn, TENANT, fx["faq_id"]).missing == ()
    _set(pg_conn, "UPDATE kb_faq_variant SET status = 'archived' WHERE faq_id = %s",
         (fx["faq_id"],))
    assert faq_derived.plan(pg_conn, TENANT, fx["faq_id"]).missing == (para,)
    faq_derived.sync_variants(pg_conn, TENANT, fx["faq_id"])
    with pg_conn.cursor() as cur:
        cur.execute("SELECT status FROM kb_faq_variant WHERE faq_id = %s AND text = %s",
                    (fx["faq_id"], para))
        assert cur.fetchone()["status"] == "active"


def test_an_archived_section_is_not_a_faq_gate_candidate(pg_conn):
    fx = _fixture(pg_conn, embed_as=FAQ_Q)
    before = faq_gate.load_sections(pg_conn, TENANT, fx["document_id"], LEAVE_DOC)
    assert before, "fixture: the gate sees the document's sections"
    _set(pg_conn, "UPDATE kb_section SET status = 'archived' WHERE document_id = %s",
         (fx["document_id"],))
    assert faq_gate.load_sections(pg_conn, TENANT, fx["document_id"], LEAVE_DOC) == {}


def test_an_archived_conflict_leaves_the_list_and_v3_detection_reopens_it(pg_conn):
    from services.runtime.knowledge.faq_publish import record_value_conflict

    fx = _fixture(pg_conn, embed_as=FAQ_Q)

    def file(detail):
        return record_value_conflict(pg_conn, TENANT, attribute="leave_days",
                                     subject_a="faq:1", subject_b="faq:2", detail=detail,
                                     scope_id=fx["scope_id"])

    cid = file("detail")
    _set(pg_conn, "UPDATE kb_conflict SET status = 'archived' WHERE id = %s", (cid,))
    ids = {c["id"] for c in faq_conflict_store.list_conflicts(pg_conn, TENANT,
                                                              include_resolved=True)}
    assert cid not in ids
    assert file("detail again") == cid
    with pg_conn.cursor() as cur:
        cur.execute("SELECT status FROM kb_conflict WHERE id = %s", (cid,))
        assert cur.fetchone()["status"] == "open"
