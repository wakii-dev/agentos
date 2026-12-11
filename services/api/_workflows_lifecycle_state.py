"""Workflow lifecycle state machine — ownership, transitions, restore, diff (T-28).

Named ``_workflows_lifecycle_state`` (plural ``workflows``, suffix ``_state``) so it
is never confused with the carried :mod:`services.api._workflow_lifecycle`, which
owns exactly ONE thing — :func:`~services.api._workflow_lifecycle.archive_workflow`,
the soft-delete that also cancels Temporal schedules. This module **calls** that
function for the archive step; it does not re-implement it (rules.md §13.1.3: one
canonical path, no second door).

What lives here (and why not in the route module)
-------------------------------------------------
The HTTP layer resolves the caller and maps errors; the rules below are the
*harness* **Validation** component (rules.md §0 #3) and must be reachable from a
test without a TestClient. Mirrors the sibling ``runtime/skills/lifecycle.py``
verbatim in shape — same verbs, same grace window, same audit posture — so the
two surfaces cannot drift into different lifecycle semantics.

State machine (SDD ch.1 §1.4; vocabulary from ``migrations/_status_vocab.py``)::

    draft ──publish──> published ──deprecate──> deprecated ──archive──> archived
      │                    ▲                                               │
      └──tested────────────┘                            unarchive (admin) ──┘

``workflows.status`` CHECK is ``(draft, tested, published, deprecated, archived)``
— verified in ``_status_vocab.py:104``. v2's ``active`` is NOT a v3 value, so no
alias handling is needed here.

Ownership
---------
``workflows.owner_sub`` is the control. Legacy rows created before this task have
``owner_sub = ''`` (``create_workflow`` only wrote ``created_by``), so ownership
falls back to ``created_by`` — and when BOTH are empty only a platform admin may
write. That is deliberately fail-closed-with-an-exit: the row is not silently
writable by everyone, and an admin can hand it to a real owner with
``POST /workflows/{id}/transfer``.
"""
from __future__ import annotations

import logging
from typing import Any

from services.runtime.workers.membership_access import workflow_visible

logger = logging.getLogger("agentos.api.workflows_lifecycle_state")

# Grace window + archive blockers live in ``_workflows_lifecycle_grace`` (split at the
# size budget, TD-1960); re-exported here so callers keep one import surface.
from ._workflows_lifecycle_grace import (  # noqa: E402,F401
    GRACE_DAYS, _grace_until, active_blockers, deprecated_at, grace_deadline,
)

#: Statuses that mean "this workflow is live for consumers".
PUBLISHED_STATUSES = ("published",)

#: Visibility scopes wider than personal — publishing into one needs an approver
#: (SDD §1.4). Mirrors ``runtime/skills/lifecycle.WIDE_SCOPES``.
WIDE_SCOPES = ("department", "tenant", "ho")

VISIBILITIES = ("personal", "department", "tenant", "ho")
STATUSES = ("draft", "tested", "published", "deprecated", "archived")


class WorkflowLifecycleError(Exception):
    """Base class for every workflow-lifecycle failure."""


class WorkflowNotFound(WorkflowLifecycleError):
    """No such workflow in the caller's tenant (route → 404).

    A cross-tenant id is indistinguishable from a missing one: the repo convention
    that stops an id-probing oracle.
    """


class WorkflowConflict(WorkflowLifecycleError):
    """An illegal transition or a still-referenced archive (route → 409)."""


class WorkflowValidationError(WorkflowLifecycleError):
    """A field failed validation (route → 422)."""


class WorkflowApprovalRequired(WorkflowLifecycleError):
    """This scope needs an approver (route → 403), never a silent downgrade."""


# ── Reads ────────────────────────────────────────────────────────────────────

def _load(store, tenant_id: str, wf_id: str, *, is_admin: bool = False,
          principal: Any = None) -> dict:
    """The workflow row, or raise :class:`WorkflowNotFound`.

    Tenant-hard-scoped. ``is_admin`` drops the predicate for platform oversight,
    the same posture ``routes_workflows._load_owned_workflow`` already takes on the
    read endpoints. ``principal`` (a READ door, spec kb-chat-intent-access OQ-6) ⇒
    also not found when the row is not VISIBLE to it (``membership_access.
    workflow_visible``, R-7) — the same 404 as another tenant's, as ``GET /workflows/{id}``.
    """
    with store._conn() as c:
        if is_admin:
            row = store._fetchone(c, "SELECT * FROM workflows WHERE id=%s", (wf_id,))
        else:
            row = store._fetchone(
                c, "SELECT * FROM workflows WHERE id=%s AND tenant_id=%s",
                (wf_id, tenant_id))
    data = store._row(row, json_cols=["definition_json"])
    if data and principal is not None and not is_admin and not workflow_visible(
            store, principal, wf_id, tenant_id=tenant_id):
        data = None
    if not data:
        raise WorkflowNotFound(f"Không tìm thấy quy trình {wf_id}")
    return data


def owner_of(row: dict) -> str:
    """The effective owner subject: ``owner_sub``, else the legacy ``created_by``.

    Returns ``""`` when neither is set — see the module docstring for why that is
    admin-only rather than open.
    """
    return (row.get("owner_sub") or row.get("created_by") or "").strip()


def can_write(row: dict, actor_sub: str, *, is_admin: bool = False) -> bool:
    """Whether ``actor_sub`` may MUTATE this workflow: its owner, or an admin."""
    owner = owner_of(row)
    return bool(is_admin or (owner and owner == actor_sub))


def load_for_write(store, tenant_id: str, wf_id: str, *, actor_sub: str,
                   is_admin: bool = False) -> dict:
    """The row IF the caller may mutate it, else 404 / :class:`PermissionError`.

    Not-found is checked in the caller's own tenant first, so a foreign workflow is
    a 404 and never a 403 that would confirm it exists.
    """
    row = _load(store, tenant_id, wf_id, is_admin=is_admin)
    if not can_write(row, actor_sub, is_admin=is_admin):
        raise PermissionError(
            f"quy trình {wf_id} thuộc {owner_of(row) or 'không rõ'} — "
            "chỉ chủ sở hữu hoặc quản trị viên sửa được")
    return row


_VERSION_COLUMNS = ("id, workflow_id, version, definition_json AS definition, definition_hash, "
                    "gate_signature, changelog, skill_refs, published_by, published_at")
_VERSION_JSON_COLS = ["definition", "skill_refs"]  # TD-0450: contract keys, no tenant_id


def version_rows(store, wf_id: str, tenant_id: str, *, is_admin: bool = False,
                 principal: Any = None) -> list[dict]:
    """Every published version of a workflow, newest first.

    Reads ``workflow_versions`` — the append-only table the version-pin task (T-26)
    owns — so the history shown here is exactly what a run can be pinned to. No
    second version list. ``principal``: see :func:`_load` (R-7 on a read door).
    """
    _load(store, tenant_id, wf_id, is_admin=is_admin, principal=principal)
    with store._conn() as c:
        rows = store._fetchall(
            c,
            f"SELECT {_VERSION_COLUMNS} FROM workflow_versions WHERE workflow_id=%s "
            "ORDER BY published_at DESC, id DESC",
            (wf_id,))
    return [store._row(r, json_cols=_VERSION_JSON_COLS) or {} for r in rows]


def version_row(store, wf_id: str, tenant_id: str, version_ref: str, *,
                is_admin: bool = False, principal: Any = None) -> dict:
    """One version by ``id`` **or** by semver string (both are stable handles).

    Accepting the semver too means a human-written link (``…/versions/1.3.0``)
    resolves, instead of forcing every caller to carry the opaque row id.
    ``principal``: see :func:`_load` (R-7 on a read door).
    """
    _load(store, tenant_id, wf_id, is_admin=is_admin, principal=principal)
    with store._conn() as c:
        row = store._fetchone(
            c,
            f"SELECT {_VERSION_COLUMNS} FROM workflow_versions WHERE workflow_id=%s "
            "AND (id=%s OR version=%s) ORDER BY published_at DESC LIMIT 1",
            (wf_id, version_ref, version_ref))
    data = store._row(row, json_cols=_VERSION_JSON_COLS)
    if not data:
        raise WorkflowNotFound(
            f"Không tìm thấy phiên bản {version_ref} của quy trình {wf_id}")
    return data


# ── Diff ─────────────────────────────────────────────────────────────────────

def _step_index(definition: Any) -> dict[str, dict]:
    """``{step_id: step}`` from a definition, tolerating a malformed shape.

    A definition is user data: a missing/garbage ``steps`` must yield an empty
    index (the diff then reads as "everything added/removed"), never an exception
    that would 500 a read endpoint.
    """
    steps = (definition or {}).get("steps") if isinstance(definition, dict) else None
    out: dict[str, dict] = {}
    for i, step in enumerate(steps or []):
        if not isinstance(step, dict):
            continue
        out[str(step.get("id") or step.get("step_id") or f"#{i}")] = step
    return out


def _names(definition: Any, key: str) -> list[str]:
    items = (definition or {}).get(key) if isinstance(definition, dict) else None
    return [str(it.get("name")) for it in (items or [])
            if isinstance(it, dict) and it.get("name")]


def diff_definitions(before: Any, after: Any) -> dict:
    """A structural diff of two workflow definitions.

    Deterministic and pure (harness **Validation**, not a model call): the owner
    answering "what changed between the version that broke and the one before it"
    must get the same answer every time. Steps are compared by id — the only
    stable handle a definition has — and a changed step reports WHICH keys moved,
    not a blob, so a reviewer can see "params changed" vs "the skill was swapped".
    """
    b_steps, a_steps = _step_index(before), _step_index(after)
    changed: list[dict] = []
    for step_id in sorted(set(b_steps) & set(a_steps)):
        b_step, a_step = b_steps[step_id], a_steps[step_id]
        if b_step == a_step:
            continue
        keys = sorted(set(b_step) | set(a_step))
        changed.append({
            "step_id": step_id,
            "changed_keys": [k for k in keys if b_step.get(k) != a_step.get(k)],
        })
    b_inputs, a_inputs = _names(before, "inputs"), _names(after, "inputs")
    return {
        "steps_added": sorted(set(a_steps) - set(b_steps)),
        "steps_removed": sorted(set(b_steps) - set(a_steps)),
        "steps_changed": changed,
        "inputs_added": sorted(set(a_inputs) - set(b_inputs)),
        "inputs_removed": sorted(set(b_inputs) - set(a_inputs)),
        "identical": bool(before == after),
    }


# ── Transitions ──────────────────────────────────────────────────────────────

def deprecate_workflow(store, tenant_id: str, wf_id: str, *, actor_sub: str,
                       reason: str, replaced_by: str | None = None,
                       is_admin: bool = False) -> dict:
    """``published → deprecated``: stop offering it, point consumers at the
    replacement, and start the grace clock.

    ``reason`` is mandatory: a deprecation nobody can explain is the thing an
    auditor cannot act on. A draft/tested workflow is DELETED, not deprecated —
    raising instead of silently archiving keeps the two verbs distinct.
    """
    row = load_for_write(store, tenant_id, wf_id, actor_sub=actor_sub,
                         is_admin=is_admin)
    clean_reason = (reason or "").strip()
    if not clean_reason:
        raise WorkflowValidationError("reason must not be empty")
    if row["status"] in ("draft", "tested"):
        raise WorkflowConflict(
            "một quy trình chưa publish thì XOÁ, không thu hồi "
            "(DELETE /workflows/{wf_id})")
    if row["status"] == "archived":
        raise WorkflowConflict("quy trình đã lưu trữ — không còn gì để thu hồi")
    if replaced_by:
        if replaced_by == wf_id:
            raise WorkflowValidationError("replaced_by must not be the workflow itself")
        # Tenant-scoped existence check: a replacement in another tenant is not a
        # replacement anybody here can migrate to. A bad pointer is a 422 naming
        # the FIELD — the workflow being deprecated does exist, so a 404 here
        # would point the owner at the wrong problem.
        try:
            _load(store, tenant_id, replaced_by)
        except WorkflowNotFound as exc:
            raise WorkflowValidationError(
                f"unknown replaced_by {replaced_by!r}") from exc
    now = store._now()
    with store._conn() as c:
        store._exec(
            c,
            "UPDATE workflows SET status='deprecated', replaced_by=%s, updated_at=%s "
            "WHERE id=%s AND tenant_id=%s",
            (replaced_by, now, wf_id, row["tenant_id"]))
    store.audit(event_type="workflow.deprecated", actor=actor_sub,
                tenant_id=row["tenant_id"],
                payload={"workflow_id": wf_id, "reason": clean_reason,
                         "replaced_by": replaced_by, "grace_days": GRACE_DAYS})
    # Status left 'published' ⇒ disarm its pack triggers (ONE reconcile; never raises,
    # a failure is healed by the worker-boot reconcile — TD-1960).
    from services.runtime.triggers.arming import resync_triggers
    resync_triggers(store, [wf_id])
    return {"workflow_id": wf_id, "status": "deprecated", "replaced_by": replaced_by,
            "grace_until": _grace_until(store, row["tenant_id"], wf_id)}


async def archive_workflow_guarded(store, tenant_id: str, wf_id: str, *,
                                   actor_sub: str, reason: str = "",
                                   force: bool = False,
                                   is_admin: bool = False) -> dict:
    """Soft-archive with the R-25 guards, then delegate the mechanics.

    The *mechanics* (archive the row, cancel + delete the Temporal schedules,
    deactivate the originating team session, idempotently) already exist exactly
    once, in :func:`services.api._workflow_lifecycle.archive_workflow`. This adds
    only the lifecycle GUARDS the spec asks for and then calls it:

    * blocked while an enabled schedule or an in-flight shift still references it
      ("chặn archive khi còn tham chiếu active");
    * blocked until the 30-day grace window has run out;
    * a platform admin may ``force`` past both, and the force is written into the
      audit payload because "an admin overrode the safety check" is precisely what
      an auditor needs to see.
    """
    row = load_for_write(store, tenant_id, wf_id, actor_sub=actor_sub,
                         is_admin=is_admin)
    row_tenant = row["tenant_id"]
    if row["status"] == "archived":
        return {"workflow_id": wf_id, "status": "archived", "already_archived": True,
                "schedules_cancelled": 0, "forced": False}
    forcing = bool(force and is_admin)
    if force and not is_admin:
        raise PermissionError("chỉ quản trị viên được bỏ qua kiểm tra khi lưu trữ")
    blockers = active_blockers(store, wf_id)
    blocked = bool(blockers["schedules"] or blockers["runs"])
    if blocked and not forcing:
        raise WorkflowConflict(
            "còn %d lịch đang bật và %d ca làm đang chạy tham chiếu quy trình này "
            "— chuyển chúng sang bản thay thế trước"
            % (len(blockers["schedules"]), len(blockers["runs"])))
    deadline = grace_deadline(store, row_tenant, wf_id)
    if deadline is not None and deadline > store._now() and not forcing:
        raise WorkflowConflict(
            f"thời gian chuyển tiếp còn tới {deadline.isoformat()} — lưu trữ sau "
            "mốc đó, hoặc nhờ quản trị viên bỏ qua")
    from ._workflow_lifecycle import archive_workflow
    result = await archive_workflow(wf_id, tenant_id=row_tenant)
    store.audit(event_type="workflow.archived", actor=actor_sub, tenant_id=row_tenant,
                payload={"workflow_id": wf_id, "reason": (reason or "").strip(),
                         "forced": bool(blocked and forcing),
                         "blocked_schedules": len(blockers["schedules"]),
                         "blocked_runs": len(blockers["runs"]),
                         "schedules_cancelled": result.schedules_cancelled,
                         "session_deactivated": result.session_deactivated})
    return {"workflow_id": wf_id, "status": "archived",
            "already_archived": result.already_archived,
            "schedules_cancelled": result.schedules_cancelled,
            "forced": bool(blocked and forcing)}


def unarchive_workflow(store, tenant_id: str, wf_id: str, *, actor_sub: str,
                       reason: str, is_admin: bool = False) -> dict:
    """``archived → published | draft`` (platform admin + a reason — SDD §1.4). Back to
    ``published`` only when a published version still exists (else ``draft``)."""
    if not is_admin:
        raise PermissionError("phục hồi quy trình đã lưu trữ là hành động của quản trị viên")
    clean_reason = (reason or "").strip()
    if not clean_reason:
        raise WorkflowValidationError("reason must not be empty")
    row = _load(store, tenant_id, wf_id, is_admin=True)
    if row["status"] != "archived":
        raise WorkflowConflict(f"quy trình đang ở trạng thái {row['status']}, không phải archived")
    versions = version_rows(store, wf_id, row["tenant_id"], is_admin=True)
    target = "published" if versions else "draft"
    from services.runtime.workflow_versions import refresh_published_examples, set_published
    with store._conn() as c:  # 'published' only via the ONE door (registry R-2)
        pub = set_published(c.cursor(), wf_id, tenant_id=row["tenant_id"], actor=actor_sub,
                            source="unarchive") if target == "published" else store._exec(
            c, "UPDATE workflows SET status='draft', updated_at=NOW() "
               "WHERE id=%s AND tenant_id=%s", (wf_id, row["tenant_id"]))
    if target == "published":
        refresh_published_examples(pub, store._conn)
    store.audit(event_type="workflow.unarchived", actor=actor_sub,
                tenant_id=row["tenant_id"],
                payload={"workflow_id": wf_id, "reason": clean_reason,
                         "status": target})
    return {"workflow_id": wf_id, "status": target}


def transfer_workflow(store, tenant_id: str, wf_id: str, *, actor_sub: str,
                      new_owner_sub: str, reason: str = "",
                      is_admin: bool = False, can_transfer_any: bool = False
                      ) -> dict:
    """Hand a workflow to a new owner (R-22 "chuyển chủ khi owner nghỉ việc").

    Two different permissions on purpose: handing over your OWN process is
    self-service (``workflow.transfer``); re-homing SOMEONE ELSE's is
    ``workflow.transfer_any`` — the admin-class verb. ``can_transfer_any`` is
    resolved by the route from the RBAC matrix, never from a role tuple hardcoded
    here.
    """
    clean_owner = (new_owner_sub or "").strip()
    if not clean_owner:
        raise WorkflowValidationError("new_owner_sub must not be empty")
    row = _load(store, tenant_id, wf_id, is_admin=is_admin)
    previous = owner_of(row)
    if not (can_write(row, actor_sub, is_admin=is_admin) or can_transfer_any):
        raise PermissionError(
            "chuyển chủ sở hữu quy trình của người khác cần quyền workflow.transfer_any")
    if previous == clean_owner:
        raise WorkflowConflict(f"quy trình đã thuộc {clean_owner}")
    now = store._now()
    with store._conn() as c:
        store._exec(
            c,
            "UPDATE workflows SET owner_sub=%s, updated_at=%s WHERE id=%s AND tenant_id=%s",
            (clean_owner, now, wf_id, row["tenant_id"]))
    store.audit(event_type="workflow.transferred", actor=actor_sub,
                tenant_id=row["tenant_id"],
                payload={"workflow_id": wf_id, "from_owner_sub": previous,
                         "to_owner_sub": clean_owner,
                         "reason": (reason or "").strip()})
    return {"workflow_id": wf_id, "owner_sub": clean_owner,
            "previous_owner_sub": previous}


def needs_approver(visibility: str | None) -> bool:
    """Whether publishing at this visibility needs an approver (SDD §1.4).

    Personal scope is self-service; ``department`` and wider is an approval
    decision, not a preference.
    """
    return (visibility or "personal") in WIDE_SCOPES


__all__ = [
    "GRACE_DAYS",
    "PUBLISHED_STATUSES",
    "STATUSES",
    "VISIBILITIES",
    "WIDE_SCOPES",
    "WorkflowApprovalRequired",
    "WorkflowConflict",
    "WorkflowLifecycleError",
    "WorkflowNotFound",
    "WorkflowValidationError",
    "active_blockers",
    "archive_workflow_guarded",
    "can_write",
    "deprecate_workflow",
    "deprecated_at",
    "diff_definitions",
    "grace_deadline",
    "load_for_write",
    "needs_approver",
    "owner_of",
    "transfer_workflow",
    "unarchive_workflow",
    "version_row",
    "version_rows",
]
