"""R-22 — document-lifecycle journal (``docs/specs/kb-harness-wave-4.html`` T-4).

Runs on REAL PostgreSQL (the autouse per-test clone of the migrated template), so the
``kb_gate_log.decision`` CHECK, the ``subject_kind`` vocabulary and the one-writer
INSERT are enforced by Postgres, not by a Python guard a caller could skip. In v3 the
wave-4 step is registered and VERIFY-ONLY (kb-v2-port T-2: ``kb_feedback_wave`` is the
one writer of ``kb_gate_log_decision_chk``).

Red-when-reverted map:
  * ``TestMigration`` — the verify step is idempotent, the final CHECK admits the three
    document verbs, and a narrower CHECK makes the step raise instead of passing.
  * ``TestJournalVerbs`` — each Q28 verb writes ONE ``subject_kind='document'`` row
    with the mapped ``(decision, reason_code)`` and the actor. Revert the map entry
    ⇒ wrong decision/reason, test fails.
  * ``TestLifecycleWired`` — the real lifecycle functions (``archive_document`` /
    ``restore_document`` / ``supersede_previous`` / ``mark_ready`` / ``reingest``)
    each leave their journal row. Revert the ``journal(...)`` call in a function ⇒
    its row is absent.
  * ``TestNoActorColumnOnDocument`` — R-22's hard constraint: ``kb_document`` gains NO
    ``created_by`` / ``updated_by`` column (the journal is the single source of truth).
  * ``TestUnknownVerbFailsLoud`` — an invented verb raises, never writes a blank row.
"""
from __future__ import annotations

import psycopg
import pytest

from services.api._kb_db import kb_connection
from services.runtime.knowledge import doc_ingest, doc_lifecycle_journal, source_store
from services.runtime.knowledge.ingest import KnowledgeIngestor
from services.runtime.migrations import kb_governance_wave4 as migration
from services.runtime.migrations.kb_quality_wave2 import WAVE2_GATE_DECISIONS

TENANT = "fptshop"
COLL = "policy"

DOC_A = """Quy định QĐ-2026-200 về phụ cấp.

Điều 1. Phạm vi
Áp dụng cho toàn công ty.
"""


# ── helpers ──────────────────────────────────────────────────────────────────


def _apply(conn) -> None:
    """Apply the wave-4 migration to this per-test clone (the orchestrator registers it
    in ``migrations/__init__`` for boot; the test applies it directly)."""
    migration.apply_postgres(conn)
    conn.commit()


def _scope(conn) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_scope (tenant_id, business_unit, label) VALUES (%s, NULL, %s) "
            "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
            "DO UPDATE SET label = EXCLUDED.label RETURNING id",
            (TENANT, "FPTShop"))
        return int(cur.fetchone()["id"])


def _ingest(conn, *, markdown: str = DOC_A, title: str = "Phụ cấp",
            doc_code: str = "QĐ-2026-200") -> int:
    result = KnowledgeIngestor(conn, TENANT).ingest_document(
        collection_name=COLL, markdown=markdown, title=title, doc_code=doc_code,
        scope_ids=[_scope(conn)], audience=[{"kind": "all"}])
    conn.commit()
    return int(result["document_id"])


def _gate_rows(conn, document_id: int) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT subject_kind, decision, reason_code, detail, actor, actor_role "
            "FROM kb_gate_log WHERE tenant_id = %s AND document_id = %s "
            "AND subject_kind = 'document' ORDER BY id",
            (TENANT, document_id))
        return [dict(r) for r in cur.fetchall()]


# ── migration ─────────────────────────────────────────────────────────────────


class TestMigration:
    @staticmethod
    def _narrow_to_wave2(conn):
        """Recreate the pre-wave-4 CHECK in this per-test clone. The migration is now
        registered, so the template already carries the wide CHECK; narrowing it here
        makes 'before apply' a state the test owns instead of one it assumes."""
        allowed = ", ".join("'" + d + "'" for d in WAVE2_GATE_DECISIONS)
        with conn.cursor() as cur:
            cur.execute("ALTER TABLE kb_gate_log DROP CONSTRAINT IF EXISTS kb_gate_log_decision_chk")
            cur.execute("ALTER TABLE kb_gate_log ADD CONSTRAINT kb_gate_log_decision_chk "
                        f"CHECK (decision IN ({allowed}))")
        conn.commit()

    def test_applies_twice_clean_and_schema_complete(self):
        """v3 (kb-v2-port T-2, R-26): the CHECK has ONE writer (``kb_feedback_wave``);
        this step only VERIFIES it. On the migrated template it is complete and a
        repeated apply is a no-op that never raises."""
        with kb_connection() as conn:
            assert migration.schema_complete(conn) is True
            migration.apply_postgres(conn)
            conn.commit()
            migration.apply_postgres(conn)
            conn.commit()
            assert migration.schema_complete(conn) is True

    def test_a_narrow_check_fails_loud_instead_of_dropping_journal_rows(self):
        """A narrower CHECK (the v2 pre-wave-4 shape) is refused loudly: the step writes
        no DDL, so silently passing would make ``log_gate`` reject document events."""
        with kb_connection() as conn:
            self._narrow_to_wave2(conn)
            assert migration.schema_complete(conn) is False
            with conn.cursor() as cur:
                cur.execute("SAVEPOINT s1")
                with pytest.raises(psycopg.errors.CheckViolation):
                    cur.execute(
                        "INSERT INTO kb_gate_log (tenant_id, subject_kind, decision) "
                        "VALUES (%s, 'document', 'created')", (TENANT,))
                cur.execute("ROLLBACK TO SAVEPOINT s1")
            with pytest.raises(RuntimeError, match="does not admit"):
                migration.apply_postgres(conn)

    def test_the_final_check_admits_every_document_verb(self):
        with kb_connection() as conn:
            with conn.cursor() as cur:
                for decision in migration.DOC_LIFECYCLE_DECISIONS:
                    cur.execute(
                        "INSERT INTO kb_gate_log (tenant_id, subject_kind, decision) "
                        "VALUES (%s, 'document', %s)", (TENANT, decision))
            conn.commit()

    def test_wave2_verbs_still_valid(self):
        """Widening is additive — every FAQ verb the wave-2 CHECK admitted still is."""
        with kb_connection() as conn:
            _apply(conn)
            with conn.cursor() as cur:
                for decision in WAVE2_GATE_DECISIONS:
                    cur.execute(
                        "INSERT INTO kb_gate_log (tenant_id, subject_kind, decision) "
                        "VALUES (%s, 'faq', %s)", (TENANT, decision))
            conn.commit()


# ── verb map ───────────────────────────────────────────────────────────────────


class TestJournalVerbs:
    def test_every_verb_writes_one_mapped_row(self):
        with kb_connection() as conn:
            _apply(conn)
            doc_id = _ingest(conn)
            for verb, (decision, reason_code) in doc_lifecycle_journal.DOC_LIFECYCLE_GATE.items():
                before = len(_gate_rows(conn, doc_id))
                row_id = doc_lifecycle_journal.journal(
                    conn, TENANT, verb=verb, document_id=doc_id,
                    actor="finance.lead", actor_role="finance.lead")
                conn.commit()
                assert isinstance(row_id, int) and row_id > 0
                rows = _gate_rows(conn, doc_id)
                assert len(rows) == before + 1
                latest = rows[-1]
                assert latest["subject_kind"] == "document"
                assert latest["decision"] == decision
                assert latest["reason_code"] == reason_code
                assert latest["actor"] == "finance.lead"

    def test_actor_optional_for_automatic_paths(self):
        with kb_connection() as conn:
            _apply(conn)
            doc_id = _ingest(conn)
            doc_lifecycle_journal.journal(
                conn, TENANT, verb="superseded", document_id=doc_id)
            conn.commit()
            rows = _gate_rows(conn, doc_id)
            assert rows[-1]["actor"] == ""


class TestUnknownVerbFailsLoud:
    def test_invented_verb_raises_and_writes_nothing(self):
        with kb_connection() as conn:
            _apply(conn)
            doc_id = _ingest(conn)
            before = len(_gate_rows(conn, doc_id))
            with pytest.raises(KeyError):
                doc_lifecycle_journal.journal(
                    conn, TENANT, verb="frobnicated", document_id=doc_id)
            conn.rollback()
            assert len(_gate_rows(conn, doc_id)) == before


# ── lifecycle wiring ─────────────────────────────────────────────────────────────


class TestLifecycleWired:
    def test_archive_then_restore_journal(self):
        with kb_connection() as conn:
            _apply(conn)
            doc_id = _ingest(conn)
            assert source_store.archive_document(
                conn, TENANT, doc_id, actor="finance.lead") is True
            conn.commit()
            assert source_store.restore_document(
                conn, TENANT, doc_id, actor="finance.lead") is True
            conn.commit()
            decisions = [r["reason_code"] for r in _gate_rows(conn, doc_id)]
            assert "document_archived" in decisions
            assert "document_restored" in decisions

    def test_mark_ready_journals_created_only_on_ready(self):
        with kb_connection() as conn:
            _apply(conn)
            doc_id = _ingest(conn)
            # Force back to processing then mark_ready with tenant → a 'created' row.
            with conn.cursor() as cur:
                cur.execute("UPDATE kb_document SET status='processing' WHERE id=%s",
                            (doc_id,))
            conn.commit()
            status = doc_ingest.mark_ready(conn, doc_id, tenant_id=TENANT,
                                           actor="finance.lead")
            conn.commit()
            assert status == "ready"
            reasons = [r["reason_code"] for r in _gate_rows(conn, doc_id)]
            assert reasons.count("document_created") == 1

    def test_mark_ready_ocr_does_not_journal_created(self):
        with kb_connection() as conn:
            _apply(conn)
            doc_id = _ingest(conn)
            with conn.cursor() as cur:
                cur.execute("UPDATE kb_document SET status='processing' WHERE id=%s",
                            (doc_id,))
            conn.commit()
            status = doc_ingest.mark_ready(
                conn, doc_id, provenance=doc_ingest.OCR_PROVENANCE, tenant_id=TENANT)
            conn.commit()
            assert status == doc_ingest.OCR_REVIEW_STATUS
            reasons = [r["reason_code"] for r in _gate_rows(conn, doc_id)]
            assert "document_created" not in reasons

    def test_mark_ready_without_tenant_keeps_old_behaviour(self):
        with kb_connection() as conn:
            _apply(conn)
            doc_id = _ingest(conn)
            with conn.cursor() as cur:
                cur.execute("UPDATE kb_document SET status='processing' WHERE id=%s",
                            (doc_id,))
            conn.commit()
            status = doc_ingest.mark_ready(conn, doc_id)  # no tenant_id
            conn.commit()
            assert status == "ready"
            reasons = [r["reason_code"] for r in _gate_rows(conn, doc_id)]
            assert "document_created" not in reasons

    def test_supersede_previous_journals_each_retired(self):
        with kb_connection() as conn:
            _apply(conn)
            # Distinct doc_codes so the date-supersede pass at ingest does not retire
            # either one; we drive an EXPLICIT supersede by id below.
            old_id = _ingest(conn, markdown="Quy định QĐ-2026-201 v1.\n\nĐiều 1. A\nNội dung v1.",
                             doc_code="QĐ-2026-201", title="v1")
            new_id = _ingest(conn, markdown="Quy định QĐ-2026-202 v2.\n\nĐiều 1. A\nNội dung v2.",
                             doc_code="QĐ-2026-202", title="v2")
            # supersede_previous only retires while the NEW doc is itself ``ready``
            # (TD-0374) and the OLD doc is ``ready`` — assert the precondition so a
            # failure here is never mistaken for a missing journal row.
            with conn.cursor() as cur:
                cur.execute("SELECT id, status FROM kb_document WHERE id IN (%s,%s)",
                            (old_id, new_id))
                statuses = {int(r["id"]): r["status"] for r in cur.fetchall()}
            assert statuses[old_id] == "ready" and statuses[new_id] == "ready"
            retired = doc_ingest.supersede_previous(
                conn, TENANT, new_document_id=new_id, supersedes_id=old_id,
                source_id=None, external_id=None)
            conn.commit()
            assert old_id in retired
            reasons = [r["reason_code"] for r in _gate_rows(conn, old_id)]
            assert reasons.count("document_superseded") == 1


# ── R-22 hard constraint: no second source of truth on kb_document ───────────────


class TestNoActorColumnOnDocument:
    def test_kb_document_has_no_actor_columns(self):
        with kb_connection() as conn:
            _apply(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema='public' AND table_name='kb_document'")
                cols = {r["column_name"] for r in cur.fetchall()}
            assert "created_by" not in cols
            assert "updated_by" not in cols
