"""PG tests for the product-funnel readers (R-29 / T-40).

Real PostgreSQL (``pg_store`` — the migrated-template clone fixture), real schema,
real SQL. These are the red-when-removed tests for every claim the readers make:

* each metric measures the definition it documents, on the real columns;
* a window boundary excludes rows outside it;
* a tenant never sees another tenant's rows;
* an empty denominator reports **unavailable with a reason**, never ``0`` — the
  invariant that stops the dashboard from lying (rules §0 invariant 4);
* ``intent_event`` being absent downgrades P-2 to a labelled proxy and keeps P-5
  honest, rather than silently reporting zero clarifies.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from services.runtime.metrics.product_funnel import (
    PRODUCT_FUNNEL_CATALOG,
    ProductMetricId,
    SampleSource,
    default_window,
)
from services.runtime.metrics.product_funnel_baseline import (
    LIVE_GATE_TASK_TYPES,
    manual_uploads_per_week,
    recordings_otp_blocked_ratio,
)
from services.runtime.metrics.product_funnel_queries import (
    READERS,
    device_steps_degraded_ratio,
    edge_devices_active_weekly,
    intent_clarify_ratio,
    issues_per_100_runs,
    measure_all,
    runs_with_device_step_ratio,
    time_to_first_workflow,
)
from services.runtime.metrics.product_funnel_sql import active_tenants, run_count

TENANT = "fptshop"
OTHER_TENANT = "longchau"

NOW = datetime(2026, 10, 16, 12, 0, 0, tzinfo=timezone.utc)
WINDOW = (NOW - timedelta(days=7), NOW)
BEFORE_WINDOW = NOW - timedelta(days=30)
IN_WINDOW = NOW - timedelta(days=2)


def _exec(store, sql: str, params: tuple = ()) -> None:
    with store._conn() as c:
        store._exec(c, sql, params)


def _mk_workflow(store, wf_id: str, *, tenant: str = TENANT, owner: str = "u1",
                 visibility: str = "personal", created_at: datetime = BEFORE_WINDOW) -> None:
    _exec(
        store,
        "INSERT INTO workflows (id, tenant_id, name, owner_sub, visibility, status, created_at) "
        "VALUES (%s,%s,%s,%s,%s,'published',%s)",
        (wf_id, tenant, f"wf {wf_id}", owner, visibility, created_at),
    )


def _mk_version(store, ver_id: str, wf_id: str, *, version: str = "1.0.0",
                published_at: datetime = IN_WINDOW, tenant: str = TENANT) -> None:
    _exec(
        store,
        "INSERT INTO workflow_versions (id, workflow_id, tenant_id, version, published_at) "
        "VALUES (%s,%s,%s,%s,%s)",
        (ver_id, wf_id, tenant, version, published_at),
    )


def _mk_intent_event(store, turn_id: str, *, sub: str = "u1", tenant: str = TENANT,
                     decision: str = "route", surface: str = "cowork",
                     created_at: datetime = IN_WINDOW) -> None:
    """One row of the intent gateway's own event log (``migrations/intent_gateway``).

    Only the columns P-2 / P-5 read are varied; the rest are the NOT NULL minimum.
    ``text_redacted`` is already-redacted by contract — never raw user text.
    """
    _exec(
        store,
        "INSERT INTO intent_event (tenant_id, principal_sub, surface, turn_id, "
        "text_redacted, decision, created_at) VALUES (%s,%s,%s,%s,%s,%s,%s)",
        (tenant, sub, surface, turn_id, "<redacted>", decision, created_at),
    )


def _mk_run(store, run_id: str, wf_id: str, *, tenant: str = TENANT,
            started_at: datetime = IN_WINDOW, status: str = "succeeded") -> None:
    _exec(
        store,
        "INSERT INTO runs (run_id, tenant_id, workflow_id, status, started_at) "
        "VALUES (%s,%s,%s,%s,%s)",
        (run_id, tenant, wf_id, status, started_at),
    )


def _mk_step(store, run_id: str, step_id: str, *, device_id: str | None = None,
             status: str = "succeeded", started_at: datetime = IN_WINDOW,
             tenant: str = TENANT) -> None:
    _exec(
        store,
        "INSERT INTO run_steps (run_id, tenant_id, step_id, step_type, device_id, status, "
        "started_at) VALUES (%s,%s,%s,'activity',%s,%s,%s)",
        (run_id, tenant, step_id, device_id, status, started_at),
    )


def _mk_device(store, device_id: str, *, tenant: str = TENANT, status: str = "active",
               last_seen_at: datetime | None = IN_WINDOW) -> None:
    _exec(
        store,
        "INSERT INTO edge_devices (device_id, tenant_id, user_sub, pubkey_ed25519, pubkey_fp, "
        "status, last_seen_at) VALUES (%s,%s,'u1','pk','fp-'||%s,%s,%s)",
        (device_id, tenant, device_id, status, last_seen_at),
    )


def _mk_issue(store, issue_id: str, *, tenant: str = TENANT,
              created_at: datetime = IN_WINDOW) -> None:
    _exec(
        store,
        "INSERT INTO issues (id, tenant_id, reporter_sub, kind, description, created_at) "
        "VALUES (%s,%s,'u1','wrong_output','sai số',%s)",
        (issue_id, tenant, created_at),
    )


def _mk_human_task(store, task_id: str, *, task_type: str, status: str,
                   tenant: str = TENANT, created_at: datetime = IN_WINDOW) -> None:
    _exec(
        store,
        "INSERT INTO human_tasks (id, task_type, title, status, tenant_id, skill_id, created_at) "
        "VALUES (%s,%s,'t',%s,%s,'sk1',%s)",
        (task_id, task_type, status, tenant, created_at),
    )


def _mk_upload(store, key: str, *, tenant: str = TENANT,
               created_at: datetime = IN_WINDOW) -> None:
    _exec(
        store,
        "INSERT INTO v2_upload_objects (object_key, tenant_id, owner_username, created_at) "
        "VALUES (%s,%s,'u1',%s)",
        (key, tenant, created_at),
    )


def _mk_kb_message(store, msg_id: str, *, verdict: str | None, role: str = "assistant",
                   tenant: str = TENANT, created_at: datetime = IN_WINDOW) -> None:
    _exec(
        store,
        "INSERT INTO kb_conversation (id, tenant_id, user_sub) VALUES (%s,%s,'u1') "
        "ON CONFLICT (id) DO NOTHING",
        (f"conv-{tenant}", tenant),
    )
    _exec(
        store,
        "INSERT INTO kb_message (id, conversation_id, tenant_id, role, content, verdict, "
        "created_at) VALUES (%s,%s,%s,%s,'hỏi',%s,%s)",
        (msg_id, f"conv-{tenant}", tenant, role, verdict, created_at),
    )


# ── catalog / contract ──────────────────────────────────────────────────────


def test_catalog_covers_every_reader_and_pins_six_series():
    """Every P-n has an identity and a reader; exactly 6 carry a series (R-29 gate)."""
    assert set(READERS) == set(PRODUCT_FUNNEL_CATALOG), "reader set drifted from catalog"
    with_series = [m.series for m in PRODUCT_FUNNEL_CATALOG.values() if m.series]
    assert with_series == [
        "agentos_edge_devices_active_weekly",
        "agentos_time_to_first_workflow_seconds",
        "agentos_issues_per_100_runs",
        "agentos_runs_with_device_step_ratio",
        "agentos_edge_steps_degraded_ratio",
        "agentos_intent_clarify_ratio",
    ]
    assert all(s.startswith("agentos_") for s in with_series), "ADR-0069 §6 namespace"


def test_default_window_is_seven_days():
    start, end = default_window(now=NOW)
    assert (end - start) == timedelta(days=7)
    assert end == NOW


# ── P-1 adoption ────────────────────────────────────────────────────────────


def test_p1_counts_only_active_devices_seen_inside_the_window(pg_store):
    _mk_device(pg_store, "dev-active-in")
    _mk_device(pg_store, "dev-active-old", last_seen_at=BEFORE_WINDOW)
    _mk_device(pg_store, "dev-revoked", status="revoked")
    _mk_device(pg_store, "dev-never", last_seen_at=None)
    _mk_device(pg_store, "dev-other-tenant", tenant=OTHER_TENANT)

    sample = edge_devices_active_weekly(pg_store, tenant_id=TENANT, window=WINDOW)

    assert sample.available and sample.source is SampleSource.DB
    assert sample.value == 1.0, "only the active device seen in-window counts"


# ── P-2 time to first published personal workflow ───────────────────────────


def test_p2_measures_from_the_intent_turn_once_intent_event_exists(pg_store):
    """With ``intent_event`` the clock starts at the TURN, which is the real P-2.

    This replaced the proxy assertion when the integration stage landed the intent
    gateway migration (handoff metrics IR #2): the table exists from now on, so the
    proxy branch is unreachable and the real definition is what must be pinned —
    `intent_event.created_at` → that same user's FIRST personal publish.
    """
    turn_at = NOW - timedelta(days=3)
    _mk_intent_event(pg_store, "turn-a", sub="alice", created_at=turn_at)
    _mk_workflow(pg_store, "wf-a", owner="alice", created_at=turn_at)
    # Two versions: MIN(published_at) wins — "time to FIRST", not "time to every".
    _mk_version(pg_store, "ver-a1", "wf-a", version="1.0.0",
                published_at=turn_at + timedelta(minutes=20))
    _mk_version(pg_store, "ver-a2", "wf-a", version="2.0.0",
                published_at=turn_at + timedelta(hours=5))
    _mk_intent_event(pg_store, "turn-b", sub="bob", created_at=turn_at)
    _mk_workflow(pg_store, "wf-b", owner="bob", created_at=turn_at)
    _mk_version(pg_store, "ver-b1", "wf-b", published_at=turn_at + timedelta(minutes=40))
    # A turn from another tenant must not contribute an observation.
    _mk_intent_event(pg_store, "turn-x", sub="alice", created_at=turn_at,
                     tenant=OTHER_TENANT)

    sample = time_to_first_workflow(pg_store, tenant_id=TENANT, window=WINDOW)

    assert sample.source is SampleSource.DB, "intent_event present ⇒ db, not proxy"
    assert "intent_event.created_at" in sample.note
    assert sample.sample_size == 2, "one observation per user"
    assert sorted(sample.values) == [1200.0, 2400.0]
    assert sample.value == pytest.approx(1800.0), "p50 of 20 and 40 minutes"


def test_p2_ignores_non_personal_and_other_tenant_workflows(pg_store):
    created = NOW - timedelta(days=3)
    _mk_workflow(pg_store, "wf-team", owner="carol", visibility="tenant", created_at=created)
    _mk_version(pg_store, "ver-team", "wf-team", published_at=created + timedelta(minutes=5))
    _mk_workflow(pg_store, "wf-other", tenant=OTHER_TENANT, owner="dave", created_at=created)
    _mk_version(pg_store, "ver-other", "wf-other", tenant=OTHER_TENANT,
                published_at=created + timedelta(minutes=5))

    sample = time_to_first_workflow(pg_store, tenant_id=TENANT, window=WINDOW)

    assert not sample.available, "no PERSONAL workflow for this tenant"
    assert sample.value is None, "unavailable must never be reported as a number"


# ── P-3 issues per 100 runs ─────────────────────────────────────────────────


def test_p3_divides_issues_by_runs_in_window(pg_store):
    _mk_workflow(pg_store, "wf-1")
    for i in range(4):
        _mk_run(pg_store, f"run-{i}", "wf-1")
    _mk_run(pg_store, "run-old", "wf-1", started_at=BEFORE_WINDOW)
    _mk_issue(pg_store, "iss-1")
    _mk_issue(pg_store, "iss-old", created_at=BEFORE_WINDOW)
    _mk_issue(pg_store, "iss-other", tenant=OTHER_TENANT)

    sample = issues_per_100_runs(pg_store, tenant_id=TENANT, window=WINDOW)

    assert sample.available and sample.value == pytest.approx(25.0), "1 issue / 4 runs"
    assert sample.sample_size == 4


def test_p3_without_runs_is_unavailable_not_zero(pg_store):
    _mk_issue(pg_store, "iss-1")

    sample = issues_per_100_runs(pg_store, tenant_id=TENANT, window=WINDOW)

    assert not sample.available and sample.value is None
    assert "mẫu số = 0" in sample.note


# ── P-4a / P-4b machine steps ───────────────────────────────────────────────


def test_p4a_counts_each_run_once_even_with_several_device_steps(pg_store):
    _mk_workflow(pg_store, "wf-1")
    _mk_run(pg_store, "run-dev", "wf-1")
    _mk_step(pg_store, "run-dev", "s1", device_id="dev-1")
    _mk_step(pg_store, "run-dev", "s2", device_id="dev-1")
    _mk_run(pg_store, "run-cloud", "wf-1")
    _mk_step(pg_store, "run-cloud", "s1")
    _mk_run(pg_store, "run-other", "wf-1", tenant=OTHER_TENANT)
    _mk_step(pg_store, "run-other", "s1", device_id="dev-9", tenant=OTHER_TENANT)

    sample = runs_with_device_step_ratio(pg_store, tenant_id=TENANT, window=WINDOW)

    assert sample.available and sample.value == pytest.approx(0.5), "1 of 2 runs"
    assert sample.sample_size == 2


def test_p4b_degraded_share_scopes_to_machine_steps(pg_store):
    _mk_workflow(pg_store, "wf-1")
    _mk_run(pg_store, "run-1", "wf-1")
    _mk_step(pg_store, "run-1", "s1", device_id="dev-1", status="degraded")
    _mk_step(pg_store, "run-1", "s2", device_id="dev-1", status="succeeded")
    _mk_step(pg_store, "run-1", "s3", device_id="dev-1", status="succeeded")
    _mk_step(pg_store, "run-1", "s4", device_id="dev-1", status="succeeded")
    # A degraded step with NO device must not inflate the machine-step ratio.
    _mk_step(pg_store, "run-1", "s5", status="degraded")

    sample = device_steps_degraded_ratio(pg_store, tenant_id=TENANT, window=WINDOW)

    assert sample.available and sample.value == pytest.approx(0.25), "1 of 4 machine steps"
    assert sample.sample_size == 4


def test_p4b_without_machine_steps_is_unavailable_not_zero(pg_store):
    _mk_workflow(pg_store, "wf-1")
    _mk_run(pg_store, "run-1", "wf-1")
    _mk_step(pg_store, "run-1", "s1")

    sample = device_steps_degraded_ratio(pg_store, tenant_id=TENANT, window=WINDOW)

    assert not sample.available and sample.value is None, "0 % would be flattering, not true"


# ── P-5 clarify ─────────────────────────────────────────────────────────────


def test_p5_counts_clarify_decisions_once_intent_event_exists(pg_store):
    """The real P-5 is the gateway's own verdict, not a KB-verdict stand-in.

    Replaced the proxy assertion when the integration stage landed the intent
    gateway migration (handoff metrics IR #2). ``decision='clarify'`` over all
    decisions of the tenant, in window — the ratio R-29 puts the ≤ 15 % target on.
    """
    _mk_intent_event(pg_store, "t1", decision="clarify")
    _mk_intent_event(pg_store, "t2", decision="clarify")
    _mk_intent_event(pg_store, "t3", decision="route")
    _mk_intent_event(pg_store, "t4", decision="route")
    # Out of window and other-tenant turns are not part of either side of the ratio.
    _mk_intent_event(pg_store, "t5", decision="clarify", created_at=BEFORE_WINDOW)
    _mk_intent_event(pg_store, "t6", decision="clarify", tenant=OTHER_TENANT)

    sample = intent_clarify_ratio(pg_store, tenant_id=TENANT, window=WINDOW)

    assert sample.source is SampleSource.DB
    assert sample.note.startswith("intent_event.decision='clarify'")
    assert sample.sample_size == 4, "decisions in window, this tenant"
    assert sample.value == pytest.approx(0.5), "2 clarifies of 4 decisions"


def test_p5_without_any_turn_is_unavailable_not_zero(pg_store):
    """No turn at all ⇒ no sample. A flat 0 % would read as "we never ask back"."""
    sample = intent_clarify_ratio(pg_store, tenant_id=TENANT, window=WINDOW)
    assert not sample.available and sample.value is None


# ── P-6 manual uploads ──────────────────────────────────────────────────────


def test_p6_normalises_uploads_to_a_seven_day_rate(pg_store):
    window = (NOW - timedelta(days=14), NOW)
    for i in range(4):
        _mk_upload(pg_store, f"key-{i}", created_at=NOW - timedelta(days=1 + i))
    _mk_upload(pg_store, "key-old", created_at=NOW - timedelta(days=40))
    _mk_upload(pg_store, "key-other", tenant=OTHER_TENANT)

    sample = manual_uploads_per_week(pg_store, tenant_id=TENANT, window=window)

    assert sample.available and sample.value == pytest.approx(2.0), "4 uploads / 14 days"
    assert sample.sample_size == 4


# ── P-7 OTP-blocked recordings ──────────────────────────────────────────────


def test_p7_live_gate_types_exclude_by_design_human_steps():
    assert LIVE_GATE_TASK_TYPES == ("otp_input", "captcha_solve")


def test_p7_expired_share_of_live_gate_tasks(pg_store):
    _mk_human_task(pg_store, "t1", task_type="otp_input", status="expired")
    _mk_human_task(pg_store, "t2", task_type="captcha_solve", status="completed")
    _mk_human_task(pg_store, "t3", task_type="otp_input", status="completed")
    _mk_human_task(pg_store, "t4", task_type="otp_input", status="completed")
    # manual_data_entry is a by-design human step, not a blocked recording.
    _mk_human_task(pg_store, "t5", task_type="manual_data_entry", status="expired")
    _mk_human_task(pg_store, "t6", task_type="otp_input", status="expired",
                   tenant=OTHER_TENANT)

    sample = recordings_otp_blocked_ratio(pg_store, tenant_id=TENANT, window=WINDOW)

    assert sample.available and sample.value == pytest.approx(0.25), "1 expired of 4"
    assert sample.sample_size == 4


def test_p7_without_live_gate_tasks_names_the_labelling_gap(pg_store):
    _mk_human_task(pg_store, "t1", task_type="manual_data_entry", status="expired")

    sample = recordings_otp_blocked_ratio(pg_store, tenant_id=TENANT, window=WINDOW)

    assert not sample.available and sample.value is None
    assert "manual_data_entry" in sample.note, "a bare 'no data' would hide the real gap"


# ── shared plumbing ─────────────────────────────────────────────────────────


def test_run_count_falls_back_to_the_chain_claim_when_tenant_id_is_blank(pg_store):
    """``runs.tenant_id`` defaults to ``''``, so NULLIF + the chain claim must apply."""
    _mk_workflow(pg_store, "wf-1")
    _exec(
        pg_store,
        "INSERT INTO runs (run_id, tenant_id, workflow_id, status, started_at, inputs_json) "
        "VALUES ('run-claim','', 'wf-1','succeeded',%s,'{\"chain\":\"fptshop\"}'::jsonb)",
        (IN_WINDOW,),
    )
    _mk_run(pg_store, "run-column", "wf-1")

    assert run_count(pg_store, tenant_id=TENANT, window=WINDOW) == 2


def test_active_tenants_unions_runs_and_devices_busiest_first(pg_store):
    _mk_workflow(pg_store, "wf-1")
    _mk_workflow(pg_store, "wf-2", tenant=OTHER_TENANT)
    for i in range(3):
        _mk_run(pg_store, f"run-{i}", "wf-1")
    _mk_run(pg_store, "run-other", "wf-2", tenant=OTHER_TENANT)
    _mk_device(pg_store, "dev-1", tenant=OTHER_TENANT)

    assert active_tenants(pg_store, window=WINDOW) == [TENANT, OTHER_TENANT]
    assert active_tenants(pg_store, window=WINDOW, limit=1) == [TENANT]


def test_measure_all_returns_every_metric_id(pg_store):
    samples = measure_all(pg_store, tenant_id=TENANT, window=WINDOW)
    assert set(samples) == set(ProductMetricId)
    assert all(s.metric_id is mid for mid, s in samples.items())
