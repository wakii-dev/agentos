"""The KB dictionary admin surface — ``/kb/shorthand`` (D-4; v2: R-42…R-47, ADR-0098).

Mounted as a SUB-ROUTER of ``routes_kb_admin`` (one registration in ``app.py``); the
synonym-SET routes (``routes_kb_synonym_sets``) hang under this router the same way.
RBAC gate ``kb.admin``; the level matrix is ``knowledge.dictionary_access`` (Cấp 1 only
proposes; Cấp 2 / Quản trị add, review, edit, reuse and run the bulk tools).

=========================================  ======  ===================================
``GET   /kb/shorthand``                    any     rows (``?status= ?kind= ?q=``)
``POST  /kb/shorthand``                    any     a term (Cấp 1 ⇒ proposed); a
                                                   ``kind=synonym`` pair is a 2-term set
``PATCH /kb/shorthand/{id}``               Cấp 2   approve / reject / reuse / edit
``POST  /kb/shorthand/mine``               Cấp 2   "Tìm từ mới" from refusals
``POST  /kb/shorthand/import``             Cấp 2   file (v2 lines): preview, then apply
``POST  /kb/shorthand/synonyms/mine``      Cấp 2   AI set suggestions from the corpus
=========================================  ======  ===================================

Every statement is in ``services.runtime.ai.kb_shorthand_store`` /
``kb_synonym_sets`` (the one door); this module is auth, validation and status codes.
Shared (seed) rows are read-only for everyone (409 ``SHARED_ENTRY_READONLY``).
Registered WITHOUT the ``/api`` prefix (ingress rewrite, rules.md §5.6).
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from . import _kb_db as kbdb
from . import routes_kb_synonym_sets
from ._kb_response import KbJSONResponse
from ._upload_read import read_bounded
from .auth import Principal, require_permission, tenant_of
from .routes_kb_synonym_sets import default_status, require_level, rule_call

logger = logging.getLogger("agentos.api.routes_kb_shorthand")

router = APIRouter(tags=["kb-admin"], default_response_class=KbJSONResponse)


class ShorthandBody(BaseModel):
    term: str = Field(..., min_length=1, max_length=64)
    expansion: str = Field(default="", max_length=200)
    #: ``None`` ⇒ ``active`` for Cấp 2 / Quản trị, ``proposed`` for Cấp 1.
    status: str | None = Field(default=None, max_length=20)
    kind: str = Field(default="abbreviation", max_length=20)
    note: str = Field(default="", max_length=300)


class ShorthandPatch(BaseModel):
    status: str | None = Field(default=None, max_length=20)
    expansion: str | None = Field(default=None, max_length=200)
    kind: str | None = Field(default=None, max_length=20)


class MineBody(BaseModel):
    limit: int = Field(default=0, ge=0, le=200)
    lookback: int = Field(default=0, ge=0, le=5000)


class SynonymMineBody(BaseModel):
    document_id: int = Field(default=0, ge=0)
    limit: int = Field(default=0, ge=0, le=50)


@router.get("/kb/shorthand")
async def list_shorthand(
    status: str | None = None, kind: str | None = None, q: str | None = None,
    limit: int = 0, p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """Shared rows + own rows. ``?q=`` = case-insensitive substring of the term or its
    meaning. Each row: ``shared`` (read-only), ``group_id`` (its synonym set),
    ``row_version``. ``my_level`` = the caller's dictionary level."""
    from services.runtime.ai import kb_shorthand_store as store
    from services.runtime.knowledge import dictionary_access as access

    level = require_level(p, access.ACTION_PROPOSE)
    tenant_id = tenant_of(p)
    for name, value, allowed in (("status", status, store.STATUSES),
                                 ("kind", kind, store.KINDS)):
        if value and value not in allowed:
            raise HTTPException(422, {"error": "VALIDATION_ERROR",
                                      "fields": {name: f"phải thuộc {list(allowed)}"}})
    page = kbdb.clamp_limit(limit or store.LIST_LIMIT, maximum=store.MAX_LIST_LIMIT)
    needle = (q or "").strip().lower()
    with kbdb.kb_connection() as conn:
        rows = store.list_shorthand(conn, tenant_id, status=status, kind=kind,
                                    limit=store.MAX_LIST_LIMIT if needle else page)
    if needle:
        rows = [r for r in rows if needle in str(r.get("term") or "").lower()
                or needle in str(r.get("expansion") or "").lower()][:page]
    return {"shorthand": [{**r, "shared": r.get("tenant_id") is None} for r in rows],
            "count": len(rows), "statuses": list(store.STATUSES),
            "kinds": list(store.KINDS), "my_level": level}


@router.post("/kb/shorthand")
async def create_shorthand(
    body: ShorthandBody, p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """Add a term for the caller's tenant. 409 ``TERM_EXISTS`` (a meaning exists —
    PATCH it) · ``SHARED_ENTRY_READONLY`` · ``SYNONYM_TERM_TAKEN``; 422
    ``EXPANSION_REQUIRED``. ``kind='synonym'`` creates the 2-term set {term, expansion}
    (answer carries ``set``). A rejected row of the same term is reused."""
    from services.runtime.ai import kb_shorthand_store as store
    from services.runtime.ai import kb_synonym_sets as sets
    from services.runtime.knowledge import dictionary_access as access

    level = require_level(p, access.ACTION_PROPOSE)
    status = default_status(level, body.status)
    tenant_id = tenant_of(p)
    kind = body.kind.strip()
    if kind not in store.KINDS:
        raise HTTPException(422, {"error": "VALIDATION_ERROR",
                                  "fields": {"kind": f"phải thuộc {list(store.KINDS)}"}})
    with kbdb.kb_connection() as conn:
        if kind == store.KIND_SYNONYM:
            made = rule_call(lambda: sets.create_set(
                conn, tenant_id, [body.term, body.expansion], status=status,
                actor=p.username, note=body.note))
            row = next(r for r in store.list_shorthand(conn, tenant_id, kind=kind,
                                                       limit=store.MAX_LIST_LIMIT)
                       if r["term"] == store.norm_term(body.term))
            return {**row, "shared": False, "set": made}
        row = rule_call(lambda: store.create_shorthand(
            conn, tenant_id, term=body.term, expansion=body.expansion, status=status,
            note=body.note, created_by=p.username))
    logger.info("kb shorthand create tenant=%s term=%s status=%s actor=%s",
                tenant_id, row["term"], row["status"], p.username)
    return {**row, "shared": False}


@router.patch("/kb/shorthand/{row_id}")
async def patch_shorthand(
    row_id: int, body: ShorthandPatch,
    p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """Review (Cấp 2 / Quản trị): ``status`` active = approve / reuse, rejected = bỏ;
    ``expansion`` = fix the meaning. A synonym-set member is decided with its set (a
    pending addition to a live set alone). 404 unknown · 409 ``SHARED_ENTRY_READONLY``
    · 422 ``EXPANSION_REQUIRED``."""
    from services.runtime.ai import kb_shorthand_store as store
    from services.runtime.knowledge import dictionary_access as access

    require_level(p, access.ACTION_REVIEW)
    tenant_id = tenant_of(p)
    with kbdb.kb_connection() as conn:
        row = rule_call(lambda: store.update_shorthand(
            conn, tenant_id, row_id,
            status=body.status.strip() if body.status is not None else None,
            expansion=body.expansion,
            kind=body.kind.strip() if body.kind is not None else None, actor=p.username))
        if row is None:
            visible = store.get_shorthand(conn, tenant_id, row_id)
            if visible is None:
                raise HTTPException(404, {"error": "SHORTHAND_NOT_FOUND"})
            raise HTTPException(409, {"error": store.CODE_SHARED_READONLY,
                                      "term": visible["term"],
                                      "message_vi": "Mục dùng chung chỉ đọc."})
    logger.info("kb shorthand review tenant=%s id=%s status=%s actor=%s",
                tenant_id, row_id, row["status"], p.username)
    return {**row, "shared": False}


@router.post("/kb/shorthand/mine")
async def mine_shorthand(
    body: MineBody | None = None, p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """"Tìm từ mới" (Cấp 2 / Quản trị): unknown tokens of refused questions → proposed,
    meaning EMPTY (filled before approval). Re-run safe."""
    from services.runtime.ai import kb_shorthand_mining as miner
    from services.runtime.knowledge import dictionary_access as access

    require_level(p, access.ACTION_BULK)
    tenant_id = tenant_of(p)
    opts = body or MineBody()
    with kbdb.kb_connection() as conn:
        result = miner.mine_proposals(
            conn, tenant_id, limit=opts.limit or miner.MINE_MAX_PROPOSALS,
            lookback=opts.lookback or miner.MINE_LOOKBACK, created_by=p.username)
    logger.info("kb shorthand mine tenant=%s scanned=%d proposed=%d actor=%s",
                tenant_id, result["scanned"], len(result["proposed"]), p.username)
    return result


@router.post("/kb/shorthand/import")
async def import_shorthand(
    file: UploadFile = File(...), dry_run: bool = Form(default=True),
    mode: str = Form(default="keep"),
    p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """Bulk import (Cấp 2 / Quản trị). ``dry_run=true`` (default) = preview only: each
    line ``new`` / ``overwrite`` / ``skip`` / ``error`` + ``reason``. ``mode`` =
    ``keep`` (default) | ``overwrite``. ``dry_run=false`` writes the ``new`` +
    ``overwrite`` lines in one transaction (new lines ⇒ Đề xuất)."""
    from services.runtime.knowledge import dictionary_access as access

    from . import _kb_shorthand_import as importer

    require_level(p, access.ACTION_BULK)
    tenant_id = tenant_of(p)
    data = await read_bounded(file, importer.MAX_IMPORT_BYTES)
    try:
        name = importer.safe_name(file.filename)  # sanitized: basename only (§6.5)
        with kbdb.kb_connection() as conn:
            plan = importer.build_plan(conn, tenant_id, data, name, mode=mode)
            if dry_run:
                return {**plan, "applied": None, "dry_run": True}
            result = rule_call(lambda: importer.apply_plan(conn, tenant_id, plan,
                                                           created_by=p.username))
    except importer.ImportFileError as exc:
        raise HTTPException(422, {"error": "SHORTHAND_IMPORT_FILE_INVALID",
                                  "detail": str(exc)})
    except ValueError as exc:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "detail": str(exc)})
    logger.info("kb shorthand import tenant=%s file=%s applied=%s actor=%s",
                tenant_id, result["filename"], result["applied"], p.username)
    return {**result, "dry_run": False}


@router.post("/kb/shorthand/synonyms/mine")
async def mine_synonyms(
    body: SynonymMineBody | None = None,
    p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """AI set suggestions from the corpus (Cấp 2 / Quản trị) — ``proposed`` only,
    idempotent per set; ``skipped`` carries the reason of every pair not written.
    The model being down is ``llm.available=false`` with a reason, not an error."""
    from services.runtime.ai import kb_synonym_mining as mining
    from services.runtime.knowledge import dictionary_access as access

    require_level(p, access.ACTION_BULK)
    tenant_id = tenant_of(p)
    opts = body or SynonymMineBody()
    with kbdb.kb_connection() as conn:
        result = mining.propose(
            conn, tenant_id, document_id=opts.document_id or None,
            created_by=p.username, limit=opts.limit or mining.MAX_PAIRS)
    logger.info("kb synonym mine tenant=%s doc=%s proposed=%d sample=%d llm=%s actor=%s",
                tenant_id, opts.document_id, len(result["proposed"]),
                len(result["sample"]), result["llm"]["available"], p.username)
    return result


router.include_router(routes_kb_synonym_sets.router)

__all__ = ["router"]
