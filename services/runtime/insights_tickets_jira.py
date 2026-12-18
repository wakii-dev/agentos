"""Current Jira status of many tickets, read in batches (spec insights-ticket-dashboard
§Design 9a, R-17).

Harness component: **Tool** (the read goes through the MCP hub like every other tool call, as the
worker owner) feeding **Observability** (the dashboard shows what Jira says NOW, never a status
AgentOS saw earlier). Nothing here names a process, a step or a Jira status: the intake process
is a parameter, the server / tool / trigger come from its ticket-trigger cursor, and a status is
whatever text the tool returns.

The read follows the trigger's own door (``triggers.ticket_poll._search``): the same identity
(``target.owner_sub``, the worker, the trigger's own usage), the same ledger (``tool_invocations``,
``step_id`` = the trigger key). It does NOT reuse the trigger's query: that query filters on a
status category, so a ticket that already moved on would vanish. The question is by key only:
``key in (A-1, B-2)``, at most the ``maximum`` of the tool's own page-limit argument
(:data:`LIMIT_ARGS`, e.g. ``top_k`` / ``max_results``) keys per call.

Fail-loud, never stale: every ticket asked about gets an answer. A ticket that cannot be read
carries ``error`` (``status`` is ``None``); an earlier status is never returned in its place.

* a key that is not an issue key never reaches the JQL (``invalid_key``);
* a tenant without an active ticket trigger on the intake process → ``no_trigger``;
* a failed batch is retried key by key once (one unreadable key makes Jira refuse the whole
  ``key in (…)``); a failure no other key set can cure (credential, policy, schema, …) is not
  retried, nor is a batch that timed out (#3382); after one timeout of a retry the remaining
  retries of the read are skipped;
* a key missing from an answer that came back whole → ``not_found``.

Results are kept in this process for :data:`CACHE_TTL_S` per ``(tenant, key)``: the screen, the
list and the export opened right after one another share one read, so the numbers match. Errors
are never kept. Titles / summaries are never logged.
"""
from __future__ import annotations

import asyncio
import logging
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from prometheus_client import Counter, Histogram

from .migrations.trigger_cursor import TABLE_CURSOR
from .triggers.targets import SpawnRefused, load_target
from .triggers.ticket_query import _ISSUE_KEY, can_read_by_key, split_items

logger = logging.getLogger("agentos.runtime.insights_tickets_jira")

Ticket = tuple[str, str]

#: Batches read at the same time (one connection of the pool each) — Jira is not flooded.
MAX_PARALLEL = 8
#: One call to Jira, a batch or a single key.
BATCH_TIMEOUT_S = 15.0
#: The screen, the list and the export opened one after another show the same read: a short
#: memory per ticket makes their numbers agree and spares Jira a re-read per click.
#: Five minutes (#3382): a re-open of the tab inside it costs no call to Jira.
CACHE_TTL_S = 300
#: Keys per call never exceed this, whatever the tool allows. Measured on dev (#3382): 100 keys
#: took 9-12 s on average, up to 41 s, past BATCH_TIMEOUT_S; a smaller batch answers in time.
MAX_BATCH = 25
#: Entries kept at most; past it the expired ones go, then everything (a memory bound, not a rule).
CACHE_MAX = 50_000
#: The field of a returned ticket that holds its status (the contract of the search tool's output,
#: like ``ticket_query.KEY_FIELDS``); a ``{"name": …}`` object is accepted too.
STATUS_FIELD = "status"
#: Names a search tool may give its page-limit argument, in the order tried: the first one the
#: tool's ``input_schema`` declares (with an integer ``maximum``) is the one sent, under that name
#: (the real Jira search takes ``max_results``; other tools of the hub take ``top_k``).
LIMIT_ARGS = ("top_k", "max_results")

#: ``JiraStatus.error`` values that are not a hub reason / refusal code.
NO_TRIGGER = "no_trigger"
NOT_FOUND = "not_found"
INVALID_KEY = "invalid_key"
NO_STATUS = "no_status"
NO_JQL = "no_jql"
NO_PAGE_LIMIT = "no_page_limit"
BAD_OUTPUT = "bad_output"
FORBIDDEN = "TicketPollForbidden"
#: A failure no other set of keys can cure — retrying key by key would only repeat it.
#: ``timeout`` is one of them (#3382): a slow Jira only gets slower when asked key by key.
WHOLE_CALL_REASONS = frozenset({"timeout", "auth", "policy", "not_permitted", "schema", "ssrf",
                                "sso_required", BAD_OUTPUT})
#: Answers that are definitive (kept in the cache); every other error is read again next time.
_KEPT = {NOT_FOUND, None}
#: ``agentos_insights_jira_read_total{outcome}`` — a closed set.
_OUTCOMES = frozenset({"ok", NOT_FOUND, NO_TRIGGER, INVALID_KEY})

SECONDS = Histogram(
    "agentos_insights_jira_read_seconds",
    "Wall time of one read of ticket statuses from Jira (all batches of the read)",
    buckets=(0.1, 0.25, 0.5, 1, 2.5, 5, 10, 20, 40, 80))
TOTAL = Counter("agentos_insights_jira_read_total",
                "Tickets asked of Jira for their status, by outcome "
                "(ok, not_found, no_trigger, invalid_key, cached, error)", ["outcome"])


@dataclass(frozen=True)
class JiraStatus:
    """One ticket's current Jira status. ``error`` set ⇒ ``status`` is ``None`` (not read).
    ``read_at`` = ISO time of the read the answer comes from (a cached answer keeps its own)."""

    status: str | None
    read_at: str
    error: str | None = None


@dataclass(frozen=True)
class _Plan:
    """What one tenant's reads need, resolved once: the trigger's door to Jira."""

    store: Any
    tenant: str
    cursor: dict[str, Any]
    target: Any
    usage_id: str
    limit_arg: str  # the name of the tool's page-limit argument (one of :data:`LIMIT_ARGS`)
    limit: int      # the tool's own maximum for it, sent under ``limit_arg``
    batch: int      # keys per call


class _ReadFailed(Exception):
    """One call to Jira failed; ``reason`` is bounded (hub reason, ``timeout``, ``bad_output``)."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


class _Read:
    """State of one :func:`read_statuses`: results + the retry breaker."""

    def __init__(self, at: str) -> None:
        self.at = at
        self.out: dict[Ticket, JiraStatus] = {}
        self.tripped = False  # a retried key timed out: the rest of the retries are skipped


# ── cache ──────────────────────────────────────────────────────────────────────────────────────

_CACHE: dict[Ticket, tuple[datetime, JiraStatus]] = {}
_LOCK = threading.Lock()


def clear_cache() -> None:
    with _LOCK:
        _CACHE.clear()


def _cache_get(ticket: Ticket, now: datetime) -> JiraStatus | None:
    with _LOCK:
        hit = _CACHE.get(ticket)
    if hit is None:
        return None
    age = now - hit[0]
    return hit[1] if timedelta(0) <= age < timedelta(seconds=CACHE_TTL_S) else None


def _cache_put(results: dict[Ticket, JiraStatus], now: datetime) -> None:
    with _LOCK:
        for ticket, st in results.items():
            if st.error in _KEPT:
                _CACHE[ticket] = (now, st)
        if len(_CACHE) > CACHE_MAX:
            horizon = timedelta(seconds=CACHE_TTL_S)
            for ticket in [t for t, (at, _) in _CACHE.items() if now - at >= horizon]:
                del _CACHE[ticket]
            if len(_CACHE) > CACHE_MAX:
                _CACHE.clear()


# ── per tenant: the trigger's door ─────────────────────────────────────────────────────────────


def _find_cursor(store: Any, tenant: str, intake_workflow: str) -> dict[str, Any] | None:
    """The active ticket trigger of the intake process in ``tenant``: the process runs as
    ``<workflow>`` or, shared, as ``<workflow>.<tenant>``. Several ⇒ the first by key."""
    with store._conn() as conn:
        row = store._fetchone(
            conn,
            f"SELECT tenant_id, trigger_key, workflow_id, server_key, tool_name "
            f"FROM {TABLE_CURSOR} WHERE tenant_id = %s AND status = 'active' "
            "AND workflow_id IN (%s, %s) ORDER BY trigger_key LIMIT 1",
            (tenant, intake_workflow, f"{intake_workflow}.{tenant}"))
    return dict(row) if row else None


def _prepare(store: Any, tenant: str, intake_workflow: str) -> _Plan | str:
    """The tenant's :class:`_Plan`, or the ``error`` every ticket of the tenant gets."""
    from .tools.mcp_policy import McpPolicyDenied, resolve_tool_policy
    from .triggers.ticket_poll import poll_usage

    cursor = _find_cursor(store, tenant, intake_workflow)
    if cursor is None:
        return NO_TRIGGER
    server, tool = cursor["server_key"], cursor["tool_name"]
    try:
        target = load_target(store, cursor["workflow_id"])
        usage_id = poll_usage(target.definition, cursor["trigger_key"], server)
        with store._conn() as conn:
            policy = resolve_tool_policy(conn, tenant_id=tenant, server_key=server,
                                         tool_name=tool)
    except McpPolicyDenied:
        return FORBIDDEN
    except SpawnRefused as exc:
        return exc.code
    if policy.is_write:
        return FORBIDDEN
    if not can_read_by_key(policy.input_schema):
        return NO_JQL
    page = _page_limit(policy.input_schema)
    if page is None:
        return NO_PAGE_LIMIT  # a cut answer would read as "not found": refuse, do not guess
    return _Plan(store=store, tenant=tenant, cursor=cursor, target=target, usage_id=usage_id,
                 limit_arg=page[0], limit=page[1], batch=min(page[1], MAX_BATCH))


def _page_limit(input_schema: Any) -> tuple[str, int] | None:
    """``(argument name, maximum)`` of the first :data:`LIMIT_ARGS` property of the tool's input
    schema that declares an integer ``maximum`` ≥ 1; ``None`` when there is none."""
    props = dict((input_schema or {}).get("properties") or {})
    for name in LIMIT_ARGS:
        spec = props.get(name)
        limit = spec.get("maximum") if isinstance(spec, dict) else None
        if isinstance(limit, int) and not isinstance(limit, bool) and limit >= 1:
            return name, limit
    return None


# ── one call, batches, retries ─────────────────────────────────────────────────────────────────


def _status_of(item: dict[str, Any]) -> str | None:
    raw = item.get(STATUS_FIELD)
    if isinstance(raw, dict):
        raw = raw.get("name")
    return raw.strip() if isinstance(raw, str) and raw.strip() else None


async def _call(plan: _Plan, keys: list[str]) -> dict[str, str | None]:
    """ONE hub call for ``keys`` as the worker owner, ledgered like the trigger's own poll.
    Returns ``{KEY.upper(): status}`` of the tickets the answer holds; raises ``_ReadFailed``."""
    from .activities.mcp_call import _claim_or_reuse, _finish, _redact
    from .session_vault import SessionVault
    from .tools.mcp_client_hub import McpCallError, call_tool

    tenant, cursor, target = plan.tenant, plan.cursor, plan.target
    server, tool = cursor["server_key"], cursor["tool_name"]
    arguments = {"jql": f"key in ({', '.join(keys)})", plan.limit_arg: plan.limit}
    key = f"insights:{cursor['trigger_key']}:{uuid.uuid4().hex}"
    with plan.store._conn() as conn:
        _claim_or_reuse(plan.store, conn, key=key, tenant_id=tenant, run_id=None,
                        step_id=cursor["trigger_key"], server_key=server, tool_name=tool,
                        principal_sub=target.owner_sub,
                        request_redacted=_redact(dict(arguments), tenant))
        try:
            outcome = await asyncio.wait_for(call_tool(
                conn, tenant_id=tenant, server_key=server, tool_name=tool, arguments=arguments,
                vault=SessionVault(), worker_id=target.worker_id or None,
                principal_sub=target.owner_sub, compiled_effects="read",
                workflow_id=target.id, usage_id=plan.usage_id), BATCH_TIMEOUT_S)
        except (McpCallError, TimeoutError) as exc:
            reason = exc.reason if isinstance(exc, McpCallError) else "timeout"
            _finish(plan.store, conn, key=key, status="failed", error_reason=reason)
            conn.commit()  # the failed row survives
            raise _ReadFailed(reason) from exc
        _finish(plan.store, conn, key=key, status="succeeded",
                response_redacted=_redact(dict(outcome.output), tenant),
                latency_ms=getattr(outcome, "latency_ms", None), identity=outcome.identity)
    try:
        items, _ = split_items(dict(outcome.output))
    except SpawnRefused as exc:
        raise _ReadFailed(BAD_OUTPUT) from exc
    return {it.key.upper(): _status_of(it.item) for it in items}


async def _guarded(plan: _Plan, keys: list[str], sem: asyncio.Semaphore) -> dict[str, str | None]:
    async with sem:
        return await _call(plan, keys)


def _answer(read: _Read, plan: _Plan, keys: list[str], found: dict[str, str | None]) -> None:
    """Record the tickets of a call that came back whole."""
    for k in keys:
        if k.upper() not in found:
            read.out[(plan.tenant, k)] = JiraStatus(None, read.at, NOT_FOUND)
        elif found[k.upper()] is None:
            read.out[(plan.tenant, k)] = JiraStatus(None, read.at, NO_STATUS)
        else:
            read.out[(plan.tenant, k)] = JiraStatus(found[k.upper()], read.at)


async def _single(read: _Read, plan: _Plan, key: str, sem: asyncio.Semaphore,
                  reason: str) -> None:
    """The one retry of a key of a failed batch; ``reason`` = why the batch failed. The breaker
    is checked once the key's turn comes (after the semaphore), so a queue of retries stops at
    the first timeout instead of waiting out :data:`BATCH_TIMEOUT_S` for every key."""
    async with sem:
        if read.tripped:
            read.out[(plan.tenant, key)] = JiraStatus(None, read.at, reason)
            return
        try:
            _answer(read, plan, [key], await _call(plan, [key]))
        except _ReadFailed as exc:
            if exc.reason == "timeout":
                read.tripped = True  # Jira is not answering
            read.out[(plan.tenant, key)] = JiraStatus(None, read.at, exc.reason)


async def _batch(read: _Read, plan: _Plan, keys: list[str], sem: asyncio.Semaphore) -> None:
    try:
        _answer(read, plan, keys, await _guarded(plan, keys, sem))
    except _ReadFailed as exc:
        logger.warning("jira status read failed (tenant %s, %d keys): %s",
                       plan.tenant, len(keys), exc.reason)
        if len(keys) == 1 or exc.reason in WHOLE_CALL_REASONS:
            for k in keys:
                read.out[(plan.tenant, k)] = JiraStatus(None, read.at, exc.reason)
            return
        await asyncio.gather(*(_single(read, plan, k, sem, exc.reason) for k in keys))


async def _read_all(read: _Read, work: list[tuple[_Plan, list[str]]]) -> None:
    sem = asyncio.Semaphore(MAX_PARALLEL)
    await asyncio.gather(*(
        _batch(read, plan, keys[i:i + plan.batch], sem)
        for plan, keys in work for i in range(0, len(keys), plan.batch)))


# ── entry ──────────────────────────────────────────────────────────────────────────────────────


def _outcome(st: JiraStatus) -> str:
    return "ok" if st.error is None else (st.error if st.error in _OUTCOMES else "error")


def read_statuses(store: Any, *, intake_workflow: str, tickets: list[Ticket],
                  now: datetime) -> dict[Ticket, JiraStatus]:
    """The current Jira status of every ``(tenant_id, item_key)`` in ``tickets``.

    Synchronous (called from a route's worker thread); the batches run inside one
    ``asyncio.run``, at most :data:`MAX_PARALLEL` at a time. Every ticket asked about is a key of
    the answer. ``intake_workflow`` = the process whose ticket trigger is the door to Jira."""
    now = now if now.tzinfo else now.replace(tzinfo=timezone.utc)
    read = _Read(now.isoformat())
    todo: dict[str, list[str]] = {}
    for tenant, key in dict.fromkeys((str(t), str(k)) for t, k in tickets):
        ticket = (tenant, key)
        if not (key.isascii() and _ISSUE_KEY.fullmatch(key)):  # never reaches the JQL
            read.out[ticket] = JiraStatus(None, read.at, INVALID_KEY)
            TOTAL.labels(INVALID_KEY).inc()
            continue
        hit = _cache_get(ticket, now)
        if hit is not None:
            read.out[ticket] = hit
            TOTAL.labels("cached").inc()
            continue
        todo.setdefault(tenant, []).append(key)
    work: list[tuple[_Plan, list[str]]] = []
    for tenant, keys in todo.items():
        plan = _prepare(store, tenant, intake_workflow)
        if isinstance(plan, str):
            for k in keys:
                read.out[(tenant, k)] = JiraStatus(None, read.at, plan)
                TOTAL.labels(_outcome(read.out[(tenant, k)])).inc()
        else:
            work.append((plan, keys))
    if work:
        started = time.perf_counter()
        asyncio.run(_read_all(read, work))
        SECONDS.observe(time.perf_counter() - started)
        fresh = {(p.tenant, k): read.out[(p.tenant, k)] for p, ks in work for k in ks}
        for st in fresh.values():
            TOTAL.labels(_outcome(st)).inc()
        _cache_put(fresh, now)
    return read.out


__all__ = ["BATCH_TIMEOUT_S", "CACHE_TTL_S", "MAX_PARALLEL", "JiraStatus", "clear_cache",
           "read_statuses"]
