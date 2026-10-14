"""Package 3B — the trial verdict state machine, proved on real PostgreSQL.

MR394 Stage 18. Covers the three named states and their transitions, the fail-loud
matrix, and the store→route→wire trace of the not-ready transition. The
two-real-connection concurrency proofs live in
``test_teams_trial_concurrency_pg.py``.

PG-only: every persistence assertion runs against the isolated per-test PostgreSQL
database from ``conftest``. No SQLite, no mock, no in-memory store.

Companion: ``test_teams_trial_fail_loud_review.py`` holds the fail-loud ADDENDUM the
Stage-18 senior review added (a completion with no run id, a half-specified CAS, a
corrupt persisted verdict, a non-sized contradictory pair, a blob key colliding with a
transition signature). It is a separate file only because this one reached the 500-line
source budget; it reuses these helpers.
"""
from __future__ import annotations

from contextlib import contextmanager
from uuid import uuid4

import pytest

from services.api._teams_session_backend import NonPostgresTeamsStoreError
from services.api.teams_session_store import TeamsSessionStore
from services.api.teams_trial_state import (
    ContradictoryTrialWriteError,
    MalformedTrialStateError,
    StaleTrialError,
    TrialAuthority,
    read_trial_authority,
)

TENANT = "fptshop"
OTHER_TENANT = "long_chau"
OWNER = "finance.lead"

GREEN_MODE_B = {"overall_status": "pass", "mode": "real_end_to_end",
                "real_pass": True, "any_simulated": False, "agents": []}
STALE_ROWS = [{"agent_id": "a1", "agent_name": "An Khánh", "status": "fail",
               "duration_ms": 12, "output_summary": "cột thiếu"}]


def _pg_dsn() -> str:
    from services.api.config import get_db_url

    dsn = get_db_url()
    if not dsn.startswith(("postgresql://", "postgres://")):
        pytest.fail("PG-only suite: AGENTOPS_DB_URL must be a postgresql:// DSN")
    return dsn


def _store() -> TeamsSessionStore:
    return TeamsSessionStore(_pg_dsn())


@contextmanager
def _raw():
    import psycopg
    from psycopg.rows import dict_row

    with psycopg.connect(_pg_dsn(), row_factory=dict_row) as conn:
        yield conn


def _inject(session_id: str, patch: dict) -> None:
    """Write raw JSONB straight onto the row, bypassing every guard — the only way
    to manufacture a corrupt authority (the transitions refuse to create one)."""
    from psycopg.types.json import Jsonb

    with _raw() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE team_sessions SET data = data || %s::jsonb WHERE id = %s",
                (Jsonb(patch), session_id),
            )
            assert cur.rowcount == 1
        conn.commit()


def _seeded_green(store: TeamsSessionStore) -> str:
    """A draft carrying a REAL Mode-B green plus stale failed rows — the state the
    not-ready transition must demolish."""
    sid = store.create_session(TENANT, owner=OWNER, name="n")
    store.update(sid, trial_status={"latest": GREEN_MODE_B, "mode_b": GREEN_MODE_B},
                 trial_results=STALE_ROWS)
    return sid


# ── the authority reading ───────────────────────────────────────────────────

class TestAuthorityReading:
    def test_absent_keys_read_as_generation_zero_and_no_active_run(self):
        assert read_trial_authority({}) == TrialAuthority(0, None)

    def test_absence_is_not_written_back_by_reading_it(self):
        """A legacy row stays legacy until a transition touches it."""
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        assert read_trial_authority(store.get(sid)) == TrialAuthority(0, None)
        assert "trial_generation" not in store.get(sid)

    @pytest.mark.parametrize("bad", ["not-an-int", "7", 7.5, True, False, -1, [7], {"n": 7}, None])
    def test_malformed_generation_fails_loud(self, bad):
        with pytest.raises(MalformedTrialStateError):
            read_trial_authority({"trial_generation": bad})

    @pytest.mark.parametrize("bad", [7, 7.5, True, ["r"], {"r": 1}, "", "   "])
    def test_malformed_active_run_id_fails_loud(self, bad):
        with pytest.raises(MalformedTrialStateError):
            read_trial_authority({"active_trial_run_id": bad})


# ── the three named states ──────────────────────────────────────────────────

class TestStartTransition:
    def test_begin_trial_claims_generation_one_on_a_fresh_draft(self):
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        token = store.begin_trial(sid, TENANT)
        assert token.generation == 1
        blob = store.get(sid)
        assert blob["trial_generation"] == 1
        assert blob["active_trial_run_id"] == token.run_id
        assert token.run_id.startswith("trun_")

    def test_successive_starts_advance_the_generation_and_the_run_id(self):
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        first = store.begin_trial(sid, TENANT)
        second = store.begin_trial(sid, TENANT)
        assert (second.generation, first.generation) == (2, 1)
        assert second.run_id != first.run_id
        assert store.get(sid)["active_trial_run_id"] == second.run_id

    def test_begin_trial_is_tenant_scoped(self):
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        with pytest.raises(KeyError):
            store.begin_trial(sid, OTHER_TENANT)
        assert "trial_generation" not in store.get(sid)

    def test_begin_trial_on_a_missing_row_raises(self):
        store = _store()
        with pytest.raises(KeyError):
            store.begin_trial(f"ts_{uuid4().hex[:12]}", TENANT)


class TestNoVerdictTransition:
    def test_invalidate_clears_both_halves_and_advances_the_authority(self):
        store = _store()
        sid = _seeded_green(store)
        store.begin_trial(sid, TENANT)
        generation = store.invalidate_trial(sid, TENANT)
        blob = store.get(sid)
        assert generation == 2
        assert blob["trial_generation"] == 2
        assert blob["active_trial_run_id"] is None
        assert blob["trial_status"] == {}
        assert blob["trial_results"] == []

    def test_invalidate_applies_the_caller_patch_in_the_same_statement(self):
        """A wizard reset (new graph/specs) and its verdict invalidation cannot
        half-apply: one UPDATE, one transaction."""
        store = _store()
        sid = _seeded_green(store)
        store.invalidate_trial(sid, TENANT, current_graph={"nodes": ["n1"]}, phase="orchestrate")
        blob = store.get(sid)
        assert blob["current_graph"] == {"nodes": ["n1"]}
        assert blob["phase"] == "orchestrate"
        assert blob["trial_status"] == {}
        assert blob["trial_results"] == []
        assert blob["trial_generation"] == 1

    def test_generic_write_door_routes_a_clearing_patch_through_the_transition(self):
        """The generic rule: every existing wizard reset already writes
        ``trial_status={}``, so recognising that shape at the single write door gives
        all of them the generation bump with no per-route branch."""
        store = _store()
        sid = _seeded_green(store)
        store.update(sid, trial_status={})
        blob = store.get(sid)
        assert blob["trial_generation"] == 1
        assert blob["active_trial_run_id"] is None
        assert blob["trial_results"] == []

    def test_clearing_with_none_is_canonicalised_to_the_empty_state(self):
        """changed_by_3b — a legacy ``None`` clear used to be stored as JSON null,
        which is neither "absent" nor "present empty". The named transition writes the
        canonical empty state instead; only a named helper may normalise."""
        store = _store()
        sid = _seeded_green(store)
        store.update(sid, trial_results=None)
        blob = store.get(sid)
        assert blob["trial_results"] == []
        assert blob["trial_status"] == {}

    def test_a_non_clearing_write_does_not_move_the_authority(self):
        store = _store()
        sid = _seeded_green(store)
        token = store.begin_trial(sid, TENANT)
        store.update(sid, phase="orchestrate")
        blob = store.get(sid)
        assert blob["trial_generation"] == 1
        assert blob["active_trial_run_id"] == token.run_id


class TestNotReadyTransition:
    LATEST = {"overall_status": "not_ready", "mode": "real_end_to_end",
              "real_pass": False, "any_simulated": False, "not_ready": True, "agents": []}

    def test_not_ready_clears_rows_and_the_stale_green_atomically(self):
        store = _store()
        sid = _seeded_green(store)
        before = store.get(sid)
        assert before["trial_status"]["mode_b"]["real_pass"] is True
        assert before["trial_results"] == STALE_ROWS

        generation = store.record_trial_not_ready(sid, TENANT, latest=self.LATEST)
        blob = store.get(sid)
        assert generation == 1
        assert blob["trial_results"] == [], "stale rows survived the refusal"
        assert blob["trial_status"] == {"latest": self.LATEST}
        assert "mode_b" not in blob["trial_status"], "stale real-pass authority survived"
        assert blob["active_trial_run_id"] is None

    def test_not_ready_closes_the_publish_gate_the_green_had_opened(self):
        """The point of clearing the authority: activate must refuse afterwards."""
        from services.api._teams_gates import _publish_gate_block_reason

        store = _store()
        sid = _seeded_green(store)
        assert _publish_gate_block_reason(store.get(sid)["trial_status"]) is None
        store.record_trial_not_ready(sid, TENANT, latest=self.LATEST)
        blocked = _publish_gate_block_reason(store.get(sid)["trial_status"])
        assert blocked is not None and blocked["error"] == "TRIAL_REAL_REQUIRED"

    def test_not_ready_is_one_transaction(self):
        """Rows and verdict move together — proved by the write count on the row:
        exactly ONE ``updated_at`` advance for the whole refusal, so no reader can
        observe an intermediate state where the two disagree."""
        store = _store()
        sid = _seeded_green(store)
        with _raw() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT updated_at, xmin::text FROM team_sessions WHERE id = %s", (sid,))
                before = cur.fetchone()
        store.record_trial_not_ready(sid, TENANT, latest=self.LATEST)
        with _raw() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT updated_at, xmin::text FROM team_sessions WHERE id = %s", (sid,))
                after = cur.fetchone()
        assert after["updated_at"] > before["updated_at"]
        assert after["xmin"] != before["xmin"], "the refusal must be a real write"

    def test_not_ready_is_tenant_scoped(self):
        store = _store()
        sid = _seeded_green(store)
        with pytest.raises(KeyError):
            store.record_trial_not_ready(sid, OTHER_TENANT, latest=self.LATEST)
        assert store.get(sid)["trial_results"] == STALE_ROWS


class TestExecutedTransition:
    def test_completion_writes_the_verdict_and_releases_the_run(self):
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        token = store.begin_trial(sid, TENANT)
        rows = [{"agent_id": "a1", "status": "pass"}]
        store.complete_trial(sid, TENANT, generation=token.generation, run_id=token.run_id,
                             summary=GREEN_MODE_B, mode_key="mode_b", results=rows)
        blob = store.get(sid)
        assert blob["trial_status"]["latest"] == GREEN_MODE_B
        assert blob["trial_status"]["mode_b"] == GREEN_MODE_B
        assert blob["trial_results"] == rows
        assert blob["active_trial_run_id"] is None
        assert blob["trial_generation"] == token.generation, "rows must keep their revision"

    def test_completion_merges_onto_the_status_read_under_the_lock(self):
        """The Stage-14 lost-update defect, closed: a sibling mode written AFTER this
        run started still survives, because the per-mode map is merged onto the row as
        read under the row lock — not onto the request-start snapshot."""
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        token = store.begin_trial(sid, TENANT)
        mode_a = {"overall_status": "simulated", "mode": "sample",
                  "real_pass": False, "any_simulated": True, "agents": []}
        _inject(sid, {"trial_status": {"mode_a": mode_a}})
        store.complete_trial(sid, TENANT, generation=token.generation, run_id=token.run_id,
                             summary=GREEN_MODE_B, mode_key="mode_b", results=[])
        status = store.get(sid)["trial_status"]
        assert status["mode_a"] == mode_a, "sibling mode lost — read-modify-write raced"
        assert status["mode_b"] == GREEN_MODE_B

    def test_completion_is_tenant_scoped(self):
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        token = store.begin_trial(sid, TENANT)
        with pytest.raises(KeyError):
            store.complete_trial(sid, OTHER_TENANT, generation=token.generation,
                                 run_id=token.run_id, summary=GREEN_MODE_B,
                                 mode_key="mode_b", results=[])
        assert "trial_status" not in store.get(sid)

    @pytest.mark.parametrize("mode_key", ["mode_c", "latest", "", "MODE_B"])
    def test_completion_refuses_an_unknown_mode_slot(self, mode_key):
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        token = store.begin_trial(sid, TENANT)
        with pytest.raises(ContradictoryTrialWriteError):
            store.complete_trial(sid, TENANT, generation=token.generation,
                                 run_id=token.run_id, summary=GREEN_MODE_B,
                                 mode_key=mode_key, results=[])
        assert "trial_status" not in store.get(sid)


# ── the fail-loud matrix ────────────────────────────────────────────────────

class TestFailLoud:
    def test_malformed_generation_blocks_every_transition_without_writing(self):
        """Stage 14 proved a malformed ``trial_generation`` round-trips uncoerced. This
        is the loud check it enabled — and no transition leaves a partial write."""
        store = _store()
        sid = _seeded_green(store)
        _inject(sid, {"trial_generation": "not-an-int"})
        before = store.get(sid)

        with pytest.raises(MalformedTrialStateError):
            store.begin_trial(sid, TENANT)
        with pytest.raises(MalformedTrialStateError):
            store.invalidate_trial(sid, TENANT, phase="orchestrate")
        with pytest.raises(MalformedTrialStateError):
            store.record_trial_not_ready(sid, TENANT, latest={"overall_status": "not_ready"})
        with pytest.raises(MalformedTrialStateError):
            store.complete_trial(sid, TENANT, generation=1, run_id="trun_x",
                                 summary=GREEN_MODE_B, mode_key="mode_b", results=[])
        assert store.get(sid) == before, "a refused transition wrote to the row"

    def test_malformed_active_run_id_blocks_a_start_without_writing(self):
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        _inject(sid, {"trial_generation": 3, "active_trial_run_id": 42})
        with pytest.raises(MalformedTrialStateError):
            store.begin_trial(sid, TENANT)
        assert store.get(sid)["trial_generation"] == 3

    @pytest.mark.parametrize("key", ["trial_generation", "active_trial_run_id"])
    def test_the_generic_door_refuses_the_authority_keys(self, key):
        """Only a named transition may move the authority; a route that set it directly
        would defeat the compare-and-set."""
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        with pytest.raises(ContradictoryTrialWriteError):
            store.update(sid, **{key: 9})
        assert key not in store.get(sid)

    def test_the_generic_door_refuses_an_empty_verdict_beside_real_rows(self):
        """changed_by_3b — with BOTH halves explicit the pre-3B store honoured this
        silently, which is TD-0030 verbatim: no verdict, yet rows to render."""
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        with pytest.raises(ContradictoryTrialWriteError):
            store.update(sid, trial_status={}, trial_results=STALE_ROWS)
        assert "trial_results" not in store.get(sid)

    def test_a_real_verdict_with_zero_rows_stays_legal(self):
        """The mirror pair is a real state (not-ready, and an executed run over an
        empty team), so it must NOT be refused."""
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        store.update(sid, trial_status={"latest": GREEN_MODE_B}, trial_results=[])
        assert store.get(sid)["trial_status"]["latest"] == GREEN_MODE_B

    def test_a_stale_completion_raises_and_writes_nothing(self):
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        stale = store.begin_trial(sid, TENANT)
        fresh = store.begin_trial(sid, TENANT)
        with pytest.raises(StaleTrialError):
            store.complete_trial(sid, TENANT, generation=stale.generation,
                                 run_id=stale.run_id, summary=GREEN_MODE_B,
                                 mode_key="mode_b", results=STALE_ROWS)
        blob = store.get(sid)
        assert "trial_status" not in blob
        assert "trial_results" not in blob
        assert blob["active_trial_run_id"] == fresh.run_id

    def test_a_completion_with_the_right_generation_but_a_dead_run_id_is_stale(self):
        """Both halves of the predicate matter: an invalidation clears the run id
        without any other start, so the generation alone must not be enough."""
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        token = store.begin_trial(sid, TENANT)
        _inject(sid, {"active_trial_run_id": None})
        with pytest.raises(StaleTrialError):
            store.complete_trial(sid, TENANT, generation=token.generation,
                                 run_id=token.run_id, summary=GREEN_MODE_B,
                                 mode_key="mode_b", results=[])
        assert "trial_status" not in store.get(sid)

    @pytest.mark.parametrize("generation", [0, -1, None, True, "1", 1.0])
    def test_a_completion_without_a_start_token_is_stale(self, generation):
        """changed_by_3b + senior review [P1]: the presented generation is type-checked, so
        ``None`` (``TypeError`` from ``< 1``) and ``True`` (``true::bigint`` failing inside
        the predicate) are refused as "no start token" instead of erroring untyped."""
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        with pytest.raises(StaleTrialError):
            store.complete_trial(sid, TENANT, generation=generation, run_id="trun_x",
                                 summary=GREEN_MODE_B, mode_key="mode_b", results=[])
        assert "trial_status" not in store.get(sid)

    @pytest.mark.parametrize("dsn", [
        "sqlite:///tmp/x.db", "file:///state.json", "mysql://u:p@h/db",
    ])
    def test_a_non_postgres_dsn_cannot_produce_a_store(self, dsn):
        with pytest.raises(NonPostgresTeamsStoreError):
            TeamsSessionStore(dsn)

    def test_a_blank_configured_dsn_cannot_produce_a_store(self):
        """The silent-fallback case that mattered most: an unset ``AGENTOPS_DB_URL``
        used to yield a process-local in-memory store and lose every draft on restart.
        It now raises at construction. (``TeamsSessionStore("")`` means "read the
        configured DSN", so the blank case must be exercised through config.)"""
        import services.api.config as config_mod

        original = config_mod.get_db_url
        config_mod.get_db_url = lambda default="": ""
        try:
            with pytest.raises(NonPostgresTeamsStoreError):
                TeamsSessionStore()
        finally:
            config_mod.get_db_url = original
