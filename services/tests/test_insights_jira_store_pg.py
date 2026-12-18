"""insights-ticket-dashboard T-22 (#3387) — the stored Jira status (``insights_jira_store``) on
PostgreSQL.

PG-only (run via ``scripts/test-eks.sh services/tests/test_insights_jira_store_pg.py``). The table
is the real migrated one; the dashboard's ticket list (``insights_tickets.ticket_rows``) and the
Jira read (``insights_tickets_jira.read_statuses``) are doubled — their own tests run them for
real. Nothing in the frame is tied to one department or one Jira status.

Red when reverted:
  * the table or its tenant policy missing / not idempotent               → test_the_table_*
  * a saved status not loaded back, or a ticket with no row invented      → test_save_then_load_*
  * a failed read erasing the last good status or its read time           → test_a_failed_read_*
  * a good read not clearing the error of an earlier failed one           → test_a_failed_read_*
  * a batch over ``CHUNK`` losing rows                                    → test_batches_*
  * a ticket in a final status read again                                 → test_refresh_once_*
  * a ticket the pack names no final status for not read every pass       → test_without_final_*
  * the ticket list not the dashboard's (365 days, every tenant)          → test_refresh_once_*
  * one failing department stopping the others                            → test_a_failing_*
  * ``final_statuses`` missing from the pack / an unknown key accepted     → test_pack_*
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from services.runtime import insights_jira_store as jstore
from services.runtime import insights_tickets as it
from services.runtime import insights_tickets_jira as jira
from services.runtime.domain_packs.registry import load_pack_files
from services.runtime.domain_packs.schema import DomainPackError, parse
from services.runtime.insights_tickets_period import TZ

T = "fptshop"
NOW = datetime(2026, 12, 18, 3, 0, tzinfo=timezone.utc)
T1 = "2026-12-18T01:00:00+00:00"
T2 = "2026-12-18T02:00:00+00:00"
T3 = "2026-12-18T03:00:00+00:00"


def _dept(slug="ams", *, final=("Closed",), intake=True) -> it.Department:
    block: dict = {"intake": {"workflow": f"wf_{slug}", "ticket_step": "s_read",
                              "title_field": "summary"}} if intake else {
        "conclude": {"workflow": f"wf_{slug}_done"}}
    if final is not None:
        block["jira_status"] = {"final_statuses": list(final)}
    return it.Department(slug, slug.upper(), parse({
        "slug": slug, "name": slug, "insights": block}).insights)


class Doubles:
    """The dashboard's ticket list and the Jira read, as the production seams are called."""

    def __init__(self):
        self.tickets: dict[str, list[str]] = {}        # department id → ticket keys
        self.listed: list[tuple] = []                  # (department, tenants, period)
        self.reads: list[dict] = []
        self.answers: dict[str, str | None] = {}       # key → Jira status; absent = timeout
        self.explode: set[str] = set()                 # departments whose ticket list raises

    def ticket_rows(self, store, dept, scope, period, link):
        self.listed.append((dept.id, scope.tenants, period))
        if dept.id in self.explode:
            raise RuntimeError("source broken")
        keys = self.tickets.get(dept.id, [])
        return [{"tenant_id": T, "ticket_key": k, "at": f"2026-01-{len(keys) - n:02d}T00:00:00"}
                for n, k in enumerate(keys)]                     # listed newest first

    def read_statuses(self, store, *, intake_workflow, tickets, now):
        self.reads.append({"workflow": intake_workflow, "tickets": list(tickets)})
        return {t: (jira.JiraStatus(self.answers[t[1]], now.isoformat())
                    if t[1] in self.answers else jira.JiraStatus(None, now.isoformat(), "timeout"))
                for t in tickets}


@pytest.fixture
def doubles(monkeypatch):
    d = Doubles()
    monkeypatch.setattr(it, "ticket_rows", d.ticket_rows)
    monkeypatch.setattr(jira, "read_statuses", d.read_statuses)
    return d


def _st(status, at=T1, error=None):
    return jira.JiraStatus(status, at, error)


# ── the table ────────────────────────────────────────────────────────────────

def test_the_table_is_idempotent_and_has_a_tenant_policy(pg_conn):
    from services.runtime.migrations.insights_jira_status import TABLE, apply_postgres

    apply_postgres(pg_conn)
    apply_postgres(pg_conn)                                    # a second boot changes nothing
    with pg_conn.cursor() as cur:
        cur.execute("SELECT policyname FROM pg_policies WHERE tablename = %s", (TABLE,))
        assert {r["policyname"] for r in cur.fetchall()} == {f"{TABLE}_tenant"}
        cur.execute("SELECT column_name, is_nullable FROM information_schema.columns "
                    "WHERE table_name = %s", (TABLE,))
        assert {r["column_name"]: r["is_nullable"] for r in cur.fetchall()} == {
            "tenant_id": "NO", "item_key": "NO", "status": "YES", "error": "YES",
            "read_at": "NO"}


def test_the_registry_applies_the_table(pg_store):
    with pg_store._conn() as conn:
        row = pg_store._fetchone(conn, "SELECT to_regclass('insights_jira_status') AS t", ())
    assert row["t"] is not None


# ── save / load ──────────────────────────────────────────────────────────────

def test_save_then_load_returns_what_was_read_and_nothing_else(pg_store):
    jstore.save(pg_store, {(T, "AB-1"): _st("Open", T1), ("other", "AB-1"): _st("Done", T2),
                           (T, "AB-2"): _st(None, T3, "not_found")})
    got = jstore.load(pg_store, [(T, "AB-1"), ("other", "AB-1"), (T, "AB-2"), (T, "AB-9")])
    assert got == {(T, "AB-1"): _st("Open", T1), ("other", "AB-1"): _st("Done", T2),
                   (T, "AB-2"): _st(None, T3, "not_found")}        # AB-9: no row, no answer
    assert jstore.load(pg_store, []) == {}
    assert jstore.load(pg_store, [(T, "AB-1")]) == {(T, "AB-1"): _st("Open", T1)}   # one tenant


def test_a_failed_read_keeps_the_last_good_status_and_its_time(pg_store):
    jstore.save(pg_store, {(T, "AB-1"): _st("Open", T1)})
    jstore.save(pg_store, {(T, "AB-1"): _st(None, T2, "timeout")})
    assert jstore.load(pg_store, [(T, "AB-1")]) == {(T, "AB-1"): _st("Open", T1, "timeout")}
    jstore.save(pg_store, {(T, "AB-1"): _st(None, T3, "auth")})        # the error is the latest
    assert jstore.load(pg_store, [(T, "AB-1")])[(T, "AB-1")].error == "auth"
    jstore.save(pg_store, {(T, "AB-1"): _st("Done", T3)})              # a good read clears it
    assert jstore.load(pg_store, [(T, "AB-1")]) == {(T, "AB-1"): _st("Done", T3)}


def test_a_failed_read_of_a_new_ticket_stores_the_error_alone(pg_store):
    jstore.save(pg_store, {(T, "AB-1"): _st(None, T2, "no_trigger")})
    assert jstore.load(pg_store, [(T, "AB-1")]) == {(T, "AB-1"): _st(None, T2, "no_trigger")}


def test_batches_over_the_chunk_size_lose_nothing(pg_store, monkeypatch):
    monkeypatch.setattr(jstore, "CHUNK", 2)
    saved = {(T, f"AB-{i}"): _st(f"S{i}", T1) for i in range(1, 6)}
    jstore.save(pg_store, saved)
    assert jstore.load(pg_store, list(saved) + [(T, "AB-99")]) == saved


# ── refresh_once ─────────────────────────────────────────────────────────────

def test_refresh_once_skips_final_tickets_and_reads_the_rest(pg_store, doubles):
    jstore.save(pg_store, {(T, "AB-1"): _st("Closed", T1), (T, "AB-2"): _st("Open", T1)})
    doubles.tickets = {"ams": ["AB-3", "AB-1", "AB-2"]}
    doubles.answers = {"AB-2": "In Progress"}                   # AB-3: Jira does not answer
    done = jstore.refresh_once(pg_store, NOW, departments={"ams": _dept()})
    assert doubles.reads == [{"workflow": "wf_ams", "tickets": [(T, "AB-3"), (T, "AB-2")]}]
    assert done == jstore.Refreshed(read=2, errors=1, skipped=1, failed_departments=())
    assert jstore.load(pg_store, [(T, "AB-1"), (T, "AB-2"), (T, "AB-3")]) == {
        (T, "AB-1"): _st("Closed", T1),                          # untouched, not even re-stamped
        (T, "AB-2"): _st("In Progress", NOW.isoformat()),
        (T, "AB-3"): _st(None, NOW.isoformat(), "timeout")}
    # the next pass: AB-2 reached a final status meanwhile, so only AB-3 is asked again
    doubles.answers = {"AB-2": "Closed", "AB-3": "Open"}
    doubles.reads.clear()
    jstore.refresh_once(pg_store, NOW, departments={"ams": _dept()})
    assert doubles.reads[0]["tickets"] == [(T, "AB-3"), (T, "AB-2")]
    doubles.reads.clear()
    done = jstore.refresh_once(pg_store, NOW, departments={"ams": _dept()})
    assert doubles.reads[0]["tickets"] == [(T, "AB-3")] and done.skipped == 2


def test_a_pass_saves_part_by_part_newest_and_never_read_first(pg_store, doubles, monkeypatch):
    """RED when a pass saves only at its end (#3390): a part already read must be kept even
    when a later part raises (a slow Jira, an activity timeout)."""
    monkeypatch.setattr(jstore, "PASS", 2)
    jstore.save(pg_store, {(T, "AB-1"): _st("Open", T1)})
    doubles.tickets = {"ams": ["AB-1", "AB-2", "AB-3", "AB-4", "AB-5"]}   # AB-1 newest
    doubles.answers = {k: "Open" for k in doubles.tickets["ams"]}
    real = doubles.read_statuses

    def flaky(store, *, intake_workflow, tickets, now):
        if len(doubles.reads) == 2:
            raise TimeoutError("jira")
        return real(store, intake_workflow=intake_workflow, tickets=tickets, now=now)
    monkeypatch.setattr(jstore.jira, "read_statuses", flaky)
    done = jstore.refresh_once(pg_store, NOW, departments={"ams": _dept()})
    assert done.failed_departments == ("ams",)
    assert [r["tickets"] for r in doubles.reads] == [[(T, "AB-2"), (T, "AB-3")],
                                                     [(T, "AB-4"), (T, "AB-5")]]
    kept = jstore.load(pg_store, [(T, f"AB-{i}") for i in range(1, 6)])
    assert kept[(T, "AB-2")].status == "Open" and kept[(T, "AB-3")].status == "Open"


def test_refresh_once_lists_the_dashboards_tickets_of_every_tenant_for_a_year(pg_store, doubles):
    doubles.tickets = {"ams": ["AB-1"]}
    jstore.refresh_once(pg_store, NOW, departments={"ams": _dept()})
    (department, tenants, period), = doubles.listed
    today = NOW.astimezone(TZ).date()
    assert (department, tenants) == ("ams", None)               # the whole department, any tenant
    assert (period.last, (period.last - period.first).days + 1) == (today, jstore.MAX_AGE_DAYS)
    assert period.hourly is False


def test_without_final_statuses_every_ticket_is_read_every_pass(pg_store, doubles):
    jstore.save(pg_store, {(T, "AB-1"): _st("Closed", T1)})
    doubles.tickets = {"ams": ["AB-1"]}
    doubles.answers = {"AB-1": "Closed"}
    done = jstore.refresh_once(pg_store, NOW, departments={"ams": _dept(final=None)})
    assert doubles.reads[0]["tickets"] == [(T, "AB-1")] and done.skipped == 0
    assert jstore.load(pg_store, [(T, "AB-1")]) == {(T, "AB-1"): _st("Closed", NOW.isoformat())}


def test_a_ticket_with_no_ticket_to_read_makes_no_call(pg_store, doubles):
    done = jstore.refresh_once(pg_store, NOW, departments={"ams": _dept()})
    assert doubles.reads == [] and done == jstore.Refreshed()


def test_a_failing_department_is_listed_and_the_others_still_run(pg_store, doubles):
    doubles.tickets = {"legal": ["LG-1"], "ams": ["AB-1"]}
    doubles.answers = {"LG-1": "Open"}
    doubles.explode = {"ams"}
    known = {"ams": _dept("ams"), "legal": _dept("legal"),
             "none": it.Department("none", "None", None),                   # no insights block
             "noint": _dept("noint", intake=False)}                         # no intake role
    done = jstore.refresh_once(pg_store, NOW, departments=known)
    assert done.failed_departments == ("ams",) and done.read == 1
    assert [r["workflow"] for r in doubles.reads] == ["wf_legal"]
    assert jstore.load(pg_store, [(T, "LG-1")]) == {(T, "LG-1"): _st("Open", NOW.isoformat())}


def test_refresh_once_takes_the_loaded_packs_by_default(pg_store, doubles, monkeypatch):
    monkeypatch.setattr(it, "departments", lambda: {"ams": _dept()})
    doubles.tickets = {"ams": ["AB-1"]}
    doubles.answers = {"AB-1": "Open"}
    assert jstore.refresh_once(pg_store, NOW).read == 1


# ── the pack block ───────────────────────────────────────────────────────────

def test_pack_declares_final_statuses_and_rejects_a_typo():
    ams = {p.slug: p for p in load_pack_files()}["ams"]
    assert ams.insights.jira_status.final_statuses == ("9. CLOSED", "10. Cancelled")
    base = {"slug": "dept_x", "name": "X", "insights": {
        "intake": {"workflow": "w", "ticket_step": "s", "title_field": "t"}}}
    assert parse(base).insights.jira_status is None                   # optional
    ok = {**base, "insights": {**base["insights"], "jira_status": {"final_statuses": ["Done"]}}}
    assert parse(ok).insights.jira_status.final_statuses == ("Done",)
    for bad in ({"final_status": ["Done"]}, {"final_statuses": "Done"},
                {"final_statuses": [""]}):
        with pytest.raises(DomainPackError):
            parse({**base, "insights": {**base["insights"], "jira_status": bad}})
