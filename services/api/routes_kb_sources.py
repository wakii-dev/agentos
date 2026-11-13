"""KB source endpoints — declarative connectors + sync (spec T-15/T-16, R-19).

Mounted as a SUB-ROUTER of ``routes_kb_admin`` (one ``kb.admin`` surface, and
``app.py`` stays at its size ceiling). Registered WITHOUT the ``/api`` prefix
(ingress rewrite, rules.md §5.6); every route carries ``require_permission``.

=========================================  ==========  ==========================
``GET/POST  /kb/sources``                  kb.admin    list / create (+schema check)
``GET/PATCH /kb/sources/{id}``             kb.admin    detail (+last report) / edit
``PUT       /kb/sources/{id}/credential``  kb.admin    store the secret in the vault
``POST      /kb/sources/{id}/sync``        kb.admin    "sync now" → Temporal
``GET       /kb/sources/{id}/runs``        kb.admin    sync report history
=========================================  ==========  ==========================

**Source sync is OFF for every tenant** (spec kb-doc-faq-lifecycle v2 R-35 / D-21, B
OQ-11): every WRITE here (create, edit, credential, "sync now") answers **409
``SOURCE_SYNC_DISABLED``** before touching anything, and nothing else starts
``KbSyncSourceWorkflow`` (no schedule exists), so no sync can run. Reads stay for
history. The connector code is kept on purpose — turning it back on is a code change +
ADR, not a flag (D-21).

Two contracts worth stating out loud:

* **the config never holds a secret.** ``auth.credential_ref`` is a vault KEY, and
  a ref pasted by an admin is refused unless it provably belongs to this tenant
  (``connectors.credentials.assert_ref_for_tenant``). ``PUT …/credential`` is the
  only way a secret VALUE enters, it goes straight into the Fernet vault, and no
  endpoint ever returns it.
* **the sync run row is opened by the API, not by the worker.** A unique partial
  index makes "one run in flight per source" a schema guarantee, so a double-click
  (or a second API replica) gets 409 instead of a doubled ingest.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import _kb_db as kbdb
from ._kb_response import KbJSONResponse
from .auth import Principal, require_permission, tenant_of

logger = logging.getLogger("agentos.api.routes_kb_sources")

router = APIRouter(tags=["kb-admin"], default_response_class=KbJSONResponse)

#: 409 code of every source write while sync is off (R-35).
CODE_SOURCE_SYNC_DISABLED = "SOURCE_SYNC_DISABLED"


def refuse_source_write() -> None:
    """409 ``SOURCE_SYNC_DISABLED`` — the first statement of every write route (R-35)."""
    raise HTTPException(409, {
        "error": CODE_SOURCE_SYNC_DISABLED,
        "message_vi": "Đồng bộ nguồn đã tắt cho mọi đơn vị — văn bản chỉ vào KB bằng tải "
                      "tệp hoặc liên kết QMS (đọc một lần lúc tải lên)."})


class SourceBody(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    kind: str = Field(default="connector", max_length=20)
    config: dict = Field(default_factory=dict)
    collection_name: str = Field(default=kbdb.DEFAULT_COLLECTION, max_length=120)
    #: Advisory cron/period text shown on the admin screen (nothing fires it yet —
    #: "sync now" is the trigger; see the scheduling tech-debt row).
    schedule: str | None = Field(default=None, max_length=120)


class SourcePatch(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    config: dict | None = None
    collection_name: str | None = Field(default=None, max_length=120)
    schedule: str | None = Field(default=None, max_length=120)
    status: str | None = Field(default=None, max_length=20)
    #: Drop the resume watermark so the next sync re-lists everything (content
    #: hashes still prevent re-embedding unchanged records).
    reset_cursor: bool = False


class CredentialBody(BaseModel):
    #: Which auth kind the secret is for — decides the vault secret kind.
    auth_kind: str = Field(..., max_length=40)
    secret: str = Field(..., min_length=1, max_length=4096)


def _validate_config(config: dict, *, tenant_id: str, kind: str) -> dict:
    """JSON-Schema + tenant checks, as a 422 the admin screen can render per field."""
    from services.runtime.knowledge.connectors import validate_connector_config
    from services.runtime.knowledge.connectors.base import ConnectorError
    from services.runtime.knowledge.connectors.config_schema import ConnectorConfigError
    from services.runtime.knowledge.connectors.credentials import assert_ref_for_tenant

    if kind != "connector":
        return config or {}
    try:
        validate_connector_config(config)
    except ConnectorConfigError as exc:
        raise HTTPException(422, {"error": "VALIDATION_ERROR",
                                  "fields": {exc.field: exc.detail}})
    ref = ((config.get("auth") or {}).get("credential_ref") or "").strip()
    if ref:
        try:
            assert_ref_for_tenant(ref, tenant_id)
        except ConnectorError as exc:
            raise HTTPException(422, {
                "error": "VALIDATION_ERROR",
                "fields": {"auth.credential_ref": str(exc)}})
    scope_ids = [int(s) for s in (config.get("defaults") or {}).get("scope_ids") or []]
    with kbdb.kb_connection() as conn:
        kbdb.assert_scopes_visible(conn, tenant_id, scope_ids)
    return config


# ── CRUD ─────────────────────────────────────────────────────────────────────


@router.get("/kb/sources")
async def list_sources(
    include_archived: bool = False, limit: int = kbdb.LIST_LIMIT,
    p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """Sources + their last sync report (the admin screen's whole first render)."""
    from services.runtime.knowledge import source_store

    tenant_id = tenant_of(p)
    with kbdb.kb_connection() as conn:
        rows = source_store.list_sources(
            conn, tenant_id, include_archived=include_archived,
            limit=kbdb.clamp_limit(limit))
        for row in rows:
            row["last_run"] = source_store.last_run(conn, tenant_id, int(row["id"]))
    return {"sources": rows, "trusted_hosts_source": _trusted_hosts_source()}


def _trusted_hosts_source() -> str:
    from .config_flags_extra import kb_connector_trusted_hosts_source

    return kb_connector_trusted_hosts_source()


@router.post("/kb/sources")
async def create_source(
    body: SourceBody, p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """Create a source. The config is schema-validated HERE so a typo is a 422 now,
    not an empty sync run hours later (ADR-0055 §1)."""
    refuse_source_write()
    from services.runtime.knowledge import source_store

    tenant_id = tenant_of(p)
    config = _validate_config(body.config or {}, tenant_id=tenant_id, kind=body.kind)
    try:
        with kbdb.kb_connection() as conn:
            row = source_store.create_source(
                conn, tenant_id, name=body.name.strip(), kind=body.kind,
                config=config, schedule=(body.schedule or "").strip() or None,
                collection_name=body.collection_name or kbdb.DEFAULT_COLLECTION,
                created_by=p.username)
    except ValueError as exc:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "detail": str(exc)})
    logger.info("kb source created tenant=%s id=%s kind=%s", tenant_id, row["id"],
                body.kind)
    return row


@router.get("/kb/sources/{source_id}")
async def get_source(
    source_id: int, p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    from services.runtime.knowledge import source_store

    tenant_id = tenant_of(p)
    with kbdb.kb_connection() as conn:
        row = source_store.get_source(conn, tenant_id, source_id)
        if row is None:
            raise HTTPException(404, {"error": "SOURCE_NOT_FOUND"})
        row["last_run"] = source_store.last_run(conn, tenant_id, source_id)
    return row


@router.patch("/kb/sources/{source_id}")
async def patch_source(
    source_id: int, body: SourcePatch,
    p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    refuse_source_write()
    from services.runtime.knowledge import source_store

    tenant_id = tenant_of(p)
    with kbdb.kb_connection() as conn:
        current = source_store.get_source(conn, tenant_id, source_id)
    if current is None:
        raise HTTPException(404, {"error": "SOURCE_NOT_FOUND"})
    config = None
    if body.config is not None:
        config = _validate_config(body.config, tenant_id=tenant_id,
                                  kind=str(current.get("kind") or "connector"))
    try:
        with kbdb.kb_connection() as conn:
            ok = source_store.update_source(
                conn, tenant_id, source_id, name=body.name, config=config,
                schedule=body.schedule, status=body.status,
                collection_name=body.collection_name,
                clear_cursor=body.reset_cursor)
            if not ok:
                raise HTTPException(404, {"error": "SOURCE_NOT_FOUND"})
            return source_store.get_source(conn, tenant_id, source_id) or {}
    except ValueError as exc:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "detail": str(exc)})


@router.put("/kb/sources/{source_id}/credential")
async def set_credential(
    source_id: int, body: CredentialBody,
    p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """Store the source's secret in the ENCRYPTED vault; return only its ref.

    The value is never persisted in ``config``, never logged and never echoed back
    — the same contract as the fetch-op credential endpoint
    (``routes_teams_specs.set_fetch_secret``), on the same vault.
    """
    refuse_source_write()
    from services.runtime.knowledge import source_store
    from services.runtime.knowledge.connectors.base import ConnectorError
    from services.runtime.knowledge.connectors.credentials import put_source_secret
    from services.runtime.session_vault import SessionVault

    tenant_id = tenant_of(p)
    with kbdb.kb_connection() as conn:
        if source_store.get_source(conn, tenant_id, source_id) is None:
            raise HTTPException(404, {"error": "SOURCE_NOT_FOUND"})
    try:
        ref = put_source_secret(
            SessionVault(), tenant_id=tenant_id, source_id=source_id,
            auth_kind=body.auth_kind, secret=body.secret, actor=p.username)
    except (ConnectorError, ValueError) as exc:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "detail": str(exc)})
    with kbdb.kb_connection() as conn:
        source_store.update_source(conn, tenant_id, source_id, credential_ref=ref)
    logger.info("kb source credential stored tenant=%s source=%s kind=%s",
                tenant_id, source_id, body.auth_kind)
    return {"source_id": source_id, "credential_ref": ref}


# ── sync ─────────────────────────────────────────────────────────────────────


@router.post("/kb/sources/{source_id}/sync")
async def sync_now(
    source_id: int, p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """Open a run row and start :class:`KbSyncSourceWorkflow`.

    The row is opened FIRST: it is what the unique partial index uses to refuse a
    concurrent run (409), and it is the report the screen polls even if the
    workflow has not been scheduled yet.
    """
    refuse_source_write()
    from services.runtime.kb_sync_workflow import KB_SYNC_WORKFLOW
    from services.runtime.knowledge import source_store

    from . import _kb_upload as kbup

    tenant_id = tenant_of(p)
    with kbdb.kb_connection() as conn:
        source = source_store.get_source(conn, tenant_id, source_id)
        if source is None:
            raise HTTPException(404, {"error": "SOURCE_NOT_FOUND"})
        if source.get("status") != "active":
            raise HTTPException(409, {
                "error": "SOURCE_NOT_ACTIVE",
                "detail": f"Nguồn đang ở trạng thái '{source.get('status')}' — "
                          "chuyển về 'active' trước khi đồng bộ."})
        # Close a run abandoned by a killed worker, else the in-flight index would
        # refuse every future sync for this source.
        if source_store.reap_stale_runs(conn, tenant_id, source_id):
            conn.commit()
        try:
            run = source_store.start_run(
                conn, tenant_id, source_id, trigger="manual",
                since_cursor=source.get("sync_cursor"), started_by=p.username)
        except ValueError as exc:
            raise HTTPException(409, {"error": "SYNC_IN_PROGRESS", "detail": str(exc)})

    workflow_id = f"kb-sync-{source_id}-{run['id']}"
    client = await _temporal_client()
    if client is None:
        with kbdb.kb_connection() as conn:
            source_store.finish_run(conn, tenant_id, int(run["id"]), status="failed",
                                    error_code="TEMPORAL_UNAVAILABLE")
            conn.commit()
        raise HTTPException(503, {
            "error": "TEMPORAL_UNAVAILABLE",
            "detail": "Hàng đợi xử lý không khả dụng — chưa thể đồng bộ."})
    payload = {"tenant_id": tenant_id, "source_id": source_id,
               "run_id": int(run["id"])}
    try:
        await client.start_workflow(KB_SYNC_WORKFLOW, payload, id=workflow_id,
                                    task_queue=kbup.TASK_QUEUE)
    except Exception as exc:  # noqa: BLE001 — canonical API error + close the row
        with kbdb.kb_connection() as conn:
            source_store.finish_run(conn, tenant_id, int(run["id"]), status="failed",
                                    error_code="DISPATCH_FAILED",
                                    errors=[{"message": str(exc)[:300]}])
            conn.commit()
        logger.error("kb sync dispatch failed (source=%s): %s", source_id, exc)
        raise HTTPException(502, {"error": "SYNC_DISPATCH_FAILED",
                                  "detail": f"Không gửi được việc đồng bộ: {exc}"})
    with kbdb.kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE kb_sync_run SET workflow_id = %s WHERE id = %s "
                        "AND tenant_id = %s",
                        (workflow_id, int(run["id"]), tenant_id))
        conn.commit()
    logger.info("kb sync started tenant=%s source=%s run=%s", tenant_id, source_id,
                run["id"])
    return {"run_id": int(run["id"]), "workflow_id": workflow_id,
            "status": "running", "source_id": source_id}


async def _temporal_client():
    """Monkeypatchable Temporal accessor (same seam as ``routes_kb_admin``)."""
    from .app import _get_temporal_client as app_client

    return await app_client()


@router.get("/kb/sources/{source_id}/runs")
async def list_runs(
    source_id: int, limit: int = 20,
    p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """Sync report history — the journal ADR-0055 §2 requires."""
    from services.runtime.knowledge import source_store

    tenant_id = tenant_of(p)
    with kbdb.kb_connection() as conn:
        if source_store.get_source(conn, tenant_id, source_id) is None:
            raise HTTPException(404, {"error": "SOURCE_NOT_FOUND"})
        runs = source_store.list_runs(conn, tenant_id, source_id,
                                      limit=kbdb.clamp_limit(limit, maximum=100))
    return {"runs": runs, "source_id": source_id}


__all__ = ["CODE_SOURCE_SYNC_DISABLED", "refuse_source_write", "router"]
