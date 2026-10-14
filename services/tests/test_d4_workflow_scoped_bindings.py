"""D4 — Workflow-scoped session + recording bindings.

Tests the recording-first resolution path: when resolving which login session
to use for an agent, the system looks at recording→session_ref FIRST (inherently
per-workflow since recording_id is baked into the definition), then
workflow_session_bindings (snapshot), then legacy global session_agent_binding.

Covers:
  1. snapshot_bindings_on_activate persists scoped rows
  2. resolve_scoped_session returns the workflow's own session
  3. browser_recording_bindings prefers recording→session_ref (no cross-workflow leak)
  4. fallback to workflow_session_bindings when recording has no session_ref
  5. fallback to legacy session_agent_binding when no scoped row exists (+ log)
  6. two workflows with the same agent_id get different sessions (via recording)
  7. revoked session excluded from resolution
  8. bind_draft_session writes draft-scope rows for team wizard

All tests run on real Postgres (pg_store fixture from conftest).
"""

from __future__ import annotations

from datetime import date

import pytest

from services.runtime.workflow_session_bindings import (
    bind_draft_session,
    resolve_scoped_session,
    snapshot_bindings_on_activate,
)
from services.runtime.session_preflight import browser_recording_bindings


# ── Helpers ──────────────────────────────────────────────────────────────────

_AGENT = "report_frt_vn"
_TENANT = "fptshop"


def _seed_session(store, *, key: str, tenant: str, revoked: bool = False) -> None:
    """Insert a session row (mirrors the production sessions table)."""
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO sessions (key, tenant_id, revoked, encrypted) "
            "VALUES (?,?,?,?) ON CONFLICT (key) DO UPDATE SET "
            "tenant_id=EXCLUDED.tenant_id, revoked=EXCLUDED.revoked, "
            "encrypted=EXCLUDED.encrypted",
            (key, tenant, bool(revoked), b""),
        )


def _seed_binding(
    store, *, key: str, agent_id: str, tenant: str, bound_at: str = "2026-07-01"
) -> None:
    """Insert a session + global binding (legacy path)."""
    _seed_session(store, key=key, tenant=tenant)
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO session_agent_binding "
            "(session_key, agent_id, bound_at) VALUES (?,?,?) "
            "ON CONFLICT (session_key, agent_id) DO UPDATE SET "
            "bound_at=EXCLUDED.bound_at",
            (key, agent_id, date.fromisoformat(bound_at)),
        )


def _seed_agent(store, agent_id: str) -> None:
    """Ensure agent row exists."""
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO agents (agent_id, archetype, status) "
            "VALUES (?,?,?) ON CONFLICT (agent_id) DO NOTHING",
            (agent_id, "fetch", "active"),
        )


def _seed_recording(
    store, *, recording_id: str, agent_id: str, tenant: str, session_ref: str
) -> None:
    """Insert an agent_recordings row with session_ref."""
    _seed_agent(store, agent_id)
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO agent_recordings "
            "(id, agent_id, tenant_id, version, recorded_steps, "
            "recorded_at, recorded_by, status, session_ref) "
            "VALUES (?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT (agent_id, version) DO NOTHING",
            (
                recording_id,
                agent_id,
                tenant,
                1,
                store._json([]),
                store._now(),
                "test",
                "draft",
                session_ref,
            ),
        )


def _browser_defn(agent_id: str = _AGENT) -> dict:
    """A minimal workflow definition with one browser-recording fetch step."""
    return {
        "steps": [
            {
                "type": "ai_generated",
                "config": {
                    "agent_spec": {
                        "agent_id": agent_id,
                        "operations": [
                            {
                                "kind": "fetch",
                                "params": {
                                    "source": "recording",
                                    "access_method": "browser_recording",
                                    "recording_id": "rec_test_123",
                                },
                            }
                        ],
                    }
                },
            }
        ]
    }


# ── Tests ────────────────────────────────────────────────────────────────────


class TestSnapshotBindingsOnActivate:
    """snapshot_bindings_on_activate writes published-scope rows."""

    def test_snapshots_binding_from_global_session(self, pg_store) -> None:
        store = pg_store
        _seed_agent(store, _AGENT)
        _seed_binding(store, key="ss_wf1", agent_id=_AGENT, tenant=_TENANT)

        count = snapshot_bindings_on_activate(
            store,
            workflow_id="wf_001",
            tenant_id=_TENANT,
            session_id="ts_001",
            recording_bindings={_AGENT: "rec_aaa"},
            bound_by="test",
        )
        assert count == 1

        # Verify the row was written
        resolved = resolve_scoped_session(
            store,
            workflow_id="wf_001",
            agent_id=_AGENT,
            tenant_id=_TENANT,
        )
        assert resolved == "ss_wf1"

    def test_snapshots_from_recording_session_ref_fallback(self, pg_store) -> None:
        """When no global binding exists but agent_recordings has session_ref."""
        store = pg_store
        _seed_session(store, key="ss_rec", tenant=_TENANT)
        _seed_recording(
            store,
            recording_id="rec_bbb",
            agent_id=_AGENT,
            tenant=_TENANT,
            session_ref="ss_rec",
        )

        count = snapshot_bindings_on_activate(
            store,
            workflow_id="wf_002",
            tenant_id=_TENANT,
            session_id="ts_002",
            recording_bindings={_AGENT: "rec_bbb"},
            bound_by="test",
        )
        assert count == 1
        assert (
            resolve_scoped_session(
                store,
                workflow_id="wf_002",
                agent_id=_AGENT,
                tenant_id=_TENANT,
            )
            == "ss_rec"
        )

    def test_no_snapshot_when_no_session_found(self, pg_store) -> None:
        """If no global binding AND no recording session_ref → skip (fallback at run)."""
        store = pg_store
        _seed_agent(store, _AGENT)
        count = snapshot_bindings_on_activate(
            store,
            workflow_id="wf_003",
            tenant_id=_TENANT,
            session_id="ts_003",
            recording_bindings={_AGENT: "rec_ccc"},
            bound_by="test",
        )
        assert count == 0

    def test_empty_recording_bindings_returns_zero(self, pg_store) -> None:
        assert (
            snapshot_bindings_on_activate(
                pg_store,
                workflow_id="wf_x",
                tenant_id=_TENANT,
                session_id="ts_x",
                recording_bindings={},
                bound_by="test",
            )
            == 0
        )


class TestResolveScopedSession:
    """resolve_scoped_session returns workflow-scoped session or None."""

    def test_returns_none_when_no_scoped_binding(self, pg_store) -> None:
        assert (
            resolve_scoped_session(
                pg_store,
                workflow_id="wf_no",
                agent_id=_AGENT,
                tenant_id=_TENANT,
            )
            is None
        )

    def test_excludes_revoked_session(self, pg_store) -> None:
        store = pg_store
        _seed_session(store, key="ss_revoked", tenant=_TENANT, revoked=True)
        _seed_agent(store, _AGENT)
        _seed_binding(store, key="ss_revoked", agent_id=_AGENT, tenant=_TENANT)
        snapshot_bindings_on_activate(
            store,
            workflow_id="wf_rev",
            tenant_id=_TENANT,
            session_id="ts_rev",
            recording_bindings={_AGENT: "rec_rev"},
            bound_by="test",
        )
        # The snapshot was written with the session, but now session is revoked
        # → resolve should return None
        # Revoke the session after snapshot
        with store._conn() as c:
            store._exec(c, "UPDATE sessions SET revoked=TRUE WHERE key=?", ("ss_revoked",))
        assert (
            resolve_scoped_session(
                store,
                workflow_id="wf_rev",
                agent_id=_AGENT,
                tenant_id=_TENANT,
            )
            is None
        )


class TestTwoWorkflowsSameAgent:
    """Two workflows with the same agent_id get their OWN session (no leak)."""

    def test_each_workflow_resolves_its_own_session(self, pg_store) -> None:
        store = pg_store
        _seed_agent(store, _AGENT)

        # WF1 taught with ss01
        _seed_binding(store, key="ss01", agent_id=_AGENT, tenant=_TENANT, bound_at="2026-01-01")
        snapshot_bindings_on_activate(
            store,
            workflow_id="wf_A",
            tenant_id=_TENANT,
            session_id="ts_A",
            recording_bindings={_AGENT: "rec_A"},
            bound_by="test",
        )

        # WF2 taught with ss02 (newer global binding)
        _seed_binding(store, key="ss02", agent_id=_AGENT, tenant=_TENANT, bound_at="2026-06-01")
        snapshot_bindings_on_activate(
            store,
            workflow_id="wf_B",
            tenant_id=_TENANT,
            session_id="ts_B",
            recording_bindings={_AGENT: "rec_B"},
            bound_by="test",
        )

        # WF1 resolves ss01 (its own) NOT ss02 (latest global)
        assert (
            resolve_scoped_session(
                store,
                workflow_id="wf_A",
                agent_id=_AGENT,
                tenant_id=_TENANT,
            )
            == "ss01"
        )

        # WF2 resolves ss02 (its own)
        assert (
            resolve_scoped_session(
                store,
                workflow_id="wf_B",
                agent_id=_AGENT,
                tenant_id=_TENANT,
            )
            == "ss02"
        )


class TestBrowserRecordingBindingsWithScope:
    """browser_recording_bindings prefers workflow-scoped over global."""

    def test_uses_scoped_binding_when_available(self, pg_store) -> None:
        store = pg_store
        _seed_agent(store, _AGENT)

        # Scoped binding = ss_scoped (bound first, then snapshotted into wf_scoped)
        _seed_binding(
            store, key="ss_scoped", agent_id=_AGENT, tenant=_TENANT, bound_at="2026-01-01"
        )
        snapshot_bindings_on_activate(
            store,
            workflow_id="wf_scoped",
            tenant_id=_TENANT,
            session_id="ts_scoped",
            recording_bindings={_AGENT: "rec_scoped"},
            bound_by="test",
        )

        # AFTER activation, a newer global binding appears (from another workflow's teach)
        _seed_binding(
            store, key="ss_global", agent_id=_AGENT, tenant=_TENANT, bound_at="2026-07-01"
        )

        # With workflow_id → scoped wins (ss_scoped), NOT the newer global (ss_global)
        out = browser_recording_bindings(
            store,
            _browser_defn(),
            _TENANT,
            workflow_id="wf_scoped",
        )
        assert out == {"ss_scoped": _AGENT}

    def test_falls_back_to_global_when_no_scoped(self, pg_store) -> None:
        store = pg_store
        _seed_agent(store, _AGENT)
        _seed_binding(store, key="ss_legacy", agent_id=_AGENT, tenant=_TENANT)

        # With workflow_id but no scoped row → fallback to global
        out = browser_recording_bindings(
            store,
            _browser_defn(),
            _TENANT,
            workflow_id="wf_no_scope",
        )
        assert out == {"ss_legacy": _AGENT}

    def test_without_workflow_id_uses_global(self, pg_store) -> None:
        """Backward compat: no workflow_id → pure global resolution (existing behavior)."""
        store = pg_store
        _seed_agent(store, _AGENT)
        _seed_binding(store, key="ss_compat", agent_id=_AGENT, tenant=_TENANT)

        out = browser_recording_bindings(store, _browser_defn(), _TENANT)
        assert out == {"ss_compat": _AGENT}


class TestBindDraftSession:
    """bind_draft_session writes draft-scope rows for the team wizard."""

    def test_writes_draft_binding(self, pg_store) -> None:
        store = pg_store
        _seed_session(store, key="ss_draft", tenant=_TENANT)

        ok = bind_draft_session(
            store,
            team_session_id="ts_draft_1",
            tenant_id=_TENANT,
            agent_id=_AGENT,
            recording_id="rec_draft",
            session_key="ss_draft",
            bound_by="user1",
        )
        assert ok is True

        # Verify via direct query (draft scope, not published)
        with store._conn() as c:
            row = store._fetchone(
                c,
                "SELECT session_key, scope FROM workflow_session_bindings "
                "WHERE team_session_id = ? AND agent_id = ? AND tenant_id = ?",
                ("ts_draft_1", _AGENT, _TENANT),
            )
        assert row is not None
        assert dict(row)["session_key"] == "ss_draft"
        assert dict(row)["scope"] == "draft"

    def test_upsert_overwrites_same_draft(self, pg_store) -> None:
        store = pg_store
        _seed_session(store, key="ss_v1", tenant=_TENANT)
        _seed_session(store, key="ss_v2", tenant=_TENANT)

        bind_draft_session(
            store,
            team_session_id="ts_up",
            tenant_id=_TENANT,
            agent_id=_AGENT,
            recording_id="rec1",
            session_key="ss_v1",
        )
        bind_draft_session(
            store,
            team_session_id="ts_up",
            tenant_id=_TENANT,
            agent_id=_AGENT,
            recording_id="rec2",
            session_key="ss_v2",
        )

        with store._conn() as c:
            row = store._fetchone(
                c,
                "SELECT session_key, recording_id FROM workflow_session_bindings "
                "WHERE team_session_id = ? AND agent_id = ? AND tenant_id = ?",
                ("ts_up", _AGENT, _TENANT),
            )
        assert dict(row)["session_key"] == "ss_v2"
        assert dict(row)["recording_id"] == "rec2"

    def test_returns_false_on_missing_params(self, pg_store) -> None:
        assert (
            bind_draft_session(
                pg_store,
                team_session_id="",
                tenant_id=_TENANT,
                agent_id=_AGENT,
                recording_id="r",
                session_key="s",
            )
            is False
        )


class TestTenantIsolation:
    """Scoped bindings respect tenant boundary."""

    def test_cross_tenant_not_visible(self, pg_store) -> None:
        store = pg_store
        _seed_agent(store, _AGENT)
        _seed_binding(store, key="ss_lc", agent_id=_AGENT, tenant="longchau")

        snapshot_bindings_on_activate(
            store,
            workflow_id="wf_lc",
            tenant_id="longchau",
            session_id="ts_lc",
            recording_bindings={_AGENT: "rec_lc"},
            bound_by="test",
        )

        # Same workflow_id + agent_id but different tenant → None
        assert (
            resolve_scoped_session(
                store,
                workflow_id="wf_lc",
                agent_id=_AGENT,
                tenant_id="fptshop",
            )
            is None
        )

        # Correct tenant → resolves
        assert (
            resolve_scoped_session(
                store,
                workflow_id="wf_lc",
                agent_id=_AGENT,
                tenant_id="longchau",
            )
            == "ss_lc"
        )


class TestRecordingFirstResolution:
    """D4 recording-first: browser_recording_bindings resolves session from
    recording→session_ref BEFORE workflow_session_bindings or global binding.
    This is the PRIMARY isolation mechanism since recording_id is per-workflow."""

    def _defn_with_recording(self, agent_id: str, recording_id: str) -> dict:
        """A definition with a specific recording_id baked in."""
        return {
            "steps": [
                {
                    "type": "ai_generated",
                    "config": {
                        "agent_spec": {
                            "agent_id": agent_id,
                            "operations": [
                                {
                                    "kind": "fetch",
                                    "params": {
                                        "source": "recording",
                                        "access_method": "browser_recording",
                                        "recording_id": recording_id,
                                    },
                                }
                            ],
                        }
                    },
                }
            ]
        }

    def test_resolves_session_from_recording_session_ref(self, pg_store) -> None:
        """Primary path: recording→session_ref resolves the correct session."""
        store = pg_store
        _seed_session(store, key="ss_from_rec", tenant=_TENANT)
        _seed_recording(
            store,
            recording_id="rec_primary",
            agent_id=_AGENT,
            tenant=_TENANT,
            session_ref="ss_from_rec",
        )

        defn = self._defn_with_recording(_AGENT, "rec_primary")
        out = browser_recording_bindings(store, defn, _TENANT, workflow_id="wf_x")
        assert out == {"ss_from_rec": _AGENT}

    def test_recording_first_beats_scoped_binding(self, pg_store) -> None:
        """Recording→session_ref has higher priority than workflow_session_bindings."""
        store = pg_store
        _seed_agent(store, _AGENT)

        # Set up a scoped binding pointing to ss_scoped
        _seed_binding(
            store, key="ss_scoped", agent_id=_AGENT, tenant=_TENANT, bound_at="2026-01-01"
        )
        snapshot_bindings_on_activate(
            store,
            workflow_id="wf_prio",
            tenant_id=_TENANT,
            session_id="ts_prio",
            recording_bindings={_AGENT: "rec_prio"},
            bound_by="test",
        )

        # Set up recording→session_ref pointing to ss_from_rec (different session)
        _seed_session(store, key="ss_from_rec2", tenant=_TENANT)
        _seed_recording(
            store,
            recording_id="rec_prio",
            agent_id=_AGENT,
            tenant=_TENANT,
            session_ref="ss_from_rec2",
        )

        defn = self._defn_with_recording(_AGENT, "rec_prio")
        out = browser_recording_bindings(store, defn, _TENANT, workflow_id="wf_prio")
        # recording→session_ref wins over scoped binding
        assert out == {"ss_from_rec2": _AGENT}

    def test_two_workflows_same_agent_different_recordings(self, pg_store) -> None:
        """Two workflows share agent_id but have different recording_ids → different sessions."""
        store = pg_store
        _seed_session(store, key="ss_wf1", tenant=_TENANT)
        _seed_session(store, key="ss_wf2", tenant=_TENANT)
        _seed_recording(
            store,
            recording_id="rec_wf1",
            agent_id=_AGENT,
            tenant=_TENANT,
            session_ref="ss_wf1",
        )
        # Need a different version for second recording of same agent
        with store._conn() as c:
            store._exec(
                c,
                "INSERT INTO agent_recordings "
                "(id, agent_id, tenant_id, version, recorded_steps, "
                "recorded_at, recorded_by, status, session_ref) "
                "VALUES (?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT (agent_id, version) DO NOTHING",
                (
                    "rec_wf2", _AGENT, _TENANT, 2,
                    store._json([]), store._now(), "test", "draft", "ss_wf2",
                ),
            )

        defn1 = self._defn_with_recording(_AGENT, "rec_wf1")
        defn2 = self._defn_with_recording(_AGENT, "rec_wf2")

        out1 = browser_recording_bindings(store, defn1, _TENANT, workflow_id="wf_1")
        out2 = browser_recording_bindings(store, defn2, _TENANT, workflow_id="wf_2")

        # Each workflow gets its own session — NO cross-workflow leak
        assert out1 == {"ss_wf1": _AGENT}
        assert out2 == {"ss_wf2": _AGENT}

    def test_falls_back_to_scoped_when_recording_has_no_session_ref(self, pg_store) -> None:
        """If recording has no session_ref, fallback to workflow_session_bindings."""
        store = pg_store
        _seed_agent(store, _AGENT)

        # Recording exists but without session_ref
        with store._conn() as c:
            store._exec(
                c,
                "INSERT INTO agent_recordings "
                "(id, agent_id, tenant_id, version, recorded_steps, "
                "recorded_at, recorded_by, status, session_ref) "
                "VALUES (?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT (agent_id, version) DO NOTHING",
                (
                    "rec_nosess", _AGENT, _TENANT, 3,
                    store._json([]), store._now(), "test", "draft", None,
                ),
            )

        # Set up scoped binding as fallback
        _seed_binding(
            store, key="ss_fallback", agent_id=_AGENT, tenant=_TENANT, bound_at="2026-07-01"
        )
        snapshot_bindings_on_activate(
            store,
            workflow_id="wf_nosess",
            tenant_id=_TENANT,
            session_id="ts_nosess",
            recording_bindings={_AGENT: "rec_nosess"},
            bound_by="test",
        )

        defn = self._defn_with_recording(_AGENT, "rec_nosess")
        out = browser_recording_bindings(store, defn, _TENANT, workflow_id="wf_nosess")
        # Falls back to scoped binding
        assert out == {"ss_fallback": _AGENT}

    def test_revoked_recording_session_falls_through(self, pg_store) -> None:
        """If the recording's session_ref is revoked, skip and try next priority."""
        store = pg_store
        _seed_agent(store, _AGENT)
        _seed_session(store, key="ss_revoked_rec", tenant=_TENANT, revoked=True)
        _seed_recording(
            store,
            recording_id="rec_revoked",
            agent_id=_AGENT,
            tenant=_TENANT,
            session_ref="ss_revoked_rec",
        )

        # Global fallback
        _seed_binding(
            store, key="ss_global_ok", agent_id=_AGENT, tenant=_TENANT, bound_at="2026-07-01"
        )

        defn = self._defn_with_recording(_AGENT, "rec_revoked")
        out = browser_recording_bindings(store, defn, _TENANT, workflow_id="wf_rev2")
        # Recording session is revoked → fallback to global
        assert out == {"ss_global_ok": _AGENT}

    def test_pending_recording_skips_recording_first(self, pg_store) -> None:
        """A rec_pending_* recording_id is ignored (not taught yet) → falls through."""
        store = pg_store
        _seed_agent(store, _AGENT)
        _seed_binding(
            store, key="ss_pending_fb", agent_id=_AGENT, tenant=_TENANT, bound_at="2026-07-01"
        )

        defn = self._defn_with_recording(_AGENT, "rec_pending_report_frt_vn")
        out = browser_recording_bindings(store, defn, _TENANT, workflow_id="wf_pend")
        # Pending → recording-first skipped → falls to global
        assert out == {"ss_pending_fb": _AGENT}


class TestHydrateRecordingBindingsScope:
    """D4 UI hydrate: _hydrate_recording_bindings prefers draft-scoped bindings
    (workflow_session_bindings WHERE scope='draft') over global agents.config_json
    when team_session_id is provided — preventing cross-team recording badge leak."""

    @pytest.fixture(autouse=True)
    def _patch_store(self, pg_store, monkeypatch):
        """Route _hydrate_recording_bindings's get_store() to the test pg_store."""
        monkeypatch.setattr(
            "services.api.app.get_store",
            lambda: pg_store,
        )

    def test_uses_draft_scoped_recording_over_global(self, pg_store) -> None:
        """When a draft-scope binding exists, badge shows THAT recording (not global)."""
        store = pg_store
        _seed_session(store, key="ss_draft_scope", tenant=_TENANT)

        # Write a draft-scoped binding for this team session
        bind_draft_session(
            store,
            team_session_id="ts_team_X",
            tenant_id=_TENANT,
            agent_id=_AGENT,
            recording_id="rec_team_X",
            session_key="ss_draft_scope",
            bound_by="user_x",
        )

        # Also seed a DIFFERENT recording in agents.config_json (global — from another team)
        _seed_agent(store, _AGENT)
        with store._conn() as c:
            store._exec(
                c,
                "UPDATE agents SET config_json = ? WHERE agent_id = ?",
                (store._json({"recording_id": "rec_OTHER_TEAM", "access_method": "browser_recording"}), _AGENT),
            )

        # Build a proposal with this agent
        proposal = {"agents": [{"id": _AGENT, "name": "An Tải", "config_draft": {}}]}

        # Hydrate WITH team_session_id → should get draft-scoped recording
        from services.api.routes_teams_drafts import _hydrate_recording_bindings
        _hydrate_recording_bindings(proposal, team_session_id="ts_team_X")

        cd = proposal["agents"][0]["config_draft"]
        assert cd["recording_id"] == "rec_team_X"  # NOT rec_OTHER_TEAM

    def test_falls_back_to_global_when_no_draft_binding(self, pg_store) -> None:
        """When no draft-scope binding exists, fallback to agents.config_json (global)."""
        store = pg_store
        _seed_agent(store, _AGENT)
        with store._conn() as c:
            store._exec(
                c,
                "UPDATE agents SET config_json = ? WHERE agent_id = ?",
                (store._json({"recording_id": "rec_global_fallback", "access_method": "browser_recording"}), _AGENT),
            )

        proposal = {"agents": [{"id": _AGENT, "name": "An Tải", "config_draft": {}}]}

        from services.api.routes_teams_drafts import _hydrate_recording_bindings
        _hydrate_recording_bindings(proposal, team_session_id="ts_no_binding")

        cd = proposal["agents"][0]["config_draft"]
        assert cd["recording_id"] == "rec_global_fallback"

    def test_without_team_session_id_uses_global(self, pg_store) -> None:
        """Backward compat: no team_session_id → pure global (existing behavior)."""
        store = pg_store
        _seed_agent(store, _AGENT)
        with store._conn() as c:
            store._exec(
                c,
                "UPDATE agents SET config_json = ? WHERE agent_id = ?",
                (store._json({"recording_id": "rec_compat", "access_method": "browser_recording"}), _AGENT),
            )

        proposal = {"agents": [{"id": _AGENT, "name": "An Tải", "config_draft": {}}]}

        from services.api.routes_teams_drafts import _hydrate_recording_bindings
        _hydrate_recording_bindings(proposal)  # no team_session_id

        cd = proposal["agents"][0]["config_draft"]
        assert cd["recording_id"] == "rec_compat"

    def test_two_teams_same_agent_different_recordings(self, pg_store) -> None:
        """Two team sessions with same agent_id see their OWN recording badge."""
        store = pg_store
        _seed_session(store, key="ss_x", tenant=_TENANT)
        _seed_session(store, key="ss_y", tenant=_TENANT)

        bind_draft_session(
            store,
            team_session_id="ts_X",
            tenant_id=_TENANT,
            agent_id=_AGENT,
            recording_id="rec_X",
            session_key="ss_x",
        )
        bind_draft_session(
            store,
            team_session_id="ts_Y",
            tenant_id=_TENANT,
            agent_id=_AGENT,
            recording_id="rec_Y",
            session_key="ss_y",
        )

        from services.api.routes_teams_drafts import _hydrate_recording_bindings

        prop_x = {"agents": [{"id": _AGENT, "name": "An Tải", "config_draft": {}}]}
        _hydrate_recording_bindings(prop_x, team_session_id="ts_X")
        assert prop_x["agents"][0]["config_draft"]["recording_id"] == "rec_X"

        prop_y = {"agents": [{"id": _AGENT, "name": "An Tải", "config_draft": {}}]}
        _hydrate_recording_bindings(prop_y, team_session_id="ts_Y")
        assert prop_y["agents"][0]["config_draft"]["recording_id"] == "rec_Y"
