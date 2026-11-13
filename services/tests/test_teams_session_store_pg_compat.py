"""Real-PostgreSQL compatibility matrix for the team-session JSONB store.

MR394 Stage 14 / Package 3A.1 — CHARACTERIZATION ONLY. Nothing here asserts a
behaviour Package 3B will introduce (generation counters, latest-start-wins,
compare-and-set); it pins what the store does TODAY so 3B's diff is visible.

The two directions the plan requires, both proved against an isolated PostgreSQL
database (the autouse per-test clone from ``conftest``; no SQLite, no mock):

  * **old row → new code** — a legacy ``team_sessions.data`` blob that predates
    keys the current writer emits (including ``trial_generation`` /
    ``active_trial_run_id``, which no writer emits yet) must be readable,
    listable, mergeable and deletable by the current code without a KeyError and
    without keys being synthesized behind the caller's back.
  * **new row → old code** — a row already carrying keys a FUTURE writer adds
    must survive every current read/write path untouched. This is exactly the
    rollback claim in the plan ("old code ignores extra keys"); it is what makes
    3B's JSONB-only design rollback-safe with no DDL.

Companion file: ``test_teams_session_store_seams.py`` (fallback seam + write-door
row-lock/CAS insertion points).
"""
from __future__ import annotations

from contextlib import contextmanager
from uuid import uuid4

import pytest

from services.api.teams_session_store import TeamsSessionStore

TENANT = "fptshop"
OWNER = "finance.lead"

# Every ``data`` key the CURRENT writer creates in ``create_session``. Pinned so
# adding a key forces a conscious update of the compatibility matrix below.
CURRENT_WRITER_KEYS = frozenset({
    "session_id", "tenant_id", "owner", "name", "status", "phase", "analysis",
    "team_proposal", "current_graph", "skill_specs", "uploaded_file_path",
    "uploaded_file_name", "uploaded_file_key", "uploaded_file_backend",
    "typed_description",
})

# A realistic pre-owner-column legacy blob: these are the ONLY keys it carries.
LEGACY_KEYS = frozenset({"session_id", "tenant_id", "status", "phase", "analysis"})

# Keys the current writer emits that a legacy row simply does not have.
KEYS_ABSENT_FROM_LEGACY = CURRENT_WRITER_KEYS - LEGACY_KEYS

# Trial-lifecycle keys that NO writer in the tree emits yet — Package 3B adds
# them as top-level JSONB keys. Stage 14 only proves their absence is tolerated
# and that a row already carrying them is tolerated too.
FORWARD_TRIAL_KEYS = ("trial_generation", "active_trial_run_id")


def _pg_dsn() -> str:
    """The isolated per-test PostgreSQL DSN. Fails loud on a non-PG harness."""
    from services.api.config import get_db_url

    dsn = get_db_url()
    if not dsn.startswith(("postgresql://", "postgres://")):
        pytest.fail(
            "PG-only characterization: AGENTOS_DB_URL must be a postgresql:// DSN; "
            "this suite must never run against a non-PostgreSQL backend."
        )
    return dsn


def _store() -> TeamsSessionStore:
    return TeamsSessionStore(_pg_dsn())


@contextmanager
def _raw():
    """A raw psycopg connection on the same isolated database."""
    import psycopg
    from psycopg.rows import dict_row

    with psycopg.connect(_pg_dsn(), row_factory=dict_row) as conn:
        yield conn


def _seed_legacy_row(*, tenant_id: str = TENANT, extra: dict | None = None) -> str:
    """INSERT a legacy blob directly (bypassing the store, as an old release did)."""
    from psycopg.types.json import Jsonb

    sid = f"ts_{uuid4().hex[:12]}"
    data = {
        "session_id": sid,
        "tenant_id": tenant_id,
        "status": "draft",
        "phase": "recruit",
        "analysis": {"summary": "legacy draft"},
    }
    assert set(data) == LEGACY_KEYS, "legacy fixture drifted from LEGACY_KEYS"
    if extra:
        data.update(extra)
    with _raw() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO team_sessions (id, tenant_id, data) VALUES (%s, %s, %s)",
                (sid, tenant_id, Jsonb(data)),
            )
        conn.commit()
    return sid


def _inject_forward_keys(session_id: str, patch: dict) -> None:
    """Simulate a NEWER writer adding keys the current code has never heard of."""
    from psycopg.types.json import Jsonb

    with _raw() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE team_sessions SET data = data || %s::jsonb WHERE id = %s",
                (Jsonb(patch), session_id),
            )
            assert cur.rowcount == 1, "forward-key injection did not hit a row"
        conn.commit()


def _forward_patch() -> dict:
    """Keys a future release writes: the 3B trial authority plus an unknown blob."""
    return {
        "trial_generation": 7,
        "active_trial_run_id": f"trial_{uuid4().hex[:10]}",
        "some_future_field": {"nested": ["a", 1, None]},
    }


# ── direction 0: what the current writer actually writes ────────────────────

class TestCurrentWriterKeySet:
    def test_create_session_writes_exactly_the_pinned_key_set(self):
        """Pins the writer's key set. If this fails, a key was added or removed and
        the compatibility matrix below must be re-derived, not silently trusted."""
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        blob = store.get(sid)
        assert blob is not None
        assert set(blob) == CURRENT_WRITER_KEYS

    def test_current_writer_emits_no_trial_lifecycle_keys(self):
        """Stage 14 must NOT introduce generation / active-run semantics. A freshly
        created row carries neither key — that is the precondition 3B builds on."""
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        blob = store.get(sid)
        for key in FORWARD_TRIAL_KEYS:
            assert key not in blob, f"{key} must not exist before Package 3B"

    def test_legacy_fixture_really_is_missing_keys(self):
        """Guards the matrix from becoming vacuous: the legacy blob must genuinely
        lack keys the current writer emits."""
        assert KEYS_ABSENT_FROM_LEGACY, "legacy fixture no longer misses any key"
        assert {"owner", "typed_description", "skill_specs"} <= KEYS_ABSENT_FROM_LEGACY


# ── direction 1: old row → new code ─────────────────────────────────────────

class TestLegacyRowReadByCurrentCode:
    def test_get_returns_legacy_blob_without_synthesizing_keys(self):
        store = _store()
        sid = _seed_legacy_row()
        blob = store.get(sid)
        assert blob is not None
        assert set(blob) == LEGACY_KEYS
        for key in KEYS_ABSENT_FROM_LEGACY:
            assert key not in blob, f"{key} was invented for a legacy row"

    def test_trial_lifecycle_keys_read_as_absent_not_defaulted(self):
        """3B's "legacy absence reads as generation 0 / no active run" starts here:
        today the keys are simply ABSENT (``.get`` → ``None``), and nothing in the
        store fabricates a zero. Stage 14 does not add the default."""
        store = _store()
        sid = _seed_legacy_row()
        blob = store.get(sid)
        for key in FORWARD_TRIAL_KEYS:
            assert key not in blob
            assert blob.get(key) is None

    def test_update_creates_absent_keys_and_preserves_the_rest(self):
        store = _store()
        sid = _seed_legacy_row()
        store.update(sid, skill_specs=[{"skill_id": "a"}], typed_description="typed")
        blob = store.get(sid)
        assert blob["skill_specs"] == [{"skill_id": "a"}]
        assert blob["typed_description"] == "typed"
        assert blob["analysis"] == {"summary": "legacy draft"}
        assert blob["status"] == "draft"

    def test_verdict_invariant_applies_when_neither_half_exists(self):
        """The trial-verdict invariant must not assume the sibling key already
        exists on the row — on a legacy blob it creates both halves."""
        store = _store()
        sid = _seed_legacy_row()
        store.update(sid, trial_status={})
        blob = store.get(sid)
        assert blob["trial_status"] == {}
        assert blob["trial_results"] == []

    def test_list_all_includes_legacy_row_and_merges_updated_at(self):
        store = _store()
        sid = _seed_legacy_row()
        rows, total = store.list_all()
        assert total >= 1
        # Isolation-independent invariant: unpaginated, the count and the page must
        # agree (``total >= 1`` alone would pass on a wrong COUNT predicate).
        assert total == len(rows), "unpaginated list_all must return every counted row"
        row = next(r for r in rows if r["session_id"] == sid)
        assert row.get("owner") is None
        assert isinstance(row["updated_at"], str), "updated_at must be serialized"

    def test_list_by_owner_excludes_a_legacy_row_with_no_owner(self):
        """Real-PG semantics the in-memory backend cannot show: ``data->>'owner'``
        is SQL NULL on a legacy row, and ``NULL = %s`` is never true — so the row
        is absent from BOTH the page and the count."""
        store = _store()
        legacy = _seed_legacy_row()
        owned = store.create_session(TENANT, owner=OWNER, name="owned")
        rows, total = store.list_by_owner(TENANT, OWNER)
        ids = [r["session_id"] for r in rows]
        assert owned in ids
        assert legacy not in ids
        assert total == len(ids)

    def test_list_sessions_returns_legacy_row_for_its_tenant(self):
        store = _store()
        sid = _seed_legacy_row()
        blobs = store.list_sessions(TENANT)
        assert any(b["session_id"] == sid for b in blobs)

    def test_conditional_deactivate_and_delete_work_on_a_legacy_row(self):
        store = _store()
        sid = _seed_legacy_row()
        # Guarded delete refuses while the row is still a draft.
        assert store.delete_if_deactivated(sid, TENANT) is False
        assert store.deactivate_if_exists(sid, TENANT) is True
        blob = store.get(sid)
        assert blob["status"] == "deactivated"
        assert blob["activation"] is None
        assert store.delete_if_deactivated(sid, TENANT) is True
        assert store.get(sid) is None

    def test_conditional_writes_are_tenant_scoped_on_a_legacy_row(self):
        store = _store()
        sid = _seed_legacy_row()
        assert store.deactivate_if_exists(sid, "long_chau") is False
        assert store.get(sid)["status"] == "draft"

    def test_route_reader_gate_tolerates_a_legacy_row_without_owner(self):
        """Boundary: store blob → ``_teams_session.require_session``. A legacy row
        has no ``owner``, so the owner check is skipped and tenant scope still
        applies — pinned here because 3B's lock is specified as tenant+session."""
        from fastapi import HTTPException

        from services.api._teams_session import require_session

        store = _store()
        sid = _seed_legacy_row()
        sess = require_session(sid, TENANT, store, actor="someone.else")
        assert sess["session_id"] == sid
        with pytest.raises(HTTPException) as exc:
            require_session(sid, "long_chau", store, actor=OWNER)
        assert exc.value.status_code == 403


# ── direction 2: new row → old code ─────────────────────────────────────────

class TestForwardKeysToleratedByCurrentCode:
    def test_get_passes_unknown_forward_keys_through(self):
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        patch = _forward_patch()
        _inject_forward_keys(sid, patch)
        blob = store.get(sid)
        for key, value in patch.items():
            assert blob[key] == value

    def test_update_of_other_keys_does_not_drop_forward_keys(self):
        """The rollback-compatibility claim: an OLD writer merging its own keys
        must leave a newer writer's keys in place (JSONB ``||`` only replaces the
        top-level keys named in the patch)."""
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        patch = _forward_patch()
        _inject_forward_keys(sid, patch)
        store.update(sid, phase="trial", skill_specs=[{"skill_id": "a"}])
        blob = store.get(sid)
        assert blob["phase"] == "trial"
        for key, value in patch.items():
            assert blob[key] == value, f"old writer dropped forward key {key}"

    def test_clearing_the_verdict_advances_the_authority_and_keeps_other_keys(self):
        """changed_by_3b — was ``test_verdict_invariant_does_not_touch_forward_keys``,
        which pinned that clearing the verdict left ``trial_generation`` /
        ``active_trial_run_id`` untouched (no writer emitted them at Stage 14).

        Package 3B made clearing the verdict the NAMED no-verdict transition, so it now
        deliberately owns those two keys: the generation advances (7 → 8) and the active
        run is dropped, which is what stops a trial started before the reset from
        completing afterwards. Unknown forward keys must STILL pass through untouched —
        that half of the compatibility claim is unchanged and is what this test still
        guards.
        """
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        store.update(sid, trial_status={"latest": {"real_pass": True}},
                     trial_results=[{"skill_id": "a"}])
        patch = _forward_patch()
        _inject_forward_keys(sid, patch)
        store.update(sid, trial_status={})
        blob = store.get(sid)
        assert blob["trial_status"] == {}
        assert blob["trial_results"] == []
        assert blob["trial_generation"] == patch["trial_generation"] + 1
        assert blob["active_trial_run_id"] is None
        assert blob["some_future_field"] == patch["some_future_field"]

    def test_list_paths_pass_forward_keys_through(self):
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        patch = _forward_patch()
        _inject_forward_keys(sid, patch)
        owned, _ = store.list_by_owner(TENANT, OWNER)
        row = next(r for r in owned if r["session_id"] == sid)
        assert row["trial_generation"] == patch["trial_generation"]
        every, _ = store.list_all()
        row_all = next(r for r in every if r["session_id"] == sid)
        assert row_all["active_trial_run_id"] == patch["active_trial_run_id"]

    def test_conditional_writes_ignore_forward_keys(self):
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        patch = _forward_patch()
        _inject_forward_keys(sid, patch)
        assert store.deactivate_if_exists(sid, TENANT) is True
        blob = store.get(sid)
        assert blob["status"] == "deactivated"
        for key, value in patch.items():
            assert blob[key] == value

    def test_malformed_forward_value_is_stored_and_read_without_coercion(self):
        """A contradictory/malformed generation must NOT be silently normalized by
        the current store — 3B is the stage that fails loud on it. Today the value
        round-trips verbatim, which is what makes a loud 3B check possible."""
        store = _store()
        sid = store.create_session(TENANT, owner=OWNER, name="n")
        _inject_forward_keys(sid, {"trial_generation": "not-an-int"})
        assert store.get(sid)["trial_generation"] == "not-an-int"


# ── boundary trace: forward keys through the authenticated read route ───────

class TestDraftDetailRouteToleratesForwardKeys:
    @pytest.fixture(autouse=True)
    def _dev_auth(self, monkeypatch, tmp_path):
        monkeypatch.setenv("LLM_MOCK", "1")
        monkeypatch.setenv("AGENTOS_DEV_AUTH", "1")
        monkeypatch.setenv("TEAMS_UPLOAD_DIR", str(tmp_path / "uploads"))

    def test_get_draft_detail_returns_200_for_a_row_with_forward_keys(self):
        """End-to-end trace of one value across the store→route boundary: the
        whitelist projection ignores unknown keys, so a row written by a NEWER
        release still renders on the current API."""
        from fastapi.testclient import TestClient

        import services.api.app as app_mod
        from services.api.teams_session_store import get_teams_session_store, reset_store

        reset_store()
        try:
            store = get_teams_session_store()
            assert isinstance(store, TeamsSessionStore), "harness must be PG-backed"
            sid = store.create_session(TENANT, owner=OWNER, name="forward-compat")
            patch = _forward_patch()
            _inject_forward_keys(sid, patch)

            client = TestClient(app_mod.app, raise_server_exceptions=False)
            login = client.post("/auth/login",
                                json={"username": OWNER, "password": "demo"})
            assert login.status_code == 200, login.text
            headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

            resp = client.get(f"/teach/{sid}", headers=headers)
            assert resp.status_code == 200, resp.text
            data = resp.json()["data"]
            assert data["session_id"] == sid
            assert data["name"] == "forward-compat"
            assert data["trial_status"] == {}
            assert data["trial_results"] == []
            # Whitelist projection → unknown keys are not leaked to the client…
            for key in patch:
                assert key not in data
            # …and the row itself still holds them.
            blob = store.get(sid)
            for key, value in patch.items():
                assert blob[key] == value
        finally:
            reset_store()


# ── schema shape: no DDL required for Package 3B ────────────────────────────

class TestNoSchemaChangeRequired:
    def test_data_column_is_jsonb(self):
        with _raw() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT udt_name, is_nullable FROM information_schema.columns "
                    "WHERE table_name = %s AND column_name = %s",
                    ("team_sessions", "data"),
                )
                row = cur.fetchone()
        assert row is not None, "team_sessions.data must exist"
        assert row["udt_name"] == "jsonb"
        assert row["is_nullable"] == "NO"

    def test_trial_lifecycle_keys_are_not_columns(self):
        """3B stores generation / active-run as JSONB keys, so no migration is
        needed. Pinned: they are not (and must not become) columns here."""
        with _raw() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_name = %s",
                    ("team_sessions",),
                )
                columns = {r["column_name"] for r in cur.fetchall()}
        # draft_version + last_event_seq: the two-door sync counters of spec
        # teach-recorded-workflow-e2e D-13 (columns because they are bumped atomically
        # by the write door; they are not trial lifecycle keys).
        assert columns == {"id", "tenant_id", "data", "created_at", "updated_at",
                           "draft_version", "last_event_seq"}
        for key in FORWARD_TRIAL_KEYS:
            assert key not in columns
