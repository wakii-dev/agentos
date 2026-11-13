"""SQL for KB sources, per-record sync state and sync runs (spec T-15, ADR-0055 §2).

ONE home for every statement that touches ``kb_source`` / ``kb_sync_state`` /
``kb_sync_run``, used by BOTH the admin API (``api/routes_kb_sources.py``) and the
Temporal sync activity (``runtime/activities/kb_sync.py``) — so the two can never
drift into different dialects of the same tables (same reason
``api/_kb_db.py`` imports its conversation SQL from ``ai.kb_answer_store``).

Every statement is parameterized and tenant-scoped; the tenant always comes from
the verified principal (API) or the activity payload (worker), never from a body.

Storage decisions that outlive this file:

* ``credential_ref`` lives in its OWN COLUMN, not inside ``config``. :func:`_split`
  moves it out on write and :func:`row_to_dict` re-injects it on read, so the API
  shape stays "config always carries ``auth.credential_ref``" while the database
  has exactly one home for the vault key (and a raw ``config`` dump cannot leak it).
* the resume watermark is ``kb_source.sync_cursor``; ``kb_sync_state`` answers "did
  THIS record change?" and cannot answer "where do I resume?".
* a source is retired with ``status='archived'`` (soft delete, §Infrastructure
  rules) — its documents stay retrievable until someone archives them too.
"""
from __future__ import annotations

import json
import logging
from typing import Any, Iterable, Sequence

logger = logging.getLogger("agentos.kb.sources")

SOURCE_KINDS = ("upload", "url", "connector")
SOURCE_STATUSES = ("active", "paused", "archived")

#: Columns returned for a source. ``config`` comes back as a dict (JSONB) and the
#: secret-bearing ``credential_ref`` is re-merged into it by :func:`row_to_dict`.
_SOURCE_COLS = (
    "id, tenant_id, name, kind, config, credential_ref, schedule, status, "
    "collection_name, created_by, sync_cursor, last_synced_at, created_at, updated_at"
)

_RUN_COLS = (
    "id, source_id, tenant_id, status, trigger, workflow_id, since_cursor, "
    "next_cursor, counts, errors, error_code, started_by, started_at, finished_at"
)


def _split(config: dict[str, Any] | None) -> tuple[dict[str, Any], str | None]:
    """``(config_without_ref, credential_ref)`` — the write-side normalisation."""
    cfg = json.loads(json.dumps(config or {}))  # deep copy; never mutate the caller's
    auth = cfg.get("auth")
    ref = None
    if isinstance(auth, dict):
        ref = (auth.pop("credential_ref", None) or None)
        if ref is not None:
            ref = str(ref).strip() or None
    return cfg, ref


def row_to_dict(row: Any) -> dict[str, Any]:
    """A ``kb_source`` row as the API returns it (ref merged back into config)."""
    out = dict(row)
    config = out.get("config")
    if isinstance(config, str):  # defensive: a driver without JSONB adaptation
        try:
            config = json.loads(config)
        except json.JSONDecodeError:
            config = {}
    out["config"] = config if isinstance(config, dict) else {}
    ref = out.get("credential_ref")
    if ref:
        auth = dict(out["config"].get("auth") or {})
        auth["credential_ref"] = ref
        out["config"] = {**out["config"], "auth": auth}
    return out


# ── sources ──────────────────────────────────────────────────────────────────


def list_sources(conn: Any, tenant_id: str, *, include_archived: bool = False,
                 limit: int = 100) -> list[dict[str, Any]]:
    clause = "" if include_archived else " AND status <> 'archived'"
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT {_SOURCE_COLS} FROM kb_source WHERE tenant_id = %s{clause} "
            "ORDER BY name LIMIT %s",
            (tenant_id, max(1, int(limit))),
        )
        return [row_to_dict(r) for r in cur.fetchall()]


def get_source(conn: Any, tenant_id: str, source_id: int) -> dict[str, Any] | None:
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT {_SOURCE_COLS} FROM kb_source WHERE id = %s AND tenant_id = %s",
            (int(source_id), tenant_id),
        )
        row = cur.fetchone()
    return row_to_dict(row) if row else None


def create_source(
    conn: Any, tenant_id: str, *, name: str, kind: str, config: dict[str, Any],
    schedule: str | None = None, collection_name: str = "policy",
    created_by: str = "", credential_ref: str | None = None,
) -> dict[str, Any]:
    """Insert a source. ``UNIQUE (tenant_id, name)`` → ``ValueError`` on a clash."""
    if kind not in SOURCE_KINDS:
        raise ValueError(f"kind không hợp lệ: {kind!r} (chỉ nhận {SOURCE_KINDS})")
    cfg, ref_in_config = _split(config)
    ref = (credential_ref or ref_in_config) or None
    with conn.cursor() as cur:
        cur.execute(
            "SELECT 1 FROM kb_source WHERE tenant_id = %s AND name = %s",
            (tenant_id, name),
        )
        if cur.fetchone():
            raise ValueError(f"Đã có nguồn tên {name!r} trong tenant này.")
        cur.execute(
            "INSERT INTO kb_source (tenant_id, name, kind, config, credential_ref, "
            "schedule, collection_name, created_by) "
            f"VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING {_SOURCE_COLS}",
            (tenant_id, name, kind, json.dumps(cfg), ref, schedule or None,
             collection_name or "policy", created_by or ""),
        )
        row = cur.fetchone()
    conn.commit()
    return row_to_dict(row)


def update_source(
    conn: Any, tenant_id: str, source_id: int, *, name: str | None = None,
    config: dict[str, Any] | None = None, schedule: str | None = None,
    status: str | None = None, collection_name: str | None = None,
    credential_ref: str | None = None, clear_cursor: bool = False,
) -> bool:
    """Patch a source owned by THIS tenant. Returns False when nothing matched."""
    sets: list[str] = []
    params: list[Any] = []
    if name is not None:
        sets.append("name = %s")
        params.append(name)
    if config is not None:
        cfg, ref_in_config = _split(config)
        sets.append("config = %s")
        params.append(json.dumps(cfg))
        # A config edit may also carry a new ref; an explicit argument still wins.
        if ref_in_config and credential_ref is None:
            credential_ref = ref_in_config
    if credential_ref is not None:
        sets.append("credential_ref = %s")
        params.append(credential_ref or None)
    if schedule is not None:
        sets.append("schedule = %s")
        params.append(schedule or None)
    if collection_name is not None:
        sets.append("collection_name = %s")
        params.append(collection_name or "policy")
    if status is not None:
        if status not in SOURCE_STATUSES:
            raise ValueError(f"status không hợp lệ: {status!r} (chỉ nhận {SOURCE_STATUSES})")
        sets.append("status = %s")
        params.append(status)
    if clear_cursor:
        # Re-sync from scratch: drop the watermark so the next run re-lists
        # everything (content hashes still prevent re-embedding unchanged records).
        sets.append("sync_cursor = NULL")
    if not sets:
        return get_source(conn, tenant_id, source_id) is not None
    with conn.cursor() as cur:
        cur.execute(
            f"UPDATE kb_source SET {', '.join(sets)}, updated_at = NOW() "
            "WHERE id = %s AND tenant_id = %s",
            (*params, int(source_id), tenant_id),
        )
        updated = cur.rowcount
    conn.commit()
    return bool(updated)


def set_cursor(conn: Any, tenant_id: str, source_id: int, cursor: str | None) -> None:
    """Advance the resume watermark (``None`` keeps the existing one) + stamp the
    successful sync time. Caller commits."""
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_source SET sync_cursor = COALESCE(%s, sync_cursor), "
            "last_synced_at = NOW(), updated_at = NOW() "
            "WHERE id = %s AND tenant_id = %s",
            (cursor, int(source_id), tenant_id),
        )


# ── per-record sync state ────────────────────────────────────────────────────


def load_state(conn: Any, source_id: int, external_ids: Sequence[str]) -> dict[str, dict]:
    """``{external_id: state_row}`` for the ids in this listing (one round trip)."""
    ids = [str(i) for i in external_ids if str(i or "").strip()]
    if not ids:
        return {}
    with conn.cursor() as cur:
        cur.execute(
            "SELECT external_id, external_version, external_updated_at, content_hash, "
            "       document_id, deleted_at, last_seen_at, last_error "
            "FROM kb_sync_state WHERE source_id = %s AND external_id = ANY(%s::text[])",
            (int(source_id), ids),
        )
        return {str(r["external_id"]): dict(r) for r in cur.fetchall()}


def upsert_state(
    conn: Any, tenant_id: str, source_id: int, external_id: str, *,
    external_version: str | None = None, external_updated_at: Any = None,
    content_hash: str | None = None, document_id: int | None = None,
    external_title: str = "", deleted: bool = False, last_error: str | None = None,
) -> None:
    """Record what we know about one external record. Caller commits.

    ``deleted`` sets/clears ``deleted_at``: a record that reappears at the source
    (un-deleted) must lose the tombstone, otherwise it would stay archived forever.
    """
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_sync_state (source_id, tenant_id, external_id, "
            "    external_version, external_updated_at, content_hash, document_id, "
            "    external_title, last_seen_at, deleted_at, last_error) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, NOW(), "
            "        CASE WHEN %s THEN NOW() ELSE NULL END, %s) "
            "ON CONFLICT (source_id, external_id) DO UPDATE SET "
            "    external_version = COALESCE(EXCLUDED.external_version, kb_sync_state.external_version), "
            "    external_updated_at = COALESCE(EXCLUDED.external_updated_at, kb_sync_state.external_updated_at), "
            "    content_hash = COALESCE(EXCLUDED.content_hash, kb_sync_state.content_hash), "
            "    document_id = COALESCE(EXCLUDED.document_id, kb_sync_state.document_id), "
            "    external_title = CASE WHEN EXCLUDED.external_title <> '' "
            "        THEN EXCLUDED.external_title ELSE kb_sync_state.external_title END, "
            "    last_seen_at = NOW(), "
            "    deleted_at = EXCLUDED.deleted_at, "
            "    last_error = EXCLUDED.last_error",
            (int(source_id), tenant_id, str(external_id), external_version,
             external_updated_at, content_hash, document_id, external_title or "",
             bool(deleted), (last_error or None) and str(last_error)[:500]),
        )


def archive_document(conn: Any, tenant_id: str, document_id: int,
                     *, actor: str = "", actor_role: str = "") -> bool:
    """Soft-delete a document whose source record was deleted (R-19).

    Tenant-scoped through ``kb_collection`` (``kb_document`` has no ``tenant_id``
    column), so a forged id can never archive another tenant's document. Only a
    live document is touched — re-archiving is a no-op, which keeps the sync
    idempotent.

    **Archiving retracts what the document derived** (spec kb-golden-90 R-1). This
    path used to flip the status and evict the answer cache only, so the FAQ
    generated from the document kept reading ``published`` while ``FAQ_SQL``'s
    ``d.status = 'ready'`` join made them unservable — invisible in every admin
    screen, and the KB answering "chưa tìm thấy văn bản" to questions it held
    approved answers for. On CI that cost 59 of 87 wrong golden turns from three
    documents archived here on 2026-10-15. The retraction runs in the SAME
    transaction as the status write, through the one shared rule
    (:func:`~.faq_lifecycle.sync_for_document`), and is reversed by
    :func:`restore_document` when the record comes back.
    """
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_document d SET status = 'archived', updated_at = NOW() "
            "WHERE d.id = %s AND d.status IN ('ready', 'processing') "
            "AND EXISTS (SELECT 1 FROM kb_collection c "
            "            WHERE c.id = d.collection_id AND c.tenant_id = %s)",
            (int(document_id), tenant_id),
        )
        archived = bool(cur.rowcount)
    if archived:
        from .faq_lifecycle import sync_for_document

        sync_for_document(conn, int(document_id), tenant_id=tenant_id)
        # R-22: record WHO archived this document (append-only journal, one writer).
        # doc_lifecycle_journal.journal() → faq_store.log_gate() (the sole gate writer).
        from .doc_lifecycle_journal import journal

        journal(conn, tenant_id, verb="archived", document_id=int(document_id),
                actor=actor, actor_role=actor_role)
        # R-3 (spec llm-cache-and-serving): an archived document must never be
        # served, including from the verified-answer cache. Best-effort — a cache
        # fault must not fail the archive, and the cache read revalidates document
        # status anyway (an archived doc is not ``ready`` ⇒ stale on next hit).
        try:
            from services.runtime.ai.answer_cache import evict_documents

            evict_documents(tenant_id, [int(document_id)])
        except Exception:  # noqa: BLE001 — invalidation is best-effort
            logger.debug("answer-cache evict skipped for archived doc %s",
                         document_id, exc_info=True)
    return archived


def restore_document(conn: Any, tenant_id: str, document_id: int,
                     *, actor: str = "", actor_role: str = "") -> bool:
    """Un-archive a document THIS sync had archived, because the record came back.

    Narrow on purpose: only an ``archived`` row is touched, and the caller only
    calls this when ``kb_sync_state.deleted_at`` was set — i.e. the sync itself
    tombstoned it. A document an ADMIN archived by hand (R-02 soft delete) is never
    resurrected by a sync, because no tombstone was written for it.

    **Returning to service restores what archiving retracted** (R-1): the FAQ the
    LIFECYCLE pulled (``retract_reason = source_not_effective``) are re-published in
    the same transaction, each re-verified against the current section text first.
    Human and feedback retractions are never undone — see
    :func:`~.faq_lifecycle.restore_for_document`. Without this half, one sync
    reporting a record deleted would permanently destroy every FAQ derived from it.
    """
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_document d SET status = 'ready', updated_at = NOW() "
            "WHERE d.id = %s AND d.status = 'archived' "
            "AND EXISTS (SELECT 1 FROM kb_collection c "
            "            WHERE c.id = d.collection_id AND c.tenant_id = %s)",
            (int(document_id), tenant_id),
        )
        restored = bool(cur.rowcount)
    if restored:
        from .faq_lifecycle import sync_for_document

        sync_for_document(conn, int(document_id), tenant_id=tenant_id)
        # R-22: record WHO restored this document.
        from .doc_lifecycle_journal import journal

        journal(conn, tenant_id, verb="restored", document_id=int(document_id),
                actor=actor, actor_role=actor_role)
    return restored


def link_sync_run(conn: Any, tenant_id: str, document_id: int, run_id: int) -> bool:
    """Lineage: which sync run produced this document version (ADR-0055 §2).

    Tenant-scoped through ``kb_collection`` like :func:`archive_document` /
    :func:`restore_document` — ``kb_document`` has no ``tenant_id`` column and no
    RLS, so the join is the only thing stopping a wrong id from relabelling another
    tenant's row (TD-0303).
    """
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_document d SET sync_run_id = %s "
            "WHERE d.id = %s "
            "AND EXISTS (SELECT 1 FROM kb_collection c "
            "            WHERE c.id = d.collection_id AND c.tenant_id = %s)",
            (int(run_id), int(document_id), tenant_id),
        )
        return bool(cur.rowcount)


def live_external_ids(conn: Any, source_id: int) -> list[str]:
    """External ids this source has ingested and not yet tombstoned."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT external_id FROM kb_sync_state "
            "WHERE source_id = %s AND deleted_at IS NULL ORDER BY external_id",
            (int(source_id),),
        )
        return [str(r["external_id"]) for r in cur.fetchall()]


# ── sync runs (the report journal) ───────────────────────────────────────────


def start_run(
    conn: Any, tenant_id: str, source_id: int, *, trigger: str = "manual",
    workflow_id: str = "", since_cursor: str | None = None, started_by: str = "",
) -> dict[str, Any]:
    """Open a ``running`` run row. Raises ``ValueError`` when one is already in
    flight (enforced by the partial unique index ``uq_kb_sync_run_inflight`` — the
    schema, not just this check, so two API replicas cannot both win)."""
    import psycopg

    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO kb_sync_run (source_id, tenant_id, trigger, workflow_id, "
                f"since_cursor, started_by) VALUES (%s, %s, %s, %s, %s, %s) RETURNING {_RUN_COLS}",
                (int(source_id), tenant_id, trigger, workflow_id or "",
                 since_cursor, started_by or ""),
            )
            row = dict(cur.fetchone())
        conn.commit()
        return row
    except psycopg.errors.UniqueViolation as exc:
        conn.rollback()
        raise ValueError("Nguồn này đang đồng bộ — chờ lần chạy hiện tại kết thúc.") from exc


def finish_run(
    conn: Any, tenant_id: str, run_id: int, *, status: str,
    counts: dict[str, int] | None = None, errors: Iterable[dict] | None = None,
    next_cursor: str | None = None, error_code: str | None = None,
) -> None:
    """Write the terminal report onto the run row. Caller commits.

    Errors are capped at 50 entries: the journal must stay readable, and a run with
    more than 50 broken records has a source-level problem the counts already show.
    """
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_sync_run SET status = %s, counts = %s, errors = %s, "
            "next_cursor = %s, error_code = %s, finished_at = NOW() "
            "WHERE id = %s AND tenant_id = %s",
            (status, json.dumps(counts or {}), json.dumps(list(errors or [])[:50]),
             next_cursor, (error_code or None) and str(error_code)[:64],
             int(run_id), tenant_id),
        )


def list_runs(conn: Any, tenant_id: str, source_id: int, *,
              limit: int = 20) -> list[dict[str, Any]]:
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT {_RUN_COLS} FROM kb_sync_run "
            "WHERE tenant_id = %s AND source_id = %s ORDER BY started_at DESC LIMIT %s",
            (tenant_id, int(source_id), max(1, int(limit))),
        )
        return [dict(r) for r in cur.fetchall()]


def get_run(conn: Any, tenant_id: str, run_id: int) -> dict[str, Any] | None:
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT {_RUN_COLS} FROM kb_sync_run WHERE id = %s AND tenant_id = %s",
            (int(run_id), tenant_id),
        )
        row = cur.fetchone()
    return dict(row) if row else None


def last_run(conn: Any, tenant_id: str, source_id: int) -> dict[str, Any] | None:
    runs = list_runs(conn, tenant_id, source_id, limit=1)
    return runs[0] if runs else None


def reap_stale_runs(conn: Any, tenant_id: str, source_id: int,
                    *, older_than_minutes: int = 180) -> int:
    """Close ``running`` rows older than the cap as ``failed``. Caller commits.

    A worker killed mid-run (pod evicted before the finish activity) would
    otherwise leave the in-flight row forever and the partial unique index would
    refuse every future sync. The cap is far above a legitimate run.
    """
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_sync_run SET status = 'failed', error_code = 'ABANDONED', "
            "finished_at = NOW() "
            "WHERE tenant_id = %s AND source_id = %s AND status = 'running' "
            "AND started_at < NOW() - make_interval(mins => %s)",
            (tenant_id, int(source_id), max(1, int(older_than_minutes))),
        )
        return int(cur.rowcount or 0)


__all__ = [
    "SOURCE_KINDS", "SOURCE_STATUSES", "archive_document", "create_source",
    "finish_run", "get_run", "get_source", "last_run", "list_runs", "list_sources",
    "link_sync_run", "live_external_ids", "load_state", "reap_stale_runs", "restore_document",
    "row_to_dict", "set_cursor", "start_run", "update_source", "upsert_state",
]
