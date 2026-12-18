"""platform-overview-dashboard T-1 — the platform summary of ``runtime.insights_platform`` on PostgreSQL.

PG-only (run via ``scripts/test-eks.sh services/tests/test_insights_platform_pg.py``). Every row is
written straight into ``workers`` / ``workflows`` / ``runs`` / ``approvals`` with explicit times so
the statements of ``insights_platform_sql`` run for real. Two tenants (``fptshop``, ``long_chau``),
three packs (``ams`` and ``legal`` configured, ``hr`` with no run at all) and a process with NO
department (blank domain, no pinned definition). ``NOW`` = 2026-12-17 12:00 in Asia/Ho_Chi_Minh
(a Thursday); window 7 = 11/12…17/12, previous = 04/12…10/12.

The data (current period; ``fa`` full-auto, ``hu`` human, ``fl`` failed, ``rn`` running)::

    fptshop  wf_ams1 (ams, wk_a)   R1 fa 200s · R2 hu 1800s (wait 1740 — clipped to the run) · R3 fl 60s
             wf_ams2 (ams, wk_b)   R4 fa(degraded) 1200s · R5 rn(awaiting_approval) · R6 fl(partially) 300s
                                   · R18 fa 90s run by wk_d (disabled)
             wf_legal (legal, wk_b) R8 fl(cancelled) 120s · R9/R10/R11 rn (pending/running/awaiting_login)
                                   · R12 hu 3000s (two approvals: 600 + 900)
             wf_none ('' no dept)  R13 fa 360s (run.worker_id = wk_a)     wf_draft (draft, ams) R14 fa 60s
    long_chau wf_ams_lc (ams, wk_c) R15 fa · R16 fl · R17 hu 3600s (wait 2400)
             wf_err (ams)          20 runs, 2 failed  = 10 %  → "high_error"
             wf_few (legal)        19 runs, all failed         → below the 20-run floor, not flagged
    Schedules (``workflow_schedules``): wf_ams1 and wf_err have one that is enabled + active
    ("tự động"); wf_ams2's is disabled and wf_legal's is paused; every other process has none.

Red when reverted:
  * a run status without a class folded into a group / no raise      → test_outcome_*, test_an_unknown_*
  * "đang chạy" taken from active workers only by runs.worker_id     → test_kpis_fptshop
  * wait not cut to the run / machine not total − wait               → test_kpis_fptshop, test_timing_*
  * the department decided anywhere but ``domains_of``               → test_departments_*
  * a department with 0 runs dropped, or a guessed department        → test_departments_*
  * the tenant filter not applied to one of the reads                → test_tenant_filter_*
  * months cut in UTC, not Vietnam time                              → test_growth_*
  * ``today`` not by the hour / a custom range not replacing window  → test_today_*, test_custom_range
  * a threshold hardcoded / TOP_N ignored                            → test_attention_*, test_top_*
  * bucket granularity wrong / a week not Monday / a month cut in UTC → test_granularity_*, test_bucket_*
  * SQL outcome classes drifting from ``outcome_of``                 → test_sql_outcome_classes_*
  * a statement that returns one row per run (R-12)                  → test_no_statement_returns_a_row_per_run
  * the statement timeout not set / not local / not a typed error    → test_the_statements_share_*, test_a_slow_*
  * "tự động" not read from an enabled + active schedule             → test_top_workflows_split_*
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from services.runtime import insights_platform as ip
from services.runtime import insights_platform_parts as pt
from services.runtime import insights_platform_sql as q
from services.runtime import insights_tickets as it
from services.runtime import insights_tickets_read as rd
from services.runtime.domain_packs.schema import parse
from services.runtime.insights_tickets_period import Period, periods_for
from services.runtime.migrations import _status_vocab as sv

FPT, LC = "fptshop", "long_chau"
VN = timezone(timedelta(hours=7))
UTC = timezone.utc
NOW = datetime(2026, 12, 17, 12, 0, tzinfo=VN)
DAYS = [f"2026-12-{d}" for d in range(11, 18)]

_INTAKE = {"workflow": "wf_x", "ticket_step": "s", "title_field": "t"}
PACKS = [parse({"slug": "ams", "name": "AMS", "department": {"slug": "ams", "name": "AMS"},
                "insights": {"intake": _INTAKE}}),
         parse({"slug": "legal", "name": "Legal", "insights": {"intake": _INTAKE}}),
         parse({"slug": "hr", "name": "HR"})]


def vn(day: int, hour: int = 0, minute: int = 0, second: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, second, tzinfo=VN)


def seed(store) -> None:
    with store._conn() as c:
        def x(sql: str, params: tuple) -> None:
            store._exec(c, sql, params)

        def worker(wid: str, tenant: str, name: str, status: str, created: datetime) -> None:
            x("INSERT INTO workers (worker_id, tenant_id, display_name, status, created_at) "
              "VALUES (%s,%s,%s,%s,%s)", (wid, tenant, name, status, created))

        def workflow(wid: str, tenant: str, name: str, domain: str, status: str,
                     worker_id: str | None, published: datetime | None,
                     created: datetime | None = None) -> None:
            x("INSERT INTO workflows (id, tenant_id, name, domain, status, worker_id, "
              "published_at, created_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
              (wid, tenant, name, domain, status, worker_id, published,
               created or published or datetime(2026, 1, 5, tzinfo=UTC)))

        def run(rid: str, wf: str, tenant: str, status: str, start: datetime,
                total: int | None, worker_id: str | None = None,
                approvals: tuple[tuple[datetime, datetime | None, str], ...] = ()) -> None:
            x("INSERT INTO runs (run_id, tenant_id, workflow_id, worker_id, status, started_at, "
              "finished_at) VALUES (%s,%s,%s,%s,%s,%s,%s)",
              (rid, tenant, wf, worker_id, status, start,
               None if total is None else start + timedelta(seconds=total)))
            for i, (created, decided, state) in enumerate(approvals):
                x("INSERT INTO approvals (approval_id, run_id, step_id, status, payload_json, "
                  "decided_by, decided_at, created_at) VALUES (%s,%s,%s,%s,'{}'::jsonb,%s,%s,%s)",
                  (f"ap_{rid}_{i}", rid, f"s{i}", state, None if decided is None else "alice",
                   decided, created))

        def schedule(sid: str, wf: str, tenant: str, enabled: bool, status: str) -> None:
            x("INSERT INTO workflow_schedules (id, tenant_id, workflow_id, enabled, status) "
              "VALUES (%s,%s,%s,%s,%s)", (sid, tenant, wf, enabled, status))

        worker("wk_a", FPT, "An A", "active", datetime(2026, 3, 10, tzinfo=UTC))
        worker("wk_b", FPT, "An B", "active", datetime(2026, 3, 20, tzinfo=UTC))
        worker("wk_c", LC, "An C", "active", datetime(2026, 7, 5, tzinfo=UTC))
        worker("wk_d", FPT, "An D", "disabled", datetime(2026, 7, 6, tzinfo=UTC))
        # 2026-03-31 18:00 UTC is 01:00 on 1 April in Vietnam: the month is April
        workflow("wf_ams1", FPT, "AMS 1 Nhận ticket", "ams", "published", "wk_a",
                 datetime(2026, 3, 15, tzinfo=UTC))
        workflow("wf_ams2", FPT, "AMS 2 Kết luận", "ams", "published", "wk_b",
                 datetime(2026, 3, 31, 18, tzinfo=UTC))
        workflow("wf_ams_idle", FPT, "AMS Nhàn rỗi", "ams", "published", "wk_a",
                 datetime(2026, 12, 2, tzinfo=UTC))
        workflow("wf_legal", FPT, "Legal Rà soát", "legal", "published", "wk_b",
                 datetime(2026, 5, 5, tzinfo=UTC))
        workflow("wf_none", FPT, "Quy trình lẻ", "", "published", None, None,
                 datetime(2026, 2, 1, tzinfo=UTC))
        workflow("wf_draft", FPT, "AMS Nháp", "ams", "draft", "wk_a", None)
        workflow("wf_ams_lc", LC, "AMS LC", "ams", "published", "wk_c",
                 datetime(2026, 7, 10, tzinfo=UTC))
        workflow("wf_err", LC, "AMS Hay lỗi", "ams", "published", "wk_c",
                 datetime(2026, 7, 11, tzinfo=UTC))
        workflow("wf_few", LC, "Legal Ít lượt", "legal", "published", "wk_c",
                 datetime(2026, 12, 1, tzinfo=UTC))
        # schedules: only a row that is ``enabled`` AND ``active`` makes a process "tự động"
        schedule("sc_a1", "wf_ams1", FPT, True, "active")
        schedule("sc_a1b", "wf_ams1", FPT, False, "paused")        # a second row: no double count
        schedule("sc_a2", "wf_ams2", FPT, False, "active")         # switched off ⇒ manual
        schedule("sc_lg", "wf_legal", FPT, True, "paused")         # paused ⇒ manual
        schedule("sc_e1", "wf_err", LC, True, "active")
        schedule("sc_e2", "wf_err", LC, True, "active")            # two live rows: runs once
        # ── fptshop, current period ──
        run("R1", "wf_ams1", FPT, "succeeded", vn(16, 9), 200)
        run("R2", "wf_ams1", FPT, "succeeded", vn(16, 10), 1800,
            approvals=((vn(16, 10, 1), vn(16, 10, 40), "approved"),))   # decided after the run ended
        run("R3", "wf_ams1", FPT, "failed", vn(16, 11), 60)
        run("R4", "wf_ams2", FPT, "degraded", vn(15, 8), 1200)
        run("R5", "wf_ams2", FPT, "awaiting_approval", vn(17, 8), None,
            approvals=((vn(17, 8, 5), None, "pending"),))
        run("R6", "wf_ams2", FPT, "partially_failed", vn(14, 8), 300)
        run("R18", "wf_ams2", FPT, "succeeded", vn(16, 15), 90, worker_id="wk_d")
        run("R8", "wf_legal", FPT, "cancelled", vn(13, 9), 120)
        run("R9", "wf_legal", FPT, "pending", vn(17, 11), None)
        run("R10", "wf_legal", FPT, "running", vn(17, 11, 30), None)
        run("R11", "wf_legal", FPT, "awaiting_login", vn(17, 11, 45), None)
        run("R12", "wf_legal", FPT, "succeeded", vn(12, 9), 3000, approvals=(
            (vn(12, 9, 5), vn(12, 9, 15), "approved"), (vn(12, 9, 20), vn(12, 9, 35), "approved")))
        run("R13", "wf_none", FPT, "succeeded", vn(12, 14), 360, worker_id="wk_a")
        run("R14", "wf_draft", FPT, "succeeded", vn(11, 0), 60, worker_id="wk_a")
        # ── fptshop, previous period, and the runs outside both (never counted) ──
        run("P1", "wf_ams1", FPT, "succeeded", vn(8, 9), 300)
        run("P2", "wf_ams1", FPT, "failed", vn(8, 10), 60)
        run("P3", "wf_legal", FPT, "succeeded", vn(9, 9), 1200,
            approvals=((vn(9, 9, 5), vn(9, 9, 15), "approved"),))
        run("P4", "wf_ams_idle", FPT, "succeeded", vn(7, 9), 100)
        run("OLD", "wf_ams1", FPT, "succeeded", datetime(2026, 11, 25, 9, tzinfo=VN), 100)
        run("FUTURE", "wf_ams1", FPT, "succeeded", vn(17, 13), 60)     # after NOW
        # ── long_chau ──
        run("R15", "wf_ams_lc", LC, "succeeded", vn(16, 9), 100)
        run("R16", "wf_ams_lc", LC, "failed", vn(16, 10), 100)
        run("R17", "wf_ams_lc", LC, "succeeded", vn(17, 7), 3600,
            approvals=((vn(17, 7, 10), vn(17, 7, 50), "approved"),))
        for i in range(20):
            run(f"E{i}", "wf_err", LC, "failed" if i < 2 else "succeeded", vn(15, 13, i), 60)
        for i in range(19):
            run(f"F{i}", "wf_few", LC, "failed", vn(14, 13, i), 30)
        run("P5", "wf_ams_lc", LC, "succeeded", vn(5, 9), 200)


@pytest.fixture
def seeded(pg_store, monkeypatch):
    monkeypatch.setattr(it, "_packs", lambda: PACKS)
    seed(pg_store)
    return pg_store


def get(store, tenant=None, window="7", date_from=None, date_to=None, now=NOW) -> dict:
    return ip.summary(store, tenant, window, date_from, date_to, now)


def _count(store, sql: str) -> int:
    return int(rd.fetch(store, sql, {})[0]["n"])


OTHER_TENANT = "tenant_id NOT IN ('fptshop', 'long_chau')"


# ── R-4: one classification ──────────────────────────────────────────────────

@pytest.mark.parametrize("status,approvals,outcome", [
    ("failed", 0, "failed"), ("partially_failed", 2, "failed"), ("cancelled", 0, "failed"),
    ("pending", 0, "running"), ("running", 1, "running"), ("awaiting_approval", 1, "running"),
    ("awaiting_login", 0, "running"),
    ("succeeded", 0, "full_auto"), ("degraded", 0, "full_auto"),
    ("succeeded", 1, "human"), ("degraded", 3, "human")])
def test_outcome_of_every_class(status, approvals, outcome):
    assert ip.outcome_of(status, approvals) == outcome


def test_outcome_classes_cover_the_status_vocabulary_exactly_once():
    classes = [ip.FAILED_STATUSES, ip.WAITING_STATUSES, ip.DONE_STATUSES]
    assert sorted(s for c in classes for s in c) == sorted(sv.values("runs", "status"))


def test_an_unknown_status_raises():
    with pytest.raises(it.InsightsSourceError) as err:
        ip.outcome_of("weird", 0)
    assert err.value.block == "runs" and "weird" in str(err.value)


def test_an_unknown_status_stored_in_a_run_fails_the_summary_loudly(seeded):
    with seeded._conn() as c:      # the CHECK is what keeps it out in production; lift it here
        seeded._exec(c, f"ALTER TABLE runs DROP CONSTRAINT {sv.constraint_name('runs', 'status')}",
                     ())
        seeded._exec(c, "INSERT INTO runs (run_id, tenant_id, workflow_id, status, started_at) "
                        "VALUES ('RX', 'fptshop', 'wf_ams1', 'weird', %s)", (vn(16, 12),))
    with pytest.raises(it.InsightsSourceError) as err:
        get(seeded)
    assert err.value.block == "runs"


# ── R-3: the head numbers ────────────────────────────────────────────────────

def test_kpis_fptshop(seeded):
    body = get(seeded, FPT)
    assert body["tenant"] == FPT and body["window"] == "7" and body["hourly"] is False
    assert body["period"] == {"from": "2026-12-11", "to": "2026-12-17"}
    assert body["previous"] == {"from": "2026-12-04", "to": "2026-12-10"}
    assert body["buckets"] == DAYS and body["as_of"] == NOW.isoformat()
    k = body["kpis"]
    # wk_d is disabled ⇒ its run does not make it "running"; wk_a through run.worker_id AND
    # through the process owner; wk_b through the process owner
    assert k["workers_active"] == {"current": 2, "previous": 2, "total": 2}
    assert k["workflows"] == {"published": 5, "ran": 4, "previous_ran": 3}   # the draft is no "ran"
    assert k["runs"] == {"current": 14, "previous": 4, "series": [1, 2, 1, 1, 1, 4, 4]}
    assert body["outcomes"] == {"full_auto": 5, "human": 2, "failed": 3, "running": 4}
    assert k["full_auto_rate"] == {"current": 0.3571, "previous": 0.5,
                                   "series": [1.0, 0.5, 0.0, 0.0, 1.0, 0.5, 0.0]}
    assert k["error_rate"] == {"current": 0.2143, "previous": 0.25,
                               "series": [0.0, 0.0, 1.0, 1.0, 0.0, 0.25, 0.0]}
    # finished totals 60 60 90 120 200 300 360 1200 1800 3000; machine = total − wait
    assert k["duration_p50_s"] == {"current": 250.0, "previous": 200.0, "machine": 160.0,
                                   "wait": 0.0,
                                   "series": [60.0, 1680.0, 120.0, 300.0, 1200.0, 145.0, None]}


def test_kpis_long_chau_and_all_tenants_are_the_sum(seeded):
    lc, fpt, every = get(seeded, LC), get(seeded, FPT), get(seeded)
    k = lc["kpis"]
    assert k["workers_active"] == {"current": 1, "previous": 1, "total": 1}
    assert k["workflows"] == {"published": 3, "ran": 3, "previous_ran": 1}
    assert k["runs"] == {"current": 42, "previous": 1, "series": [0, 0, 0, 19, 20, 2, 1]}
    assert lc["outcomes"] == {"full_auto": 19, "human": 1, "failed": 22, "running": 0}
    assert k["full_auto_rate"] == {"current": 0.4524, "previous": 1.0,
                                   "series": [None, None, None, 0.0, 0.9, 0.5, 0.0]}
    assert k["error_rate"]["current"] == 0.5238 and k["error_rate"]["previous"] == 0.0
    assert k["duration_p50_s"]["current"] == 60.0 and k["duration_p50_s"]["wait"] == 0.0
    ek = every["kpis"]
    assert ek["runs"] == {"current": 56, "previous": 5, "series": [1, 2, 1, 20, 21, 6, 5]}
    assert every["outcomes"] == {"full_auto": 24, "human": 3, "failed": 25, "running": 4}
    assert every["tenant"] is None
    assert ek["workers_active"]["current"] == 3
    assert ek["workers_active"]["total"] == 3 + _count(
        seeded, f"SELECT COUNT(*) AS n FROM workers WHERE status = 'active' AND {OTHER_TENANT}")
    assert ek["workflows"]["published"] == 8 + _count(
        seeded, f"SELECT COUNT(*) AS n FROM workflows WHERE status = 'published' AND "
                f"({OTHER_TENANT} OR tenant_id IS NULL)")
    assert ek["workflows"]["ran"] == 7 and ek["workflows"]["previous_ran"] == 4
    assert fpt["outcomes"]["failed"] + lc["outcomes"]["failed"] == every["outcomes"]["failed"]
    assert {t["id"] for t in every["tenants"]} >= {FPT, LC}
    assert all(t["name"] for t in every["tenants"])


def test_tenant_filter_unknown_slug_is_a_422_naming_tenant(seeded):
    with pytest.raises(it.InsightsQueryError) as err:
        get(seeded, "no_such_tenant")
    assert err.value.field == "tenant"
    assert get(seeded, "")["tenant"] is None        # blank = every tenant


def test_the_outcome_series_by_bucket(seeded):
    body = get(seeded, FPT)
    by = {b["bucket"]: b for b in body["runs_by_bucket"]}
    assert [b["bucket"] for b in body["runs_by_bucket"]] == DAYS
    assert by["2026-12-12"] == {"bucket": "2026-12-12", "full_auto": 1, "human": 1, "failed": 0,
                                "running": 0}
    assert by["2026-12-16"] == {"bucket": "2026-12-16", "full_auto": 2, "human": 1, "failed": 1,
                                "running": 0}
    assert by["2026-12-17"] == {"bucket": "2026-12-17", "full_auto": 0, "human": 0, "failed": 0,
                                "running": 4}
    # the run that starts at 00:00 in Vietnam (17:00 UTC the day before) is on the 11th
    assert by["2026-12-11"]["full_auto"] == 1


# ── R-5: time ────────────────────────────────────────────────────────────────

def test_timing_by_bucket_machine_wait_and_p90(seeded):
    by = {t["bucket"]: t for t in get(seeded, FPT)["timing_by_bucket"]}
    # 16/12: R1 200 (m200), R2 1800 (wait 1740 cut to the run ⇒ m60), R3 60, R18 90
    assert by["2026-12-16"] == {"bucket": "2026-12-16", "machine_p50_s": 75.0, "wait_p50_s": 0.0,
                                "total_p90_s": 1320.0}
    # 12/12: R12 3000 (two approvals 600 + 900 ⇒ wait 1500, machine 1500) and R13 360
    assert by["2026-12-12"]["wait_p50_s"] == 750.0
    assert by["2026-12-12"]["machine_p50_s"] == 930.0
    # 17/12: nothing has ended ⇒ no data, never 0
    assert by["2026-12-17"] == {"bucket": "2026-12-17", "machine_p50_s": None,
                                "wait_p50_s": None, "total_p90_s": None}


# ── R-6: per department ──────────────────────────────────────────────────────

def test_departments_fptshop_keep_an_idle_one_and_show_the_unassigned(seeded):
    depts = {d["id"]: d for d in get(seeded, FPT)["departments"]}
    assert list(depts) == ["ams", "hr", "legal", "unassigned"]       # packs by name, unassigned last
    ams = depts["ams"]
    assert (ams["name"], ams["has_dashboard"], ams["tenants"]) == ("AMS", True, [FPT])
    assert (ams["workers"], ams["workflows"], ams["runs"]) == (2, 3, 8)
    assert (ams["full_auto"], ams["human"], ams["failed"], ams["p50_s"]) == (4, 1, 2, 200.0)
    assert ams["series"] == [1, 0, 0, 1, 1, 4, 1]
    legal = depts["legal"]
    assert (legal["workers"], legal["workflows"], legal["runs"]) == (1, 1, 5)
    assert (legal["full_auto"], legal["human"], legal["failed"], legal["p50_s"]) == (0, 1, 1, 1560.0)
    assert legal["series"] == [0, 1, 1, 0, 0, 0, 3]
    hr = depts["hr"]
    assert (hr["has_dashboard"], hr["tenants"], hr["workers"], hr["workflows"], hr["runs"],
            hr["p50_s"]) == (False, [], 0, 0, 0, None)
    assert hr["series"] == [0] * 7
    none = depts["unassigned"]
    assert (none["name"], none["has_dashboard"], none["workflows"], none["workers"]) == (
        "Chưa gắn phòng", False, 1, 0)
    assert (none["runs"], none["full_auto"], none["p50_s"]) == (1, 1, 360.0)
    assert none["series"] == [0, 1, 0, 0, 0, 0, 0]


def test_departments_all_tenants_sum_to_the_runs(seeded):
    body = get(seeded)
    depts = {d["id"]: d for d in body["departments"]}
    assert [depts[d]["runs"] for d in ("ams", "hr", "legal", "unassigned")] == [31, 0, 24, 1]
    assert sum(d["runs"] for d in body["departments"]) == body["kpis"]["runs"]["current"]
    assert depts["ams"]["tenants"] == [FPT, LC] and depts["legal"]["tenants"] == [FPT, LC]
    assert depts["ams"]["series"] == [1, 0, 0, 1, 21, 6, 2]
    assert [sum(d["series"][i] for d in body["departments"]) for i in range(7)] == \
        body["kpis"]["runs"]["series"]
    lc = {d["id"]: d for d in get(seeded, LC)["departments"]}
    assert (lc["ams"]["workers"], lc["ams"]["workflows"], lc["ams"]["runs"]) == (1, 2, 23)
    assert lc["unassigned"]["runs"] == 0 and lc["unassigned"]["tenants"] == []


def test_domains_of_is_the_one_department_rule(seeded):
    rows = [{"wf": "wf_ams1", "run": "R1"}, {"wf": "wf_legal", "run": "R8"},
            {"wf": "wf_none", "run": "R13"}, {"wf": "wf_none", "run": None}]
    assert rd.domains_of(seeded, rows, "wf", "run") == {"wf_ams1": "ams", "wf_legal": "legal",
                                                        "wf_none": ""}
    assert [r["wf"] for r in rd.in_department(seeded, "ams", rows, "wf", "run")] == ["wf_ams1"]
    assert rd.domains_of(seeded, [], "wf", "run") == {}


# ── R-7: top processes, growth, peak hours ───────────────────────────────────

def test_top_workflows_ranked_with_their_outcomes_and_times(seeded):
    top = get(seeded)["top_workflows"]
    assert [t["id"] for t in top] == ["wf_err", "wf_few", "wf_legal", "wf_ams2", "wf_ams1",
                                      "wf_ams_lc", "wf_draft", "wf_none"]
    by = {t["id"]: t for t in top}
    assert by["wf_err"] == {"id": "wf_err", "name": "AMS Hay lỗi", "department": "ams",
                            "tenant": LC, "runs": 20, "full_auto": 18, "human": 0, "failed": 2,
                            "machine_p50_s": 60.0, "wait_p50_s": 0.0}
    assert by["wf_legal"] == {"id": "wf_legal", "name": "Legal Rà soát", "department": "legal",
                              "tenant": FPT, "runs": 5, "full_auto": 0, "human": 1, "failed": 1,
                              "machine_p50_s": 810.0, "wait_p50_s": 750.0}
    assert by["wf_ams1"]["machine_p50_s"] == 60.0 and by["wf_ams1"]["wait_p50_s"] == 0.0
    assert by["wf_ams2"]["machine_p50_s"] == 300.0
    assert by["wf_none"]["department"] == "unassigned"
    assert [t["id"] for t in get(seeded, FPT)["top_workflows"]] == [
        "wf_legal", "wf_ams2", "wf_ams1", "wf_draft", "wf_none"]


def test_top_n_is_a_named_constant_that_caps_the_list(seeded, monkeypatch):
    assert ip.TOP_N == 10
    monkeypatch.setattr(ip, "TOP_N", 3)
    assert [t["id"] for t in get(seeded)["top_workflows"]] == ["wf_err", "wf_few", "wf_legal"]


def test_top_workflows_split_by_a_schedule_that_is_on(seeded):
    body = get(seeded)
    top, auto, manual = (body["top_workflows"], body["top_workflows_auto"],
                         body["top_workflows_manual"])
    # wf_ams1 / wf_err: an enabled + active schedule. wf_ams2 (disabled), wf_legal (paused) and
    # the ones with no schedule are manual
    assert [t["id"] for t in auto] == ["wf_err", "wf_ams1"]
    assert [t["id"] for t in manual] == ["wf_few", "wf_legal", "wf_ams2", "wf_ams_lc", "wf_draft",
                                         "wf_none"]
    # every run on exactly one side (two live schedule rows do not double a run)
    assert sum(t["runs"] for t in auto) + sum(t["runs"] for t in manual) == sum(
        t["runs"] for t in top) == body["kpis"]["runs"]["current"] == 56
    assert [t["runs"] for t in auto] == [20, 3]
    by = {t["id"]: t for t in top}
    assert all(set(t) == set(by["wf_err"]) for t in auto + manual)
    assert all(t == by[t["id"]] for t in auto + manual)   # each process sits whole on its side
    fpt = get(seeded, FPT)
    assert [t["id"] for t in fpt["top_workflows_auto"]] == ["wf_ams1"]
    assert [t["id"] for t in fpt["top_workflows_manual"]] == ["wf_legal", "wf_ams2", "wf_draft",
                                                              "wf_none"]


def test_top_workflows_split_is_capped_by_top_n_on_each_side(seeded, monkeypatch):
    monkeypatch.setattr(ip, "TOP_N", 1)
    body = get(seeded)
    assert [t["id"] for t in body["top_workflows_auto"]] == ["wf_err"]
    assert [t["id"] for t in body["top_workflows_manual"]] == ["wf_few"]


def test_a_schedule_turned_off_moves_the_process_to_manual(seeded):
    with seeded._conn() as c:
        seeded._exec(c, "UPDATE workflow_schedules SET enabled = FALSE WHERE workflow_id = %s",
                     ("wf_err",))
        seeded._exec(c, "UPDATE workflow_schedules SET status = 'paused' "
                        "WHERE workflow_id = %s", ("wf_ams1",))
    body = get(seeded)
    assert body["top_workflows_auto"] == []
    assert sum(t["runs"] for t in body["top_workflows_manual"]) == 56


def test_growth_is_cumulative_by_month_in_vietnam_time(seeded):
    g = get(seeded, FPT)["growth"]
    assert [m["month"] for m in g] == [f"2026-{m:02d}" for m in range(1, 13)]
    assert [m["workers"] for m in g] == [0, 0, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2]   # wk_d disabled
    # wf_none by created_at (Feb), ams1 Mar, ams2 Apr (01:00 VN of the 1st), legal May, idle Dec
    assert [m["workflows"] for m in g] == [0, 1, 2, 3, 4, 4, 4, 4, 4, 4, 4, 5]
    lc = get(seeded, LC)["growth"]
    assert [m["workers"] for m in lc] == [0] * 6 + [1] * 6
    assert [m["workflows"] for m in lc] == [0] * 6 + [2] * 5 + [3]


def test_heatmap_is_weekday_by_hour_in_vietnam_time(seeded):
    grid = get(seeded, FPT)["heatmap"]
    assert len(grid) == 7 and all(len(row) == 24 for row in grid)
    assert sum(map(sum, grid)) == 14
    assert grid[3][11] == 3 and grid[3][8] == 1          # Thursday 17/12
    assert grid[2][9] == 1 and grid[2][15] == 1          # Wednesday 16/12
    assert grid[5][9] == 1 and grid[5][14] == 1          # Saturday 12/12
    assert grid[4][0] == 1                               # Friday 11/12 00:00 VN (not 17:00 UTC)
    assert sum(map(sum, get(seeded)["heatmap"])) == 56


# ── R-8: needs attention ─────────────────────────────────────────────────────

def test_attention_is_deterministic(seeded):
    assert ip.HIGH_ERROR_MIN_RUNS == 20 and ip.HIGH_ERROR_RATE == 0.10
    assert get(seeded, FPT)["attention"] == [
        {"kind": "idle_workflow", "id": "wf_ams_idle", "name": "AMS Nhàn rỗi", "value": 0},
        {"kind": "idle_department", "id": "hr", "name": "HR", "value": 0}]
    every = [a for a in get(seeded)["attention"]
             if a["kind"] != "idle_workflow" or a["id"].startswith("wf_")]
    assert every == [
        {"kind": "idle_workflow", "id": "wf_ams_idle", "name": "AMS Nhàn rỗi", "value": 0},
        {"kind": "idle_department", "id": "hr", "name": "HR", "value": 0},
        # 20 runs and exactly 10 % failed ⇒ flagged; wf_few has 19 runs ⇒ not, however bad
        {"kind": "high_error", "id": "wf_err", "name": "AMS Hay lỗi", "value": 0.1}]
    assert [a["kind"] for a in get(seeded, LC)["attention"]] == ["idle_department", "high_error"]


def test_attention_thresholds_are_the_module_constants(seeded, monkeypatch):
    monkeypatch.setattr(ip, "HIGH_ERROR_MIN_RUNS", 19)
    flagged = [a["id"] for a in get(seeded)["attention"] if a["kind"] == "high_error"]
    assert flagged == ["wf_few", "wf_err"]               # 100 % first, then 10 %
    monkeypatch.setattr(ip, "HIGH_ERROR_RATE", 0.11)
    assert [a["id"] for a in get(seeded)["attention"] if a["kind"] == "high_error"] == ["wf_few"]


# ── R-11 / periods ───────────────────────────────────────────────────────────

def test_today_is_by_the_hour_and_compares_with_yesterday(seeded):
    body = get(seeded, window="today")
    assert body["hourly"] is True and body["window"] == "today"
    assert body["period"] == {"from": "2026-12-17", "to": "2026-12-17"}
    assert body["previous"] == {"from": "2026-12-16", "to": "2026-12-16"}
    assert body["buckets"][0] == "2026-12-17T00:00" and body["buckets"][-1] == "2026-12-17T12:00"
    assert len(body["buckets"]) == 13
    by = {b["bucket"]: b for b in body["runs_by_bucket"]}
    assert by["2026-12-17T07:00"]["human"] == 1 and by["2026-12-17T08:00"]["running"] == 1
    assert by["2026-12-17T11:00"]["running"] == 3
    assert body["kpis"]["runs"]["current"] == 5 and body["kpis"]["runs"]["previous"] == 6
    assert len(body["kpis"]["runs"]["series"]) == 13 and len(body["heatmap"]) == 7


def test_custom_range_replaces_the_window(seeded):
    body = get(seeded, window=None, date_from="2026-12-15", date_to="2026-12-16")
    assert body["window"] is None and body["hourly"] is False
    assert body["period"] == {"from": "2026-12-15", "to": "2026-12-16"}
    assert body["previous"] == {"from": "2026-12-13", "to": "2026-12-14"}
    assert body["kpis"]["runs"] == {"current": 27, "previous": 21, "series": [21, 6]}
    with pytest.raises(it.InsightsQueryError) as err:
        get(seeded, window=None, date_from="2026-12-16", date_to="2026-12-15")
    assert err.value.field == "from"


def test_the_summary_writes_nothing(seeded):
    before = _count(seeded, "SELECT (SELECT COUNT(*) FROM runs) + (SELECT COUNT(*) FROM approvals)"
                            " + (SELECT COUNT(*) FROM workflows) + (SELECT COUNT(*) FROM workers)"
                            " AS n")
    get(seeded)
    get(seeded, FPT, window="today")
    assert before == _count(
        seeded, "SELECT (SELECT COUNT(*) FROM runs) + (SELECT COUNT(*) FROM approvals)"
                " + (SELECT COUNT(*) FROM workflows) + (SELECT COUNT(*) FROM workers) AS n")


def test_percentile_is_linear_and_none_without_data():
    assert pt.percentile([], 0.5) is None and pt.percentile([None], 0.9) is None
    assert pt.percentile([100.0, 300.0], 0.5) == 200.0
    assert pt.percentile([1.0, 2.0, 3.0, 4.0], 0.9) == 3.7
    assert pt.rate(1, 0) is None and pt.rate(1, 3) == 0.3333


# ── R-12 (#3398): aggregated in SQL, bucket granularity, timeout ─────────────

LAST = date(2026, 12, 17)


def _range(days: int) -> dict:
    return {"window": None, "date_from": (LAST - timedelta(days=days - 1)).isoformat(),
            "date_to": LAST.isoformat()}


def _nonzero(body: dict) -> dict[str, int]:
    return {b["bucket"]: sum(b[o] for o in pt.OUTCOMES) for b in body["runs_by_bucket"]
            if any(b[o] for o in pt.OUTCOMES)}


def _expected_keys(first: date, last: date, gran: str) -> list[str]:
    if gran == "day":
        return [(first + timedelta(days=i)).isoformat() for i in range((last - first).days + 1)]
    if gran == "week":
        monday = first - timedelta(days=first.weekday())
        return [(monday + timedelta(days=7 * i)).isoformat()
                for i in range((last - monday).days // 7 + 1)]
    months = (last.year - first.year) * 12 + last.month - first.month
    return [f"{(first.year * 12 + first.month - 1 + i) // 12:04d}-"
            f"{(first.year * 12 + first.month - 1 + i) % 12 + 1:02d}" for i in range(months + 1)]


@pytest.mark.parametrize("days,gran", [(30, "day"), (92, "day"), (93, "week"), (120, "week"),
                                       (400, "week"), (731, "week"), (732, "month"),
                                       (1000, "month")])
def test_granularity_follows_the_length_of_the_period(seeded, days, gran):
    body = get(seeded, **_range(days))
    assert body["granularity"] == gran and body["hourly"] is False
    assert body["buckets"] == _expected_keys(LAST - timedelta(days=days - 1), LAST, gran)
    assert [b["bucket"] for b in body["runs_by_bucket"]] == body["buckets"]
    assert [t["bucket"] for t in body["timing_by_bucket"]] == body["buckets"]
    assert len(body["kpis"]["runs"]["series"]) == len(body["buckets"])
    assert sum(body["kpis"]["runs"]["series"]) == body["kpis"]["runs"]["current"]
    assert all(len(d["series"]) == len(body["buckets"]) for d in body["departments"])
    if gran == "week":
        assert {date.fromisoformat(k).weekday() for k in body["buckets"]} == {0}


def test_granularity_of_the_named_windows():
    grans = {w: pt.granularity_of(periods_for(w, None, None, NOW)[0])
             for w in ("today", "7", "30", "90")}
    assert grans == {"today": "hour", "7": "day", "30": "day", "90": "day"}


@pytest.mark.parametrize("length,gran", [(1, "day"), (92, "day"), (93, "week"), (731, "week"),
                                         (732, "month"), (3000, "month")])
def test_granularity_thresholds_are_the_spec_ones(length, gran):
    first = date(2020, 1, 6)
    assert pt.granularity_of(Period(first, first + timedelta(days=length - 1), False)) == gran
    assert pt.granularity_of(Period(first, first, True)) == "hour"


def test_bucket_keys_name_a_week_by_its_monday_and_a_month_by_year_month():
    period = Period(date(2026, 12, 9), date(2026, 12, 17), False)       # Wednesday … Thursday
    assert pt.bucket_keys(period, "week", NOW) == ["2026-12-07", "2026-12-14"]
    assert pt.bucket_keys(Period(date(2025, 11, 20), date(2026, 2, 3), False), "month", NOW) == [
        "2025-11", "2025-12", "2026-01", "2026-02"]
    # a period that has not begun has no bucket; one still running ends with today's bucket
    assert pt.bucket_keys(Period(date(2027, 1, 1), date(2027, 6, 1), False), "week", NOW) == []
    assert pt.bucket_keys(Period(date(2026, 11, 1), date(2027, 6, 1), False), "month", NOW) == [
        "2026-11", "2026-12"]
    with pytest.raises(ValueError):
        pt.bucket_keys(period, "year", NOW)


def test_a_long_period_sums_its_runs_by_week_and_by_month(seeded):
    week = get(seeded, **_range(120))
    assert _nonzero(week) == {"2026-11-23": 1, "2026-11-30": 1, "2026-12-07": 8, "2026-12-14": 52}
    assert week["kpis"]["runs"]["current"] == 62 and week["kpis"]["runs"]["previous"] == 0
    assert _nonzero(get(seeded, **_range(400))) == _nonzero(week)
    month = get(seeded, **_range(1000))
    assert _nonzero(month) == {"2026-11": 1, "2026-12": 61}
    # the numbers keep their meaning at any granularity: totals, outcomes, departments
    assert month["outcomes"] == {"full_auto": 28, "human": 4, "failed": 26, "running": 4}
    assert week["outcomes"] == month["outcomes"]
    assert sum(d["runs"] for d in month["departments"]) == 62


def test_buckets_are_cut_in_vietnam_time_not_utc(seeded):
    with seeded._conn() as c:
        for rid, at in (("B1", vn(14, 0, 30)),        # Monday 00:30 VN = Sunday 17:30 UTC
                        ("B2", vn(13, 23, 30)),       # Sunday 23:30 VN
                        ("B3", vn(1, 0, 10))):        # 1 Dec 00:10 VN = 30 Nov 17:10 UTC
            seeded._exec(c, "INSERT INTO runs (run_id, tenant_id, workflow_id, status, started_at,"
                            " finished_at) VALUES (%s,'fptshop','wf_ams1','succeeded',%s,%s)",
                         (rid, at, at + timedelta(seconds=30)))
    week = _nonzero(get(seeded, **_range(120)))
    assert (week["2026-12-14"], week["2026-12-07"], week["2026-11-30"]) == (53, 9, 2)
    month = _nonzero(get(seeded, **_range(1000)))
    assert (month["2026-12"], month["2026-11"]) == (64, 1)
    day = _nonzero(get(seeded, **_range(30)))
    assert (day["2026-12-14"], day["2026-12-13"]) == (21, 2)


# ── the SQL classes are the Python classes ───────────────────────────────────

_CLASSES_SQL = f"""
SELECT status, approvals, {q.OUTCOME_SQL} AS cls
FROM (SELECT s.v AS status, n.v AS approvals
      FROM unnest(%(statuses)s::text[]) AS s(v) CROSS JOIN unnest(ARRAY[0, 1, 3]) AS n(v)) t
"""


def test_sql_outcome_classes_are_outcome_of_for_every_runs_status(seeded):
    statuses = list(sv.values("runs", "status"))
    rows = rd.fetch(seeded, _CLASSES_SQL, {**ip.outcome_params(), "statuses": statuses})
    assert len(rows) == 3 * len(statuses) and {r["status"] for r in rows} == set(statuses)
    for r in rows:
        assert r["cls"] == ip.outcome_of(r["status"], r["approvals"]), r
    # a status in none of the sets has no class in SQL, as it raises in Python
    odd = rd.fetch(seeded, _CLASSES_SQL, {**ip.outcome_params(), "statuses": ["weird"]})
    assert [r["cls"] for r in odd] == [None] * 3
    with pytest.raises(it.InsightsSourceError):
        ip.outcome_of("weird", 0)


def test_the_status_sets_the_sql_gets_are_the_ones_python_exports():
    p = ip.outcome_params()
    assert (set(p["st_failed"]), set(p["st_waiting"]), set(p["st_done"])) == (
        ip.FAILED_STATUSES, ip.WAITING_STATUSES, ip.DONE_STATUSES)
    assert {p["c_failed"], p["c_running"], p["c_human"], p["c_full_auto"]} == set(pt.OUTCOMES)


def test_the_unknown_status_error_names_the_status(seeded):
    with seeded._conn() as c:
        seeded._exec(c, f"ALTER TABLE runs DROP CONSTRAINT {sv.constraint_name('runs', 'status')}",
                     ())
        seeded._exec(c, "INSERT INTO runs (run_id, tenant_id, workflow_id, status, started_at) "
                        "VALUES ('RX', 'fptshop', 'wf_ams1', 'weird', %s)", (vn(16, 12),))
    with pytest.raises(it.InsightsSourceError, match="'weird'") as err:
        get(seeded)
    assert err.value.block == "runs"


def test_a_run_of_a_process_the_summary_does_not_know_fails_loudly(seeded, monkeypatch):
    real = rd.fetch      # (runs.workflow_id is a foreign key: lose the process on the way instead)

    def spy(target, sql, params):
        rows = real(target, sql, params)
        return [r for r in rows if r["id"] != "wf_legal"] if sql == q.WORKFLOWS_SQL else rows

    monkeypatch.setattr(rd, "fetch", spy)
    with pytest.raises(it.InsightsSourceError, match="not known") as err:
        get(seeded)
    assert err.value.block == "runs"


# ── R-12 a: nothing per run comes back ───────────────────────────────────────

def test_no_statement_returns_a_row_per_run(pg_store, monkeypatch):
    monkeypatch.setattr(it, "_packs", lambda: PACKS)
    with pg_store._conn() as c:
        pg_store._exec(c, "INSERT INTO workflows (id, tenant_id, name, domain, status, worker_id, "
                          "published_at, created_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                       ("wf_bulk", FPT, "Bulk", "ams", "published", None,
                        datetime(2026, 3, 15, tzinfo=UTC), datetime(2026, 3, 15, tzinfo=UTC)))
        pg_store._exec(c, "INSERT INTO runs (run_id, tenant_id, workflow_id, status, started_at, "
                          "finished_at) SELECT 'B' || g, %s, 'wf_bulk', 'succeeded', "
                          "%s::timestamptz + make_interval(secs => g), "
                          "%s::timestamptz + make_interval(secs => g + 60) "
                          "FROM generate_series(1, 500) AS g", (FPT, vn(16, 9), vn(16, 9)))
    real, sizes = rd.fetch, []

    def spy(target, sql, params):
        rows = real(target, sql, params)
        sizes.append(len(rows))
        return rows

    monkeypatch.setattr(rd, "fetch", spy)
    body = get(pg_store, FPT)
    assert body["kpis"]["runs"]["current"] == 500 and body["outcomes"]["full_auto"] == 500
    assert body["top_workflows"][0]["runs"] == 500 and body["heatmap"][2][9] == 500
    assert body["kpis"]["duration_p50_s"]["current"] == 60.0
    assert sizes and max(sizes) < 50, sizes


def test_the_aggregates_match_the_python_reference(seeded):
    """The SQL ``percentile_cont`` is the linear interpolation of ``pt.percentile``: the 7-day
    figures of the seeded data recomputed from the runs' own times."""
    rows = rd.fetch(
        seeded, "SELECT EXTRACT(EPOCH FROM (finished_at - started_at))::float8 AS s FROM runs "
                "WHERE tenant_id = 'fptshop' AND finished_at IS NOT NULL "
                "AND started_at >= %(a)s AND started_at < %(b)s",
        {"a": vn(11), "b": vn(17, 12, 0, 1)})      # FUTURE (17/12 13:00) is after NOW
    body = get(seeded, FPT)
    values = [r["s"] for r in rows]
    assert body["kpis"]["duration_p50_s"]["current"] == pt.percentile(values, 0.5)
    assert body["timing_by_bucket"][5]["total_p90_s"] == pt.percentile(
        [r["s"] for r in rd.fetch(
            seeded, "SELECT EXTRACT(EPOCH FROM (finished_at - started_at))::float8 AS s FROM runs "
                    "WHERE tenant_id = 'fptshop' AND finished_at IS NOT NULL "
                    "AND started_at >= %(a)s AND started_at < %(b)s",
            {"a": vn(16), "b": vn(17)})], 0.9)


# ── R-12 c: ONE transaction with the timeout set; past it, a typed error ─────

def test_the_statements_share_one_transaction_with_the_timeout_set(seeded, monkeypatch):
    real, seen = rd.fetch, {}

    def spy(target, sql, params):
        rows = real(target, sql, params)
        if sql in (q.TIMEOUT_SQL, q.SUMMARY_SQL):
            probe = real(target, "SELECT now() AS at, current_setting('statement_timeout') AS t",
                         {})[0]
            seen.setdefault(sql, []).append(probe)
        return rows

    monkeypatch.setattr(rd, "fetch", spy)
    get(seeded)
    assert ip.STATEMENT_TIMEOUT_MS == 20_000
    summary_at = seen[q.SUMMARY_SQL][0]
    assert summary_at["t"] == "20s"
    assert summary_at["at"] == seen[q.TIMEOUT_SQL][-1]["at"]      # the same transaction
    assert len(seen[q.TIMEOUT_SQL]) == 2 and seen[q.TIMEOUT_SQL][0]["at"] != summary_at["at"]
    # SET LOCAL: it does not outlive the transaction
    assert rd.fetch(seeded, "SELECT current_setting('statement_timeout') AS t", {})[0]["t"] != "20s"


def test_a_slow_statement_is_a_timeout_error_not_a_hang(seeded, monkeypatch):
    monkeypatch.setattr(ip, "STATEMENT_TIMEOUT_MS", 200)
    monkeypatch.setattr(q, "SUMMARY_SQL", "SELECT pg_sleep(10) AS slept, %(tz)s::text AS tz")
    started = datetime.now()
    with pytest.raises(ip.InsightsTimeoutError):
        get(seeded)
    assert datetime.now() - started < timedelta(seconds=5)
