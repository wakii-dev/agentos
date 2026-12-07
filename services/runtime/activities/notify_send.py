"""``notify_send`` — the executor of the ``notify`` skill type (spec
teach-recorded-workflow-e2e D-12, R-15; closes TD-0662 "notify compiles to noop").

Harness components: **Tool** (the one registered sender, through
``services/notifications`` → ``integrations/fptchat``), **Governance** (sending to
anyone but the run owner is an L3 external write) and **Observability**
(``agentos_notify_send_total``, one ``audit_events`` row per send).

Rules, in the order they are applied
------------------------------------
1. **A trial never sends** (R-6): ``initiator == 'trial'`` → a ``dry_run`` receipt.
2. **Idempotent per (run, step)** (R-15): a ``notify_sends`` row is claimed right
   before the FPT Chat call. ``sent`` → nothing is sent again; ``sending`` (the call
   was in flight when the worker died, or it timed out — delivery unknown) → nothing
   is sent again either (at-most-once beats a duplicate); ``failed`` / ``skipped`` →
   a retry may send.
3. **Everything that can fail before the send runs BEFORE the claim** (review NE-1):
   recipients, policy, the approval proof and the message text (a frame read from
   object storage) are prepared first, retried in-activity with a bounded, jittered
   exponential backoff (``PREPARE_ATTEMPTS``), then the step fails LOUD
   (``NOTIFY_RETRY_EXHAUSTED``) — so a transient fault can never leave a ``sending``
   row behind that a retry would read as "already sent".
4. **Only a definite refusal is retried** (review NE-4): an HTTP error answer, an open
   circuit or the rate limit → ``failed`` (the retry may send); a timeout or a broken
   connection after the request went out → ``ambiguous`` (the row stays ``sending``,
   audited, never re-sent).
5. **Recipients are data** (``config.recipients`` tokens, resolved by ``notify_targets``;
   absent ⇒ ``["owner"]``): ``owner`` = the run owner (``services.runtime.run_owner`` —
   the person who started the run, or the workflow owner for a scheduled run; the same
   rule the run access gate uses); ``initiator`` = ONLY the person who pressed run (a
   handoff / scheduled / ticket-poll run yields nobody, never the workflow owner);
   ``input:<field>`` = the run input's e-mail, or its username looked up in Keycloak
   (an EXTRA, rules 6–7). An unknown token → ``NOTIFY_RECIPIENT_INVALID`` (permanent).
   Plus the active ``extra`` rows of ``notify_recipients`` for this step. A person's
   address comes from the ``owner`` row the Portal stored from their Keycloak claim
   (``added_by`` = that username), else from Keycloak by username (looked up with no
   database transaction open — review NE-9).
6. **Extras (table rows and ``input:`` addresses) must pass the tenant's recipient
   policy** (``notify_recipient_policy`` —
   allowed domains as tenant data; defence in depth behind the compose / store doors):
   an extra outside it is never sent to, the refusal audited with a count (no address).
7. **Extras need an enforced approval upstream** (L3 external write, MCP R-5): the
   pinned definition must have an ``approval`` step with a guard that is an ancestor
   of this step; otherwise the extras are NOT sent to (owner only) and the refusal is
   audited — fail-closed for the write, the owner is still told.
8. **Content** = the deterministic run numbers + the Portal link
   (``run_summary.summary_text``). Never a data file. The step runs INSIDE the run, so
   the end-of-run summary (and its verified narrative) does not exist yet: the message
   carries the deterministic numbers only (review NE-5, autonomous decision — the
   narrative stays on the run page / chat card).
9. FPT Chat switched off for the tenant → ``skipped`` (config decision, audited), checked
   before the recipients so a local stack without the bot still runs.
10. Nobody to send to → the step fails (``NOTIFY_NO_RECIPIENT``), never a silent skip.
11. The user directory cannot answer (admin client not configured, Keycloak not
    reachable) → the step fails ``NOTIFY_DIRECTORY_UNAVAILABLE`` naming the cause —
    a deployment fault is never reported as "the owner has no address".
12. ``config.on_failure`` (the ``notify`` skill type's ``config_schema``, opt-in per step;
    spec access-request-chat-self-service R-13): ``fail`` (default) keeps rules 10/11 and
    ``NOTIFY_SEND_FAILED`` exactly. ``report``: a DEFINITE failure — no recipient, the
    directory unavailable (a missing setting, or an outage on the last attempt), a refused
    send on the LAST attempt of the activity's retry policy — does not fail the step: the
    ``notify_sends`` row is settled ``failed``, ``notify.send.failed`` audited (with
    ``on_failure``), ``agentos_notify_send_total{outcome="reported"}`` counted, a WARNING
    logged, and a ``failed`` receipt (``error`` = the code) returned — the run goes on
    (degrade-to-resolvable: visible in the row, audit, metric, receipt, never silent).
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable

from . import notify_targets, register
from ..tenant_stamp import inherited_tenant_params, inherited_tenant_sql

logger = logging.getLogger("agentos.runtime.activities.notify_send")

ACTIVITY = "notify_send"
OUTPUT = "notify_receipt"
CHANNEL_DEFAULT = "fptchat"
#: Pre-send preparation attempts (rule 3) and the first backoff; each next wait doubles,
#: plus the repo's jitter (``store_boot.jittered_delay``).
PREPARE_ATTEMPTS = 3
PREPARE_BASE_DELAY_S = 0.5
#: Faults no retry can fix (bad config / data): raised at once.
_PERMANENT_ERRORS: tuple[type[BaseException], ...] = (ValueError, PermissionError)
#: ``send_text`` outcome → the step status (anything else is a definite refusal).
_STATUS_BY_OUTCOME = {"sent": "sent", "disabled": "skipped", "ambiguous": "ambiguous"}
#: ``config.on_failure`` values (rule 12); the metric outcome of a reported failure.
ON_FAILURE_FAIL, ON_FAILURE_REPORT = "fail", "report"
OUTCOME_REPORTED = "reported"


def _config(ctx: dict, step_config: dict | None) -> dict:
    cfg = step_config or (ctx.get("inputs") or {}).get("_step_config") or {}
    return dict(cfg) if isinstance(cfg, dict) else {}


def _receipt(status: str, **extra: Any) -> dict[str, Any]:
    return {OUTPUT: {"status": status, **extra}}


def _on_failure(config: dict) -> str:
    value = str(config.get("on_failure") or ON_FAILURE_FAIL)
    if value not in (ON_FAILURE_FAIL, ON_FAILURE_REPORT):
        raise ValueError(f"NOTIFY_ON_FAILURE_INVALID: on_failure {value!r} is not one of "
                         f"{ON_FAILURE_FAIL!r}, {ON_FAILURE_REPORT!r}")
    return value


def _last_attempt() -> bool:
    """True when no Temporal retry follows this attempt: ``attempt`` reached the retry
    policy's ``maximum_attempts`` (0 = unlimited ⇒ never the last). Outside an activity
    (the dev executor's single in-process call) there is no retry ⇒ True."""
    from temporalio import activity

    if not activity.in_activity():
        return True
    info = activity.info()
    maximum = info.retry_policy.maximum_attempts if info.retry_policy else 0
    return maximum > 0 and info.attempt >= maximum


def _reported(*, run_id: str, step_id: str, channel: str, code: str,
              outcome: str, recipients_count: int) -> dict[str, Any]:
    """Rule 12: the definite failure is reported (row + audit already written by the
    caller), counted and logged; the step returns a ``failed`` receipt."""
    from services.notifications.service import count_send

    count_send(channel, OUTCOME_REPORTED)
    logger.warning("notify_send: %s (%s) for step %s of run %s — reported, the run goes "
                   "on (on_failure=report)", code, outcome, step_id, run_id)
    return _receipt("failed", channel=channel, error=code, outcome=outcome,
                    recipients_count=recipients_count, message_id=None)


async def _with_retry(what: str, fn: Callable[[], Any], *, run_id: str, step_id: str) -> Any:
    """``fn()`` with a bounded, jittered exponential backoff; a permanent error is
    raised at once, the last transient one as ``NOTIFY_RETRY_EXHAUSTED`` (fail loud —
    the Temporal retry policy then applies)."""
    from services.runtime.store_boot import jittered_delay

    for attempt in range(1, PREPARE_ATTEMPTS + 1):
        try:
            return fn()
        except _PERMANENT_ERRORS:
            raise
        except NotifyDirectoryUnavailable as exc:
            # Keeps its own code: a missing setting at once, an outage after the retries.
            if exc.permanent or attempt == PREPARE_ATTEMPTS:
                raise
            delay = jittered_delay(PREPARE_BASE_DELAY_S * 2 ** (attempt - 1))
            logger.warning("notify_send: %s — user directory unavailable (attempt %d/%d, "
                           "run=%s step=%s); retrying in %.2fs", what, attempt,
                           PREPARE_ATTEMPTS, run_id, step_id, delay)
            await asyncio.sleep(delay)
        except Exception as exc:  # noqa: BLE001 — transient infra fault: retried, then raised
            if attempt == PREPARE_ATTEMPTS:
                raise RuntimeError(f"NOTIFY_RETRY_EXHAUSTED: {what} for step {step_id!r} of "
                                   f"run {run_id!r} ({type(exc).__name__})") from exc
            delay = jittered_delay(PREPARE_BASE_DELAY_S * 2 ** (attempt - 1))
            logger.warning("notify_send: %s failed (attempt %d/%d, run=%s step=%s): %s; "
                           "retrying in %.2fs", what, attempt, PREPARE_ATTEMPTS, run_id,
                           step_id, type(exc).__name__, delay)
            await asyncio.sleep(delay)
    raise AssertionError("unreachable")  # pragma: no cover


# ── recipients ───────────────────────────────────────────────────────────────

class NotifyDirectoryUnavailable(RuntimeError):
    """``NOTIFY_DIRECTORY_UNAVAILABLE``: the owner's address could not be looked up
    because the user directory is not configured or not reachable — a deployment
    fault, never reported as "the owner has no address" (``NOTIFY_NO_RECIPIENT``).
    ``permanent`` (a missing setting) is raised at once; otherwise retried (rule 3)."""

    def __init__(self, message: str, *, permanent: bool) -> None:
        super().__init__(message)
        self.permanent = permanent


def _keycloak_email(username: str) -> str | None:
    """The address Keycloak holds for ``username`` (exact, enabled) — the same lookup
    ``dataset_read_access`` uses (``keycloak_client.find_enabled_user``). ``None`` only
    when the directory answered and holds no address; raises
    ``NotifyDirectoryUnavailable`` when it could not answer."""
    from services.runtime.keycloak_client import DirectoryUnavailableError, find_enabled_user

    try:
        user = find_enabled_user(username)
    except DirectoryUnavailableError as exc:
        cause = (f"{exc.config_key} is not set on this deployment" if exc.config_key
                 else exc.reason)
        raise NotifyDirectoryUnavailable(
            f"NOTIFY_DIRECTORY_UNAVAILABLE: cannot look up the address of {username!r} — "
            f"the user directory is unavailable ({cause})",
            permanent=exc.permanent) from exc
    email = str((user or {}).get("email") or "").strip().lower()
    return email or None


def resolve_recipients(cur: Any, *, tenant_id: str, workflow_id: str, step_id: str,
                       owner_username: str) -> tuple[str | None, list[str]]:
    """``(owner_email, extra_emails)`` from the step's ``notify_recipients`` rows (both
    lower-cased). ``owner_email`` is ``None`` when no stored owner row names
    ``owner_username`` — the caller then asks Keycloak, OUTSIDE this transaction."""
    cur.execute(
        "SELECT email, role, added_by FROM notify_recipients WHERE tenant_id=%s "
        "AND workflow_id=%s AND step_id=%s AND status='active' ORDER BY id",
        (tenant_id, workflow_id, step_id))
    rows = [dict(r) for r in cur.fetchall()]
    owner = next((r["email"].lower() for r in rows
                  if r["role"] == "owner" and r.get("added_by") == owner_username), None)
    extras = [r["email"].lower() for r in rows if r["role"] == "extra"]
    return owner, list(dict.fromkeys(extras))


def extras_approved(definition: dict | None, step_id: str) -> bool:
    """True iff an ``approval`` step WITH a guard is an ancestor of ``step_id`` in the
    pinned definition — the same proof the MCP gate requires for an L3 write (a
    guardless approval is auto-approved by the engine, so it proves nothing)."""
    from services.runtime.tools.mcp_policy import _ancestors

    steps = list((definition or {}).get("steps") or [])
    ancestors = _ancestors(steps, step_id)
    return any(str(s.get("type")) == "approval" and s.get("guard")
               and str(s.get("id")) in ancestors for s in steps)


def _policy_extras(store: Any, *, tenant_id: str, run_id: str, step_id: str,
                   owners: list[str], extras: list[str]) -> list[str]:
    """The extras the tenant's recipient policy allows; the rest are refused + audited
    (count only) — whatever the ``notify_recipients`` table holds."""
    from services.runtime import notify_recipient_policy as rp

    policy = rp.for_tenant(store, tenant_id, owner_emails=owners)
    allowed, refused = policy.split(extras)
    if refused:
        rp.count_refused("send", len(refused))
        store.audit(event_type="notify.send.extras_refused", run_id=run_id,
                    tenant_id=tenant_id,
                    payload={"step_id": step_id, "refused_count": len(refused),
                             "reason": "recipient_domain_not_allowed",
                             "policy_source": policy.source})
    return allowed


def _prepare(store: Any, run: dict, *, run_id: str, step_id: str,
             tokens: tuple[str, ...] = notify_targets.DEFAULT_TOKENS) -> dict[str, Any]:
    """Everything the send needs, computed before the claim (rule 3) → the plan:
    ``{"disabled": True}`` · ``{"emails": [], ...}`` (nobody to address) ·
    ``{"emails": [...], "extras_count": n, "text": str}``. Raises on any fault.
    ``tokens`` = ``config.recipients`` (``notify_targets``, rule 5)."""
    from services.notifications.service import channel_enabled
    from services.runtime import run_summary
    from services.runtime.workflow_versions.runtime_load import definition_for_activity

    tenant_id = str(run.get("tenant_id") or "")
    workflow_id = str(run.get("workflow_id") or "")
    if not channel_enabled(tenant_id):
        return {"disabled": True}
    with store._conn() as c:
        cur = c.cursor()
        cur.execute("SELECT name, owner_sub, created_by FROM workflows WHERE id=%s",
                    (workflow_id,))
        wf_row = cur.fetchone()
        workflow = dict(wf_row) if wf_row else {}
        stored: dict[str, str | None] = {}
        extras: list[str] = []
        for name in notify_targets.person_usernames(tokens, run, workflow) or [""]:
            stored[name], extras = resolve_recipients(
                cur, tenant_id=tenant_id, workflow_id=workflow_id, step_id=step_id,
                owner_username=name)
    # Directory lookups run with no transaction open (NE-9).
    people, from_inputs = notify_targets.resolve_targets(
        tokens, run, workflow, stored=stored, directory=_keycloak_email)
    # Input-derived addresses are extras too: tenant policy + approval proof (rules 6–7).
    extras = [e for e in dict.fromkeys(from_inputs + extras) if e not in people]
    if extras:
        extras = _policy_extras(store, tenant_id=tenant_id, run_id=run_id, step_id=step_id,
                                owners=people, extras=extras)
    definition = None
    if extras:
        definition = definition_for_activity(store, workflow_id, run_id=run_id)[0]
        if not extras_approved(definition, step_id):
            store.audit(event_type="notify.send.extras_blocked", run_id=run_id,
                        tenant_id=tenant_id,
                        payload={"step_id": step_id, "extras_count": len(extras),
                                 "reason": "no_enforced_approval_upstream"})
            extras = []
    emails = people + extras
    if not emails:
        return {"emails": []}
    summary = run_summary.load(run_id, store=store)
    if summary is None:
        if definition is None:
            definition = definition_for_activity(store, workflow_id, run_id=run_id)[0]
        summary = {"numbers": run_summary.compute_numbers(store.list_steps(run_id),
                                                          definition)}
    text = run_summary.summary_text(
        summary, workflow_name=str(workflow.get("name") or workflow_id), run_id=run_id,
        link=run_summary.portal_run_link(run_id, tenant_id))
    return {"emails": emails, "extras_count": len(extras), "text": text}


# ── idempotency ledger (notify_sends) ────────────────────────────────────────

def _ledger_status(store: Any, *, run_id: str, step_id: str) -> str | None:
    with store._conn() as c:
        row = store._fetchone(c, "SELECT status FROM notify_sends WHERE run_id=%s "
                                 "AND step_id=%s", (run_id, step_id))
    return str(dict(row)["status"]) if row else None


def _claim(store: Any, *, run_id: str, step_id: str, tenant_id: str,
           channel: str) -> str | None:
    """Claim ``(run_id, step_id)`` (own transaction, committed before the send).
    Returns the PREVIOUS status when a row already existed (and bumps ``attempts`` of a
    ``failed``/``skipped`` row back to ``sending``), else ``None`` (first send)."""
    with store._conn() as c:
        cur = c.cursor()
        cur.execute(
            "INSERT INTO notify_sends (run_id, step_id, tenant_id, channel) "
            f"VALUES (%s,%s,{inherited_tenant_sql('runs', 'run_id')},%s) "
            "ON CONFLICT (run_id, step_id) DO NOTHING RETURNING run_id",  # TD-1207: never ''
            (run_id, step_id, *inherited_tenant_params(tenant_id, run_id), channel))
        if cur.fetchone() is not None:
            return None
        cur.execute("SELECT status FROM notify_sends WHERE run_id=%s AND step_id=%s "
                    "FOR UPDATE", (run_id, step_id))
        previous = str(dict(cur.fetchone())["status"])
        if previous in ("failed", "skipped"):
            cur.execute("UPDATE notify_sends SET status='sending', attempts=attempts+1, "
                        "error=NULL, updated_at=NOW() WHERE run_id=%s AND step_id=%s",
                        (run_id, step_id))
        return previous


def _settle(store: Any, *, run_id: str, step_id: str, status: str, count: int,
            message_id: str | None, error: str | None) -> None:
    with store._conn() as c:
        store._exec(c, "UPDATE notify_sends SET status=%s, recipients_count=%s, "
                       "message_id=%s, error=%s, updated_at=NOW() "
                       "WHERE run_id=%s AND step_id=%s",
                    (status, count, message_id, error, run_id, step_id))


def _duplicate(store: Any, *, run_id: str, step_id: str, tenant_id: str, channel: str,
               previous: str) -> dict[str, Any]:
    from services.notifications.service import count_send

    count_send(channel, "duplicate")
    store.audit(event_type="notify.send.duplicate", run_id=run_id, tenant_id=tenant_id,
                payload={"step_id": step_id, "previous": previous})
    return _receipt("already_sent" if previous == "sent" else "ambiguous", channel=channel)


# ── the activity ─────────────────────────────────────────────────────────────

@register(ACTIVITY)
async def notify_send(ctx: dict, *, _step_config: dict | None = None, **kwargs: Any) -> dict:
    """Send the run summary of this run to the step's recipients, once — or, with
    ``config.digest``, one message per recipient taken from ``inputs.items``
    (``notify_digest``)."""
    from services.notifications.service import count_send, send_text

    run_id = str(ctx.get("run_id") or "")
    step_id = str(ctx.get("task_id") or ACTIVITY)
    config = _config(ctx, _step_config)
    channel = str(config.get("channel") or CHANNEL_DEFAULT)
    on_failure = _on_failure(config)
    report = on_failure == ON_FAILURE_REPORT
    if ctx.get("initiator") == "trial":
        return _receipt("dry_run", channel=channel)
    if channel != CHANNEL_DEFAULT:
        raise ValueError(f"NOTIFY_CHANNEL_UNSUPPORTED: channel {channel!r} has no sender "
                         f"(only {CHANNEL_DEFAULT!r})")
    store = ctx.get("store")
    if store is None:
        from services.runtime.store import Store
        store = Store()
    keys = {"run_id": run_id, "step_id": step_id}
    run = await _with_retry("run lookup", lambda: store.get_run(run_id) if run_id else None,
                            **keys)
    if not run:
        raise ValueError(f"NOTIFY_RUN_NOT_FOUND: no run {run_id!r} for step {step_id!r}")
    from services.notifications import bots  # R-23: the step's named bot, else the default
    bot_token = bots.token_for(config, str(run.get("tenant_id") or ""))
    if "digest" in config:
        from .notify_digest import run_digest
        return await run_digest(ctx, store=store, run=run, config=config, channel=channel,
                                items=kwargs.get("items"), on_failure=on_failure,
                                bot_token=bot_token)
    tenant_id = str(run.get("tenant_id") or "")
    ledger = {**keys, "tenant_id": tenant_id, "channel": channel}
    tokens = notify_targets.parse_tokens(config.get("recipients"))  # bad token ⇒ permanent

    previous = await _with_retry("ledger read", lambda: _ledger_status(store, **keys), **keys)
    if previous in ("sent", "sending"):
        return _duplicate(store, **ledger, previous=previous)
    try:
        plan = await _with_retry("prepare", lambda: _prepare(store, run, tokens=tokens,
                                                                **keys), **keys)
    except NotifyDirectoryUnavailable as exc:
        count_send(channel, "directory_unavailable")
        store.audit(event_type="notify.send.failed", run_id=run_id, tenant_id=tenant_id,
                    payload={"step_id": step_id, "channel": channel,
                             "outcome": "directory_unavailable", "on_failure": on_failure})
        if not (report and (exc.permanent or _last_attempt())):
            raise
        plan = {"directory_unavailable": True}
    previous = await _with_retry("claim", lambda: _claim(store, **ledger), **keys)
    if previous in ("sent", "sending"):  # another attempt claimed it meanwhile
        return _duplicate(store, **ledger, previous=previous)
    if plan.get("directory_unavailable"):  # rule 12: reported, the row says why
        await _with_retry("settle", lambda: _settle(
            store, **keys, status="failed", count=0, message_id=None,
            error="directory_unavailable"), **keys)
        return _reported(**keys, channel=channel, code="NOTIFY_DIRECTORY_UNAVAILABLE",
                         outcome="directory_unavailable", recipients_count=0)

    if plan.get("disabled"):
        # A config decision (the tenant/env has FPT Chat off), not a failure: the step
        # succeeds as ``skipped``, visible in the receipt, the metric and the audit.
        count_send(channel, "disabled")
        await _with_retry("settle", lambda: _settle(
            store, **keys, status="skipped", count=0, message_id=None,
            error="channel_disabled"), **keys)
        store.audit(event_type="notify.send.skipped", run_id=run_id, tenant_id=tenant_id,
                    payload={"step_id": step_id, "channel": channel, "outcome": "disabled"})
        return _receipt("skipped", channel=channel, recipients_count=0, message_id=None)
    emails = plan["emails"]
    if not emails:
        await _with_retry("settle", lambda: _settle(
            store, **keys, status="failed", count=0, message_id=None,
            error="no_recipient"), **keys)
        store.audit(event_type="notify.send.failed", run_id=run_id, tenant_id=tenant_id,
                    payload={"step_id": step_id, "channel": channel, "outcome": "no_recipient",
                             "on_failure": on_failure})
        if report:  # no recipient is definite (a ValueError is never retried)
            return _reported(**keys, channel=channel, code="NOTIFY_NO_RECIPIENT",
                             outcome="no_recipient", recipients_count=0)
        raise ValueError(f"NOTIFY_NO_RECIPIENT: step {step_id!r} of run {run_id!r} has no "
                         f"recipient (owner address unknown, no extra recipient)")

    result = send_text(emails, plan["text"], tenant_id=tenant_id, channel=channel,
                       trace_id=f"{run_id}:{step_id}", bot_token=bot_token)
    status = _STATUS_BY_OUTCOME.get(result.outcome, "failed")
    # ``ambiguous`` keeps the row ``sending``: delivery unknown ⇒ never re-sent (rule 4).
    await _with_retry("settle", lambda: _settle(
        store, **keys, status="sending" if status == "ambiguous" else status,
        count=len(emails), message_id=result.message_id,
        error=None if status == "sent" else (result.error or result.outcome)), **keys)
    store.audit(event_type=f"notify.send.{status}", run_id=run_id, tenant_id=tenant_id,
                payload={"step_id": step_id, "channel": channel, "outcome": result.outcome,
                         "recipients_count": len(emails), "extras_count": plan["extras_count"],
                         "trace_id": result.trace_id,
                         **({"on_failure": on_failure} if status == "failed" else {})})
    if status == "failed":
        if report and _last_attempt():  # rule 12: no retry follows ⇒ definite
            return _reported(**keys, channel=channel, code="NOTIFY_SEND_FAILED",
                             outcome=result.outcome, recipients_count=len(emails))
        # Retryable: the row is ``failed``, so the Temporal retry may send.
        raise RuntimeError(f"NOTIFY_SEND_FAILED: {result.outcome} ({result.error})")
    return _receipt(status, channel=channel, recipients_count=len(emails),
                    message_id=result.message_id)


__all__ = ["ACTIVITY", "ON_FAILURE_FAIL", "ON_FAILURE_REPORT", "OUTCOME_REPORTED", "OUTPUT",
           "PREPARE_ATTEMPTS", "extras_approved", "notify_send", "resolve_recipients"]
