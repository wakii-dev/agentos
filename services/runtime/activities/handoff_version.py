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

A content fingerprint (``sha256:…``, #2375 spec ams-ticket-content-version R-4) has no order:
the same fingerprint reuses (``same_version``), a different one hands again once the old
chain has ended (still running ⇒ ``live``). A Re-Open ticket carries its ``updated`` after the
fingerprint (``sha256:<hex>@<moment>``, AD-11): same content ⇒ the moment rule above decides,
and once the status moves on (``sha256:<hex>`` alone) the same content is reused — the Re-Open
does not cost a second run. Moment versions keep the rule above.
``same_version`` is one of :data:`ENDED_REASONS`, so a step with ``rerun_on_target_upgrade``
(#2379) still runs a fingerprinted ticket again once its use case is published in a newer
version.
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
#: Prefix of a content fingerprint version (``operations.requester_version.HASH_PREFIX``).
FINGERPRINT_PREFIX = "sha256:"
#: Joins a fingerprint and the ``updated`` moment of a Re-Open ticket (#2375 AD-11,
#: ``operations.requester_version.REOPEN_SEPARATOR``); never part of a hex digest.
REOPEN_SEPARATOR = "@"

_CHAIN_SQL = (
    "WITH RECURSIVE chain(run_id, status, finished_at, depth) AS ("
    " SELECT run_id, status, finished_at, 0 FROM runs WHERE run_id = %s"
    " UNION ALL"
    " SELECT r.run_id, r.status, r.finished_at, c.depth + 1 FROM runs r"
    " JOIN chain c ON r.parent_run_id = c.run_id WHERE c.depth < %s)"
    " SELECT COUNT(*) FILTER (WHERE NOT (status = ANY(%s))) AS open_runs,"
    " MAX(finished_at) AS ended_at FROM chain")


def is_fingerprint(item_version: str) -> bool:
    """``True`` for a content fingerprint version (``sha256:<hex>``, #2375 — the
    ``requester_version`` op in mode ``content``) rather than a moment."""
    return str(item_version or "").strip().startswith(FINGERPRINT_PREFIX)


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
    version = str(item_version or "").strip()
    if not version:
        return NO_VERSION
    found_version = str(found.get("item_version") or "").strip()
    if version == found_version:
        return SAME_VERSION
    if is_fingerprint(version):
        # #2375 R-4: a content fingerprint has no order — "different" (after the old chain
        # ended) re-runs; never parsed as a moment. Same content: only the Re-Open moment
        # it carries (AD-11) may hand again, by the moment rule below.
        content, reopen_at = split_fingerprint(version)
        if content == split_fingerprint(found_version)[0]:
            return _moment_reason(store, found, reopen_at) if reopen_at else SAME_VERSION
        open_runs, _ = chain_end(store, str(found["run_id"]))
        return LIVE if open_runs > 0 else None
    return _moment_reason(store, found, version)


def split_fingerprint(item_version: str) -> tuple[str, str]:
    """``(content part, Re-Open moment or "")`` of a fingerprint version — the
    ``requester_version`` op writes ``sha256:<hex>@<updated>`` for a Re-Open ticket (#2375
    AD-11), so the content survives the status change and the next scan does not re-run."""
    content, _, moment = str(item_version or "").strip().partition(REOPEN_SEPARATOR)
    return content, moment.strip()


def _moment_reason(store: Any, found: dict[str, Any], moment_text: str) -> str | None:
    """The #2190 rule: hand again only when ``moment_text`` is after the old chain ended."""
    from ..triggers.ticket_query import parse_ts

    moment = parse_ts(moment_text)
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


__all__ = ["CONCLUDED_WITH_VERSION", "ENDED_REASONS", "FINGERPRINT_PREFIX", "LIVE", "NOT_NEWER",
           "NO_END_TIME", "NO_VERSION", "REOPEN_SEPARATOR", "SAME_VERSION", "TARGET_UPGRADED",
           "VERSION_UNPARSED", "chain_end", "is_fingerprint", "retryable_statuses",
           "reuse_reason", "split_fingerprint", "target_upgraded"]
