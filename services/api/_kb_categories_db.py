"""``kb_category`` SQL — the business-category catalog (spec ``kb-feedback-wave`` R-12).

Categories are **data, not code** (AD-3): HR/AF rename, reorder and archive them on
the admin screen, so a release is never needed to change the list. The migration
seeds ten SHARED rows (``tenant_id IS NULL``) and a tenant adds its own beside them.

Split out of ``_kb_db.py`` for the 500-LOC budget, same precedent as
``_kb_jobs_db`` / ``_kb_docs_db``; ``_kb_db`` re-exports these functions so there is
one door, ``kbdb.*``.

Tenant rules — the SAME shape as ``kb_shorthand`` (``ai/kb_shorthand_store``) and
``kb_scope``, deliberately, so an admin learns one rule for every shared catalog:

* **read** = shared rows (``tenant_id IS NULL``) + the caller's own rows;
* **write** = own rows ONLY. ``WHERE tenant_id = %s`` never matches a shared row, so
  one tenant's admin cannot rename a category another tenant's documents are filed
  under. To change a shared label for yourself, ``POST`` the same ``slug``: that
  creates a tenant override (and ``PATCH`` on a shared row answers 409, saying so);
* ``slug`` is the machine identifier on the URL and is **English ASCII kebab-case**
  (rules.md §13.1); ``label`` is the Vietnamese display wording. The DB CHECKs are
  the backstop, validated here first so the API answers 422 instead of 500.

R-14 (``kb-harness-wave-3`` T-16) adds ``owner_contact`` + ``owner_department_slug``:
the category OWNS the contact an answer hands over, which is why
``ai/kb_contact.resolve_contact`` can stop guessing it from whichever cited document
had the lowest id. The tenant-override rule above is what makes the pair useful —
the shared ``human-resources`` row carries the group-level contact, and a chain that
has its own HR desk ``POST``s the same slug to override it. Both columns are
NULLABLE: "not given an owner yet" is a real state the resolver reports as the
general contact rather than papering over.
"""
from __future__ import annotations

import re
from typing import Any

#: Page size + hard ceiling (bounded admin pagination, ADR-0007). Named
#: ``CATEGORY_*`` rather than ``LIST_LIMIT``: ``_kb_db`` re-exports this module, and a
#: plain ``LIST_LIMIT`` here would shadow the document page size every KB route reads
#: as ``kbdb.LIST_LIMIT`` — a silent change of every list's default page.
CATEGORY_LIST_LIMIT = 200
MAX_CATEGORY_LIST_LIMIT = 500

_COLS = ("id, tenant_id, slug, label, ord, status, owner_contact, "
         "owner_department_slug, created_at, updated_at")

#: ``kb_category_slug_chk`` restated for the API so a bad slug is a 422 with wording
#: a human can act on, not a 500 from the constraint. The DB CHECK stays the backstop.
_SLUG_RE = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")

#: Longest ``owner_contact`` accepted. It is one line shown under a refusal ("Đầu mối
#: giúp anh chị: …"), so a pasted paragraph is a data error, not a long contact.
MAX_OWNER_CONTACT = 200


def _owner_fields(
    owner_contact: str | None, owner_department_slug: str | None,
) -> dict[str, str | None]:
    """Validate + normalise the R-14 owner columns; ``''`` folds to ``NULL``.

    ``''`` and ``NULL`` mean the same thing to the resolver ("no owner declared" —
    ``ai/kb_contact._RESOLVE_SQL``), and the DB CHECKs refuse a blank string outright,
    so folding here is what makes "clear the contact" expressible through the admin
    surface instead of a 500. Restated from the CHECKs (``kb_category_owner_*_chk``)
    for the same reason :func:`validate_slug` restates the slug rule: the API must
    answer 422 with wording an admin can act on, and the CHECK stays the backstop.

    Keys are omitted when the caller passed ``None`` ("not being updated"), so a
    ``PATCH`` that only renames cannot erase an owner it never mentioned.
    """
    fields: dict[str, str | None] = {}
    if owner_contact is not None:
        value = owner_contact.strip()
        if len(value) > MAX_OWNER_CONTACT:
            raise ValueError(f"owner_contact tối đa {MAX_OWNER_CONTACT} ký tự")
        fields["owner_contact"] = value or None
    if owner_department_slug is not None:
        value = owner_department_slug.strip().lower()
        if value and not _SLUG_RE.fullmatch(value):
            raise ValueError(
                "owner_department_slug phải là slug phòng ban tiếng Anh ASCII "
                "kebab-case (vd 'human-resources'), không phải tên hiển thị")
        fields["owner_department_slug"] = value or None
    return fields


def _statuses() -> tuple[str, ...]:
    """``kb_category.status`` vocabulary — imported from the migration that owns it.

    Stage-0 handoff note 1: the vocabulary is exported by
    ``migrations.kb_feedback_wave``; re-spelling it in a store or a route is how the
    two drift into disagreeing about what is valid (silent-wrong).
    """
    from services.runtime.migrations.kb_feedback_wave import CATEGORY_STATUSES

    return tuple(CATEGORY_STATUSES)


def validate_slug(slug: str) -> str:
    """Normalise + check a slug against the DB CHECK (``^[a-z0-9]+(-[a-z0-9]+)*$``)."""
    value = (slug or "").strip().lower()
    if not _SLUG_RE.fullmatch(value):
        raise ValueError(
            "slug phải là chữ tiếng Anh ASCII kebab-case (vd 'payroll-benefits')")
    return value


def _validate(label: str, status: str) -> str:
    if not (label or "").strip():
        raise ValueError("label không được rỗng")
    value = (status or "").strip()
    if value not in _statuses():
        raise ValueError(f"status phải thuộc {list(_statuses())}")
    return value


def list_categories(
    conn: Any, tenant_id: str, *, include_archived: bool = False,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """Shared rows + this tenant's own, ordered the way the screen shows them.

    A tenant override and the shared row it shadows can BOTH be present. Which one
    wins is a property of the data, not of this order: the row with a non-NULL
    ``tenant_id`` is the more specific one. Order cannot carry that rule — an
    override sets its own ``ord``, so the pair need not even be adjacent.

    The order is TOTAL (it ends in ``id``), so paging the catalog is stable.
    """
    from ._kb_db import clamp_limit

    clause = "" if include_archived else " AND status = 'active'"
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT {_COLS} FROM kb_category "
            f"WHERE (tenant_id IS NULL OR tenant_id = %s){clause} "
            "ORDER BY ord, label, tenant_id NULLS FIRST, id LIMIT %s",
            (tenant_id, clamp_limit(limit or CATEGORY_LIST_LIMIT,
                                    maximum=MAX_CATEGORY_LIST_LIMIT)),
        )
        return [dict(r) for r in cur.fetchall()]


def get_category(conn: Any, tenant_id: str, category_id: int) -> dict[str, Any] | None:
    """One row the caller can SEE (shared or own) — ``None`` when it cannot."""
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT {_COLS} FROM kb_category "
            "WHERE id = %s AND (tenant_id IS NULL OR tenant_id = %s)",
            (int(category_id), tenant_id),
        )
        row = cur.fetchone()
    return dict(row) if row else None


def create_category(
    conn: Any, tenant_id: str, *, slug: str, label: str, ord: int = 0,
    status: str = "active", owner_contact: str | None = None,
    owner_department_slug: str | None = None,
) -> dict[str, Any]:
    """Create — or correct — a category for the caller's TENANT.

    Upsert on the ONLY unique key the table has, ``(coalesce(tenant_id,''), slug)``
    (stage-0 handoff), so re-posting a slug edits that tenant's row. Posting a slug
    that exists as a SHARED seed row creates the tenant override rather than failing:
    that is the documented way to re-word a shared category for one chain — and, since
    R-14, the way a chain declares its OWN owner contact for a shared category
    (``ai/kb_contact`` prefers the tenant's row over the shared one).

    An owner field the caller omitted is left to the DB default (``NULL``) on insert
    and is NOT overwritten on the update leg: a ``POST`` that re-words a label must not
    silently clear a contact BU filled in.
    """
    resolved_status = _validate(label, status)
    resolved_slug = validate_slug(slug)
    owner = _owner_fields(owner_contact, owner_department_slug)
    assignments = ["label = EXCLUDED.label", "ord = EXCLUDED.ord",
                   "status = EXCLUDED.status", "updated_at = NOW()"]
    # Column NAMES come from the allowlist built by ``_owner_fields``, never from the
    # request; every VALUE stays a placeholder.
    assignments += [f"{name} = EXCLUDED.{name}" for name in owner]
    columns = ", ".join(("tenant_id", "slug", "label", "ord", "status", *owner))
    placeholders = ", ".join(["%s"] * (5 + len(owner)))
    with conn.cursor() as cur:
        cur.execute(
            f"INSERT INTO kb_category ({columns}) VALUES ({placeholders}) "
            "ON CONFLICT (coalesce(tenant_id, ''), slug) DO UPDATE SET "
            f"    {', '.join(assignments)} "
            f"RETURNING {_COLS}",
            (tenant_id, resolved_slug, label.strip(), int(ord), resolved_status,
             *owner.values()),
        )
        row = dict(cur.fetchone())
    conn.commit()
    return row


def update_category(
    conn: Any, tenant_id: str, category_id: int, *, label: str | None = None,
    ord: int | None = None, status: str | None = None,
    owner_contact: str | None = None, owner_department_slug: str | None = None,
) -> dict[str, Any] | None:
    """Patch a category owned by THIS tenant; shared rows are read-only here.

    ``None`` means "not updated" and the route tells the two cases apart by reading
    the row back (404 vs 409 shared-read-only) — the same contract as
    ``kb_shorthand_store.update_shorthand``, so one rule covers both catalogs.
    ``slug`` is deliberately NOT patchable: it is the identifier that travels on
    ``?category=`` and in saved filters, and renaming it would silently break them
    (rules.md §13.1 — change a path only with a redirect). Archive and create the
    new slug instead.

    R-14: ``owner_contact`` / ``owner_department_slug`` patch the same way, and ``""``
    CLEARS them (folded to ``NULL`` by :func:`_owner_fields`) — a contact must be
    removable without deleting the category every document is filed under.
    """
    sets: list[str] = []
    params: list[Any] = []
    if label is not None:
        if not label.strip():
            raise ValueError("label không được rỗng")
        sets.append("label = %s")
        params.append(label.strip())
    if ord is not None:
        sets.append("ord = %s")
        params.append(int(ord))
    if status is not None:
        value = (status or "").strip()
        if value not in _statuses():
            raise ValueError(f"status phải thuộc {list(_statuses())}")
        sets.append("status = %s")
        params.append(value)
    for name, owner_value in _owner_fields(owner_contact,
                                           owner_department_slug).items():
        sets.append(f"{name} = %s")   # NAME from the allowlist, VALUE a placeholder
        params.append(owner_value)
    if not sets:
        row = get_category(conn, tenant_id, category_id)
        return row if row and row.get("tenant_id") == tenant_id else None
    with conn.cursor() as cur:
        cur.execute(
            f"UPDATE kb_category SET {', '.join(sets)}, updated_at = NOW() "
            f"WHERE id = %s AND tenant_id = %s RETURNING {_COLS}",
            (*params, int(category_id), tenant_id),
        )
        row = cur.fetchone()
    conn.commit()
    return dict(row) if row else None


def statuses() -> tuple[str, ...]:
    """Public read of the status vocabulary (the admin screen renders the options)."""
    return _statuses()


__all__ = [
    "CATEGORY_LIST_LIMIT", "MAX_CATEGORY_LIST_LIMIT", "MAX_OWNER_CONTACT",
    "create_category", "get_category", "list_categories", "statuses",
    "update_category", "validate_slug",
]
