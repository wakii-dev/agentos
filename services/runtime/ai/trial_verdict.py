"""How a set of per-agent trial rows rolls up to ONE verdict.

Split out of ``trial_runner`` for file-size health (the same reason ``trial_recording`` and
``trial_inputs`` were). ``trial_runner`` re-exports these names, so callers and tests that
import them from there keep resolving unchanged.

Two roll-ups on purpose, and the difference matters: the preview path may call a simulated row
a "pass" because it is a soft sketch, while the publish-gate path must not. Keeping both here,
next to the status constants they interpret, is what stops one from drifting into the other.
"""

from __future__ import annotations

from .trial_inputs import _SKIPPED

#: Honest terminal status an agent result can carry when its data genuinely could not run
#: (un-spec'd node, a fetch with no recording/session, or — spec trial-sample-grounding — an
#: input with no real sample). Visually distinct AND never a pass for the publish gate.
_SIMULATED = "simulated"


def _status_rollup(results: list[dict]) -> str:
    """Legacy STATUS roll-up (the preview ``run_trial`` path). pass if all statuses
    pass; fail if any fail/error; else partial. Mode-blind — a simulated agent whose
    status is "pass" still rolls up as "pass" HERE because this path is the soft
    sample preview, NOT the publish gate. The gate uses ``run_real_trial`` + the
    ``real_pass`` boolean (which DOES treat simulated as not-green)."""
    statuses = [r.get("status") for r in results]
    if statuses and all(s == "pass" for s in statuses):
        return "pass"
    if any(s in ("fail", "error") for s in statuses):
        return "fail"
    return "partial"


def _gate_status(results: list[dict]) -> str:
    """HONEST gate roll-up (the real-trial path). A "simulated" result is NOT a pass:
    if ANY agent ran simulated the team is not a real green. Only an all-real,
    all-pass run rolls up to "pass"; any fail/error → "fail"; a mix that is otherwise
    clean-but-simulated → "simulated"; anything else → "partial". This is what
    ``run_real_trial`` reports so the publish gate can refuse a simulated team."""
    statuses = [r.get("status") for r in results]
    modes = [r.get("mode") for r in results]
    if any(s in ("fail", "error") for s in statuses):
        return "fail"
    simulated = any(m == _SIMULATED or s == _SIMULATED
                    for m, s in zip(modes, statuses))
    if statuses and all(s == "pass" for s in statuses) and not simulated:
        return "pass"
    # R-4: a ``skipped`` row means an agent never ran ⇒ never a clean green; it rolls up with
    # the simulated family. Listed explicitly so a new status cannot reach the all-pass branch.
    if simulated and all(s in ("pass", _SIMULATED, _SKIPPED) for s in statuses):
        return _SIMULATED
    return "partial"


__all__ = ["_SIMULATED", "_gate_status", "_status_rollup"]
