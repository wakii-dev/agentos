"""Trial INPUT resolution + the skip decision (spec trial-sample-grounding).

Split out of ``trial_runner`` for file-size health — the same reason
``trial_recording`` was extracted from it. ``trial_runner`` re-exports every name here,
so existing callers and tests keep resolving unchanged.

One invariant lives in this module: **an agent runs only on data that really exists.**
Concretely, the three ways that used to be violated:

  * a declared input with no frame was quietly replaced by a synthesized one whose invented
    columns then made a downstream op fail with "column absent" — blaming the user's correct
    column mapping for what was missing input data;
  * a synthesis miss was swallowed by a bare ``except`` and fell back to the legacy mock,
    which reports ``pass`` (a false green);
  * an agent whose upstream produced nothing synthesized its own substitute frame and
    reported ``pass`` — a green step sitting directly beneath a red one.
"""

from __future__ import annotations

import logging
from typing import Any

from .trial_input_errors import (
    FixtureSynthUnavailable,
    TrialInputUnavailable,
    UploadSampleNotAvailable,
)

logger = logging.getLogger("agentops.ai.trial_runner")

#: This agent was NOT run because an agent it depends on did not produce its output
#: (errored / simulated / itself skipped). Distinct from ``simulated`` (which means "we ran a
#: stand-in") — nothing ran at all here, so it can never be read as a pass.
_SKIPPED = "skipped"


def _fixture_inputs_for(agent: dict, fixture: dict | None) -> dict | None:
    """Resolve the REAL DataFrame inputs the contract trial needs for one agent.

    D1 fix (R-11): the proposal-preview generator (``generate_sample_data``) emits a
    fixture keyed ``"input"`` (SINGULAR, a JSON sketch), but the contract trial needs
    ``{<input_name>: DataFrame}`` under ``"inputs"`` (PLURAL). Reading the former as the
    latter always yielded ``None`` → the real-interpreter branch was dead → every
    spec'd agent fell to ``_simulate_agent_mock`` = a false "pass". Here we:

      1. honour real DataFrame inputs the caller already supplied under ``"inputs"``
         (the user's uploaded sample, Mode A), else
      2. synthesize real frames from the agent's ``agent_spec`` via
         ``generate_spec_fixtures`` (the generator that was written for exactly this
         but never called) so the interpreter runs on real, dirty-row data.

    Returns the ``{name: DataFrame}`` mapping, or ``None`` when the agent has no spec
    (a genuinely un-spec'd node → caller falls back to the honest mock). Raises
    :class:`TrialInputUnavailable` when a declared input cannot be grounded at all — the
    caller turns that into an honest ``simulated`` row.
    """
    spec = agent.get("agent_spec")
    if not isinstance(spec, dict) or not spec.get("agent_id"):
        return None
    # 1. Real uploaded-sample frames already attached to the fixture (plural key).
    resolved: dict | None = None
    if isinstance(fixture, dict):
        supplied = fixture.get("inputs")
        if isinstance(supplied, dict) and supplied:
            resolved = supplied
    # 2. Synthesize from the spec — the never-called real generator (D1 root fix).
    if resolved is None:
        try:
            from .sample_data_generator import generate_spec_fixtures
            synth = generate_spec_fixtures(spec)
            resolved = (synth.get(spec["agent_id"]) or {}).get("inputs") or {}
        except TrialInputUnavailable:
            # An HONEST refusal (no real data / no derivable columns) must reach the caller
            # as "simulated". It must NOT be swallowed by the blanket handler below, which
            # falls back to ``_simulate_agent_mock`` — a mock that reports "pass".
            raise
        except Exception as exc:  # noqa: BLE001 - a synth miss must not crash the trial;
            # fall back to the honest mock rather than fabricate a green.
            logger.warning("fixture synthesis failed for agent %r: %s",
                           spec.get("agent_id"), exc)
            return None
    _assert_declared_inputs_present(spec, resolved)
    return resolved


def _assert_declared_inputs_present(spec: dict, resolved: dict) -> None:
    """Refuse to run an agent whose declared input has NO frame (OQ-1 = 1-B / OQ-2 = 2-B).

    An absent input used to mean one of two silent-wrongs: a fabricated stand-in frame (whose
    invented columns then made a downstream op fail with "column absent", blaming the user's
    correct mapping), or a mock "pass". Both are replaced by one honest ``simulated`` row that
    names WHICH source still needs data:

      * ``source: "upload"`` → :class:`UploadSampleNotAvailable` — the user's own file is the
        only thing that can ground it;
      * anything else → :class:`FixtureSynthUnavailable` — nothing could be derived to build it.

    An input produced by an UPSTREAM agent is present here whenever that agent ran (the runner
    chains real outputs forward); when the upstream did not run, the caller has already marked
    this agent ``skipped`` and never reaches this check."""
    agent_name = str(spec.get("name") or spec.get("agent_id") or "")
    for inp in spec.get("inputs") or []:
        if not isinstance(inp, dict):
            continue
        iname = inp.get("name")
        if not iname or iname in resolved:
            continue
        if str(inp.get("source") or "").lower() == "upload":
            raise UploadSampleNotAvailable.for_input(
                str(iname), agent_name=agent_name,
                source_label=str(inp.get("description") or "") or agent_name,
            )
        raise FixtureSynthUnavailable.for_input(str(iname), agent_name=agent_name)


def _declared_outputs(spec: Any) -> list[str]:
    """Output names an ``agent_spec`` promises to produce (order-preserving)."""
    if not isinstance(spec, dict):
        return []
    return [str(o["name"]) for o in spec.get("outputs") or []
            if isinstance(o, dict) and o.get("name")]


def _blocked_inputs(spec: Any, blocked_outputs: set[str]) -> list[str]:
    """Declared inputs of ``spec`` that can never arrive because the upstream agent meant to
    produce them did not (R-4)."""
    if not isinstance(spec, dict) or not blocked_outputs:
        return []
    names: list[str] = []
    for inp in spec.get("inputs") or []:
        name = inp.get("name") if isinstance(inp, dict) else None
        if name and str(name) in blocked_outputs and str(name) not in names:
            names.append(str(name))
    return names


def _skip_if_blocked(agent: dict, agent_id: str, blocked_outputs: set[str]) -> dict | None:
    """The honest ``skipped`` row when this agent's input can never arrive, else ``None`` (run
    it). One call so the runner loop expresses the R-4 rule in a single line."""
    blocked_on = _blocked_inputs(agent.get("agent_spec"), blocked_outputs)
    return _skipped_result(agent, agent_id, blocked_on) if blocked_on else None


def _notify(progress_callback: Any, agent_id: str, result: dict) -> None:
    """Fire the per-agent progress callback, swallowing its errors — a UI notification must
    never abort the run (identical behaviour to the inline try/except it replaces)."""
    if not progress_callback:
        return
    try:
        progress_callback(agent_id, result)
    except Exception:  # noqa: BLE001 - progress reporting is best-effort
        pass


def _skipped_result(agent: dict, agent_id: str, blocked_on: list[str]) -> dict:
    """The honest row for an agent that was not run at all (R-4).

    Replaces the false green this spec removes: previously such an agent fell back to a
    freshly synthesized frame of its own and reported ``pass`` — a green step sitting directly
    beneath the failure that made its real input impossible."""
    return {
        "agent_id": agent_id,
        "agent_name": agent.get("name", agent_id),
        "status": _SKIPPED,
        "mode": _SKIPPED,
        "output_summary": "Bỏ qua — bước phía trước chưa có kết quả nên chưa kiểm tra được bước này.",
        "error_meta": {
            "error_code": _SKIPPED,
            "op_id": None,
            "detail": "đầu vào " + ", ".join(f"'{n}'" for n in blocked_on)
                      + " phụ thuộc một bước phía trước chưa chạy được",
            "blocked_on": list(blocked_on),
        },
    }


__all__ = [
    "_SKIPPED",
    "_notify",
    "_skip_if_blocked",
    "_assert_declared_inputs_present",
    "_blocked_inputs",
    "_declared_outputs",
    "_fixture_inputs_for",
    "_skipped_result",
]
