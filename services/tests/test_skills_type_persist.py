"""T-31 — an approved skill TYPE is durable and comes back at boot.

The gap being closed: approving a proposal only called ``register_skill_type``,
which mutates an in-process dict. The type was therefore lost on restart and
absent on every other replica, so a skill referencing it broke after a deploy.
Now the approval writes a ``skill_types`` row (``origin='proposal'``) and
``seed_and_load_registry`` — already called at API boot by ``_app_bootstrap`` —
re-registers it.

These tests use the AMBIENT per-test database (the autouse clone fixture), not the
``pg_store`` fixture, because the stores under test resolve their own DSN from
``AGENTOS_DB_URL`` — the same way they do in the app.
"""
from __future__ import annotations

import pytest

from services.runtime.skill_types import _SKILL_TYPES, get_skill_type
from services.runtime.skill_types import proposals
from services.runtime.skill_types import skill_type_store as types_store

TYPE_ID = "bank_statement_sync"

REGISTRATION = {
    "display_name": "Bank Statement Sync",
    "description": "Tải sao kê ngân hàng theo tháng",
    "config_schema": {"type": "object", "properties": {"bank": {"type": "string"}}},
    "delegation_level": 1,
    "execution_mode": "deterministic",
    "category": "transform",
}


@pytest.fixture(autouse=True)
def _clean_registry():
    """Drop the test type from the in-process registry before and after each test.

    The conftest already restores the CODE-canonical registry around every test;
    this only guards the rows these tests add to the DB-backed catalog.
    """
    _SKILL_TYPES.pop(TYPE_ID, None)
    types_store.reset_store()
    proposals.reset_store()
    yield
    _SKILL_TYPES.pop(TYPE_ID, None)
    types_store.reset_store()
    proposals.reset_store()


def read_row(type_id: str = TYPE_ID) -> dict | None:
    import psycopg
    from psycopg.rows import dict_row

    from services.api.config import get_db_url
    with psycopg.connect(get_db_url(), row_factory=dict_row) as conn:
        row = conn.execute("SELECT * FROM skill_types WHERE type_id = %s",
                           (type_id,)).fetchone()
    return dict(row) if row else None


class TestRecordApproved:
    def test_the_type_lands_in_the_catalog(self):
        types_store.record_approved(TYPE_ID, registration=REGISTRATION,
                                    approved_by="an.approver", tenant_id="fptshop")
        row = read_row()
        assert row is not None
        assert row["origin"] == "proposal"
        assert row["approved_by"] == "an.approver"
        assert row["approved_at"] is not None
        assert row["tenant_id"] == "fptshop"
        assert row["label"] == REGISTRATION["display_name"]
        assert row["delegation_level"] == 1
        assert row["spec_json"]["config_schema"] == REGISTRATION["config_schema"]

    def test_recording_twice_is_idempotent(self):
        types_store.record_approved(TYPE_ID, registration=REGISTRATION,
                                    approved_by="a")
        types_store.record_approved(TYPE_ID, registration=REGISTRATION,
                                    approved_by="b")
        row = read_row()
        assert row["approved_by"] == "b", "the latest approval wins, one row stays"

    def test_an_invalid_type_id_is_rejected(self):
        with pytest.raises(types_store.SkillTypeValidationError):
            types_store.record_approved("Not A Valid Id!", registration=REGISTRATION,
                                        approved_by="a")

    def test_a_database_without_the_table_degrades_loudly_but_safely(self, monkeypatch):
        """A not-yet-migrated database must not lose the approval that already
        committed — but it must be the ONLY error that is tolerated."""
        import psycopg

        class _MissingTable:
            def upsert_type(self, row):
                raise psycopg.errors.UndefinedTable('relation "skill_types" missing')

        monkeypatch.setattr(types_store, "_get_store", lambda: _MissingTable())
        out = types_store.record_approved(TYPE_ID, registration=REGISTRATION,
                                         approved_by="a")
        assert out["type_id"] == TYPE_ID

    def test_any_other_database_error_is_not_swallowed(self, monkeypatch):
        class _Broken:
            def upsert_type(self, row):
                raise RuntimeError("disk on fire")

        monkeypatch.setattr(types_store, "_get_store", lambda: _Broken())
        with pytest.raises(RuntimeError, match="disk on fire"):
            types_store.record_approved(TYPE_ID, registration=REGISTRATION,
                                        approved_by="a")


class TestApprovalHookPersists:
    def test_approving_a_proposal_writes_the_durable_row(self):
        proposal = proposals.propose_type(
            TYPE_ID, "Cần tải sao kê tự động",
            {"type": "object", "properties": {"bank": {"type": "string"}}},
            "an.proposer", tenant_id="fptshop")
        proposals.approve_proposal(proposal["id"], "an.approver")
        row = read_row()
        assert row is not None and row["origin"] == "proposal"
        assert row["approved_by"] == "an.approver"
        # and the live registry has it too (the carried behaviour, unchanged)
        assert get_skill_type(TYPE_ID)["display_name"]

    def test_approving_without_registering_does_not_persist(self):
        proposal = proposals.propose_type(
            TYPE_ID, "x", {"type": "object", "properties": {}}, "an.proposer")
        proposals.approve_proposal(proposal["id"], "an.approver", register=False)
        assert read_row() is None


class TestBootRestoresApprovedTypes:
    def test_the_type_survives_a_restart(self):
        """Simulates the restart that used to lose it: persist, wipe the in-process
        registry, then run the boot entrypoint ``_app_bootstrap`` already calls."""
        types_store.record_approved(TYPE_ID, registration=REGISTRATION,
                                    approved_by="an.approver")
        _SKILL_TYPES.pop(TYPE_ID, None)
        types_store.reset_store()
        assert TYPE_ID not in _SKILL_TYPES, "precondition: the restart lost it"

        types_store.seed_and_load_registry()

        entry = get_skill_type(TYPE_ID)
        assert entry["display_name"] == REGISTRATION["display_name"]
        assert entry["config_schema"] == REGISTRATION["config_schema"]
        assert int(entry["delegation_level"]) == 1
        assert entry["execution_mode"] == "deterministic"
        assert entry["category"] == "transform"

    def test_a_restored_type_can_own_a_skill(self):
        """The point of persisting: a skill of that type still validates after a
        restart instead of failing with an unknown type."""
        from services.runtime.skills import store as skills

        types_store.record_approved(TYPE_ID, registration=REGISTRATION,
                                    approved_by="an.approver")
        _SKILL_TYPES.pop(TYPE_ID, None)
        types_store.reset_store()
        types_store.seed_and_load_registry()
        assert TYPE_ID in _SKILL_TYPES, "the boot restore must bring the type back"

        from services.api.app import get_store
        store = get_store()
        row = skills.create_skill(store, "fptshop", skill_type=TYPE_ID,
                                  name="Sao kê MB", actor_sub="an.owner")
        assert row["skill_type"] == TYPE_ID

    def test_a_malformed_row_is_skipped_without_breaking_the_rest(self):
        """One bad ``spec_json`` must not empty the registry or crash the boot."""
        types_store.record_approved(TYPE_ID, registration=REGISTRATION,
                                    approved_by="a")
        types_store.record_approved("broken_type", registration={},
                                    approved_by="a")
        _SKILL_TYPES.pop(TYPE_ID, None)
        _SKILL_TYPES.pop("broken_type", None)
        types_store.reset_store()

        types_store.seed_and_load_registry()

        assert TYPE_ID in _SKILL_TYPES
        assert "broken_type" not in _SKILL_TYPES
        # the code-registered base types are still there
        assert "fetch" in _SKILL_TYPES

    def test_boot_keeps_overlaying_metadata_on_the_code_types(self):
        """The carried behaviour must not regress: an admin's label edit is still
        applied to a code-registered type at boot."""
        types_store.update_skill_type("fetch", updated_by="an.admin",
                                      label="Tải dữ liệu (đã sửa)")
        types_store.seed_and_load_registry()
        assert _SKILL_TYPES["fetch"]["display_name"] == "Tải dữ liệu (đã sửa)"

    def test_a_database_error_leaves_the_code_registry_standing(self, monkeypatch):
        monkeypatch.setattr(types_store, "list_skill_types",
                            lambda: (_ for _ in ()).throw(RuntimeError("db down")))
        types_store.seed_and_load_registry()
        assert "fetch" in _SKILL_TYPES, "a DB outage must never empty the registry"
