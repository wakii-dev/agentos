"""Retire the instances a pack no longer installs (spec hr-bhxh-worker-consolidation R-8).

Harness (rules G0): **Orchestration** (what the shipped packs say is what stays live) +
**Governance** (a retired instance is no longer routable, runnable from a trigger, or
armed) + **Observability** (log, audit row, ``agentos_pack_instances_retired_total``).

Two generic cases. Both are soft-delete by status (rules P3.2): the rows, their run
history and versions stay, ``status`` becomes ``archived``. Idempotent — a second pass
finds nothing left to change.

* **Stale workflow instances (R-8b)** — :func:`archive_stale_workflows`, called by the
  loader after a shared (``ho_shared``) pack installed. A workflow row is an instance of
  THIS pack only when its definition carries ``_pack_ref.pack_id`` of the pack AND its id
  is the instance id ``<_pack_ref.workflow_id>.<tenant_id>`` (``pack_v2.instance_view``
  writes both). Such a row whose tenant's instance no longer has that workflow — removed
  from the pack, scoped away by ``deployment.workflow_tenants``, or its tenant gone from
  ``deployment.tenants`` — is archived. Rows without this pack's ``_pack_ref`` (made by a
  person, another pack, a copy) are never selected.
* **Retired packs (R-8a)** — the sync manifest's ``retired`` map
  (``{pack_id: {worker_id, successor}}``); :func:`retire` archives every instance of the
  retired pack's worker and the workflows it still owns (a workflow the successor took over
  already points at the successor's worker — the loader's upsert re-points ``worker_id``),
  after copying each instance's live members onto the successor's instance in the SAME
  tenant through the roster's one writer (``membership_store.add_member``, idempotent).
  Before the pass installs anything, :func:`hand_over_tables` gives the successor the
  retired pack's tables it declares itself (``pack_tables`` lets one pack own a name per
  tenant; without it the successor's install is refused wherever the old pack ran).

Triggers: archiving a workflow disarms its pack triggers through the ONE arming reconcile
(``triggers.arming.resync_triggers``: ticket polls + ``trg_`` schedules follow
``status == 'published'``). A schedule a PERSON added to the row (a ``workflow_schedules``
id that is not ``trg_``) is not the pack's to remove: it is counted, logged WARNING and
named in the result so an operator removes it (``DELETE /workflows/{id}/schedule``).
"""
from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Any

from prometheus_client import Counter

from . import pack_v2
from .pack_sync_db import FAILED, SKIPPED, SYNCED, SYSTEM_ACTOR, WAITING_LIBRARY

logger = logging.getLogger("agentos.runtime.workforce_seed.pack_retire")

#: The manifest key and the ``kind`` a retired entry reports in a sync result.
RETIRED_KEY = KIND_RETIRED = "retired"
_ENTRY_KEYS = ("worker_id", "successor")

RETIRED = Counter(
    "agentos_pack_instances_retired_total",
    "Pack instances archived because the shipped packs no longer install them "
    "(kind = workflow | worker; table = a table row handed over to the successor)",
    ["pack", "kind"],
)


def _count(pack_id: str, kind: str, n: int) -> None:
    from ..factory_metrics import _id_label

    if n:
        RETIRED.labels(_id_label(pack_id), kind).inc(n)


# ── manifest ``retired`` (pure) ─────────────────────────────────────────────


def parse_retired(doc: Any) -> tuple[dict[str, dict], list[str]]:
    """``(entries, problems)`` of the manifest's optional ``retired`` map. An entry is
    ``{worker_id: non-empty str, successor: pack id | null}``, nothing else."""
    raw = doc.get(RETIRED_KEY, {}) if isinstance(doc, dict) else {}
    if not isinstance(raw, dict):
        return {}, [f"{RETIRED_KEY!r} must be an object {{pack_id: {{worker_id, successor}}}}"]
    entries: dict[str, dict] = {}
    problems: list[str] = []
    for pack_id, entry in raw.items():
        where = f"{RETIRED_KEY}.{pack_id}"
        if not isinstance(entry, dict) or sorted(entry) != sorted(_ENTRY_KEYS):
            problems.append(f"{where} must be exactly {{worker_id, successor}}")
            continue
        worker_id, successor = entry["worker_id"], entry["successor"]
        if not (isinstance(worker_id, str) and worker_id.strip()):
            problems.append(f"{where}.worker_id must be a non-empty string")
        elif successor is not None and not (isinstance(successor, str) and successor):
            problems.append(f"{where}.successor must be a pack id or null")
        else:
            entries[str(pack_id)] = {"worker_id": worker_id.strip(), "successor": successor}
    return entries, problems


def manifest_retired_problems(manifest: dict) -> list[str]:
    """A retired pack is in no other list; its successor is a manifest worker pack."""
    lists = {p for key in ("libraries", "workers", "excluded") for p in manifest[key]}
    problems: list[str] = []
    for pack_id, entry in manifest.get(RETIRED_KEY, {}).items():
        if pack_id in lists:
            problems.append(f"retired pack {pack_id!r} is also in another manifest list")
        successor = entry["successor"]
        if successor is not None and successor not in manifest["workers"]:
            problems.append(f"retired pack {pack_id!r}: successor {successor!r} is not in "
                            "'workers'")
        if successor == pack_id:
            problems.append(f"retired pack {pack_id!r} names itself as successor")
    return problems


def shipped_retired(manifest: dict, shipped: tuple[str, ...]) -> list[str]:
    """Retired packs whose file still ships in ``packs/`` (it would install again)."""
    return [f"retired pack {p!r} still ships in packs/ — delete the file"
            for p in manifest.get(RETIRED_KEY, {}) if p in shipped]


def fingerprint(pack_id: str, entry: dict) -> str:
    """The sync-state fingerprint of a retired entry (the entry itself, canonical)."""
    canonical = json.dumps({"pack_id": pack_id, **entry}, sort_keys=True,
                           separators=(",", ":"), ensure_ascii=False)
    return "retired:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# ── archiving (DB) ──────────────────────────────────────────────────────────


def _fetch(store, sql: str, params: tuple) -> list[dict]:
    with store._conn() as conn:  # noqa: SLF001 — the canonical pooled door
        return [dict(r) for r in store._fetchall(conn, sql, params)]  # noqa: SLF001


def archive_workflows(store, ids: list[str], *, pack_id: str, reason: str) -> list[str]:
    """Archive ``ids`` (those not archived yet), then audit, count and disarm their pack
    triggers. Returns the ids this call archived."""
    if not ids:
        return []
    with store._conn() as conn:  # noqa: SLF001
        rows = [dict(r) for r in store._fetchall(  # noqa: SLF001
            conn, "UPDATE workflows SET status = 'archived', activated_by_session = NULL, "
                  "updated_at = NOW() WHERE id = ANY(%s) AND status <> 'archived' "
                  "RETURNING id, tenant_id", (list(ids),))]
        conn.commit()
    archived = sorted(r["id"] for r in rows)
    for row in rows:
        store.audit(event_type="workflow.archived", actor=SYSTEM_ACTOR,
                    tenant_id=row["tenant_id"] or "",
                    payload={"workflow_id": row["id"], "pack_id": pack_id, "reason": reason})
    if archived:
        _count(pack_id, "workflow", len(archived))
        logger.info("pack %s: archived %d workflow instance(s) (%s): %s", pack_id,
                    len(archived), reason, archived)
        from ..triggers.arming import SCHEDULE_ROW_PREFIX, resync_triggers

        resync_triggers(store, archived)  # never raises; healed by the worker-boot reconcile
        manual = _fetch(store, "SELECT workflow_id, id FROM workflow_schedules "
                               "WHERE workflow_id = ANY(%s) AND enabled "
                               "AND NOT starts_with(id, %s)", (archived, SCHEDULE_ROW_PREFIX))
        if manual:
            logger.warning("pack %s: archived workflow(s) still have %d schedule(s) a person "
                           "added — remove them (DELETE /workflows/{id}/schedule): %s",
                           pack_id, len(manual), sorted(r["workflow_id"] for r in manual))
    return archived


def wanted_workflows(document: dict) -> dict[str, set[str]]:
    """``tenant → canonical workflow ids`` its instance of a shared pack has (pure)."""
    workflows = [str(w["id"]) for w in pack_v2.pack_workflows(document)]
    return {t: {w for w in workflows if t in pack_v2.workflow_scope(document, w)}
            for t in pack_v2.deployment_tenants(document, None)}


def archive_stale_workflows(store, document: dict, tenant_id: str | None = None) -> list[str]:
    """R-8b: archive this shared pack's workflow instances that its tenants' instances no
    longer have. ``tenant_id`` (a narrowed install) limits it to that tenant."""
    if not pack_v2.is_shared(document):
        return []  # no ``_pack_ref`` is written for a single-tenant pack
    pack_id = str(document["pack_id"])
    wanted = wanted_workflows(document)
    sql = ("SELECT id, tenant_id, (definition_json::jsonb) -> '_pack_ref' ->> 'workflow_id' "
           "AS canonical FROM workflows "
           "WHERE (definition_json::jsonb) -> '_pack_ref' ->> 'pack_id' = %s "
           "AND id = ((definition_json::jsonb) -> '_pack_ref' ->> 'workflow_id') || '.' "
           "|| tenant_id AND status <> 'archived'")
    params: tuple = (pack_id,)
    if tenant_id:
        sql, params = sql + " AND tenant_id = %s", (pack_id, tenant_id)
    stale = [r["id"] for r in _fetch(store, sql, params)
             if r["canonical"] not in wanted.get(r["tenant_id"], set())]
    return archive_workflows(store, stale, pack_id=pack_id,
                             reason="không còn trong instance của pack")


def hand_over_tables(store, retired: dict[str, dict],
                     documents: dict[str, dict | None]) -> dict[str, list[str]]:
    """R-8a, BEFORE the pass installs anything: a successor takes over the tables of the
    pack it replaces that it declares itself. ``pack_tables`` lets ONE pack own a name per
    tenant, so without this the successor's install is refused wherever the retired pack
    was installed. Reads go by (tenant, name), so moving the owner changes no run; the
    successor's install then finds the same version (same rows ⇒ idempotent, other rows ⇒
    the usual "bump the table version" refusal). Never raises (R-4): a failure is logged
    and the successor's install reports the refusal. Returns ``{pack_id: [moved]}``."""
    from .pack_tables import pack_tables

    moved: dict[str, list[str]] = {}
    for pack_id, entry in retired.items():
        successor = entry.get("successor")
        names = sorted({str(t.get("name")) for t in pack_tables(documents.get(successor or "")
                                                                or {}) if t.get("name")})
        if not names:
            continue
        try:
            with store._conn() as conn:  # noqa: SLF001
                rows = [dict(r) for r in store._fetchall(  # noqa: SLF001
                    conn, "UPDATE pack_tables SET pack_id = %s WHERE pack_id = %s "
                          "AND name = ANY(%s) RETURNING tenant_id, name, version",
                    (successor, pack_id, names))]
                conn.commit()
        except Exception as exc:  # noqa: BLE001 - one bad entry never stops the pass (R-4)
            logger.error("pack %s retired: table hand-over to %s failed: %s", pack_id,
                         successor, exc)
            continue
        if rows:
            moved[pack_id] = sorted(f"{r['tenant_id']}/{r['name']}@{r['version']}"
                                    for r in rows)
            _count(pack_id, "table", len(rows))
            logger.info("pack %s retired: %d table row(s) handed over to %s: %s", pack_id,
                        len(rows), successor, moved[pack_id])
    return moved

def _instances(store, worker_id: str) -> list[dict]:
    """Every installed instance of a pack worker: the single-tenant row ``worker_id``, or
    a shared instance ``<worker_id>.<tenant>`` carrying ``pack_ref.worker_id``."""
    return _fetch(store, "SELECT worker_id, tenant_id, status FROM workers "
                         "WHERE worker_id = %s OR (worker_id = %s::text || '.' || tenant_id "
                         "AND config_json -> 'pack_ref' ->> 'worker_id' = %s) "
                         "ORDER BY worker_id", (worker_id, worker_id, worker_id))


def _move_members(store, old: dict, successor: tuple[str, bool] | None) -> int | None:
    """Add ``old``'s live members to the successor instance of the same tenant. Returns the
    count newly added, ``None`` when that tenant has no live successor instance."""
    from ..workers.membership_store import add_member, list_members

    if successor is None:
        return 0
    tenant = old["tenant_id"]
    target = pack_v2.instance_id(successor[0], tenant, successor[1])
    if not _fetch(store, "SELECT 1 FROM workers WHERE worker_id = %s AND tenant_id = %s "
                         "AND status <> 'archived'", (target, tenant)):
        return None
    added = 0
    for member in list_members(store, old["worker_id"]):
        row = add_member(store, worker_id=target, member_kind=member["member_kind"],
                         member_ref=member["member_ref"], role=member["role"],
                         granted_by=member["granted_by"], tenant_id=tenant)
        added += bool(row.get("created"))
    return added


def retire_worker(store, pack_id: str, worker_id: str,
                  successor: tuple[str, bool] | None) -> dict:
    """R-8a: members → successor, then the still-owned workflows, then the worker itself
    archived, for every instance of ``worker_id``. ``successor`` = (its canonical worker
    id, shared?) or ``None``."""
    from ..workers.roster_store import archive_worker

    out: dict[str, Any] = {"workers": [], "workflows": [], "members": 0, "no_successor": []}
    for old in _instances(store, worker_id):
        moved = _move_members(store, old, successor)
        if moved is None:
            out["no_successor"].append(old["tenant_id"])
            logger.warning("pack %s retired: no successor instance in tenant %s — members of "
                           "%s were not moved", pack_id, old["tenant_id"], old["worker_id"])
        out["members"] += moved or 0
        owned = [r["id"] for r in _fetch(store, "SELECT id FROM workflows WHERE worker_id = %s "
                                                "AND status <> 'archived'", (old["worker_id"],))]
        out["workflows"] += archive_workflows(store, owned, pack_id=pack_id,
                                              reason="pack đã gỡ khỏi bản phát hành")
        if old["status"] != "archived":
            archive_worker(store, old["worker_id"])
            store.audit(event_type="worker.archived", actor=SYSTEM_ACTOR,
                        tenant_id=old["tenant_id"] or "",
                        payload={"worker_id": old["worker_id"], "pack_id": pack_id,
                                 "reason": "pack đã gỡ khỏi bản phát hành",
                                 "members_moved": moved or 0})
            out["workers"].append(old["worker_id"])
    _count(pack_id, "worker", len(out["workers"]))
    logger.info("pack %s retired: %s", pack_id, out)
    return out


def retire(store, pack_id: str, entry: dict, outcomes: dict[str, dict],
           documents: dict[str, dict | None], pack_dir: Path) -> tuple[str, str | None]:
    """One retired manifest entry → ``(sync status, detail)``; ``outcomes`` / ``documents``
    are this pass's per pack. Runs only once the successor's outcome is ``synced`` /
    ``skipped`` (its workflows already re-pointed); a pack file that still ships is refused
    (it would install again). Never raises: a failure is a ``failed`` outcome (R-4)."""
    try:
        return _retire(store, pack_id, entry, outcomes.get(entry["successor"] or ""),
                       documents.get(entry["successor"] or ""), pack_dir)
    except Exception as exc:  # noqa: BLE001 - one bad entry never stops the pass (R-4)
        logger.error("pack %s retire failed: %s", pack_id, exc)
        return FAILED, f"{type(exc).__name__}: {exc}"


def _retire(store, pack_id: str, entry: dict, successor_result: dict | None,
            successor_document: dict | None, pack_dir: Path) -> tuple[str, str | None]:
    if (pack_dir / f"{Path(pack_id).name}.json").is_file():
        return FAILED, f"pack đã gỡ {pack_id!r} vẫn còn file trong {pack_dir} — xoá file"
    successor, target = entry["successor"], None
    if successor:
        status = (successor_result or {}).get("status")
        if status not in (SYNCED, SKIPPED) or successor_document is None:
            return WAITING_LIBRARY, (f"chờ pack kế nhiệm {successor} đồng bộ xong "
                                     f"({status or 'chưa chạy'})")
        target = (str(successor_document["worker"]["worker_id"]),
                  pack_v2.is_shared(successor_document))
        if target[0] == entry["worker_id"]:
            return FAILED, (f"pack kế nhiệm {successor} dùng cùng worker_id "
                            f"{entry['worker_id']!r} — không thể lưu trữ")
    done = retire_worker(store, pack_id, entry["worker_id"], target)
    detail = (f"lưu trữ {len(done['workers'])} nhân viên số, {len(done['workflows'])} quy "
              f"trình; chuyển {done['members']} thành viên sang {successor or '—'}")
    if done["no_successor"]:
        detail += (f"; KHÔNG chuyển thành viên ở {sorted(done['no_successor'])} (không có "
                   "instance kế nhiệm)")
    return SYNCED, detail


__all__ = [
    "KIND_RETIRED", "RETIRED", "RETIRED_KEY", "archive_stale_workflows", "archive_workflows",
    "fingerprint", "hand_over_tables", "manifest_retired_problems", "parse_retired", "retire",
    "retire_worker",
    "shipped_retired", "wanted_workflows",
]
