"""Pack sync — the database side: ``pack_sync_state`` rows, audit, metric, and "is this
library definition published?" (spec pack-sync-after-deploy T-2; split out of
``pack_sync`` for the size budget, rules §6.2).

The audit row goes through ``store.audit`` (``audit_events`` — the platform's one audit
door, like ``loader._after_commit``); the metric through ``factory_metrics``. The
published rule is ``skill_library.resolve_step``'s: status ``published``/``deprecated``,
a recorded gate signature, and a current version at or above the one asked for.

Skipped items (spec pack-sync-skip-older R-3): what an ``on_older='skip'`` install left
as the database has it — :func:`skipped_items` reads them off the install summary,
:func:`skipped_detail` words them for ``pack_sync_state.detail``, :func:`count_skipped`
logs + counts them, and :func:`record` puts the full list in the audit row.
"""
from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Iterator

from ..migrations.pack_sync_state import STATUSES, TABLE

logger = logging.getLogger("agentos.runtime.workforce_seed.pack_sync")

#: The ``pack_sync_state.status`` vocabulary (the migration's CHECK is its one writer).
SYNCED, PENDING_PUBLISH, WAITING_LIBRARY, FAILED = STATUSES
#: Metric-only outcome: unchanged + already synced (no row is written).
SKIPPED = "skipped"
SYSTEM_ACTOR = "system"
#: ``pg_try_advisory_lock(hashtext(LOCK_NAME))`` — one pass at a time across replicas (R-5).
LOCK_NAME = "agentos-pack-sync"
AUDIT_EVENTS = {SYNCED: "pack.synced", PENDING_PUBLISH: "pack.pending_publish",
                WAITING_LIBRARY: "pack.waiting_library", FAILED: "pack.failed"}


def load_state(store) -> dict[str, dict]:
    """``pack_id`` → its ``pack_sync_state`` row."""
    with store._conn() as conn:  # noqa: SLF001 — the canonical pooled door
        rows = store._fetchall(
            conn, f"SELECT pack_id, fingerprint, status, detail, actor, updated_at "
                  f"FROM {TABLE}", ())
    return {str(r["pack_id"]): dict(r) for r in rows}


def record(store, pack_id: str, *, fingerprint: str, status: str, detail: str | None,
           actor: str, skipped: list[dict] | None = None) -> None:
    """Upsert the pack's state row, then write its audit row (R-7). ``skipped`` (the
    full, untruncated list of :func:`skipped_items`) goes in the audit payload."""
    if status not in AUDIT_EVENTS:
        raise ValueError(f"pack sync status {status!r} — expected one of {tuple(AUDIT_EVENTS)}")
    with store._conn() as conn:  # noqa: SLF001
        store._exec(
            conn,
            f"INSERT INTO {TABLE} (pack_id, fingerprint, status, detail, actor, updated_at) "
            "VALUES (%s, %s, %s, %s, %s, now()) "
            "ON CONFLICT (pack_id) DO UPDATE SET fingerprint = EXCLUDED.fingerprint, "
            " status = EXCLUDED.status, detail = EXCLUDED.detail, actor = EXCLUDED.actor, "
            " updated_at = now()",
            (pack_id, fingerprint, status, detail, actor))
    payload = {"pack_id": pack_id, "fingerprint": fingerprint, "status": status,
               "detail": detail}
    if skipped:
        payload["skipped"] = skipped
    store.audit(event_type=AUDIT_EVENTS[status], actor=actor, payload=payload)


@contextmanager
def single_runner(store) -> Iterator[bool]:
    """Session advisory lock on ONE dedicated connection held for the pass (R-5)."""
    with store._conn() as conn:  # noqa: SLF001 — the canonical pooled door
        row = store._fetchone(conn, "SELECT pg_try_advisory_lock(hashtext(%s)) AS ok",
                              (LOCK_NAME,))
        conn.commit()
        if not row["ok"]:
            yield False
            return
        try:
            yield True
        finally:
            try:
                store._fetchone(conn, "SELECT pg_advisory_unlock(hashtext(%s)) AS ok",
                                (LOCK_NAME,))
                conn.commit()
            except Exception as exc:  # noqa: BLE001 - closing the session frees it
                # A pooled connection goes BACK to the pool: still holding the session
                # lock, every later pass (every replica) would skip. Close it — the pool
                # discards a closed connection.
                logger.warning("pack sync: advisory unlock failed (%s) — closing the "
                               "session to free the lock", exc)
                conn.close()


def count(pack_id: str, outcome: str) -> None:
    from ..factory_metrics import record_pack_sync

    record_pack_sync(pack=pack_id, outcome=outcome)


def skipped_items(summary: dict) -> list[dict]:
    """``[{kind, id, pack_version, db_version, tenant_id}]`` — every item the install
    skipped, over all tenant instances of the summary (``loader.seed_worker_pack``)."""
    return [{**item, "tenant_id": inst.get("tenant_id")}
            for inst in summary.get("instances") or [summary]
            for item in inst.get("skipped") or []]


def skipped_detail(items: list[dict]) -> str | None:
    """The ``detail`` wording of the skipped items (``None`` when there are none). The
    tenant is named only when the items span several tenant instances."""
    if not items:
        return None
    several = len({i.get("tenant_id") for i in items}) > 1
    return "bỏ qua (DB mới hơn): " + "; ".join(
        f"{i['kind']} {i['id']} pack {i['pack_version']} / DB {i['db_version']}"
        + (f" ({i.get('tenant_id')})" if several else "") for i in items)


def merge_items(summary: dict) -> list[dict]:
    """``[{kind, table, key, column, tenant_id}]`` — what the three-way table merges of
    the install reported (``pack_tables.merge_note``; spec pack-sync-skip-older R-9, R-10)."""
    return [{**note, "tenant_id": inst.get("tenant_id")}
            for inst in summary.get("instances") or [summary]
            for note in inst.get("table_merge") or []]

#: Overwritten cells named in ``detail`` (the rest only counted; every one is logged).
MERGE_DETAIL_CELLS = 20

def merge_detail(items: list[dict]) -> str | None:
    """The ``detail`` wording of the merge notes (``None`` when there are none)."""
    from .pack_tables import NOTE_NO_BASE, NOTE_OVERWRITTEN

    if not items:
        return None
    several = len({i.get("tenant_id") for i in items}) > 1

    def tag(i: dict) -> str:
        return f" ({i.get('tenant_id')})" if several else ""

    parts = []
    over = [i for i in items if i["kind"] == NOTE_OVERWRITTEN]
    if over:
        shown = "; ".join(f"{i['table']} [{i['key']}] {i['column']}{tag(i)}"
                          for i in over[:MERGE_DETAIL_CELLS])
        more = len(over) - MERGE_DETAIL_CELLS
        parts.append(f"pack đè {len(over)} ô Portal đã sửa: " + shown
                     + (f"; … và {more} ô khác (xem log)" if more > 0 else ""))
    nobase = [i for i in items if i["kind"] == NOTE_NO_BASE]
    if nobase:
        parts.append("chưa có bản pack đã cài, giữ nguyên DB: " + ", ".join(
            f"{i['table']}{tag(i)}" for i in nobase))
    return "; ".join(parts)

def count_merge(pack_id: str, items: list[dict]) -> None:
    """One WARNING line + one metric count per cell the pack overwrote (R-10) and per
    Portal-edited table installed with no stored pack rows (R-9, #3232): never only ``detail``."""
    from ..factory_metrics import (
        record_pack_sync_cell_overwritten, record_pack_sync_table_no_base,
    )
    from .pack_tables import NOTE_NO_BASE, NOTE_OVERWRITTEN

    for item in items:
        if item["kind"] == NOTE_NO_BASE:
            logger.warning("pack sync %s: table %s (tenant %s) was edited in the Portal and has "
                           "no stored pack rows — the database rows are kept as they are, the "
                           "pack's changes to it are NOT applied", pack_id, item["table"],
                           item.get("tenant_id"))
            record_pack_sync_table_no_base(pack=pack_id)
        if item["kind"] != NOTE_OVERWRITTEN:
            continue
        logger.warning("pack sync %s: table %s row [%s] column %s (tenant %s) — changed by "
                       "both the pack and the Portal, the pack's value wins", pack_id,
                       item["table"], item["key"], item["column"], item.get("tenant_id"))
        record_pack_sync_cell_overwritten(pack=pack_id)

def count_skipped(pack_id: str, items: list[dict]) -> None:
    """One WARNING line + one metric count per skipped item."""
    from ..factory_metrics import record_pack_sync_skipped

    for item in items:
        logger.warning("pack sync %s: skipped %s %s (tenant %s) — pack %s is not newer "
                       "than the database's %s", pack_id, item["kind"], item["id"],
                       item.get("tenant_id"), item["pack_version"], item["db_version"])
        record_pack_sync_skipped(pack=pack_id, kind=item["kind"])


def _published(conn, store, row_id: str, tenant: str, version: str) -> bool:
    from ..skills.versioning import is_semver, parse_semver

    row = store._fetchone(
        conn,
        "SELECT s.status, cv.version AS current_version, v.gate_signature "
        "FROM skills s JOIN skill_versions v ON v.skill_id = s.id AND v.version = %s "
        "LEFT JOIN skill_versions cv ON cv.id = s.current_version_id "
        "WHERE s.id = %s AND s.tenant_id = %s", (version, row_id, tenant))
    if row is None or row["status"] not in ("published", "deprecated"):
        return False
    current = str(row["current_version"] or "")
    return bool(row["gate_signature"]) and is_semver(current) and is_semver(version) \
        and parse_semver(version) <= parse_semver(current)


def unpublished_refs(store, refs: list[tuple[str, str]], tenants: list[str]) -> list[str]:
    """``skill_id@version (tenant)`` of every ref NOT published in a tenant (``[]`` = all
    published). The ``skills`` row of a library definition is ``<skill_id>.<tenant>``."""
    from .skill_library import library_row_id

    missing: list[str] = []
    with store._conn() as conn:  # noqa: SLF001
        for skill_id, version in refs:
            for tenant in tenants:
                if not _published(conn, store, library_row_id(skill_id, tenant), tenant,
                                  version):
                    missing.append(f"{skill_id}@{version} ({tenant})")
    return missing


def unpublished_entries(store, document: dict) -> list[str]:
    """The library pack's WANTED definitions (``status`` published, the default) not yet
    published in every tenant of its deployment."""
    from .pack_v2 import deployment_tenants

    wanted: list[tuple[str, str]] = [
        (str(e["skill_id"]), str(e["version"])) for e in document.get("skills") or []
        if isinstance(e, dict) and e.get("status", "published") == "published"]
    return unpublished_refs(store, wanted, deployment_tenants(document, None))


__all__ = [
    "AUDIT_EVENTS", "FAILED", "LOCK_NAME", "PENDING_PUBLISH", "SKIPPED", "SYNCED",
    "SYSTEM_ACTOR", "WAITING_LIBRARY", "count", "count_merge", "count_skipped", "load_state",
    "record", "single_runner", "skipped_detail", "skipped_items", "unpublished_entries",
    "unpublished_refs",
]
