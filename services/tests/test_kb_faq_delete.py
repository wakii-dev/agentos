"""R-32 (T-13) — FAQ soft-delete keeps the audit trail, never a hard delete.

Each test is RED when the fix is reverted (the spec's red-when-removed rule):

* **soft-delete flips status + writes ONE journal row** with the ``deleted`` decision,
  the actor and the actor's ROLE (R-19), and DROPS the embedding — red if the status
  were not persisted, if the verdict were the wrong one, or if the journal were skipped.
* **the row survives** — ``deleted`` is a status flip, so a direct ``SELECT`` still
  finds the row and its revision history grows; red if any hard ``DELETE`` sneaks in.
* **hidden from the serving path** — the T1 serving filter is ``status = 'published'``,
  so a deleted FAQ cannot be answered; red if it were left published.
* **permission is AD-3** — only a role that ``may_act`` on the FAQ's chain may delete
  (same authority as reject, no new permission); a plain reader is refused with
  ``DeleteNotPermitted``.
* **restore never resurrects it (R-32)** — a source-document archive→restore cycle, the
  one path that DOES auto-restore FAQ, leaves a soft-deleted row deleted; red if
  ``delete_faq`` used a status the restore query walks (e.g. ``archived``/``retracted``).
* **idempotent** — a second delete of an already-deleted row is a no-op with no second
  journal line (``faq_gate.verify_deletable``).
* **migration** — the three CHECKs admit ``deleted`` and apply cleanly twice.

Runs on the per-test PostgreSQL clone (the autouse PG isolation fixture rebinds
``app._store``) through the REAL writers — ``faq_lifecycle.delete_faq`` +
``faq_store.log_gate`` + the real migration — so nothing here is a mock of the thing
under test.
"""
from __future__ import annotations

import pytest

from services.api._kb_db import kb_connection
from services.runtime.knowledge import faq_gate, faq_lifecycle, faq_store, source_store
from services.runtime.migrations import kb_faq_delete_wave4 as mig

from ._kb_doc_fixtures import TENANT, doc, doc_status, faq_row, publish_faq

#: Floor-chain roles (seeded ``SEED_STAGES``): ``hr.approver`` may act on the release
#: stage, so it may delete (AD-3). ``platform.admin`` overrides every stage.
APPROVER = ("hr.approver",)
ADMIN_ROLE = ("platform.admin",)
#: A read-only identity that owns NO chain stage ⇒ may not delete.
READER_ROLES = ("kb.read",)


@pytest.fixture(autouse=True)
def _apply_delete_migration():
    """Widen the clone's CHECKs to admit ``deleted`` before each test.

    The orchestrator registers ``kb_faq_delete_wave4`` in ``migrations/__init__.py``
    (this slice does not edit that file), so on a bare per-test clone the status +
    decision CHECKs are still the pre-R-32 narrow set. Applying the module directly —
    exactly what the exit gate expects ("tests apply your module directly") — makes the
    suite self-contained and still exercises the REAL migration.
    """
    with kb_connection() as conn:
        mig.apply_postgres(conn)
        conn.commit()
    yield


# ── helpers ──────────────────────────────────────────────────────────────────


def _delete(faq_id: int, *, actor: str = "hr.boss", roles=APPROVER, reason: str = ""):
    with kb_connection() as conn:
        out = faq_lifecycle.delete_faq(conn, TENANT, faq_id, actor=actor, roles=roles,
                                       reason=reason)
        conn.commit()
    return out


def _gate_rows(faq_id: int, *, decision: str | None = None) -> list[dict]:
    sql = ("SELECT decision, reason_code, detail, actor, actor_role FROM kb_gate_log "
           "WHERE tenant_id = %s AND subject_kind = 'faq' AND subject_id = %s")
    params: list = [TENANT, int(faq_id)]
    if decision is not None:
        sql += " AND decision = %s"
        params.append(decision)
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(sql + " ORDER BY id", tuple(params))
        return [dict(r) for r in cur.fetchall()]


def _raw_select(faq_id: int) -> dict | None:
    """Bypass every store filter — the row is GONE only if a hard DELETE happened."""
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT id, status, embedding IS NOT NULL AS has_emb "
                    "FROM kb_faq WHERE id = %s AND tenant_id = %s", (int(faq_id), TENANT))
        row = cur.fetchone()
    return dict(row) if row else None


def _revision_count(faq_id: int) -> int:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM kb_faq_revision WHERE faq_id = %s "
                    "AND tenant_id = %s", (int(faq_id), TENANT))
        return int(cur.fetchone()["n"])


# ── soft-delete effect + audit ───────────────────────────────────────────────


class TestSoftDelete:
    def test_delete_flips_status_and_journals_once(self):
        faq_id = publish_faq(doc())

        updated = _delete(faq_id)

        assert updated is not None and updated["status"] == mig.STATUS_DELETED
        rows = _gate_rows(faq_id, decision=mig.DECISION_DELETED)
        assert len(rows) == 1
        entry = rows[0]
        assert entry["actor"] == "hr.boss"
        assert entry["actor_role"] == "hr.approver"      # R-19: the role, not just the user
        assert entry["reason_code"] == faq_gate.REASON_MANUAL

    def test_delete_records_the_reason(self):
        faq_id = publish_faq(doc())
        _delete(faq_id, reason="trùng nội dung, gỡ theo yêu cầu BU")
        assert _gate_rows(faq_id, decision=mig.DECISION_DELETED)[0]["detail"] == \
            "trùng nội dung, gỡ theo yêu cầu BU"

    def test_row_survives_the_delete_no_hard_delete(self):
        faq_id = publish_faq(doc())
        before = _revision_count(faq_id)

        _delete(faq_id)

        raw = _raw_select(faq_id)
        assert raw is not None, "soft-delete must NOT remove the row"
        assert raw["status"] == mig.STATUS_DELETED
        assert raw["has_emb"] is False, "embedding dropped so it cannot serve"
        assert _revision_count(faq_id) == before + 1, "history is appended, not lost"

    def test_deleted_faq_is_not_served(self):
        """The serving boundary is ``status = 'published'`` — a deleted row is out of
        T1 by construction, no second check to forget."""
        faq_id = publish_faq(doc())
        _delete(faq_id)
        row = faq_row(faq_id)
        assert row["status"] == mig.STATUS_DELETED
        assert row["status"] != faq_store.STATUS_PUBLISHED

    def test_second_delete_is_a_no_op(self):
        faq_id = publish_faq(doc())
        _delete(faq_id)
        again = _delete(faq_id)                           # idempotent
        assert again is not None and again["status"] == mig.STATUS_DELETED
        assert len(_gate_rows(faq_id, decision=mig.DECISION_DELETED)) == 1

    def test_missing_faq_returns_none(self):
        assert _delete(10_000_001) is None


# ── permission (AD-3) ─────────────────────────────────────────────────────────


class TestDeletePermission:
    def test_role_that_may_act_may_delete(self):
        faq_id = publish_faq(doc())
        assert _delete(faq_id, roles=APPROVER)["status"] == mig.STATUS_DELETED

    def test_platform_admin_may_delete(self):
        faq_id = publish_faq(doc())
        assert _delete(faq_id, roles=ADMIN_ROLE)["status"] == mig.STATUS_DELETED

    def test_reader_is_refused(self):
        faq_id = publish_faq(doc())
        with pytest.raises(faq_lifecycle.DeleteNotPermitted):
            _delete(faq_id, roles=READER_ROLES)
        # unchanged + nothing journalled
        assert faq_row(faq_id)["status"] == faq_store.STATUS_PUBLISHED
        assert _gate_rows(faq_id, decision=mig.DECISION_DELETED) == []


# ── restore never resurrects a soft-deleted FAQ (R-32) ───────────────────────


class TestRestoreDoesNotResurrect:
    def test_document_archive_then_restore_leaves_deleted_faq_deleted(self):
        document_id = doc()
        faq_id = publish_faq(document_id)
        _delete(faq_id)
        assert faq_row(faq_id)["status"] == mig.STATUS_DELETED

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
        _delete(faq_id)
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
