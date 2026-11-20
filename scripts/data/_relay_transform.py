"""Transform phase of the relay import (spec prod-data-relay R-12..R-16, issue #2276).

Decision (owner, 2026-11-18): the CI → prod migration converts everything ONCE, at
import; the app gets no runtime alias or compatibility layer and, once imported, the two
environments' data are independent. History (run outputs, audit events) is not rewritten.

Every transform is DATA (:class:`Rule` → :class:`Step`: table, action, SET, WHERE) run by
ONE executor (``_relay_phase.run_phase``) after the tables are loaded: one transaction,
``session_replication_role = replica`` (no user trigger and no FK action fires — the
dependants of a deleted row are handled by explicit steps), one line per step with the
rows it changed (a ``count`` step only reports), the counts recorded in the progress
file. Each step is idempotent (its WHERE no longer matches what it changed), and a
``--skip-done`` run that finds the phase recorded as done does not run it again. A step
runs only when the bundle carries its table and every table its WHERE reads (an
``--only`` bundle skips the others, visibly).

The proof is the TARGET state (``_relay_phase.leftovers``): every changing step's WHERE,
counted again, must be 0, and so must each rule's ``checks``; the phase re-counts them
before it commits (a row left rolls it back) and ``--verify`` re-counts them on the
target. "Expired" means before the phase's own ``now()`` (the ``relay.cutoff`` setting,
recorded), so a later re-count sees the same sessions.

Tables bound to the source environment's devices are not carried at all: they are left
out at EXPORT (``_mirror_catalog.RELAY_EXCLUDED``); T5 below only REFUSES an import whose
carried tables hold a foreign key into them (nothing is rewritten to make it fit).

Stdlib + the bundled modules only: runs inside the extracted bundle.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass

import _mirror_catalog as cat
from _mirror_copy import MirrorError
from mirror_config import ConfigError

#: RFC 1123 host name, lower case (the options are lower-cased before the match).
HOST_RE = re.compile(r"^(?=.{1,253}$)[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?"
                     r"(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*$")
#: ``updated_by`` of a row this phase changed (where the table has that column).
ACTOR = "system:data_migration"

# ── facts read from the application (file:line in the spec, §Design) ──────────
#: ``services/runtime/store.py`` ``_RUN_TERMINAL_STATUSES``; every other value of the
#: ``runs.status`` vocabulary (pending, running, awaiting_approval, awaiting_login) is a
#: run whose Temporal workflow stayed in the source environment.
RUN_TERMINAL = ["succeeded", "partially_failed", "failed", "cancelled", "degraded"]
RUN_CANCEL_REASON = ("Cancelled by the data migration: this run was in flight when the "
                     "data moved to this environment and its workflow history was not "
                     "carried. Start it again.")
#: ``services/runtime/run_waits.py`` ``RUN_ENDED_DECIDER`` — how the app marks an approval
#: closed because its run ended (the inbox drops the card on it).
RUN_ENDED_DECIDER = "system:run_ended"
#: ``services/runtime/store.py`` ``REAPED_ERROR_PREFIX``: a run the stale-run reaper
#: failed is NOT ended for its waits (``run_waits.run_has_ended``) — it may be parked on a
#: decision in the source Temporal, so its waits are as live as an in-flight run's.
REAPED_ERROR_PREFIX = "Run timed out — orphaned"

_IN_FLIGHT = "run_id IN (SELECT run_id FROM ONLY public.runs WHERE status <> ALL(%s))"
#: A run something can still wait on (``run_waits.run_has_ended`` negated).
_LIVE = ("run_id IN (SELECT run_id FROM ONLY public.runs WHERE status <> ALL(%s) "
         "OR COALESCE(error, '') LIKE %s)")
_LIVE_PARAMS = (RUN_TERMINAL, REAPED_ERROR_PREFIX + "%")
#: A run THIS phase cancelled (T3.4 writes the reason).
_CANCELLED_HERE = "run_id IN (SELECT run_id FROM ONLY public.runs WHERE error = %s)"
#: The phase's own ``now()`` (set per transaction by ``_relay_phase``);
#: unset ⇒ NULL ⇒ no session counts as expired (nothing is deleted by accident).
_CUTOFF = "NULLIF(current_setting('relay.cutoff', true), '')::timestamptz"
_EXPIRED = f"expires_at IS NOT NULL AND expires_at < {_CUTOFF}"
#: The host of ``base_url``: after ``scheme://`` and an optional ``userinfo@``, up to the
#: port / path / query / fragment. ``_URL_HOST`` captures it, ``_URL_HEAD`` what precedes.
_URL_HOST = r"^[a-zA-Z][a-zA-Z0-9+.-]*://(?:[^/?#@]*@)?([^/?#:]+)"
_URL_HEAD = r"^([a-zA-Z][a-zA-Z0-9+.-]*://(?:[^/?#@]*@)?)[^/?#:]+"
_HOST_OF = f"lower(substring(base_url from '{_URL_HOST}'))"


@dataclass(frozen=True)
class Step:
    """``UPDATE ONLY <table> SET <set> WHERE <where>`` / ``DELETE FROM ONLY <table> WHERE
    <where>`` / ``SELECT count(*) FROM ONLY <table> WHERE <where>`` (reported, changes
    nothing); ``set_params`` then ``params`` (the WHERE's). ``repeat``: run until 0 rows.
    The WHERE alone, counted after the phase, must be 0 (``_relay_phase.leftovers``)."""

    table: str                    # "schema.table"
    action: str                   # "update" | "delete" | "count"
    where: object                 # SQL text or a composed fragment
    note: str
    set: object = ""
    params: tuple = ()            # of the WHERE
    set_params: tuple = ()
    needs: tuple[str, ...] = ()   # other tables the WHERE reads
    repeat: bool = False
    returning: str = ""           # column whose values are printed, one line per row


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    steps: tuple[Step, ...]
    empty: str = ""               # what to print when the rule has no step
    checks: tuple[Step, ...] = ()  # ``count`` steps that must be 0 once the rule ran


@dataclass(frozen=True)
class Options:
    map_hosts: tuple[tuple[str, str], ...] = ()
    source_only_hosts: tuple[str, ...] = ()

    def record(self) -> dict:
        return {"map_hosts": [list(p) for p in self.map_hosts],
                "source_only_hosts": list(self.source_only_hosts)}


# ── options ──────────────────────────────────────────────────────────────────

def add_arguments(ap) -> None:
    ap.add_argument("--map-host", action="append", default=[], metavar="SOURCE=TARGET",
                    help="repeatable: mcp_servers.base_url host SOURCE becomes TARGET "
                         "(exact host; scheme, port and path kept)")
    ap.add_argument("--source-only-host", action="append", default=[], metavar="HOST",
                    help="repeatable: a host that exists in the source environment only — "
                         "an mcp_servers row still on it after --map-host is disabled")


def _host(raw: str, option: str) -> str:
    host = raw.strip().lower()
    if not HOST_RE.match(host):
        raise ConfigError(f"{option}: {raw!r} is not a host name")
    return host


def options(args) -> Options:
    """The validated ``--map-host`` / ``--source-only-host`` values (:class:`ConfigError`
    before anything connects)."""
    pairs: dict[str, str] = {}
    for raw in getattr(args, "map_host", None) or []:
        source, sep, target = raw.partition("=")
        if not sep or "=" in target:
            raise ConfigError(f"--map-host expects SOURCE=TARGET, got {raw!r}")
        source, target = _host(source, "--map-host"), _host(target, "--map-host")
        if source == target:
            raise ConfigError(f"--map-host {raw!r} maps a host to itself")
        if pairs.setdefault(source, target) != target:
            raise ConfigError(f"--map-host names {source} twice with different targets")
    chained = sorted(set(pairs) & set(pairs.values()))
    if chained:
        raise ConfigError(f"--map-host: {', '.join(chained)} is both a source and a target")
    only = tuple(dict.fromkeys(_host(h, "--source-only-host")
                               for h in getattr(args, "source_only_host", None) or []))
    targets = sorted(set(only) & set(pairs.values()))
    if targets:
        raise ConfigError(f"--source-only-host {', '.join(targets)} is a --map-host target")
    return Options(tuple(sorted(pairs.items())), only)


# ── the rules ────────────────────────────────────────────────────────────────

#: Columns naming a session key (no table has an FK to ``sessions``).
SESSION_KEY_COLUMNS = (("public.session_worker_binding", "session_key"),
                       ("public.skill_recordings", "session_ref"),
                       ("public.workflow_session_bindings", "session_key"),
                       ("public.sessions", "supersedes_session_key"))
#: JSON a future run reads session keys from: definitions, versions, drafts, saved inputs,
#: skill version specs, worker config (``session_requirements.collect_session_keys`` reads any
#: ``session_ref`` / ``auth_key`` / ``*_session_key(s)`` field of a definition + inputs).
#: Matched by ANY string value equal to the key — wider than those field names, so a
#: session is kept rather than lost. Run history is not here: a finished run never reads
#: a session again.
SESSION_KEY_JSON = (("public.workflows", "definition_json"),
                    ("public.workflow_versions", "definition_json"),
                    ("public.workflow_drafts", "definition_json"),
                    ("public.workflow_schedules", "default_inputs"),
                    ("public.workflow_param_sets", "rows"),
                    ("public.skill_versions", "spec_json"), ("public.workers", "config_json"))
_JSON_STRINGS = " UNION ALL ".join(
    f"SELECT v #>> '{{}}' FROM ONLY {table} d, jsonb_path_query(d.{column}::jsonb, "
    "'strict $.** ? (@.type() == \"string\")') v" for table, column in SESSION_KEY_JSON)


def _t1() -> Rule:
    """An expired vault session is not carried — when NOTHING names it (owner decision
    2026-11-18): no column of :data:`SESSION_KEY_COLUMNS` and no string in the JSON of
    :data:`SESSION_KEY_JSON`. A session still named stays, unchanged, with everything that
    names it: the app moves bindings to the next login BY the old key
    (``inherit_bindings``), so deleting it would orphan them. No dependant is deleted or
    cleared. ``repeat``: a deleted successor can free the expired session it superseded.
    ``session_remediations`` (audit, deliberately no FK) is not a reason to keep one."""
    names = " AND ".join(
        f"NOT EXISTS (SELECT 1 FROM ONLY {table} d WHERE d.{column} = sessions.key)"
        for table, column in SESSION_KEY_COLUMNS) + \
        f" AND NOT EXISTS (SELECT 1 FROM ({_JSON_STRINGS}) s(v) WHERE s.v = sessions.key)"
    needs = tuple(dict.fromkeys(t for t, _ in (*SESSION_KEY_COLUMNS, *SESSION_KEY_JSON)
                                if t != "public.sessions"))
    strings = tuple(Step(table, "count", f"jsonb_typeof({column}::jsonb) = 'string'",
                         f"{column} stored as a quoted JSON string (its keys cannot be read)")
                    for table, column in SESSION_KEY_JSON)
    steps = (
        Step("public.sessions", "delete", f"{_EXPIRED} AND {names}",
             "expired sessions nothing references (NULL expires_at = no expiry, kept)",
             needs=needs, repeat=True),
        Step("public.sessions", "count", _EXPIRED,
             "expired sessions KEPT because a binding, recording, successor or "
             "definition names them"),
    )
    return Rule("T1", "expired vault sessions nothing references are not carried", steps,
                checks=strings)


def _t2(opts: Options) -> Rule:
    """MCP hub host. Only ``mcp_servers.base_url`` — ``mcp_endpoints`` is keyed by
    environment and prod reads its own rows."""
    steps = [Step("public.mcp_servers", "update", f"{_HOST_OF} = %s",
                  f"base_url host {source} → {target}",
                  set="base_url = regexp_replace(base_url, %s, %s), updated_at = now(), "
                      "updated_by = %s",
                  set_params=(_URL_HEAD, "\\1" + target, ACTOR), params=(source,))
             for source, target in opts.map_hosts]
    if opts.source_only_hosts:
        steps.append(Step(
            "public.mcp_servers", "update", f"enabled AND {_HOST_OF} = ANY(%s)",
            f"disabled: still on {', '.join(opts.source_only_hosts)} after the mapping",
            set="enabled = FALSE, updated_at = now(), updated_by = %s",
            set_params=(ACTOR,), params=(list(opts.source_only_hosts),)))
    hosts = source_hosts(opts)
    # A URL the host parser misses (no scheme, odd form) would be left silently: any
    # ENABLED row still naming a source host anywhere, as a whole host token, fails.
    checks = (Step("public.mcp_servers", "count", "enabled AND base_url ~* ANY(%s)",
                   f"enabled rows still naming {', '.join(hosts)}",
                   params=([host_token(h) for h in hosts],)),) if hosts else ()
    return Rule("T2", "MCP hub host of mcp_servers.base_url", tuple(steps),
                empty="no --map-host / --source-only-host given — mcp_servers untouched",
                checks=checks)


def host_token(host: str) -> str:
    """POSIX regex: ``host`` as a whole host token (not inside a longer host name)."""
    return "(^|[^a-z0-9.-])" + host.replace(".", "\\.") + "($|[^a-z0-9.-])"


def source_hosts(opts: Options) -> list[str]:
    """Every host of the source environment the options name (mapped or source-only)."""
    return sorted({*(s for s, _ in opts.map_hosts), *opts.source_only_hosts})


def _t3() -> Rule:
    """In-flight runs cannot continue: the Temporal history stays in the source. Written
    the way the app ends a run (``Store.set_run_status`` + ``run_waits``): the run's
    pending approvals and pending human tasks close with it. ``run_steps`` has no
    ``cancelled`` value; a step still ``running`` did not finish ⇒ ``failed`` with the
    same reason. No audit row is added (history is not rewritten); the reason is on the
    run. Waits and steps are closed BEFORE the run so each WHERE still sees it in flight.
    The waits of a run the reaper failed close too (the app keeps them live: its
    workflow may be parked in the source Temporal); the run itself stays ``failed``.
    The waits still pending afterwards (their run had ended) are counted, not changed.
    Checks: no wait / step of a run this phase cancelled is left open."""
    open_of = (("public.approvals", "status = 'pending'"),
               ("public.human_tasks", "status = 'pending'"),
               ("public.run_steps", "status = 'running'"))
    checks = tuple(Step(table, "count", f"{state} AND {_CANCELLED_HERE}",
                        f"{table.split('.')[1]} still open on a run this phase cancelled",
                        params=(RUN_CANCEL_REASON,), needs=("public.runs",))
                   for table, state in open_of)
    steps = (
        Step("public.approvals", "update", f"status = 'pending' AND {_LIVE}",
             "pending approvals of a live run (in flight, or failed by the reaper)",
             set="status = 'cancelled', decided_by = %s, decided_at = now()",
             set_params=(RUN_ENDED_DECIDER,), params=_LIVE_PARAMS, needs=("public.runs",)),
        Step("public.human_tasks", "update", f"status = 'pending' AND {_LIVE}",
             "pending human tasks of a live run (in flight, or failed by the reaper)",
             set="status = 'cancelled', response_data = %s::jsonb, completed_at = now()",
             set_params=(json.dumps({"reason": "data_migration"}),), params=_LIVE_PARAMS,
             needs=("public.runs",)),
        Step("public.run_steps", "update", f"status = 'running' AND {_IN_FLIGHT}",
             "running steps of an in-flight run",
             set="status = 'failed', finished_at = now(), error = %s",
             set_params=(RUN_CANCEL_REASON,), params=(RUN_TERMINAL,), needs=("public.runs",)),
        Step("public.runs", "update", "status <> ALL(%s)",
             "runs in a non-terminal status",
             set="status = 'cancelled', finished_at = now(), error = %s",
             set_params=(RUN_CANCEL_REASON,), params=(RUN_TERMINAL,)),
        # what stays pending belongs to a run that had ended (or to none): not changed
        Step("public.approvals", "count", "status = 'pending'",
             "pending approvals LEFT (their run had genuinely ended) — not changed, review"),
        Step("public.human_tasks", "count", "status = 'pending'",
             "pending human tasks LEFT (run ended or no run) — not changed, review"),
    )
    return Rule("T3", "in-flight runs are cancelled", steps, checks=checks)


#: ``services/runtime/triggers/pack_triggers.py`` ``DEFINITION_KEY`` / ``ARMABLE_KINDS``
#: (the importer cannot import the app; a test pins both against it).
TRIGGER_KEY = "triggers"
ARMABLE_KINDS = ["schedule", "ticket"]
#: A workflow the worker would arm at boot (``arming.sync_workflow_triggers``): it is
#: ``published`` and ``definition_triggers`` finds an armable trigger in its definition
#: (the key holds a list, the entry is an object, its ``kind`` is armable).
_ARMABLE_DEFINITION = (  # the CASE keeps jsonb_array_elements off a non-array, any plan
    "EXISTS (SELECT 1 FROM jsonb_array_elements(CASE WHEN jsonb_typeof(definition_json"
    "::jsonb -> %s) = 'array' THEN definition_json::jsonb -> %s ELSE '[]'::jsonb END) t "
    "WHERE jsonb_typeof(t) = 'object' AND t ->> 'kind' = ANY(%s))")
_ARMED_WORKFLOW = f"status = 'published' AND {_ARMABLE_DEFINITION}"
_ARMED_PARAMS = (TRIGGER_KEY, TRIGGER_KEY, ARMABLE_KINDS)
#: A workflow THIS phase held: T4.3 writes ``updated_at = now()``, the phase's cutoff.
_HELD_HERE = f"status = 'tested' AND updated_at = {_CUTOFF} AND {_ARMABLE_DEFINITION}"


def _t4() -> Rule:
    """Temporal schedules live in the source environment's Temporal. Every row is put in
    the state the app itself uses for "has a schedule, not armed, no Temporal schedule":
    ``enabled = FALSE`` and ``temporal_schedule_id = NULL`` (an activation held off writes
    exactly that — ``activate_flow``). ``schedule_mode`` and the cron are kept, so
    re-enabling from the UI (``PUT …/schedule {schedule_mode: "auto"}``) finds no Temporal
    id and CREATES the schedule in the new Temporal with the stored cron
    (``_reconcile_temporal_mode_change``); a kept id would make it unpause a schedule that
    does not exist there. ``status`` is not written by the schedule route — untouched.

    Pack-declared triggers (owner decision 2026-11-18): the worker arms, at every boot,
    each trigger declared in the definition of a ``published`` workflow and overwrites
    the row state (``arming.py``: ``enabled = TRUE`` on its ``trg_…`` schedule row,
    ``status = 'active'`` on its ``trigger_cursor`` row) — a workflow that is not
    ``published`` is never armed. So such a workflow goes back to ``tested``, the state
    the app keeps for a workflow that has its version but is not live (a held
    activation: ``_activate_publish``): only ``status`` and ``updated_at`` change —
    ``current_version_id``, ``version``, ``published_at`` and the version rows stay, as
    on a held row, and ``POST /workflows/{id}/publish`` (no status precondition) makes
    it live again. Its ``trigger_cursor`` rows get ``disabled`` — what arming itself
    writes when a workflow leaves ``published``; its ``trg_…`` schedule rows are covered
    by the first step. The cursor step runs first: its WHERE reads the workflow while it
    is still ``published``. Check: no cursor of a workflow this phase held is active."""
    check = Step("public.trigger_cursor", "count",
                 "status <> 'disabled' AND workflow_id IN (SELECT id FROM ONLY "
                 f"public.workflows WHERE {_HELD_HERE})",
                 "trigger_cursor still active on a workflow this phase held",
                 params=_ARMED_PARAMS, needs=("public.workflows",))
    steps = (
        Step("public.workflow_schedules", "update",
             "enabled OR temporal_schedule_id IS NOT NULL",
             "schedules: enabled = FALSE, Temporal id cleared (cron and mode kept)",
             set="enabled = FALSE, temporal_schedule_id = NULL"),
        Step("public.trigger_cursor", "update",
             "status <> 'disabled' AND workflow_id IN (SELECT id FROM ONLY "
             f"public.workflows WHERE {_ARMED_WORKFLOW})",
             "ticket-trigger cursors of the workflows held below",
             set="status = 'disabled', updated_at = now()", params=_ARMED_PARAMS,
             needs=("public.workflows",)),
        Step("public.workflows", "update", _ARMED_WORKFLOW,
             "published workflows declaring a schedule/ticket trigger → tested (their "
             "owners publish them again)",
             set="status = 'tested', updated_at = now()", params=_ARMED_PARAMS,
             returning="id"),
    )
    return Rule("T4", "schedules and pack-declared triggers are disarmed", steps,
                checks=(check,))


def _t5(conn, bundled: set[str]) -> Rule:
    """The device-bound tables are not in the bundle, so a carried table must not hold a
    foreign key into one: the load runs with FK triggers off and would leave it dangling.
    Any such key in the TARGET catalog ⇒ refused before any write (exclude that table
    too); nothing is cleared to make the data fit. The rule has no step."""
    bad = [f"{cat.label(child)} ({', '.join(cols)}) → {cat.label(parent)}"
           for child, parent, cols, _, _ in cat.fk_into_excluded(conn)
           if cat.label(child) in bundled]
    if bad:
        raise MirrorError("a carried table references a table the relay does not carry: "
                          f"{'; '.join(bad)} — nothing written; exclude that table too")
    return Rule("T5", "device-bound tables are not carried (pair the devices again)", (),
                empty="no carried table references one")


def build(conn, db: dict, opts: Options) -> list[Rule]:
    """Every rule of this import (read-only on ``conn``; raises before any write)."""
    bundled = {t["table"] for t in db["tables"]}
    return [_t1(), _t2(opts), _t3(), _t4(), _t5(conn, bundled)]
