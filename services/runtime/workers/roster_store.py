"""Digital-employee roster store — the SQL behind ``/workers`` (T-2).

The route layer (``services/api/routes_workers``) owns auth + HTTP shape; this
module owns the data: parameterised SQL over ``workers`` / ``org_units`` /
``job_roles``, keyset pagination, the visibility predicate, and the CRUD writes.
The read-side SHAPE (the ``Worker`` projection + its workflow/usage/issue facets)
lives in the sibling ``roster_shape`` — split only to keep both files inside the
500-LOC code-health budget; this module stays the ONE owner of roster SQL writes
and of the visibility predicate.

Why a store and not inline SQL in the router: the router is at its 400-LOC
code-health budget, and every other v3 catalog keeps its SQL in
``services/runtime`` (``tenant_registry``, ``departments_store``). One owner for
the roster query means the visibility predicate exists in ONE place — a second
copy is how a cross-tenant leak gets introduced.

Pagination is KEYSET (``created_at``, ``worker_id``), not OFFSET: the opaque
cursor is a base64 of the last row's sort key, so a page never skips or repeats a
row when the roster is written concurrently. ``PageMeta`` (``next_cursor`` +
``has_more``) is produced by fetching ``limit + 1`` rows.

Tenant isolation: every read is scoped by ``tenant_id`` IN the caller's allowed
set — the caller's own tenant plus, for a Head-Office reader, the tenants the
explicit cross-tenant policy grants (``ho_access``, T-23). NOTHING else: there is no
"untagged" tenant. A blank ``tenant_id`` used to be read as "visible to every tenant"
— a fail-OPEN hole (TD-1207). Writers now always stamp a tenant (``tenant_stamp``;
platform-owned rows belong to the head office) and the column carries
``CHECK (tenant_id <> '')`` (migration ``tenant_id_not_blank``), so a row is visible
only inside its own tenant's scope.
"""
from __future__ import annotations

import base64
import json
import logging
from typing import Any, Sequence
from uuid import uuid4

logger = logging.getLogger("agentos.workers.roster_store")

#: Contract enums (``contracts/openapi/agentos-core.yaml``) — mirrored by the DDL's
#: named CHECK sets (``migrations/_status_vocab``). Validated here so a bad value
#: is a 422 at the boundary, not a Postgres CHECK violation at write time.
VISIBILITIES = ("personal", "department", "tenant", "ho")
WORKPLACES = ("cluster", "workstation", "any")
STATUSES = ("active", "disabled", "deprecated", "archived")

#: ``WorkerId`` pattern in the contract is ``^wk_[0-9a-f]{8,32}$``.
_ID_PREFIX = "wk_"

#: Columns the roster projection needs. Explicit (never ``SELECT *``) so a carried
#: v2 column can never leak into a response whose schema forbids extra properties.
_WORKER_COLS = (
    "w.worker_id, w.tenant_id, w.display_name, w.job_role_id, w.org_unit_id, "
    "w.owner_sub, w.manager_sub, w.visibility, w.workplace, w.delegation_level, "
    "w.status, w.created_at, w.updated_at, "
    "ou.slug AS org_unit_slug, ou.name AS org_unit_name, "
    "jr.name AS job_role_name"
)
_WORKER_FROM = (
    "FROM workers w "
    "LEFT JOIN org_units ou ON ou.id = w.org_unit_id "
    "LEFT JOIN job_roles jr ON jr.id = w.job_role_id"
)


class RosterError(Exception):
    """Base class for roster-store errors."""


class RosterValidationError(RosterError):
    """A field failed contract validation (route → 422)."""


class RosterConflictError(RosterError):
    """Display name already taken (route → 409)."""


class RosterNotFoundError(RosterError):
    """No such worker in the caller's scope (route → 404)."""


def new_worker_id() -> str:
    """A contract-shaped worker id (``wk_`` + 12 lowercase hex chars)."""
    return _ID_PREFIX + uuid4().hex[:12]


# ── Cursor ───────────────────────────────────────────────────────────────────

def encode_cursor(created_at: Any, worker_id: str) -> str:
    """Opaque, URL-safe cursor over the (created_at, worker_id) sort key."""
    payload = json.dumps(
        {"t": created_at.isoformat() if hasattr(created_at, "isoformat") else str(created_at),
         "w": worker_id},
        separators=(",", ":"))
    return base64.urlsafe_b64encode(payload.encode()).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[str, str]:
    """``(created_at_iso, worker_id)`` from a cursor. Raises on a tampered value.

    Fail-loud: a malformed cursor is a 422, never a silently-ignored filter that
    would hand the caller page 1 again (an infinite client loop).
    """
    try:
        pad = "=" * (-len(cursor) % 4)
        data = json.loads(base64.urlsafe_b64decode(cursor + pad).decode())
        return str(data["t"]), str(data["w"])
    except Exception as exc:  # noqa: BLE001 — any decode fault is one 422
        raise RosterValidationError(f"invalid cursor {cursor!r}") from exc


# ── Validation ───────────────────────────────────────────────────────────────

def _check_enum(value: str | None, allowed: Sequence[str], field: str) -> str | None:
    if value is None:
        return None
    if value not in allowed:
        raise RosterValidationError(
            f"{field} must be one of {list(allowed)}; got {value!r}")
    return value


def _check_display_name(name: str) -> str:
    """Contract ``minLength: 1`` + THE persona naming rule (``workers.persona_name``).

    The roster used to accept any non-empty name while the registry READER refused
    anything but "An " + 1..MAX_WORDS (6) capitalised words, so a self-service worker such as
    "[DIEP TEST] An Sắp ca nhân viên…" was stored and then SKIPPED at every boot
    (v3 CI 2026-10-22). Writer and reader now share one rule; a name a person typed is
    refused loud (``WORKER_INVALID`` 422 at the route), never silently rewritten."""
    from .persona_name import PersonaNameError, validate_persona_name

    cleaned = (name or "").strip()
    if not cleaned:
        raise RosterValidationError("display_name must not be empty")
    try:
        return validate_persona_name(cleaned)
    except PersonaNameError as exc:
        raise RosterValidationError(str(exc)) from exc


# ── Visibility predicate ─────────────────────────────────────────────────────

def _scope_sql(tenants: Sequence[str], viewer_sub: str, is_admin: bool
               ) -> tuple[str, list[Any]]:
    """SQL + params restricting the roster to what this caller may see.

    * ``platform.admin`` sees every worker in the allowed tenants.
    * everyone else sees: workers in the allowed tenants that are shared
      (``department`` / ``tenant`` / ``ho``), their OWN ``personal`` workers
      (owner or manager), and **ownerless** workers.

    The ownerless clause is not a loophole, it closes one: a seeded platform
    persona (``bootstrap_finance`` & friends, and every row the v2→v3 ETL carries)
    lands with the DDL default ``visibility='personal'`` and ``owner_sub IS NULL``.
    Without this, a row with nobody to be private TO was private to EVERYONE —
    every non-admin saw an empty roster while the table was full, which is exactly
    the kind of silent-wrong the gate is supposed to prevent. Fixed here, at the
    one predicate, rather than by special-casing the seeded ids.

    ``department`` is currently treated as tenant-wide for READ: the identity
    token carries SSO department codes, not an ``org_units.id``, so a
    viewer→org-unit mapping does not exist yet (it arrives with the identity ETL,
    T-41). Narrowing it later only REMOVES rows, never adds — recorded as debt
    rather than guessed at here.
    """
    placeholders = ",".join(["%s"] * len(tenants))
    params: list[Any] = [*tenants]
    sql = f"w.tenant_id IN ({placeholders})"
    if is_admin:
        return sql, params
    sql += " AND (w.visibility IN ('department','tenant','ho')"
    sql += " OR w.owner_sub IS NULL OR w.owner_sub = %s OR w.manager_sub = %s)"
    params.extend([viewer_sub, viewer_sub])
    return sql, params


# ── Reads ────────────────────────────────────────────────────────────────────

def list_workers(
    store: Any,
    *,
    tenants: Sequence[str],
    viewer_sub: str,
    is_admin: bool = False,
    org_unit: str | None = None,
    visibility: str | None = None,
    status: str | None = None,
    q: str | None = None,
    cursor: str | None = None,
    limit: int = 50,
) -> tuple[list[dict[str, Any]], str | None, bool]:
    """One page of the roster → ``(rows, next_cursor, has_more)``.

    ``org_unit`` accepts an org-unit **slug** (what ``OrgUnitRef`` exposes) or its
    opaque id, so a FE that holds either value filters correctly.
    """
    _check_enum(visibility, VISIBILITIES, "visibility")
    _check_enum(status, STATUSES, "status")
    limit = max(1, min(int(limit), 200))

    where, params = _scope_sql(tenants, viewer_sub, is_admin)
    if status:
        where += " AND w.status = %s"
        params.append(status)
    else:
        # Default list hides archived rows (soft-delete), like every other catalog.
        where += " AND w.status <> 'archived'"
    if visibility:
        where += " AND w.visibility = %s"
        params.append(visibility)
    if org_unit:
        where += " AND (ou.slug = %s OR w.org_unit_id = %s)"
        params.extend([org_unit, org_unit])
    if q:
        where += " AND w.display_name ILIKE %s"
        params.append(f"%{q.strip()}%")
    if cursor:
        created_at, last_id = decode_cursor(cursor)
        where += " AND (w.created_at, w.worker_id) < (%s::timestamptz, %s)"
        params.extend([created_at, last_id])

    sql = (f"SELECT {_WORKER_COLS} {_WORKER_FROM} WHERE {where} "
           "ORDER BY w.created_at DESC, w.worker_id DESC LIMIT %s")
    with store._conn() as c:  # noqa: SLF001 — canonical store connection helper
        rows = store._fetchall(c, sql, tuple([*params, limit + 1]))  # noqa: SLF001
    out = [dict(r) for r in rows]
    has_more = len(out) > limit
    page = out[:limit]
    next_cursor = (encode_cursor(page[-1]["created_at"], page[-1]["worker_id"])
                   if has_more and page else None)
    return page, next_cursor, has_more


def get_worker(store: Any, worker_id: str, *, tenants: Sequence[str],
               viewer_sub: str, is_admin: bool = False) -> dict[str, Any] | None:
    """One worker IF the caller may see it, else ``None``.

    A cross-tenant / not-visible id is indistinguishable from a missing one (both
    → ``None`` → 404): the repo convention that stops an id-probing oracle.
    """
    where, params = _scope_sql(tenants, viewer_sub, is_admin)
    sql = f"SELECT {_WORKER_COLS} {_WORKER_FROM} WHERE {where} AND w.worker_id = %s"
    with store._conn() as c:  # noqa: SLF001
        row = store._fetchone(c, sql, tuple([*params, worker_id]))  # noqa: SLF001
    return dict(row) if row else None


def read_after_write(store: Any, worker_id: str) -> dict[str, Any] | None:
    """Read a worker by id WITHOUT the visibility predicate — post-write only.

    Callers must already have passed the write gate for this id. It exists because
    a successful ``POST …/transfer`` hands a ``personal`` worker to someone else:
    the caller instantly loses READ visibility, so a scoped re-read would answer
    404 to a request that just succeeded (the contract says 200 ``Worker``).
    Returning the state of a row the caller was authorised to mutate one statement
    earlier is not a new authorisation — but it must never be used to SERVE a read
    request, which is why it is named for its single purpose.
    """
    sql = f"SELECT {_WORKER_COLS} {_WORKER_FROM} WHERE w.worker_id = %s"
    with store._conn() as c:  # noqa: SLF001
        row = store._fetchone(c, sql, (worker_id,))  # noqa: SLF001
    return dict(row) if row else None


def _fetch_row_for_write(store: Any, conn: Any, worker_id: str) -> dict[str, Any] | None:
    """Raw row (no visibility predicate) for an ownership check inside a write."""
    row = store._fetchone(  # noqa: SLF001
        conn,
        "SELECT worker_id, tenant_id, owner_sub, manager_sub, visibility, status "
        "FROM workers WHERE worker_id = %s",
        (worker_id,))
    return dict(row) if row else None


# ── Writes ───────────────────────────────────────────────────────────────────

def _delegation_for(store: Any, conn: Any, job_role_id: str | None) -> int:
    """Policy-derived delegation level — ``job_roles.default_delegation_level``.

    The contract is explicit: "``delegation_level`` is policy-derived, never
    client-supplied". With no job role the worker gets L1 (the DDL default), the
    least-privilege value that still allows an unattended read step.
    """
    if not job_role_id:
        return 1
    row = conn and store._fetchone(  # noqa: SLF001
        conn, "SELECT default_delegation_level FROM job_roles WHERE id = %s",
        (job_role_id,))
    if not row:
        raise RosterValidationError(f"unknown job_role_id {job_role_id!r}")
    return int(dict(row)["default_delegation_level"])


def create_worker(store: Any, *, tenant_id: str, owner_sub: str, display_name: str,
                  job_role_id: str | None = None, org_unit_id: str | None = None,
                  visibility: str = "personal", workplace: str = "cluster",
                  manager_sub: str | None = None, conn: Any = None) -> str:
    """Insert a worker, returning its id. Raises on validation / duplicate name.

    ``tenant_id`` is the caller's tenant and is REQUIRED — a blank one raises
    :class:`RosterValidationError` instead of minting an untagged row (TD-1207).
    ``conn`` = write inside the caller's transaction (``ensure_personal_worker`` holds
    its lock there); ``None`` = a connection of its own, as before."""
    from ..tenant_stamp import TenantRequiredError, require_tenant

    try:
        tenant_id = require_tenant(tenant_id, what="create_worker")
    except TenantRequiredError as exc:
        raise RosterValidationError(str(exc)) from exc
    name = _check_display_name(display_name)
    _check_enum(visibility, VISIBILITIES, "visibility")
    _check_enum(workplace, WORKPLACES, "workplace")
    if conn is None:
        with store._conn() as c:  # noqa: SLF001
            return _insert_worker(store, c, tenant_id, name, job_role_id, org_unit_id,
                                  owner_sub, manager_sub, visibility, workplace)
    return _insert_worker(store, conn, tenant_id, name, job_role_id, org_unit_id,
                          owner_sub, manager_sub, visibility, workplace)


def _insert_worker(store: Any, c: Any, tenant_id: str, name: str, job_role_id: str | None,
                   org_unit_id: str | None, owner_sub: str, manager_sub: str | None,
                   visibility: str, workplace: str) -> str:
    """The INSERT half of :func:`create_worker` (arguments already validated)."""
    worker_id = new_worker_id()
    if org_unit_id:
        unit = store._fetchone(  # noqa: SLF001
            c, "SELECT id FROM org_units WHERE id = %s AND tenant_id = %s",
            (org_unit_id, tenant_id))
        if not unit:
            raise RosterValidationError(
                f"unknown org_unit_id {org_unit_id!r} for tenant {tenant_id!r}")
    level = _delegation_for(store, c, job_role_id)
    # Persona names are unique PER TENANT (uq_workers_tenant_display_name_ci,
    # OQ-1b): another tenant's "An Phép" is a different roster's worker.
    dup = store._fetchone(  # noqa: SLF001
        c, "SELECT worker_id FROM workers WHERE tenant_id = %s "
           "AND LOWER(display_name) = LOWER(%s)",
        (tenant_id, name))
    if dup:
        raise RosterConflictError(f"display_name {name!r} is already taken")
    store._exec(  # noqa: SLF001
        c,
        "INSERT INTO workers (worker_id, tenant_id, display_name, job_role_id, "
        " org_unit_id, owner_sub, manager_sub, visibility, workplace, "
        " delegation_level, status) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'active')",
        (worker_id, tenant_id, name, job_role_id, org_unit_id, owner_sub,
         manager_sub, visibility, workplace, level))
    return worker_id


#: Advisory-lock namespace of :func:`ensure_personal_worker` (one person, one tenant).
_PERSONAL_LOCK = "workers.personal_owner"

_OLDEST_PERSONAL_SQL = (
    "SELECT worker_id FROM workers WHERE tenant_id = %s AND owner_sub = %s "
    "AND visibility = 'personal' AND status = 'active' "
    "ORDER BY created_at, worker_id LIMIT 1")


def ensure_personal_worker(store: Any, *, tenant_id: str, owner_sub: str, display_name: str,
                           disambiguator: str) -> tuple[str, bool]:
    """The person's own ACTIVE ``personal`` worker (oldest first), created when they have
    none → ``(worker_id, created)``.

    Idempotent under concurrency: lookup + insert run in ONE transaction behind a
    ``pg_advisory_xact_lock`` on (tenant, owner) — the second of two simultaneous callers
    waits, then finds the first one's row (there is no unique constraint on "one personal
    worker per person": a person may make more by hand through ``POST /workers``). The
    insert is :func:`create_worker` itself (same validation, delegation level, name rule).
    ``display_name`` taken by another person ⇒ ``disambiguator`` is glued onto its last
    word (``persona_name.disambiguate_persona_name``); still taken ⇒
    :class:`RosterConflictError` (fail loud)."""
    from ..tenant_stamp import TenantRequiredError, require_tenant
    from .persona_name import PersonaNameError, disambiguate_persona_name

    owner = (owner_sub or "").strip()
    if not owner:
        raise RosterValidationError("owner_sub must not be empty")
    try:
        tenant_id = require_tenant(tenant_id, what="ensure_personal_worker")
    except TenantRequiredError as exc:
        raise RosterValidationError(str(exc)) from exc
    with store._conn() as c:  # noqa: SLF001
        store._exec(c, "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",  # noqa: SLF001
                    (f"{_PERSONAL_LOCK}:{tenant_id}:{owner}",))
        row = store._fetchone(c, _OLDEST_PERSONAL_SQL, (tenant_id, owner))  # noqa: SLF001
        if row:
            return str(dict(row)["worker_id"]), False
        try:
            return create_worker(store, tenant_id=tenant_id, owner_sub=owner,
                                 display_name=display_name, conn=c), True
        except RosterConflictError:
            try:
                other = disambiguate_persona_name(display_name, disambiguator)
            except PersonaNameError as exc:
                raise RosterValidationError(str(exc)) from exc
            return create_worker(store, tenant_id=tenant_id, owner_sub=owner,
                                 display_name=other, conn=c), True


#: Fields ``WorkerPatch`` may change. ``delegation_level`` is absent on purpose
#: (policy-derived); it is recomputed when ``job_role_id`` changes.
_PATCHABLE = ("display_name", "job_role_id", "org_unit_id", "visibility",
              "workplace", "manager_sub", "status")


def patch_worker(store: Any, worker_id: str, patch: dict[str, Any]) -> None:
    """Apply a ``WorkerPatch``. An empty patch is a no-op, not an error.

    Unknown keys are REJECTED (``additionalProperties: false``) rather than
    silently dropped — a client sending ``delegation_level`` must learn that the
    field is policy-derived instead of believing the write landed.
    """
    unknown = [k for k in patch if k not in _PATCHABLE]
    if unknown:
        raise RosterValidationError(f"unknown field(s) {unknown}; allowed: {list(_PATCHABLE)}")
    sets: list[str] = []
    params: list[Any] = []
    if "display_name" in patch:
        sets.append("display_name = %s")
        params.append(_check_display_name(patch["display_name"]))
    for field, allowed in (("visibility", VISIBILITIES), ("workplace", WORKPLACES),
                           ("status", STATUSES)):
        if field in patch:
            sets.append(f"{field} = %s")
            params.append(_check_enum(patch[field], allowed, field))
    for field in ("org_unit_id", "manager_sub"):
        if field in patch:
            sets.append(f"{field} = %s")
            params.append(patch[field])
    with store._conn() as c:  # noqa: SLF001
        if "job_role_id" in patch:
            sets.append("job_role_id = %s")
            params.append(patch["job_role_id"])
            # Role drives the level — keep the derived value coherent with the role.
            sets.append("delegation_level = %s")
            params.append(_delegation_for(store, c, patch["job_role_id"]))
        if not sets:
            return
        if "display_name" in patch:
            # Same scope as the index: the patched worker's own tenant (OQ-1b).
            dup = store._fetchone(  # noqa: SLF001
                c, "SELECT o.worker_id FROM workers o JOIN workers w "
                   "ON w.worker_id = %s AND o.tenant_id = w.tenant_id "
                   "WHERE LOWER(o.display_name) = LOWER(%s) AND o.worker_id <> w.worker_id",
                (worker_id, patch["display_name"].strip()))
            if dup:
                raise RosterConflictError(
                    f"display_name {patch['display_name']!r} is already taken")
        store._exec(  # noqa: SLF001
            c, f"UPDATE workers SET {', '.join(sets)}, updated_at = NOW() "
               "WHERE worker_id = %s", tuple([*params, worker_id]))


def transfer_worker(store: Any, worker_id: str, to_sub: str) -> None:
    """Hand ownership to another person (``OwnerTransfer``)."""
    if not (to_sub or "").strip():
        raise RosterValidationError("to_sub must not be empty")
    with store._conn() as c:  # noqa: SLF001
        store._exec(  # noqa: SLF001
            c, "UPDATE workers SET owner_sub = %s, updated_at = NOW() "
               "WHERE worker_id = %s", (to_sub.strip(), worker_id))


def archive_worker(store: Any, worker_id: str) -> None:
    """Soft-delete: ``status='archived'``. Idempotent."""
    with store._conn() as c:  # noqa: SLF001
        store._exec(  # noqa: SLF001
            c, "UPDATE workers SET status = 'archived', updated_at = NOW() "
               "WHERE worker_id = %s", (worker_id,))


def may_write(row: dict[str, Any], viewer_sub: str, is_admin: bool) -> bool:
    """Owner, manager or admin — the contract's "owner, manager or admin" rule."""
    return bool(is_admin or (viewer_sub and viewer_sub in
                             (row.get("owner_sub"), row.get("manager_sub"))))


__all__ = [
    "RosterConflictError", "RosterError", "RosterNotFoundError",
    "RosterValidationError", "STATUSES", "VISIBILITIES", "WORKPLACES",
    "archive_worker", "create_worker", "decode_cursor", "encode_cursor",
    "ensure_personal_worker",
    "get_worker", "list_workers", "may_write", "new_worker_id", "patch_worker",
    "read_after_write", "transfer_worker", "_fetch_row_for_write",
]
