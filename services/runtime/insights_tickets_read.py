"""The batched reads behind the ticket dashboard (spec insights-ticket-dashboard §Design 1b, 2):
they run the statements of ``insights_tickets_sql`` and join their rows in Python.

Own file to keep ``insights_tickets`` under its 500-LOC budget. A ticket row is built from
small statements joined by ``(tenant_id, item_key)`` — seen, creation time, tree (+ the "hold"
value of its conclusion runs), newest intake run, its fields, Monitor, failures — never one big
statement (#3313: the planner misestimated the CTE joins and the one statement ran > 100 s on CI
data). Titles are read for the screen only and are never logged.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Iterable

from . import insights_tickets_sql as q
from .insights_tickets_period import TZ

Ticket = tuple[str, str]


def fetch(store: Any, sql: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    from .workers.membership import fetch_rows

    return fetch_rows(store, sql, params)


def terminal() -> list[str]:
    """The terminal ``runs.status`` set — the ONE list ``Store.set_run_status`` uses."""
    from .store import _RUN_TERMINAL_STATUSES

    return list(_RUN_TERMINAL_STATUSES)


def domains_of(store: Any, rows: list[dict], wf_key: str, run_key: str) -> dict[str, str]:
    """``{workflow id: domain}`` (lower-case, ``""`` = unknown) of the processes ``rows`` name:
    ``workflows.domain``, blank ⇒ the pinned definition's (``_approval_scope.domains_of_runs``,
    one sample run per process — ``row[run_key]`` — so the batch costs one statement + one load
    per blank process). The ONE rule that tells which department a process belongs to, for the
    ticket dashboard (:func:`in_department`) and the platform summary alike."""
    wf_ids = sorted({str(r[wf_key]) for r in rows if r.get(wf_key)})
    if not wf_ids:
        return {}
    domains = {r["id"]: r["domain"] for r in fetch(store, q.WORKFLOW_DOMAINS_SQL, {"ids": wf_ids})}
    blank = {wf: next((r[run_key] for r in rows if r.get(wf_key) == wf and r.get(run_key)), None)
             for wf in wf_ids if not domains.get(wf)}
    if any(blank.values()):
        from services.api._approval_scope import domains_of_runs

        by_run = domains_of_runs(store, [r for r in blank.values() if r])
        domains.update({wf: by_run.get(run, "") for wf, run in blank.items() if run})
    return {wf: domains.get(wf, "") for wf in wf_ids}


def in_department(store: Any, department: str, rows: list[dict], wf_key: str, run_key: str
                  ) -> list[dict]:
    """The ``rows`` whose process belongs to ``department`` (:func:`domains_of`). A process whose
    department cannot be told belongs to NO department's dashboard — an admin's included
    (§Design 1b)."""
    domains = domains_of(store, rows, wf_key, run_key)
    if not domains:
        return []
    return [r for r in rows if domains.get(str(r.get(wf_key)), "") == department]


def _by_ticket(rows: Iterable[dict]) -> dict[Ticket, dict]:
    return {(r["tenant_id"], str(r["item_key"])): r for r in rows}


def _named(tickets: Iterable[Ticket]) -> dict[str, list[str]]:
    tickets = list(tickets)
    return {"tenant_ids": [t for t, _ in tickets], "keys": [k for _, k in tickets]}


#: Why a ticket has no conclusion, in the order they are told (spec §Design 9c, R-19). They add up
#: to the "unconcluded" group of the status bar; every other group has no reason.
REASONS = ("asking_requester", "no_handoff", "no_conclusion_run", "other")
_FALSE_WORDS = frozenset({"", "false", "0", "no", "none", "null"})


def truthy(value: Any) -> bool:
    """A stored "hold" flag: JSON ``true``, a non-zero number, a non-empty list / object, or a
    text that is not empty or a "false"-like word. Missing (``None``) is not held."""
    if isinstance(value, str):
        return value.strip().lower() not in _FALSE_WORDS
    return bool(value)


def unconcluded_reason(row: dict[str, Any]) -> str:
    """The reason of a ticket of the "unconcluded" group, from the facts :func:`ticket_reads`
    attaches, first match wins: the newest conclusion run only asked the requester back; no
    process was handed the ticket (its tree holds no run but the intake); work ran but no
    conclusion run exists; anything else."""
    if row.get("asking"):
        return "asking_requester"
    if not row.get("has_other"):
        return "no_handoff"
    if not row.get("has_conclude"):
        return "no_conclusion_run"
    return "other"


def parse_created(raw: Any) -> datetime | None:
    """A ticket's creation time as read from the ticket (ISO 8601; no offset ⇒ Vietnam time);
    unreadable ⇒ ``None`` (the ticket is then dated by its first sighting)."""
    try:
        at = datetime.fromisoformat(str(raw).strip())
    except ValueError:
        return None
    return at if at.tzinfo else at.replace(tzinfo=TZ)


def _read_values(store: Any, sql: str, params: dict[str, Any], field: str,
                 tickets: list[Ticket]) -> dict[Ticket, str]:
    """``{ticket: value}`` of the ticket-read skill's output field ``params[field]`` (``sql`` picks
    the first or the newest read that held it); tickets with none are absent."""
    p = {**{k: params[k] for k in ("read_skill", "key_param", "start", field)}, **_named(tickets)}
    return {t: str(r["value"]) for t, r in _by_ticket(fetch(store, sql, p)).items()}


def _created(store: Any, params: dict[str, Any], tickets: list[Ticket]) -> dict[Ticket, datetime]:
    got = _read_values(store, q.CREATED_SQL, params, "created_field", tickets)
    return {t: at for t, raw in got.items() if (at := parse_created(raw)) is not None}


def _tree_facts(store: Any, params: dict[str, Any], tickets: list[Ticket]) -> dict[Ticket, dict]:
    """What the tree of runs of each ticket says: ``running``; ``concluded`` = a succeeded run of
    the conclusion workflow that did NOT only ask the requester back (its "hold" value, when the
    department declares one, is not truthy); ``asking`` = the newest such run did; ``has_other`` /
    ``has_conclude`` = a run beyond the intake / of the conclusion workflow at all."""
    tree = _by_ticket(fetch(store, q.TREE_SQL, {**params, **_named(tickets)}))
    run_ids = sorted({rid for t in tree.values() for rid in t.get("conclude_runs") or []})
    held: dict[str, bool] = {}
    if run_ids and params.get("hold_path"):
        held = {str(r["run_id"]): truthy(r["hold"]) for r in fetch(store, q.HOLD_SQL, {
            "hold_path": params["hold_path"], "hold_path_out": params["hold_path_out"],
            "run_ids": run_ids})}
    out: dict[Ticket, dict] = {}
    for ticket, t in tree.items():
        flags = [held.get(rid, False) for rid in t.get("conclude_runs") or []]   # oldest first
        out[ticket] = {"running": bool(t.get("running")),
                       "concluded": any(not h for h in flags), "asking": bool(flags) and flags[-1],
                       "has_other": bool(t.get("has_other")),
                       "has_conclude": bool(t.get("has_conclude"))}
    return out


def _newest_intake(store: Any, intake: str, tickets: list[Ticket]) -> dict[Ticket, str]:
    """``{ticket: run_id}`` of the newest intake run (``outputs_json`` not read)."""
    params = {"intake": intake, "completed": list(q.COMPLETED), **_named(tickets)}
    return {t: str(r["run_id"]) for t, r in
            _by_ticket(fetch(store, q.NEWEST_INTAKE_SQL, params)).items()}


def _intake_fields(store: Any, run_ids: Iterable[str], fields: dict[str, Any]
                   ) -> dict[str, dict]:
    """``{run_id: {title, request_type}}`` read for ``run_ids`` only."""
    ids = sorted(set(run_ids))
    if not ids:
        return {}
    return {str(r["run_id"]): r for r in fetch(store, q.INTAKE_FIELDS_SQL,
                                               {**fields, "run_ids": ids})}


def ticket_reads(store: Any, params: dict[str, Any]) -> list[dict[str, Any]]:
    """One raw row per ticket of the period (newest first sighting first): its first sighting, the
    newest intake run (+ its title and request-type frame), what its tree of runs says and its
    failure rows. A ticket belongs to the period by its first sighting in ``[start, end)``, or —
    when ``created_field`` is set — by the creation time read from the ticket (§Design 9a; a ticket
    whose creation time cannot be read keeps its first sighting and is flagged ``created_unknown``).
    ``params``: ``intake``, ``conclude``, ``tenants``, ``start``, ``end``, ``terminal``,
    ``title_path*``, ``type_path*``, ``type_field``, ``hold_path*``, and — to date by creation —
    ``read_skill``, ``key_param``, ``created_field`` (+ ``monitor_field`` for the Monitor)."""
    dated = bool(params.get("created_field"))
    seen = fetch(store, q.SEEN_SQL, {**params, "seen_end": None if dated else params["end"]})
    created: dict[Ticket, datetime] = {}
    if dated and seen:
        created = _created(store, params, [_ticket_of(r) for r in seen])
        seen = [r for r in seen if _in_period(r, created.get(_ticket_of(r)), params)]
    if not seen:
        return []
    tickets = [_ticket_of(r) for r in seen]
    tree = _tree_facts(store, params, tickets)
    newest = _newest_intake(store, params["intake"], tickets)
    fields = _intake_fields(store, newest.values(), {
        k: params[k] for k in ("title_path", "title_path_out", "type_path", "type_path_out",
                               "type_field")})
    fails = _by_ticket(fetch(store, q.FAILURES_SQL, _named(tickets)))
    monitors = (_read_values(store, q.MONITOR_SQL, params, "monitor_field", tickets)
                if dated and params.get("monitor_field") else {})
    out = []
    for row, ticket in zip(seen, tickets):
        run_id = newest.get(ticket)
        x, f = fields.get(run_id or "", {}), fails.get(ticket, {})
        t = tree.get(ticket, {})
        out.append({**row, "intake_run_id": run_id, "title": x.get("title"),
                    "request_type": x.get("request_type"),
                    **{k: t.get(k, False) for k in ("running", "concluded", "asking", "has_other",
                                                    "has_conclude")},
                    "created_at": created.get(ticket),
                    "created_unknown": dated and ticket not in created,
                    "monitor": monitors.get(ticket),
                    **{k: f.get(k) for k in ("last_failure_status", "open_kind", "open_code",
                                             "open_step", "open_run_id", "open_workflow_name")}})
    return out


def _ticket_of(row: dict[str, Any]) -> Ticket:
    return (row["tenant_id"], str(row["item_key"]))


def _in_period(row: dict[str, Any], created: datetime | None, params: dict[str, Any]) -> bool:
    """A ticket is in the period by its creation time, else by its first sighting (which is at or
    after ``start`` already — :data:`q.SEEN_SQL` with no ``seen_end``)."""
    if created is not None:
        return params["start"] <= created < params["end"]
    return row["received_at"] < params["end"]


def titles(store: Any, intake: Any, pairs: Iterable[Ticket]) -> dict[Ticket, str | None]:
    """``{(tenant, key): title}`` of named tickets (an approval's ticket may have arrived outside
    the period): the newest intake run of each picked first, then the one field read for those
    runs. ``intake`` = ``schema.IntakeRole`` or ``None`` (not configured ⇒ no titles)."""
    tickets = sorted(set(pairs))
    if intake is None or not tickets:
        return {}
    newest = _newest_intake(store, intake.workflow, tickets)
    fields = _intake_fields(store, newest.values(), {
        **q.path_params("title", (intake.ticket_step, intake.title_field)),
        **q.path_params("type", None), "type_field": None})
    out: dict[Ticket, str | None] = {}
    for ticket, run_id in newest.items():
        title = fields.get(run_id, {}).get("title")
        if isinstance(title, str):
            out[ticket] = title.strip() or None
    return out


__all__ = ["REASONS", "domains_of", "fetch", "in_department", "parse_created", "terminal",
           "ticket_reads", "titles", "truthy", "unconcluded_reason"]
