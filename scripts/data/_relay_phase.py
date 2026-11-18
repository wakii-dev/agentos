"""Executor of the relay transform phase (spec prod-data-relay R-12..R-17, issue #2276).

Runs the rules of ``_relay_transform`` (data) in ONE transaction after the tables are
loaded, proves the result from the TARGET state, and records it in the progress file.

* :func:`apply` — every step, then :func:`leftovers` (every changing step's WHERE and every
  rule's ``checks`` counted again inside the same transaction: a row left ⇒ rollback).
* :func:`run_phase` — the record is written BEFORE the commit with the transaction id
  (``pending``) and promoted after it. A connection lost in between is settled on the
  next attempt by ``pg_xact_status`` (:func:`resolve`): committed ⇒ the record stands and
  the phase is NOT run again (its delete counts are the ones ``--verify`` adds back).
* :func:`check_target` — ``--verify``: the same leftovers on the target, at the cutoff
  the phase used, and the options compared with the record.

Stdlib + ``psycopg.sql`` + the bundled modules only: runs inside the extracted bundle.
"""
from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

from psycopg import sql

import _mirror_catalog as cat
import _relay_bundle as rb
from _mirror_copy import MirrorError
from mirror_config import ConfigError

_SET_CUTOFF = "SELECT set_config('relay.cutoff', COALESCE(%s, now()::text), true)"


def _frag(part) -> sql.Composable:
    return part if isinstance(part, sql.Composable) else sql.SQL(part)


def statement(step) -> sql.Composed:
    table = cat.ident(*step.table.split(".", 1))
    if step.action == "count":
        return sql.SQL("SELECT count(*) FROM ONLY {} WHERE {}").format(table,
                                                                     _frag(step.where))
    if step.action == "delete":
        return sql.SQL("DELETE FROM ONLY {} WHERE {}").format(table, _frag(step.where))
    query = sql.SQL("UPDATE ONLY {} SET {} WHERE {}").format(table, _frag(step.set),
                                                            _frag(step.where))
    return query + sql.SQL(" RETURNING {}").format(sql.Identifier(step.returning)) \
        if step.returning else query


def params(step) -> list:
    return [*step.set_params, *step.params]


def _missing(step, bundled) -> list[str]:
    return [t for t in (step.table, *step.needs) if t not in bundled]


def _steps(rules, bundled):
    """``(step id, step, missing tables)`` in execution order."""
    for rule in rules:
        for n, step in enumerate(rule.steps, 1):
            yield f"{rule.id}.{n}", step, _missing(step, bundled)


def print_plan(rules, db: dict, opts) -> None:
    """``--plan`` / before ``--apply``: the options, every rule, step and check, and the
    bound the manifest gives (a step changes at most the rows the bundle has)."""
    rows = {t["table"]: t["rows"] for t in db["tables"]}
    print(f"transform: {len(rules)} rule(s), after the tables load, one transaction")
    for source, target in opts.map_hosts:
        print(f"  --map-host {source} → {target}")
    for host in opts.source_only_hosts:
        print(f"  --source-only-host {host}")
    for rule in rules:
        print(f"  {rule.id} {rule.title}" + (f" — {rule.empty}" if not rule.steps else ""))
        if rule.id == "T5":
            for name, reason in sorted((db.get("excluded") or {}).items()):
                if tuple(name.split(".", 1)) in cat.RELAY_EXCLUDED:
                    print(f"    NOT CARRIED {name} — {reason}")
        for sid, step, missing in _steps([rule], rows):
            bound = (f"skipped: {', '.join(missing)} not in the bundle" if missing
                     else "reported, changes nothing" if step.action == "count"
                     else f"up to {rows[step.table]} row(s) in the bundle")
            print(f"    {sid} {step.action.upper()} {step.table} — {step.note} ({bound})")
        for check in rule.checks:
            print(f"    {rule.id} CHECK {check.table} — {check.note}: must be 0, else the "
                  "phase rolls back")


def leftovers(conn, rules, bundled) -> list[str]:
    """What the phase should have changed and did not: every update/delete step's WHERE
    and every rule check, counted (must all be 0). Read-only."""
    out = []
    for rule in rules:
        for sid, step, missing in _steps([rule], bundled):
            if missing or step.action == "count":
                continue
            n = conn.execute(statement(replace(step, action="count")), list(step.params))
            if n := int(n.fetchone()[0]):
                out.append(f"{sid} {step.table}: {n} row(s) still match — {step.note}")
        for check in rule.checks:
            if _missing(check, bundled):
                continue
            n = int(conn.execute(statement(check), list(check.params)).fetchone()[0])
            if n:
                out.append(f"{rule.id} check {check.table}: {n} row(s) — {check.note}")
    return out


def apply(conn, rules, bundled: set[str], before_commit=None) -> dict:
    """Run every step in ONE transaction; ``{"steps": {id: rows changed}, "counted":
    {id: rows a count step saw}, "listed": {id: [returned values]}, "deleted": {table: n},
    "cutoff", "xid"}``. Rolled back when :func:`leftovers` finds a row;
    ``before_commit(result)`` runs last inside the transaction."""
    todo = list(_steps(rules, bundled))
    steps: dict[str, int] = {}
    counted: dict[str, int] = {}
    listed: dict[str, list] = {}
    deleted: dict[str, int] = {}
    result = {"steps": steps, "counted": counted, "listed": listed, "deleted": deleted}
    if not any(not missing for _, _, missing in todo):
        return result
    with conn.transaction():
        conn.execute("SET LOCAL session_replication_role = replica")
        conn.execute("SET LOCAL statement_timeout = 0")
        conn.execute("SET LOCAL work_mem = '256MB'")  # T1's key set: one hashed subplan
        result["cutoff"] = str(conn.execute(_SET_CUTOFF, [None]).fetchone()[0])
        for sid, step, missing in todo:
            if missing:
                continue
            query = statement(step)
            if step.action == "count":
                counted[sid] = int(conn.execute(query, params(step)).fetchone()[0])
                continue
            cur = conn.execute(query, params(step))
            changed = last = int(cur.rowcount)
            if step.returning:
                listed[sid] = sorted(row[0] for row in cur.fetchall())
            while step.repeat and last:
                last = int(conn.execute(query, params(step)).rowcount)
                changed += last
            steps[sid] = changed
            if step.action == "delete":
                deleted[step.table] = deleted.get(step.table, 0) + changed
        left = leftovers(conn, rules, bundled)
        if left:
            raise MirrorError("transform phase rolled back — rows it should have changed "
                              f"remain: {'; '.join(left)}")
        result["xid"] = str(conn.execute("SELECT pg_current_xact_id()::text").fetchone()[0])
        if before_commit:
            before_commit(result)
    return result


# ── the progress record ──────────────────────────────────────────────────────

def load_progress(path: Path) -> dict:
    """The import's progress file (beside the bundle): tables done + the transform phase."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"tables": {}}


def save_progress(path: Path, progress: dict) -> None:
    tmp = path.with_suffix(".tmp")
    with rb.open_private(tmp) as fh:
        fh.write(json.dumps(progress, indent=1, sort_keys=True).encode("utf-8"))
    tmp.replace(path)


def resolve(conn, progress: dict) -> dict | None:
    """The transform record that holds on the target: ``done``, or ``pending`` whose
    transaction committed (``pg_xact_status``); aborted ⇒ ``None``. A transaction still
    in progress, or one the target no longer knows, is a loud stop."""
    record = progress.get("transform") or None
    if not record or record.get("done"):
        return record
    xid = record.get("xid")
    status = conn.execute("SELECT pg_xact_status(%s::xid8)", [xid]).fetchone()[0] \
        if xid else "aborted"
    if status == "committed":
        return {**record, "done": True}
    if status == "aborted":
        return None
    raise MirrorError(f"the transform transaction {xid} is "
                      + ("still in progress on the target — wait for it, then run again"
                         if status == "in progress" else
                         "unknown to the target — run --verify and decide"))


def check_resume(progress_path: Path, opts, tables: list[dict] = ()) -> None:
    """``--skip-done``: refused BEFORE any write when the phase was recorded (done or
    pending) with other ``--map-host`` / ``--source-only-host`` values, or when a table of
    ``tables`` would be loaded again after it (its rows would stay untransformed)."""
    progress = load_progress(progress_path)
    record = progress.get("transform") or {}
    if not record:
        return
    if record.get("options") != opts.record():
        raise ConfigError("the transform phase ran earlier with other --map-host / "
                          "--source-only-host values — use the same ones, or drop "
                          "--skip-done to load and transform again")
    todo = [t["table"] for t in tables
            if not progress.get("tables", {}).get(t["table"], {}).get("done")]
    if todo:
        raise ConfigError(f"{len(todo)} table(s) ({', '.join(todo[:5])}) would be loaded "
                          "after the transform phase ran — drop --skip-done to load and "
                          "transform everything again")


def run_phase(conn, rules, db: dict, opts, progress_path: Path, *, skip_done: bool) -> None:
    """Apply the rules and record the result under ``transform`` in the progress file.
    A record that holds (:func:`resolve`) is not run again — after ``--skip-done``, or a
    retry of this very run whose commit went through; other options ⇒ :class:`ConfigError`."""
    progress = load_progress(progress_path)
    if skip_done:
        check_resume(progress_path, opts)
    earlier = resolve(conn, progress)
    if earlier and not progress["transform"].get("done"):  # its commit went through
        check_resume(progress_path, opts)
        progress["transform"] = earlier
        save_progress(progress_path, progress)
        print(f"transform: committed earlier (transaction {earlier['xid']}), recorded now")
        return
    if earlier and skip_done:
        print("transform: done earlier, skipped")
        return
    bundled = {t["table"] for t in db["tables"]}

    def pending(result: dict) -> None:
        progress["transform"] = {"done": False, "options": opts.record(), **result}
        save_progress(progress_path, progress)

    result = apply(conn, rules, bundled, before_commit=pending)
    for sid, step, missing in _steps(rules, bundled):
        print(f"  {sid} {step.action.upper()} {step.table} — {step.note}: "
              + (f"skipped ({', '.join(missing)} not in the bundle)" if missing
                 else f"{ {**result['steps'], **result['counted']}[sid]} row(s)"),
              flush=True)
        for value in result["listed"].get(sid, []):
            print(f"      {sid} {step.table} {step.returning} = {value}")
    progress["transform"] = {"done": True, "options": opts.record(), **result}
    save_progress(progress_path, progress)
    print(f"transform: {sum(result['steps'].values())} row(s) changed in "
          f"{len(result['steps'])} step(s)")


def check_target(conn, rules, db: dict, opts, record: dict | None) -> list[str]:
    """``--verify``: the transform's effect, proven from the target — :func:`leftovers` at
    the cutoff the phase used (now when there is no record), plus the options."""
    bundled = {t["table"] for t in db["tables"]}
    bad = []
    counted = [s for _, s, m in _steps(rules, bundled) if not m and s.action != "count"]
    checks = [c for r in rules for c in r.checks if not _missing(c, bundled)]
    if record and record.get("options") != opts.record():
        bad.append("transform: the phase ran with other --map-host / --source-only-host "
                   f"values ({record.get('options')}) — verify with the same ones")
    left = []
    if counted or checks:
        with conn.transaction(force_rollback=True):
            conn.execute("SET LOCAL statement_timeout = 0")
            conn.execute("SET LOCAL work_mem = '256MB'")
            conn.execute(_SET_CUTOFF, [(record or {}).get("cutoff")])
            left = leftovers(conn, rules, bundled)
    print(f"verify transform: {len(counted)} step(s) + {len(checks)} check(s) re-counted "
          "on the target, "
          f"{len(left)} with rows left" + ("" if record else " (no transform record: "
                                           "expiry measured at now())"))
    return bad + [f"transform {line}" for line in left]


def deleted_rows(record: dict | None) -> dict[str, int]:
    """``{table: rows the transform phase deleted}`` — ``--verify`` adds them back before
    comparing a table with the manifest count."""
    return dict((record or {}).get("deleted") or {})
