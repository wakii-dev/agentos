"""Regression guard: scheduled workflows must fire in the user's timezone, not UTC.

Root cause this guards
----------------------
The three Temporal Schedule creation sites
(``activate_flow._create_temporal_schedule``, ``routes_workflows.create_schedule``,
``routes_workflows._reconcile_temporal_mode_change``) each built a
``ScheduleSpec(cron_expressions=[...])`` WITHOUT ``time_zone_name``. Temporal then
evaluated the cron in UTC, so a "17:00 Asia/Ho_Chi_Minh" schedule (persisted
correctly in ``workflow_schedules.timezone``) fired at 17:00 UTC == 00:00 VN (+7h).

The fix collapses Schedule construction into the shared
``services.runtime.temporal_schedule.build_scheduled_run_schedule`` helper, which
ALWAYS forwards ``time_zone_name``. These tests assert (a) the helper sets the zone
on the spec and (b) ``_create_temporal_schedule`` forwards its ``time_zone_name``
through to the helper.
"""
from __future__ import annotations


def test_helper_sets_timezone_on_spec():
    from services.runtime.temporal_schedule import (
        SCHEDULED_RUN_WORKFLOW,
        build_scheduled_run_schedule,
    )

    sched = build_scheduled_run_schedule(
        workflow_id="wf_tz",
        cron="0 17 * * *",
        time_zone_name="Asia/Ho_Chi_Minh",
        action_run_id="sched-run-wf_tz",
        default_inputs={"department_scope": ["finance"]},
    )

    # The whole point of the fix: the spec carries the timezone so the cron is NOT
    # interpreted as UTC.
    assert sched.spec.time_zone_name == "Asia/Ho_Chi_Minh"
    assert sched.spec.cron_expressions == ["0 17 * * *"]
    # Action shape unchanged (bootstrap workflow + correct arg arity).
    assert sched.action.workflow == SCHEDULED_RUN_WORKFLOW
    assert sched.action.args == ["wf_tz", {"department_scope": ["finance"]}]


def test_helper_missing_timezone_yields_none_not_crash():
    """A falsy tz must not raise — it degrades to Temporal's default (UTC) and is
    logged, so the guard rail is visible but never blocks scheduling."""
    from services.runtime.temporal_schedule import build_scheduled_run_schedule

    sched = build_scheduled_run_schedule(
        workflow_id="wf_no_tz",
        cron="0 9 * * *",
        time_zone_name="",
        action_run_id="sched-run-wf_no_tz",
    )
    assert sched.spec.time_zone_name is None


def test_helper_puts_initial_pause_state_inside_schedule():
    from services.runtime.temporal_schedule import build_scheduled_run_schedule

    sched = build_scheduled_run_schedule(
        workflow_id="wf_paused",
        cron="0 9 * * *",
        time_zone_name="Asia/Ho_Chi_Minh",
        action_run_id="sched-run-wf-paused",
        paused=True,
    )

    assert sched.state.paused is True


def test_create_temporal_schedule_forwards_timezone(monkeypatch):
    """activate_flow._create_temporal_schedule must forward its resolved timezone to
    the shared helper (the drift bug was a dropped tz on exactly this path)."""
    from services.runtime.ai import activate_flow
    from services.runtime import temporal_schedule

    # Force the "Temporal available" branch.
    monkeypatch.setattr(
        "services.api.config.get_temporal_host", lambda: "localhost:7233")
    monkeypatch.setattr(
        "services.api.config.get_temporal_namespace", lambda: "default")

    captured: dict = {}

    def _fake_build(**kwargs):
        captured.update(kwargs)
        return object()  # opaque schedule; fake client ignores it

    monkeypatch.setattr(temporal_schedule, "build_scheduled_run_schedule", _fake_build)

    class _FakeClient:
        async def create_schedule(self, schedule_id, schedule, **kw):
            captured["schedule_id"] = schedule_id
            return None

    async def _fake_connect(host, namespace="", **kwargs):
        return _FakeClient()

    # Client is imported inside _async_create as ``from temporalio.client import Client``.
    monkeypatch.setattr("temporalio.client.Client.connect", _fake_connect)

    result = activate_flow._create_temporal_schedule(
        "wf_abc",
        "0 17 * * *",
        time_zone_name="Asia/Ho_Chi_Minh",
        default_inputs={"notify_on": ["failure"]},
    )

    assert result == "sched_wf_abc"
    assert captured["time_zone_name"] == "Asia/Ho_Chi_Minh"
    assert captured["cron"] == "0 17 * * *"
    assert captured["workflow_id"] == "wf_abc"


# ── Update path (in-place edit) must ALSO forward the timezone (root-cause leak) ──
def test_apply_spec_update_forwards_cron_and_timezone():
    from types import SimpleNamespace
    from services.runtime.temporal_schedule import apply_run_schedule_spec_update

    sched = SimpleNamespace(spec=SimpleNamespace(cron_expressions=["0 0 * * *"], time_zone_name=None))
    out = apply_run_schedule_spec_update(sched, cron="0 17 * * *", time_zone_name="Asia/Ho_Chi_Minh")
    assert out.spec.cron_expressions == ["0 17 * * *"]
    assert out.spec.time_zone_name == "Asia/Ho_Chi_Minh"


def test_apply_spec_update_forwards_timezone_even_without_cron():
    # Editing ONLY the timezone (or re-saving a pre-fix UTC schedule) must still push the
    # zone to the live schedule — the exact update-path leak that kept the +7h drift.
    from types import SimpleNamespace
    from services.runtime.temporal_schedule import apply_run_schedule_spec_update

    sched = SimpleNamespace(spec=SimpleNamespace(cron_expressions=["0 17 * * *"], time_zone_name=None))
    apply_run_schedule_spec_update(sched, cron=None, time_zone_name="Asia/Ho_Chi_Minh")
    assert sched.spec.cron_expressions == ["0 17 * * *"]  # untouched
    assert sched.spec.time_zone_name == "Asia/Ho_Chi_Minh"  # forwarded


# ── next_run DISPLAY field must match the resolved schedule timezone ─────────
#
# Root cause (separate from the Temporal-firing bug above): `compute_next_run`
# hardcoded `datetime.now(timezone.utc)` regardless of the schedule's own
# resolved zone. Every other tier (parse_schedule, _resolve_schedule_tz, the
# Temporal ScheduleSpec) already evaluates in the schedule's zone (default
# Asia/Ho_Chi_Minh) — only the `next_run` value persisted on `workflows` was
# out of sync, so e.g. "hàng ngày lúc 16h56" showed a `+00:00` next_run even
# though the real Temporal cron fires correctly at 16:56 local time.


class TestComputeNextRunTimezone:
    """Unit tests for the pure `compute_next_run` heuristic — no store/Temporal
    involved, just the timezone arithmetic."""

    def test_default_timezone_is_vietnam(self):
        from services.runtime.ai.activate_flow import compute_next_run

        next_run = compute_next_run("56 16 * * *")
        assert next_run.endswith("+07:00"), next_run

    def test_explicit_timezone_is_honoured(self):
        from services.runtime.ai.activate_flow import compute_next_run

        # A different IANA zone must produce a different UTC-offset suffix —
        # proves the function is NOT hardcoded to Asia/Ho_Chi_Minh internally,
        # only defaulted to it.
        next_run = compute_next_run("0 9 * * *", "UTC")
        assert next_run.endswith("+00:00"), next_run

    def test_next_run_carries_the_requested_hour_minute(self):
        from services.runtime.ai.activate_flow import compute_next_run
        from datetime import datetime

        next_run = compute_next_run("56 16 * * *", "Asia/Ho_Chi_Minh")
        dt = datetime.fromisoformat(next_run)
        assert dt.hour == 16
        assert dt.minute == 56
        assert dt.utcoffset().total_seconds() == 7 * 3600

    def test_never_returns_utc_offset_for_a_non_utc_zone(self):
        """The exact regression: before the fix this always returned +00:00
        regardless of the zone argument."""
        from services.runtime.ai.activate_flow import compute_next_run

        next_run = compute_next_run("30 8 * * *", "Asia/Tokyo")
        assert next_run.endswith("+09:00"), next_run
        assert not next_run.endswith("+00:00")


class TestActivateNextRunMatchesResolvedTimezone:
    """Integration: activate_workflow must persist a `next_run` that agrees with
    the SAME timezone resolved for the Temporal schedule / DB row — not UTC.

    ``activate_workflow`` refuses (NOT_RUNNABLE) a graph with no executable
    agent_specs — the autouse session-store fixture that supplies them lives in
    ``test_activate_flow.py`` and does not apply across test files, so each test
    here mocks ``get_teams_session_store`` itself with the same default specs.
    """

    def _mock_runnable_session(self, monkeypatch):
        from services.tests.test_activate_flow import _default_session_specs

        class _SessStore:
            def get(self, sid):
                return {"analysis": {}, "agent_specs": _default_session_specs()}

        monkeypatch.setattr(
            "services.api.teams_session_store.get_teams_session_store",
            lambda: _SessStore(),
        )

    def test_next_run_uses_vietnam_offset_by_default(self, monkeypatch):
        from services.runtime.ai.activate_flow import activate_workflow
        from services.tests.test_activate_flow import _valid_graph, _RecordingStore

        self._mock_runnable_session(monkeypatch)
        r = activate_workflow(
            "s1", _valid_graph(), "hàng ngày lúc 16h56", ["dept"], [],
            "user1", tenant_id="t1", store=_RecordingStore(),
        )
        assert r["ok"] is True, r
        next_run = r["data"]["next_run"]
        assert next_run.endswith("+07:00"), next_run
        assert "16:56" in next_run

    def test_next_run_offset_matches_persisted_schedule_timezone_row(self, monkeypatch):
        """The `workflow_schedules.timezone` column and the `next_run` display
        value must be derived from the SAME resolution — no silent divergence
        between the two."""
        from services.runtime.ai.activate_flow import activate_workflow
        from services.tests.test_activate_flow import _valid_graph, _RecordingStore

        self._mock_runnable_session(monkeypatch)
        store = _RecordingStore()
        r = activate_workflow(
            "s1", _valid_graph(), "daily at 9:00", ["dept"], [], "user1",
            tenant_id="t1", store=store,
        )
        assert r["ok"] is True, r

        sched_inserts = [c for c in store.calls if "INTO workflow_schedules" in c[0]]
        assert sched_inserts, "schedules INSERT must run"
        persisted_tz = sched_inserts[0][1][3]  # column order: (..., cron, timezone, ...)
        assert persisted_tz == "Asia/Ho_Chi_Minh"

        next_run = r["data"]["next_run"]
        assert next_run.endswith("+07:00")

    def test_next_run_follows_tenant_override_timezone(self, monkeypatch):
        """A tenant with a NON-default reporting timezone (config-sot P3 / B5)
        must see next_run in ITS zone, not the Asia/Ho_Chi_Minh system default —
        proves the fix threads through _resolve_schedule_tz generically instead
        of hardcoding the VN zone inside compute_next_run."""
        from services.runtime.ai.activate_flow import activate_workflow
        from services.tests.test_activate_flow import _valid_graph, _RecordingStore

        self._mock_runnable_session(monkeypatch)
        monkeypatch.setattr(
            "services.api.config.tenant_timezone",
            lambda tenant_id=None: "America/New_York",
        )
        r = activate_workflow(
            "s1", _valid_graph(), "daily at 9:00", ["dept"], [], "user1",
            tenant_id="tenant_ny", store=_RecordingStore(),
        )
        assert r["ok"] is True, r
        next_run = r["data"]["next_run"]
        assert next_run.endswith("-05:00") or next_run.endswith("-04:00"), next_run
