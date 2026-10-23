"""The chat-shorthand dictionary admin surface — ``/kb/shorthand`` (D-4).

Mounted as a SUB-ROUTER of ``routes_kb_admin`` (same pattern as ``routes_kb_ocr``
/ ``routes_kb_sources``): one ``kb.admin`` surface, one registration in ``app.py``.
It lives in its own module because it is a distinct lifecycle — a dictionary of
wording, reviewed by a human — rather than document metadata.

=========================================  ==========  ==========================
``GET   /kb/shorthand``                    kb.admin    dictionary + proposals
                                                       (``?status=``, ``?kind=``)
``POST  /kb/shorthand``                    kb.admin    add / correct a term
``PATCH /kb/shorthand/{id}``               kb.admin    review: status/expansion/kind
``POST  /kb/shorthand/mine``               kb.admin    propose terms from refusals
``POST  /kb/shorthand/import``             kb.admin    bulk CSV/XLSX (R-18): preview
                                                       with ``dry_run=true``, then apply
``POST  /kb/shorthand/synonyms/mine``      kb.admin    synonym proposals from the
                                                       corpus + sample set (R-27)
=========================================  ==========  ==========================

The review of a PROPOSAL — whatever proposed it — is the endpoints that already
exist: ``GET /kb/shorthand?status=proposed&kind=synonym`` lists them,
``PATCH /kb/shorthand/{id}`` with ``status='active'`` accepts (optionally fixing the
expansion) and ``status='rejected'`` refuses. No accept/reject endpoint was minted
for R-27: a mined row is an ordinary dictionary row in ``proposed``, and a second
review door would be a second place for the HITL rule to drift.

Registered WITHOUT the ``/api`` prefix (ingress rewrite, rules.md §5.6).

Every statement is in ``services.runtime.ai.kb_shorthand_store`` (the single door
to the table, shared with the runtime read path); this module is the thin HTTP
shell: auth, validation, status codes. Writes are TENANT-SCOPED — the shared seed
rows are visible to everyone and editable by nobody through this API, because one
tenant's admin must not change the wording another tenant's questions are
normalised with. To change a shared term for your own tenant, ``POST`` the same
``term``: that creates a tenant override (409 tells you so).
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from . import _kb_db as kbdb
from ._kb_response import KbJSONResponse
from ._upload_read import read_bounded
from .auth import Principal, require_permission, tenant_of

logger = logging.getLogger("agentos.api.routes_kb_shorthand")

router = APIRouter(tags=["kb-admin"], default_response_class=KbJSONResponse)


class ShorthandBody(BaseModel):
    """``status`` / ``source`` / ``kind`` are validated against the store's
    vocabulary, not re-declared here as a pattern — one vocabulary, one place."""

    term: str = Field(..., min_length=1, max_length=64)
    expansion: str = Field(default="", max_length=200)
    status: str = Field(default="active", max_length=20)
    #: R-8 — ``abbreviation`` replaces the matched word, ``synonym`` is ADDED to the
    #: retrieval query. Defaults to ``abbreviation`` so an existing client that
    #: knows nothing about kinds keeps its exact behaviour.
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
    """R-27. ``document_id`` narrows the scan to one document ("gợi ý cho văn bản
    này"); it is tenant-checked in SQL, never trusted from the body."""

    document_id: int = Field(default=0, ge=0)
    limit: int = Field(default=0, ge=0, le=50)


@router.get("/kb/shorthand")
async def list_shorthand(
    status: str | None = None, kind: str | None = None, q: str | None = None,
    limit: int = 0,
    p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """The dictionary visible to the caller's tenant: shared rows + own overrides.

    ``?status=proposed`` is the review worklist; ``?kind=synonym`` the "đồng nghĩa"
    tab (R-8). ``?q=`` is the "ô tìm" (R-24): a case-insensitive substring over the
    term AND its expansion (same shape as the FAQ list's ``search`` —
    ``faq_store.list_faq`` ``q``: ``question ILIKE OR answer ILIKE``), so an admin
    with a long dictionary can find "ctv" without scrolling. ``shared`` on each row
    says the row belongs to the shared seed and is read-only here (PATCH it → 409)."""
    from services.runtime.ai import kb_shorthand_store as store

    tenant_id = tenant_of(p)
    if status and status not in store.STATUSES:
        raise HTTPException(422, {
            "error": "VALIDATION_ERROR",
            "fields": {"status": f"phải thuộc {list(store.STATUSES)}"},
        })
    if kind and kind not in store.KINDS:
        raise HTTPException(422, {
            "error": "VALIDATION_ERROR",
            "fields": {"kind": f"phải thuộc {list(store.KINDS)}"},
        })
    page = kbdb.clamp_limit(limit or store.LIST_LIMIT, maximum=store.MAX_LIST_LIMIT)
    needle = (q or "").strip().lower()
    with kbdb.kb_connection() as conn:
        # When a search term is given, read the tenant's full window at the store's
        # ceiling and filter in the shell, THEN clamp to the page — so "find ctv"
        # cannot miss a match that fell past the first ``page`` rows. The predicate
        # mirrors ``faq_store.list_faq`` ``q`` (ILIKE term OR expansion); the store's
        # own ``q`` param belongs to T-5's owner of ``kb_shorthand_store`` this
        # stage, so the filter lives here, over that store's existing read.
        read_limit = store.MAX_LIST_LIMIT if needle else page
        rows = store.list_shorthand(conn, tenant_id, status=status, kind=kind,
                                    limit=read_limit)
    if needle:
        rows = [r for r in rows
                if needle in str(r.get("term") or "").lower()
                or needle in str(r.get("expansion") or "").lower()][:page]
    return {"shorthand": [{**r, "shared": r.get("tenant_id") is None} for r in rows],
            "count": len(rows), "statuses": list(store.STATUSES),
            "kinds": list(store.KINDS)}


@router.post("/kb/shorthand")
async def create_shorthand(
    body: ShorthandBody, p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """Add a term — or correct one — for the caller's TENANT.

    Upsert on ``(tenant, term)``: re-posting the same term edits that tenant row,
    which is also how a tenant overrides a shared seed entry. ``status='active'``
    requires an expansion (422 otherwise); the DB CHECK is the backstop.
    ``kind='synonym'`` makes the term WIDEN the retrieval query instead of
    replacing the word (R-8).
    """
    from services.runtime.ai import kb_shorthand_store as store

    tenant_id = tenant_of(p)
    try:
        with kbdb.kb_connection() as conn:
            row = store.create_shorthand(
                conn, tenant_id, term=body.term, expansion=body.expansion,
                status=body.status.strip(), kind=body.kind.strip(),
                note=body.note, created_by=p.username)
    except ValueError as exc:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "detail": str(exc)})
    logger.info("kb shorthand upsert tenant=%s term=%s kind=%s status=%s actor=%s",
                tenant_id, row["term"], row["kind"], row["status"], p.username)
    return {**row, "shared": False}


@router.patch("/kb/shorthand/{row_id}")
async def patch_shorthand(
    row_id: int, body: ShorthandPatch,
    p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """The review decision on a proposal: promote, reject, fix the expansion, or
    reclassify it (``kind``).

    404 when the tenant cannot see the row at all; 409 when it is a SHARED seed row
    (immutable here — ``POST`` the same term to create a tenant override instead),
    so an admin can never believe they changed something they did not.
    """
    from services.runtime.ai import kb_shorthand_store as store

    tenant_id = tenant_of(p)
    try:
        with kbdb.kb_connection() as conn:
            row = store.update_shorthand(
                conn, tenant_id, row_id,
                status=body.status.strip() if body.status is not None else None,
                expansion=body.expansion,
                kind=body.kind.strip() if body.kind is not None else None,
                actor=p.username)
            if row is None:
                visible = store.get_shorthand(conn, tenant_id, row_id)
                if visible is None:
                    raise HTTPException(404, {"error": "SHORTHAND_NOT_FOUND"})
                raise HTTPException(409, {
                    "error": "SHORTHAND_SHARED_READONLY", "term": visible["term"],
                    "detail": ("mục dùng chung không sửa trực tiếp — POST cùng term "
                               "để tạo bản ghi riêng cho tenant"),
                })
    except ValueError as exc:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "detail": str(exc)})
    logger.info("kb shorthand review tenant=%s id=%s term=%s kind=%s status=%s actor=%s",
                tenant_id, row_id, row["term"], row["kind"], row["status"], p.username)
    return {**row, "shared": False}


@router.post("/kb/shorthand/mine")
async def mine_shorthand(
    body: MineBody | None = None,
    p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """Propose new terms from the refused-question backlog (deterministic, no LLM).

    Tokens employees typed in questions we could not answer, which the tenant's
    corpus vocabulary does not contain and the dictionary has never seen, are
    written as ``proposed`` with an EMPTY expansion for a human to fill in. Safe to
    re-run: already-known and already-rejected terms are anti-joined out.
    """
    from services.runtime.ai import kb_shorthand_store as store

    tenant_id = tenant_of(p)
    opts = body or MineBody()
    with kbdb.kb_connection() as conn:
        result = store.mine_proposals(
            conn, tenant_id, limit=opts.limit or store.MINE_MAX_PROPOSALS,
            lookback=opts.lookback or store.MINE_LOOKBACK, created_by=p.username)
    logger.info("kb shorthand mine tenant=%s scanned=%d proposed=%d actor=%s",
                tenant_id, result["scanned"], len(result["proposed"]), p.username)
    return result


@router.post("/kb/shorthand/import")
async def import_shorthand(
    file: UploadFile = File(...), dry_run: bool = Form(default=True),
    conflict: str = Form(default="keep"),
    p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """Bulk-import the dictionary from a CSV/XLSX file (R-18 + R-24).

    ``dry_run=true`` (the DEFAULT) is a pure preview: every line comes back with its
    spreadsheet line number and an action — ``new``, ``update`` (an expansion the
    assistant is using today would be overwritten), ``duplicate`` (already there,
    nothing to do) or ``error`` with the reason. The summary adds ``would_write`` /
    ``would_skip`` for the chosen ``conflict`` policy so the admin sees how many
    lines will be skipped before anything is written. Nothing is written.

    ``conflict`` (R-24, B Q23 = (a)) is the policy on lines that would OVERWRITE a
    live wording (``update`` lines). ``keep`` (the DEFAULT) leaves every existing
    expansion as it is and skips those lines; ``upsert`` is the deliberate overwrite
    where the file wins. ``new`` lines always land under either policy.

    ``dry_run=false`` writes the lines the policy allows in ONE transaction and
    skips the rest, so a bad line cannot leave half a dictionary behind and
    re-importing the same file adds nothing. Imported rows are ``active`` — the
    admin uploading their own list IS the review — and take effect on the next
    question.
    """
    from . import _kb_shorthand_import as importer

    tenant_id = tenant_of(p)
    data = await read_bounded(file, importer.MAX_IMPORT_BYTES)
    try:
        # sanitized: importer.safe_name → PurePosixPath(...).name, rejects a path,
        # a dot-prefixed name and control characters before the name is ever echoed
        # back or logged (§6.5). ``build_plan`` re-applies it (idempotent) so any
        # other caller is covered too.
        name = importer.safe_name(file.filename)  # sanitized
        with kbdb.kb_connection() as conn:
            plan = importer.build_plan(conn, tenant_id, data, name, conflict=conflict)
            if dry_run:
                return {**plan, "applied": None, "dry_run": True}
            result = importer.apply_plan(conn, tenant_id, plan,
                                         created_by=p.username, conflict=conflict)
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
    """Propose SYNONYM pairs from the ingested corpus (R-27) — HITL, never applied.

    The model reads a bounded window of the tenant's ``ready`` documents (one
    document with ``document_id``) and offers pairs of wordings for the same thing;
    only pairs whose terms are plain phrases AND whose wording is anchored in that
    window are kept, and every accepted pair lands as ``proposed`` for both
    directions. The sample set is seeded on every call (idempotent), so the review
    list is never empty and the feature still works when the model is down —
    ``llm.available=false`` with a reason, not a silent empty result.

    Review them with ``GET /kb/shorthand?status=proposed&kind=synonym`` and
    ``PATCH /kb/shorthand/{id}``; nothing here reaches a question until then.
    """
    from services.runtime.ai import kb_synonym_mining as mining

    tenant_id = tenant_of(p)
    opts = body or SynonymMineBody()
    with kbdb.kb_connection() as conn:
        result = mining.propose(
            conn, tenant_id, document_id=opts.document_id or None,
            created_by=p.username, limit=opts.limit or mining.MAX_PAIRS)
    logger.info("kb synonym mine tenant=%s doc=%s proposed=%d sample=%d llm=%s "
                "actor=%s", tenant_id, opts.document_id, len(result["proposed"]),
                len(result["sample"]), result["llm"]["available"], p.username)
    return result


__all__ = ["router"]
