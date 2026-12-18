"""What the ticket rows learn beyond the ledger: the stored Jira status, the Monitor, the reason
of an "unconcluded" ticket and the time the digital worker took (spec insights-ticket-dashboard §Design 9a,
9c, 9d, 10; R-16, R-17, R-19, R-20, R-21).

Harness component: **Observability** (one more set of facts per ticket row) over **Tool** (the Jira
read of ``insights_tickets_jira``, run in the background and stored by ``insights_jira_store``).
Own file to keep ``insights_tickets`` under its 500-LOC budget.

Rows stay the ONE source of every number (R-5): :func:`enrich` adds fields to the ticket rows of
the screen, :func:`select` keeps the rows of one cell of the four metrics below, and the blocks of
the summary (:func:`blocks`, :func:`reasons`) count with that same :func:`select` — never a second
count. Nothing here names a process, a step, a Jira status or a Monitor: the skills come from the
department's ``insights.transitions`` / ``intake`` blocks, the values from the data.

* ``monitor``     value = the Monitor's name, :data:`NO_MONITOR` = none yet; ``<monitor>|<state>``
  = the tickets of that Monitor in one status group of the bar;
* ``jira_status`` value = a Jira status text, :data:`UNREAD` = the status could not be read;
* ``timing``      value = :data:`TIMING_TOTAL` (a ticket the digital worker moved) or a status name (a
  ticket the digital worker moved to that status);
* ``reason``      value = one of ``insights_tickets_read.REASONS`` (the "unconcluded" group).

Jira failing never fails the screen: every ticket of a failed read is "unread" (R-17).
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Mapping

from . import insights_jira_store as jstore
from . import insights_tickets_jira as jira
from . import insights_tickets_read as rd
from . import insights_tickets_timing as tm
from .insights_tickets_period import TZ

logger = logging.getLogger("agentos.runtime.insights_tickets_enrich")

Ticket = tuple[str, str]

METRICS = ("monitor", "jira_status", "timing", "reason")
#: The public keys of a row this module adds (``insights_tickets.ITEM_KEYS`` appends them).
ITEM_KEYS = ("jira_status", "jira_error", "jira_read_at", "moved_by_worker", "total_seconds",
             "last_status", "waiting_seconds", "moves")
NO_MONITOR = "__none__"
UNREAD = "__unread__"
TIMING_TOTAL = "total"
STATE_SEP = "|"
#: ``jira_error`` of a ticket whose whole read raised, and of one the read did not answer for.
READ_FAILED = "read_failed"
NOT_READ = "not_read"
#: Metrics whose cell depends on the enriched fields: the rows are enriched BEFORE they are kept.
NEEDS_READ = frozenset({"jira_status", "timing"})
#: The role of the department's ``insights`` block each metric needs.
_ROLE = {"monitor": "intake", "jira_status": "intake", "timing": "transitions",
         "reason": "conclude"}


def _key(row: Mapping[str, Any]) -> Ticket:
    return (row["tenant_id"], str(row["ticket_key"]))


def _states() -> tuple[str, ...]:
    from .insights_tickets import STATUS_IDS   # lazy: that module imports this one

    return STATUS_IDS


def missing(metric: str, cfg: Any) -> bool:
    """``metric`` is one of ours and the department did not declare the role it reads."""
    role = _ROLE.get(metric)
    return role is not None and not (cfg is not None and getattr(cfg, role, None))


# ── the cells ────────────────────────────────────────────────────────────────

def split_monitor(value: str) -> tuple[str | None, str | None]:
    """``(monitor, state)`` of a ``monitor`` value: ``None`` monitor = :data:`NO_MONITOR`; the
    state is the part after the LAST ``|`` when it names a status group, else there is none (a
    Monitor's own name may hold a ``|``)."""
    head, sep, tail = value.rpartition(STATE_SEP)
    name, state = (head, tail) if sep and tail in _states() else (value, None)
    return (None if name == NO_MONITOR else name), state


def valid(metric: str, value: str) -> bool:
    """Whether ``value`` can be a cell of ``metric`` (the value rule of ``check_value``)."""
    if metric == "reason":
        return value in rd.REASONS
    if metric == "monitor":
        name, _ = split_monitor(value)
        return name is None or bool(name)
    return bool(value)


def select(rows: list[dict[str, Any]], metric: str, value: str) -> list[dict[str, Any]]:
    """The rows of one cell of ``metric``; every number of the new summary blocks is ``len`` of
    this."""
    if metric == "monitor":
        name, state = split_monitor(value)
        kept = [r for r in rows if r.get("monitor") == name]
        return kept if state is None else [r for r in kept if r["state"] == state]
    if metric == "jira_status":
        if value == UNREAD:
            return [r for r in rows if r.get("jira_status") is None]
        return [r for r in rows if r.get("jira_status") == value]
    if metric == "timing":
        if value == TIMING_TOTAL:
            return [r for r in rows if r.get("moved_by_worker")]
        return [r for r in rows if any(m["status"] == value for m in r.get("moves") or ())]
    if metric == "reason":
        return [r for r in rows if r.get("reason") == value]
    raise ValueError(f"not an enrich metric: {metric!r}")


# ── the facts ────────────────────────────────────────────────────────────────

def _iso(value: Any) -> Any:
    return value.isoformat() if isinstance(value, datetime) else value


def _received(row: Mapping[str, Any]) -> datetime:
    """The first sighting of a ticket (``at``) as an aware time (a naive one is Vietnam time)."""
    at = datetime.fromisoformat(str(row["at"]))
    return at if at.tzinfo else at.replace(tzinfo=TZ)


def _read(store: Any, cfg: Any, tickets: list[Ticket], now: datetime
          ) -> dict[Ticket, jira.JiraStatus]:
    """The stored Jira status of every ticket (spec §Design 10: the screen never calls Jira, a
    background refresh keeps the table current). A ticket with no row gets no answer ("unread");
    a read that raises degrades to "unread" for all of them (the other blocks must still answer,
    R-17): logged, counted, never silent."""
    if cfg is None or cfg.intake is None or not tickets:
        return {}
    try:
        return jstore.load(store, tickets)
    except Exception:  # noqa: BLE001 - see above: degrade to a state a person can read
        logger.exception("insights jira status read failed (%d tickets)", len(tickets))
        jira.TOTAL.labels("error").inc(len(tickets))
        return {t: jira.JiraStatus(None, now.isoformat(), READ_FAILED) for t in tickets}


def _timings(store: Any, cfg: Any, rows: list[Mapping[str, Any]]) -> dict[Ticket, dict[str, Any]]:
    role = cfg.transitions if cfg is not None else None
    if role is None or not rows:
        return {}
    first: dict[Ticket, Mapping[str, Any]] = {}
    for row in rows:
        first.setdefault(_key(row), row)
    asked = [{"tenant_id": t, "item_key": k, "received_at": _received(r)}
             for (t, k), r in first.items()]
    return tm.timing_rows(store, tickets=asked, write_skill=role.write_skill,
                          list_skill=role.list_skill, write_tool=role.write_tool,
                          list_tool=role.list_tool)


def _merged(row: dict[str, Any], st: jira.JiraStatus | None, t: Mapping[str, Any] | None
            ) -> dict[str, Any]:
    t = t or {}
    return {**row,
            "jira_status": st.status if st else None,
            "jira_error": (st.error if st else NOT_READ),
            "jira_read_at": st.read_at if st else None,
            "moved_by_worker": bool(t.get("moved_by_worker")),
            "total_seconds": t.get("total_seconds"), "last_status": t.get("last_status"),
            "waiting_seconds": t.get("waiting_seconds"),
            "moves": [{"status": m["status"], "at": _iso(m["at"]), "seconds": m["seconds"]}
                      for m in t.get("moves") or ()]}


def enrich(store: Any, dept: Any, groups: Mapping[str, list[dict[str, Any]]], now: datetime
           ) -> dict[str, list[dict[str, Any]]]:
    """``groups`` (name → ticket rows, e.g. the two periods) with the Jira status and the timing
    fields added to every row. ONE Jira read and ONE timing read cover every group."""
    cfg = dept.config
    rows = [r for g in groups.values() for r in g]
    tickets = sorted({_key(r) for r in rows})
    statuses = _read(store, cfg, tickets, now)
    timings = _timings(store, cfg, rows)
    return {name: [_merged(r, statuses.get(_key(r)), timings.get(_key(r))) for r in g]
            for name, g in groups.items()}


def enrich_rows(store: Any, dept: Any, rows: list[dict[str, Any]], now: datetime
                ) -> list[dict[str, Any]]:
    """:func:`enrich` for one list of rows."""
    return enrich(store, dept, {"rows": rows}, now)["rows"]


# ── the blocks of the summary ────────────────────────────────────────────────

def reasons(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """``status.reasons``: how many "unconcluded" tickets each reason holds (they add up)."""
    return [{"id": r, "count": len(select(rows, "reason", r))} for r in rd.REASONS]


def _monitor_groups(rows: list[dict[str, Any]], states: tuple[str, ...]) -> list[dict[str, Any]]:
    out = []
    for name in {r.get("monitor") for r in rows}:
        who = NO_MONITOR if name is None else name
        out.append({"monitor": name, "total": len(select(rows, "monitor", who)),
                    "groups": {s: len(select(rows, "monitor", f"{who}{STATE_SEP}{s}"))
                               for s in states}})
    return sorted(out, key=lambda e: (e["monitor"] is None, -e["total"], e["monitor"] or ""))


def _jira_groups(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """The tickets by Jira status; ``read_at`` = the OLDEST read the numbers rest on."""
    reads = [r["jira_read_at"] for r in rows if r.get("jira_read_at")]
    groups = [{"status": s, "count": len(select(rows, "jira_status", s))}
              for s in {r["jira_status"] for r in rows if r.get("jira_status")}]
    groups.sort(key=lambda g: (-g["count"], g["status"]))
    return {"read_at": min(reads) if reads else None, "groups": groups,
            "unread": len(select(rows, "jira_status", UNREAD))}


def blocks(rows: list[dict[str, Any]], cfg: Any) -> dict[str, Any]:
    """``monitors`` / ``jira_status`` / ``timing`` of the summary, from the enriched rows of the
    current period. ``timing`` is ``None`` when the department declares no ``transitions``; a
    Monitor's ``groups`` are empty when it declares no conclusion (no status group to split by)."""
    return {"monitors": _monitor_groups(rows, _states() if cfg.conclude else ()),
            "jira_status": _jira_groups(rows),
            "timing": tm.summarize(rows) if cfg.transitions else None}


__all__ = ["ITEM_KEYS", "METRICS", "NEEDS_READ", "NO_MONITOR", "STATE_SEP", "TIMING_TOTAL",
           "UNREAD", "blocks", "enrich", "enrich_rows", "missing", "reasons", "select",
           "split_monitor", "valid"]
