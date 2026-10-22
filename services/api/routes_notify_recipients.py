"""``GET/PUT /workflows/{wf_id}/notify-recipients`` — who a workflow's FPT Chat notify
steps send to (spec teach-recorded-workflow-e2e R-15 / D-12 / D-15, contract
``list_workflow_notify_recipients`` / ``put_workflow_notify_recipients``).

Recipients are DATA (``notify_recipients``), never config in the definition:

* the run owner is the implicit recipient of every notify step (``role = owner``).
  When the owner opens this list, their address — the Keycloak ``email`` claim — is
  stored as the ``owner`` row, so the worker can address them without a directory
  lookup (``activities/notify_send.resolve_recipients``);
* ``extra`` rows are added / soft-removed by PUT (the full extra list of one step),
  each change audited ``notify.recipient.added`` / ``notify.recipient.removed``.

Who may do what: the workflow must be visible in the caller's tenant (else ``404``)
and the caller its owner or an admin (``_workflows_lifecycle_state.can_write`` —
anyone else is also a ``404``, so a foreign process is never confirmed). A change
that touches only the caller's own address needs nothing more; adding or removing
anybody else needs ``workflow.edit`` (``403``). Any extra recipient makes the notify
step an L3 external write: ``requires_activation_approval`` is then true, and the
sender refuses the extras unless an enforced approval gates the step.

An extra address must also pass the tenant's RECIPIENT POLICY (allowed e-mail domains,
tenant data — ``services/runtime/notify_recipient_policy``): an added address outside it
is a ``422`` whose item ``type`` is ``recipient_domain_not_allowed`` (nothing written),
counted ``agentos_notify_recipient_refused_total{stage="store"}``.
"""
from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from ._lifecycle_permissions import has_lifecycle_permission, require_lifecycle_permission
from ._workflows_lifecycle_state import WorkflowNotFound, _load, can_write, owner_of
from .auth import Principal, tenant_of

router = APIRouter(tags=["workflows"])

NOTIFY_ACTIVITY = "notify_send"
NOTIFY_KIND = "notify"
Email = Annotated[str, StringConstraints(strip_whitespace=True, max_length=254,
                                         pattern=r"^[^@\s]+@[^@\s]+$")]


class NotifyRecipientsPut(BaseModel):
    """The full EXTRA list of one notify step after the change (owner is implicit)."""

    model_config = ConfigDict(extra="forbid")

    step_id: str = Field(min_length=1)
    emails: list[Email] = Field(max_length=50)


def _store():
    from . import routes_workflows
    return routes_workflows._get_store()


def notify_step_ids(definition: Any) -> list[str]:
    """Ids of the notify steps of a workflow: compiled steps dispatching
    ``notify_send`` and, for a not-yet-compiled graph, nodes of kind ``notify``."""
    if not isinstance(definition, dict):
        return []
    ids = [str(s.get("id")) for s in definition.get("steps") or []
           if isinstance(s, dict) and s.get("activity") == NOTIFY_ACTIVITY]
    for node in definition.get("nodes") or []:
        data = node.get("data") if isinstance(node, dict) else None
        kind = (data or {}).get("stepType") or (node.get("type") if isinstance(node, dict)
                                                else None)
        if kind == NOTIFY_KIND and node.get("id"):
            ids.append(str(node["id"]))
    return list(dict.fromkeys(ids))


def _visible_row(p: Principal, wf_id: str) -> dict:
    store = _store()
    try:
        row = _load(store, tenant_of(p), wf_id, is_admin=bool(p.is_admin))
    except WorkflowNotFound as exc:
        raise HTTPException(404, "workflow not found") from exc
    if not can_write(row, p.username, is_admin=bool(p.is_admin)):
        raise HTTPException(404, "workflow not found")
    return row


def _active_rows(cur: Any, tenant: str, wf_id: str) -> list[dict]:
    cur.execute("SELECT step_id, lower(email) AS email, role, status, added_by, added_at "
                "FROM notify_recipients WHERE tenant_id=%s AND workflow_id=%s "
                "AND status='active' ORDER BY step_id, role DESC, id", (tenant, wf_id))
    return [dict(r) for r in cur.fetchall()]


def store_owner_rows(cur: Any, tenant: str, wf_id: str, steps: list[str],
                      owner: str, email: str) -> None:
    """Record the owner's claim address as the ``owner`` row of every notify step."""
    for step_id in steps:
        cur.execute("UPDATE notify_recipients SET status='removed', removed_by=%s, "
                    "removed_at=NOW() WHERE tenant_id=%s AND workflow_id=%s AND step_id=%s "
                    "AND role='owner' AND status='active' AND lower(email)<>%s",
                    (owner, tenant, wf_id, step_id, email))
        cur.execute("INSERT INTO notify_recipients (tenant_id, workflow_id, step_id, email, "
                    "role, added_by) VALUES (%s,%s,%s,%s,'owner',%s) ON CONFLICT DO NOTHING",
                    (tenant, wf_id, step_id, email, owner))


def _listing(cur: Any, row: dict, p: Principal) -> dict[str, Any]:
    tenant, wf_id = row["tenant_id"], row["id"]
    steps = notify_step_ids(row.get("definition_json"))
    owner = owner_of(row)
    email = (p.email or "").strip().lower()
    if steps and email and owner and p.username == owner:
        store_owner_rows(cur, tenant, wf_id, steps, owner, email)
    rows = [r for r in _active_rows(cur, tenant, wf_id) if r["step_id"] in steps]
    items = [{"step_id": r["step_id"], "email": r["email"], "role": r["role"],
              "status": r["status"], "added_by": r.get("added_by"),
              "added_at": r["added_at"].isoformat() if r.get("added_at") else None}
             for r in rows]
    return {"workflow_id": wf_id, "items": items,
            "requires_activation_approval": any(r["role"] == "extra" for r in rows)}


@router.get("/workflows/{wf_id}/notify-recipients")
async def list_workflow_notify_recipients(
    wf_id: str, p: Principal = Depends(require_lifecycle_permission("workflow.read")),
) -> dict[str, Any]:
    row = _visible_row(p, wf_id)
    store = _store()
    with store._conn() as c:
        return _listing(c.cursor(), row, p)


class RecipientsPermissionDenied(PermissionError):
    """Adding / removing somebody else's address without ``workflow.edit``."""

    def __init__(self, emails: list[str]) -> None:
        self.emails = emails
        super().__init__("thêm/bớt người nhận khác cần quyền workflow.edit")


class RecipientDomainNotAllowed(RecipientsPermissionDenied):
    """An added address outside the tenant's recipient policy. A subclass of
    :class:`RecipientsPermissionDenied` so every writer door already refuses it (the teach
    activation door maps it to its coded 422); PUT names it ``recipient_domain_not_allowed``."""

    def __init__(self, emails: list[str]) -> None:
        super().__init__(emails)
        self.args = ("địa chỉ ngoài các miền email được phép nhận thông báo của chuỗi — "
                     "quản trị viên cấu hình ở trang Cấu hình nền tảng",)


def _refuse_outside_policy(*, tenant: str, owner_emails: list[str], added: list[str]) -> None:
    from services.runtime import notify_recipient_policy as rp

    policy = rp.for_tenant(_store(), tenant, owner_emails=owner_emails)
    refused = policy.split(added)[1]
    if refused:
        rp.count_refused("store", len(refused))
        raise RecipientDomainNotAllowed(refused)


def replace_extra_recipients(cur: Any, *, row: dict, step_id: str, emails: list[str],
                             p: Principal) -> tuple[list[str], list[str]]:
    """THE writer of a notify step's ``extra`` rows (PUT and the teach activation door):
    the step's extra list becomes ``emails`` (lower-cased; the owner's own claim row is
    implicit, never an extra). Anybody but the caller's own address needs
    ``workflow.edit`` (:class:`RecipientsPermissionDenied`, nothing written); an added
    address outside the tenant's recipient policy is :class:`RecipientDomainNotAllowed`
    (nothing written; the caller's own address is theirs, never refused). Returns
    ``(added, removed)`` — audit them with :func:`audit_recipient_changes` after commit."""
    tenant, wf_id = row["tenant_id"], row["id"]
    owner, mine = owner_of(row), (p.email or "").strip().lower()
    if mine and owner and p.username == owner:
        store_owner_rows(cur, tenant, wf_id, [step_id], owner, mine)
    active = [r for r in _active_rows(cur, tenant, wf_id) if r["step_id"] == step_id]
    current = {r["email"] for r in active if r["role"] == "extra"}
    owner_rows = {r["email"] for r in active if r["role"] == "owner"}
    wanted = {e.strip().lower() for e in emails} - owner_rows
    added, removed = sorted(wanted - current), sorted(current - wanted)
    if any(e != mine for e in added + removed) and not has_lifecycle_permission(
            p, "workflow.edit"):
        raise RecipientsPermissionDenied([e for e in added + removed if e != mine])
    if any(e != mine for e in added):
        known = sorted({*owner_rows, mine} - {""})
        _refuse_outside_policy(tenant=tenant, owner_emails=known,
                               added=[e for e in added if e != mine])
    for email in removed:
        cur.execute("UPDATE notify_recipients SET status='removed', removed_by=%s, "
                    "removed_at=NOW() WHERE tenant_id=%s AND workflow_id=%s "
                    "AND step_id=%s AND role='extra' AND status='active' "
                    "AND lower(email)=%s", (p.username, tenant, wf_id, step_id, email))
    for email in added:
        cur.execute("INSERT INTO notify_recipients (tenant_id, workflow_id, step_id, "
                    "email, role, added_by) VALUES (%s,%s,%s,%s,'extra',%s) "
                    "ON CONFLICT DO NOTHING", (tenant, wf_id, step_id, email, p.username))
    return added, removed


def audit_recipient_changes(store: Any, *, p: Principal, tenant: str, wf_id: str,
                            step_id: str, added: list[str], removed: list[str]) -> None:
    for event, changed in (("notify.recipient.added", added),
                           ("notify.recipient.removed", removed)):
        for email in changed:
            store.audit(event_type=event, actor=p.username, tenant_id=tenant,
                        payload={"workflow_id": wf_id, "step_id": step_id, "email": email})


@router.put("/workflows/{wf_id}/notify-recipients")
async def put_workflow_notify_recipients(
    wf_id: str, body: NotifyRecipientsPut,
    p: Principal = Depends(require_lifecycle_permission("workflow.read")),
) -> dict[str, Any]:
    row = _visible_row(p, wf_id)
    if body.step_id not in notify_step_ids(row.get("definition_json")):
        raise HTTPException(422, [{"loc": ["body", "step_id"], "type": "value_error",
                                   "msg": f"{body.step_id!r} is not a notify step"}])
    store = _store()
    with store._conn() as c:
        cur = c.cursor()
        try:
            added, removed = replace_extra_recipients(cur, row=row, step_id=body.step_id,
                                                      emails=body.emails, p=p)
        except RecipientDomainNotAllowed as exc:
            sent = [e.strip().lower() for e in body.emails]
            raise HTTPException(422, [
                {"loc": ["body", "emails", sent.index(e) if e in sent else 0],
                 "type": "recipient_domain_not_allowed", "msg": str(exc)}
                for e in exc.emails]) from None
        except RecipientsPermissionDenied as exc:
            raise HTTPException(403, str(exc)) from None
        listing = _listing(cur, row, p)
    audit_recipient_changes(store, p=p, tenant=row["tenant_id"], wf_id=wf_id,
                            step_id=body.step_id, added=added, removed=removed)
    return listing
