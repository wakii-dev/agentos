"""Phase 4C — Policy Engine + DSL + decisions API tests (T8).

Plan reference: ``docs/plans/overnight-2026-05-20-plan.html`` §02 row T8.
SDD reference: ``docs/design/overnight-2026-05-20-sdd.html`` §T8.

Covers the 7 plan exit criteria for T8:

1. DSL parser rejects malformed policies (PolicyValidationError).
2. high_value_approval_v1 — denies at 200M, allows at 50M.
3. risky_worker_human_review_v1 — require_human for high-risk worker.
4. Composition: all_of / any_of / not work as documented.
5. GovernanceWorker.decide() inserts a row in policy_decisions; effect matches.
6. API: /api/policies returns 2 starter policies; /api/policies/decisions
   returns inserted rows; auth + role gating enforced.
7. Schema/migration verification via ensure_phase4c.

Notes
-----
- Uses per-test ephemeral SQLite via ``tmp_path``.
- HTTP integration reuses the shared app singleton (same pattern as
  test_phase4b_tasks.py / test_phase4a_registry.py).
- Bootstrap registry is restored between tests so registry-mutation tests
  don't bleed into the API surface.
"""
from __future__ import annotations

import os
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from services.api.repos import policy_decisions as policy_decisions_repo
from services.runtime.workers.governance_worker import GovernanceWorker
from services.runtime.migrations_phase4c import (
    apply_down,
    apply_up,
    ensure_phase4c,
)
from services.runtime.policy_dsl import (
    PolicyRegistry,
    PolicyValidationError,
    STARTER_POLICIES,
    compile_policy,
    default_registry,
    evaluate,
)


# ── Fixtures ────────────────────────────────────────────────────────────────


@pytest.fixture
def store(pg_store):
    """Real ``PgStore`` on an isolated cloned PG DB (Phase 4A+4B+4C applied)."""
    return pg_store


def _seed_invocation(store, invocation_id, *, worker_id="gov.worker"):
    """Seed workers + worker_invocations so a policy_decisions row's
    ``invocation_id`` FK (``policy_decisions_invocation_id_fkey``, added on a
    fresh PG DB) is satisfied. In production the invocation always exists before
    the decision is written; SQLite simply never enforced the FK."""
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO workers (worker_id, tenant_id) VALUES (?, 'frt') ON CONFLICT (worker_id) DO NOTHING",
            (worker_id,),
        )
        store._exec(
            c,
            "INSERT INTO worker_invocations (invocation_id, worker_id) VALUES (?, ?) "
            "ON CONFLICT (invocation_id) DO NOTHING",
            (invocation_id, worker_id),
        )


@pytest.fixture
def isolated_registry():
    """Snapshot + restore the default registry around a test."""
    reg = default_registry()
    snapshot_raw = reg.list_raw()
    yield reg
    reg.clear()
    for body in snapshot_raw:
        reg.register(body)


def _login_token(client: TestClient, username: str) -> str:
    resp = client.post(
        "/auth/login", json={"username": username, "password": "demo"},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


@pytest.fixture
def app_client():
    """TestClient backed by the per-test singleton store (Phase 4C applied).

    Function-scoped (NOT module): the PG-only harness gives each test its own
    cloned DB via ``_pg_flip_per_test_isolation`` and rebinds ``app._store`` to it,
    dropping the clone at teardown. A module-scoped client would capture (and
    ``ensure_phase4c`` against) the FIRST test's clone, which is then dropped —
    every later test errored with ``database … does not exist``. Rebuilding per
    test binds to the live clone."""
    with patch.dict(os.environ, {"AGENTOS_DEV_AUTH": "1"}, clear=False):
        import services.api.app as app_mod
        # Make sure Phase 4C objects exist on the running singleton store
        # regardless of which module booted the app first.
        ensure_phase4c(app_mod._store)
        client = TestClient(app_mod.app)
        yield client


# ── 1. DSL parser rejects malformed policy ──────────────────────────────────


def test_compile_policy_rejects_missing_required_fields():
    bad = {"name": "x", "version": "1"}  # missing when, effect, accountable_role
    with pytest.raises(PolicyValidationError) as excinfo:
        compile_policy(bad)
    # The error list captures every missing required field.
    paths = [p for p, _msg in excinfo.value.errors]
    msg = str(excinfo.value)
    assert "when" in msg or any("when" in m for _, m in excinfo.value.errors)


def test_compile_policy_rejects_unknown_effect():
    bad = {
        "name": "x_v1",
        "version": "1",
        "when": {"path": "x", "op": "eq", "value": 1},
        "effect": "yolo",
        "accountable_role": "platform.admin",
    }
    with pytest.raises(PolicyValidationError):
        compile_policy(bad)


def test_compile_policy_rejects_bad_op():
    bad = {
        "name": "x_v1", "version": "1",
        "when": {"path": "x", "op": "approximately", "value": 1},
        "effect": "deny", "accountable_role": "platform.admin",
    }
    with pytest.raises(PolicyValidationError):
        compile_policy(bad)


def test_compile_policy_accepts_valid_starter():
    """The 2 shipped starter policies must compile clean."""
    for body in STARTER_POLICIES:
        compiled = compile_policy(body)
        assert compiled.name == body["name"]
        assert compiled.effect == body["effect"]


# ── 2. high_value_approval_v1 — deny at 200M, allow at 50M ──────────────────


def test_high_value_policy_denies_above_threshold():
    body = next(p for p in STARTER_POLICIES if p["name"] == "high_value_approval_v1")
    policy = compile_policy(body)
    ctx = {"invocation": {"input": {"amount": 200_000_000}}}
    d = evaluate(policy, ctx)
    assert d.matched is True
    assert d.effect == "deny"
    assert d.accountable_role == "finance.tax_lead"
    assert d.requires_review is True


def test_high_value_policy_allows_below_threshold():
    body = next(p for p in STARTER_POLICIES if p["name"] == "high_value_approval_v1")
    policy = compile_policy(body)
    ctx = {"invocation": {"input": {"amount": 50_000_000}}}
    d = evaluate(policy, ctx)
    assert d.matched is False
    # Non-match collapses effect to allow (caller can keep walking other policies).
    assert d.effect == "allow"


def test_high_value_policy_decision_hash_stable_for_same_context():
    body = next(p for p in STARTER_POLICIES if p["name"] == "high_value_approval_v1")
    policy = compile_policy(body)
    ctx = {"invocation": {"input": {"amount": 250_000_000}}}
    d1 = evaluate(policy, ctx)
    d2 = evaluate(policy, ctx)
    assert d1.decision_hash == d2.decision_hash
    # And a different context produces a different hash.
    d3 = evaluate(policy, {"invocation": {"input": {"amount": 300_000_000}}})
    assert d3.decision_hash != d1.decision_hash


# ── 3. risky_worker_human_review_v1 — require_human for high-risk worker ─────


def test_risky_worker_policy_requires_human():
    body = next(
        p for p in STARTER_POLICIES if p["name"] == "risky_worker_human_review_v1"
    )
    policy = compile_policy(body)
    d = evaluate(policy, {"worker": {"risk_level": "high"}})
    assert d.matched is True
    assert d.effect == "require_human"


def test_risky_worker_policy_allows_normal_worker():
    body = next(
        p for p in STARTER_POLICIES if p["name"] == "risky_worker_human_review_v1"
    )
    policy = compile_policy(body)
    d = evaluate(policy, {"worker": {"risk_level": "normal"}})
    assert d.matched is False


def test_risky_worker_policy_matches_either_legacy_or_new_label():
    """any_of: either 'high' OR 'risky_action' triggers."""
    body = next(
        p for p in STARTER_POLICIES if p["name"] == "risky_worker_human_review_v1"
    )
    policy = compile_policy(body)
    d = evaluate(policy, {"worker": {"risk_level": "risky_action"}})
    assert d.matched is True
    assert d.effect == "require_human"


# ── 4. Composition primitives ───────────────────────────────────────────────


def test_all_of_composition():
    body = {
        "name": "compound_all_v1", "version": "1",
        "when": {
            "all_of": [
                {"path": "a", "op": "eq", "value": 1},
                {"path": "b", "op": "gt", "value": 5},
            ]
        },
        "effect": "deny", "accountable_role": "platform.admin",
    }
    policy = compile_policy(body)
    assert evaluate(policy, {"a": 1, "b": 10}).matched is True
    assert evaluate(policy, {"a": 1, "b": 3}).matched is False
    assert evaluate(policy, {"a": 2, "b": 10}).matched is False


def test_any_of_composition():
    body = {
        "name": "compound_any_v1", "version": "1",
        "when": {
            "any_of": [
                {"path": "x", "op": "eq", "value": "tag-a"},
                {"path": "x", "op": "eq", "value": "tag-b"},
            ]
        },
        "effect": "require_human", "accountable_role": "platform.admin",
    }
    policy = compile_policy(body)
    assert evaluate(policy, {"x": "tag-a"}).matched is True
    assert evaluate(policy, {"x": "tag-b"}).matched is True
    assert evaluate(policy, {"x": "tag-c"}).matched is False


def test_not_composition():
    body = {
        "name": "negation_v1", "version": "1",
        "when": {"not": {"path": "status", "op": "eq", "value": "approved"}},
        "effect": "deny", "accountable_role": "platform.admin",
    }
    policy = compile_policy(body)
    assert evaluate(policy, {"status": "pending"}).matched is True
    assert evaluate(policy, {"status": "approved"}).matched is False


def test_exists_op_on_missing_vs_present_path():
    body = {
        "name": "exists_v1", "version": "1",
        "when": {"path": "secret_flag", "op": "exists"},
        "effect": "deny", "accountable_role": "platform.admin",
    }
    policy = compile_policy(body)
    assert evaluate(policy, {"secret_flag": True}).matched is True
    assert evaluate(policy, {}).matched is False


def test_missing_path_returns_false_not_crash():
    body = {
        "name": "missing_path_v1", "version": "1",
        "when": {"path": "invocation.input.amount", "op": "gt", "value": 100},
        "effect": "deny", "accountable_role": "platform.admin",
    }
    policy = compile_policy(body)
    # No 'invocation' key in context — must not crash; must return matched=False.
    d = evaluate(policy, {"unrelated": "data"})
    assert d.matched is False
    assert any(t.get("reason") == "missing_path" for t in d.evaluation_trace)


# ── 5. GovernanceWorker.decide() persists policy_decisions row ──────────────


def test_governance_worker_decide_persists_decision_high_value(store):
    # Seed the backing invocation so policy_decisions.invocation_id FK holds on PG;
    # the explicit invocation ``id`` makes the persisted invocation_id deterministic.
    _seed_invocation(store, "inv-hv")
    worker = GovernanceWorker(store=store)
    result = worker.decide(
        {"invocation": {"id": "inv-hv", "input": {"amount": 200_000_000}}},
        run_id="run-1", task_id="task-1",
    )
    assert result["effect"] == "deny"
    assert result["policy_name"] == "high_value_approval_v1"
    assert result["accountable_role"] == "finance.tax_lead"
    assert result["policy_decision_id"] is not None

    # Verify the row landed via the repo
    row = policy_decisions_repo.get_decision(store, result["policy_decision_id"])
    assert row is not None
    assert row["effect"] == "deny"
    assert row["policy_name"] == "high_value_approval_v1"
    assert row["context_snapshot"] == {
        "invocation": {"id": "inv-hv", "input": {"amount": 200_000_000}}
    }
    assert row["evaluation_trace"] is not None
    assert len(row["evaluation_trace"]) >= 1


def test_governance_worker_decide_auto_allows_when_no_policy_matches(store):
    _seed_invocation(store, "inv-allow")
    worker = GovernanceWorker(store=store)
    result = worker.decide(
        {"invocation": {"id": "inv-allow", "input": {"amount": 1_000}},
         "worker": {"risk_level": "normal"}},
        run_id="run-2", task_id="task-2",
    )
    assert result["effect"] == "allow"
    assert result["matched"] is False
    assert result["policy_name"] == "auto_allow"


def test_governance_worker_decide_risky_persists_require_human(store):
    _seed_invocation(store, "inv-risky")
    worker = GovernanceWorker(store=store)
    result = worker.decide(
        {"invocation": {"id": "inv-risky"}, "worker": {"risk_level": "high"}},
        run_id="run-3", task_id="task-3",
    )
    assert result["effect"] == "require_human"
    assert result["policy_name"] == "risky_worker_human_review_v1"
    assert result["accountable_role"] == "platform.governance"
    row = policy_decisions_repo.get_decision(store, result["policy_decision_id"])
    assert row["effect"] == "require_human"


# ── 6. Repo: insert + list + get round-trip ─────────────────────────────────


def test_repo_insert_and_list_and_filter(store):
    # Seed backing invocations so the policy_decisions.invocation_id FK holds on PG.
    _seed_invocation(store, "inv-1")
    _seed_invocation(store, "inv-2")
    # Seed a couple of decisions via the repo directly.
    rid1 = policy_decisions_repo.insert_decision(
        store,
        {
            "invocation_id": "inv-1", "policy_name": "p1",
            "policy_version": "1.0", "effect": "allow",
            "reason": "ok", "accountable_role": "finance.tax_lead",
            "context_snapshot": {"k": "v"},
            "evaluation_trace": [{"op": "noop", "result": True}],
        },
    )
    rid2 = policy_decisions_repo.insert_decision(
        store,
        {
            "invocation_id": "inv-2", "policy_name": "p2",
            "policy_version": "1.0", "effect": "deny",
            "reason": "policy denied",
        },
    )
    assert rid1 != rid2

    listed = policy_decisions_repo.list_decisions(store)
    assert listed["total"] >= 2
    assert {row["policy_name"] for row in listed["items"]} >= {"p1", "p2"}

    only_deny = policy_decisions_repo.list_decisions(store, effect="deny")
    assert only_deny["total"] >= 1
    assert all(item["effect"] == "deny" for item in only_deny["items"])

    one = policy_decisions_repo.get_decision(store, rid1)
    assert one is not None
    assert one["policy_name"] == "p1"
    assert one["context_snapshot"] == {"k": "v"}


def test_repo_rejects_unknown_effect(store):
    with pytest.raises(ValueError):
        policy_decisions_repo.insert_decision(
            store,
            {
                "invocation_id": "inv-x", "policy_name": "p",
                "policy_version": "1.0", "effect": "BOGUS",
            },
        )


# ── 7. Migration idempotency ────────────────────────────────────────────────


def test_migration_up_then_down_then_up_idempotent(store):
    """Phase 4C up is idempotent; down drops its indexes (on PostgreSQL).

    ``pg_store`` gives each test its own cloned DB, so dropping the Phase 4C
    indexes here does not affect other tests.
    """
    with store._conn() as c:
        apply_up(c)
        apply_up(c)  # idempotent re-up — must not raise
    # Verify the Phase 4C columns exist.
    with store._conn() as c:
        rows = store._fetchall(
            c,
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = 'policy_decisions'",
        )
        cols = {r["column_name"] for r in rows}
    for expected in ("context_snapshot", "evaluation_trace",
                     "decided_at", "policy_version"):
        assert expected in cols, f"policy_decisions.{expected} missing"
    # Index present after up.
    with store._conn() as c:
        rows = store._fetchall(
            c,
            "SELECT indexname FROM pg_indexes "
            "WHERE indexname = 'idx_policy_decisions_policy_name'",
        )
    assert len(rows) == 1
    # Down drops the Phase 4C indexes; a second down is a no-op.
    with store._conn() as c:
        apply_down(c)
        apply_down(c)
    with store._conn() as c:
        rows = store._fetchall(
            c,
            "SELECT indexname FROM pg_indexes "
            "WHERE indexname = 'idx_policy_decisions_policy_name'",
        )
    assert len(rows) == 0


# ── 8. HTTP API: GET /api/policies + decisions list ─────────────────────────


def test_api_list_policies_returns_starter_policies(app_client: TestClient):
    tok = _login_token(app_client, "finance.lead")
    headers = {"Authorization": f"Bearer {tok}"}
    r = app_client.get("/policies", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    names = {p["name"] for p in body}
    assert "high_value_approval_v1" in names
    assert "risky_worker_human_review_v1" in names


def test_api_list_policies_requires_role(app_client: TestClient):
    fresh = TestClient(app_client.app)
    r = fresh.get("/policies")
    assert r.status_code == 401


def test_api_list_policies_rejects_wrong_role(app_client: TestClient):
    # workflow.publisher has only `workflow.publish` — not in policy read set.
    tok = _login_token(app_client, "workflow.publisher")
    headers = {"Authorization": f"Bearer {tok}"}
    r = app_client.get("/policies", headers=headers)
    assert r.status_code == 403


def test_api_list_decisions_round_trip(app_client: TestClient):
    """Seed a decision via the live singleton store, then read it back via HTTP."""
    import services.api.app as app_mod

    # Seed the backing invocation so policy_decisions.invocation_id FK holds on the
    # fresh PG DB (SQLite never enforced this FK). Uses the SAME live singleton store
    # the HTTP route reads from.
    _seed_invocation(app_mod._store, "inv-http-1")

    # Insert a decision with a unique policy_name we can filter on.
    rid = policy_decisions_repo.insert_decision(
        app_mod._store,
        {
            "invocation_id": "inv-http-1",
            "policy_name": "test_api_round_trip_v1",
            "policy_version": "1.0",
            "effect": "require_human",
            "reason": "test",
            "accountable_role": "platform.admin",
            "context_snapshot": {"worker": {"risk_level": "high"}},
            "evaluation_trace": [{"op": "eq", "path": "worker.risk_level", "result": True}],
        },
    )
    # Phase-1 tenant scoping: this decision has no linked run (invocation
    # "inv-http-1" → no run → no tenant), so it resolves to NO tenant and is
    # hidden from a non-admin reader. Read it back as the platform admin, who
    # sees decisions across all tenants — that is the round-trip this asserts.
    tok = _login_token(app_client, "admin.platform")
    headers = {"Authorization": f"Bearer {tok}"}
    r = app_client.get(
        "/policies/decisions?policy_name=test_api_round_trip_v1",
        headers=headers,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total"] >= 1
    assert any(item["policy_name"] == "test_api_round_trip_v1" for item in body["items"])

    # Single-fetch endpoint.
    r = app_client.get(f"/policies/decisions/{rid}", headers=headers)
    assert r.status_code == 200
    assert r.json()["policy_name"] == "test_api_round_trip_v1"
    assert r.json()["evaluation_trace"] == [
        {"op": "eq", "path": "worker.risk_level", "result": True}
    ]
