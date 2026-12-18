"""Current Jira status of many tickets, read in batches (spec insights-ticket-dashboard §Design 9a,
R-17, T-16).

Real PostgreSQL for the trigger cursor + the tool ledger; the hub (``call_tool``) and the tool
policy are doubled — no Jira is called. What is proven: the read is by key only, as the worker
owner, ledgered under the trigger key; batches stay within the tool's page-limit maximum
(``top_k`` or ``max_results``, sent under the name the tool declares) and at
most four run at once; a failed batch is read again key by key; nothing stale is ever returned;
a key that is not an issue key never reaches the JQL; the short cache.
"""
from __future__ import annotations

import asyncio
import re
from datetime import datetime, timedelta, timezone

import pytest
from prometheus_client import REGISTRY

from services.runtime import insights_tickets_jira as jira
from services.runtime.tools import mcp_client_hub, mcp_policy
from services.runtime.tools.mcp_client_hub import McpCallError
from services.runtime.workforce_seed import seed_worker_pack
from services.tests._dwf_wire_support import (  # noqa: F401 - fixtures
    OWNER, TENANT, rows, store, temporal, wire_pack,
)

WF = "wf_dwf_wire"
TRIGGER = f"{WF}#ticket0"
NOW = datetime(2026, 12, 18, 9, 0, tzinfo=timezone.utc)
SCHEMA = {"properties": {"jql": {"type": "string"},
                         "top_k": {"type": "integer", "maximum": 100}}}


class _Identity:
    kind, sub, credential_id, skill_id = "user", OWNER, None, None


class _Outcome:
    identity = _Identity()
    latency_ms = 7

    def __init__(self, output):
        self.output = output


class Hub:
    """The doubled hub + tool policy. ``fail(keys)`` → an exception to raise (or ``None``);
    ``delay(keys)`` → seconds to sleep; a key absent from ``statuses`` is not returned."""

    def __init__(self):
        self.statuses: dict[str, str | None] = {}
        self.schema = SCHEMA
        self.is_write = False
        self.fail = lambda keys: None
        self.delay = lambda keys: 0
        self.calls: list[dict] = []
        self.active = self.peak = 0

    @staticmethod
    def keys_of(jql: str) -> list[str]:
        return re.fullmatch(r"key in \((.*)\)", jql).group(1).split(", ")

    @property
    def jqls(self) -> list[str]:
        return [c["arguments"]["jql"] for c in self.calls]

    async def __call__(self, conn, **kw):
        self.calls.append(kw)
        keys = self.keys_of(kw["arguments"]["jql"])
        self.active += 1
        self.peak = max(self.peak, self.active)
        try:
            if self.delay(keys):
                await asyncio.sleep(self.delay(keys))
            exc = self.fail(keys)
            if exc is not None:
                raise exc
            return _Outcome({"issues": [{"key": k, "status": self.statuses[k]}
                                        for k in keys if k in self.statuses]})
        finally:
            self.active -= 1

    def policy(self, conn, **kw):
        hub = self

        class Policy:
            is_write = hub.is_write
            input_schema = hub.schema

        return Policy()


@pytest.fixture
def hub(store, temporal, monkeypatch):  # noqa: F811
    seed_worker_pack(store, wire_pack())
    fake = Hub()
    monkeypatch.setattr(mcp_policy, "resolve_tool_policy", fake.policy)
    monkeypatch.setattr(mcp_client_hub, "call_tool", fake)
    jira.clear_cache()
    yield fake
    jira.clear_cache()


def _read(store, tickets, now=NOW, workflow=WF):  # noqa: F811
    return jira.read_statuses(store, intake_workflow=workflow, tickets=tickets, now=now)


def _t(*keys, tenant=TENANT):
    return [(tenant, k) for k in keys]


def _counter(outcome: str) -> float:
    return REGISTRY.get_sample_value("agentos_insights_jira_read_total",
                                     {"outcome": outcome}) or 0.0


def _ledger(store):  # noqa: F811
    return rows(store, "SELECT idempotency_key, tenant_id, run_id, server_key, tool_name, "
                       "status, principal_sub, identity_sub, error_reason "
                       "FROM tool_invocations WHERE step_id = %s ORDER BY started_at",
                (TRIGGER,))


# ── a whole batch ────────────────────────────────────────────────────────────────────────────


def test_a_batch_is_read_by_key_as_the_worker_owner_and_ledgered(store, hub):  # noqa: F811
    hub.statuses = {"AMS-1": "Open", "AMS-2": "Done"}
    ok, seconds = _counter("ok"), REGISTRY.get_sample_value(
        "agentos_insights_jira_read_seconds_count") or 0.0
    got = _read(store, _t("AMS-1", "AMS-2"))
    assert got == {(TENANT, "AMS-1"): jira.JiraStatus("Open", NOW.isoformat()),
                   (TENANT, "AMS-2"): jira.JiraStatus("Done", NOW.isoformat())}
    assert len(hub.calls) == 1
    call = hub.calls[0]
    # the question names the keys ONLY: the trigger's own condition would lose a moved ticket
    assert call["arguments"] == {"jql": "key in (AMS-1, AMS-2)", "top_k": 100}
    assert (call["tenant_id"], call["principal_sub"], call["compiled_effects"]) == (
        TENANT, OWNER, "read")
    assert (call["workflow_id"], call["usage_id"]) == (WF, "trigger:ticket0")
    ledger = _ledger(store)
    assert len(ledger) == 1
    row = ledger[0]
    assert row["idempotency_key"].startswith(f"insights:{TRIGGER}:")
    assert (row["tenant_id"], row["run_id"], row["server_key"], row["tool_name"]) == (
        TENANT, None, "jira-confluence", "jira_search")
    assert (row["status"], row["principal_sub"], row["identity_sub"]) == (
        "succeeded", OWNER, OWNER)
    assert _counter("ok") - ok == 2
    assert (REGISTRY.get_sample_value("agentos_insights_jira_read_seconds_count") or 0) \
        - seconds == 1


def test_batches_stay_within_the_tools_top_k_maximum(store, hub):  # noqa: F811
    hub.schema = {"properties": {"jql": {}, "top_k": {"type": "integer", "maximum": 2}}}
    keys = [f"AMS-{i}" for i in range(1, 6)]
    hub.statuses = {k: "Open" for k in keys}
    got = _read(store, _t(*keys))
    assert {k: v.status for (_, k), v in got.items()} == hub.statuses
    assert len(hub.calls) == 3
    assert all(len(hub.keys_of(j)) <= 2 for j in hub.jqls)
    assert all(c["arguments"]["top_k"] == 2 for c in hub.calls)


#: The schema the real ``jira_search`` publishes (measured on dev EKS): the limit is
#: ``max_results``, there is no ``top_k``, and no other argument is accepted.
REAL_JIRA_SEARCH_SCHEMA = {
    "type": "object", "required": ["jql"], "additionalProperties": False,
    "properties": {"jql": {"type": "string", "maxLength": 4000},
                   "max_results": {"type": "integer", "minimum": 1, "maximum": 100}}}


def test_the_real_jira_search_schema_is_read_with_max_results_not_top_k(store, hub):  # noqa: F811
    hub.schema = REAL_JIRA_SEARCH_SCHEMA
    hub.statuses = {"AMS-1": "Open", "AMS-2": "Done"}
    got = _read(store, _t("AMS-1", "AMS-2"))
    assert {k: (v.status, v.error) for (_, k), v in got.items()} == {
        "AMS-1": ("Open", None), "AMS-2": ("Done", None)}
    assert [c["arguments"] for c in hub.calls] == [
        {"jql": "key in (AMS-1, AMS-2)", "max_results": 100}]


def test_batches_follow_the_maximum_of_max_results(store, hub):  # noqa: F811
    hub.schema = {"properties": {"jql": {}, "max_results": {"type": "integer", "maximum": 2}}}
    keys = [f"AMS-{i}" for i in range(1, 6)]
    hub.statuses = {k: "Open" for k in keys}
    got = _read(store, _t(*keys))
    assert {k: v.status for (_, k), v in got.items()} == hub.statuses
    assert len(hub.calls) == 3
    assert all(c["arguments"]["max_results"] == 2 and "top_k" not in c["arguments"]
               for c in hub.calls)


@pytest.mark.parametrize("props", [
    {"jql": {}},                                                     # no limit argument at all
    {"jql": {}, "max_results": {"type": "integer"}},                 # a limit with no maximum
    {"jql": {}, "top_k": {"type": "integer", "maximum": 0}},         # a maximum below 1
    {"jql": {}, "limit": {"type": "integer", "maximum": 50}}])       # a name we do not accept
def test_a_tool_with_no_usable_page_limit_is_refused_not_guessed(store, hub, props):  # noqa: F811
    hub.schema = {"properties": props}
    got = _read(store, _t("AMS-1"))
    assert got[(TENANT, "AMS-1")] == jira.JiraStatus(None, NOW.isoformat(), jira.NO_PAGE_LIMIT)
    assert hub.calls == []


def test_at_most_four_batches_run_at_once(store, hub):  # noqa: F811
    hub.schema = {"properties": {"jql": {}, "top_k": {"type": "integer", "maximum": 1}}}
    keys = [f"AMS-{i}" for i in range(1, 11)]
    hub.statuses = {k: "Open" for k in keys}
    hub.delay = lambda keys: 0.02
    got = _read(store, _t(*keys))
    assert all(v.error is None for v in got.values()) and len(hub.calls) == 10
    assert 2 <= hub.peak <= jira.MAX_PARALLEL


def test_a_ticket_asked_twice_is_read_once(store, hub):  # noqa: F811
    hub.statuses = {"AMS-1": "Open"}
    got = _read(store, _t("AMS-1", "AMS-1"))
    assert list(got) == [(TENANT, "AMS-1")] and hub.jqls == ["key in (AMS-1)"]


# ── a failing batch ──────────────────────────────────────────────────────────────────────────


def test_a_failed_batch_is_read_again_key_by_key(store, hub):  # noqa: F811
    """One key Jira refuses (deleted / unviewable) fails the whole ``key in (…)``: the others
    must still be read; the refused one says why, and never shows an old status."""
    hub.statuses = {"AMS-1": "Open", "AMS-2": "Done"}
    hub.fail = lambda keys: McpCallError("x", reason="http") if "BAD-1" in keys else None
    got = _read(store, _t("AMS-1", "BAD-1", "AMS-2"))
    assert got[(TENANT, "AMS-1")].status == "Open" and got[(TENANT, "AMS-2")].status == "Done"
    bad = got[(TENANT, "BAD-1")]
    assert (bad.status, bad.error, bad.read_at) == (None, "http", NOW.isoformat())
    assert len(hub.calls) == 4  # the batch + one retry per key
    assert sorted((r["status"], r["error_reason"]) for r in _ledger(store)) == [
        ("failed", "http"), ("failed", "http"), ("succeeded", None), ("succeeded", None)]


def test_a_failure_no_key_can_cure_is_not_retried_key_by_key(store, hub):  # noqa: F811
    hub.fail = lambda keys: McpCallError("x", reason="auth")
    got = _read(store, _t("AMS-1", "AMS-2"))
    assert len(hub.calls) == 1
    assert {v.error for v in got.values()} == {"auth"} and {v.status for v in got.values()} == {None}


def test_a_batch_that_times_out_is_read_again_key_by_key(store, hub, monkeypatch):  # noqa: F811
    monkeypatch.setattr(jira, "BATCH_TIMEOUT_S", 0.05)
    hub.statuses = {"AMS-1": "Open", "AMS-2": "Done"}
    hub.delay = lambda keys: 1 if len(keys) > 1 else 0   # only the big call is slow
    got = _read(store, _t("AMS-1", "AMS-2"))
    assert {k: v.status for (_, k), v in got.items()} == hub.statuses
    assert [r["error_reason"] for r in _ledger(store) if r["status"] == "failed"] == ["timeout"]


def test_when_jira_does_not_answer_the_retries_stop_at_the_first_timeout(store, hub, monkeypatch):  # noqa: F811
    monkeypatch.setattr(jira, "BATCH_TIMEOUT_S", 0.05)
    hub.delay = lambda keys: 1
    keys = [f"AMS-{i}" for i in range(1, 7)]
    got = _read(store, _t(*keys))
    assert {v.error for v in got.values()} == {"timeout"} and {v.status for v in got.values()} == {
        None}
    assert len(hub.calls) == 1 + jira.MAX_PARALLEL   # the batch + the four in flight; the rest skipped


def test_an_unreadable_answer_is_an_error_not_a_status(store, hub, monkeypatch):  # noqa: F811
    async def two_lists(conn, **kw):
        return _Outcome({"a": [{"key": "AMS-1"}], "b": [{"key": "AMS-2"}]})

    monkeypatch.setattr(mcp_client_hub, "call_tool", two_lists)
    got = _read(store, _t("AMS-1", "AMS-2"))
    assert {v.error for v in got.values()} == {jira.BAD_OUTPUT}


# ── what the answer does not hold ────────────────────────────────────────────────────────────


def test_a_key_missing_from_a_whole_answer_is_not_found(store, hub):  # noqa: F811
    hub.statuses = {"AMS-1": "Open"}
    got = _read(store, _t("AMS-1", "AMS-9"))
    assert got[(TENANT, "AMS-1")].status == "Open"
    gone = got[(TENANT, "AMS-9")]
    assert (gone.status, gone.error, gone.read_at) == (None, "not_found", NOW.isoformat())


def test_a_ticket_returned_without_a_status_is_an_error(store, hub):  # noqa: F811
    hub.statuses = {"AMS-1": None}
    got = _read(store, _t("AMS-1"))
    assert (got[(TENANT, "AMS-1")].status, got[(TENANT, "AMS-1")].error) == (None, "no_status")


def test_the_key_case_of_the_answer_does_not_matter(store, hub):  # noqa: F811
    hub.statuses = {"ams-1": "Open"}
    got = _read(store, _t("ams-1"))
    assert got[(TENANT, "ams-1")].status == "Open"


# ── tenants without a door ───────────────────────────────────────────────────────────────────


def test_a_tenant_without_a_ticket_trigger_is_no_trigger(store, hub):  # noqa: F811
    hub.statuses = {"AMS-1": "Open", "AMS-2": "Done"}
    before = _counter("no_trigger")
    got = _read(store, _t("AMS-1") + _t("AMS-2", tenant="other"))
    assert got[(TENANT, "AMS-1")].status == "Open"
    nothing = got[("other", "AMS-2")]
    assert (nothing.status, nothing.error) == (None, "no_trigger")
    assert hub.jqls == ["key in (AMS-1)"]  # the other tenant's key never goes through this door
    assert _counter("no_trigger") - before == 1


def test_an_unknown_intake_process_is_no_trigger_for_every_ticket(store, hub):  # noqa: F811
    got = _read(store, _t("AMS-1", "AMS-2"), workflow="wf_unknown")
    assert {v.error for v in got.values()} == {"no_trigger"} and hub.calls == []


@pytest.mark.parametrize("change,error", [
    ({"schema": {"properties": {"jql": {}, "top_k": {"type": "integer"}}}}, "no_page_limit"),
    ({"schema": {"properties": {"query": {}, "top_k": {"maximum": 10}}}}, "no_jql"),
    ({"is_write": True}, "TicketPollForbidden"),
])
def test_a_tool_that_cannot_be_asked_by_key_is_refused_loudly(store, hub, change, error):  # noqa: F811
    for name, value in change.items():
        setattr(hub, name, value)
    got = _read(store, _t("AMS-1"))
    assert (got[(TENANT, "AMS-1")].status, got[(TENANT, "AMS-1")].error) == (None, error)
    assert hub.calls == []


# ── keys that are not issue keys ─────────────────────────────────────────────────────────────


def test_a_key_that_is_not_an_issue_key_never_reaches_the_jql(store, hub):  # noqa: F811
    hub.statuses = {"AMS-1": "Open"}
    bad = ["x) OR project = Y", "AMS-1\n", "ams 1", "", "AMS-", "ÀMS-1", "AMS-1, AMS-2"]
    before = _counter("invalid_key")
    got = _read(store, _t("AMS-1", *bad))
    assert hub.jqls == ["key in (AMS-1)"]
    assert got[(TENANT, "AMS-1")].status == "Open"
    for key in bad:
        assert (got[(TENANT, key)].status, got[(TENANT, key)].error) == (None, "invalid_key")
    assert _counter("invalid_key") - before == len(bad)


def test_only_invalid_keys_make_no_call_at_all(store, hub):  # noqa: F811
    got = _read(store, _t("nope"))
    assert got[(TENANT, "nope")].error == "invalid_key" and hub.calls == []


# ── the short cache ──────────────────────────────────────────────────────────────────────────


def test_a_read_is_shared_for_thirty_seconds_then_read_again(store, hub):  # noqa: F811
    hub.statuses = {"AMS-1": "Open"}
    first = _read(store, _t("AMS-1"))
    assert len(hub.calls) == 1
    hub.statuses = {"AMS-1": "Done"}  # Jira moved on, inside the window
    cached = _read(store, _t("AMS-1"), now=NOW + timedelta(seconds=jira.CACHE_TTL_S - 1))
    assert len(hub.calls) == 1 and cached == first  # same answer, still stamped with ITS read time
    assert cached[(TENANT, "AMS-1")].read_at == NOW.isoformat()
    later = NOW + timedelta(seconds=jira.CACHE_TTL_S)
    fresh = _read(store, _t("AMS-1"), now=later)
    assert len(hub.calls) == 2
    assert fresh[(TENANT, "AMS-1")] == jira.JiraStatus("Done", later.isoformat())


def test_only_the_tickets_not_in_the_cache_are_asked(store, hub):  # noqa: F811
    hub.statuses = {"AMS-1": "Open", "AMS-2": "Done"}
    _read(store, _t("AMS-1"))
    got = _read(store, _t("AMS-1", "AMS-2"), now=NOW + timedelta(seconds=5))
    assert hub.jqls == ["key in (AMS-1)", "key in (AMS-2)"]
    assert (got[(TENANT, "AMS-1")].read_at, got[(TENANT, "AMS-2")].read_at) == (
        NOW.isoformat(), (NOW + timedelta(seconds=5)).isoformat())


def test_an_error_is_never_kept_so_the_next_read_tries_again(store, hub):  # noqa: F811
    hub.fail = lambda keys: McpCallError("x", reason="http")
    assert _read(store, _t("AMS-1"))[(TENANT, "AMS-1")].error == "http"
    hub.fail = lambda keys: None
    hub.statuses = {"AMS-1": "Open"}
    got = _read(store, _t("AMS-1"), now=NOW + timedelta(seconds=1))
    assert got[(TENANT, "AMS-1")].status == "Open" and len(hub.calls) == 2
