"""The wall clock of a step on the offline golden engine (``_golden_fake_engine``, #3343).

The ``clock_now`` op (spec jira-transition-start-date R-3) is the ONE operation that reads the
system time when a step runs (``operations/clock_now.system_now``); a golden whose writes carry
"the day of the transition" (W1-02 Start Date) is deterministic only when that instant is fixed.
A golden names it as DATA in ``golden_config.system_now`` (ISO-8601 WITH its offset); the engine
threads it through the run's interpreter ``extra`` (:func:`fixed_now`) and, while a skill step
runs, :func:`wall_clock` answers that instant from ``clock_now.system_now`` — the op itself still
runs (zone, columns, one row). No ``system_now`` ⇒ the real clock, as before. The frozen RUN clock
(``golden_config.clock``, #2457) is a different thing and stays as it is.
"""
from __future__ import annotations

import contextlib
from datetime import datetime
from typing import Any, Iterator

#: interpreter ``extra`` key carrying the fixed instant (private to the fake engine)
SYSTEM_NOW_KEY = "_golden_system_now"


def instant(text: str) -> datetime:
    """``text`` as an aware instant; a naive one names no moment ⇒ refused (fail loud)."""
    at = datetime.fromisoformat(str(text))
    if at.tzinfo is None:
        raise ValueError(f"golden_config.system_now {text!r} needs a UTC offset")
    return at


def fixed_now(system_now: str | None) -> dict[str, Any]:
    """The ``extra`` entry for a run: ``{}`` (real clock) or ``{SYSTEM_NOW_KEY: <iso text>}``
    (checked here, kept as text so ``extra`` stays plain data)."""
    return {} if system_now is None else {SYSTEM_NOW_KEY: instant(system_now).isoformat()}


@contextlib.contextmanager
def wall_clock(extra: dict | None) -> Iterator[None]:
    """While the block runs, ``clock_now.system_now`` returns the run's fixed instant (if any)."""
    text = (extra or {}).get(SYSTEM_NOW_KEY)
    if text is None:
        yield
        return
    from services.runtime.operations import clock_now

    at, real = instant(text), clock_now.system_now
    clock_now.system_now = lambda: at
    try:
        yield
    finally:
        clock_now.system_now = real


__all__ = ["SYSTEM_NOW_KEY", "fixed_now", "instant", "wall_clock"]
