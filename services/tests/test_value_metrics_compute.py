"""Unit tests for the value-metrics compute core (R-01..R-05).

A real PostgreSQL store (the ``pg_store`` fidelity lane) is seeded with
deterministic runs/steps/approvals/ai_invocations, then the pure-compute
ValueMetricsService is asserted against hand-computed expected values. No HTTP.
"""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from services.runtime.metrics import (
    AssumptionsProvider, MetricKey, ValueMetricsService,
)

_TENANT = "fptshop"
_OTHER = "long_chau"
_BASE = datetime(2026, 5, 1, 8, 0, 0)


def _iso(dt: datetime) -> str:
    return dt.isoformat()


@pytest.fixture
def store(pg_store):
    """Real ``PgStore`` on an isolated cloned PG DB (was: per-test SQLite file)."""
    return pg_store


def _seed_run(store, *, run_id, tenant, workflow="wf.a", started, finished=None,
              status="succeeded", domain="finance"):
    with store._conn() as c:
        # runs.workflow_id → workflows(id) FK is enforced on a fresh PG DB.
        store._exec(c,
            "INSERT INTO workflows (id, name) VALUES (?, ?) "
            "ON CONFLICT (id) DO NOTHING", (workflow, workflow))
        store._exec(c,
            "INSERT INTO runs (run_id, workflow_id, workflow_version, status, "
            "started_at, finished_at, inputs_json, workspace, initiator, tenant_id) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (run_id, workflow, "1.0.0", status, _iso(started),
             _iso(finished) if finished else None,
             '{"chain": "%s", "domain": "%s"}' % (tenant, domain),
             "/tmp", "tester", tenant))


def _seed_step(store, *, run_id, step_id, step_type, status):
    with store._conn() as c:
        store._exec(c,
            "INSERT INTO run_steps (run_id, step_id, step_type, status, started_at, tenant_id) "
            "VALUES (?,?,?,?,?, 'frt')", (run_id, step_id, step_type, status, _iso(_BASE)))


def _seed_approval(store, *, run_id, step_id, status, created, decided=None):
    import uuid
    with store._conn() as c:
        store._exec(c,
            "INSERT INTO approvals (approval_id, run_id, step_id, status, "
            "payload_json, created_at, decided_at) VALUES (?,?,?,?,?,?,?)",
            (f"appr_{uuid.uuid4().hex[:8]}", run_id, step_id, status, "{}",
             _iso(created), _iso(decided) if decided else None))


def _seed_invocation(store, *, run_id, task_id, invocation_id):
    with store._conn() as c:
        # worker_invocations.worker_id → workers(worker_id) FK is enforced on a fresh PG DB.
        store._exec(c,
            "INSERT INTO workers (worker_id, tenant_id) VALUES (?, 'frt') ON CONFLICT (worker_id) DO NOTHING", ("worker.x",))
        store._exec(c,
            "INSERT INTO worker_invocations (invocation_id, worker_id, run_id, task_id, "
            "status, started_at) VALUES (?,?,?,?,?,?)",
            (invocation_id, "worker.x", run_id, task_id, "succeeded", _iso(_BASE)))


def _seed_policy(store, *, invocation_id, effect):
    with store._conn() as c:
        store._exec(c,
            "INSERT INTO policy_decisions (invocation_id, policy_name, effect) "
            "VALUES (?,?,?)", (invocation_id, "p.x", effect))


def _seed_tokens(store, *, tenant, created, inp, out):
    import uuid
    with store._conn() as c:
        store._exec(c,
            "INSERT INTO ai_invocations (invocation_id, tenant_id, feature, model, "
            "input_tokens, output_tokens, status, created_at) VALUES (?,?,?,?,?,?,?,?)",
            (f"ai_{uuid.uuid4().hex[:8]}", tenant, "f", "m", inp, out,
             "success", _iso(created)))


def _svc(store) -> ValueMetricsService:
    return ValueMetricsService(store, AssumptionsProvider(store))


def _window():
    return (_iso(_BASE - timedelta(days=1)), _iso(_BASE + timedelta(days=30)))


# ── R-01 automation ──────────────────────────────────────────────────────────
def test_automation_rate(store):
    """3 decision steps; 2 auto-complete, 1 raises an approval → rate 2/3."""
    _seed_run(store, run_id="r1", tenant=_TENANT, started=_BASE,
              finished=_BASE + timedelta(minutes=5))
    # two auto-completed worker steps
    _seed_step(store, run_id="r1", step_id="s1", step_type="worker", status="succeeded")
    _seed_step(store, run_id="r1", step_id="s2", step_type="worker", status="succeeded")
    # one gated approval step
    _seed_step(store, run_id="r1", step_id="s3", step_type="approval", status="succeeded")
    _seed_approval(store, run_id="r1", step_id="s3", status="approved", created=_BASE)

    res = _svc(store).automation_rate(tenant_id=_TENANT, window=_window())
    assert res.decision_steps == 3
    assert res.auto_steps == 2
    assert res.rate == pytest.approx(2 / 3)


def test_automation_rate_none_when_no_decision_steps(store):
    _seed_run(store, run_id="r0", tenant=_TENANT, started=_BASE,
              finished=_BASE + timedelta(minutes=1))
    _seed_step(store, run_id="r0", step_id="s1", step_type="transform", status="succeeded")
    res = _svc(store).automation_rate(tenant_id=_TENANT, window=_window())
    assert res.decision_steps == 0
    assert res.rate is None


# ── R-03 escalation ──────────────────────────────────────────────────────────
def test_escalation_rate_counts_approval_and_policy(store):
    _seed_run(store, run_id="r1", tenant=_TENANT, started=_BASE,
              finished=_BASE + timedelta(minutes=5))
    _seed_step(store, run_id="r1", step_id="s1", step_type="worker", status="succeeded")
    _seed_step(store, run_id="r1", step_id="s2", step_type="approval", status="succeeded")
    _seed_approval(store, run_id="r1", step_id="s2", status="rejected",
                   created=_BASE, decided=_BASE + timedelta(minutes=2))
    # a policy escalate on a normal step makes it a gated decision step
    _seed_step(store, run_id="r1", step_id="s3", step_type="action", status="succeeded")
    _seed_invocation(store, run_id="r1", task_id="s3", invocation_id="inv3")
    # 'escalate' is rejected by chk_policy_decisions_effect on PG; 'deny' is a
    # valid effect that step_outcomes counts identically (effect IN ('escalate','deny')).
    _seed_policy(store, invocation_id="inv3", effect="deny")

    res = _svc(store).escalation_rate(tenant_id=_TENANT, window=_window())
    assert res.decision_steps == 3
    assert res.approvals_raised == 2  # approval step + policy-escalated step
    assert res.rate == pytest.approx(2 / 3)
    assert res.rejected == 1
    assert res.avg_time_to_decide_ms == pytest.approx(120000.0)


# ── R-02 cycle time ──────────────────────────────────────────────────────────
def test_cycle_time_percentiles_and_explicit_baseline(store):
    durations_min = [2, 4, 6, 8, 10]
    for i, m in enumerate(durations_min):
        _seed_run(store, run_id=f"r{i}", tenant=_TENANT, started=_BASE + timedelta(hours=i),
                  finished=_BASE + timedelta(hours=i, minutes=m))
    # explicit baseline = 12 minutes = 720000 ms
    with store._conn() as c:
        store._exec(c,
            "INSERT INTO business_outcomes (tenant_id, domain_pack, metric_name, "
            "metric_value, unit, period_start, period_end, captured_at, metadata) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (_TENANT, "", "manual_cycle_time_ms", 720000.0, "ms",
             _iso(_BASE), _iso(_BASE), _iso(_BASE), "{}"))

    res = _svc(store).cycle_time(tenant_id=_TENANT, window=_window())
    assert res.count == 5
    assert res.p50_seconds == pytest.approx(6 * 60)  # median = 6 min
    assert res.baseline_tier == "explicit"
    assert res.baseline_seconds == pytest.approx(720)
    # reduction = (720000 - 360000) / 720000 = 0.5
    assert res.reduction == pytest.approx(0.5)


def test_cycle_time_no_baseline_returns_none_reduction(store):
    _seed_run(store, run_id="r1", tenant=_TENANT, started=_BASE,
              finished=_BASE + timedelta(minutes=3))
    res = _svc(store).cycle_time(tenant_id=_TENANT, window=_window())
    assert res.baseline_tier == "none"
    assert res.reduction is None


# ── R-04 cost / value ────────────────────────────────────────────────────────
def test_cost_value_none_when_assumptions_unconfigured(store):
    _seed_run(store, run_id="r1", tenant=_TENANT, started=_BASE,
              finished=_BASE + timedelta(minutes=5))
    _seed_step(store, run_id="r1", step_id="s1", step_type="worker", status="succeeded")
    _seed_tokens(store, tenant=_TENANT, created=_BASE, inp=1000, out=500)

    res = _svc(store).cost_value(tenant_id=_TENANT, window=_window())
    # cost still computed from default token price; value chain is None (no config)
    assert res.input_tokens == 1000 and res.output_tokens == 500
    assert res.value_usd is None
    assert res.hours_saved is None
    assert "assumptions not configured" in res.warnings  # legacy text kept
    assert res.warning_codes == ["assumptions_not_configured"]  # #1676: stable code
    summary = _svc(store).summary(tenant_id=_TENANT, window=_window())
    assert summary["warning_codes"] == ["assumptions_not_configured"]
    assert summary["warnings"] == ["assumptions not configured"]


def test_cost_value_with_configured_assumptions(store):
    _seed_run(store, run_id="r1", tenant=_TENANT, started=_BASE,
              finished=_BASE + timedelta(minutes=5))
    _seed_step(store, run_id="r1", step_id="s1", step_type="worker", status="succeeded")
    _seed_step(store, run_id="r1", step_id="s2", step_type="worker", status="succeeded")
    _seed_tokens(store, tenant=_TENANT, created=_BASE, inp=1000, out=1000)
    # configure assumptions: 30 min/step, $60/hr, $0.01/1k tokens
    for key, val in (("roi.manual_minutes_per_step", "30"),
                     ("roi.loaded_labor_rate_usd", "60"),
                     ("roi.token_price_per_1k", "0.01")):
        with store._conn() as c:
            store._exec(c,
                "INSERT INTO tenant_config (tenant_id, key, value, created_at, updated_at) "
                "VALUES (?,?,?,?,?)", (_TENANT, key, val, _iso(_BASE), _iso(_BASE)))

    res = _svc(store).cost_value(tenant_id=_TENANT, window=_window())
    # 2 auto steps * 30 min / 60 = 1.0 hour saved
    assert res.hours_saved == pytest.approx(1.0)
    # value = 1.0 hr * $60 = $60
    assert res.value_usd == pytest.approx(60.0)
    # cost = 2000 tokens / 1000 * 0.01 = $0.02
    assert res.cost_usd == pytest.approx(0.02)
    assert res.net_value_usd == pytest.approx(59.98)
    assert res.warnings == [] and res.warning_codes == []
    assert res.roi_ratio == pytest.approx(60.0 / 0.02)


# ── R-05 trend ───────────────────────────────────────────────────────────────
def test_trend_emits_empty_buckets(store):
    _seed_run(store, run_id="r1", tenant=_TENANT, started=_BASE,
              finished=_BASE + timedelta(minutes=5))
    _seed_step(store, run_id="r1", step_id="s1", step_type="worker", status="succeeded")
    window = (_iso(_BASE - timedelta(days=2)), _iso(_BASE + timedelta(days=2)))
    res = _svc(store).trend(tenant_id=_TENANT, window=window, bucket="day",
                            metric=MetricKey.AUTOMATION_RATE.value)
    # 4 day-buckets; most are empty (None), one has data
    assert len(res["series"]) >= 4
    assert any(p["value"] is not None for p in res["series"])
    assert any(p["value"] is None for p in res["series"])


def test_trend_rejects_unknown_metric(store):
    with pytest.raises(ValueError):
        _svc(store).trend(tenant_id=_TENANT, window=_window(), metric="bogus")


# ── R-07 breakdown ───────────────────────────────────────────────────────────
def test_breakdown_by_domain_filters_per_group(store):
    """Each domain group must reflect ONLY its own runs/steps (no tenant-wide leak).

    Regression guard: previously per-domain summary was always computed with
    workflow_id=None, so every domain row returned identical tenant-wide numbers.
    """
    # finance domain: 2 auto steps → automation 1.0
    _seed_run(store, run_id="f1", tenant=_TENANT, started=_BASE,
              finished=_BASE + timedelta(minutes=5), domain="finance")
    _seed_step(store, run_id="f1", step_id="s1", step_type="worker", status="succeeded")
    _seed_step(store, run_id="f1", step_id="s2", step_type="worker", status="succeeded")
    # supplychain domain: 1 gated approval step → automation 0.0
    _seed_run(store, run_id="c1", tenant=_TENANT, started=_BASE,
              finished=_BASE + timedelta(minutes=9), domain="supplychain")
    _seed_step(store, run_id="c1", step_id="s1", step_type="approval", status="succeeded")
    _seed_approval(store, run_id="c1", step_id="s1", status="approved", created=_BASE)

    res = _svc(store).breakdown(tenant_id=_TENANT, window=_window(), group_by="domain")
    by = {g["group"]: g for g in res["groups"]}
    assert set(by) == {"finance", "supplychain"}
    # If domain were not threaded through, both rows would be tenant-wide (2/3).
    assert by["finance"]["automation_rate"] == pytest.approx(1.0)
    assert by["supplychain"]["automation_rate"] == pytest.approx(0.0)
    assert by["supplychain"]["escalation_rate"] == pytest.approx(1.0)


def test_breakdown_by_workflow_filters_per_group(store):
    """Per-workflow breakdown isolates each flow's steps."""
    _seed_run(store, run_id="w1", tenant=_TENANT, workflow="wf.alpha", started=_BASE,
              finished=_BASE + timedelta(minutes=5))
    _seed_step(store, run_id="w1", step_id="s1", step_type="worker", status="succeeded")
    _seed_run(store, run_id="w2", tenant=_TENANT, workflow="wf.beta", started=_BASE,
              finished=_BASE + timedelta(minutes=9))
    _seed_step(store, run_id="w2", step_id="s1", step_type="approval", status="succeeded")
    _seed_approval(store, run_id="w2", step_id="s1", status="approved", created=_BASE)

    res = _svc(store).breakdown(tenant_id=_TENANT, window=_window(), group_by="workflow_id")
    by = {g["group"]: g for g in res["groups"]}
    assert by["wf.alpha"]["automation_rate"] == pytest.approx(1.0)
    assert by["wf.beta"]["automation_rate"] == pytest.approx(0.0)


# ── R-06 tenant isolation at the query layer ─────────────────────────────────
def test_metrics_do_not_leak_across_tenants(store):
    # tenant A: 2 auto steps
    _seed_run(store, run_id="a1", tenant=_TENANT, started=_BASE,
              finished=_BASE + timedelta(minutes=5))
    _seed_step(store, run_id="a1", step_id="s1", step_type="worker", status="succeeded")
    _seed_step(store, run_id="a1", step_id="s2", step_type="worker", status="succeeded")
    # tenant B: 1 gated step — must not appear in A's numbers
    _seed_run(store, run_id="b1", tenant=_OTHER, started=_BASE,
              finished=_BASE + timedelta(minutes=9))
    _seed_step(store, run_id="b1", step_id="s1", step_type="approval", status="succeeded")
    _seed_approval(store, run_id="b1", step_id="s1", status="approved", created=_BASE)

    a = _svc(store).automation_rate(tenant_id=_TENANT, window=_window())
    assert a.decision_steps == 2 and a.auto_steps == 2 and a.rate == 1.0
    b = _svc(store).automation_rate(tenant_id=_OTHER, window=_window())
    assert b.decision_steps == 1 and b.auto_steps == 0 and b.rate == 0.0


def test_every_warning_code_has_its_legacy_text():
    """#1676: ``warnings`` is derived from ``WARNING_TEXT[code]`` — a code declared
    without text would KeyError at compute time (review K, P3 on !207)."""
    from services.runtime.metrics import value_service as vs

    codes = {v for k, v in vars(vs).items() if k.startswith("WARNING_") and isinstance(v, str)}
    assert codes and codes == set(vs.WARNING_TEXT)
