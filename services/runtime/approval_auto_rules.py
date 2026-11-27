"""Shared pieces of auto-approving one approval step (spec auto-approve-and-access-
confirmation R-A5..R-A7, kept by approval-policy-admin).

Harness component (rules.md G0): **Governance**. Since #2285 the policy that decides
WHETHER a step is auto-approved lives in ``approval_step_policy`` (platform admin, per
tenant × flow × step). This module keeps what that policy, the external-write guard
(``tools/mcp_egress_guard``) and the BYOT reader (``tools/mcp_person_pat.approver_of``)
share: the decision markers (``system:auto`` + ``payload.on_behalf_of``), the R-A7
eligibility allowlist (:func:`step_refusal`), the person checks (:func:`_person_refusal`,
:func:`item_actor_refusal`) and the parent-run human approver (:func:`_parent_rule`).

The table ``approval_auto_rules`` is history only (every row ``off``, migration
``approval_step_policies``); no code writes it. All SQL parameterised.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)

ACTIVE, NEEDS_ATTENTION, OFF = "active", "needs_attention", "off"
#: ``approvals.decided_by`` of a rule decision (shared with ``mcp_person_pat``).
AUTO_DECIDER = "system:auto"
#: Approval payload keys of a rule decision.
ON_BEHALF_KEY = "on_behalf_of"
RULE_KEY = "_auto_approved_by_rule"
#: R-A7 allowlist: the approval-step key that opts a step in (default deny).
ALLOW_FLAG = "auto_approve_allowed"
#: ``rule["id"]`` of a parent-approver decision (no policy row behind it).
PARENT_RULE_PREFIX = "parent:"

#: ``needs_attention`` / refusal reasons (machine codes; the Portal words them).
PAT_MISSING = "pat_missing"
NO_PERMISSION = "no_permission"
INITIATOR = "initiator"
NOT_ELIGIBLE = "not_eligible"
EDITABLE_INPUTS = "editable_inputs"
NOT_ALLOWED = "not_allowed"
NOT_APPROVAL = "not_an_approval_step"
ACCOUNT_DISABLED = "account_disabled"
#: The directory could not answer: this run waits for a human, the policy is NOT flagged
#: (a transient outage must not force the admin to save again).
DIRECTORY_UNAVAILABLE = "directory_unavailable"
_TRANSIENT = frozenset({DIRECTORY_UNAVAILABLE})


@dataclass(frozen=True)
class _Person:
    """A person as ``membership.may_decide`` reads a principal (sub + department codes),
    NEVER with the admin bypass (owner decision 2026-11-03)."""

    username: str
    tenant_id: str
    departments: tuple[str, ...] = ()
    roles: tuple[str, ...] = ()
    is_admin: bool = False


# ── eligibility (pure + level resolution) ───────────────────────────────────


def approval_steps(definition: dict) -> list[dict]:
    return [s for s in (definition.get("steps") or [])
            if isinstance(s, dict) and str(s.get("type")) == "approval"]


def gated_step_ids(definition: dict, approval_id: str) -> list[str]:
    """Steps that have ``approval_id`` as an ancestor (what approving lets run)."""
    from .tools.mcp_gate import _gating_approvals

    steps = list(definition.get("steps") or [])
    return [str(s.get("id")) for s in steps if isinstance(s, dict) and approval_id in
            {str(a.get("id")) for a in _gating_approvals(steps, str(s.get("id")))}]


def step_refusal(definition: dict, step_id: str) -> str | None:
    """Why ``step_id`` may NOT be auto-approved (R-A7, owner 2026-11-03), else ``None``.

    ALLOWLIST, default deny: only an approval step whose definition carries
    ``"auto_approve_allowed": true`` (:data:`ALLOW_FLAG`, data — no per-workflow code) is
    eligible, and never one whose approver may change inputs (``editable_inputs``)."""
    step = next((s for s in approval_steps(definition) if str(s.get("id")) == step_id), None)
    if step is None:
        return NOT_APPROVAL
    if step.get("editable_inputs"):
        return EDITABLE_INPUTS
    if step.get(ALLOW_FLAG) is not True:
        return NOT_ALLOWED
    return None


def reusable_for_rule(existing: dict | None, rule: dict) -> bool:
    """Retry edge: may the approval a retry finds be decided ``system:auto`` under ``rule``?
    Only when there is none yet, or it already names the rule's person in
    ``payload.on_behalf_of`` — a ``system:auto`` decision never lacks ``on_behalf_of``."""
    if not existing:
        return True
    payload = _payload_of(existing)
    return bool(payload.get(ON_BEHALF_KEY)) and \
        str(payload.get(ON_BEHALF_KEY)) == str(rule.get("enabled_by"))


def _payload_of(approval: dict | None) -> dict:
    """An approvals row's payload as a dict (``{}`` when absent or unreadable)."""
    payload = (approval or {}).get("payload_json") or (approval or {}).get("payload") or {}
    if isinstance(payload, str):
        import json

        try:
            payload = json.loads(payload)
        except ValueError:
            return {}
    return payload if isinstance(payload, dict) else {}


# ── reads ────────────────────────────────────────────────────────────────────


def _rows(conn, sql: str, params: tuple) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


# ── person checks ────────────────────────────────────────────────────────────


def gated_strategy_servers(conn, *, tenant_id: str, workflow_id: str, definition: dict,
                           step_id: str, strategy: str) -> list[str]:
    """Servers the usages gated by approval ``step_id`` call with token ``strategy``."""
    from .tools.mcp_credentials_resolve import definition_usages, usage_strategies

    strategies = usage_strategies(conn, tenant_id=tenant_id, workflow_id=workflow_id)
    gated = set(gated_step_ids(definition, step_id))
    return sorted({u["server_key"] for u in definition_usages(definition)
                   if strategies.get(u["server_key"]) == strategy
                   and str(u.get("usage_id")).split("[", 1)[0] in gated})


def _approver_pat_servers(conn, *, tenant_id: str, workflow_id: str, definition: dict,
                          step_id: str) -> list[str]:
    """Servers the ``approver_pat`` usages gated by approval ``step_id`` call."""
    from .tools.mcp_person_pat import APPROVER_PAT

    return gated_strategy_servers(conn, tenant_id=tenant_id, workflow_id=workflow_id,
                                  definition=definition, step_id=step_id, strategy=APPROVER_PAT)


def account_refusal(person: str) -> str | None:
    """The person's account must still be live in the user directory (Keycloak, THE
    lookup ``keycloak_client.find_enabled_user``): disabled/removed ⇒ ``account_disabled``;
    directory unreachable ⇒ ``directory_unavailable`` (fail closed for this run)."""
    from .keycloak_client import DirectoryUnavailableError, find_enabled_user

    try:
        return None if find_enabled_user(person) else ACCOUNT_DISABLED
    except DirectoryUnavailableError:
        return DIRECTORY_UNAVAILABLE


def _item_actor_pairs(planned_actions: list | None) -> list[tuple[str, str]]:
    """``(actor_ref, server)`` of every PAT-attributed per-item row of the card
    (``approval_preview.describe_action`` stamps ``actor_ref`` on an ``item_actor_pat`` row
    only), distinct, in card order. A row naming nobody is the write's own fail-closed
    business (the API gate skips it too)."""
    from .tools.approval_preview import ACTOR_REF_KEY

    out: list[tuple[str, str]] = []
    for row in planned_actions or ():
        if not isinstance(row, dict):
            continue
        pair = (str(row.get(ACTOR_REF_KEY) or "").strip(), str(row.get("server") or "").strip())
        if all(pair) and pair not in out:
            out.append(pair)
    return out


def item_actor_refusal(conn, *, tenant_id: str, planned_actions: list | None) -> str | None:
    """Why the card may NOT be decided unattended because of WHO its per-item writes act as
    (#2259 R-8, spec ams-w1-02-single-card D-4), else ``None``: a person named by an
    ``item_actor_pat`` row has no PAT usable unattended ⇒ :data:`PAT_MISSING`; the directory
    cannot say who the reference is ⇒ :data:`DIRECTORY_UNAVAILABLE`. The reading is
    ``mcp_person_pat.actor_can_comment`` — the same one the API decide gate and the call use,
    so the card a human then sees shows the same yellow frame. No PAT is ever borrowed."""
    from .keycloak_client import DirectoryUnavailableError
    from .tools.mcp_person_pat import actor_can_comment

    for ref, server in _item_actor_pairs(planned_actions):
        try:
            if not actor_can_comment(conn, tenant_id=tenant_id, person=ref, server_key=server):
                return PAT_MISSING
        except DirectoryUnavailableError:
            return DIRECTORY_UNAVAILABLE
    return None


def _initiator_may_decide(conn, *, tenant_id: str, workflow_id: str, step_id: str,
                          definition: dict) -> bool:
    """#2364: the step's policy lets the run's initiator decide it (one reading,
    ``approval_step_policy.initiator_may_decide``) — then being the initiator is no refusal."""
    from .approval_step_policy import initiator_may_decide

    return initiator_may_decide(conn, tenant_id=tenant_id, workflow_id=workflow_id,
                                definition=definition, step_id=step_id)


def _person_refusal(store: Any, conn, *, person: str, departments: tuple, tenant_id: str,
                    workflow_id: str, step_id: str, run: dict,
                    definition: dict) -> str | None:
    """Why ``person`` can NOT stand behind ``step_id`` of ``run`` (R-A6), else ``None``:
    started the run, account disabled, not allowed to decide it, or no live PAT."""
    from .tools.mcp_person_pat import person_credential, system_of
    from .workers.membership import may_decide

    if person == str(run.get("initiator") or "").strip() and not _initiator_may_decide(
            conn, tenant_id=tenant_id, workflow_id=workflow_id, step_id=step_id,
            definition=definition):
        return INITIATOR
    disabled = account_refusal(person)
    if disabled:
        return disabled
    who = _Person(username=person, tenant_id=tenant_id, departments=tuple(departments))
    if not may_decide(store, who, run_id=str(run.get("run_id") or ""),
                      worker_id=str(run.get("worker_id") or "") or None).allowed:
        return NO_PERMISSION
    for server in _approver_pat_servers(conn, tenant_id=tenant_id, workflow_id=workflow_id,
                                        definition=definition, step_id=step_id):
        system = system_of(conn, tenant_id=tenant_id, server_key=server)
        if person_credential(conn, tenant_id=tenant_id, person=person, server_key=server,
                             system=system) is None:
            return PAT_MISSING
    return None


# ── parent-run human approver (#1831) ───────────────────────────────────────


def parent_approver(conn, *, parent_run_id: str) -> dict | None:
    """``{approval_id, decided_by}`` of the newest approval of ``parent_run_id`` that a
    PERSON approved (never a ``system:*`` decision - policy, skip or another auto), else
    ``None``."""
    rows = _rows(conn, "SELECT approval_id, decided_by FROM approvals WHERE run_id = %s "
                       "AND status = 'approved' ORDER BY decided_at DESC NULLS LAST",
                 (parent_run_id,))
    for row in rows:
        decider = str(row.get("decided_by") or "").strip()
        if decider and decider != "system" and not decider.startswith("system:"):
            return {"approval_id": str(row["approval_id"]), "decided_by": decider}
    return None


def _parent_rule(store: Any, conn, *, run: dict, definition: dict,
                 step_id: str) -> tuple[dict | None, str | None]:
    """``(rule, refusal)``: the decision ON BEHALF of the parent run's human approver for an
    eligible step (:func:`step_refusal`) — the caller's policy mode (``inherit_parent``)
    decides whether to ask; ``(None, None)`` when the step is not eligible or there is no
    such approver; ``(None, reason)`` when that person may not stand behind this run
    (:func:`_person_refusal`) - a human then decides."""
    if step_refusal(definition, step_id):
        return None, None
    parent_id = str(run.get("parent_run_id") or "").strip()
    parent = store.get_run(parent_id) if parent_id else None
    if not parent or str(parent.get("tenant_id") or "") != str(run.get("tenant_id") or ""):
        return None, None  # no parent, or another tenant's run: never borrow across tenants
    found = parent_approver(conn, parent_run_id=parent_id)
    if found is None:
        return None, None
    from .activities.handoff import acting_subject

    tenant_id, workflow_id = str(run.get("tenant_id") or ""), str(run.get("workflow_id") or "")
    # A handed-off run's initiator is the platform (``handoff``); separation of duties is
    # checked against the PERSON the chain acts for (the requester), never the platform.
    actor = acting_subject(run) or str(run.get("initiator") or "")
    reason = _person_refusal(store, conn, person=found["decided_by"], departments=(),
                             tenant_id=tenant_id, workflow_id=workflow_id, step_id=step_id,
                             run={**run, "initiator": actor}, definition=definition)
    if reason:
        return None, reason
    return {"id": PARENT_RULE_PREFIX + found["approval_id"], "enabled_by": found["decided_by"],
            "tenant_id": tenant_id, "workflow_id": workflow_id, "step_id": step_id,
            "status": ACTIVE, "parent_run_id": parent_id}, None


__all__ = [
    "ACCOUNT_DISABLED", "ACTIVE", "ALLOW_FLAG", "AUTO_DECIDER", "DIRECTORY_UNAVAILABLE",
    "EDITABLE_INPUTS", "INITIATOR", "NEEDS_ATTENTION", "NOT_ALLOWED", "NOT_APPROVAL",
    "NOT_ELIGIBLE", "NO_PERMISSION", "OFF", "ON_BEHALF_KEY", "PARENT_RULE_PREFIX",
    "PAT_MISSING", "RULE_KEY", "account_refusal", "approval_steps", "gated_step_ids",
    "item_actor_refusal", "parent_approver", "reusable_for_rule", "step_refusal",
]
