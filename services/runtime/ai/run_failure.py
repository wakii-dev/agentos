"""Where and why a run failed, in words (#3345).

One wording for every place that speaks about a failed run: the live card of a chat
(``chat_stream``), the message kept in the transcript (``chat_run_followup.compose``) and the
run panel of Cowork (``GET /runs/{run_id}/activity``). The reason goes through the one rule
of what may be quoted (``chat_run_chain.safe_failure_reason``)."""
from __future__ import annotations

from typing import Any, Iterable, Mapping

from ..devices.step_words import base_step, run_step_names
from .chat_run_chain import GENERIC_FAILURE, safe_failure_reason, without_error_type


def failed_step(run: Mapping[str, Any], steps: Iterable[Mapping[str, Any]]) -> str | None:
    """The step whose error IS the run's. A run may also hold failed steps it went past
    (``on_item_error: collect``): those are never named, so ``None`` when no error is the
    same or two steps have the same one."""
    ended_by = without_error_type(run.get("error"))
    found = {base_step(row.get("step_id")) for row in steps or ()
             if row.get("status") == "failed" and ended_by
             and without_error_type(row.get("error")) == ended_by}
    return found.pop() if len(found) == 1 else None


def failure_sentence(run: Mapping[str, Any], steps: Iterable[Mapping[str, Any]],
                     names: Mapping[str, str], *, reason: str | None = None) -> str:
    """"Dừng ở bước «…». Lý do: …" of a FAILED run; each half only when it is known, ``""``
    when neither is. ``reason`` = a reason the caller already holds (a hand-off's)."""
    if str(run.get("status") or "") != "failed":
        return ""
    if reason is None:
        own = safe_failure_reason(run)
        reason = "" if own == GENERIC_FAILURE else own
    name = names.get(failed_step(run, steps) or "")
    return " ".join(part for part in (
        f"Dừng ở bước «{name}»." if name else "", f"Lý do: {reason}" if reason else "") if part)


def read_failure_sentence(store: Any, run: Mapping[str, Any]) -> str:
    """:func:`failure_sentence` of a stored run."""
    if str(run.get("status") or "") != "failed":
        return ""
    run_id = str(run["run_id"])
    with store._conn() as connection:  # not ``list_steps``: that loads every step's outputs
        steps = [dict(r) for r in store._fetchall(
            connection, "SELECT step_id, status, error FROM run_steps WHERE run_id = ? "
                        "AND status = 'failed' ORDER BY id", (run_id,))]
        names = run_step_names(store, connection, run_id, str(run.get("workflow_version_id") or ""))
    return failure_sentence(run, steps, names)


__all__ = ["failed_step", "failure_sentence", "read_failure_sentence"]
