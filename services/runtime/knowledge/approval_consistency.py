"""D-A2: the chain's roles and the RBAC matrix are ONE source of truth (spec wave-3 R-12).

:mod:`faq_approval` holds the RULE ("a stage's verdict belongs to its ``role``") and
:data:`services.api.permissions.PERMISSIONS` holds the GRANT ("who may touch FAQ at
all" = ``kb.faq.edit``). Both are data, edited by different people on different
screens, and nothing made them agree: an admin may revoke a role from the matrix while
an active stage still names it, and the step silently becomes one **nobody can give
the verdict for** — every FAQ waiting there is frozen with no error anywhere, because
each half is individually valid.

This module is the detector for that disagreement:

* :func:`unactionable_stages` — the ONE definition ("this step's own role cannot pass
  the ``kb.faq.edit`` gate"), which :func:`count_unactionable_stages`,
  :func:`pending_blocked`, :func:`warnings` and :func:`refresh_gauges` all read. The
  count an operator sees, the warning an admin is shown and the gauge Prometheus
  scrapes can therefore never disagree.
* :func:`count_orphan_editors` — the mirror defect: a role the matrix grants
  ``kb.faq.edit`` which owns no active stage. Expected non-zero (the authoring group
  writes FAQ, HR releases them), so it carries NO gauge — it is report-only, for the
  admin who granted a department contact the right and wonders why no approve button
  appears.

**OQ-1(b): RBAC is the only grant path.** The rejected alternative (D-A1) opened the
verdict endpoints to any role named by an active stage, which would have made the
disagreement harmless by widening authorization instead of reporting it. The decision
keeps ``kb.faq.edit`` the single door — ``hr.operator`` / ``hr.lead`` /
``hr.approver`` hold it from the SOURCE (``permissions._KB_HR_GROUP``) — so a
disagreement is a real misconfiguration and must be VISIBLE rather than absorbed.

**The admin override is deliberately not counted as "actionable".**
:func:`faq_approval.may_act` lets ``platform.admin`` act at any stage, so measuring
through it would report zero forever and hide every broken step behind a break-glass
nobody should be routing approvals through. What is measured is the step's OWN role.

No SQL is written here, unlike the :mod:`faq_unservable` template it otherwise
follows: the chain's two-level resolution (a tenant row overrides the shared one,
``archived`` included, superseded ids kept as ``alias_ids``) lives in
:func:`faq_approval.load_chain`, and the pending-per-stage query in
:func:`faq_approval.pending_counts`. Re-encoding either as SQL here would create the
second source of truth R-12 exists to remove.

Pure DB reads + Prometheus. Nothing here writes or commits.
"""
from __future__ import annotations

import logging
from typing import Any, Sequence


from . import faq_approval, metrics as _m
from .metrics_extra import (  # T-3 owns the series (one registration)
    APPROVAL_STAGE_PENDING_BLOCKED,
    APPROVAL_STAGE_UNACTIONABLE,
)

logger = logging.getLogger(__name__)

#: The ONE permission that opens the FAQ verdict surface (OQ-1(b)). Mirrors
#: ``services.api._kb_faq_http.EDIT``; asserted against the registry by
#: :func:`granted_roles`, so a rename fails loud instead of reporting a false zero.
FAQ_EDIT_PERMISSION = "kb.faq.edit"

#: Matrix keys whose edit can break the invariant ⇒ re-check right after the write
#: (R-12). ``kb.admin`` is in the set because it gates the stage-admin surface: an
#: admin who can no longer read the chain cannot repair a stage either.
WATCHED_PERMISSIONS: tuple[str, ...] = (FAQ_EDIT_PERMISSION, "kb.admin")

#: Machine code on every warning this module emits (the FE keys its banner off it,
#: never off the Vietnamese prose).
WARN_STAGE_UNACTIONABLE = "APPROVAL_STAGE_UNACTIONABLE"

#: Active approval stages whose own role cannot pass the ``kb.faq.edit`` gate — the
#: step exists, has a queue, and no holder of its role can decide. A GAUGE, not a
#: counter: it must be able to go back DOWN the moment the grant is restored. A
#: shared (``tenant_id IS NULL``) stage blocks EVERY tenant, so it is reported under
#: each one — the alert has to fire where the frozen queue is.
#: (Series: ``metrics_extra.APPROVAL_STAGE_UNACTIONABLE``.)

#: The DAMAGE behind the stage count: FAQ sitting in the chain at a stage nobody can
#: act on. ``agentos_kb_approval_stage_unactionable`` says the configuration is
#: wrong; this says how much content is frozen by it — and it is the number that
#: justifies paging someone. (Series: ``metrics_extra.APPROVAL_STAGE_PENDING_BLOCKED``.)

#: ``kb_approval_stage.tenant_id IS NULL`` = the chain shared by every tenant. Used
#: as the dict key for a shared row so :func:`count_unactionable_stages` counts ROWS
#: (one broken shared stage is one defect, not one per tenant) while the gauge still
#: reports it per tenant.
SHARED_TENANT_KEY = ""


def granted_roles(permission_key: str = FAQ_EDIT_PERMISSION) -> tuple[str, ...]:
    """Roles the matrix currently grants ``permission_key`` (DB override → code default).

    Goes through ``rbac_permissions_store.get_roles`` — the SAME resolver
    ``authz_evaluator`` feeds ``Principal.has_any``, so this module can never judge a
    stage against a role set the live gate would disagree with. That resolver is
    fail-safe DENY (a DB error degrades to the code default, never broader) and raises
    ``KeyError`` for a key outside the registry, which is the fail-loud this module
    wants: a renamed permission must not silently report "every stage is fine".
    """
    from services.runtime.rbac_permissions_store import get_roles

    return tuple(get_roles(permission_key))


def unactionable_stages(conn: Any, tenant_id: str, *,
                        granted: Sequence[str] | None = None,
                        category_id: int | None = None) -> tuple[faq_approval.Stage, ...]:
    """Active stages of ``tenant_id``'s chain whose OWN role is not granted the FAQ
    permission. THE definition — every count, warning and gauge below derives from it.

    The chain comes from :func:`faq_approval.load_chain`, so tenant overrides,
    ``archived`` removals and ``alias_ids`` behave exactly as they do for a real
    verdict; ``platform.admin``'s standing override is excluded on purpose (see the
    module docstring). Read-only.

    ``category_id`` (R-13) selects WHICH chain: a category-scoped step is not part of
    the floor chain, so a sweep that only ever asked for the floor would be BLIND to
    every per-category step — a finance release whose role lost the grant would freeze
    its queue with nothing reported anywhere. :func:`_scopes` enumerates the scopes.
    """
    allowed = set(granted if granted is not None else granted_roles())
    return tuple(s for s in faq_approval.load_chain(conn, tenant_id,
                                                    category_id=category_id)
                 if s.role not in allowed)


def _scopes(conn: Any) -> tuple[int | None, ...]:
    """Every scope a chain is configured for: the floor (``None``) + each category
    owning at least one ACTIVE row (R-13).

    Bounded by the CONFIGURATION (a handful of rows an admin wrote), not by content
    data, so this cannot grow with traffic.
    """
    with conn.cursor() as cur:
        cur.execute("SELECT DISTINCT category_id FROM kb_approval_stage "
                    "WHERE status = 'active' AND category_id IS NOT NULL ORDER BY 1")
        return (None, *(int(r["category_id"]) for r in cur.fetchall()))


def _unactionable_everywhere(conn: Any, tenant_id: str, *,
                             granted: Sequence[str]) -> tuple[faq_approval.Stage, ...]:
    """The union over every configured scope, each stage ROW at most once.

    De-duplicated by ``Stage.id`` because the floor rows appear in every category's
    resolved chain: counting them once per category would multiply both the defect
    count and the frozen-queue total by the number of categories.
    """
    seen: set[int] = set()
    found: list[faq_approval.Stage] = []
    for category_id in _scopes(conn):
        for stage in unactionable_stages(conn, tenant_id, granted=granted,
                                         category_id=category_id):
            if stage.id in seen:
                continue
            seen.add(stage.id)
            found.append(stage)
    return tuple(found)


def _tenants() -> tuple[str, ...]:
    """The closed tenant set the gauges are labelled with (``metrics.KNOWN_TENANTS``).

    Bounded by construction (R-10 cardinality): this never iterates whatever tenant
    strings happen to be in the data, so a malformed token cannot grow the series
    space — and a chain is only ever loaded for a tenant the platform knows.
    """
    return tuple(_m.KNOWN_TENANTS)


def _by_tenant(conn: Any) -> dict[str, tuple[faq_approval.Stage, ...]]:
    granted = granted_roles()
    return {tenant: _unactionable_everywhere(conn, tenant, granted=granted)
            for tenant in _tenants()}


def count_unactionable_stages(conn: Any) -> dict[str, int]:
    """``{owner: n}`` broken stage ROWS, keyed by the row's owner (:data:`SHARED_TENANT_KEY`
    for the shared chain). An empty dict means the invariant holds — what R-12's CI
    acceptance asserts.

    Keyed by OWNER, not by affected tenant, so one broken shared stage is one defect
    (``{"": 1}``) rather than one per tenant; :func:`refresh_gauges` does the per-tenant
    fan-out for the alert. Read-only.
    """
    totals: dict[str, int] = {}
    seen: set[int] = set()
    for stages in _by_tenant(conn).values():
        for stage in stages:
            if stage.id in seen:
                continue
            seen.add(stage.id)
            key = stage.tenant_id or SHARED_TENANT_KEY
            totals[key] = totals.get(key, 0) + 1
    return totals


def count_orphan_editors(conn: Any) -> dict[str, int]:
    """``{tenant: n}`` roles granted ``kb.faq.edit`` that own no active stage.

    The mirror of :func:`count_unactionable_stages`: they may write FAQ but no step
    will ever take their verdict. Report-only, NO gauge — for the authoring group this
    is the intended design (they author, HR releases), so a non-zero value is normal
    and must not look like an incident. It answers the admin who granted the right to
    a department contact and found no approve button. ``platform.admin`` is excluded
    (its standing override is not an orphan). Read-only.
    """
    granted = granted_roles()
    out: dict[str, int] = {}
    scopes = _scopes(conn)
    for tenant in _tenants():
        active = {s.role for c in scopes
                  for s in faq_approval.load_chain(conn, tenant, category_id=c)}
        orphans = [r for r in granted
                   if r != faq_approval.ADMIN_ROLE and r not in active]
        if orphans:
            out[tenant] = len(orphans)
    return out


def pending_blocked(conn: Any) -> dict[str, int]:
    """``{tenant: n}`` FAQ frozen in the chain at a stage nobody can act on.

    Per-stage queue depth comes from :func:`faq_approval.pending_counts` (the engine's
    own badge query, so "waiting here" means exactly what the screen shows), and a
    stage's ``alias_ids`` are added in — a row still pointing at the shared stage id
    that a tenant override superseded is waiting at the SAME step, and dropping it
    would under-report the damage. Read-only.
    """
    out: dict[str, int] = {}
    for tenant, stages in _by_tenant(conn).items():
        if not stages:
            continue
        counts = faq_approval.pending_counts(conn, tenant)
        total = sum(counts.get(s.id, 0) + sum(counts.get(a, 0) for a in s.alias_ids)
                    for s in stages)
        if total:
            out[tenant] = total
    return out


def _message(stage: faq_approval.Stage, pending: int) -> str:
    return (f"Bước duyệt “{stage.label}” ({stage.stage_key}) do vai {stage.role} "
            f"quyết định, nhưng vai này không có quyền {FAQ_EDIT_PERMISSION} — hiện "
            f"KHÔNG AI quyết được ở bước này ({pending} FAQ đang chờ). Hãy cấp lại "
            f"quyền cho vai, đổi vai của bước, hoặc gỡ bước này khỏi chuỗi.")


def warnings(conn: Any, tenant_id: str | None = None) -> list[dict[str, Any]]:
    """Explicit, user-facing warnings — one per broken stage, Vietnamese + machine code.

    This is what an admin surface answers with (R-12: a write that makes a step
    undecidable is reported, never silently accepted). Each entry names the stage, the
    role that lost the grant, how many FAQ are frozen behind it, and the three ways
    out — re-grant the role, re-point the stage, or retire the stage — because a
    warning an admin cannot act on is just noise. ``tenant_id`` narrows to one tenant
    (an admin editing one chain); omit it for the platform-wide sweep.

    ONE entry per stage ROW, keyed exactly as :func:`count_unactionable_stages` keys
    its totals: a shared stage is ONE configuration defect whose ``pending`` sums
    every tenant's frozen queue, not one warning per tenant saying the same thing.
    Emitting it twice would make the count an operator reads and the banner an admin
    reads disagree about how many things are wrong — the precise failure this module
    exists to end.
    """
    scope = (tenant_id,) if tenant_id else _tenants()
    granted = granted_roles()
    by_stage: dict[int, dict[str, Any]] = {}
    for tenant in scope:
        stages = _unactionable_everywhere(conn, tenant, granted=granted)
        if not stages:
            continue
        counts = faq_approval.pending_counts(conn, tenant)
        for stage in stages:
            pending = counts.get(stage.id, 0) + sum(
                counts.get(a, 0) for a in stage.alias_ids)
            entry = by_stage.get(stage.id)
            if entry is None:
                by_stage[stage.id] = {
                    "code": WARN_STAGE_UNACTIONABLE,
                    "tenant_id": stage.tenant_id or SHARED_TENANT_KEY,
                    "stage_key": stage.stage_key,
                    "stage_id": stage.id,
                    "role": stage.role,
                    "pending": pending,
                    "message_vi": _message(stage, pending),
                }
                continue
            entry["pending"] += pending
            entry["message_vi"] = _message(stage, entry["pending"])
    return [by_stage[key] for key in sorted(by_stage)]


def refresh_gauges(conn: Any) -> dict[str, int]:
    """Publish both gauges from ONE pass; return ``{"unactionable": n, "pending_blocked": n}``.

    Every known tenant is written — zeros included — so a repaired tenant reports 0
    instead of keeping its last non-zero sample forever (a gauge only set when
    something is found is indistinguishable from a gauge nobody updates). A broken
    SHARED stage is counted for every tenant: it freezes all of their queues.
    """
    per_tenant = _by_tenant(conn)
    blocked = pending_blocked(conn)
    for tenant in _tenants():
        APPROVAL_STAGE_UNACTIONABLE.labels(tenant=tenant).set(
            len(per_tenant.get(tenant, ())))
        APPROVAL_STAGE_PENDING_BLOCKED.labels(tenant=tenant).set(
            blocked.get(tenant, 0))
    return {"unactionable": sum(count_unactionable_stages(conn).values()),
            "pending_blocked": sum(blocked.values())}


def startup_check(conn: Any) -> dict[str, Any]:
    """Boot-time invariant check: count → publish the gauges → log. NEVER raises.

    Returns ``{"unactionable": n, "pending_blocked": n, "warnings": [...]}``.

    The caller is the API bootstrap, so an unreachable ``kb_approval_stage`` must not
    stop the service from starting (same contract as
    :func:`faq_unservable.startup_check`): a failure is logged with its exception
    class and the gauges are left unset, which is itself visible — no samples means
    nobody measured. Read-only, so there is nothing to roll back.

    Unlike that template this check does NOT repair: both halves of the disagreement
    are deliberate human edits (a role set an admin chose, a chain HR configured), and
    guessing which one was the mistake could re-grant a right somebody revoked on
    purpose. The resolution is a governance decision — report it loudly, let a human
    pick the side.
    """
    out: dict[str, Any] = {"unactionable": 0, "pending_blocked": 0, "warnings": []}
    try:
        found = warnings(conn)
        totals = refresh_gauges(conn)
    except Exception as exc:  # noqa: BLE001 — an invariant check must never block boot
        logger.warning("kb approval consistency check skipped (%s): %s",
                       type(exc).__name__, exc)
        return out
    out.update(warnings=found, **totals)
    if found:
        logger.warning(
            "kb approval chain inconsistent at boot: %d stage(s) have a role without "
            "%s, freezing %d FAQ — %s", totals["unactionable"], FAQ_EDIT_PERMISSION,
            totals["pending_blocked"],
            "; ".join(f"{w['stage_key']}→{w['role']}" for w in found))
    else:
        logger.info("kb approval chain invariant holds at boot (every active stage's "
                    "role is granted %s)", FAQ_EDIT_PERMISSION)
    return out


__all__ = [
    "APPROVAL_STAGE_PENDING_BLOCKED", "APPROVAL_STAGE_UNACTIONABLE",
    "FAQ_EDIT_PERMISSION", "SHARED_TENANT_KEY", "WARN_STAGE_UNACTIONABLE",
    "WATCHED_PERMISSIONS", "count_orphan_editors", "count_unactionable_stages",
    "granted_roles", "pending_blocked", "refresh_gauges", "startup_check",
    "unactionable_stages", "warnings",
]
