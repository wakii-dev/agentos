"""Tests for G10 — Worker Type Proposals review queue."""
from __future__ import annotations

import pytest

from services.runtime.skill_types import list_skill_types, _SKILL_TYPES
from services.runtime.skill_types.proposals import (
    approve_proposal,
    edit_proposal,
    list_proposals,
    propose_type,
    reject_proposal,
    reset_store,
    withdraw_proposal,
)


VALID_SCHEMA = {
    "type": "object",
    "properties": {
        "mode": {"type": "string"},
        "threshold": {"type": "number"},
    },
}


def _truncate_proposals_store() -> None:
    """PG-only harness isolation: ``reset_store()`` only drops the in-memory
    singleton, but the Postgres backend's rows live in the per-worker test DB and
    persist across tests (and across pytest runs). The global-count assertions
    (``len(list_proposals()) == 1``) therefore saw proposals seeded by earlier
    tests. After ``reset_store()`` re-resolves the backend, clear the table so each
    test starts from an empty proposal store — the in-memory isolation the suite
    was written for. No-op for the in-memory backend (no ``_conn`` — ``reset_store``
    already handed back a clean instance)."""
    from services.runtime.skill_types.proposals import _get_store

    store = _get_store()
    if getattr(store, "_conn", None) is None:
        return  # in-memory backend — already clean after reset_store()
    try:
        with store._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM skill_type_proposals")
            conn.commit()
    except Exception:  # noqa: BLE001 — table absent / transient: nothing to isolate
        pass


@pytest.fixture(autouse=True)
def _clean(monkeypatch, tmp_path):
    """Reset store + clear the proposal table for each test (true per-test isolation)."""
    proposals_file = str(tmp_path / "proposals.json")
    monkeypatch.setenv("SKILL_TYPE_PROPOSALS_PATH", proposals_file)
    reset_store()
    _truncate_proposals_store()
    # Snapshot registry to restore after test
    original_types = set(_SKILL_TYPES.keys())
    yield
    reset_store()
    _truncate_proposals_store()
    # Remove any types registered during test
    for key in list(_SKILL_TYPES.keys()):
        if key not in original_types:
            del _SKILL_TYPES[key]


class TestProposeListApprove:
    def test_propose_and_list(self):
        p = propose_type("custom_fetch", "Need custom fetcher", VALID_SCHEMA, "user1")
        assert p["status"] == "pending"
        assert p["proposed_id"] == "custom_fetch"

        pending = list_proposals("pending")
        assert len(pending) == 1
        assert pending[0]["id"] == p["id"]

    def test_approve_registers_type(self):
        p = propose_type("new_validator", "Validation needed", VALID_SCHEMA, "user1")
        approved = approve_proposal(p["id"], "admin1")
        assert approved["status"] == "approved"

        # Type should now be in registry
        type_ids = [t["type_id"] for t in list_skill_types()]
        assert "new_validator" in type_ids

    def test_approve_without_register(self):
        p = propose_type("no_reg_type", "Test", VALID_SCHEMA, "user1")
        approved = approve_proposal(p["id"], "admin1", register=False)
        assert approved["status"] == "approved"

        # Should NOT be registered
        type_ids = [t["type_id"] for t in list_skill_types()]
        assert "no_reg_type" not in type_ids


class TestReject:
    def test_reject_not_registered(self):
        p = propose_type("bad_type", "Not needed", VALID_SCHEMA, "user1")
        rejected = reject_proposal(p["id"], "admin1", "Not useful")
        assert rejected["status"] == "rejected"
        assert rejected["rejection_reason"] == "Not useful"

        # Should NOT be registered
        type_ids = [t["type_id"] for t in list_skill_types()]
        assert "bad_type" not in type_ids


class TestDuplicatePending:
    def test_duplicate_raises(self):
        propose_type("dup_type", "First", VALID_SCHEMA, "user1")
        with pytest.raises(ValueError, match="already pending"):
            propose_type("dup_type", "Second", VALID_SCHEMA, "user2")

    def test_after_reject_can_repropose(self):
        p = propose_type("dup_type2", "First", VALID_SCHEMA, "user1")
        reject_proposal(p["id"], "admin", "nope")
        # Should not raise — no longer pending
        p2 = propose_type("dup_type2", "Second attempt", VALID_SCHEMA, "user1")
        assert p2["status"] == "pending"


class TestConcurrentDecision:
    """R-B3 multi-replica safety: a status-guarded transition rejects a second
    decision on an already-decided proposal (mirrors store.decide_approval)."""

    def test_double_approve_raises_not_pending(self):
        p = propose_type("race_type", "reason", VALID_SCHEMA, "user1")
        approve_proposal(p["id"], "admin1")
        with pytest.raises(ValueError, match="not pending"):
            approve_proposal(p["id"], "admin2")

    def test_reject_after_approve_raises_not_pending(self):
        p = propose_type("race_type2", "reason", VALID_SCHEMA, "user1")
        approve_proposal(p["id"], "admin1")
        with pytest.raises(ValueError, match="not pending"):
            reject_proposal(p["id"], "admin2", "too late")

    def test_transition_guard_blocks_stale_write(self):
        """A row already moved out of 'pending' cannot be transitioned again —
        the guard returns False rather than clobbering the decided state."""
        from services.runtime.skill_types.proposals import _get_store
        p = propose_type("race_type3", "reason", VALID_SCHEMA, "user1")
        approve_proposal(p["id"], "admin1")
        store = _get_store()
        stale = dict(store.get(p["id"]))
        stale["status"] = "rejected"
        assert store.transition(stale, expected_status="pending") is False
        # Stored state is unchanged (still approved).
        assert store.get(p["id"])["status"] == "approved"


class TestSchemaValidation:
    def test_missing_type_raises(self):
        bad_schema = {"properties": {"x": {"type": "string"}}}
        with pytest.raises(ValueError, match="missing 'type'"):
            propose_type("bad1", "reason", bad_schema, "user1")

    def test_missing_properties_raises(self):
        bad_schema = {"type": "object"}
        with pytest.raises(ValueError, match="missing 'properties'"):
            propose_type("bad2", "reason", bad_schema, "user1")

    def test_not_dict_raises(self):
        with pytest.raises(ValueError, match="must be a dict"):
            propose_type("bad3", "reason", "not a dict", "user1")  # type: ignore[arg-type]


class TestHistoryAuditTrail:
    def test_propose_has_history(self):
        p = propose_type("hist_type", "reason", VALID_SCHEMA, "user1")
        assert len(p["history"]) == 1
        assert p["history"][0]["action"] == "proposed"
        assert p["history"][0]["by"] == "user1"

    def test_approve_appends_history(self):
        p = propose_type("hist2", "reason", VALID_SCHEMA, "user1")
        approved = approve_proposal(p["id"], "admin1")
        assert len(approved["history"]) == 2
        assert approved["history"][1]["action"] == "approved"
        assert approved["history"][1]["by"] == "admin1"

    def test_reject_appends_history(self):
        p = propose_type("hist3", "reason", VALID_SCHEMA, "user1")
        rejected = reject_proposal(p["id"], "admin1", "bad idea")
        assert len(rejected["history"]) == 2
        assert rejected["history"][1]["action"] == "rejected"
        assert rejected["history"][1]["reason"] == "bad idea"


class TestEditProposal:
    def test_edit_reason_and_schema_appends_history(self):
        p = propose_type("edit_type", "old reason", VALID_SCHEMA, "user1")
        new_schema = {"type": "object", "properties": {"x": {"type": "integer"}}}
        edited = edit_proposal(
            p["id"], by="user1", reason="new reason", suggested_config_schema=new_schema,
        )
        assert edited["reason"] == "new reason"
        assert edited["suggested_config_schema"] == new_schema
        # history: proposed + edited
        assert edited["history"][-1]["action"] == "edited"
        assert edited["history"][-1]["by"] == "user1"
        assert set(edited["history"][-1]["fields"]) == {"reason", "suggested_config_schema"}

    def test_edit_non_pending_raises(self):
        p = propose_type("edit_type2", "reason", VALID_SCHEMA, "user1")
        approve_proposal(p["id"], "admin1")
        with pytest.raises(ValueError, match="not pending"):
            edit_proposal(p["id"], by="user1", reason="late edit")

    def test_edit_invalid_schema_raises(self):
        p = propose_type("edit_type3", "reason", VALID_SCHEMA, "user1")
        with pytest.raises(ValueError, match="missing 'properties'"):
            edit_proposal(p["id"], by="user1", suggested_config_schema={"type": "object"})

    def test_edit_missing_raises_keyerror(self):
        with pytest.raises(KeyError):
            edit_proposal("does-not-exist", by="user1", reason="x")


class TestWithdrawProposal:
    def test_withdraw_pending_sets_status_and_history(self):
        p = propose_type("wd_type", "reason", VALID_SCHEMA, "user1")
        wd = withdraw_proposal(p["id"], by="user1")
        assert wd["status"] == "withdrawn"
        assert wd["withdrawn_by"] == "user1"
        assert wd["history"][-1]["action"] == "withdrawn"
        assert wd["history"][-1]["by"] == "user1"

    def test_withdraw_non_pending_raises(self):
        p = propose_type("wd_type2", "reason", VALID_SCHEMA, "user1")
        approve_proposal(p["id"], "admin1")
        with pytest.raises(ValueError, match="not pending"):
            withdraw_proposal(p["id"], by="user1")

    def test_repropose_after_withdraw_allowed(self):
        p = propose_type("wd_type3", "first", VALID_SCHEMA, "user1")
        withdraw_proposal(p["id"], by="user1")
        # No longer pending → re-proposing the same id must not raise.
        p2 = propose_type("wd_type3", "second", VALID_SCHEMA, "user1")
        assert p2["status"] == "pending"


class TestMigrationWithdrawnConstraint:
    def test_ddl_includes_withdrawn(self):
        from services.runtime.migrations.skill_type_proposals import POSTGRES_DDL
        joined = "\n".join(POSTGRES_DDL)
        # v3 declares the full status vocabulary ONCE, inline in CREATE TABLE. The v2
        # "widen the CHECK for withdrawn afterwards" ALTER is gone (a fresh database is
        # created with the final CHECK), so ``withdrawn`` now appears exactly once —
        # asserting >= 2 would be asserting the deleted repair step still exists.
        assert "withdrawn" in joined
        assert joined.count("withdrawn") == 1
        # Status stored as TEXT (never int/bool) — the column is declared TEXT.
        assert "status       TEXT" in joined or "status TEXT" in joined.replace("  ", " ")

    def test_apply_postgres_idempotent(self):
        """apply_postgres runs every DDL statement; re-running must be a no-op.
        In-memory tests do not exercise the real CHECK, so we assert the DDL
        is re-runnable against a fake cursor (DROP IF EXISTS + named ADD pattern)."""
        from services.runtime.migrations.skill_type_proposals import apply_postgres

        executed: list[str] = []

        class _FakeCursor:
            def execute(self, sql):
                executed.append(sql)
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False

        class _FakeConn:
            def cursor(self):
                return _FakeCursor()
            def commit(self):
                pass

        conn = _FakeConn()
        apply_postgres(conn)
        first = list(executed)
        executed.clear()
        # Re-apply — same statements, no error (DROP CONSTRAINT IF EXISTS makes
        # the ADD CONSTRAINT safe to repeat).
        apply_postgres(conn)
        assert executed == first
        # v3: no DROP/ADD CONSTRAINT repair pair — the CHECK is inline and named, and
        # every statement is self-guarded so re-running is a no-op.
        assert not any("DROP CONSTRAINT" in s for s in first)
        assert any("withdrawn" in s and "CREATE TABLE IF NOT EXISTS" in s for s in first)


class TestPersistenceRoundTrip:
    def test_write_and_read_back(self):
        """Write a proposal, then read it back from the store (R-B3 — store-backed,
        no JSON file). Postgres gives true cross-process durability in prod; the
        test backend is the in-memory store, which persists across calls within
        the process (until reset_store())."""
        p = propose_type("persist_type", "test persistence", VALID_SCHEMA, "user1")

        # Read back via the store — same id + fields, no separate reset/reload.
        proposals = list_proposals()
        assert len(proposals) == 1
        assert proposals[0]["id"] == p["id"]
        assert proposals[0]["proposed_id"] == "persist_type"

    def test_status_change_persists(self):
        """An approve mutates the stored row, observable on a fresh list()."""
        p = propose_type("persist_type2", "test", VALID_SCHEMA, "user1")
        approve_proposal(p["id"], "admin1")
        reread = [x for x in list_proposals() if x["id"] == p["id"]]
        assert len(reread) == 1
        assert reread[0]["status"] == "approved"
        assert reread[0]["approved_by"] == "admin1"
