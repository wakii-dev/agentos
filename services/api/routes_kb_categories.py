"""Business-category catalog — ``/kb/categories`` (spec ``kb-feedback-wave`` R-12).

Mounted as a SUB-ROUTER of ``routes_kb_admin`` (same pattern as ``routes_kb_ocr``):
one surface, one registration in ``app.py``. Registered WITHOUT the ``/api`` prefix
(ingress rewrite, rules.md §5.6).

=====================================  ==========  =================================
``GET   /kb/categories``               kb.read     list (shared + own tenant)
``POST  /kb/categories``               kb.config   create / re-word as a tenant override
``PATCH /kb/categories/{id}``          kb.config   rename · reorder · archive
=====================================  ==========  =================================

Writes are **configuration** (spec kb-doc-faq-lifecycle v2 R-26): only ``kb.config``
(platform.admin) writes the catalogue; Cấp 1 / Cấp 2 (``kb.admin``) read it. The owner
department decides which department's Cấp 1 / Cấp 2 approve a category's documents and
FAQ, so it is REQUIRED (R-25 / D-17): a write that would leave a category without a
valid department (English kebab-case, the SSO department id) answers **422**
``DEPARTMENT_REQUIRED`` before the DB CHECK ``kb_category_owner_department_chk`` (the
last net) could turn it into a 500.

Categories are **data, not code** (AD-3): HR/AF rename, reorder and archive them on
the admin screen, so changing the list never needs a release. The migration seeds
ten SHARED rows (``tenant_id IS NULL``) and a tenant adds or overrides beside them.

``GET`` is ``kb.read`` rather than ``kb.admin`` on purpose: the category is shown as
a label on documents and citations an ordinary employee sees, so the screen that
renders a document needs the catalog.

**There is no DELETE.** Archiving (``status='archived'``) is the soft-delete
(rules.md §5.3) — documents already filed under a category keep a valid
``category_id``, and a hard delete would either break that FK or orphan them.
"""
from __future__ import annotations

import logging
import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import _kb_db as kbdb
from . import _kb_docs_db as kbdocs
from ._kb_response import KbJSONResponse
from .auth import Principal, require_permission, tenant_of

logger = logging.getLogger("agentos.api.routes_kb_categories")

router = APIRouter(tags=["kb-admin"], default_response_class=KbJSONResponse)

#: Permission that owns the catalogue (lifecycle configuration, R-26).
CONFIG = "kb.config"
#: 422 code of a category write without a valid owner department (R-25).
CODE_DEPARTMENT_REQUIRED = "DEPARTMENT_REQUIRED"


def _department_required(detail: str) -> HTTPException:
    return HTTPException(422, {"error": CODE_DEPARTMENT_REQUIRED, "detail": detail})


def required_department(value: str | None) -> str:
    """The normalised owner department, or **422** ``DEPARTMENT_REQUIRED`` when it is
    missing, blank or not an English kebab-case department id (R-25)."""
    from services.runtime.migrations.kb_governance_wave3 import DEPARTMENT_SLUG_PATTERN

    slug = (value or "").strip().lower()
    if not slug:
        raise _department_required(
            "Danh mục phải có mã phòng ban sở hữu (owner_department_slug) — mã phòng ban "
            "tiếng Anh trên SSO, vd: hr.")
    if not re.match(DEPARTMENT_SLUG_PATTERN, slug):
        raise _department_required(
            f"Mã phòng ban “{value}” không hợp lệ: chỉ chữ thường a-z, số và dấu gạch "
            "ngang (mã phòng ban trên SSO).")
    return slug


def _current_owner_by_slug(conn, tenant_id: str, slug: str) -> str | None:
    """Owner department the slug resolves to today: this tenant's row, else shared."""
    wanted = slug.strip().lower()
    catalog = kbdb.list_categories(conn, tenant_id, include_archived=True, limit=10_000)
    rows = [r for r in catalog if r.get("slug") == wanted]
    own = [r for r in rows if r.get("tenant_id") == tenant_id]
    row = (own or rows or [None])[0]
    return row.get("owner_department_slug") if row else None


class CategoryBody(BaseModel):
    """``slug`` is the machine identifier that travels on ``?category=`` — English
    ASCII kebab-case (rules.md §13.1), validated by the writer against the same
    rule as the DB CHECK. ``label`` is the Vietnamese display wording.

    ``owner_contact`` / ``owner_department_slug`` (R-30, closing TD-0560) are the
    handover the category OWNS — the branch ``ai/kb_contact`` resolves on basis
    ``category``. The DB columns and the write door existed since R-14
    (``_kb_categories_db``), but nothing accepted them over HTTP, so every answer
    fell to ``tenant_default`` and the feedback case
    ``refusal_contact_comes_from_the_consulted_scope`` was red for lack of data.
    Both are OPTIONAL and distinct from omitted: ``None`` leaves the stored value
    alone, ``""`` clears it (folded to NULL by the writer) — so re-wording a label
    never silently drops a contact BU filled in. The writer restates the DB CHECKs
    (length, kebab-case) so a bad value is a 422, not a 500.
    """

    slug: str = Field(..., min_length=1, max_length=80)
    label: str = Field(..., min_length=1, max_length=200)
    ord: int = Field(default=0, ge=0, le=100_000)
    status: str | None = Field(default=None, max_length=20)
    owner_contact: str | None = Field(default=None, max_length=200)
    owner_department_slug: str | None = Field(default=None, max_length=80)


class CategoryPatch(BaseModel):
    label: str | None = Field(default=None, max_length=200)
    ord: int | None = Field(default=None, ge=0, le=100_000)
    status: str | None = Field(default=None, max_length=20)
    owner_contact: str | None = Field(default=None, max_length=200)
    owner_department_slug: str | None = Field(default=None, max_length=80)


@router.get("/kb/categories")
async def list_categories(
    include_archived: bool = False, limit: int | None = None,
    p: Principal = Depends(require_permission("kb.read")),
) -> dict:
    """Shared rows + this tenant's own, in display order.

    ``statuses`` ships the vocabulary with the data so the screen does not re-spell
    it: the list lives in the migration that owns the CHECK, and a second copy in FE
    code is how the two drift into disagreeing about what is valid.
    """
    with kbdb.kb_connection() as conn:
        rows = kbdb.list_categories(
            conn, tenant_of(p), include_archived=include_archived, limit=limit)
    from ._kb_categories_db import statuses

    return {"categories": rows, "count": len(rows), "statuses": list(statuses())}


@router.post("/kb/categories")
async def create_category(
    body: CategoryBody, p: Principal = Depends(require_permission(CONFIG)),
) -> dict:
    """Create — or re-word — a category for THIS tenant.

    Re-posting an existing slug edits that tenant's row; posting a slug that exists
    only as a SHARED seed creates a tenant override, which is the documented way to
    re-word a shared category for one chain without touching the other's documents.
    """
    tenant_id = tenant_of(p)
    try:
        with kbdb.kb_connection() as conn:
            # Omitted owner keeps the one the slug resolves to today: re-wording a SHARED
            # category creates this tenant's override row, which must not be born
            # without the owner (review pass 2). Nothing to keep ⇒ 422 (R-25).
            owner_department = required_department(
                body.owner_department_slug if body.owner_department_slug is not None
                else _current_owner_by_slug(conn, tenant_id, body.slug))
            row = kbdb.create_category(
                conn, tenant_id, slug=body.slug, label=body.label, ord=body.ord,
                status=(body.status or "active"),
                owner_contact=body.owner_contact,
                owner_department_slug=owner_department)
    except ValueError as exc:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "detail": str(exc)})
    kbdocs.audit_admin_write(tenant_id, p.username, "kb.category.write", dict(row))
    return row


@router.patch("/kb/categories/{category_id}")
async def patch_category(
    category_id: int, body: CategoryPatch,
    p: Principal = Depends(require_permission(CONFIG)),
) -> dict:
    """Rename / reorder / archive a category owned by THIS tenant.

    A SHARED row (``tenant_id IS NULL``) is read-only here and answers **409** with
    the remedy: one tenant's admin must not be able to rename a category another
    tenant's documents are filed under, so the way to re-word it for yourself is to
    ``POST`` the same slug (a tenant override). 404 when the id is not visible at
    all — the two cases are told apart by reading the row back, so a wrong id never
    masquerades as a permission problem.

    ``slug`` is deliberately not patchable: it travels on ``?category=`` and in
    saved filters, and renaming it would break them silently (rules.md §13.1).
    """
    tenant_id = tenant_of(p)
    try:
        with kbdb.kb_connection() as conn:
            current = kbdb.get_category(conn, tenant_id, category_id)
            # Every write re-checks the row (the CHECK is NOT VALID only for old rows):
            # a patch that clears the owner, or leaves a legacy row without one, is 422.
            owner_department = None
            if body.owner_department_slug is not None or (
                    current is not None and current.get("tenant_id") == tenant_id
                    and not current.get("owner_department_slug")):
                owner_department = required_department(body.owner_department_slug)
            row = kbdb.update_category(
                conn, tenant_id, category_id, label=body.label, ord=body.ord,
                status=body.status, owner_contact=body.owner_contact,
                owner_department_slug=owner_department)
            existing = None if row is not None else kbdb.get_category(
                conn, tenant_id, category_id)
    except ValueError as exc:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "detail": str(exc)})
    if row is not None:
        kbdocs.audit_admin_write(tenant_id, p.username, "kb.category.write", dict(row))
        return row
    if existing is None:
        raise HTTPException(404, {"error": "CATEGORY_NOT_FOUND"})
    raise HTTPException(409, {
        "error": "CATEGORY_IS_SHARED",
        "detail": (f"Danh mục {category_id} là danh mục dùng chung — không sửa trực "
                   "tiếp. Hãy tạo danh mục riêng của đơn vị bằng POST /kb/categories "
                   f"với cùng slug ({existing.get('slug')})."),
    })


class SuggestBody(BaseModel):
    """What the upload form / Categories tab hands the classifier to get a SUGGESTION.

    ``title`` + ``text`` are the document's own words — passed in the body because the
    suggestion is offered at UPLOAD time, before ``document_id`` exists (ADR-0073
    Decision 8 / OQ-5 async-or-sync). ``document_id`` is optional context for the
    recorded verdict only; it is NOT used to fetch text behind the caller's back, so
    this endpoint cannot be turned into a document reader.
    """

    title: str = Field(default="", max_length=500)
    text: str = Field(default="", max_length=50_000)
    document_id: int | None = Field(default=None, ge=1)


@router.post("/kb/categories/suggest")
async def suggest_category(
    body: SuggestBody, p: Principal = Depends(require_permission("kb.admin")),
) -> dict:
    """R-30 — SUGGEST a category for a document. Applies NOTHING (HITL, ADR-0073).

    The model picks one of THIS tenant's active categories (``candidate`` set is
    DATA, never a hardcoded list); a human then accepts / edits / rejects it on the
    screen. The response is a suggestion, not a write: ``category_id`` on the
    document is only ever set by the ordinary ``PATCH``/upload path a human drives.
    ``suggestion`` is ``null`` for every non-suggestion outcome (no candidates, model
    down, a slug outside the set) — fail-closed, so the upload is never blocked.
    """
    from services.runtime.ai import kb_category_classify as classify

    tenant_id = tenant_of(p)
    with kbdb.kb_connection() as conn:
        categories = kbdb.list_categories(conn, tenant_id)
    suggestion = classify.suggest(
        categories, title=body.title, body=body.text, tenant_id=tenant_id,
        actor=p.username)
    # 0 auto-apply: the suggestion is handed back as data for a human to confirm,
    # edit or reject — it is never written to kb_document.category_id here.
    if suggestion is None:
        return {"suggestion": None}
    return {"suggestion": {"slug": suggestion.slug, "reason": suggestion.reason,
                           "model": suggestion.model}}


__all__ = ["CODE_DEPARTMENT_REQUIRED", "required_department", "router"]
