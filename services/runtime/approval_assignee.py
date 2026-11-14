"""Per-ticket approver: ``approver_from`` → ``approvals.assigned_sub`` (ams-w1 R-9).

Harness component: **Governance** (who may decide a human-in-the-loop gate).

An ``approval`` step may declare its approver from the run's data::

    {"id": "s03_approval", "type": "approval", "approver_role": "ams.approver",
     "approver_from": "${monitor_name}"}

The value is a username (the AgentOS subject) or an email resolved to one through
``directory_subject.subject_of`` (spec ams-w1-auto-access-monitor R-15). Two halves, one rule:

* **workflow body** (Temporal sandbox, pure): :func:`with_assignee` resolves the
  expression against the blackboard and hands ``{expr, value}`` to the activity in
  the approval payload under :data:`ASSIGNEE_KEY` (gated by :data:`ASSIGNEE_PATCH`).
* **activity** (I/O): :func:`assign_or_fail` checks the person against the ONE user
  directory (``dataset_read_access._current_identity`` → Keycloak: enabled user, its
  realm roles and tenant). Resolved ⇒ the subject is stamped on the approval row;
  the inbox read and the decide gate (``workers/membership``) then admit ONLY them.

Fail-loud, never the general inbox: an expression that resolves empty, a person the
directory does not hold, from another tenant, or without the step's platform
``approver_role`` ⇒ NO approval row; the step fails with a sentence naming the
person, ``agentos_approval_assignee_total{outcome="approver_missing"}`` and a
WARNING log, and the run ends ``failed`` with that reason (non-retryable: retrying
the same data gives the same answer). A directory that cannot answer is a
deployment fault, not "unknown person" — transient ⇒ retried, permanent ⇒ fails.

Optional approver (ams-w1 Stage 2): the template language's optional marker applies —
``"approver_from": "${monitor?}"`` (ONE full-match optional ref) that resolves empty
(``None`` / blank) means "no per-ticket approver on this run" ⇒ the payload is left as if
without ``approver_from`` (role-based inbox, today's behaviour; e.g. a chat-started run
with no ticket Monitor). Every other form stays fail-loud on an empty value.

Top-level imports are stdlib only: :func:`with_assignee` runs in the sandbox.
"""
from __future__ import annotations

import logging
from typing import Any, Callable, Mapping

logger = logging.getLogger("agentos.runtime.approval_assignee")

#: The step key (DATA) naming the approver from the run's data.
APPROVER_FROM_KEY = "approver_from"
#: Payload hand-off workflow body → ``record_governed_approval_step`` (popped there).
ASSIGNEE_KEY = "_approver_from"
#: ``workflow.patched`` id: the activity input changes, so an in-flight run replays as is.
ASSIGNEE_PATCH = "approval-approver-from-v1"

OUTCOME_ASSIGNED = "assigned"
OUTCOME_MISSING = "approver_missing"


class ApproverMissing(Exception):
    """The declared approver cannot decide this approval (the message names them)."""


def with_assignee(payload: Mapping[str, Any], step: Mapping[str, Any], vars_: dict,
                  resolve: Callable[[Any, dict], Any]) -> dict[str, Any]:
    """``payload`` + the step's resolved ``approver_from`` (pure, deterministic).

    An authored :data:`ASSIGNEE_KEY` is always dropped (only the engine writes it).
    No ``approver_from`` ⇒ the payload is otherwise unchanged (today's behaviour)."""
    out = {k: v for k, v in (payload or {}).items() if k != ASSIGNEE_KEY}
    expr = step.get(APPROVER_FROM_KEY)
    if expr is None or not str(expr).strip():
        return out
    try:
        value = resolve(expr, vars_)
    except Exception:  # noqa: BLE001 - an unresolvable expression is "empty" → fail loud later
        value = None
    text = "" if value is None or isinstance(value, (dict, list)) else str(value).strip()
    if not text and _is_optional(str(expr)):
        return out  # optional approver not given on this run ⇒ role-based (no key)
    out[ASSIGNEE_KEY] = {"expr": str(expr), "value": text}
    return out


def _is_optional(expr: str) -> bool:
    """``${ref?}`` as the WHOLE expression (the optional marker of the template language)."""
    e = expr.strip()
    return e.startswith("${") and e.endswith("?}") and e.count("${") == 1


def _platform_role(role: str | None) -> str:
    """The step's ``approver_role`` when it is a PLATFORM role (else ``""``) — the same
    rule as ``routes_approvals.approver_role_required`` (a label nobody holds is not
    enforced)."""
    from services.api.auth import VALID_ROLES

    required = str(role or "").strip()
    return required if required in VALID_ROLES else ""


def _directory_identity(username: str) -> tuple[set[str], str] | None:
    from .dataset_read_access import _current_identity

    return _current_identity(username)


def _subject(ref: str) -> str | None:
    from .directory_subject import subject_of

    return subject_of(ref)


def resolve_assignee(*, run_tenant: str, role: str | None, spec: Mapping[str, Any],
                     lookup: Callable[[str], tuple[set[str], str] | None] | None = None,
                     subject: Callable[[str], str | None] | None = None,
                     works_in: Callable[[str, str], bool] | None = None) -> str:
    """The subject who alone decides this approval; raises :class:`ApproverMissing`.

    The value may be an email (e.g. a Jira Monitor's address — spec
    ams-w1-auto-access-monitor R-15): it is resolved through the ONE directory reading
    (``directory_subject.subject_of``: email ⇒ the one enabled user's username, a plain
    username passes through); an email matching no single user ⇒ :class:`ApproverMissing`."""
    expr = str(spec.get("expr") or "")
    ref = str(spec.get("value") or "").strip()
    if not ref:
        raise ApproverMissing(
            f"không xác định được người duyệt: '{expr}' không có giá trị trên yêu cầu này")
    who = str((subject or _subject)(ref) or "").strip()
    if not who:
        raise ApproverMissing(
            f"không tìm thấy đúng một người dùng AgentOS có email '{ref}' (người duyệt)")
    ident = (lookup or _directory_identity)(who)
    if ident is None:
        raise ApproverMissing(f"người duyệt '{who}' không phải người dùng AgentOS")
    roles, tenant = ident
    # cross-tenant-staff R-9 / R-7: another home tenant is fine only for a person holding a
    # LIVE lead grant for the run's tenant (``works_in`` reads it); else the R-7 sentence.
    if run_tenant and tenant != run_tenant and not (
            works_in is not None and works_in(who, run_tenant)):
        from .workers.cross_tenant_staff import refused_message
        raise ApproverMissing(f"người duyệt: {refused_message(who, run_tenant, tenant)}")
    required = _platform_role(role)
    if required and required not in roles and "platform.admin" not in roles:
        raise ApproverMissing(f"người duyệt '{who}' chưa có vai trò '{required}'")
    return who


def _works_in(store: Any, sub: str, tenant_id: str) -> bool:
    from .tools.mcp_credentials_group import works_in_tenant

    with store._conn() as conn:  # noqa: SLF001 - runtime store boundary
        return works_in_tenant(conn, sub=sub, tenant_id=tenant_id)


def _count(outcome: str) -> None:
    from .metrics.ops_metrics import APPROVAL_ASSIGNEE_TOTAL

    APPROVAL_ASSIGNEE_TOTAL.labels(outcome=outcome).inc()


def assign_or_fail(store: Any, *, sid: Any, run_id: str, step_id: str, role: str | None,
                   spec: Any, lookup: Callable[[str], Any] | None = None) -> str | None:
    """Activity side: the ``assigned_sub`` to stamp, ``None`` without ``approver_from``.

    Missing approver ⇒ step ``failed`` + ``approval.approver_missing`` audit + metric +
    WARNING, then a non-retryable ``ApplicationError`` (the run fails with the reason).
    """
    if not isinstance(spec, Mapping):
        return None
    from .keycloak_client import DirectoryUnavailableError

    run_tenant = str((store.get_run(run_id) or {}).get("tenant_id") or "")
    try:
        who = resolve_assignee(run_tenant=run_tenant, role=role, spec=spec, lookup=lookup,
                               works_in=lambda sub, t: _works_in(store, sub, t))
    except ApproverMissing as exc:
        reason = str(exc)
        _count(OUTCOME_MISSING)
        logger.warning("approval approver missing (run=%s step=%s): %s", run_id, step_id,
                       reason)
        store.step_finished(sid, "failed", error=reason)
        store.audit(run_id=run_id, event_type="approval.approver_missing",
                    payload={"step_id": step_id, "reason": reason,
                             "approver_from": str(spec.get("expr") or "")})
        from temporalio.exceptions import ApplicationError

        raise ApplicationError(reason, type="ApproverMissing", non_retryable=True) from exc
    except DirectoryUnavailableError as exc:
        if not getattr(exc, "permanent", False):
            raise  # transient: the activity retry policy asks again
        from temporalio.exceptions import ApplicationError

        raise ApplicationError(str(exc), type="DirectoryUnavailable",
                               non_retryable=True) from exc
    _count(OUTCOME_ASSIGNED)
    return who


__all__ = ["APPROVER_FROM_KEY", "ASSIGNEE_KEY", "ASSIGNEE_PATCH", "ApproverMissing",
           "OUTCOME_ASSIGNED", "OUTCOME_MISSING", "assign_or_fail", "resolve_assignee",
           "with_assignee"]
