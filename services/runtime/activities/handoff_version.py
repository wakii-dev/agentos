"""Item-version rule of the handoff dedupe (#2190, spec ams-inc-03-1-aegis R-19).

``live_handoff`` (#1835) reuses the hand of an ``item_key`` that is still running or has
succeeded, so a source that re-spawns per item update (ticket poll) does not hand the same
item twice. Without a version that reuse was forever: a ticket answered "please check" and
then fixed by its requester never ran again. A step may now pass ``item_version`` — an
ISO-8601 moment of the item (Jira ``updated``). The found hand is reused unless that
version is AFTER the moment its whole chain ended: the hand's run and every run it handed
on (``runs.parent_run_id``, at most ``MAX_DEPTH`` deep). The chain, not the run alone:
a child (W1-04) writes the comment that bumps ``updated`` after its parent finished — that
write must not reopen the item.

:func:`reuse_reason` returns why the found hand is reused, or ``None`` when the item may be
handed again. Every unknown (no version, unparsable, no end time, a live run) reuses — the
pre-#2190 behaviour, named in the audit.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

#: ``reuse_reason`` values written to the ``run.handoff.reused`` audit.
NO_VERSION, SAME_VERSION, VERSION_UNPARSED = "no_version", "same_version", "version_unparsed"
LIVE, NO_END_TIME, NOT_NEWER = "live", "no_end_time", "not_newer"
#: The hand that would be reused ran an OLDER version of the target than the one published now
#: (#2379): a fresh run is started; the step output / ``run.handoff`` audit carry this value.
TARGET_UPGRADED = "target_upgraded"
#: the ``reuse_reason`` values that mean "the hand's chain ended" — the only ones an upgrade may override.
ENDED_REASONS = (NO_VERSION, SAME_VERSION, VERSION_UNPARSED, NOT_NEWER)

#: Run statuses of a hand that a step passing an ``item_version`` treats as DONE (#2345): the use
#: case was handed to and ended; running it again for the SAME item version only repeats its
#: comments / cards (TADS-67285: 16 rounds). Only a newer version (the requester acted) hands it
#: again. ``failed`` / ``cancelled`` stay retryable — nothing was concluded.
CONCLUDED_WITH_VERSION = ("degraded", "partially_failed")

_CHAIN_SQL = (
    "WITH RECURSIVE chain(run_id, status, finished_at, depth) AS ("
    " SELECT run_id, status, finished_at, 0 FROM runs WHERE run_id = %s"
    " UNION ALL"
    " SELECT r.run_id, r.status, r.finished_at, c.depth + 1 FROM runs r"
    " JOIN chain c ON r.parent_run_id = c.run_id WHERE c.depth < %s)"
    " SELECT COUNT(*) FILTER (WHERE NOT (status = ANY(%s))) AS open_runs,"
    " MAX(finished_at) AS ended_at FROM chain")


def retryable_statuses(item_version: str, retryable: tuple[str, ...]) -> tuple[str, ...]:
    """The hand statuses that may be handed again: all of ``retryable`` without a version
    (pre-#2345 behaviour), minus :data:`CONCLUDED_WITH_VERSION` when the step has one."""
    if not str(item_version or "").strip():
        return retryable
    return tuple(s for s in retryable if s not in CONCLUDED_WITH_VERSION)


def _aware(moment: Any) -> datetime | None:
    if not isinstance(moment, datetime):
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def chain_end(store: Any, run_id: str) -> tuple[int, datetime | None]:
    """``(runs of the chain not terminal yet, latest finished_at of the chain)``."""
    from ..store import _RUN_TERMINAL_STATUSES
    from .handoff import MAX_CHAIN_DEPTH as MAX_DEPTH

    with store._conn() as conn:
        row = store._fetchone(conn, _CHAIN_SQL,
                              (run_id, MAX_DEPTH, list(_RUN_TERMINAL_STATUSES)))
    row = dict(row or {})
    return int(row.get("open_runs") or 0), _aware(row.get("ended_at"))


def reuse_reason(store: Any, found: dict[str, Any], item_version: str) -> str | None:
    """Why the found hand ``found`` (a ``run_spawns`` ⋈ ``runs`` row with ``run_id`` and
    ``item_version``) is reused for ``item_version`` — ``None`` ⇒ hand the item again."""
    from ..triggers.ticket_query import parse_ts

    version = str(item_version or "").strip()
    if not version:
        return NO_VERSION
    if version == str(found.get("item_version") or "").strip():
        return SAME_VERSION
    moment = parse_ts(version)
    if moment is None:
        return VERSION_UNPARSED
    open_runs, ended_at = chain_end(store, str(found["run_id"]))
    if open_runs > 0:
        return LIVE
    if ended_at is None:
        return NO_END_TIME
    return None if moment > ended_at else NOT_NEWER


def target_upgraded(store: Any, existing: dict[str, Any], target_id: str) -> bool:
    """True ⇒ do NOT reuse ``existing`` (#2379). Only for a hand reused because its chain
    ENDED (``reuse_reason`` in :data:`ENDED_REASONS`, also behind ``single_card_done:``) AND whose whole chain ended — never
    ``live`` / a descendant still running (no duplicate chain), ``single_card_running``,
    ``own_retry``, ``bumped`` or a rejected proposal; the run pinned a workflow version
    OLDER than the target's current published one (``workflow_versions.resolve_pin``, the
    version a new run pins). Same / newer / NULL / unparsable version ⇒ False (the #2345
    ticket lock stands)."""
    from ..workflow_versions import resolve_pin, semver
    from ..workflow_versions.store import version_of

    reason = str(existing.get("reuse_reason") or "").rsplit(":", 1)[-1]
    if reason not in ENDED_REASONS:
        return False
    if chain_end(store, str(existing["run_id"]))[0] > 0:   # a descendant still runs (same_version
        return False                                       # / no_version never look at the chain)
    with store._conn() as conn:
        row = store._fetchone(conn, "SELECT workflow_version FROM runs WHERE run_id = %s",
                              (str(existing["run_id"]),))
        cur = conn.cursor()
        current = version_of(cur, resolve_pin(cur, target_id))
    ran, now = semver.try_parse((row or {}).get("workflow_version")), semver.try_parse(current)
    return ran is not None and now is not None and now > ran


__all__ = ["CONCLUDED_WITH_VERSION", "ENDED_REASONS", "LIVE", "NOT_NEWER", "NO_END_TIME", "NO_VERSION", "SAME_VERSION",
           "TARGET_UPGRADED", "VERSION_UNPARSED", "chain_end", "retryable_statuses", "reuse_reason",
           "target_upgraded"]
