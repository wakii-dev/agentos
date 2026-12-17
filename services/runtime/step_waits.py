"""A step that waits for a person, as the worker tells Temporal of it (#3349).

A wait ends the attempt with an exception, and looks like a failure everywhere: in the step's
row, in the worker's log, in the interval of the retry policy. It is none. The exception says
so itself (``is_wait``, ``retry_in_s`` — ``activities/_edge_outcome.EdgeStepWaiting``)."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from temporalio import activity
from temporalio.exceptions import ApplicationError, ApplicationErrorCategory


def may_let_go() -> bool:
    """Attempts at this step are not counted, so a wait may end one at any time. A step that
    was scheduled with a limit keeps it, also after a deploy that changed the policy."""
    if not activity.in_activity():
        return False
    policy = activity.info().retry_policy
    return policy is not None and not policy.maximum_attempts


def _last_attempt() -> bool:
    """The step's retry policy allows no attempt after this one: then the wait IS its end."""
    info = activity.info()
    limit = info.retry_policy.maximum_attempts if info.retry_policy else 0
    return bool(limit) and info.attempt >= limit


def as_wait(exc: BaseException) -> ApplicationError | None:
    """The error to raise for a wait; ``None`` when ``exc`` is a failure (or nobody will try
    again). Same type, so the retry policy reads it as before; tried again when the wait says,
    unless attempts are counted; BENIGN, or every look of a long wait is logged as a failed
    activity with its trace."""
    if not getattr(exc, "is_wait", False) or not activity.in_activity() or _last_attempt():
        return None
    return ApplicationError(
        str(exc), type=type(exc).__name__, category=ApplicationErrorCategory.BENIGN,
        next_retry_delay=timedelta(seconds=exc.retry_in_s) if may_let_go() else None)


def row_goes_on(store: Any, sid: int | None) -> None:
    """The step's row of a wait says "running", also when an attempt before failed."""
    if sid is None:
        return
    with store._conn() as connection:
        store._exec(connection, "UPDATE run_steps SET status = 'running', error = NULL, "
                                "finished_at = NULL WHERE id = ? AND status = 'failed'", (sid,))


__all__ = ["as_wait", "may_let_go", "row_goes_on"]
