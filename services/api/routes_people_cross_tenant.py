""""Nhân sự của phòng" — lead of the HOME tenant grants / revokes "làm việc ở đơn vị khác"
(spec cross-tenant-staff R-1..R-4, R-12, R-13; ADR-0106).

    GET    /people/department-staff                 → people of my departments + their grants
    POST   /people/cross-tenant-grants              → 201 {grant, notification} (200 if live)
    DELETE /people/cross-tenant-grants/{grant_id}   → 200 {grant, woken_runs, notification}

No ``/api/`` prefix (the ingress strips it, P3.3). Template: ``routes_worker_members``
(thin router: permission gate → scope → the ONE store module → status).

Gates, in order: (1) permission ``people.cross_tenant.manage`` (lead roles + admin,
matrix-overridable); (2) scope — the person is re-read NOW from the directory: same home
tenant as the caller and a role of a department the caller leads (``_people_directory``,
AD-7), else 403; (3) the write in ``runtime.workers.cross_tenant_staff`` (target tenant
valid ⇒ else 422; a grant of another home tenant ⇒ 404). The FPT Chat message goes out
after the write commits and never blocks it (``_people_notify``).
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Body, Depends, Response
from pydantic import BaseModel, ConfigDict, Field

from .auth import Principal, require_permission, tenant_of
from .errors import canonical_errors, workflow_problem

logger = logging.getLogger("agentos.api.routes_people_cross_tenant")

router = APIRouter(tags=["people"])

_MANAGE = "people.cross_tenant.manage"
_PHASE = dict(scope="people_cross_tenant", phase="people",
              phase_label="Nhân sự của phòng", phase_label_en="Department staff")


def _store():
    from .app import get_store
    return get_store()


def _xts():
    from ..runtime.workers import cross_tenant_staff
    return cross_tenant_staff


def _dir():
    from . import _people_directory
    return _people_directory


class GrantBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    person_sub: str = Field(min_length=1, max_length=120)
    target_tenant: str = Field(min_length=1, max_length=63)


class RevokeBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str = Field(default="", max_length=500)


def _refused(exc) -> Exception:
    code = ("CROSS_TENANT_GRANT_NOT_FOUND" if exc.code == "unknown_grant"
            else "CROSS_TENANT_GRANT_INVALID")
    return workflow_problem(
        code, detail=str(exc), detail_en=f"Cross-tenant grant refused ({exc.code}).",
        resolution="Chọn một đơn vị khác đơn vị gốc trong danh sách.",
        resolution_en="Pick a tenant other than the home tenant from the list.",
        step_name="Cấp quyền làm việc ở đơn vị khác", step_name_en="Grant a work tenant",
        field="grant_id" if exc.code == "unknown_grant" else "target_tenant", **_PHASE)


def _grant_out(g) -> dict:
    d = g.to_dict()
    return {k: d[k] for k in ("id", "target_tenant", "status", "source", "granted_by",
                              "granted_at", "revoked_by", "revoked_at", "last_used_at")}


@router.get("/people/department-staff")
@canonical_errors("KEYCLOAK_UNAVAILABLE")
def list_department_staff(p: Principal = Depends(require_permission(_MANAGE))) -> dict:
    """The caller's departments (``dept_keys``), the target tenants they may pick, and every
    person in scope with their grants (all statuses, ``source`` lead / migration). Sync on
    purpose (like ``routes_admin_users.list_users``): one directory read per person in scope
    runs in the threadpool, never on the event loop."""
    xts, home = _xts(), tenant_of(p)
    people = _dir().department_people(p, home=home)
    store = _store()
    with store._conn() as conn:  # noqa: SLF001 - runtime store boundary
        grants = xts.list_for_lead(conn, home_tenant=home,
                                   people=[x["username"] for x in people])
        selectable = xts.selectable_tenants(conn, home_tenant=home)
    return {"home_tenant": home, "tenants_selectable": selectable,
            "dept_keys": sorted(xts.dept_keys(p.roles)),
            "items": [{"username": x["username"], "name": x["name"], "email": x["email"],
                       "roles_in_scope": x["roles_in_scope"],
                       "grants": [_grant_out(g) for g in grants.get(x["username"], [])]}
                      for x in people]}


@router.post("/people/cross-tenant-grants", status_code=201)
@canonical_errors("PEOPLE_SCOPE_FORBIDDEN", "CROSS_TENANT_GRANT_INVALID",
                  "KEYCLOAK_UNAVAILABLE")
async def grant_cross_tenant(body: GrantBody, response: Response,
                             p: Principal = Depends(require_permission(_MANAGE))) -> dict:
    """Grant ``person_sub`` (same home tenant, in the caller's departments) work in
    ``target_tenant``. Idempotent: a live grant is returned with 200 and NO second message."""
    from ._people_notify import notify

    xts, home = _xts(), tenant_of(p)
    person = _dir().person_in_scope(p, home=home, person_sub=body.person_sub.strip())
    depts = sorted(xts.dept_keys(p.roles) & {r.split(".", 1)[0] for r in person["roles"]})
    store = _store()
    try:
        with store._conn() as conn:  # noqa: SLF001 - runtime store boundary
            grant, created = xts.grant(
                conn, home_tenant=home, person_sub=person["username"],
                target_tenant=body.target_tenant.strip(), actor=p.username,
                dept_key=",".join(depts))  # '' for an admin outside every department
    except xts.GrantRefused as exc:
        raise _refused(exc) from exc
    if not created:
        response.status_code = 200
        return {"grant": _grant_out(grant), "notification": None}  # no second message
    sent = notify(store, action="granted", grant=grant, email=person["email"],
                  lead=p.username)
    return {"grant": _grant_out(grant), "notification": sent}


@router.delete("/people/cross-tenant-grants/{grant_id}")
@canonical_errors("PEOPLE_SCOPE_FORBIDDEN", "CROSS_TENANT_GRANT_NOT_FOUND",
                  "KEYCLOAK_UNAVAILABLE")
async def revoke_cross_tenant(grant_id: str, body: RevokeBody | None = Body(None),
                              p: Principal = Depends(require_permission(_MANAGE))) -> dict:
    """Revoke NOW (D-5): the row, the target-tenant bindings on the home PAT, the person's
    cloned group PATs in the target tenant (AD-9); runs waiting for that person there are
    woken and end with "đã bị gỡ quyền" (AD-2). Also for ``source='migration'`` rows."""
    from ._people_notify import clean_note, notify
    from .routes_sessions import _get_vault
    from .routes_sessions_resume import wake_revoked_waits

    xts, home = _xts(), tenant_of(p)
    store, note = _store(), clean_note((body.note if body else "") or "")
    try:
        with store._conn() as conn:  # noqa: SLF001 - runtime store boundary
            current = xts.get_grant(conn, home_tenant=home, grant_id=grant_id)
    except xts.GrantRefused as exc:
        raise _refused(exc) from exc
    person = _dir().person_in_scope(p, home=home, person_sub=current.person_sub,
                                    allow_departed=True)
    with store._conn() as conn:  # noqa: SLF001 - runtime store boundary
        revoked, clones = xts.revoke(conn, _get_vault(), home_tenant=home, grant_id=grant_id,
                                     actor=p.username, note=note)
    if current.status != "active":  # already revoked: idempotent, nothing to wake or send
        return {"grant": _grant_out(revoked), "woken_runs": [], "notification": None}
    woken = await wake_revoked_waits(store, tenant_id=revoked.target_tenant,
                                     person=revoked.person_sub, revoked_by=p.username)
    sent = notify(store, action="revoked", grant=revoked, email=person["email"],
                  lead=p.username, note=note)
    logger.info("grant %s revoked by %s: %d cloned PAT(s) revoked, %d run(s) woken",
                grant_id, p.username, len(clones), len(woken))
    return {"grant": _grant_out(revoked), "woken_runs": woken, "notification": sent}


__all__ = ["router"]
