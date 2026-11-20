"""HR-07b T-15 (spec hr-07b-econtract-signing-reminder R-19, G-8): a scheduled run that
ends failed / partially_failed / cancelled tells its owner over FPT Chat, once.

Offline: ``run_failure_alert.run_end_hook`` runs for real; its edges are fakes — the store
(``get_run`` + ``audit``), ``send_text`` (records every message), the ``notify_sends``
ledger (``notify_send._claim`` / ``_settle`` on an in-memory dict, same claim semantics),
the owner lookup (``notify_digest._owner_email``), the FPT Chat switch and the Portal link.
The ledger SQL itself is ``notify_send``'s, covered by its own PG tests (not re-run here).
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from services.runtime import run_failure_alert as rfa

RUN = "run-sched-1"
TENANT = "t-hr"
WF = "wf_hr_07b"
OWNER_EMAIL = "owner@corp.test"
LINK = f"https://portal.test/runs/{RUN}"
CLOCK = {"at": "2026-11-19T12:00:05+07:00", "tz": "Asia/Ho_Chi_Minh"}


def _run(**over: Any) -> dict:
    run = {"run_id": RUN, "tenant_id": TENANT, "workflow_id": WF,
           "workflow_name": "Nhắc ký hợp đồng điện tử", "status": "failed",
           "initiator": "scheduler", "error": "ValueError: NOTIFY_NO_RECIPIENT: step 's07a'",
           "started_at": datetime(2026, 11, 19, 5, 0, 5, tzinfo=ZoneInfo("UTC")),
           "inputs_json": {"notify_on": ["failed"], "_param_clock": CLOCK}}
    run.update(over)
    return run


class _Store:
    def __init__(self, run: dict | None) -> None:
        self.run = run
        self.audits: list[tuple[str, dict]] = []

    def get_run(self, run_id: str) -> dict | None:
        return self.run

    def audit(self, *, event_type: str, run_id: str | None = None, tenant_id: str = "",
              payload: dict | None = None, actor: str | None = None) -> None:
        self.audits.append((event_type, dict(payload or {})))


@pytest.fixture
def env(monkeypatch):
    from services.notifications import service
    from services.runtime import run_summary
    from services.runtime.activities import notify_digest as nd
    from services.runtime.activities import notify_send as ns

    state: dict[str, Any] = {"sends": [], "ledger": {}, "metrics": [], "enabled": True,
                             "owner": OWNER_EMAIL, "store": _Store(_run())}

    def send_text(recipients, text, *, tenant_id=None, trace_id="", channel="fptchat"):
        state["sends"].append({"to": list(recipients), "text": text, "tenant": tenant_id})
        return service.NotificationResult(sent=True, recipients_count=len(recipients),
                                          outcome="sent", trace_id=trace_id, message_id="m-1")

    def owner_email(store, run, *, workflow_id, step_id):
        if isinstance(state["owner"], BaseException):
            raise state["owner"]
        return state["owner"]

    def _claim(store, *, run_id, step_id, tenant_id, channel):
        prev = state["ledger"].get((run_id, step_id))
        if prev not in ("sent", "sending"):
            state["ledger"][(run_id, step_id)] = "sending"
        return prev

    def _settle(store, *, run_id, step_id, status, count, message_id, error):
        state["ledger"][(run_id, step_id)] = status

    monkeypatch.setattr(service, "send_text", send_text)
    monkeypatch.setattr(service, "channel_enabled", lambda tenant_id=None: state["enabled"])
    monkeypatch.setattr(service, "count_send",
                        lambda channel, outcome: state["metrics"].append(outcome))
    monkeypatch.setattr(run_summary, "portal_run_link",
                        lambda run_id, tenant_id: f"https://portal.test/runs/{run_id}")
    monkeypatch.setattr(nd, "_owner_email", owner_email)
    monkeypatch.setattr(ns, "_claim", _claim)
    monkeypatch.setattr(ns, "_settle", _settle)
    monkeypatch.setattr(ns, "_ledger_status", lambda store, *, run_id, step_id:
                        state["ledger"].get((run_id, step_id)))
    monkeypatch.setattr(rfa, "_store", lambda: state["store"])
    return state


def _outcomes(state) -> list[str]:
    return [p.get("outcome") for ev, p in state["store"].audits
            if ev == "notify.run_failed_alert"]


def test_scheduled_failed_with_notify_on_sends_one(env):
    rfa.run_end_hook(RUN)
    assert len(env["sends"]) == 1
    sent = env["sends"][0]
    assert sent["to"] == [OWNER_EMAIL] and sent["tenant"] == TENANT
    assert sent["text"] == ("Lịch chạy «Nhắc ký hợp đồng điện tử» lúc 12:00 19/11 bị lỗi "
                            "(thất bại): ValueError: NOTIFY_NO_RECIPIENT. "
                            f"Anh chị xem chi tiết: {LINK}")
    assert env["ledger"] == {(RUN, rfa.STEP_ID): "sent"}
    assert _outcomes(env) == ["sent"]


def test_second_call_does_not_resend(env):
    rfa.run_end_hook(RUN)
    rfa.run_end_hook(RUN)
    assert len(env["sends"]) == 1
    assert _outcomes(env) == ["sent", "duplicate"]
    assert "duplicate" in env["metrics"]


@pytest.mark.parametrize("initiator", ["alice", "trial", "handoff", ""])
def test_manual_run_failed_no_alert(env, initiator):
    env["store"].run = _run(initiator=initiator)
    rfa.run_end_hook(RUN)
    assert env["sends"] == [] and env["ledger"] == {} and env["store"].audits == []


@pytest.mark.parametrize("inputs", [{}, {"notify_on": []}, {"notify_on": ["succeeded"]},
                                    {"notify_on": None}, {"department_scope": ["HR"]}])
def test_no_notify_on_no_alert(env, inputs):
    env["store"].run = _run(inputs_json=inputs)
    rfa.run_end_hook(RUN)
    assert env["sends"] == [] and env["ledger"] == {} and env["store"].audits == []


@pytest.mark.parametrize("notify_on", [["error"], ["failure"], ["FAILED "], "failed",
                                       ["succeeded", "error"]])
def test_aliases_error_failure_accepted(env, notify_on):
    assert rfa.wants_alert(_run(inputs_json={"notify_on": notify_on}))
    # the Temporal-merged shape: the run inputs nested under ``_inputs``
    assert rfa.wants_alert(_run(inputs_json={"_inputs": {"notify_on": notify_on}}))
    env["store"].run = _run(inputs_json={"notify_on": notify_on})
    rfa.run_end_hook(RUN)
    assert len(env["sends"]) == 1


@pytest.mark.parametrize("status,label", [("partially_failed", "lỗi một phần"),
                                          ("cancelled", "bị huỷ")])
def test_every_failed_status_alerts(env, status, label):
    env["store"].run = _run(status=status)
    rfa.run_end_hook(RUN)
    assert len(env["sends"]) == 1 and f"({label})" in env["sends"][0]["text"]


@pytest.mark.parametrize("status", ["succeeded", "degraded", "running", "awaiting_approval"])
def test_non_failed_status_no_alert(env, status):
    env["store"].run = _run(status=status)
    rfa.run_end_hook(RUN)
    assert env["sends"] == [] and env["store"].audits == []


def test_channel_disabled_skips_with_audit(env):
    env["enabled"] = False
    rfa.run_end_hook(RUN)
    assert env["sends"] == []
    assert _outcomes(env) == ["disabled"]
    assert env["ledger"] == {(RUN, rfa.STEP_ID): "skipped"}
    assert "disabled" in env["metrics"]


def test_owner_without_email_logs_and_returns(env, caplog):
    env["owner"] = None
    rfa.run_end_hook(RUN)  # never raises
    assert env["sends"] == []
    assert _outcomes(env) == ["no_recipient"]
    assert env["ledger"] == {(RUN, rfa.STEP_ID): "failed"}
    assert "no_recipient" in env["metrics"]
    assert any("no_recipient" in r.getMessage() for r in caplog.records)


def test_directory_unavailable_logs_and_returns(env, caplog):
    from services.runtime.activities.notify_send import NotifyDirectoryUnavailable

    env["owner"] = NotifyDirectoryUnavailable(
        "NOTIFY_DIRECTORY_UNAVAILABLE: cannot look up the address of 'nguyenvana'",
        permanent=True)
    rfa.run_end_hook(RUN)
    assert env["sends"] == []
    assert _outcomes(env) == ["directory_unavailable"]
    assert all("nguyenvana" not in r.getMessage() for r in caplog.records)


def test_hook_never_raises_on_store_fault(env, caplog):
    class _Broken(_Store):
        def get_run(self, run_id):
            raise RuntimeError("db down: user owner@corp.test")

    env["store"] = _Broken(None)
    rfa.run_end_hook(RUN)  # never raises
    assert env["sends"] == []
    assert "error" in env["metrics"]
    assert all(OWNER_EMAIL not in r.getMessage() for r in caplog.records)
    assert all(r.exc_info is None for r in caplog.records)  # no traceback text with PII


def test_message_has_no_pii_and_truncates_reason():
    at = datetime(2026, 11, 19, 12, 0, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh"))
    text = rfa.message(workflow_name="Quy trình X", started_local=at, status="failed",
                       error="WorkerFailed: lookup of nguyen.van.a@corp.test for 0912345678 "
                             "failed", link=LINK)
    assert "nguyen.van.a" not in text and "@corp.test" not in text and "0912345678" not in text
    assert "WorkerFailed" in text
    free = rfa.message(workflow_name="Quy trình X", started_local=at, status="failed",
                       error="Run timed out — gửi cho a.b@corp.test " + "x" * 600, link=LINK)
    assert "a.b@corp.test" not in free
    reason = free.split("(thất bại): ", 1)[1].split(". Anh chị xem chi tiết:", 1)[0]
    assert 0 < len(reason) <= rfa.MAX_REASON_CHARS == 300
    none = rfa.message(workflow_name="Quy trình X", started_local=at, status="failed",
                       error=None, link=LINK)
    assert "lúc 12:00 19/11" in none and none.endswith(LINK)


def _reason_of(error: str) -> str:
    at = datetime(2026, 11, 19, 12, 0, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh"))
    text = rfa.message(workflow_name="Quy trình X", started_local=at, status="failed",
                       error=error, link=LINK)
    return text.split("(thất bại): ", 1)[1].rsplit(". Anh chị xem chi tiết:", 1)[0]


_GH_TOKEN = "ghp_" + "A1b2C3d4E5" * 4  # token-shaped fixture, not a real credential
_JWT = ".".join(["eyJ" + "hbGciOiJIUzI1NiJ9", "eyJ" + "zdWIiOiJ1c2VyMSJ9",
                 "c2lnbmF0dXJlMTIzNDU2"])  # JWT-shaped, built so no scanner sees a literal
_KEY_ID = "AKIA" + "ABCDEFGH" + "12345678"


@pytest.mark.parametrize("error,reason,absent", [
    # a lowercase / dotted login after the type is prose, never a code
    ("PermissionError: nguyen.van.a", "PermissionError", ["nguyen.van.a", "nguyen"]),
    ("PermissionError: nguyen.van.a: denied", "PermissionError", ["nguyen"]),
    # token-shaped strings never reach the text — after a type or as free text
    (f"WorkerFailed: {_GH_TOKEN}", "WorkerFailed", [_GH_TOKEN, "ghp_"]),
    (f"AuthError: {_JWT}", "AuthError", [_JWT, "eyJ"]),
    (f"login rejected for bearer-less {_JWT}", None, [_JWT, "eyJ"]),
    (f"{_KEY_ID}: denied", None, [_KEY_ID]),
    # the type + UPPER_SNAKE codes are kept; the free text after them never is
    ("PortalSessionError: portal_unknown:hr_portal không có phiên đăng nhập",
     "PortalSessionError", ["portal_unknown", "hr_portal", "không có"]),
    ("ValueError: NOTIFY_DIRECTORY_UNAVAILABLE: cannot look up 'nguyenvana'",
     "ValueError: NOTIFY_DIRECTORY_UNAVAILABLE", ["nguyenvana", "cannot"]),
    ("NOT_RUNNABLE: workflow has no executable worker steps", "NOT_RUNNABLE", ["workflow"]),
    ("WorkerFailed: Nguyen: x", "WorkerFailed", ["Nguyen"]),  # type-shape: FIRST only
    # a URL never leaves a dangling fragment
    ("WorkerFailed: https://10.0.0.1/x", "WorkerFailed", ["https", "10.0.0.1", "//"]),
    ("fetch https://10.0.0.1/x failed", None, ["https", "10.0.0.1"]),
])
def test_reason_keeps_only_codes_and_masks_every_branch(error, reason, absent):
    """RED when the code branch accepts any identifier (``nguyen.van.a``, ``ghp_…``) or
    skips the masking (review Task 13 I-1)."""
    got = _reason_of(error)
    if reason is not None:
        assert got == reason
    for leak in absent:
        assert leak not in got
    assert got and len(got) <= rfa.MAX_REASON_CHARS


def test_started_time_uses_run_clock_zone_else_started_at(env, monkeypatch):
    from services.api import config as api_config
    from services.runtime import run_param_check

    rfa.run_end_hook(RUN)
    assert "lúc 12:00 19/11" in env["sends"][0]["text"]
    # no frozen clock: started_at (05:00 UTC) in the schedule's zone
    zones: list[str] = []
    monkeypatch.setattr(run_param_check, "schedule_zone",
                        lambda store, wf, tenant: zones.append(wf) or "Asia/Tokyo")
    env["ledger"].clear()
    env["sends"].clear()
    env["store"].run = _run(inputs_json={"notify_on": ["failed"]})
    rfa.run_end_hook(RUN)
    assert zones == [WF] and "lúc 14:00 19/11" in env["sends"][0]["text"]
    # the schedule zone cannot be read ⇒ the tenant's zone (canonical helper)

    def broken(store, wf, tenant):
        raise run_param_check.ScheduleZoneError("bad zone")

    monkeypatch.setattr(run_param_check, "schedule_zone", broken)
    monkeypatch.setattr(api_config, "tenant_timezone", lambda tenant_id=None: "Asia/Ho_Chi_Minh")
    env["ledger"].clear()
    env["sends"].clear()
    rfa.run_end_hook(RUN)
    assert "lúc 12:00 19/11" in env["sends"][0]["text"]


@pytest.mark.parametrize("status,alert", [
    ("failed", True), ("partially_failed", True), ("cancelled", True),
    ("succeeded", False), ("degraded", False), ("running", False)])
def test_worker_hook_registered_for_failed_statuses(monkeypatch, status, alert):
    """RED when the alert hook is unwired from ``worker._with_run_summary`` — or when it
    displaces the summary / chat-result hooks it runs beside (review Task 13 m-2)."""
    from services.runtime import worker
    from services.runtime.ai import kb_run_message
    from services.runtime.run_summary import SUMMARY_STATUSES

    calls: list[str] = []
    summary: list[str] = []
    chat: list[str] = []

    async def base(run_id, status, outputs=None, error=None):
        return {"run_id": run_id, "status": status}

    async def go():
        out = await worker._with_run_summary(base)("run_h", status)
        await asyncio.gather(*list(worker._SUMMARY_FUTURES))
        return out

    monkeypatch.setattr(worker, "_finalize_run_summary", summary.append)
    monkeypatch.setattr(kb_run_message, "run_end_hook", chat.append)
    monkeypatch.setattr(rfa, "run_end_hook", calls.append)
    assert asyncio.run(go()) == {"run_id": "run_h", "status": status}
    assert calls == (["run_h"] if alert else [])
    assert summary == (["run_h"] if status in SUMMARY_STATUSES else [])
    assert chat == (["run_h"] if status in kb_run_message.RESULT_STATUSES else [])
    assert summary or chat or not alert  # every failed status still runs another hook
    assert rfa.FAILED_STATUSES == ("failed", "partially_failed", "cancelled")
    assert rfa.NOTIFY_TOKENS == frozenset({"failed", "error", "failure"})
    assert rfa.STEP_ID == "_run_failed_alert"


# ── the stale-run reaper's caller alerts each reaped run (spec G-8, review I-2) ──────

class _Pool:
    def __init__(self, fail: bool = False) -> None:
        self.submits: list[tuple[Any, str]] = []
        self.fail = fail

    def submit(self, fn, run_id):
        if self.fail:
            raise RuntimeError("cannot schedule new futures after shutdown")
        self.submits.append((fn, run_id))


def _reconcile_once(monkeypatch, reap) -> None:
    """One sweep of ``_app_bootstrap.signal_reconciler_loop`` (the reaper's caller) with a
    fake app store; the second sleep ends the loop."""
    import sys
    import types

    import services.api as api_pkg
    from services.api import _app_bootstrap as boot

    sleeps: list[float] = []

    async def sleep(seconds):
        sleeps.append(seconds)
        if len(sleeps) > 1:
            raise asyncio.CancelledError

    app = types.SimpleNamespace(_store=types.SimpleNamespace(reap_stale_runs=reap))
    monkeypatch.setitem(sys.modules, "services.api.app", app)
    monkeypatch.setattr(api_pkg, "app", app, raising=False)
    monkeypatch.setattr(boot, "asyncio", types.SimpleNamespace(
        sleep=sleep, CancelledError=asyncio.CancelledError))
    monkeypatch.setattr(boot, "get_signal_reconciler_interval_seconds", lambda: 0)
    monkeypatch.setattr(boot, "get_require_temporal", lambda: False)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(boot.signal_reconciler_loop())


def test_reaper_caller_schedules_the_hook_for_each_reaped_run(monkeypatch):
    """RED when ``signal_reconciler_loop`` drops the reaped ids (no alert for a run the
    reaper fails — it never passes the worker's ``set_run_status`` activity)."""
    pool = _Pool()
    monkeypatch.setattr(rfa, "_reaped_executor", lambda: pool)
    _reconcile_once(monkeypatch, lambda *, stale_seconds: ["run-a", "run-b"])
    assert pool.submits == [(rfa.run_end_hook, "run-a"), (rfa.run_end_hook, "run-b")]


def test_reaper_caller_survives_a_reap_error_and_schedules_nothing(monkeypatch):
    pool = _Pool()
    monkeypatch.setattr(rfa, "_reaped_executor", lambda: pool)

    def reap(*, stale_seconds):
        raise RuntimeError("db down")

    _reconcile_once(monkeypatch, reap)  # the loop reached its next sleep
    assert pool.submits == []


def test_alert_reaped_never_raises(monkeypatch, caplog):
    """A hook that raises stays on its thread; a pool that cannot schedule is logged."""
    assert rfa.alert_reaped(None) == 0 and rfa.alert_reaped([]) == 0
    monkeypatch.setattr(rfa, "_reaped_executor", lambda: _Pool(fail=True))
    assert rfa.alert_reaped(["run-a", "run-b"]) == 0
    assert any("not scheduled" in r.getMessage() for r in caplog.records)

    from concurrent.futures import ThreadPoolExecutor

    ran: list[str] = []

    def boom(run_id):
        ran.append(run_id)
        raise RuntimeError("send blew up")

    real = ThreadPoolExecutor(max_workers=1)
    monkeypatch.setattr(rfa, "_reaped_executor", lambda: real)
    monkeypatch.setattr(rfa, "run_end_hook", boom)
    assert rfa.alert_reaped(["run-a", "run-b"]) == 2
    real.shutdown(wait=True)
    assert ran == ["run-a", "run-b"]


def test_alert_reaped_runs_the_real_hook_off_thread(env, monkeypatch):
    """End to end offline: a reaped scheduled run (store fake) gets its one alert."""
    from concurrent.futures import ThreadPoolExecutor

    real = ThreadPoolExecutor(max_workers=1)
    monkeypatch.setattr(rfa, "_reaped_executor", lambda: real)
    env["store"].run = _run(error="Run timed out — orphaned (no terminal result after 4h)")
    assert rfa.alert_reaped([RUN]) == 1
    real.shutdown(wait=True)
    assert len(env["sends"]) == 1 and "Run timed out — orphaned" in env["sends"][0]["text"]

# ── PG (real pg_store): the ledger + audit SQL of the alert on a migrated DB ─────────

@pytest.fixture
def pg(request):
    """The repo's ``pg_store`` (conftest, PG-only harness). Only an offline
    ``--noconftest`` run lacks the fixture; there these tests are not collected as red."""
    try:
        return request.getfixturevalue("pg_store")
    except pytest.FixtureLookupError:
        pytest.skip("pg_store needs the PG harness (scripts/test-eks.sh)")


def test_pg_alert_claims_notify_sends_once_with_the_run_tenant(pg, monkeypatch):
    from services.notifications import service
    from services.runtime.activities import notify_send as ns

    sends: list[list[str]] = []
    monkeypatch.setattr(service, "channel_enabled", lambda tenant_id=None: True)
    monkeypatch.setattr(service, "send_text", lambda recipients, text, **kw: sends.append(
        list(recipients)) or service.NotificationResult(sent=True, outcome="sent",
                                                        message_id="m-1"))
    monkeypatch.setattr(ns, "_keycloak_email", lambda username: OWNER_EMAIL)
    now = pg._now()
    with pg._conn() as c:
        pg._exec(c, "INSERT INTO workflows (id, name, domain, status, tenant_id, owner_sub, "
                    "created_by, definition_json, created_at, updated_at) VALUES "
                    "(?,?,?,?,?,?,?,?,?,?) ON CONFLICT (id) DO NOTHING",
                 (WF, "Quy trình mẫu", "hr", "published", TENANT, "hr.owner", "hr.owner",
                  pg._json({"steps": []}), now, now))
        pg._exec(c, "INSERT INTO runs (run_id, tenant_id, workflow_id, status, initiator, "
                    "inputs_json, error, started_at) VALUES (?,?,?,?,?,?,?,?)",
                 (RUN, TENANT, WF, "failed", "scheduler",
                  pg._json({"notify_on": ["failed"], "_param_clock": CLOCK}),
                  "ValueError: NOTIFY_NO_RECIPIENT: x", now))
    assert rfa.alert(RUN, store=pg) == "sent"
    assert rfa.alert(RUN, store=pg) == "duplicate"
    assert sends == [[OWNER_EMAIL]]
    with pg._conn() as c:
        row = dict(pg._fetchone(c, "SELECT status, tenant_id, recipients_count FROM "
                                   "notify_sends WHERE run_id=? AND step_id=?",
                                (RUN, rfa.STEP_ID)))
        audits = [dict(r) for r in pg._fetchall(
            c, "SELECT payload_json FROM audit_events WHERE run_id=? AND event_type=? "
               "ORDER BY id", (RUN, rfa.AUDIT_EVENT))]
    assert row == {"status": "sent", "tenant_id": TENANT, "recipients_count": 1}
    outcomes = [(a["payload_json"] if isinstance(a["payload_json"], dict)
                 else json.loads(a["payload_json"]))["outcome"] for a in audits]
    assert outcomes == ["sent", "duplicate"]
