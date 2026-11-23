"""A scheduled run that ended in a failure tells its owner over FPT Chat — once
(spec ``docs/specs/hr-07b-econtract-signing-reminder.html`` R-19, Design G-8).

Harness components: **Orchestration** (a run-end hook beside the summary hook in
``worker._with_run_summary``, on a worker thread AFTER the status write — never delays
or fails it), **Governance** (only the run owner is told; the tenant's FPT Chat switch is
honoured) and **Observability** (``agentos_notify_send_total`` via ``count_send``, one
``notify.run_failed_alert`` audit row carrying only the outcome).

Rules, in order:

1. Only a run whose STORED status is one of :data:`FAILED_STATUSES` (``store.set_run_status``
   never clobbers a terminal row, so the row — not the hook argument — is the truth).
2. Only a run the schedule started (``initiator == "scheduler"``) whose schedule declared
   ``notify_on`` with one of :data:`NOTIFY_TOKENS` (``"error"`` / ``"failure"`` are older
   spellings already in stored schedules). The run inputs carry ``notify_on`` from the
   schedule's ``default_inputs`` (``workflow.create_scheduled_run``); the Temporal-merged
   ``_inputs`` shape is read too.
3. Everything that can fail before the send runs BEFORE the claim (``notify_send`` rule 3):
   the channel switch, the owner's address, the text.
4. The recipient is ``run_owner(run, workflow)`` and its address is resolved exactly as
   ``notify_send`` does it (stored owner row → Keycloak, outside the transaction), through
   ``notify_digest._owner_email`` — not re-implemented here.
5. Once per run: the ``notify_sends`` row ``(run_id, STEP_ID)``, claimed / settled with
   ``notify_send._claim`` / ``_settle`` (same at-most-once semantics: ``sent`` / ``sending``
   ⇒ never sent again).
6. The text is code-owned (:func:`message`): workflow name, firing time in the schedule's
   zone, status, the leading error CODE of ``runs.error`` (never table data; contact data
   masked; ≤ :data:`MAX_REASON_CHARS`), the Portal run link.
7. :func:`run_end_hook` never raises. A fault is logged with the exception TYPE only (no
   message, no traceback — they may carry an address) and counted ``error``.
8. A run the stale-run reaper fails never passes the worker's activity: the reaper's caller
   hands the reaped ids to :func:`alert_reaped` (background threads). A run a PERSON ended
   (cancel route, handoff supersede) is not alerted — someone already acted on it.

Generic: no workflow, pack or use case is named here.
"""
from __future__ import annotations

import json
import logging
import re
import threading
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

logger = logging.getLogger("agentos.runtime.run_failure_alert")

FAILED_STATUSES: tuple[str, ...] = ("failed", "partially_failed", "cancelled")
NOTIFY_TOKENS: frozenset[str] = frozenset({"failed", "error", "failure"})
#: The ``notify_sends.step_id`` of the alert (a platform step: ``_`` prefix, no DAG node).
STEP_ID = "_run_failed_alert"
SCHEDULER_INITIATOR = "scheduler"
CHANNEL = "fptchat"
AUDIT_EVENT = "notify.run_failed_alert"
MAX_REASON_CHARS = 300
#: Code-owned status words of the message (an unknown status is shown as-is).
STATUS_LABELS = {"failed": "thất bại", "partially_failed": "lỗi một phần",
                 "cancelled": "bị huỷ"}
NO_REASON = "chưa có mã lỗi"
MASKED = "[ẩn]"
#: ``send_text`` outcome → the ledger status (anything else is a definite refusal).
_STATUS_BY_OUTCOME = {"sent": "sent", "disabled": "skipped", "ambiguous": "sending"}
#: The FIRST segment of ``"TYPE: CODE: message"`` may be an exception type (``ValueError``)
#: or an UPPER_SNAKE code; every later kept segment must be UPPER_SNAKE. A lowercase or
#: dotted word (a username such as ``nguyen.van.a``, ``https``) is prose, never a code.
_TYPE = re.compile(r"[A-Z][A-Za-z0-9]{0,63}\Z")
_UPPER_CODE = re.compile(r"[A-Z][A-Z0-9_]{1,63}\Z")
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_LONG_NUMBER = re.compile(r"\+?\d[\d .-]{7,}\d")
#: A credential-shaped run (``ghp_…``, a JWT, an access key id): ≥ 20 token characters
#: mixing letters and digits. An UPPER_SNAKE code with ``_`` or a ``…Error`` type is not one.
_TOKEN_RUN = re.compile(r"[A-Za-z0-9_.+/=~-]{20,}")
_HAS_DIGIT = re.compile(r"\d")
_HAS_LETTER = re.compile(r"[A-Za-z]")
#: A dotted identifier (``nguyen.van.a``, a host name): a login or an address, never prose.
_DOTTED = re.compile(r"\b[A-Za-z][A-Za-z0-9_-]*(?:\.[A-Za-z0-9_-]+)+")


def _run_inputs(run: dict) -> dict:
    raw = run.get("inputs")
    if not isinstance(raw, dict):
        raw = run.get("inputs_json")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raw = None
    return raw if isinstance(raw, dict) else {}


def _notify_on(inputs: dict) -> set[str]:
    nested = inputs.get("_inputs") if isinstance(inputs.get("_inputs"), dict) else {}
    out: set[str] = set()
    for raw in (inputs.get("notify_on"), nested.get("notify_on")):
        values = [raw] if isinstance(raw, str) else raw if isinstance(raw, (list, tuple)) else []
        out.update(v.strip().lower() for v in values if isinstance(v, str))
    return out


def wants_alert(run: dict) -> bool:
    """Rule 2: a scheduler-started run whose schedule asked to hear about failures."""
    if str(run.get("initiator") or "").strip() != SCHEDULER_INITIATOR:
        return False
    return bool(_notify_on(_run_inputs(run)) & NOTIFY_TOKENS)


def _token_shaped(text: str) -> bool:
    if not (_HAS_DIGIT.search(text) and _HAS_LETTER.search(text)):
        return False
    if text.endswith(("Error", "Exception")):
        return False
    return not (_UPPER_CODE.match(text) and "_" in text)


def _mask(text: str) -> str:
    """Contact data, dotted logins and credential-shaped runs ⇒ MASKED (every branch of
    :func:`_reason`)."""
    text = _DOTTED.sub(MASKED, _LONG_NUMBER.sub(MASKED, _EMAIL.sub(MASKED, text)))
    return _TOKEN_RUN.sub(lambda m: MASKED if _token_shaped(m.group(0)) else m.group(0), text)


def _codes(line: str) -> list[str]:
    """The leading code segments of ``line`` (see :data:`_TYPE` / :data:`_UPPER_CODE`)."""
    codes: list[str] = []
    for part in (p.strip() for p in line.split(":")):
        shaped = _UPPER_CODE.match(part) or (not codes and _TYPE.match(part))
        if not shaped or _token_shaped(part):
            break
        codes.append(part)
    return codes


def _reason(error: str | None) -> str:
    """The leading error code of ``runs.error`` (``"ValueError: NOTIFY_X"``); an error with
    no code prefix is its first line. Either way contact data and credential-shaped runs are
    masked and internal addresses / credentials scrubbed (``run_recap_facts.scrub_error``),
    cut to MAX_REASON_CHARS."""
    from .ai.run_recap_facts import scrub_error

    line = next((ln.strip() for ln in str(error or "").splitlines() if ln.strip()), "")
    codes = _codes(line)
    text = ": ".join(codes) if codes else line
    return scrub_error(_mask(text), MAX_REASON_CHARS) or NO_REASON


def message(*, workflow_name: str, started_local: datetime, status: str,
            error: str | None, link: str) -> str:
    """The code-owned alert text (spec G-8)."""
    label = STATUS_LABELS.get(status, status)
    return (f"Lịch chạy «{workflow_name}» lúc {started_local:%H:%M %d/%m} bị lỗi ({label}): "
            f"{_reason(error)}. Anh chị xem chi tiết: {link}")


def _started_local(store: Any, run: dict, inputs: dict) -> datetime:
    """The firing time in the schedule's zone: the run's frozen ``_param_clock`` (stamped
    by ``create_scheduled_run`` in the schedule zone), else ``started_at`` in
    ``run_param_check.schedule_zone`` → the tenant's zone (``tenant_timezone``)."""
    from . import run_param_check as rpc

    if rpc.PARAM_CLOCK_KEY in inputs:
        try:
            at, zone = rpc.clock_of(inputs)
            if at is not None:
                return at.astimezone(ZoneInfo(zone))
        except rpc.ParamClockInvalid:
            logger.warning("run failure alert: malformed run clock (run=%s)", run.get("run_id"))
    started = run.get("started_at")
    if isinstance(started, str):
        started = datetime.fromisoformat(started)
    if not isinstance(started, datetime):
        started = datetime.now(timezone.utc)
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    tenant_id = str(run.get("tenant_id") or "")
    try:
        zone = rpc.schedule_zone(store, str(run.get("workflow_id") or ""), tenant_id)
    except Exception:  # noqa: BLE001 — a bad stored zone / DB fault: the tenant's zone
        from services.api import config as api_config

        zone = api_config.tenant_timezone(tenant_id)
    return started.astimezone(ZoneInfo(zone))


def _store() -> Any:
    from .store import Store

    return Store()


def _audit(store: Any, run: dict, outcome: str) -> None:
    store.audit(event_type=AUDIT_EVENT, run_id=str(run.get("run_id") or ""),
                tenant_id=str(run.get("tenant_id") or ""), payload={"outcome": outcome})


def _duplicate(store: Any, run: dict) -> str:
    from services.notifications.service import count_send

    count_send(CHANNEL, "duplicate")
    _audit(store, run, "duplicate")
    return "duplicate"


def _prepare(store: Any, run: dict) -> dict[str, Any]:
    """Rule 3 — the plan, before the claim: ``{"skip": outcome, "status", "error"}`` (a
    decided non-send) or ``{"email", "text"}``. Raises on a DB fault."""
    from services.notifications.service import channel_enabled

    from .activities import notify_digest as nd
    from .activities import notify_send as ns
    from .run_summary import portal_run_link

    run_id = str(run.get("run_id") or "")
    tenant_id = str(run.get("tenant_id") or "")
    workflow_id = str(run.get("workflow_id") or "")
    if not channel_enabled(tenant_id):  # a config decision, audited — not a failure
        return {"skip": "disabled", "status": "skipped", "error": "channel_disabled"}
    try:
        email = nd._owner_email(store, run, workflow_id=workflow_id,  # noqa: SLF001
                                step_id=STEP_ID)
    except ns.NotifyDirectoryUnavailable:
        return {"skip": "directory_unavailable", "status": "failed",
                "error": "directory_unavailable"}
    if not email:
        return {"skip": "no_recipient", "status": "failed", "error": "no_recipient"}
    text = message(workflow_name=str(run.get("workflow_name") or workflow_id),
                   started_local=_started_local(store, run, _run_inputs(run)),
                   status=str(run.get("status")), error=run.get("error"),
                   link=portal_run_link(run_id, tenant_id))
    return {"email": email, "text": text}


def alert(run_id: str, *, store: Any | None = None) -> str | None:
    """Send the alert of ``run_id`` when rules 1–2 hold → the outcome (``sent``,
    ``duplicate``, ``disabled``, ``no_recipient``, ``directory_unavailable``, a
    ``send_text`` outcome), else ``None``. Raises on a DB fault (the hook catches)."""
    from services.notifications import service

    from .activities import notify_send as ns

    store = store if store is not None else _store()
    run = store.get_run(run_id)
    if not run or str(run.get("status") or "") not in FAILED_STATUSES or not wants_alert(run):
        return None
    tenant_id = str(run.get("tenant_id") or "")
    keys = {"run_id": run_id, "step_id": STEP_ID}
    if ns._ledger_status(store, **keys) in ("sent", "sending"):  # noqa: SLF001 — skip the lookups
        return _duplicate(store, run)
    plan = _prepare(store, run)
    previous = ns._claim(store, **keys, tenant_id=tenant_id, channel=CHANNEL)  # noqa: SLF001
    if previous in ("sent", "sending"):  # rule 5: at most once (claimed meanwhile)
        return _duplicate(store, run)
    if "skip" in plan:  # a decided non-send: the row says why, audit + metric count it
        ns._settle(store, **keys, status=plan["status"], count=0,  # noqa: SLF001
                   message_id=None, error=plan["error"])
        service.count_send(CHANNEL, plan["skip"])
        _audit(store, run, plan["skip"])
        if plan["skip"] != "disabled":
            logger.warning("run failure alert: %s (run=%s) — the owner is not told",
                           plan["skip"], run_id)
        return plan["skip"]
    email, text = plan["email"], plan["text"]
    result = service.send_text([email], text, tenant_id=tenant_id, channel=CHANNEL,
                               trace_id=f"{run_id}:{STEP_ID}")  # counts its own metric
    status = _STATUS_BY_OUTCOME.get(result.outcome, "failed")
    ns._settle(store, **keys, status=status, count=1, message_id=result.message_id,  # noqa: SLF001
               error=None if status == "sent" else (result.error or result.outcome))
    _audit(store, run, result.outcome)
    return result.outcome


def run_end_hook(run_id: str) -> None:
    """Thread body of the worker's run-end hook: :func:`alert`, never raising — the run's
    status is already written; a miss is logged (type only) and counted, not retried."""
    try:
        alert(run_id)
    except Exception as exc:  # noqa: BLE001 — best-effort hook; the run row stays the truth
        from services.notifications.service import count_send

        from .log_redaction import redacted_cause

        count_send(CHANNEL, "error")
        logger.warning("run failure alert hook failed (run=%s): %s", run_id,
                       redacted_cause(exc))


#: Background threads of :func:`alert_reaped` (bounded: a sweep can reap many runs at once).
_REAPED_POOL_WORKERS = 2
_reaped_pool: ThreadPoolExecutor | None = None
_reaped_pool_lock = threading.Lock()


def _reaped_executor() -> ThreadPoolExecutor:
    global _reaped_pool
    with _reaped_pool_lock:
        if _reaped_pool is None:
            _reaped_pool = ThreadPoolExecutor(max_workers=_REAPED_POOL_WORKERS,
                                              thread_name_prefix="run-failure-alert")
        return _reaped_pool


def alert_reaped(run_ids: Iterable[str] | None) -> int:
    """Spec G-8: the stale-run reaper (``Store.reap_stale_runs``) writes ``failed`` around
    the worker's ``set_run_status`` activity, so its CALLER hands each reaped run id here.
    Each :func:`run_end_hook` is scheduled on a background thread — the sweep never waits
    for a lookup or a send — and nothing here raises. → the number scheduled."""
    scheduled = 0
    for run_id in list(run_ids or ()):
        try:
            _reaped_executor().submit(run_end_hook, str(run_id))
            scheduled += 1
        except Exception as exc:  # noqa: BLE001 — e.g. the pool is shut down at exit
            from .log_redaction import redacted_cause

            logger.warning("run failure alert not scheduled (run=%s): %s", run_id,
                           redacted_cause(exc))
    return scheduled


__all__ = ["FAILED_STATUSES", "MAX_REASON_CHARS", "NOTIFY_TOKENS", "STEP_ID", "alert",
           "alert_reaped", "message", "run_end_hook", "wants_alert"]
