"""Who may run a digital worker's workflows, and who may approve its steps.

Spec ``docs/specs/v3-teach-byot.html`` O-3 + O-4. **This module is the ONE place
the rule lives** (rules §0 invariant 3: fix at the component's generic tier, never
per-case). Every door calls in here:

===========================  ==============================================
door                         call
===========================  ==============================================
``POST /runs``               ``api/_run_start_service.assert_may_run``
chat confirm → start a run   ``intent/dispatch.start_run``
intent candidate labels      ``intent/context.allowed_labels`` (SQL predicate)
scheduled firing             ``may_run_as_subject`` (handoff IR-5)
approval inbox + decide      ``may_decide`` / ``visible_approvals`` (+ R-9 assignee)
===========================  ==============================================

Roster CRUD (``/workers/{id}/members``) lives in :mod:`.membership_store` (split for
the 500-LOC budget). A ``role`` member matches the principal's app roles (R-1).

The rule
--------
::

    may_run = runs.trigger ∧ ( assigned member of the owning worker
                             ∨ member of an assigned org unit (or a child of it)
                             ∨ holder of an assigned app role )
            ∨ explicit runner row (owner|user) of the worker   (R-9, membership_access)

There is deliberately **no visibility carve-out** (spec ``v3-teach-byot`` AD-1): once
a worker has a roster, ONLY its members run its workflows. Workers default to a
SHARED visibility, so such a branch would reopen every process to the whole tenant
(measured: 17/34 workflows, 21/21 workers). Tenant-wide = assign the tenant's org unit.

Keeping existing data working (deliberate, documented)
------------------------------------------------------
Two cases keep the OLD behaviour — ``runs.trigger`` alone:

* ``workflows.worker_id IS NULL`` — a workflow with no owning worker. v3 is a fresh
  deployment fed by the v2→v3 ETL (ADR-0069 §4) and TB-5 is what assigns owners, so
  until it lands most rows have no worker at all.
* the owning worker has **no live ``worker_members`` row** — nobody has been assigned
  yet, so "only assigned people" would mean "nobody", i.e. every existing workflow
  turns 403 at once.

This is fail-closed **by data, not by a flag**: the moment a worker gets its first
member, that worker's workflows are gated, with no deploy and no switch to forget.
``platform.admin`` bypasses, as it does at every other gate in this codebase.

Org units
---------
The identity token carries SSO department CODES, not ``org_units.id`` (the mapping
arrives with the identity ETL — ``roster_store._scope_sql`` carries the same note).
:func:`principal_unit_refs` therefore resolves a principal's units from codes AND
ids AND ``org_units.head_sub``, walks UP the tree so assigning a division covers
every unit inside it, and returns ids + slugs + the raw codes so a ``member_ref``
stored in any of those spellings matches. Guessing wrong here can only ever DENY
(the row simply does not match), never widen access.

One rule, two shapes, no drift
------------------------------
The per-row check (:func:`may_run`) and the set-level SQL predicate
(:func:`assignment_predicate`, composed into the label query) are built from the
SAME SQL fragments in :func:`_fragments`. ``test_tb_perm_membership`` asserts the
two agree over the whole truth table, so they cannot drift apart silently.
"""
from __future__ import annotations

import logging
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Iterator, Sequence

logger = logging.getLogger("agentos.runtime.workers.membership")

#: The permission half of the conjunction (``permissions.PERMISSIONS`` key).
PERMISSION_RUN_TRIGGER = "runs.trigger"

#: Named parameters :func:`assignment_predicate` needs bound in the host query.
ASSIGNMENT_PARAM_KEYS: tuple[str, ...] = ("wm_sub", "wm_units", "wm_roles", "wm_bypass")


@dataclass(frozen=True)
class Decision:
    """Why a principal may (not) act. ``via`` names the branch that decided."""

    allowed: bool
    via: str
    reason: str = ""
    worker_id: str = ""

    def __bool__(self) -> bool:  # ``if may_run(...)`` reads naturally
        return self.allowed


# ── connection plumbing (accepts a psycopg conn OR a Store) ──────────────────

@contextmanager
def cursor_of(target: Any) -> Iterator[Any]:
    """Yield a cursor from either a raw connection or a ``Store``.

    Both are legitimate callers: the intent surfaces hold a KB connection, the API
    and the Temporal activities hold a ``Store``. Supporting both HERE is what lets
    every door share ONE rule instead of each growing its own copy.
    """
    if target is None:
        raise ValueError("membership needs a DB connection or a Store")
    if hasattr(target, "_conn") and callable(target._conn):  # noqa: SLF001
        with target._conn() as conn:  # noqa: SLF001
            with conn.cursor() as cur:
                yield cur
        return
    with target.cursor() as cur:
        yield cur


def fetch_rows(target: Any, sql: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    """Run a read, rows as dicts (every connection here uses ``row_factory``)."""
    with cursor_of(target) as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def fetch_one(target: Any, sql: str, params: dict[str, Any]) -> dict[str, Any]:
    """First row of a read, or ``{}`` — never ``None`` (one less branch at callers)."""
    rows = fetch_rows(target, sql, params)
    return rows[0] if rows else {}


# ── the SQL fragments every shape is built from ──────────────────────────────

def _fragments(wid: str) -> dict[str, str]:
    """The rule's atoms, parameterised by how the owning worker id is spelled.

    ``wid`` is an SQL expression yielding the worker id (``w.worker_id`` inside the
    workflows query, ``%(wm_worker_id)s`` for a single-row probe).

    Only roster atoms live here. There is no ``workers.visibility`` atom on purpose
    (AD-1, see the module docstring): the SQL predicate and the per-row check are
    built from THIS dict, so an atom that does not exist cannot be re-introduced into
    one shape and forgotten in the other.
    """
    live = f"m.worker_id = {wid} AND m.revoked_at IS NULL"
    return {
        "has_roster": f"EXISTS (SELECT 1 FROM worker_members m WHERE {live})",
        "user_member": (
            f"EXISTS (SELECT 1 FROM worker_members m WHERE {live} "
            "AND m.member_kind = 'user' AND m.member_ref = %(wm_sub)s)"),
        "unit_member": (
            f"EXISTS (SELECT 1 FROM worker_members m WHERE {live} "
            "AND m.member_kind = 'org_unit' "
            "AND m.member_ref = ANY(%(wm_units)s::text[]))"),
        # spec kb-chat-intent-access R-1: "everyone holding app role X".
        "role_member": (
            f"EXISTS (SELECT 1 FROM worker_members m WHERE {live} "
            "AND m.member_kind = 'role' "
            "AND m.member_ref = ANY(%(wm_roles)s::text[]))"),
    }


def assignment_predicate(alias: str = "w") -> str:
    """SQL boolean: may the principal use workflow row ``alias``?

    Composed into the host query so the candidate set stays ONE bounded statement
    (no N+1 per workflow). The host must bind :data:`ASSIGNMENT_PARAM_KEYS` — use
    :func:`assignment_params`.
    """
    frag = _fragments(f"{alias}.worker_id")
    return ("(%(wm_bypass)s"
            f" OR {alias}.worker_id IS NULL"
            f" OR NOT {frag['has_roster']}"
            f" OR {frag['user_member']}"
            f" OR {frag['unit_member']}"
            f" OR {frag['role_member']})")


def assignment_params(target: Any, principal: Any, *, tenant_id: str,
                      bypass: bool | None = None) -> dict[str, Any]:
    """Bind values for :func:`assignment_predicate` (one resolve per query)."""
    return {"wm_sub": subject_of(principal),
            "wm_units": list(principal_unit_refs(target, principal,
                                                 tenant_id=tenant_id)),
            "wm_roles": list(roles_of(principal)),
            "wm_bypass": bool(is_admin(principal) if bypass is None else bypass)}


# ── principal → org units ────────────────────────────────────────────────────

_UNITS_SQL = """
    WITH RECURSIVE seed AS (
        SELECT id, slug, parent_id FROM org_units
        WHERE tenant_id = %(tenant)s
          AND (LOWER(slug) = ANY(%(codes)s::text[])
               OR LOWER(COALESCE(hrm_code, '')) = ANY(%(codes)s::text[])
               OR id = ANY(%(codes)s::text[])
               OR (%(sub)s <> '' AND head_sub = %(sub)s))
    ), walk AS (
        SELECT id, slug, parent_id FROM seed
        UNION
        SELECT p.id, p.slug, p.parent_id FROM org_units p
        JOIN walk wk ON wk.parent_id = p.id
        WHERE p.tenant_id = %(tenant)s
    )
    SELECT id, slug FROM walk
"""


def principal_unit_refs(target: Any, principal: Any, *, tenant_id: str
                        ) -> tuple[str, ...]:
    """Every org-unit reference that counts as "this principal's unit".

    = units matched from the identity (department codes / ids / heading a unit)
    + all their ANCESTORS (assigning a division covers the units inside it)
    + the raw department codes, so an assignment recorded before the org tree
    exists still matches. De-duplicated, order-stable.

    The ancestor walk is tenant-filtered as well as the seed: ``parent_id`` carries
    no tenant check in the schema, so a mis-stitched tree would otherwise hand a
    principal org-unit ids from ANOTHER chain, and an assignment recorded against
    one of those ids would then match. Defence in depth — tenant is the hard
    isolation boundary, and no org-tree shape may soften it.
    """
    codes = [str(c).strip().lower() for c in
             (getattr(principal, "departments", ()) or ()) if str(c).strip()]
    sub = subject_of(principal)
    refs: list[str] = list(codes)
    if not codes and not sub:
        return ()
    try:
        rows = fetch_rows(target, _UNITS_SQL,
                          {"tenant": tenant_id or "", "codes": codes, "sub": sub})
    except Exception as exc:  # noqa: BLE001 — see below
        # An unreadable org tree must not GRANT anything: degrade to the raw codes
        # (which can only match LESS) and log loudly. Raising here would turn a
        # catalog problem into "nobody can run anything".
        logger.warning("org-unit resolution failed for %r: %s", sub, exc)
        return tuple(r for r in dict.fromkeys(refs) if r)
    for row in rows:
        refs.extend([str(row.get("id") or ""), str(row.get("slug") or "")])
    return tuple(r for r in dict.fromkeys(refs) if r)


# ── the permission half ──────────────────────────────────────────────────────

def subject_of(principal: Any) -> str:
    """The principal's subject (``username`` is the sub everywhere in this repo)."""
    return str(getattr(principal, "username", "") or "")


def roles_of(principal: Any) -> tuple[str, ...]:
    """The principal's app roles (``Principal.roles``), as matched by ``member_kind='role'``."""
    return tuple(str(r) for r in (getattr(principal, "roles", ()) or ()) if str(r))


def is_admin(principal: Any) -> bool:
    """``platform.admin`` — the bypass every other gate in this codebase honours."""
    return bool(getattr(principal, "is_admin", False)) or "platform.admin" in roles_of(principal)


def has_permission(principal: Any, key: str = PERMISSION_RUN_TRIGGER) -> bool:
    """Resolve ``key`` through the ONE RBAC matrix (DB override → code default).

    Admins short-circuit. A full :class:`services.api.auth.Principal` goes through
    ``authz_evaluator.authorize`` (the dual-read evaluator every endpoint uses). A
    stand-in principal from the eval harness or a test double has no ``has_any``,
    which ``authorize`` requires, so it is checked against the SAME matrix-resolved
    role set directly — same source of truth, same fail-safe DENY, only without the
    shadow telemetry. An ImportError is NOT swallowed: it would mean the gate is not
    installed, and a security gate must fail loud, never open.
    """
    if is_admin(principal):
        return True
    if hasattr(principal, "has_any"):
        from services.api.authz_evaluator import authorize

        return bool(authorize(principal, key).allow)
    from services.runtime.rbac_permissions_store import get_roles

    roles = tuple(getattr(principal, "roles", ()) or ())
    return bool(set(roles) & set(get_roles(key)))


# ── may_run ──────────────────────────────────────────────────────────────────

_PROBE_KEYS = ("has_roster", "user_member", "unit_member", "role_member")


def _probe(target: Any, *, worker_id: str, sub: str, units: Sequence[str],
           roles: Sequence[str] = ()) -> dict[str, bool]:
    """Evaluate the rule's atoms for ONE worker, in one round trip."""
    frag = _fragments("%(wm_worker_id)s")
    sql = "SELECT " + ", ".join(f"{frag[k]} AS {k}" for k in _PROBE_KEYS)
    row = fetch_one(target, sql, {"wm_worker_id": worker_id, "wm_sub": sub,
                                  "wm_units": list(units), "wm_roles": list(roles)})
    return {k: bool(row.get(k)) for k in _PROBE_KEYS}


def may_run(target: Any, principal: Any, workflow_row: Any) -> Decision:
    """May ``principal`` start a run of ``workflow_row``? The canonical gate.

    ``workflow_row`` is the ``workflows`` row (or any mapping carrying ``worker_id``,
    ``visibility`` and ``tenant_id``) — passed IN rather than re-read, so the door
    authorises exactly the row it is about to run. The decision is
    ``membership_access.may_trigger`` (R-9, the ONE run rule; it calls
    :func:`_assignment_decision`, never back here, so no recursion).
    """
    from .membership_access import may_trigger

    return may_trigger(target, principal, workflow_row)


def _assignment_decision(target: Any, principal: Any, row: dict) -> Decision:
    """The worker-assignment half of :func:`may_run` (no role check)."""
    worker_id = str(row.get("worker_id") or "")
    if is_admin(principal):
        return Decision(True, "admin", worker_id=worker_id)
    if not worker_id:
        return Decision(True, "legacy_no_worker")
    tenant_id = str(row.get("tenant_id") or
                    getattr(principal, "tenant_id", "") or "")
    units = principal_unit_refs(target, principal, tenant_id=tenant_id)
    probe = _probe(target, worker_id=worker_id, sub=subject_of(principal),
                   units=units, roles=roles_of(principal))
    if not probe["has_roster"]:
        return Decision(True, "legacy_no_roster", worker_id=worker_id)
    if probe["user_member"]:
        return Decision(True, "member_user", worker_id=worker_id)
    if probe["unit_member"]:
        return Decision(True, "member_org_unit", worker_id=worker_id)
    if probe["role_member"]:
        return Decision(True, "member_role", worker_id=worker_id)
    # No visibility carve-out (AD-1, spec v3-teach-byot O-3): once a worker has a
    # roster, ONLY its members run it. Workers default to a shared visibility, so a
    # visibility-based bypass would reopen every workflow to the whole tenant in
    # exactly the state O-3 is about. Tenant-wide use = assign the tenant's org unit.
    return Decision(False, "not_assigned",
                    "nhân viên số này chưa giao việc cho bạn", worker_id)


def may_run_as_subject(target: Any, *, subject_sub: str,
                       subject_roles: Sequence[str] = (),
                       workflow_id: str = "",
                       workflow_row: Any = None) -> Decision:
    """:func:`may_run` for a firing that has no HTTP identity (handoff IR-5).

    A scheduled run acts for the person who SCHEDULED it (``workflows.created_by`` +
    ``owner_role``) — spec O-5, "lịch chạy dùng quyền người đặt lịch". A legacy
    schedule whose workflow has no ``created_by`` has no subject to authorise, so it
    keeps firing (``legacy_no_subject``): silently stopping production schedules
    would be worse than the gap, and it closes as soon as the row has an author.
    """
    if not str(subject_sub or "").strip():
        return Decision(True, "legacy_no_subject")
    row = dict(workflow_row or {})
    if not row:
        if not workflow_id:
            raise ValueError("may_run_as_subject needs workflow_id or workflow_row")
        row = fetch_one(target, "SELECT id, tenant_id, worker_id, visibility, "
                                "created_by FROM workflows WHERE id = %(id)s",
                        {"id": workflow_id})
        if not row:
            return Decision(False, "workflow_not_found",
                            f"workflow {workflow_id} không tồn tại")
    # A firing is authorised by ASSIGNMENT only (the role gate ran when the schedule was
    # created) — but AS the subject's CURRENT roles + home tenant from the directory:
    # admin bypass kept, another home tenant needs a live grant (cross-tenant-staff R-10,
    # ``auto_subject``). Directory down ⇒ DirectoryUnavailableError (fail-loud).
    from .auto_subject import auto_subject

    subject, refused = auto_subject(target, sub=str(subject_sub), roles=subject_roles,
                                    workflow_tenant=str(row.get("tenant_id") or ""))
    if subject is None:
        return Decision(False, "cross_tenant_refused", refused, str(row.get("worker_id") or ""))
    return _assignment_decision(target, subject, row)


# ── approvals: O-4, the assigned approver ────────────────────────────────────

def approvers_for(target: Any, worker_id: str) -> tuple[dict[str, Any], ...]:
    """The live ``approver`` assignments of ``worker_id`` (empty ⇒ none assigned)."""
    if not str(worker_id or "").strip():
        return ()
    return tuple(fetch_rows(
        target,
        "SELECT id, worker_id, member_kind, member_ref, role, granted_by, "
        "granted_at FROM worker_members WHERE worker_id = %(wid)s "
        "AND role = 'approver' AND revoked_at IS NULL "
        "ORDER BY member_kind, member_ref", {"wid": str(worker_id)}))


_RUN_WORKER_SQL = """
    SELECT r.run_id,
           COALESCE(NULLIF(r.worker_id, ''), wf.worker_id, '') AS worker_id,
           COALESCE(r.tenant_id, '') AS tenant_id
    FROM runs r
    LEFT JOIN workflows wf ON wf.id = r.workflow_id
    WHERE r.run_id = ANY(%(run_ids)s::text[])
"""


def worker_of_run(target: Any, run_id: str) -> str:
    """The digital worker that owns ``run_id`` (run row first, else its workflow)."""
    row = fetch_one(target, _RUN_WORKER_SQL, {"run_ids": [str(run_id)]})
    return str(row.get("worker_id") or "")


def _matches_approver(approvers: Sequence[dict[str, Any]], *, sub: str,
                      units: Sequence[str], roles: Sequence[str] = ()) -> bool:
    refs = {"user": {sub} - {""}, "org_unit": set(units), "role": set(roles)}
    return any(str(r.get("member_ref") or "") in refs.get(str(r.get("member_kind") or ""), ())
               for r in approvers)


def _assignee_verdict(principal: Any, assigned_sub: Any) -> bool | None:
    """R-9: a stamped ``assigned_sub`` is for that subject ALONE (admin bypasses); ``None``
    = no per-ticket assignee, so the O-4 worker/role rule applies."""
    who = str(assigned_sub or "").strip()
    return None if not who else (is_admin(principal) or subject_of(principal) == who)


def may_decide(target: Any, principal: Any, *, run_id: str = "",
               worker_id: str | None = None, assigned_sub: str | None = None) -> Decision:
    """May ``principal`` decide an approval of this run? (spec O-4)

    A per-ticket ``assigned_sub`` (R-9) wins first. Else, when the owning worker HAS
    assigned approvers, only they may decide (the role alone is not enough — O-4);
    none assigned / no worker ⇒ role-based as before. Separation of duties is
    enforced separately in the route and is NOT weakened by an allow here."""
    mine = _assignee_verdict(principal, assigned_sub)  # checked BEFORE O-4 (R-9)
    if mine is not None:
        return Decision(bool(mine), "assigned_sub" if mine else "not_assigned_sub", "" if mine
                        else f"phiếu này chỉ dành cho người duyệt '{assigned_sub}'")
    wid = worker_id if worker_id is not None else worker_of_run(target, run_id)
    if is_admin(principal):
        return Decision(True, "admin", worker_id=wid)
    if not wid:
        return Decision(True, "legacy_no_worker")
    approvers = approvers_for(target, wid)
    if not approvers:
        return Decision(True, "legacy_no_approvers", worker_id=wid)
    units = principal_unit_refs(target, principal,
                                tenant_id=str(getattr(principal, "tenant_id", "")
                                              or ""))
    if _matches_approver(approvers, sub=subject_of(principal), units=units,
                         roles=roles_of(principal)):
        return Decision(True, "assigned_approver", worker_id=wid)
    return Decision(False, "approver_not_assigned",
                    "phiếu này thuộc người duyệt được giao của nhân viên số", wid)


def decidable_run_ids(target: Any, principal: Any,
                      run_ids: Sequence[str]) -> set[str]:
    """Subset of ``run_ids`` whose approvals ``principal`` may see / decide.

    Batched: ONE statement resolves every run's owning worker, then :func:`may_decide`'s
    rule runs once per distinct worker. A ``run_id`` with no row stays visible.
    """
    ids = [str(r) for r in dict.fromkeys(run_ids) if str(r or "").strip()]
    if not ids:
        return set()
    if is_admin(principal):
        return set(ids)
    by_run = {str(r["run_id"]): str(r.get("worker_id") or "")
              for r in fetch_rows(target, _RUN_WORKER_SQL, {"run_ids": ids})}
    out = {rid for rid in ids if not by_run.get(rid, "")}
    units = principal_unit_refs(target, principal,
                                tenant_id=str(getattr(principal, "tenant_id", "")
                                              or ""))
    sub = subject_of(principal)
    verdict: dict[str, bool] = {}
    for rid in ids:
        wid = by_run.get(rid, "")
        if not wid:
            continue
        if wid not in verdict:
            approvers = approvers_for(target, wid)
            verdict[wid] = (not approvers) or _matches_approver(
                approvers, sub=sub, units=units, roles=roles_of(principal))
        if verdict[wid]:
            out.add(rid)
    return out


def visible_approvals(target: Any, principal: Any, rows: Sequence[dict]) -> list[dict]:
    """The approvals ``principal`` may see / decide — the read twin of :func:`may_decide`
    (assignee first, then :func:`decidable_run_ids`; a run-less row stays visible)."""
    mine = [_assignee_verdict(principal, r.get("assigned_sub")) for r in rows]
    ok = decidable_run_ids(target, principal, [str(r.get("run_id") or "")
                                               for r, m in zip(rows, mine) if m is None])
    return [r for r, m in zip(rows, mine)
            if m or (m is None and (not r.get("run_id") or str(r["run_id"]) in ok))]


__all__ = [
    "ASSIGNMENT_PARAM_KEYS", "PERMISSION_RUN_TRIGGER", "Decision",
    "approvers_for", "assignment_params", "assignment_predicate", "cursor_of",
    "decidable_run_ids", "fetch_one", "fetch_rows", "has_permission", "is_admin",
    "may_decide", "may_run", "may_run_as_subject", "principal_unit_refs", "roles_of",
    "subject_of", "visible_approvals", "worker_of_run",
]
