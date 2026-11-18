"""Auto-approve one approval step of one workflow — "Tự duyệt bước này từ lần sau"
(spec auto-approve-and-access-confirmation R-A1..R-A7).

Harness component (rules.md G0): **Governance**. A person who may decide the approvals of
the digital worker that owns a workflow turns auto-approve on for ONE approval step
(tenant, workflow, step). From then on the run's approval is still created (content +
``planned_actions`` kept) and decided ``approved`` by ``system:auto`` ON BEHALF OF that
person (``payload.on_behalf_of``); an ``approver_pat`` write it gates runs with THAT
person's own PAT (``tools/mcp_person_pat.approver_of``) — never anyone else's.

It is one more SOURCE of the existing auto-approve branch of
``workflow.record_governed_approval_step`` (escalation still wins), not a second path.
Every run re-checks the enabler (:func:`check_enabler`); a failed check degrades to the
normal human approval and flags the rule ``needs_attention`` with a reason the Portal
shows ("cần bật lại / cần đổi PAT", R-A6).

R-A7 (owner 2026-11-03): eligibility is an ALLOWLIST — only an approval step flagged
``"auto_approve_allowed": true`` in the definition, and never one with ``editable_inputs``
(:func:`step_refusal`). The external-write guard re-checks the same flag
(``tools/mcp_egress_guard``). All SQL parameterised; tenant filtered on every statement.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Iterable

from .migrations.approval_auto_rules import TABLE

logger = logging.getLogger(__name__)

ACTIVE, NEEDS_ATTENTION, OFF = "active", "needs_attention", "off"
#: ``approvals.decided_by`` of a rule decision (shared with ``mcp_person_pat``).
AUTO_DECIDER = "system:auto"
#: Approval payload keys of a rule decision.
ON_BEHALF_KEY = "on_behalf_of"
RULE_KEY = "_auto_approved_by_rule"
#: R-A7 allowlist: the approval-step key that opts a step in (default deny).
ALLOW_FLAG = "auto_approve_allowed"
#: Approval-step key (GitLab #1831): decide this step ON BEHALF of the person who approved
#: the run's PARENT (the handoff chain, ``runs.parent_run_id``) - a second source of the same
#: branch, needing :data:`ALLOW_FLAG` too. No human approval upstream => a human decides.
PARENT_FLAG = "auto_approve_from_parent"
#: ``rule["id"]`` of a parent-approver decision (no ``approval_auto_rules`` row behind it).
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
#: The directory could not answer: this run waits for a human, the rule is NOT flagged
#: (a transient outage must not force everyone to re-enable).
DIRECTORY_UNAVAILABLE = "directory_unavailable"
_TRANSIENT = frozenset({DIRECTORY_UNAVAILABLE})


@dataclass(frozen=True)
class Enabler:
    """The enabler as ``membership`` reads a principal (sub + department codes)."""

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
    Only when there is none yet, or it already names the rule's enabler in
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


# ── store ────────────────────────────────────────────────────────────────────

_COLS = ("id, tenant_id, workflow_id, step_id, enabled_by, enabled_at, enabler_departments, "
         "status, attention_reason, disabled_by, disabled_at, updated_at")


def _rows(conn, sql: str, params: tuple) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def live_rules(conn, *, tenant_id: str, workflow_id: str) -> list[dict]:
    """Every non-``off`` rule of a workflow (one per step at most)."""
    return _rows(conn, f"SELECT {_COLS} FROM {TABLE} WHERE tenant_id = %s AND workflow_id = %s "
                 "AND status <> 'off' ORDER BY step_id", (tenant_id, workflow_id))


def live_rule(conn, *, tenant_id: str, workflow_id: str, step_id: str) -> dict | None:
    rows = _rows(conn, f"SELECT {_COLS} FROM {TABLE} WHERE tenant_id = %s AND workflow_id = %s "
                 "AND step_id = %s AND status <> 'off'", (tenant_id, workflow_id, step_id))
    return rows[0] if rows else None


def enable(conn, *, tenant_id: str, workflow_id: str, step_id: str, by: str,
           departments: Iterable[str] = ()) -> dict:
    """Turn the rule on (or back on) as ``by``. A live rule is re-stamped to ``by`` and
    ``active`` (re-enabling after "cần bật lại" is the fix the Portal asks for)."""
    import json

    deps = json.dumps(sorted({str(d) for d in departments if str(d).strip()}))
    with conn.cursor() as cur:
        cur.execute(
            f"UPDATE {TABLE} SET enabled_by = %s, enabled_at = now(), enabler_departments = "
            "%s::jsonb, status = 'active', attention_reason = NULL, updated_at = now() "
            "WHERE tenant_id = %s AND workflow_id = %s AND step_id = %s AND status <> 'off' "
            f"RETURNING {_COLS}", (by, deps, tenant_id, workflow_id, step_id))
        row = cur.fetchone()
        if row is None:
            cur.execute(
                f"INSERT INTO {TABLE} (tenant_id, workflow_id, step_id, enabled_by, "
                "enabler_departments) VALUES (%s, %s, %s, %s, %s::jsonb) "
                f"RETURNING {_COLS}", (tenant_id, workflow_id, step_id, by, deps))
            row = cur.fetchone()
    conn.commit()
    return dict(row)


def disable(conn, *, tenant_id: str, workflow_id: str, step_id: str, by: str) -> dict | None:
    """Soft-delete the live rule (``off`` + who/when). ``None`` when none was live."""
    with conn.cursor() as cur:
        cur.execute(
            f"UPDATE {TABLE} SET status = 'off', disabled_by = %s, disabled_at = now(), "
            "updated_at = now() WHERE tenant_id = %s AND workflow_id = %s AND step_id = %s "
            f"AND status <> 'off' RETURNING {_COLS}", (by, tenant_id, workflow_id, step_id))
        row = cur.fetchone()
    conn.commit()
    return dict(row) if row else None


def mark_attention(conn, *, rule_id: int, reason: str) -> None:
    with conn.cursor() as cur:
        cur.execute(f"UPDATE {TABLE} SET status = 'needs_attention', attention_reason = %s, "
                    "updated_at = now() WHERE id = %s AND status <> 'off'", (reason, rule_id))
    conn.commit()


# ── run time ─────────────────────────────────────────────────────────────────


def _approver_pat_servers(conn, *, tenant_id: str, workflow_id: str, definition: dict,
                          step_id: str) -> list[str]:
    """Servers the ``approver_pat`` usages gated by approval ``step_id`` call."""
    from .tools.mcp_credentials_resolve import definition_usages, usage_strategies
    from .tools.mcp_person_pat import APPROVER_PAT

    strategies = usage_strategies(conn, tenant_id=tenant_id, workflow_id=workflow_id)
    gated = set(gated_step_ids(definition, step_id))
    return sorted({u["server_key"] for u in definition_usages(definition)
                   if strategies.get(u["server_key"]) == APPROVER_PAT
                   and str(u.get("usage_id")).split("[", 1)[0] in gated})


def account_refusal(person: str) -> str | None:
    """The enabler's account must still be live in the user directory (Keycloak, THE
    lookup ``keycloak_client.find_enabled_user``): disabled/removed ⇒ ``account_disabled``;
    directory unreachable ⇒ ``directory_unavailable`` (fail closed for this run)."""
    from .keycloak_client import DirectoryUnavailableError, find_enabled_user

    try:
        return None if find_enabled_user(person) else ACCOUNT_DISABLED
    except DirectoryUnavailableError:
        return DIRECTORY_UNAVAILABLE


def enabler_of(principal: Any) -> Enabler:
    """``principal`` as the run-time check sees the enabler: same name, tenant and
    departments, but NEVER the admin bypass — so enabling is refused up front to anyone
    the run-time ``may_decide`` would refuse (owner decision 2026-11-03)."""
    return Enabler(username=str(getattr(principal, "username", "") or ""),
                   tenant_id=str(getattr(principal, "tenant_id", "") or ""),
                   departments=tuple(getattr(principal, "departments", ()) or ()))


def check_enabler(store: Any, conn, *, rule: dict, run: dict, definition: dict,
                  planned_actions: list | None = None) -> str | None:
    """Why the enabler can NOT stand behind this run's approval (R-A6), else ``None``:
    the step is no longer eligible, the enabler started the run, no longer passes
    ``membership.may_decide`` for the run's worker, or has no live PAT for a system an
    ``approver_pat`` write behind this approval calls — and (#2259 R-8) a per-item write of
    the card (``planned_actions``) is attributed to a person with no unattended PAT
    (:func:`item_actor_refusal`)."""
    return (_enabler_refusal(store, conn, rule=rule, run=run, definition=definition)
            or item_actor_refusal(conn, tenant_id=str(rule["tenant_id"]),
                                  planned_actions=planned_actions))


def _enabler_refusal(store: Any, conn, *, rule: dict, run: dict,
                     definition: dict) -> str | None:
    if step_refusal(definition, str(rule["step_id"])):
        return NOT_ELIGIBLE
    return _person_refusal(store, conn, person=str(rule["enabled_by"]),
                           departments=tuple(rule.get("enabler_departments") or []),
                           tenant_id=str(rule["tenant_id"]),
                           workflow_id=str(rule["workflow_id"]),
                           step_id=str(rule["step_id"]), run=run, definition=definition)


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


def _person_refusal(store: Any, conn, *, person: str, departments: tuple, tenant_id: str,
                    workflow_id: str, step_id: str, run: dict,
                    definition: dict) -> str | None:
    """Why ``person`` can NOT stand behind ``step_id`` of ``run`` (R-A6), else ``None``:
    started the run, account disabled, not allowed to decide it, or no live PAT."""
    from .tools.mcp_person_pat import person_credential, system_of
    from .workers.membership import may_decide

    if person == str(run.get("initiator") or "").strip():
        return INITIATOR
    disabled = account_refusal(person)
    if disabled:
        return disabled
    who = Enabler(username=person, tenant_id=tenant_id, departments=tuple(departments))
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
    """``(rule, refusal)``: the decision ON BEHALF of the parent run's human approver for a
    step flagged :data:`PARENT_FLAG` (+ eligible, :func:`step_refusal`); ``(None, None)`` when
    the step is not flagged or there is no such approver; ``(None, reason)`` when that person
    may not stand behind this run (:func:`_person_refusal`) - a human then decides."""
    step = next((s for s in approval_steps(definition) if str(s.get("id")) == step_id), None)
    if not step or step.get(PARENT_FLAG) is not True or step_refusal(definition, step_id):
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


def _stored_card_rows(store: Any, run_id: str, step_id: str) -> list:
    """The card rows of the step's approval already stored (an activity retry), else ``[]``."""
    from .tools.approval_preview import PLANNED_KEY

    rows = _payload_of(store.find_open_approval(run_id, step_id, include_terminal=True)
                       ).get(PLANNED_KEY)
    return rows if isinstance(rows, list) else []


def rule_for_run(store: Any, run_id: str, step_id: str, *,
                 planned_actions: list | None = None) -> dict | None:
    """The decision that auto-approves ``step_id`` of ``run_id`` now, else ``None``: the
    parent run's human approver (:data:`PARENT_FLAG`, #1831) first, else the step's ACTIVE
    rule. A live rule whose enabler fails :func:`check_enabler` is flagged
    ``needs_attention`` (+ audit) and ``None`` is returned: the approval waits for a human.

    ``planned_actions`` — the card rows the approval carries (``approval_preview``); ``None``
    ⇒ those of the step's approval already stored. Either source must pass
    :func:`item_actor_refusal` (#2259 R-8): a per-item write whose person has no unattended
    PAT, or whom the directory cannot name now, leaves the card to a human (the yellow frame);
    that is about this run's item, not the enabler, so the rule is NOT flagged."""
    from .tools.mcp_external_call import run_definition

    run = store.get_run(run_id) or {}
    tenant_id, workflow_id = str(run.get("tenant_id") or ""), str(run.get("workflow_id") or "")
    if not tenant_id or not workflow_id:
        return None
    if planned_actions is None:
        planned_actions = _stored_card_rows(store, run_id, step_id)
    rule, reason, item_reason = None, None, None
    with store._conn() as conn:  # noqa: SLF001 - runtime store boundary
        definition, _ = run_definition(conn, run_id)
        inherited, refusal = _parent_rule(store, conn, run={**run, "run_id": run_id},
                                          definition=definition or {}, step_id=step_id)
        if inherited is not None:
            refusal = item_actor_refusal(conn, tenant_id=tenant_id,
                                         planned_actions=planned_actions)
            inherited = None if refusal else inherited
        if inherited is None:
            live = live_rule(conn, tenant_id=tenant_id, workflow_id=workflow_id,
                             step_id=step_id)
            if live is not None and live.get("status") == ACTIVE:
                rule = live
                reason = _enabler_refusal(store, conn, rule=rule,
                                          run={**run, "run_id": run_id},
                                          definition=definition)
                if reason and reason not in _TRANSIENT:
                    mark_attention(conn, rule_id=int(rule["id"]), reason=reason)
                elif reason is None:
                    item_reason = item_actor_refusal(conn, tenant_id=tenant_id,
                                                     planned_actions=planned_actions)
    if inherited is not None:
        return inherited
    if refusal:
        store.audit(run_id=run_id, event_type="approval.parent_approver.refused",
                    payload={"step_id": step_id, "reason": refusal,
                             "parent_run_id": run.get("parent_run_id")})
    if rule is None:
        return None
    if item_reason:
        logger.warning("auto-approve: rule %s skipped for run %s (per-item actor: %s)",
                       rule["id"], run_id, item_reason)
        store.audit(run_id=run_id, event_type="approval.auto_rule.skipped",
                    payload={"rule_id": rule["id"], "step_id": step_id,
                             "reason": item_reason, "enabled_by": rule["enabled_by"]})
        return None
    if reason in _TRANSIENT:
        logger.warning("auto-approve: rule %s skipped for run %s (%s)", rule["id"], run_id,
                       reason)
        return None
    if reason:
        store.audit(run_id=run_id, event_type="approval.auto_rule.needs_attention",
                    payload={"rule_id": rule["id"], "step_id": step_id, "reason": reason,
                             "enabled_by": rule["enabled_by"]})
        return None
    return rule


__all__ = [
    "ACCOUNT_DISABLED", "ACTIVE", "ALLOW_FLAG", "DIRECTORY_UNAVAILABLE", "account_refusal", "AUTO_DECIDER", "EDITABLE_INPUTS", "INITIATOR",
    "NEEDS_ATTENTION", "NOT_ALLOWED", "NO_PERMISSION", "NOT_APPROVAL", "NOT_ELIGIBLE",
    "OFF", "ON_BEHALF_KEY", "PARENT_FLAG", "PARENT_RULE_PREFIX", "PAT_MISSING", "RULE_KEY",
    "Enabler", "approval_steps",
    "check_enabler", "disable", "enable", "enabler_of", "gated_step_ids",
    "item_actor_refusal", "live_rule",
    "live_rules", "mark_attention", "parent_approver", "reusable_for_rule", "rule_for_run",
    "step_refusal",
]
