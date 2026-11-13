"""R-32 (T-13) → spec kb-doc-faq-lifecycle D-13: the FAQ delete door is RETIRED.

The requirement doc has no "xoá FAQ": an FAQ ends as Huỷ (with a cancel reason code) or
Đã gỡ (with a removal code) — ``faq_delete.cancel_faq`` / ``remove_faq``, pinned in
``test_kb_faq_governance.py``. What stays pinned HERE (red-when-reverted):

* **the door refuses everybody** — ``faq_lifecycle.delete_faq`` (the re-exported name)
  raises :class:`DeleteNotPermitted` for every role, platform admin and both chain
  levels included, writes nothing and journals nothing. The R-32 soft-delete tests
  (status flip, reason, idempotence, AD-3 permission) were DELETED with the behaviour.
* **a legacy ``deleted`` row is never resurrected** — rows soft-deleted before D-13
  still exist; a source-document archive→restore cycle (the one path that DOES
  auto-restore FAQ) leaves them deleted.
* **migration** — the three CHECKs still admit ``deleted`` and apply cleanly twice
  (existing rows keep a legal status).

Runs on the per-test PostgreSQL clone through the REAL writers.
"""
from __future__ import annotations

import pytest

from services.api._kb_db import kb_connection
from services.runtime.knowledge import faq_gate, faq_lifecycle, faq_store, source_store
from services.runtime.migrations import kb_faq_delete_wave4 as mig

from ._kb_doc_fixtures import TENANT, doc, doc_status, faq_row, publish_faq

#: Every kind of caller the old door admitted — none may delete any more.
EVERY_ROLE_SET = (("hr.approver",), ("platform.admin",), ("kb.author",), ("kb.lead",),
                  ("hr.lead",), ("kb.read",))


@pytest.fixture(autouse=True)
def _apply_delete_migration():
    """Widen the clone's CHECKs to admit ``deleted`` (the module applied directly, so
    the suite is self-contained and still runs the REAL migration)."""
    with kb_connection() as conn:
        mig.apply_postgres(conn)
        conn.commit()
    yield


def _gate_rows(faq_id: int) -> list[dict]:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT decision FROM kb_gate_log WHERE tenant_id = %s AND "
                    "subject_kind = 'faq' AND subject_id = %s ORDER BY id",
                    (TENANT, int(faq_id)))
        return [dict(r) for r in cur.fetchall()]


def _legacy_soft_delete(faq_id: int) -> None:
    """A row soft-deleted BEFORE D-13 (the status the retired door used to write)."""
    with kb_connection() as conn:
        faq_store.update_faq(conn, TENANT, faq_id, status=mig.STATUS_DELETED,
                             embedding=None)
        conn.commit()


# ── the door is retired ──────────────────────────────────────────────────────


class TestDeleteDoorIsRetired:
    @pytest.mark.parametrize("roles", EVERY_ROLE_SET)
    def test_every_caller_is_refused_and_nothing_changes(self, roles):
        faq_id = publish_faq(doc())
        journal = _gate_rows(faq_id)
        with kb_connection() as conn:
            with pytest.raises(faq_lifecycle.DeleteNotPermitted) as caught:
                faq_lifecycle.delete_faq(conn, TENANT, faq_id, actor="someone",
                                         roles=roles, reason="xoá")
            conn.rollback()
        assert "Huỷ" in caught.value.message_vi and "Gỡ" in caught.value.message_vi
        assert faq_row(faq_id)["status"] == faq_store.STATUS_PUBLISHED
        assert _gate_rows(faq_id) == journal, "a refused delete journals nothing"


# ── restore never resurrects a (legacy) soft-deleted FAQ (R-32) ──────────────


class TestRestoreDoesNotResurrect:
    def test_document_archive_then_restore_leaves_deleted_faq_deleted(self):
        document_id = doc()
        faq_id = publish_faq(document_id)
        _legacy_soft_delete(faq_id)

        # The one path that DOES auto-restore FAQ: archive the source, then restore it.
        with kb_connection() as conn:
            source_store.archive_document(conn, TENANT, document_id)
            conn.commit()
        with kb_connection() as conn:
            source_store.restore_document(conn, TENANT, document_id)
            conn.commit()

        assert doc_status(document_id) == "ready"
        assert faq_row(faq_id)["status"] == mig.STATUS_DELETED, \
            "a human soft-delete must survive a source archive→restore cycle"

    def test_restore_for_document_skips_deleted_rows(self):
        document_id = doc()
        faq_id = publish_faq(document_id)
        _legacy_soft_delete(faq_id)
        with kb_connection() as conn:
            restored = faq_lifecycle.restore_for_document(conn, TENANT, document_id)
            conn.commit()
        assert faq_id not in restored
        assert faq_row(faq_id)["status"] == mig.STATUS_DELETED


# ── migration vocabulary ──────────────────────────────────────────────────────


class TestMigration:
    def test_checks_admit_deleted_and_are_idempotent(self):
        # Tests apply the module DIRECTLY (registration in migrations/__init__.py is the
        # orchestrator's step) — so this must not assume it already ran on the clone.
        with kb_connection() as conn:
            mig.apply_postgres(conn)
            assert mig.schema_complete(conn)
            mig.apply_postgres(conn)          # second apply is a clean no-op
            assert mig.schema_complete(conn)

    def test_deleted_is_in_the_widened_vocabulary(self):
        assert mig.STATUS_DELETED in mig.FAQ_STATUSES_WITH_DELETE
        assert mig.DECISION_DELETED in mig.GATE_DECISIONS_WITH_DELETE

    def test_verify_deletable_rejects_a_second_delete(self):
        assert faq_gate.verify_deletable(faq_store.STATUS_PUBLISHED).ok
        assert not faq_gate.verify_deletable(mig.STATUS_DELETED).ok
