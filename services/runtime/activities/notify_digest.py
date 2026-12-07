"""``notify_send`` digest mode — one FPT Chat message PER RECIPIENT (or per row), the
recipients and the lines taken from the step's resolved ``items`` input (spec
ams-w1-03-sla-remind T-1; ``once_key`` / ``per_item`` / ``run_link`` / length check /
``on_failure``: spec hr-07b-econtract-signing-reminder R-6, R-7, AD-10).

Harness components: **Tool** (the same ``send_text`` sender), **Governance** (every
recipient comes from data ⇒ an "extra": tenant domain policy + a guarded approval
upstream, fail closed) and **Validation** (the config / items shape and the message
length fail loud).

Step shape::

    {"type": "activity", "activity": "notify_send",
     "inputs": {"items": "${<step>.<list of dicts>}"},
     "config": {"channel": "fptchat", "on_failure": "fail",
                "digest": {"recipient_field": "assignee_email",
                           "title": "Có {count} ticket sắp quá hạn",
                           "line": "• {key} — {summary} (hạn {duedate})",
                           "max_recipients": 50,
                           "once_key": "{key}:lan1", "per_item": false,
                           "run_link": true, "report_field": "key"}}}

``title`` is formatted with ``{count}`` only, ``line`` and ``once_key`` with that item's
own keys only (``str.format_map``, a missing key renders ``—``; never eval).

* No ``once_key`` / ``per_item`` (the old shape): one message per e-mail, idempotent per
  run through the ``notify_sends`` ledger key ``<step_id>#<sha256(email)[:12]>`` (no raw
  address stored) — a retry re-sends only the recipients whose send failed.
* ``once_key``: each row is told ONCE per (tenant, workflow), across runs — the
  ``notify_once`` ledger (``notify_once.py``). Rows already ``sent`` / ``sending`` are
  dropped BEFORE grouping (``sent`` counted ``duplicate``, ``sending`` — outcome unknown
  — counted ``ambiguous``), so an e-mail's message lists only its unsent rows. All the
  rows of a message are claimed together with its ``notify_sends`` row in ONE
  transaction and settled with its outcome in ONE transaction
  (``notify_digest_send``) — a DB fault part-way never leaves a ``sending`` row. A row
  whose key renders empty (a referenced column blank or ``—``) is
  ``NOTIFY_ONCE_KEY_EMPTY``.
* ``per_item: true`` (needs ``once_key``): one message per row, ledger key
  ``<step_id>#<sha256(once_key)[:12]>``.
* ``run_link: false``: no Portal run link line.
* Before ANY claim (``notify_send`` rule 3) every message is rendered and checked against
  the FPT Chat limit (``fptchat.client._MAX_MESSAGE_LEN``); a longer one is never sent
  and never cut (the connector would drop its last lines — silent-wrong). Its once keys
  are recorded ``failed`` (a later run may retry) and the OTHER messages still go out.
* ``on_failure`` (``notify_send`` rule 12): ``fail`` (default) — an empty once key raises
  ``ValueError`` before anything is sent; a refused send raises ``NOTIFY_SEND_FAILED``
  (``RuntimeError``, retried: a retry re-sends only those) after the others were sent;
  an over-long message raises ``ValueError("NOTIFY_MESSAGE_TOO_LONG:<len>: …")`` after
  the others were sent (non-retryable — deterministic; ledgers keep the sent ones sent).
  ``report`` — data errors and refused sends on the LAST attempt do not raise: the rows
  are settled ``failed``, ``notify.send.failed`` audited (counts only), metric outcome
  ``reported``, and the receipt is ``partial`` (``failed`` when nothing went out) with
  ``failed_keys`` — ledger keys (``<step_id>#<sha256[:12]>`` of the once key, or of the
  e-mail without one; ``<step_id>#row<i>`` for an empty key), never a raw key / address.
* ``report_field`` (spec hr-07b, B 2026-11-23): the receipt also carries ``failed_rows`` —
  ``[{<report_field>: <that column of the row>, "error": <code>}]`` for every row NOT told
  (empty once key, over-long, refused send, recipient domain refused), always present
  (``[]`` when none) so a result table can join it back to the rows. Name a business id
  column (e.g. ``envelope_id``), never the recipient address.
"""
from __future__ import annotations

import hashlib
import logging
import string
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger("agentos.runtime.activities.notify_digest")

DIGEST_KEY = "digest"
DEFAULT_MAX_RECIPIENTS = 50
MAX_RECIPIENTS_CEILING = 200
MISSING = "—"
ONCE_KEY, PER_ITEM, RUN_LINK, REPORT_FIELD = "once_key", "per_item", "run_link", "report_field"
ERR_RECIPIENT_REFUSED = "NOTIFY_RECIPIENT_REFUSED"
ERR_ONCE_KEY_EMPTY = "NOTIFY_ONCE_KEY_EMPTY"
ERR_TOO_LONG = "NOTIFY_MESSAGE_TOO_LONG"
_FORMATTER = string.Formatter()


class _Line(dict):
    """Format mapping: a key the item does not have renders ``—``."""

    def __missing__(self, key: str) -> str:
        return MISSING


def _template_fields(template: str) -> list[str]:
    """The ``{field}`` names of ``template`` (raises ``ValueError`` when unparsable)."""
    return [name for _lit, name, _spec, _conv in _FORMATTER.parse(template) if name]


def _once_key_problem(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return "must be non-empty text"
    try:
        names = _template_fields(value)
    except ValueError:
        return "is not a valid template"
    return None if names else "must reference at least one column ({column})"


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
    pre = f"NOTIFY_DIGEST_CONFIG: step {sid!r} config.digest"
    out: list[str] = []
    if not str(d.get("recipient_field") or "").strip():
        out.append(f"{pre}.recipient_field is missing")
    for key in ("title", "line"):
        if key in d and not isinstance(d[key], str):
            out.append(f"{pre}.{key} must be text")
    mx = d.get("max_recipients", DEFAULT_MAX_RECIPIENTS)
    if isinstance(mx, bool) or not isinstance(mx, int) or not 1 <= mx <= MAX_RECIPIENTS_CEILING:
        out.append(f"{pre}.max_recipients must be an integer 1..{MAX_RECIPIENTS_CEILING}")
    if ONCE_KEY in d and (why := _once_key_problem(d[ONCE_KEY])):
        out.append(f"{pre}.{ONCE_KEY} {why}")
    for key in (PER_ITEM, RUN_LINK):
        if key in d and not isinstance(d[key], bool):
            out.append(f"{pre}.{key} must be true or false")
    if REPORT_FIELD in d and not (isinstance(d[REPORT_FIELD], str) and d[REPORT_FIELD].strip()):
        out.append(f"{pre}.{REPORT_FIELD} must be a column name")
    if d.get(PER_ITEM) is True and ONCE_KEY not in d:
        out.append(f"{pre}.{PER_ITEM} needs {ONCE_KEY} (the key of each message)")
    if "items" not in (step.get("inputs") or {}):
        out.append(f"NOTIFY_DIGEST_CONFIG: step {sid!r} digest needs inputs.items")
    return out


def ledger_key(step_id: str, value: str) -> str:
    """``notify_sends`` key of one message: ``<step_id>#<sha256(value)[:12]>`` — value =
    the e-mail (grouped) or the once key (``per_item``); never stored raw."""
    return f"{step_id}#{hashlib.sha256(value.encode('utf-8')).hexdigest()[:12]}"


def once_key_for(template: str, item: dict) -> str | None:
    """The row's once key, or ``None`` when a referenced column is blank / ``—`` or the
    key renders empty (``NOTIFY_ONCE_KEY_EMPTY``)."""
    values = {k: ("" if v is None else str(v).strip()) for k, v in item.items()}
    for name in _template_fields(template):
        root = name.split(".", 1)[0].split("[", 1)[0]
        if values.get(root, "") in ("", MISSING):
            return None
    key = template.format_map(_Line(values)).strip()
    return key or None


def _table_rows(items: Any) -> Any:
    """A table step's output as its rows when it crossed the activity boundary in a table
    transport (``perf.table_transport``): a frame envelope (column lineage / 0 rows) or a
    TableRef spilled to the object store. Anything else is returned as-is (checked next)."""
    from ..perf.table_transport import is_frame_envelope, is_table_ref, resolve_ref

    if is_frame_envelope(items):
        return list(items.get("records") or [])
    if is_table_ref(items):
        return resolve_ref(items).to_dict(orient="records")
    return items


def _entries(items: Any, recipient_field: str) -> list[tuple[int, dict, str]]:
    """``[(index, item, email)]`` of the rows with a recipient (lower-cased; blank
    skipped); fail loud on bad shapes."""
    items = _table_rows(items)
    if not isinstance(items, list):
        raise ValueError(f"NOTIFY_DIGEST_ITEMS_NOT_LIST: inputs.items is a "
                         f"{type(items).__name__}, not a list")
    out: list[tuple[int, dict, str]] = []
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            raise ValueError(f"NOTIFY_DIGEST_ITEM_NOT_OBJECT: items[{i}] is a "
                             f"{type(item).__name__}")
        email = str(item.get(recipient_field) or "").strip().lower()
        if email:
            out.append((i, item, email))
    return out


def _check_max(groups: dict, max_recipients: int) -> None:
    if len(groups) > max_recipients:
        raise ValueError(f"NOTIFY_DIGEST_TOO_MANY_RECIPIENTS: {len(groups)} recipients > "
                         f"max_recipients {max_recipients}")


def group_items(items: Any, recipient_field: str, max_recipients: int) -> dict[str, list]:
    """``{email: [item, ...]}`` (lower-cased, blank skipped); fail loud on bad shapes."""
    groups: dict[str, list] = {}
    for _i, item, email in _entries(items, recipient_field):
        groups.setdefault(email, []).append(item)
    _check_max(groups, max_recipients)
    return groups


def render(cfg: dict, items: list[dict], link: str | None) -> str:
    """The message text; ``link=None`` (``run_link: false``) ⇒ no link line."""
    title = str(cfg.get("title") or "{count} mục").format_map(_Line(count=len(items)))
    line = str(cfg.get("line") or "• {key}")
    rows = [line.format_map(_Line({k: str(v) for k, v in item.items()})) for item in items]
    return "\n".join([title, *rows, *([link] if link is not None else [])])


@dataclass
class _Unit:
    """One message: its recipient, rows, ``notify_sends`` key and the once keys of its
    rows (empty without ``once_key``)."""

    email: str
    items: list[dict]
    lkey: str
    once_keys: list[str] = field(default_factory=list)
    text: str = ""


def _units(step_id: str, groups: dict[str, list], allowed: list[str],
           per_item: bool) -> list[_Unit]:
    if per_item:
        return [_Unit(email, [item], ledger_key(step_id, key), [key])
                for email in allowed for item, key in groups[email]]
    return [_Unit(email, [item for item, _k in groups[email]], ledger_key(step_id, email),
                  [k for _i, k in groups[email] if k is not None]) for email in allowed]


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
                     items: Any, on_failure: str = "fail", bot_token: str | None = None) -> dict:
    """The digest send (called by ``notify_send`` after the trial / channel checks)."""
    from services.integrations.fptchat.client import _MAX_MESSAGE_LEN
    from services.notifications.service import channel_enabled, count_send, send_text
    from services.runtime import notify_recipient_policy as rp
    from services.runtime import run_summary
    from services.runtime.workflow_versions.runtime_load import definition_for_activity

    from . import notify_digest_send as nds
    from . import notify_once as no
    from . import notify_send as ns

    if on_failure not in (ns.ON_FAILURE_FAIL, ns.ON_FAILURE_REPORT):
        raise ValueError(f"NOTIFY_ON_FAILURE_INVALID: on_failure {on_failure!r}")
    report = on_failure == ns.ON_FAILURE_REPORT
    run_id = str(run.get("run_id") or ctx.get("run_id") or "")
    step_id = str(ctx.get("task_id") or ns.ACTIVITY)
    tenant_id = str(run.get("tenant_id") or "")
    workflow_id = str(run.get("workflow_id") or "")
    problems = digest_config_problems({"id": step_id, "config": config,
                                       "inputs": {"items": items}})
    if problems:
        raise ValueError("; ".join(problems))
    cfg = config[DIGEST_KEY]
    template = cfg.get(ONCE_KEY)
    keys = {"run_id": run_id, "step_id": step_id}
    once = {"tenant_id": tenant_id, "workflow_id": workflow_id}
    errors: dict[str, str] = {}  # failed ledger key → code (no PII)
    report_field = str(cfg.get(REPORT_FIELD) or "").strip()
    failed_rows: list[dict] = []  # ``report_field`` only: the rows NOT told, with the code

    def note_failed(rows: list[dict], code: str) -> None:
        if report_field:
            failed_rows.extend({report_field: row.get(report_field), "error": code}
                               for row in rows)

    def audit_failed(outcome: str, count: int) -> None:
        store.audit(event_type="notify.send.failed", run_id=run_id, tenant_id=tenant_id,
                    payload={"step_id": step_id, "channel": channel, "mode": DIGEST_KEY,
                             "outcome": outcome, "failed_count": count,
                             "on_failure": on_failure})

    # 1. rows → once keys → drop what was already told (AD-10) → group. Fails loud.
    entries = _entries(items, str(cfg["recipient_field"]))
    pairs: list[tuple[int, dict, str, str | None]] = []
    for i, item, email in entries:
        key = once_key_for(template, item) if template else None
        if template and key is None:
            errors[f"{step_id}#row{i}"] = ERR_ONCE_KEY_EMPTY
            note_failed([item], ERR_ONCE_KEY_EMPTY)
        else:
            pairs.append((i, item, email, key))
    if errors:
        audit_failed("once_key_empty", len(errors))
        if not report:
            raise ValueError(f"{ERR_ONCE_KEY_EMPTY}: {len(errors)} row(s) of step "
                             f"{step_id!r} have an empty once_key")
    dropped = dropped_ambiguous = 0  # rows told before / maybe told (``sending``)
    if template:
        candidates = list(dict.fromkeys(k for *_x, k in pairs if k is not None))
        told = await ns._with_retry("once read", lambda: no.already_sent(
            store, **once, once_keys=candidates), **keys)
        seen: set[str] = set()
        kept = []
        for entry in pairs:
            if told.get(str(entry[3])) == "sending":
                dropped_ambiguous += 1
            elif entry[3] in told or entry[3] in seen:
                dropped += 1
            else:
                seen.add(str(entry[3]))
                kept.append(entry)
        pairs = kept
    groups: dict[str, list[tuple[dict, str | None]]] = {}
    for _i, item, email, key in pairs:
        groups.setdefault(email, []).append((item, key))
    _check_max(groups, int(cfg.get("max_recipients", DEFAULT_MAX_RECIPIENTS)))

    def receipt(status: str, **extra: Any) -> dict:
        if report_field:
            extra["failed_rows"] = list(failed_rows)
        return ns._receipt(status, channel=channel, groups=len(groups), **extra)

    if not channel_enabled(tenant_id):
        count_send(channel, "disabled")
        store.audit(event_type="notify.send.skipped", run_id=run_id, tenant_id=tenant_id,
                    payload={"step_id": step_id, "channel": channel, "outcome": "disabled"})
        return receipt("skipped", recipients_count=0, refused_count=0)
    for previous, n in (("sent", dropped), ("sending", dropped_ambiguous)):
        if n:  # the ledger refused a re-send: metric ``duplicate`` (as the summary path)
            for _n in range(n):
                count_send(channel, "duplicate")
            store.audit(event_type="notify.send.duplicate", run_id=run_id,
                        tenant_id=tenant_id,
                        payload={"step_id": step_id, "mode": DIGEST_KEY,
                                 "ledger": "notify_once", "previous": previous,
                                 "rows_count": n})
    extra_dup = ({"duplicate_count": dropped, "ambiguous_count": dropped_ambiguous}
                 if dropped or dropped_ambiguous else {})
    if not groups and not errors:
        empty = ("ambiguous" if dropped_ambiguous else "already_sent" if dropped
                 else "skipped")
        return receipt(empty, recipients_count=0, refused_count=0, **extra_dup)

    # 2. policy + approval (governance), then every text rendered + length-checked.
    allowed: list[str] = []
    refused: list[str] = []
    if groups:
        owner = await ns._with_retry("owner", lambda: _owner_email(
            store, run, workflow_id=workflow_id, step_id=step_id), **keys)
        # Same policy input as the summary path: the run owner's domain is the tenant's.
        policy = rp.for_tenant(store, tenant_id, owner_emails=[owner] if owner else [])
        allowed, refused = policy.split(list(groups))
        if refused:
            for email in refused:
                note_failed([item for item, _key in groups[email]], ERR_RECIPIENT_REFUSED)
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
    link = (run_summary.portal_run_link(run_id, tenant_id)
            if cfg.get(RUN_LINK, True) else None)
    units: list[_Unit] = []
    too_long: list[_Unit] = []
    for unit in _units(step_id, groups, allowed, bool(cfg.get(PER_ITEM, False))):
        unit.text = render(cfg, unit.items, link)
        (too_long if len(unit.text) > _MAX_MESSAGE_LEN else units).append(unit)
    for unit in too_long:  # not sent, not cut; the others still go out (review I-2)
        code = f"{ERR_TOO_LONG}:{len(unit.text)}"
        errors[unit.lkey] = code
        note_failed(unit.items, code)
        await ns._with_retry("once record", lambda u=unit, c=code: nds.record_not_sendable(
            store, **once, once_keys=u.once_keys, run_id=run_id, step_id=step_id, error=c),
            **keys)
    if too_long:
        audit_failed("message_too_long", len(too_long))

    # 3. claim → send → settle, one message at a time; each phase ONE transaction over
    # both ledgers (``notify_digest_send``) — a fault never leaves a ``sending`` row.
    sent = dup = ambiguous = failed = 0
    for unit in units:
        lkeys = {"run_id": run_id, "step_id": unit.lkey}
        ledger = {**lkeys, "tenant_id": tenant_id, "channel": channel}
        held = await ns._with_retry("claim", lambda u=unit: nds.claim_message(
            store, run_id=run_id, lkey=u.lkey, tenant_id=tenant_id, channel=channel,
            workflow_id=workflow_id, once_keys=u.once_keys, step_id=step_id), **keys)
        if held is not None:  # this run's ledger (old behaviour: duplicate) or another
            ns._duplicate(store, **ledger, previous=held[1])  # run's once key
            if held[0] == nds.HELD_BY_ONCE and held[1] == "sending":
                ambiguous += 1
            else:
                dup += 1
            continue
        result = send_text([unit.email], unit.text, tenant_id=tenant_id, channel=channel,
                           trace_id=f"{run_id}:{unit.lkey}", bot_token=bot_token)
        status = ns._STATUS_BY_OUTCOME.get(result.outcome, "failed")
        row_status = "sending" if status == "ambiguous" else status
        error = None if status == "sent" else (result.error or result.outcome)
        await ns._with_retry("settle", lambda u=unit: nds.settle_message(
            store, run_id=run_id, lkey=u.lkey, tenant_id=tenant_id, workflow_id=workflow_id,
            once_keys=u.once_keys, status=row_status, message_id=result.message_id,
            error=error), **keys)
        store.audit(event_type=f"notify.send.{status}", run_id=run_id, tenant_id=tenant_id,
                    payload={"step_id": step_id, "channel": channel, "mode": DIGEST_KEY,
                             "outcome": result.outcome, "recipients_count": 1,
                             "items_count": len(unit.items), "trace_id": result.trace_id,
                             **({"on_failure": on_failure} if status == "failed" else {})})
        sent += status == "sent"
        ambiguous += status == "ambiguous"
        if status == "failed":
            failed += 1
            errors[unit.lkey] = f"NOTIFY_SEND_FAILED:{result.outcome}"
            note_failed(unit.items, errors[unit.lkey])
        # ``skipped`` (channel turned off mid-loop) counts as neither.
    if failed and not (report and ns._last_attempt()):
        extra = (f"; {len(too_long)} over-long message(s) not sent ({ERR_TOO_LONG})"
                 if too_long else "")
        raise RuntimeError(f"NOTIFY_SEND_FAILED: {failed} of {len(units)} digest "
                           f"recipients refused (retry re-sends only those){extra}")
    if too_long and not report:
        # Deterministic data error ⇒ ``ValueError`` (non-retryable in every notify retry
        # policy, ``workflow_step_policy``). Raised AFTER the loop, like
        # NOTIFY_SEND_FAILED: the others are already told, and a re-run would not re-send
        # them anyway (``notify_sends`` / ``notify_once`` hold them ``sent``).
        longest = max(len(u.text) for u in too_long)
        raise ValueError(f"{ERR_TOO_LONG}:{longest}: {len(too_long)} digest message(s) of "
                         f"step {step_id!r} over {_MAX_MESSAGE_LEN} characters not sent "
                         f"(not cut); {sent} other message(s) sent")
    amb_total = ambiguous + dropped_ambiguous
    counts = {"recipients_count": sent, "refused_count": len(refused),
              "duplicate_count": dup + dropped, "ambiguous_count": amb_total}
    if errors:  # only reachable with on_failure=report (rule 12: degrade-to-resolvable)
        count_send(channel, ns.OUTCOME_REPORTED)
        audit_failed(ns.OUTCOME_REPORTED, len(errors))
        logger.warning("notify_send digest: %d message(s) of step %s of run %s not sent — "
                       "reported, the run goes on (on_failure=report)", len(errors),
                       step_id, run_id)
        return receipt("partial" if sent or dup or dropped else "failed", **counts,
                       failed_keys=list(errors), errors=dict(errors))
    if sent == 0 and (dup or dropped) and not amb_total:
        status = "already_sent"
    elif sent and sent + dup == len(units) and not refused and not dropped_ambiguous:
        status = "sent"
    elif sent or dup:
        status = "partial"
    else:
        status = "ambiguous" if amb_total else "skipped"
    return receipt(status, **counts)


__all__ = ["DIGEST_KEY", "digest_config_problems", "group_items", "ledger_key",
           "once_key_for", "render", "run_digest"]
