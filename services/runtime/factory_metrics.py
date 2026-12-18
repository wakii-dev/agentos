"""Digital-worker factory metrics (factory spec R-17 / T-7).

Harness component (rules.md §0): **Observability**. Counters, bounded labels only:

* ``agentos_factory_runs_total{worker,workflow,trigger,outcome}`` — every run door
  (chat, schedule, ticket, handoff) counts ``started`` / ``refused``; the run engine
  counts ``succeeded`` / ``failed`` at the end.
* ``agentos_factory_suggestions_total{workflow,decision}`` — what a person did with a
  suggest-mode proposal (``accepted`` / ``edited`` / ``rejected``).
* ``agentos_pack_sync_total{pack,outcome}`` — each shipped pack per pack-sync pass
  (spec pack-sync-after-deploy R-4).

Label hygiene (R-12 / §6.7): a label is a registry id or a closed enum, never a person,
a credential id, a PAT or free text. Anything outside the id alphabet or the enum
collapses to ``other``; chat-compiled ephemeral workflows (``wf_eph_<random>``) collapse
to ``ephemeral`` so a label set cannot grow per chat turn.
"""
from __future__ import annotations

import re

from prometheus_client import Counter

TRIGGERS: tuple[str, ...] = ("chat", "schedule", "ticket", "handoff", "manual")
RUN_OUTCOMES: tuple[str, ...] = ("started", "refused", "succeeded", "failed",
                                 "skipped_open_run", "skipped_no_key", "skipped_rejected",
                                 "held_person_chain", "read_again_failed")
DECISIONS: tuple[str, ...] = ("accepted", "edited", "rejected")
OTHER = "other"
_EPHEMERAL_PREFIX = "wf_eph_"
#: Registry ids: workflow / worker ids incl. shared instances ``<id>.<tenant>``.
_ID = re.compile(r"^[a-z][a-z0-9_.-]{0,95}$")

FACTORY_RUNS = Counter(
    "agentos_factory_runs_total",
    "Digital-worker runs by worker, workflow, trigger and outcome",
    ["worker", "workflow", "trigger", "outcome"],
)
FACTORY_SUGGESTIONS = Counter(
    "agentos_factory_suggestions_total",
    "Suggest-mode proposals by workflow and what the person decided",
    ["workflow", "decision"],
)


def _id_label(value: object, *, empty: str = "none") -> str:
    text = str(value or "").strip()
    if not text:
        return empty
    if text.startswith(_EPHEMERAL_PREFIX):
        return "ephemeral"
    return text if _ID.match(text) else OTHER


def _enum(value: object, allowed: tuple[str, ...]) -> str:
    text = str(value or "").strip().lower()
    return text if text in allowed else OTHER


def run_labels(*, worker: object, workflow: object, trigger: object,
               outcome: object) -> tuple[str, str, str, str]:
    """The sanitized label tuple (exposed for tests and for callers that log it)."""
    return (_id_label(worker), _id_label(workflow), _enum(trigger, TRIGGERS),
            _enum(outcome, RUN_OUTCOMES))


def record_run(*, worker: object, workflow: object, trigger: object, outcome: object) -> None:
    """Count one run event. Never raises: a metric must not fail a run door."""
    try:
        FACTORY_RUNS.labels(*run_labels(worker=worker, workflow=workflow, trigger=trigger,
                                        outcome=outcome)).inc()
    except Exception:  # noqa: BLE001 - observability is best-effort by design
        return


def record_suggestion(*, workflow: object, decision: object) -> None:
    """Count one suggest-mode decision. Never raises."""
    try:
        FACTORY_SUGGESTIONS.labels(_id_label(workflow), _enum(decision, DECISIONS)).inc()
    except Exception:  # noqa: BLE001 - observability is best-effort by design
        return


#: Reject-blocks-ticket (spec approvals-rejected-block-failed-runs R-1/R-2/R-7): what happened
#: to a ticket's scan block. Closed label set.
SCAN_BLOCK_EVENTS: tuple[str, ...] = ("blocked", "kept", "released", "error")
TICKET_SCAN_BLOCKS = Counter(
    "agentos_ticket_scan_blocks_total",
    "Ticket scan blocks by event (blocked, kept, released, error)",
    ["event"],
)


def record_scan_block(event: object) -> None:
    """Count one scan-block event. Never raises."""
    try:
        TICKET_SCAN_BLOCKS.labels(_enum(event, SCAN_BLOCK_EVENTS)).inc()
    except Exception:  # noqa: BLE001 - observability is best-effort by design
        return


#: Pack sync after deploy (spec pack-sync-after-deploy R-4): one count per pack per pass.
PACK_SYNC_OUTCOMES: tuple[str, ...] = ("synced", "pending_publish", "waiting_library",
                                       "failed", "skipped")
PACK_SYNC = Counter(
    "agentos_pack_sync_total",
    "Shipped packs by outcome of the boot pack-sync pass (or the manual seed CLI)",
    ["pack", "outcome"],
)


def record_pack_sync(*, pack: object, outcome: object) -> None:
    """Count one pack outcome (``pack`` is a pack id — a registry id). Never raises."""
    try:
        PACK_SYNC.labels(_id_label(pack), _enum(outcome, PACK_SYNC_OUTCOMES)).inc()
    except Exception:  # noqa: BLE001 - observability is best-effort by design
        return


#: Items a pack sync left as the database has them (spec pack-sync-skip-older R-3): the
#: pack's version of a workflow / table is not newer than the database's.
PACK_SYNC_SKIPPED_KINDS: tuple[str, ...] = ("workflow", "table")
PACK_SYNC_ITEMS_SKIPPED = Counter(
    "agentos_pack_sync_items_skipped_total",
    "Pack items (workflow, table) a pack sync skipped because the database is not older",
    ["pack", "kind"],
)


def record_pack_sync_skipped(*, pack: object, kind: object) -> None:
    """Count one skipped item of a pack (``kind``: workflow | table). Never raises."""
    try:
        PACK_SYNC_ITEMS_SKIPPED.labels(_id_label(pack),
                                       _enum(kind, PACK_SYNC_SKIPPED_KINDS)).inc()
    except Exception:  # noqa: BLE001 - observability is best-effort by design
        return


#: Table cells a pack sync's three-way merge gave to the pack although the Portal had
#: changed them too (spec pack-sync-skip-older R-10, #3191).
PACK_SYNC_CELLS_OVERWRITTEN = Counter(
    "agentos_pack_sync_table_cells_overwritten_total",
    "Pack table cells changed by both the pack and a Portal edit; the pack's value won",
    ["pack"],
)

def record_pack_sync_cell_overwritten(*, pack: object) -> None:
    """Count one overwritten table cell of a pack. Never raises."""
    try:
        PACK_SYNC_CELLS_OVERWRITTEN.labels(_id_label(pack)).inc()
    except Exception:  # noqa: BLE001 - observability is best-effort by design
        return

#: A Portal-edited table the pack bumped with no stored pack rows (A): the database rows are
#: kept as they are (spec pack-sync-skip-older R-9, #3232).
PACK_SYNC_TABLES_NO_BASE = Counter(
    "agentos_pack_sync_table_no_base_total",
    "Portal-edited pack tables bumped with no stored pack rows; the database rows were kept",
    ["pack"],
)


def record_pack_sync_table_no_base(*, pack: object) -> None:
    """Count one Portal-edited table installed without a stored A. Never raises."""
    try:
        PACK_SYNC_TABLES_NO_BASE.labels(_id_label(pack)).inc()
    except Exception:  # noqa: BLE001 - observability is best-effort by design
        return


#: Pack-sync table gate (#3232): a table at the pack's version whose rows are not the pack's.
#: ``stale`` = no Portal edit ever versioned it (the pack fails); ``portal`` = a Portal edit
#: did (kept, reported).
PACK_SYNC_DRIFT_VERDICTS: tuple[str, ...] = ("stale", "portal")
PACK_SYNC_TABLE_DRIFT = Counter(
    "agentos_pack_sync_table_drift_total",
    "Pack tables at the pack's version whose rows differ from the pack's, by verdict",
    ["pack", "verdict"],
)


def record_pack_sync_table_drift(*, pack: object, verdict: object) -> None:
    """Count one drifted table of a pack (``verdict``: stale | portal). Never raises."""
    try:
        PACK_SYNC_TABLE_DRIFT.labels(_id_label(pack),
                                     _enum(verdict, PACK_SYNC_DRIFT_VERDICTS)).inc()
    except Exception:  # noqa: BLE001 - observability is best-effort by design
        return


#: Automatic re-hands of an item whose version is a content fingerprint (#2375, spec
#: ams-ticket-content-version R-5): the content changed, a Re-Open, or refused by the daily cap.
HANDOFF_RERUN_REASONS: tuple[str, ...] = ("content_changed", "reopen", "limit")
HANDOFF_RERUN = Counter(
    "agentos_handoff_rerun_total",
    "Automatic re-hands of a fingerprinted item by reason (content_changed, reopen, limit)",
    ["reason"],
)


def record_handoff_rerun(reason: object) -> None:
    """Count one re-hand (or one refused by the daily cap). Never raises."""
    try:
        HANDOFF_RERUN.labels(_enum(reason, HANDOFF_RERUN_REASONS)).inc()
    except Exception:  # noqa: BLE001 - observability is best-effort by design
        return


__all__ = [
    "DECISIONS", "FACTORY_RUNS", "FACTORY_SUGGESTIONS", "HANDOFF_RERUN", "HANDOFF_RERUN_REASONS",
    "PACK_SYNC", "PACK_SYNC_DRIFT_VERDICTS", "PACK_SYNC_ITEMS_SKIPPED", "PACK_SYNC_OUTCOMES",
    "PACK_SYNC_SKIPPED_KINDS", "PACK_SYNC_TABLES_NO_BASE", "PACK_SYNC_TABLE_DRIFT",
    "RUN_OUTCOMES", "SCAN_BLOCK_EVENTS", "TICKET_SCAN_BLOCKS",
    "TRIGGERS", "record_handoff_rerun", "record_pack_sync", "record_pack_sync_skipped",
    "record_pack_sync_cell_overwritten", "record_pack_sync_table_drift",
    "record_pack_sync_table_no_base",
    "record_run", "record_scan_block",
    "record_suggestion", "run_labels",
]
