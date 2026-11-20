"""A run's variables on the in-process (dev) :class:`~services.runtime.executor.Executor`.

Parity with the Temporal body (``workflow.py``): the run's inputs, the engine keys, then every
declared input through the ONE seeding rule (``run_vars.seed_declared_inputs``, spec
ams-inc-08-1-aegis R-16) — with a relative-date default resolved on today's date in the
default schedule zone (GitLab #2128). Kept out of ``executor.py`` (size ratchet, like
``executor_handoff``).
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from .run_vars import seed_declared_inputs

logger = logging.getLogger("agentos.runtime.executor_vars")


def start_vars(inputs: dict, run_id: str, initiator: str | None,
               declared: Any) -> tuple[dict[str, Any], str | None]:
    """``(vars, None)``, or ``({}, reason)`` when a declared default cannot be applied (a bad
    relative-date token, a malformed ``_param_clock``): the caller ends the run ``failed`` with
    the reason — no step runs on a guessed date."""
    vars_: dict[str, Any] = dict(inputs)
    vars_["run_id"] = run_id
    vars_["initiator"] = initiator
    try:
        return seed_declared_inputs(vars_, declared, now=datetime.now(timezone.utc)), None
    except ValueError as exc:
        logger.warning("Run %s: a declared input's default cannot be applied: %s", run_id, exc)
        return {}, str(exc)
