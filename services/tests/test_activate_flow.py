"""Tests for G8 — Activate Flow."""
import pytest
from datetime import datetime, timezone
from unittest.mock import patch


def _default_session_specs():
    """R-2: skill_specs for the default ``_valid_graph()`` nodes (a, b).

    The fail-loud activate gate (NOT_RUNNABLE) now refuses to persist a stepless
    workflow — a bare graph with no skill_specs has no executable steps. The
    schedule/temporal/tenant/domain tests below exercise logic ORTHOGONAL to spec
    generation, so the autouse fixture supplies real, validator-clean specs whose
    ids match the graph nodes; ``build_workflow_definition`` then compiles a runnable
    definition with steps and those tests stay focused on what they actually assert.
    Tests that need the NO-specs path patch ``get_teams_session_store`` themselves.
    """
    return [_spec_for("a"), _spec_for("b")]


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.setenv("LLM_MOCK", "1")
    from services.runtime.ai.activate_flow import _reset_activated_workflows
    _reset_activated_workflows()

    # Default session store: returns skill_specs matching _valid_graph() so the
    # activate gate sees a runnable (step-carrying) definition. A test that patches
    # get_teams_session_store with its own _SessStore overrides this default.
    class _DefaultSessStore:
        def get(self, sid):
            return {"analysis": {}, "skill_specs": _default_session_specs()}

    monkeypatch.setattr(
        "services.api.teams_session_store.get_teams_session_store",
        lambda: _DefaultSessStore(),
    )

    # TD-0087: activate_flow no longer opens psycopg directly (write + read paths go
    # through an injected store). ai_team_audit still uses psycopg directly and now runs
    # against the per-test PG clone (AGENTOS_DB_URL). The legacy psycopg mock here was a
    # SQLite-era leftover ("tests run without a real PostgreSQL DB") — on the PG-only
    # harness it's a mock-infra false-pass (rules.md §5) that made
    # test_audit_event_recorded un-runnable (get_audit_events always []). Removed.
    yield
    _reset_activated_workflows()


def _valid_graph():
    return {
        "nodes": [{"id": "a", "type": "fetch", "data": {}}, {"id": "b", "type": "transform", "data": {}}],
        "edges": [{"source": "a", "target": "b"}],
    }


def _cyclic_graph():
    return {
        "nodes": [{"id": "a", "type": "fetch", "data": {}}, {"id": "b", "type": "transform", "data": {}}],
        "edges": [{"source": "a", "target": "b"}, {"source": "b", "target": "a"}],
    }


class TestActivateFlow:
    def test_valid_activation(self):
        from services.runtime.ai.activate_flow import activate_workflow
        r = activate_workflow("s1", _valid_graph(), "daily at 9:00", ["accounting"], ["error"], "user1", tenant_id="t1", store=_RecordingStore())
        assert r["ok"] is True
        assert r["data"]["status"] == "active"
        assert r["data"]["workflow_id"].startswith("wf_")
        assert r["data"]["cron"] == "0 9 * * *"
        assert r["data"]["department_scope"] == ["accounting"]

    def test_activate_surfaces_trust_summary(self):
        # I-trust (spec persona-inherits-skill_type R-9): activate returns a flow-level
        # trust summary. The default specs (fetch + transform/merge ops) are all
        # deterministic → determinism="deterministic", no LLM-HITL recommended.
        from services.runtime.ai.activate_flow import activate_workflow
        r = activate_workflow("s1", _valid_graph(), "daily at 9:00", [], [], "user1",
                              tenant_id="t1", store=_RecordingStore())
        assert r["ok"] is True
        trust = r["data"]["trust"]
        assert trust is not None
        assert trust["determinism"] == "deterministic"
        assert trust["needs_llm_hitl"] is False
        assert trust["llm_skills"] == 0

    def test_empty_department_scope_is_optional(self):
        # Departments optional (spec R-02 requires only schedule). Empty scope =
        # no department restriction; activation still succeeds.
        from services.runtime.ai.activate_flow import activate_workflow
        r = activate_workflow("s1", _valid_graph(), "daily at 9:00", [], [], "user1", tenant_id="t1", store=_RecordingStore())
        assert r["ok"] is True
        assert r["data"]["department_scope"] == []

    def test_invalid_schedule(self):
        from services.runtime.ai.activate_flow import activate_workflow
        r = activate_workflow("s1", _valid_graph(), "xyzzy", ["dept"], [], "user1")
        assert r["ok"] is False
        assert "SCHEDULE" in r["error"]

    def test_cyclic_graph_error(self):
        from services.runtime.ai.activate_flow import activate_workflow
        r = activate_workflow("s1", _cyclic_graph(), "daily at 9:00", ["dept"], [], "user1")
        assert r["ok"] is False
        assert "GRAPH" in r["error"]

    def test_next_run_is_future(self):
        from services.runtime.ai.activate_flow import activate_workflow
        r = activate_workflow("s1", _valid_graph(), "daily at 9:00", ["dept"], [], "user1", store=_RecordingStore())
        next_run = r["data"]["next_run"]
        # Should be a valid ISO timestamp
        dt = datetime.fromisoformat(next_run)
        assert dt > datetime(2026, 1, 1, tzinfo=timezone.utc)

    def test_activate_stamps_tenant_id(self):
        # fix/workflows-tenant-scope-and-invalidate: the activated workflow row
        # must carry the activating tenant (hard isolation boundary). tenant_id
        # is the last positional param of the workflows INSERT (index 12).
        from services.runtime.ai.activate_flow import activate_workflow
        store = _RecordingStore()
        r = activate_workflow("s1", _valid_graph(), "daily at 9:00", [], [],
                              "user1", tenant_id="fptshop", store=store)
        assert r["ok"] is True
        wf_inserts = [c for c in store.calls if "INTO workflows" in c[0]]
        assert wf_inserts, "expected a workflows INSERT"
        assert "tenant_id" in wf_inserts[0][0]
        assert wf_inserts[0][1][12] == "fptshop"

    def test_activate_no_tenant_stamps_null(self):
        # No tenant supplied → NULL (legacy/untagged), not the empty string, so
        # the strict tenant filter on /templates never matches it.
        from services.runtime.ai.activate_flow import activate_workflow
        store = _RecordingStore()
        r = activate_workflow("s1", _valid_graph(), "daily at 9:00", [], [],
                              "user1", store=store)
        assert r["ok"] is True
        wf_inserts = [c for c in store.calls if "INTO workflows" in c[0]]
        assert wf_inserts[0][1][12] is None

    def test_activate_created_by_is_creator_not_supervisor(self):
        # TD-0018: created_by (INSERT index 8) must be the ACTUAL creator (the
        # JWT ``created_by`` the route passes), NOT the hand-entered supervisor
        # (INSERT index 5 = owner_role). Sharing them left created_by="" whenever
        # the supervisor field was blank, so the skill-reuse ``user`` scope
        # (WHERE created_by = <username>) never matched.
        from services.runtime.ai.activate_flow import activate_workflow
        store = _RecordingStore()
        r = activate_workflow("s1", _valid_graph(), "daily at 9:00", [], [],
                              "the_supervisor", created_by="jwt_user",
                              tenant_id="t1", store=store)
        assert r["ok"] is True
        wf = [c for c in store.calls if "INTO workflows" in c[0]][0]
        assert wf[1][5] == "the_supervisor"   # owner_role still the supervisor
        assert wf[1][8] == "jwt_user"         # created_by = the real creator

    def test_activate_created_by_falls_back_to_supervisor(self):
        # Backward-compat: a caller that does NOT pass created_by keeps the prior
        # behaviour (created_by = supervisor) — existing callers/tests unaffected.
        from services.runtime.ai.activate_flow import activate_workflow
        store = _RecordingStore()
        r = activate_workflow("s1", _valid_graph(), "daily at 9:00", [], [],
                              "sup_only", tenant_id="t1", store=store)
        assert r["ok"] is True
        wf = [c for c in store.calls if "INTO workflows" in c[0]][0]
        assert wf[1][8] == "sup_only"

    def test_audit_event_recorded(self):
        from services.runtime.ai.ai_team_audit import record_audit_event, get_audit_events, _reset_audit_events
        _reset_audit_events()
        record_audit_event(tenant_id="t1", session_id="s1", action="activate", phase="activate")
        events = get_audit_events("t1", "s1")
        assert len(events) == 1
        assert events[0]["action"] == "activate"
        _reset_audit_events()


class _FakeConn:
    def __init__(self, store=None):
        self._store = store

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def cursor(self):
        """``workflow_versions.set_published`` (the ONE door to 'published', registry
        R-2) writes through a cursor; record its SQL like ``_exec`` does."""
        return _FakeCursor(self._store)


class _FakeCursor:
    rowcount = 1

    def __init__(self, store):
        self._store = store

    def fetchone(self):
        """The credential gate (mcp-enabler T-6) reads the definition through the door's
        cursor; no row ⇒ nothing to check (the door itself answers for a missing row)."""
        return None

    def execute(self, sql, params=()):
        if self._store is not None:
            self._store.calls.append((sql, params))


class _RecordingStore:
    """Minimal store matching the _conn/_exec contract used by activate_workflow.

    Records every (sql, params) so a test can assert what definition_json got
    persisted via the store path (test/sqlite path)."""

    def __init__(self):
        self.calls: list[tuple[str, tuple]] = []

    def _conn(self):
        return _FakeConn(self)

    def _exec(self, conn, sql, params=()):
        self.calls.append((sql, params))
        return None

    # Mirror the store contract used by the single write path. These let the
    # double stand in for a real store without a DB, exactly like PgStore's
    # helpers (Json/datetime) but in test-recordable form.
    def _json(self, val):
        import json
        return json.dumps(val if val is not None else {})

    def _now(self):
        return "2026-01-01T00:00:00+00:00"


class TestManualScheduleMode:
    """R-4 (Issue 4): schedule_mode='manual' activates a run-on-demand workflow —
    no cron, enabled=FALSE, no Temporal schedule, and the TEMPORAL_UNAVAILABLE
    fail-loud branch does NOT apply (manual has no schedule to register)."""

    def test_manual_skips_cron_and_temporal(self, monkeypatch):
        from services.runtime.ai import activate_flow
        # Even if Temporal would normally be required, manual must never reach it.
        monkeypatch.setenv("AGENTOS_REQUIRE_TEMPORAL", "true")
        called = {"n": 0}

        def _boom(*a, **k):
            called["n"] += 1
            return None

        monkeypatch.setattr(activate_flow, "_create_temporal_schedule", _boom)
        store = _RecordingStore()
        r = activate_flow.activate_workflow(
            "s1", _valid_graph(), "", [], [], "user1",
            tenant_id="t1", schedule_mode="manual", store=store,
        )
        assert r["ok"] is True, r
        assert called["n"] == 0, "manual must NOT call _create_temporal_schedule"
        assert r["data"]["schedule_mode"] == "manual"
        assert r["data"]["cron"] == ""
        assert r["data"]["next_run"] is None
        assert r["data"]["temporal_schedule_id"] is None

    def test_manual_schedule_row_enabled_false_mode_text(self):
        from services.runtime.ai.activate_flow import activate_workflow
        store = _RecordingStore()
        r = activate_workflow(
            "s1", _valid_graph(), "", [], [], "user1",
            tenant_id="t1", schedule_mode="manual", store=store,
        )
        assert r["ok"] is True
        sched_inserts = [c for c in store.calls if "INTO workflow_schedules" in c[0]]
        assert sched_inserts, "schedules INSERT must run for manual too"
        sql, params = sched_inserts[0]
        # Column order: (id, workflow_id, cron, timezone, enabled, schedule_mode, ...)
        assert "schedule_mode" in sql
        cron, enabled, mode = params[2], params[4], params[5]
        assert cron == ""
        assert enabled is False and isinstance(enabled, bool)
        assert mode == "manual" and isinstance(mode, str)

    def test_manual_no_schedule_required(self):
        # A blank schedule_nl is fine for manual (no parse_schedule call).
        from services.runtime.ai.activate_flow import activate_workflow
        r = activate_workflow(
            "s1", _valid_graph(), "", [], [], "user1",
            tenant_id="t1", schedule_mode="manual", store=_RecordingStore(),
        )
        assert r["ok"] is True

    def test_auto_still_binds_enabled_true_and_mode(self):
        from services.runtime.ai.activate_flow import activate_workflow
        store = _RecordingStore()
        r = activate_workflow(
            "s1", _valid_graph(), "daily at 9:00", [], [], "user1",
            tenant_id="t1", store=store,  # default schedule_mode='auto'
        )
        assert r["ok"] is True
        assert r["data"]["schedule_mode"] == "auto"
        sched_inserts = [c for c in store.calls if "INTO workflow_schedules" in c[0]]
        cron, enabled, mode = sched_inserts[0][1][2], sched_inserts[0][1][4], sched_inserts[0][1][5]
        assert cron == "0 9 * * *"
        assert enabled is True
        assert mode == "auto"


class TestActivateTemporalFailLoud:
    """Gating MR2 item B — activation fail-loud when the durable engine cannot
    register the schedule (``_create_temporal_schedule`` → None).

    require_temporal=true  → activation fails (ok=False, TEMPORAL_UNAVAILABLE)
    require_temporal=false → DB-only schedule, activation succeeds (dev fallback)
    """

    def test_require_temporal_true_schedule_none_fails(self, monkeypatch):
        from services.runtime.ai import activate_flow
        monkeypatch.setenv("AGENTOS_REQUIRE_TEMPORAL", "true")
        # Temporal could not register the schedule.
        monkeypatch.setattr(activate_flow, "_create_temporal_schedule",
                            lambda *a, **k: None)
        r = activate_flow.activate_workflow(
            "s1", _valid_graph(), "daily at 9:00", ["accounting"], [],
            "user1", tenant_id="t1", store=_RecordingStore())
        assert r["ok"] is False
        assert r["error"] == "TEMPORAL_UNAVAILABLE"

    def test_require_temporal_false_schedule_none_succeeds(self, monkeypatch):
        from services.runtime.ai import activate_flow
        monkeypatch.setenv("AGENTOS_REQUIRE_TEMPORAL", "false")
        monkeypatch.setattr(activate_flow, "_create_temporal_schedule",
                            lambda *a, **k: None)
        r = activate_flow.activate_workflow(
            "s1", _valid_graph(), "daily at 9:00", ["accounting"], [],
            "user1", tenant_id="t1", store=_RecordingStore())
        assert r["ok"] is True, r

    def test_require_temporal_true_schedule_ok_succeeds(self, monkeypatch):
        from services.runtime.ai import activate_flow
        monkeypatch.setenv("AGENTOS_REQUIRE_TEMPORAL", "true")
        # Temporal DID register the schedule → activation proceeds.
        monkeypatch.setattr(activate_flow, "_create_temporal_schedule",
                            lambda *a, **k: "sched_ok")
        r = activate_flow.activate_workflow(
            "s1", _valid_graph(), "daily at 9:00", ["accounting"], [],
            "user1", tenant_id="t1", store=_RecordingStore())
        assert r["ok"] is True, r


def _spec_for(skill_id: str) -> dict:
    import os
    os.environ["LLM_MOCK"] = "1"
    from services.runtime.ai.spec_generator import generate_skill_specs
    analysis = {
        "domain_detected": "finance", "confidence": 0.9,
        "data_sources": [{"name": "cqt_files", "type": "file", "description": "CQT"}],
        "business_rules": [{"id": "BR-03", "condition": "x", "action": "y", "priority": 2}],
        "summary": "x",
        "detailed_operations": [{"kind": "merge", "params_sketch": {
            "mode": "concat", "expected_parts": 2, "dedupe_key": ["txn_id"],
            "dedupe_strategy": "keep_first"}}],
    }
    proposal = {"skills": [{"id": skill_id, "name": "An Khoa", "skill_type": "transform"}]}
    return generate_skill_specs(analysis, proposal, mock=True)["data"]["skill_specs"][0]


class TestActivatePersistsRunnableDefinition:
    """When the session carries skill_specs, the store path must persist a RUNNABLE
    WorkflowDefinition (parse_workflow succeeds, ai_generated steps) — not the raw
    graph that used to be persisted (and was not runnable)."""

    def test_store_path_persists_runnable_definition(self, monkeypatch):
        import json
        from services.runtime.dsl import parse_workflow
        from services.runtime.ai import activate_flow

        spec = _spec_for("an_khoa")
        graph = {"nodes": [{"id": "an_khoa", "data": {"label": "An Khoa"}}], "edges": []}

        class _SessStore:
            def get(self, sid):
                return {"analysis": {"process_name": "Đối soát", "domain_detected": "finance"},
                        "skill_specs": [spec]}

        monkeypatch.setattr(
            "services.api.teams_session_store.get_teams_session_store",
            lambda: _SessStore(),
        )
        store = _RecordingStore()
        r = activate_flow.activate_workflow(
            "s1", graph, "daily at 9:00", [], [], "user1", tenant_id="t1", store=store,
        )
        assert r["ok"] is True
        # find the workflows INSERT and pull its definition_json (7th positional param)
        wf_inserts = [c for c in store.calls if "INTO workflows" in c[0]]
        ver_inserts = [c for c in store.calls if "INTO workflow_versions" in c[0]]
        assert wf_inserts and ver_inserts
        wf_defn = json.loads(wf_inserts[0][1][6])
        ver_defn = json.loads(ver_inserts[0][1][3])
        # BOTH persist sites must carry the SAME runnable definition
        assert wf_defn == ver_defn
        wf = parse_workflow(wf_defn)
        assert wf.steps[0].type == "ai_generated"
        assert wf.steps[0].config["skill_spec"]["skill_id"] == "an_khoa"
        # graph keys preserved for display
        assert wf_defn["nodes"] == graph["nodes"]

    def test_no_specs_returns_not_runnable_and_does_not_persist(self, monkeypatch):
        """R-2 (AC-2.1): a session with NO skill_specs compiles to the bare graph,
        which has no executable steps → a silent fake-success on run. The activate
        gate now REFUSES it loudly (NOT_RUNNABLE) and persists NOTHING — replacing
        the old behaviour where the stepless graph was persisted and later no-op'd."""
        from services.runtime.ai import activate_flow

        class _SessStore:
            def get(self, sid):
                return {"analysis": {}, "skill_specs": None}

        monkeypatch.setattr(
            "services.api.teams_session_store.get_teams_session_store",
            lambda: _SessStore(),
        )
        store = _RecordingStore()
        graph = _valid_graph()
        r = activate_flow.activate_workflow(
            "s1", graph, "daily at 9:00", [], [], "user1", tenant_id="t1", store=store,
        )
        assert r["ok"] is False
        assert r["error"].startswith("NOT_RUNNABLE")
        assert r["data"] is None
        # Nothing persisted — no workflows / versions / schedules INSERT ran.
        assert not [c for c in store.calls if "INTO workflows" in c[0]]
        assert not [c for c in store.calls if "INTO workflow_versions" in c[0]]
        assert not [c for c in store.calls if "INTO workflow_schedules" in c[0]]

    def test_schedule_enabled_is_bool(self, monkeypatch):
        """Regression: the workflow_schedules INSERT must bind a Python bool for
        `enabled`, never int 1 — psycopg has no implicit int→boolean cast, so an
        int crashes the activate with DatatypeMismatch on Postgres (the original
        500). Column order: (id, workflow_id, cron, timezone, enabled, ...)."""
        from services.runtime.ai import activate_flow

        # Specs matching the graph nodes → a runnable definition (the NOT_RUNNABLE
        # gate now refuses a stepless bare graph). The assertion under test (enabled
        # binds a real bool) is orthogonal to spec presence.
        class _SessStore:
            def get(self, sid):
                return {"analysis": {}, "skill_specs": _default_session_specs()}

        monkeypatch.setattr(
            "services.api.teams_session_store.get_teams_session_store",
            lambda: _SessStore(),
        )
        store = _RecordingStore()
        r = activate_flow.activate_workflow(
            "s1", _valid_graph(), "daily at 9:00", ["accounting"], ["error"],
            "user1", tenant_id="t1", store=store,
        )
        assert r["ok"] is True
        sched_inserts = [c for c in store.calls if "INTO workflow_schedules" in c[0]]
        assert sched_inserts, "schedules INSERT must run"
        enabled_param = sched_inserts[0][1][4]
        assert enabled_param is True
        assert isinstance(enabled_param, bool)

    def test_duplicate_node_id_returns_graph_invalid(self, monkeypatch):
        from services.runtime.ai import activate_flow

        spec = _spec_for("a")

        class _SessStore:
            def get(self, sid):
                return {"analysis": {}, "skill_specs": [spec]}

        monkeypatch.setattr(
            "services.api.teams_session_store.get_teams_session_store",
            lambda: _SessStore(),
        )
        # Two nodes with the same id. validate_graph happens first, but even if it
        # let this through, the build must not 500 — it returns GRAPH_INVALID.
        graph = {"nodes": [{"id": "a"}, {"id": "a"}], "edges": []}
        store = _RecordingStore()
        r = activate_flow.activate_workflow(
            "s1", graph, "daily at 9:00", [], [], "user1", tenant_id="t1", store=store,
        )
        assert r["ok"] is False
        assert "GRAPH_INVALID" in r["error"]


class TestNeedsSpecGate:
    """An editor-added node carries data.needs_spec=true but no executable
    skill_spec. build_workflow_definition would compile it to a SILENT noop, so
    activation must BLOCK (NEEDS_SPEC) at the activate path — the FE warning alone
    can't cover a resumed session or a direct API activate. The gate clears the
    moment a matching spec exists."""

    def _needs_spec_graph(self):
        # b is editor-added: needs_spec flag set, no spec yet.
        return {
            "nodes": [
                {"id": "a", "type": "fetch", "data": {}},
                {"id": "b", "type": "transform", "data": {"needs_spec": True}},
            ],
            "edges": [{"source": "a", "target": "b"}],
        }

    def test_needs_spec_node_blocks_activation(self, monkeypatch):
        from services.runtime.ai import activate_flow

        class _SessStore:
            def get(self, sid):
                return {"analysis": {}, "skill_specs": None}

        monkeypatch.setattr(
            "services.api.teams_session_store.get_teams_session_store",
            lambda: _SessStore(),
        )
        r = activate_flow.activate_workflow(
            "s1", self._needs_spec_graph(), "daily at 9:00", [], [],
            "user1", tenant_id="t1", store=_RecordingStore(),
        )
        assert r["ok"] is False
        assert r["error"].startswith("NEEDS_SPEC")
        assert "b" in r["error"]

    def test_needs_spec_clears_once_spec_exists(self, monkeypatch):
        from services.runtime.ai import activate_flow

        # A spec whose skill_id matches the flagged node id → the gate clears even
        # though the needs_spec flag still lingers on the node.
        spec = _spec_for("b")

        class _SessStore:
            def get(self, sid):
                return {"analysis": {}, "skill_specs": [spec]}

        monkeypatch.setattr(
            "services.api.teams_session_store.get_teams_session_store",
            lambda: _SessStore(),
        )
        graph = {
            "nodes": [
                {"id": "a", "type": "fetch", "data": {}},
                {"id": "b", "type": "transform", "data": {"needs_spec": True}},
            ],
            "edges": [{"source": "a", "target": "b"}],
        }
        r = activate_flow.activate_workflow(
            "s1", graph, "daily at 9:00", [], [],
            "user1", tenant_id="t1", store=_RecordingStore(),
        )
        assert r["ok"] is True, r


class TestDomainOverride:
    """Feature B: a user-supplied domain_override (persisted on the session via
    PATCH /{session_id} {domain}) must win over the LLM-auto-detected domain when
    activate_flow stamps the workflows.domain column. Column order:
    (id, name, description, version, domain, owner_role, ...) → domain is index 4."""

    def _domain_of(self, store):
        import json  # noqa: F401 — symmetry with sibling tests
        wf_inserts = [c for c in store.calls if "INTO workflows" in c[0]]
        assert wf_inserts, "workflows INSERT must run"
        return wf_inserts[0][1][4]

    def test_override_wins_over_detected_domain(self, monkeypatch):
        from services.runtime.ai import activate_flow

        class _SessStore:
            def get(self, sid):
                # LLM detected 'finance', but the user corrected it to 'hr'. Specs
                # present so the activate gate sees a runnable, persistable definition.
                return {
                    "analysis": {"domain_detected": "finance"},
                    "domain_override": "hr",
                    "skill_specs": _default_session_specs(),
                }

        monkeypatch.setattr(
            "services.api.teams_session_store.get_teams_session_store",
            lambda: _SessStore(),
        )
        store = _RecordingStore()
        r = activate_flow.activate_workflow(
            "s1", _valid_graph(), "daily at 9:00", [], [], "user1", tenant_id="t1", store=store,
        )
        assert r["ok"] is True
        # The OVERRIDDEN domain, not the auto-detected one, lands on the workflow row.
        assert self._domain_of(store) == "hr"

    def test_falls_back_to_detected_when_no_override(self, monkeypatch):
        from services.runtime.ai import activate_flow

        class _SessStore:
            def get(self, sid):
                return {"analysis": {"domain_detected": "finance"},
                        "skill_specs": _default_session_specs()}

        monkeypatch.setattr(
            "services.api.teams_session_store.get_teams_session_store",
            lambda: _SessStore(),
        )
        store = _RecordingStore()
        r = activate_flow.activate_workflow(
            "s1", _valid_graph(), "daily at 9:00", [], [], "user1", tenant_id="t1", store=store,
        )
        assert r["ok"] is True
        assert self._domain_of(store) == "finance"


class TestTemporalScheduleIntegration:
    """Tests for Temporal schedule creation in activate_flow."""

    def test_no_temporal_env_returns_none(self, monkeypatch):
        """When AGENTOS_TEMPORAL_HOST is unset, temporal_schedule_id is None."""
        monkeypatch.delenv("AGENTOS_TEMPORAL_HOST", raising=False)
        from services.runtime.ai.activate_flow import activate_workflow
        r = activate_workflow("s1", _valid_graph(), "daily at 9:00", ["dept"], [], "user1", tenant_id="t1", store=_RecordingStore())
        assert r["ok"] is True
        assert r["data"]["temporal_schedule_id"] is None

    def test_temporal_connection_error_graceful(self, monkeypatch):
        """When Temporal host is set but unreachable, still returns ok=True."""
        monkeypatch.setenv("AGENTOS_TEMPORAL_HOST", "localhost:17233")
        from services.runtime.ai.activate_flow import activate_workflow
        with patch("services.runtime.ai.activate_flow._create_temporal_schedule") as mock_sched:
            mock_sched.return_value = None  # simulate failure
            r = activate_workflow("s1", _valid_graph(), "daily at 9:00", ["dept"], [], "user1", tenant_id="t1", store=_RecordingStore())
        assert r["ok"] is True
        assert r["data"]["temporal_schedule_id"] is None

    def test_temporal_success_returns_schedule_id(self, monkeypatch):
        """When Temporal schedule creation succeeds, schedule_id is returned."""
        monkeypatch.setenv("AGENTOS_TEMPORAL_HOST", "localhost:7233")
        from services.runtime.ai.activate_flow import activate_workflow
        with patch("services.runtime.ai.activate_flow._create_temporal_schedule") as mock_sched:
            mock_sched.return_value = "sched_wf_abc123"
            r = activate_workflow("s1", _valid_graph(), "daily at 9:00", ["dept"], [], "user1", tenant_id="t1", store=_RecordingStore())
        assert r["ok"] is True
        assert r["data"]["temporal_schedule_id"] == "sched_wf_abc123"


class _ReadStore:
    """Minimal read-store double: _conn + _fetchone, matching the contract the
    read path uses. ``row`` is the dict returned for any query (None = no row)."""

    def __init__(self, row):
        self.row = row
        self.calls: list[tuple[str, tuple]] = []

    def _conn(self):
        return _FakeConn()

    def _fetchone(self, conn, sql, params=()):
        self.calls.append((sql, params))
        return self.row


class TestGetActivatedWorkflow:
    """Read path goes through the store (no direct psycopg)."""

    def test_reads_via_store_and_maps_shape(self):
        from services.runtime.ai.activate_flow import get_activated_workflow
        store = _ReadStore({
            "id": "wf_x", "status": "published",
            "definition_json": {"nodes": [], "edges": []},  # JSONB → already parsed
            "owner_role": "user1", "domain": "finance",
        })
        r = get_activated_workflow("wf_x", store=store)
        assert r == {
            "workflow_id": "wf_x", "status": "published",
            "graph": {"nodes": [], "edges": []},
            "supervisor": "user1", "domain": "finance",
        }
        # query filters on active status and binds the id
        assert "status = 'published'" in store.calls[0][0]
        assert store.calls[0][1] == ("wf_x",)

    def test_parses_json_text_from_sqlite_store(self):
        from services.runtime.ai.activate_flow import get_activated_workflow
        store = _ReadStore({
            "id": "wf_y", "status": "active",
            "definition_json": '{"nodes": [1]}',  # TEXT (sqlite) → decoded
            "owner_role": "u", "domain": "",
        })
        r = get_activated_workflow("wf_y", store=store)
        assert r["graph"] == {"nodes": [1]}

    def test_missing_returns_none(self):
        from services.runtime.ai.activate_flow import get_activated_workflow
        assert get_activated_workflow("nope", store=_ReadStore(None)) is None


def test_activation_publishes_through_the_one_door():
    """Registry R-2: the row is INSERTed ``tested`` and promoted by
    ``workflow_versions.set_published`` (its hooks + status write), never INSERTed
    as ``published`` directly."""
    from services.runtime.ai.activate_flow import activate_workflow

    store = _RecordingStore()
    assert activate_workflow("s1", _valid_graph(), "", [], [], "user1", tenant_id="t1",
                             schedule_mode="manual", store=store)["ok"] is True
    insert = [c for c in store.calls if "INTO workflows" in c[0]][0]
    assert "tested" in insert[1] and "published" not in insert[1]
    door = [c for c in store.calls if c[0].startswith("UPDATE workflows SET status=")]
    assert door and door[0][1][0] == "published"
