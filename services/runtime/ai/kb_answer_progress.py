"""``event: progress`` / ``delta`` frame helpers of the progressive KB answer."""
from __future__ import annotations

from typing import Any

#: ``event: progress`` is UI chrome — a neutral status line, NOT the persona's
#: voice (labelled on the FE in ``kbLabels``). ``searching`` is carried by the
#: existing ``tool_call`` frame the cascade emits before retrieval; the T2 compute
#: emits the remaining three (``found`` with the hit count, ``composing`` before
#: the model call, ``checking`` at the first verify/guard pass).
PROGRESS = "progress"
STAGE_SEARCHING = "searching"
STAGE_FOUND = "found"
STAGE_COMPOSING = "composing"
STAGE_CHECKING = "checking"


def _progress(stage: str, **extra: Any) -> dict[str, Any]:
    data: dict[str, Any] = {"stage": stage}
    data.update(extra)
    return {"event": PROGRESS, "data": data}


def _delta(text: str) -> dict[str, Any]:
    return {"event": "delta", "data": {"text": text}}
