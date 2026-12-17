"""BYOT runner identity — WHO a run acts for, and what to do when they have no session.

Harness component (rules.md §0): **Security** (the identity a credential read is
judged against) + **Validation/Governance** (the fail-resolvable outcome when the
identity has nothing to present). Spec: ``docs/specs/v3-teach-byot.html`` O-5.

The gap this closes
===================
``session_worker_binding`` binds a SESSION to a fetch WORKER. Fetch workers are
global (shared by every chain and every person), so the binding answers "may this
worker use a session" and never "may THIS run use THAT person's session". Person B
could therefore start the same taught process and replay person A's portal login.

Only the run knows who it is for, so the run has to say it: every service-principal
session read now carries ``on_behalf_of``, and
:meth:`services.runtime.session_vault.SessionVault.get` refuses the read when it
does not match the session's owner (``RUNNER_NOT_OWNER_REASON``).

This module owns the two halves the runtime needs:

* :func:`resolve_run_actor` — read that identity out of the activity ctx, the same
  way ``live_fetch._resolve_run_chain`` reads the chain (one helper, both ctx
  shapes: in-process executor and the Temporal worker's nested ``_inputs``).
* :func:`raise_awaiting_login` — the honest end state when the person has no live
  session of their own: a DETERMINISTIC, non-retryable step failure carrying the
  code ``awaiting_login`` plus WHERE to log in. Never a fallback to somebody
  else's session.

Lazy imports are load-bearing: ``operations.base`` pulls in pandas, which the
Temporal workflow sandbox rejects, so the error type is imported inside the
function (the proven pattern in ``activities/live_fetch._read_session_state``).
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger("agentos.runtime.session_runner_gate")

#: Run-input key holding an EXPLICIT "this run acts for" identity. Written by the
#: scheduled path (the schedule's creator); absent on the manual path, which
#: already carries ``initiator``.
RUN_ACTOR_INPUT_KEY = "_on_behalf_of"

#: Run-input key naming the door that started the run (``{"kind": "ticket" | "chat", …}``):
#: stamped by the ticket poll (``triggers/ticket_poll``) and the chat start
#: (``intent/dispatch.start_run``) — never by a caller (#2201: a workflow branches on it).
TRIGGER_INPUT_KEY = "_trigger"

#: Run-input keys only the SERVER writes: the BYOT actor above, the Temporal nesting that
#: :func:`_from_inputs` also reads, the run-start session wiring, the hand-off stamp and
#: the trigger stamp. ``POST /runs`` drops a caller's value (``build_run_inputs``) — a
#: caller naming ``_on_behalf_of`` would otherwise read THAT person's login (O-5), one
#: naming ``_trigger`` would pass for a chat / scanned run.
#: Run-input key holding the company employee code (``employee_code`` claim, brokered from
#: the company SSO by the realm's IdP mapper) of the PERSON who started the run — e.g. the
#: creator's code a document name starts with (spec hr-07-fptshop AD-22). Stamped by the two
#: human doors (``POST /runs``, chat ``intent/dispatch.start_run``) through
#: :func:`initiator_identity_inputs`; absent when the login carries no code (local account,
#: scheduler, hand-off child), so a workflow reading it must fail loud on an empty value.
INITIATOR_EMPLOYEE_CODE_INPUT_KEY = "_initiator_employee_code"

#: Run-input key naming the run a re-run was started from (spec run-rerun D-7): stamped by
#: ``POST /runs`` when ``rerun_of`` is set — the only link between the two runs besides the
#: ``run.rerun_requested`` audit; never ``parent_run_id`` (that column is the ticket chain).
RERUN_OF_INPUT_KEY = "_rerun_of"

#: Run-input key naming the machine the run was started from (#3325, ``devices/origin``):
#: the two doors stamp it after finding that machine among the starter's own.
ORIGIN_DEVICE_INPUT_KEY = "_origin_device"

SERVER_OWNED_RUN_INPUT_KEYS = frozenset({
    RUN_ACTOR_INPUT_KEY, "_inputs", "_run_chain", "_session_worker_map", "_handoff",
    TRIGGER_INPUT_KEY, INITIATOR_EMPLOYEE_CODE_INPUT_KEY, RERUN_OF_INPUT_KEY,
    ORIGIN_DEVICE_INPUT_KEY})


def initiator_identity_inputs(principal: Any) -> dict[str, str]:
    """The server-owned identity keys of the person starting a run: ``{}`` when the
    principal carries no employee code (never a guessed or empty value)."""
    code = str(getattr(principal, "employee_code", "") or "").strip()
    return {INITIATOR_EMPLOYEE_CODE_INPUT_KEY: code} if code else {}

#: ``ScheduledRunWorkflow`` stamps this literal as ``initiator`` — it is a machine
#: marker, not a person, so it must never be used as the BYOT identity (that would
#: compare a session owner against the string "scheduler" and always deny, or worse,
#: be special-cased into a bypass).
SCHEDULER_INITIATOR = "scheduler"

#: Fail-resolvable code for "the person this run acts for has no usable login
#: session". Bounded vocabulary: the UI/Cowork switch on this, never on a sentence.
AWAITING_LOGIN_CODE = "awaiting_login"

#: Class NAME of the exception :func:`raise_awaiting_login` raises. This string — not
#: the code above — is what survives the Temporal activity boundary (the SDK records
#: ``ApplicationError.type = type(exc).__name__``), so it is the workflow body's only
#: reliable "park this shift" marker. Kept here next to the raiser so the two cannot
#: drift; ``test_tb_byot_awaiting_login`` pins name ≡ constant.
AWAITING_LOGIN_TYPE = "AwaitingLoginError"

#: The API's error code for the vault's runner-ownership refusal (what the runtime
#: sees on the wire when it asked for a session that belongs to somebody else).
NOT_OWNED_ERROR = "SESSION_NOT_OWNED_BY_RUNNER"


def _from_inputs(ctx: dict, name: str) -> Any:
    """``inputs[name]`` on either ctx shape.

    In-process executor: ``ctx["inputs"]`` IS the run inputs. Temporal worker:
    ``ctx["inputs"]`` is the merged step payload and the run inputs are nested under
    ``_inputs``. Mirrors ``live_fetch._resolve_run_chain`` exactly — same traversal,
    so a value reachable for the chain is reachable for the actor.
    """
    inputs = ctx.get("inputs") or {}
    direct = inputs.get(name)
    if direct:
        return direct
    nested = inputs.get("_inputs")
    if isinstance(nested, dict):
        return nested.get(name)
    return None


def _person(value: Any) -> str | None:
    """``value`` as a person's subject, or ``None`` for a machine marker/blank."""
    text = str(value or "").strip()
    if not text or text == SCHEDULER_INITIATOR:
        return None
    return text


def resolve_run_actor(ctx: dict) -> str | None:
    """The person this run acts for, or ``None`` when the run does not name one.

    Order: the explicit stamp (``_on_behalf_of`` — the scheduled path writes the
    schedule's creator) wins over ``initiator`` (the manual path: ``routes_runs``
    sets it to the confirming user). ``None`` is a legitimate answer and the caller
    MUST treat it as "cannot read anyone's session" — it is never widened to "read
    whatever is bound", which is the gap this module exists to close.
    """
    return (_person(_from_inputs(ctx, RUN_ACTOR_INPUT_KEY))
            or _person(_from_inputs(ctx, "initiator")))


def schedule_run_actor(store: Any, workflow_def_id: str) -> str | None:
    """The person a CRON firing acts for: the schedule's creator.

    O-5 ("lịch chạy dùng quyền người đặt lịch"): a scheduled run has no human at
    fire time, so its BYOT identity is whoever armed the schedule —
    ``workflow_schedules.created_by``, falling back to the workflow owner
    (``owner_sub``, else ``created_by``) for a legacy schedule row that never recorded
    one. ONE runner rule with the pre-firing probe (``session_probe.RUNNER_SQL``, review
    PE R-2): the machine probed before a firing is the machine of the person it acts for.

    Best-effort by design: a lookup failure returns ``None``, which makes the fetch
    step fail loud with :data:`AWAITING_LOGIN_CODE` rather than aborting the run row
    (the same posture ``create_scheduled_run`` already takes for the service-session
    resolve). It can NOT degrade into "use any bound session" — the vault refuses a
    read with no ``on_behalf_of``.
    """
    from .devices.session_probe import workflow_runner

    try:
        with store._conn() as conn:  # noqa: SLF001 - runtime store boundary
            runner = workflow_runner(store, conn, tenant_id=None, workflow_id=workflow_def_id)
    except Exception as exc:  # noqa: BLE001 - see docstring: fail-loud happens downstream
        logger.warning("schedule actor lookup failed (wf=%s): %s", workflow_def_id, exc)
        return None
    return _person(runner)


def stamp_schedule_actor(store: Any, workflow_def_id: str, run_inputs: dict) -> dict:
    """Stamp the schedule creator into ``run_inputs`` as the run's BYOT identity.

    The ONE line ``create_scheduled_run`` calls (``workflow.py`` is at its size
    ceiling, so the logic lives here and that module only wires it). Mutates and
    returns ``run_inputs`` so the call site stays a single statement. A schedule with
    no resolvable creator is left unstamped — the fetch step then fails loud.
    """
    actor = schedule_run_actor(store, workflow_def_id)
    if actor:
        run_inputs[RUN_ACTOR_INPUT_KEY] = actor
    return run_inputs


def session_unavailable_result(job_id: str, exc: Any) -> dict:
    """``BrowserWorker._handle`` result for a bound session it could not read.

    One mapper so the job dict and :class:`RuntimeSessionError`'s hint fields cannot
    drift apart. ``error`` keeps the literal ``"session unavailable"`` the activity
    already matches on (``recording_fetch``), and the extra keys carry the BYOT
    resolution so the step can fail as :data:`AWAITING_LOGIN_CODE` naming the portal
    instead of a generic "replay failed".
    """
    return {
        "job_id": job_id, "ok": False, "mode": "recording",
        "error": "session unavailable", "code": getattr(exc, "code", "UNKNOWN"),
        "resolution_code": getattr(exc, "resolution_code", None),
        "source_system": getattr(exc, "source_system", None),
        "target_url": getattr(exc, "target_url", None),
    }


def awaiting_login_detail(vault: Any, session_key: str, tenant_id: str,
                          message: str) -> dict:
    """The API's 403 body for a refused BYOT read: the code + WHERE to log in.

    Reads the session's own ``source_system`` / ``target_url`` so the runtime can
    raise a resolvable :data:`AWAITING_LOGIN_CODE` step failure naming the portal
    the person must authenticate to. Best-effort: a metadata miss just omits the
    hint — the refusal itself has already happened and is never softened.
    """
    source_system = target_url = None
    try:
        meta = vault._read_meta(session_key, tenant_id=tenant_id)  # noqa: SLF001
        if meta:
            source_system = meta.get("source_system")
            target_url = meta.get("target_url")
    except Exception as exc:  # noqa: BLE001 - a hint is a nicety; never mask the 403
        logger.warning("awaiting-login hint lookup failed (key=%s): %s", session_key, exc)
    return {"error": NOT_OWNED_ERROR, "code": AWAITING_LOGIN_CODE, "message": message,
            "source_system": source_system, "target_url": target_url}


def awaiting_login_message(
    *, on_behalf_of: str | None, source_system: str | None, target_url: str | None,
) -> str:
    """The step's honest, actionable Vietnamese error text.

    Names the system and the address to log in to, because that is the whole point
    of a resolvable failure: the person can fix it without asking anyone what broke.
    """
    who = on_behalf_of or "người chạy quy trình"
    where = source_system or "hệ thống nguồn"
    at = f" ({target_url})" if target_url else ""
    return (
        f"Cần đăng nhập lại: {who} chưa có phiên đăng nhập còn hiệu lực cho "
        f"{where}{at}. Ca làm dừng tại đây — hãy đăng nhập hệ thống đó trong Portal "
        f"hoặc Cowork rồi chạy lại. Quy trình KHÔNG dùng phiên của người khác."
    )


def awaiting_login_log_message(*, source_system: str | None, target_url: str | None) -> str:
    """The NAME-FREE text ``str(AwaitingLoginError)`` carries (#2327 H-27).

    Temporal logs that string and ships it across the activity boundary, so it names only
    the system and the address; the person is reached through the inbox task the park
    wrote (the log line carries the run / task ids). The person's own words, name included,
    stay :func:`awaiting_login_message` / the caller's ``message``.
    """
    where = source_system or "hệ thống nguồn"
    at = f" ({target_url})" if target_url else ""
    return (
        f"Cần người chạy quy trình thao tác trên {where}{at} (đăng nhập lại hoặc đăng ký "
        f"khoá truy cập) rồi ca làm chạy tiếp — việc cần làm đã gửi vào Hộp việc của người đó."
    )


def raise_awaiting_login(
    *, on_behalf_of: str | None, source_system: str | None = None,
    target_url: str | None = None, worker_id: str | None = None,
    recording_id: str | None = None, op_id: str | None = None,
    session_key: str | None = None, message: str | None = None,
) -> None:
    """Fail the step as RESOLVABLE with code :data:`AWAITING_LOGIN_CODE`.

    ``message`` replaces the login sentence when the one action is not a portal login
    (spec mcp-aegis-jira-confluence R-11: register a personal access token) — same
    type, same park/resume mechanics, only the instruction differs.

    Raises :class:`~services.runtime.operations.base.AwaitingLoginError`
    (⊂ ``SessionNotBoundError`` ⊂ ``OperationError``), which
    ``workflow._is_deterministic_spec_error`` already marks ``non_retryable`` — so
    the step surfaces in seconds with a fixable message instead of retry-storming for
    minutes on a condition no retry can change (the WAIT is the workflow's job, not
    the retry policy's). Its own class name is what crosses the Temporal boundary
    (``ApplicationError.type``), which is how the deterministic workflow body tells
    "park this shift and wait for the login" apart from any other session failure —
    see ``session_resume.is_awaiting_login_failure``.

    This function raises ONLY. The resolvable half (the "Cần đăng nhập <hệ thống>"
    inbox task + the ``awaiting_login`` run status) is DB work and therefore belongs
    to the activity side: call ``session_resume.park_and_raise_awaiting_login``, which
    parks FIRST and then delegates here, so a shift can never be left failed without
    a notice telling its person what to do. The extra attributes
    (``code`` / ``source_system`` / ``target_url`` / ``on_behalf_of`` /
    ``session_key``) ride on the exception so the run page and Cowork can render the
    "log in to <system>" call-to-action without parsing the message.
    """
    from services.runtime.operations.base import AwaitingLoginError

    exc = AwaitingLoginError(
        awaiting_login_log_message(source_system=source_system, target_url=target_url),
        user_message=message or awaiting_login_message(on_behalf_of=on_behalf_of,
                                                       source_system=source_system,
                                                       target_url=target_url),
        op_id=op_id, worker_id=worker_id, recording_id=recording_id,
        on_behalf_of=on_behalf_of,
    )
    exc.code = AWAITING_LOGIN_CODE
    exc.source_system = source_system
    exc.target_url = target_url
    exc.session_key = session_key
    raise exc


def is_awaiting_login(exc: BaseException) -> bool:
    """True when ``exc`` is the resolvable "needs a login" failure."""
    return getattr(exc, "code", None) == AWAITING_LOGIN_CODE


__all__ = [
    "AWAITING_LOGIN_CODE",
    "AWAITING_LOGIN_TYPE",
    "INITIATOR_EMPLOYEE_CODE_INPUT_KEY",
    "NOT_OWNED_ERROR",
    "RERUN_OF_INPUT_KEY",
    "RUN_ACTOR_INPUT_KEY",
    "SCHEDULER_INITIATOR",
    "ORIGIN_DEVICE_INPUT_KEY",
    "SERVER_OWNED_RUN_INPUT_KEYS",
    "TRIGGER_INPUT_KEY",
    "awaiting_login_detail",
    "awaiting_login_message",
    "initiator_identity_inputs",
    "is_awaiting_login",
    "awaiting_login_log_message",
    "raise_awaiting_login",
    "resolve_run_actor",
    "schedule_run_actor",
    "stamp_schedule_actor",
]
