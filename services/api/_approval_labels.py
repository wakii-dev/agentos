"""Names for the codes on an approval card (spec approval-picker-dropdown R-7 / R-8 / R-11).

Harness component: **Context**. A card's editable inputs carry each input's pre-filled ``value``
and its ``suggested`` values as bare codes; this adds ``labels: {"<value>": "<name>"}`` to an
input that has a picker, so the card shows a name next to the code. It is read for ONE approval,
when the approver opens it (``routes_approval_labels``), not for every row of ``GET /approvals``
(#3081: a list-wide budget left the later pickers of a many-shop card with codes).

The ONE read path is :func:`services.api._approval_options.choices` (the picker's own
source, read as the approver). A name is attached only when the source returned an item
whose ``value`` EQUALS the key exactly and whose ``label`` differs from it — a name is
never guessed or derived from a code. A lookup that fails or times out leaves the key
absent; the list is never refused because of it (any error of a lookup is swallowed and
counted: names are decoration, the card works with codes). The cache is per approver (the read
runs with THEIR token) and failures are cached for a short while so a dead source is not
hit on every poll. Generic: no input name / workflow branch.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Callable, Iterable

from prometheus_client import Counter, Histogram

from ._approval_read_memo import ReadMemo, using

logger = logging.getLogger("agentos.api.approval_labels")

MAX_LOOKUPS = 400         # (input, query) lookups of ONE approval (a 50-shop card has ~8 inputs each)
LOOKUP_TIMEOUT_S = 3.0    # per read
TOTAL_TIMEOUT_S = 8.0     # all lookups of one approval together (R-11); the card is already open
CONCURRENCY = 5           # reads in flight at once
CACHE_TTL_S = 300.0       # 5 minutes
NEGATIVE_TTL_S = 45.0     # a failed / timed-out read is not repeated on every poll
CACHE_MAX_ENTRIES = 5000  # hard bound; expired entries are dropped first

LABEL_LOOKUP_SECONDS = Histogram(
    "agentos_approval_label_lookup_seconds",
    "Time of one name lookup for a code on an approval card",
    buckets=(0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 3.0, 5.0),
)
LABEL_LOOKUP_TOTAL = Counter(
    "agentos_approval_label_lookup_total",
    "Name lookups for codes on approval cards by outcome",
    ["outcome"],  # hit | miss | cache | timeout | error | skipped
)

_clock: Callable[[], float] = time.monotonic  # tests replace it (injectable clock)
# (tenant, run_id, input name, approver, value) -> (expires_at, name | None); None = looked up,
# no name. The approver is part of the key: the read is made with THEIR token.
_CACHE: dict[tuple[str, str, str, str, str], tuple[float, str | None]] = {}


def _prune(now: float) -> None:
    if len(_CACHE) >= CACHE_MAX_ENTRIES:
        for key in [k for k, (exp, _n) in _CACHE.items() if exp <= now]:
            del _CACHE[key]
        if len(_CACHE) >= CACHE_MAX_ENTRIES:
            _CACHE.clear()


def _values_of(field: dict[str, Any]) -> tuple[list[str], list[str]]:
    """``(prefilled values, suggested values)`` of one editable input, distinct, in order."""
    from services.runtime.approval_amendments import multi_items

    raw = field.get("value")
    prefilled = multi_items(raw) if field.get("multiple") else (
        multi_items([raw]) if raw not in (None, "") else [])
    suggested = multi_items(field.get("suggested") or [])
    return prefilled, suggested


def _cache_key(row: dict, field: dict, sub: str, value: str) -> tuple[str, str, str, str, str]:
    return (str(row.get("tenant_id") or ""), str(row.get("run_id") or ""),
            str(field.get("name") or ""), sub, value)


def _fresh(row: dict, field: dict, sub: str, keys: list[str], now: float) -> bool:
    """Every key already has an unexpired answer (a name, or "looked up, none")."""
    return all((_CACHE.get(_cache_key(row, field, sub, k)) or (0.0, None))[0] > now
               for k in keys)


def _remember(row: dict, field: dict, sub: str, keys: list[str], names: dict[str, str | None],
              now: float, ttl: float) -> None:
    _prune(now)
    for key in keys:
        _CACHE[_cache_key(row, field, sub, key)] = (now + ttl, names.get(key))


async def _lookup(store: Any, row: dict, field: dict, query: str, keys: list[str],
                  token: str | None, sub: str, sem: asyncio.Semaphore) -> None:
    """Resolve ``keys`` through one ``choices`` read (``query``); fills the cache."""
    from services.runtime.tools.mcp_options import MAX_OPTIONS

    from ._approval_options import MAX_QUERY_LEN, choices

    started = time.perf_counter()
    outcome = "error"
    now = _clock()
    try:
        async with sem:
            found = await asyncio.wait_for(
                choices(store, row, str(field.get("name") or ""), query=query[:MAX_QUERY_LEN],
                        token=token, sub=sub, limit=MAX_OPTIONS),
                timeout=LOOKUP_TIMEOUT_S)
        items = found.get("items") or []
        if not query:  # the suggestions' names: only items the run marked as suggested
            items = [i for i in items if i.get("suggested") is True]
        if not items and found.get("reason"):
            _remember(row, field, sub, keys, {}, now, NEGATIVE_TTL_S)
            return  # the source could not be read: no names
        by_value = {str(i.get("value")): i.get("label") for i in items}
        names: dict[str, str | None] = {}
        for key in keys:
            label = by_value.get(key)
            label = label.strip() if isinstance(label, str) else None
            names[key] = label if label and label != key else None
        _remember(row, field, sub, keys, names, now, CACHE_TTL_S)
        outcome = "hit" if any(names.values()) else "miss"
    except asyncio.TimeoutError:
        outcome = "timeout"
        _remember(row, field, sub, keys, {}, now, NEGATIVE_TTL_S)
    except asyncio.CancelledError:
        outcome = "timeout"  # the whole call ran out of time (TOTAL_TIMEOUT_S)
        raise
    except Exception as exc:  # noqa: BLE001 - a name is decoration: whatever one read does
        # (refused input, bad source, network), the approvals list must still answer 200
        logger.warning("approval label lookup failed: %s", type(exc).__name__)
        _remember(row, field, sub, keys, {}, now, NEGATIVE_TTL_S)
    finally:
        LABEL_LOOKUP_SECONDS.observe(time.perf_counter() - started)
        LABEL_LOOKUP_TOTAL.labels(outcome).inc()


def _plan(rows: Iterable[dict], sub: str, now: float
          ) -> tuple[list[tuple[dict, dict, str, list[str]]], list[tuple[dict, dict, list[str]]]]:
    """``(reads to run, inputs to fill)``. Per input one ``query=""`` read (the suggested
    values' names) and one per prefilled value. Reads whose answer is cached are not run
    (counted ``cache``) and do not use a slot; the rest are capped at :data:`MAX_LOOKUPS`
    (extras counted ``skipped``)."""
    reads: list[tuple[dict, dict, str, list[str]]] = []
    fills: list[tuple[dict, dict, list[str]]] = []
    for row in rows:
        if row.get("status") != "pending":
            continue
        for field in row.get("editable_inputs") or []:
            if not isinstance(field, dict) or not field.get("has_options"):
                continue
            if field.get("has_source") is False:  # #2760: free text with suggestions — no names to find
                continue
            prefilled, suggested = _values_of(field)
            # a prefilled value that is also suggested gets its name from the suggestions' read:
            # a second read for it would only spend the call's budget (#2672: a card prefilling
            # its single suggestion on every picker ran out of TOTAL_TIMEOUT_S, names left codes)
            wanted = ([("", suggested)] if suggested else []) + [
                (v, [v]) for v in prefilled if v not in suggested]
            for query, keys in wanted:
                if _fresh(row, field, sub, keys, now):
                    LABEL_LOOKUP_TOTAL.labels("cache").inc()
                else:
                    reads.append((row, field, query, keys))
            fills.append((row, field, suggested + [v for v in prefilled if v not in suggested]))
    if len(reads) > MAX_LOOKUPS:
        LABEL_LOOKUP_TOTAL.labels("skipped").inc(len(reads) - MAX_LOOKUPS)
    return reads[:MAX_LOOKUPS], fills


async def attach_labels(store: Any, rows: list[dict], *, token: str | None, sub: str
                        ) -> list[dict]:
    """Add ``labels`` (``{value: name}``) to each pending row's picker inputs. Never raises
    for a lookup problem; a key without a verified name is simply absent. The reads of the
    call share one :class:`ReadMemo`: the pickers a card repeats per shop read the same card
    definition and the same options source once (#3081)."""
    reads, fills = _plan(rows, sub, _clock())
    if reads:
        memo = ReadMemo()
        try:
            with using(memo):  # the tasks below copy this context
                sem = asyncio.Semaphore(CONCURRENCY)
                tasks = [asyncio.ensure_future(
                    _lookup(store, row, field, query, keys, token, sub, sem))
                    for row, field, query, keys in reads]
                _done, pending = await asyncio.wait(tasks, timeout=TOTAL_TIMEOUT_S)
                for task in pending:  # out of time: what is not answered stays codes
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
        finally:
            await memo.close()
    now = _clock()
    for row, field, keys in fills:
        for key in keys:
            cached = _CACHE.get(_cache_key(row, field, sub, key))
            if cached and cached[0] > now and cached[1]:
                field.setdefault("labels", {})[key] = cached[1]
    return rows


async def card_labels(store: Any, approval: dict, *, token: str | None, sub: str
                      ) -> dict[str, dict[str, str]]:
    """``{input name: {value: name}}`` of ONE approval (a pending one; any other gives ``{}``).
    The card's inputs are built the way ``GET /approvals`` builds them, so a name is looked up
    for exactly the values the card shows."""
    from ._approval_options import with_editable_inputs

    rows = await asyncio.to_thread(with_editable_inputs, store, [dict(approval)])
    rows = await attach_labels(store, rows, token=token, sub=sub)
    return {str(f["name"]): f["labels"] for f in rows[0].get("editable_inputs") or []
            if f.get("labels")}


__all__ = ["attach_labels", "card_labels"]
