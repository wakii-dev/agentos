"""Pack sync — the database side: ``pack_sync_state`` rows, audit, metric, and "is this
library definition published?" (spec pack-sync-after-deploy T-2; split out of
``pack_sync`` for the size budget, rules §6.2).

The audit row goes through ``store.audit`` (``audit_events`` — the platform's one audit
door, like ``loader._after_commit``); the metric through ``factory_metrics``. The
published rule is ``skill_library.resolve_step``'s: status ``published``/``deprecated``,
a recorded gate signature, and a current version at or above the one asked for.
"""
from __future__ import annotations

from ..migrations.pack_sync_state import STATUSES, TABLE

#: The ``pack_sync_state.status`` vocabulary (the migration's CHECK is its one writer).
SYNCED, PENDING_PUBLISH, WAITING_LIBRARY, FAILED = STATUSES
#: Metric-only outcome: unchanged + already synced (no row is written).
SKIPPED = "skipped"
SYSTEM_ACTOR = "system"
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
           actor: str) -> None:
    """Upsert the pack's state row, then write its audit row (R-7)."""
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
    store.audit(event_type=AUDIT_EVENTS[status], actor=actor,
                payload={"pack_id": pack_id, "fingerprint": fingerprint, "status": status,
                         "detail": detail})


def count(pack_id: str, outcome: str) -> None:
    from ..factory_metrics import record_pack_sync

    record_pack_sync(pack=pack_id, outcome=outcome)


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
    "AUDIT_EVENTS", "FAILED", "PENDING_PUBLISH", "SKIPPED", "SYNCED", "SYSTEM_ACTOR",
    "WAITING_LIBRARY", "count", "load_state", "record", "unpublished_entries",
    "unpublished_refs",
]
