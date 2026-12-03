"""The platform-admin auto-approval policy of one approval step (spec approval-policy-admin
R-2..R-7, R-11, R-13).

Harness component (rules.md G0): **Governance**. A rule is one row of
``approval_step_policies`` per (tenant, ``flow_key``, approval step), set by a holder of
``auto_approval.admin`` for the tenants they ticked. Three modes:

* ``require`` (also: no row) — a human decides.
* ``auto`` — decided ``system:auto`` ON BEHALF of the admin who set it (``set_by``).
* ``inherit_parent`` — on behalf of the PERSON who approved the parent run
  (``runs.parent_run_id``, same tenant); no human upstream ⇒ ``fallback``
  (``require`` | ``auto``). A human upstream who may not stand behind the run ⇒ a human
  decides (AD-7, no fallback).

:func:`rule_for_run` is the one source of the auto-approve branch of
``workflow.record_governed_approval_step`` besides the threshold policy (escalation still
wins there). The step must still be eligible (``approval_auto_rules.step_refusal``) and
unchanged since the admin saved (:func:`step_fingerprint`), else ``needs_review`` and a
human decides. Only a step gating an ``approver_pat`` write checks the admin at run time
(R-7); every mode checks the per-item PAT persons (``item_actor_refusal``). All SQL
parameterised; tenant filtered on every statement.
"""
from __future__ import annotations

import hashlib
import json
import logging
from typing import Any, Iterable

from . import approval_auto_rules as shared
from .migrations.approval_step_policies import TABLE

logger = logging.getLogger(__name__)

REQUIRE, AUTO, INHERIT_PARENT = "require", "auto", "inherit_parent"
MODES = (REQUIRE, AUTO, INHERIT_PARENT)
FALLBACKS = (REQUIRE, AUTO)
#: ``AUTO_MODE_KEY`` value of an ``inherit_parent`` rule that fell back to ``auto``.
FALLBACK_AUTO = "fallback_auto"
ACTIVE, NEEDS_ATTENTION, NEEDS_REVIEW, SUPERSEDED = (
    "active", "needs_attention", "needs_review", "superseded")
#: Approval payload key naming the source of a ``system:auto`` decision (the log reads it).
AUTO_MODE_KEY = "_auto_approve_mode"
POLICY_PREFIX = "policy:"
#: R-7 refusal: the step uses the admin's own PAT and the admin did not confirm it.
CONFIRM_OWN_PAT_REQUIRED = "confirm_own_pat_required"
BAD_FALLBACK = "bad_fallback"

_COLS = ("id, tenant_id, flow_key, step_id, mode, fallback, step_fingerprint, uses_own_pat, "
         "set_by, set_at, setter_departments, status, status_reason, status_at, superseded_at, "
         "initiator_may_decide")


class PolicyError(ValueError):
    """A policy write the rules refuse; ``reason`` is the machine code the API returns."""

    def __init__(self, reason: str, message: str = "") -> None:
        super().__init__(message or reason)
        self.reason = reason


# ── pure ─────────────────────────────────────────────────────────────────────


def flow_key_of(workflow_id: str, definition: dict | None) -> str:
    """The flow a workflow instance belongs to: the pack workflow id
    (``definition._pack_ref.workflow_id``, one per tenant instance) else its own id."""
    ref = (definition or {}).get("_pack_ref")
    canonical = ref.get("workflow_id") if isinstance(ref, dict) else None
    return str(canonical).strip() if canonical and str(canonical).strip() else str(workflow_id)


def gated_writes(definition: dict, step_id: str) -> list[dict]:
    """The MCP usages approval ``step_id`` gates (``[{usage_id, server_key, skill_id}]``),
    sorted — what approving the step lets run."""
    from .tools.mcp_credentials_resolve import definition_usages

    gated = set(shared.gated_step_ids(definition, step_id))
    rows = {(str(u.get("usage_id")), str(u.get("server_key")), str(u.get("skill_id") or ""))
            for u in definition_usages(definition)
            if str(u.get("usage_id")).split("[", 1)[0] in gated}
    return [{"usage_id": u, "server_key": s, "skill_id": k or None} for u, s, k in sorted(rows)]


def step_fingerprint(definition: dict | None, step_id: str) -> str | None:
    """sha256 of the approval step dict + the writes it gates (canonical JSON); ``None``
    when the step is gone. Same step after a version bump ⇒ same fingerprint (AD-2)."""
    definition = definition or {}
    step = next((s for s in shared.approval_steps(definition)
                 if str(s.get("id")) == step_id), None)
    if step is None:
        return None
    body = {"step": step, "writes": [[w["usage_id"], w["server_key"], w["skill_id"]]
                                     for w in gated_writes(definition, step_id)]}
    text = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"),
                      default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def check_mode(mode: str, fallback: str | None) -> None:
    """R-3: ``fallback`` is required with ``inherit_parent`` and forbidden otherwise."""
    if mode not in MODES:
        raise PolicyError("bad_mode", f"unknown mode {mode!r}")
    if (mode == INHERIT_PARENT) != (fallback is not None) or (
            fallback is not None and fallback not in FALLBACKS):
        raise PolicyError(BAD_FALLBACK, f"mode {mode!r} with fallback {fallback!r}")


def uses_admin_pat(mode: str, fallback: str | None) -> bool:
    """Whether the mode can decide on behalf of the ADMIN (``auto``, or ``inherit_parent``
    falling back to ``auto``) — the only modes an ``approver_pat`` write runs with the
    admin's PAT."""
    return mode == AUTO or (mode == INHERIT_PARENT and fallback == AUTO)


# ── store ────────────────────────────────────────────────────────────────────


def _rows(conn, sql: str, params: tuple) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def current_policy(conn, *, tenant_id: str, flow_key: str, step_id: str) -> dict | None:
    """The live (non-``superseded``) policy of the step in the tenant, else ``None``."""
    rows = _rows(conn, f"SELECT {_COLS} FROM {TABLE} WHERE tenant_id = %s AND flow_key = %s "
                 "AND step_id = %s AND status <> 'superseded'", (tenant_id, flow_key, step_id))
    return rows[0] if rows else None


def live_policies(conn, *, tenant_ids: Iterable[str]) -> list[dict]:
    """Every live policy of the given tenants (the catalog joins them to its steps)."""
    tenants = sorted({str(t) for t in tenant_ids if str(t).strip()})
    if not tenants:
        return []
    return _rows(conn, f"SELECT {_COLS} FROM {TABLE} WHERE tenant_id = ANY(%s) "
                 "AND status <> 'superseded'", (tenants,))


def set_policies(conn, *, tenants: Iterable[str], flow_key: str, step_id: str, mode: str,
                 fallback: str | None, fingerprints: dict[str, str], uses_own_pat: bool,
                 by: str, departments: Iterable[str] = (),
                 initiator_may_decide: bool | None = None) -> list[dict]:
    """R-8: set the same mode for every tenant in ONE transaction — supersede the live row,
    insert the new one. Any failure rolls back every tenant and re-raises. Returns the new
    rows, each with ``previous_mode`` (``None`` when there was no live row) and
    ``previous_initiator_may_decide``. ``initiator_may_decide=None`` keeps the live row's value
    (a mode change never silently turns the separation-of-duties exception on or off)."""
    check_mode(mode, fallback)
    tenant_list = list(dict.fromkeys(str(t) for t in tenants if str(t).strip()))
    if not tenant_list:
        raise PolicyError("no_tenants", "at least one tenant")
    missing = [t for t in tenant_list if not fingerprints.get(t)]
    if missing:
        raise PolicyError("not_installed", f"no step fingerprint for {missing}")
    deps = json.dumps(sorted({str(d) for d in departments if str(d).strip()}))
    out: list[dict] = []
    try:
        with conn.cursor() as cur:
            for tenant in tenant_list:
                cur.execute(
                    f"UPDATE {TABLE} SET status = 'superseded', superseded_at = now() "
                    "WHERE tenant_id = %s AND flow_key = %s AND step_id = %s "
                    "AND status <> 'superseded' RETURNING mode, initiator_may_decide",
                    (tenant, flow_key, step_id))
                prev = cur.fetchone()
                prev_flag = bool(dict(prev)["initiator_may_decide"]) if prev else False
                flag = prev_flag if initiator_may_decide is None else bool(initiator_may_decide)
                cur.execute(
                    f"INSERT INTO {TABLE} (tenant_id, flow_key, step_id, mode, fallback, "
                    "step_fingerprint, uses_own_pat, set_by, setter_departments, "
                    "initiator_may_decide) VALUES "
                    f"(%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s) RETURNING {_COLS}",
                    (tenant, flow_key, step_id, mode, fallback, fingerprints[tenant],
                     bool(uses_own_pat), by, deps, flag))
                row = dict(cur.fetchone())
                row["previous_mode"] = dict(prev)["mode"] if prev else None
                row["previous_initiator_may_decide"] = prev_flag
                out.append(row)
    except Exception:
        conn.rollback()
        raise
    conn.commit()
    return out


# ── separation-of-duties exception (#2364, ADR-0109) ─────────────────────────


#: Audit events: the admin's setting (``admin.*``) and an initiator deciding their own request.
EVENT_SELF_DECISION_SET = "admin.approval_self_decision.set"
EVENT_SELF_DECIDED = "approval.self_decided"


def initiator_may_decide(conn, *, tenant_id: str, workflow_id: str, definition: dict | None,
                         step_id: str) -> bool:
    """THE one reading of the exception: may the run's initiator decide approvals of
    ``step_id``? True only for a live ``active`` policy with the flag on whose step is
    unchanged since the admin saved it (fingerprint) — any doubt ⇒ False (separation of
    duties as ever). The role of the step is NOT checked here: ``decide`` still requires it."""
    if not (tenant_id and workflow_id and step_id):
        return False
    row = current_policy(conn, tenant_id=tenant_id,
                         flow_key=flow_key_of(workflow_id, definition), step_id=step_id)
    return bool(row and row.get("initiator_may_decide") is True and row["status"] == ACTIVE
                and step_fingerprint(definition, step_id) == row["step_fingerprint"])


def approval_self_decision(store: Any, appr: dict | None) -> bool:
    """:func:`initiator_may_decide` for an ``approvals`` row (its run's tenant / definition)."""
    from .tools.mcp_external_call import run_definition

    run_id = str((appr or {}).get("run_id") or "")
    run = store.get_run(run_id) if run_id else None
    if not run:
        return False
    try:
        with store._conn() as conn:  # noqa: SLF001 - runtime store boundary
            definition, _ = run_definition(conn, run_id)
            return initiator_may_decide(
                conn, tenant_id=str(run.get("tenant_id") or ""),
                workflow_id=str(run.get("workflow_id") or ""), definition=definition,
                step_id=str((appr or {}).get("step_id") or ""))
    except Exception:  # noqa: BLE001 - fail closed: separation of duties stays (logged)
        logger.warning("self-decision policy unreadable (run=%s): SoD kept", run_id,
                       exc_info=True)
        return False


def audit_self_decided(store: Any, appr: dict, username: str, status: str) -> None:
    """The initiator decided their own request (they are the run's initiator, so only the
    step's policy could have let them in): one ``approval.self_decided`` line."""
    initiator = str((store.get_run(str(appr.get("run_id") or "")) or {}).get("initiator") or "")
    if initiator.strip() and initiator.strip() == username.strip():
        store.audit(run_id=appr.get("run_id"), event_type=EVENT_SELF_DECIDED, actor=username,
                    payload={"approval_id": appr.get("approval_id"),
                             "step_id": appr.get("step_id"), "status": status})


def mark_status(conn, *, tenant_id: str, policy_id: int, status: str, reason: str) -> None:
    """Flag the live ``active`` policy (``needs_review`` | ``needs_attention``) + reason."""
    if status not in (NEEDS_REVIEW, NEEDS_ATTENTION):
        raise ValueError(f"not a flag status: {status!r}")
    with conn.cursor() as cur:
        cur.execute(f"UPDATE {TABLE} SET status = %s, status_reason = %s, status_at = now() "
                    "WHERE id = %s AND tenant_id = %s AND status = 'active'",
                    (status, reason, policy_id, tenant_id))
    conn.commit()


# ── admin check (R-7) ────────────────────────────────────────────────────────


def admin_refusal(store: Any, conn, *, principal: Any, tenant_id: str, workflow_id: str,
                  definition: dict, step_id: str) -> str | None:
    """Why the admin can NOT stand behind ``step_id`` in ``tenant_id`` when it gates an
    ``approver_pat`` write (account, ``may_decide`` without the admin bypass, live PAT),
    else ``None``. Any other write kind: never checked (owner decision 1, AD-6)."""
    if not shared._approver_pat_servers(conn, tenant_id=tenant_id, workflow_id=workflow_id,
                                        definition=definition, step_id=step_id):
        return None
    rows = _rows(conn, "SELECT worker_id FROM workflows WHERE id = %s AND tenant_id = %s",
                 (workflow_id, tenant_id))
    worker_id = str((rows[0] if rows else {}).get("worker_id") or "")
    return shared._person_refusal(
        store, conn, person=str(getattr(principal, "username", "") or ""),
        departments=tuple(getattr(principal, "departments", ()) or ()), tenant_id=tenant_id,
        workflow_id=workflow_id, step_id=step_id, run={"worker_id": worker_id},
        definition=definition)


# ── run time ─────────────────────────────────────────────────────────────────


def _count(mode: str, outcome: str) -> None:
    from .metrics.ops_metrics import APPROVAL_STEP_POLICY_TOTAL

    APPROVAL_STEP_POLICY_TOTAL.labels(mode=mode, outcome=outcome).inc()


def _stored_card_rows(store: Any, run_id: str, step_id: str) -> list:
    """The card rows of the step's approval already stored (an activity retry), else ``[]``."""
    from .tools.approval_preview import PLANNED_KEY

    rows = shared._payload_of(store.find_open_approval(run_id, step_id, include_terminal=True)
                              ).get(PLANNED_KEY)
    return rows if isinstance(rows, list) else []


def _runs_current_version(conn, *, tenant_id: str, workflow_id: str, step_id: str,
                          run_fingerprint: str | None) -> bool:
    """Whether the run executes the CURRENT definition of ``step_id`` (only then may a
    step mismatch flag the policy — an old run never flags the new version's policy).

    Compared by CONTENT (the step fingerprint), not by version id: every run is pinned
    to a ``workflow_versions`` row (``store.create_run`` → ``pin_for_run``, a snapshot
    for an unpublished workflow), while ``workflows.current_version_id`` may be NULL
    — an id comparison then says "old run" for every run and the policy is never
    flagged. Current definition = the ``current_version_id`` row, else the live
    ``workflows.definition_json`` (the same one a snapshot pin copies)."""
    rows = _rows(conn, "SELECT COALESCE(wv.definition_json, w.definition_json) AS definition "
                       "FROM workflows w LEFT JOIN workflow_versions wv "
                       "ON wv.id = w.current_version_id "
                       "WHERE w.id = %s AND w.tenant_id = %s", (workflow_id, tenant_id))
    if not rows:
        return False
    current = rows[0].get("definition")
    current = json.loads(current) if isinstance(current, str) else current
    return step_fingerprint(current if isinstance(current, dict) else {},
                            step_id) == run_fingerprint


def _decide(store: Any, conn, *, run: dict, definition: dict, policy: dict, step_id: str,
            planned_actions: list) -> tuple[dict | None, str, list[tuple[str, dict]]]:
    """``(rule, outcome, audits)`` for an active ``auto`` / ``inherit_parent`` policy."""
    tenant_id, workflow_id = str(run["tenant_id"]), str(run["workflow_id"])
    pid, mode = int(policy["id"]), str(policy["mode"])
    base = {"policy_id": pid, "step_id": step_id, "mode": mode, "flow_key": policy["flow_key"]}
    run_fp = step_fingerprint(definition, step_id)
    if shared.step_refusal(definition, step_id) or run_fp != policy["step_fingerprint"]:
        reason = shared.step_refusal(definition, step_id) or "step_changed"
        if _runs_current_version(conn, tenant_id=tenant_id, workflow_id=workflow_id,
                                 step_id=step_id, run_fingerprint=run_fp):
            mark_status(conn, tenant_id=tenant_id, policy_id=pid, status=NEEDS_REVIEW,
                        reason=reason)
        return None, "needs_review", [("approval.step_policy.needs_review",
                                       {**base, "reason": reason})]
    from .tools.mcp_approver_sso import APPROVER_SSO

    # ADR-0111: an ``approver_sso`` write runs ONLY as the human who decided THIS card (an
    # automatic decision has no sign-in to act with) ⇒ never decided unattended; a person
    # decides, instead of a card consumed by a write that is then refused.
    if shared.gated_strategy_servers(conn, tenant_id=tenant_id, workflow_id=workflow_id,
                                     definition=definition, step_id=step_id,
                                     strategy=APPROVER_SSO):
        return None, "human_required", [("approval.step_policy.skipped",
                                         {**base, "reason": APPROVER_SSO})]
    source = AUTO
    if mode == INHERIT_PARENT:
        inherited, refusal = shared._parent_rule(store, conn, run=run, definition=definition,
                                                 step_id=step_id)
        if inherited is not None:
            item = shared.item_actor_refusal(conn, tenant_id=tenant_id,
                                             planned_actions=planned_actions)
            if item:
                return None, "item_actor_wait", [("approval.step_policy.skipped",
                                                  {**base, "reason": item})]
            return {**inherited, "mode": INHERIT_PARENT}, "inherited", []
        if refusal:  # AD-7: a human upstream who may not stand behind it ⇒ a human decides
            return None, "parent_refused", [("approval.parent_approver.refused",
                                             {"step_id": step_id, "reason": refusal,
                                              "parent_run_id": run.get("parent_run_id")})]
        if policy.get("fallback") != AUTO:
            return None, "fallback_require", []
        source = FALLBACK_AUTO
    setter = str(policy["set_by"])
    if shared._approver_pat_servers(conn, tenant_id=tenant_id, workflow_id=workflow_id,
                                    definition=definition, step_id=step_id):
        reason = shared._person_refusal(
            store, conn, person=setter, departments=tuple(policy.get("setter_departments")
                                                         or ()),
            tenant_id=tenant_id, workflow_id=workflow_id, step_id=step_id, run=run,
            definition=definition)
        if reason in shared._TRANSIENT:
            return None, "needs_attention", [("approval.step_policy.skipped",
                                              {**base, "reason": reason})]
        if reason:
            mark_status(conn, tenant_id=tenant_id, policy_id=pid, status=NEEDS_ATTENTION,
                        reason=reason)
            return None, "needs_attention", [("approval.step_policy.needs_attention",
                                              {**base, "reason": reason, "set_by": setter})]
    item = shared.item_actor_refusal(conn, tenant_id=tenant_id, planned_actions=planned_actions)
    if item:
        return None, "item_actor_wait", [("approval.step_policy.skipped",
                                          {**base, "reason": item})]
    return ({"id": POLICY_PREFIX + str(pid), "enabled_by": setter, "mode": source,
             "tenant_id": tenant_id, "workflow_id": workflow_id, "step_id": step_id,
             "status": ACTIVE}, "auto_approved", [])


def rule_for_run(store: Any, run_id: str, step_id: str, *,
                 planned_actions: list | None = None) -> dict | None:
    """The decision that auto-approves ``step_id`` of ``run_id`` now, else ``None`` (a human
    decides). Returns ``{id, enabled_by, mode, ...}``: ``id`` = ``policy:<id>`` or
    ``parent:<approval_id>``, ``enabled_by`` = the person decided on behalf of, ``mode`` =
    ``auto`` | ``inherit_parent`` | ``fallback_auto`` (:data:`AUTO_MODE_KEY`).

    ``planned_actions`` — the card rows the approval carries; ``None`` ⇒ those of the
    step's approval already stored (an activity retry)."""
    from .tools.mcp_external_call import run_definition

    run = store.get_run(run_id) or {}
    tenant_id, workflow_id = str(run.get("tenant_id") or ""), str(run.get("workflow_id") or "")
    if not tenant_id or not workflow_id:
        return None
    if planned_actions is None:
        planned_actions = _stored_card_rows(store, run_id, step_id)
    with store._conn() as conn:  # noqa: SLF001 - runtime store boundary
        definition, _ = run_definition(conn, run_id)
        definition = definition or {}
        policy = current_policy(conn, tenant_id=tenant_id,
                                flow_key=flow_key_of(workflow_id, definition), step_id=step_id)
        if policy is None or policy["mode"] == REQUIRE or policy["status"] != ACTIVE:
            return None
        rule, outcome, audits = _decide(
            store, conn, run={**run, "run_id": run_id, "tenant_id": tenant_id,
                              "workflow_id": workflow_id},
            definition=definition, policy=policy, step_id=step_id,
            planned_actions=planned_actions)
    _count(str(policy["mode"]), outcome)
    for event, payload in audits:
        logger.info("auto-approve: %s for run %s step %s (%s)", event, run_id, step_id,
                    payload.get("reason"))
        store.audit(run_id=run_id, event_type=event, payload=payload, tenant_id=tenant_id)
    return rule


__all__ = [
    "ACTIVE", "AUTO", "AUTO_MODE_KEY", "BAD_FALLBACK", "CONFIRM_OWN_PAT_REQUIRED",
    "EVENT_SELF_DECIDED", "EVENT_SELF_DECISION_SET", "FALLBACKS", "FALLBACK_AUTO",
    "INHERIT_PARENT", "MODES", "NEEDS_ATTENTION", "NEEDS_REVIEW", "POLICY_PREFIX",
    "PolicyError", "REQUIRE", "SUPERSEDED", "admin_refusal", "approval_self_decision",
    "audit_self_decided", "check_mode", "current_policy", "flow_key_of", "gated_writes",
    "initiator_may_decide", "live_policies", "mark_status", "rule_for_run", "set_policies",
    "step_fingerprint", "uses_admin_pat",
]
