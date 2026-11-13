"""``notify_send`` digest mode — one FPT Chat message PER RECIPIENT, the recipients and
the lines taken from the step's resolved ``items`` input (spec ams-w1-03-sla-remind T-1).

Harness components: **Tool** (the same ``send_text`` sender), **Governance** (every
recipient comes from data ⇒ an "extra": tenant domain policy + a guarded approval
upstream, fail closed) and **Validation** (the config / items shape fails loud).

Step shape::

    {"type": "activity", "activity": "notify_send",
     "inputs": {"items": "${<step>.<list of dicts>}"},
     "config": {"channel": "fptchat",
                "digest": {"recipient_field": "assignee_email",
                           "title": "Có {count} ticket sắp quá hạn",
                           "line": "• {key} — {summary} (hạn {duedate})",
                           "max_recipients": 50}}}

``title`` is formatted with ``{count}`` only, ``line`` with that item's own keys only
(``str.format_map``, a missing key renders ``—``; never eval). Idempotency is per
recipient: ledger key ``<step_id>#<sha256(email)[:12]>`` (no raw address stored), so a
retry re-sends only the recipients whose send failed.
"""
from __future__ import annotations

import hashlib
from typing import Any

DIGEST_KEY = "digest"
DEFAULT_MAX_RECIPIENTS = 50
MAX_RECIPIENTS_CEILING = 200
MISSING = "—"


class _Line(dict):
    """Format mapping: a key the item does not have renders ``—``."""

    def __missing__(self, key: str) -> str:
        return MISSING


def digest_config_problems(step: dict) -> list[str]:
    """Static shape problems of ``config.digest`` (empty = valid / absent). One rule for
    lint/install (``data_flow.check_workflow``) and the activity."""
    cfg = (step.get("config") or {}) if isinstance(step, dict) else {}
    if not isinstance(cfg, dict) or DIGEST_KEY not in cfg:
        return []
    sid = step.get("id")
    d = cfg[DIGEST_KEY]
    if not isinstance(d, dict):
        return [f"NOTIFY_DIGEST_CONFIG: step {sid!r} config.digest must be an object"]
    out: list[str] = []
    if not str(d.get("recipient_field") or "").strip():
        out.append(f"NOTIFY_DIGEST_CONFIG: step {sid!r} config.digest.recipient_field "
                   "is missing")
    for key in ("title", "line"):
        if key in d and not isinstance(d[key], str):
            out.append(f"NOTIFY_DIGEST_CONFIG: step {sid!r} config.digest.{key} must be text")
    mx = d.get("max_recipients", DEFAULT_MAX_RECIPIENTS)
    if isinstance(mx, bool) or not isinstance(mx, int) or not 1 <= mx <= MAX_RECIPIENTS_CEILING:
        out.append(f"NOTIFY_DIGEST_CONFIG: step {sid!r} config.digest.max_recipients must "
                   f"be an integer 1..{MAX_RECIPIENTS_CEILING}")
    if "items" not in (step.get("inputs") or {}):
        out.append(f"NOTIFY_DIGEST_CONFIG: step {sid!r} digest needs inputs.items")
    return out


def ledger_key(step_id: str, email: str) -> str:
    return f"{step_id}#{hashlib.sha256(email.encode('utf-8')).hexdigest()[:12]}"


def group_items(items: Any, recipient_field: str, max_recipients: int) -> dict[str, list]:
    """``{email: [item, ...]}`` (lower-cased, blank skipped); fail loud on bad shapes."""
    if not isinstance(items, list):
        raise ValueError(f"NOTIFY_DIGEST_ITEMS_NOT_LIST: inputs.items is a "
                         f"{type(items).__name__}, not a list")
    groups: dict[str, list] = {}
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            raise ValueError(f"NOTIFY_DIGEST_ITEM_NOT_OBJECT: items[{i}] is a "
                             f"{type(item).__name__}")
        email = str(item.get(recipient_field) or "").strip().lower()
        if email:
            groups.setdefault(email, []).append(item)
    if len(groups) > max_recipients:
        raise ValueError(f"NOTIFY_DIGEST_TOO_MANY_RECIPIENTS: {len(groups)} recipients > "
                         f"max_recipients {max_recipients}")
    return groups


def render(cfg: dict, items: list[dict], link: str) -> str:
    title = str(cfg.get("title") or "{count} mục").format_map(_Line(count=len(items)))
    line = str(cfg.get("line") or "• {key}")
    rows = [line.format_map(_Line({k: str(v) for k, v in item.items()})) for item in items]
    return "\n".join([title, *rows, link])


def _owner_email(store: Any, run: dict, *, workflow_id: str, step_id: str) -> str | None:
    """The run owner's address, resolved exactly as ``notify_send._prepare`` does (stored
    owner row → Keycloak, outside the transaction) — the recipient-policy fallback input
    when the tenant lists no domains."""
    from services.runtime.run_owner import run_owner

    from . import notify_send as ns

    tenant_id = str(run.get("tenant_id") or "")
    with store._conn() as c:
        cur = c.cursor()
        cur.execute("SELECT name, owner_sub, created_by FROM workflows WHERE id=%s",
                    (workflow_id,))
        row = cur.fetchone()
        username = run_owner(run, dict(row) if row else {})
        owner, _extras = ns.resolve_recipients(cur, tenant_id=tenant_id,
                                               workflow_id=workflow_id, step_id=step_id,
                                               owner_username=username)
    if owner is None and username:
        owner = ns._keycloak_email(username)
    return owner


async def run_digest(ctx: dict, *, store: Any, run: dict, config: dict, channel: str,
                     items: Any) -> dict:
    """The digest send (called by ``notify_send`` after the trial / channel checks)."""
    from services.notifications.service import channel_enabled, count_send, send_text
    from services.runtime import notify_recipient_policy as rp
    from services.runtime import run_summary
    from services.runtime.workflow_versions.runtime_load import definition_for_activity

    from . import notify_send as ns

    run_id = str(run.get("run_id") or ctx.get("run_id") or "")
    step_id = str(ctx.get("task_id") or ns.ACTIVITY)
    tenant_id = str(run.get("tenant_id") or "")
    workflow_id = str(run.get("workflow_id") or "")
    problems = digest_config_problems({"id": step_id, "config": config,
                                       "inputs": {"items": items}})
    if problems:
        raise ValueError("; ".join(problems))
    cfg = config[DIGEST_KEY]
    groups = group_items(items, str(cfg["recipient_field"]),
                         int(cfg.get("max_recipients", DEFAULT_MAX_RECIPIENTS)))
    keys = {"run_id": run_id, "step_id": step_id}

    def receipt(status: str, **extra: Any) -> dict:
        return ns._receipt(status, channel=channel, groups=len(groups), **extra)

    if not channel_enabled(tenant_id):
        count_send(channel, "disabled")
        store.audit(event_type="notify.send.skipped", run_id=run_id, tenant_id=tenant_id,
                    payload={"step_id": step_id, "channel": channel, "outcome": "disabled"})
        return receipt("skipped", recipients_count=0, refused_count=0)
    if not groups:
        return receipt("skipped", recipients_count=0, refused_count=0)

    owner = await ns._with_retry("owner", lambda: _owner_email(
        store, run, workflow_id=workflow_id, step_id=step_id), **keys)
    # Same policy input as the summary path: the run owner's domain is the tenant's own.
    policy = rp.for_tenant(store, tenant_id, owner_emails=[owner] if owner else [])
    allowed, refused = policy.split(list(groups))
    if refused:
        rp.count_refused("send", len(refused))
        store.audit(event_type="notify.send.extras_refused", run_id=run_id,
                    tenant_id=tenant_id,
                    payload={"step_id": step_id, "refused_count": len(refused),
                             "reason": "recipient_domain_not_allowed",
                             "policy_source": policy.source})
    if allowed:
        definition = await ns._with_retry(
            "definition", lambda: definition_for_activity(store, workflow_id,
                                                          run_id=run_id)[0], **keys)
        if not ns.extras_approved(definition, step_id):
            store.audit(event_type="notify.send.extras_blocked", run_id=run_id,
                        tenant_id=tenant_id,
                        payload={"step_id": step_id, "extras_count": len(allowed),
                                 "reason": "no_enforced_approval_upstream"})
            raise PermissionError(f"NOTIFY_DIGEST_NOT_APPROVED: step {step_id!r} sends to "
                                  "data recipients without a guarded approval upstream")
    link = run_summary.portal_run_link(run_id, tenant_id)
    sent = dup = ambiguous = failed = 0
    for email in allowed:
        lkeys = {"run_id": run_id, "step_id": ledger_key(step_id, email)}
        ledger = {**lkeys, "tenant_id": tenant_id, "channel": channel}
        previous = await ns._with_retry("ledger read",
                                        lambda: ns._ledger_status(store, **lkeys), **keys)
        if previous not in ("sent", "sending"):
            previous = await ns._with_retry("claim", lambda: ns._claim(store, **ledger),
                                            **keys)
        if previous in ("sent", "sending"):
            ns._duplicate(store, **ledger, previous=previous)
            dup += 1
            continue
        result = send_text([email], render(cfg, groups[email], link), tenant_id=tenant_id,
                           channel=channel, trace_id=f"{run_id}:{lkeys['step_id']}")
        status = ns._STATUS_BY_OUTCOME.get(result.outcome, "failed")
        await ns._with_retry("settle", lambda: ns._settle(
            store, **lkeys, status="sending" if status == "ambiguous" else status, count=1,
            message_id=result.message_id,
            error=None if status == "sent" else (result.error or result.outcome)), **keys)
        store.audit(event_type=f"notify.send.{status}", run_id=run_id, tenant_id=tenant_id,
                    payload={"step_id": step_id, "channel": channel, "mode": DIGEST_KEY,
                             "outcome": result.outcome, "recipients_count": 1,
                             "items_count": len(groups[email]), "trace_id": result.trace_id})
        sent += status == "sent"
        ambiguous += status == "ambiguous"
        failed += status == "failed"
        # ``skipped`` (channel turned off mid-loop) counts as neither.
    if failed:
        raise RuntimeError(f"NOTIFY_SEND_FAILED: {failed} of {len(allowed)} digest "
                           "recipients refused (retry re-sends only those)")
    if sent == 0 and dup and not ambiguous:
        status = "already_sent"
    elif sent and sent + dup == len(allowed) and not refused:
        status = "sent"
    elif sent or dup:
        status = "partial"
    else:
        status = "ambiguous" if ambiguous else "skipped"
    return receipt(status, recipients_count=sent, refused_count=len(refused),
                   duplicate_count=dup, ambiguous_count=ambiguous)


__all__ = ["DIGEST_KEY", "digest_config_problems", "group_items", "ledger_key", "render",
           "run_digest"]
