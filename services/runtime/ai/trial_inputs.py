"""Trial INPUT resolution + the skip decision (spec trial-sample-grounding).

Split out of ``trial_runner`` for file-size health — the same reason
``trial_recording`` was extracted from it. ``trial_runner`` re-exports every name here,
so existing callers and tests keep resolving unchanged.

One invariant lives in this module: **a skill runs only on data that really exists.**
Concretely, the three ways that used to be violated:

  * a declared input with no frame was quietly replaced by a synthesized one whose invented
    columns then made a downstream op fail with "column absent" — blaming the user's correct
    column mapping for what was missing input data;
  * a synthesis miss was swallowed by a bare ``except`` and fell back to the legacy mock,
    which reports ``pass`` (a false green);
  * a skill whose upstream produced nothing synthesized its own substitute frame and
    reported ``pass`` — a green step sitting directly beneath a red one.
"""

from __future__ import annotations

import logging
from typing import Any

from .trial_input_errors import (
    UPSTREAM_SOURCES,
    FixtureSynthUnavailable,
    TrialInputUnavailable,
    UploadSampleNotAvailable,
    UpstreamOutputMissing,
)

logger = logging.getLogger("agentos.ai.trial_runner")

#: This skill was NOT run because a skill it depends on did not produce its output
#: (errored / simulated / itself skipped). Distinct from ``simulated`` (which means "we ran a
#: stand-in") — nothing ran at all here, so it can never be read as a pass.
_SKIPPED = "skipped"


def _fixture_inputs_for(skill: dict, fixture: dict | None) -> dict | None:
    """Resolve the REAL DataFrame inputs the contract trial needs for one skill.

    D1 fix (R-11): the proposal-preview generator (``generate_sample_data``) emits a
    fixture keyed ``"input"`` (SINGULAR, a JSON sketch), but the contract trial needs
    ``{<input_name>: DataFrame}`` under ``"inputs"`` (PLURAL). Reading the former as the
    latter always yielded ``None`` → the real-interpreter branch was dead → every
    spec'd skill fell to ``_simulate_skill_mock`` = a false "pass". Here we:

      1. honour real DataFrame inputs the caller already supplied under ``"inputs"``
         (the user's uploaded sample, Mode A), else
      2. synthesize real frames from the skill's ``skill_spec`` via
         ``generate_spec_fixtures`` (the generator that was written for exactly this
         but never called) so the interpreter runs on real, dirty-row data.

    Returns the ``{name: DataFrame}`` mapping, or ``None`` when the skill has no spec
    (a genuinely un-spec'd node → caller falls back to the honest mock). Raises
    :class:`TrialInputUnavailable` when a declared input cannot be grounded at all — the
    caller turns that into an honest ``simulated`` row.
    """
    spec = skill.get("skill_spec")
    if not isinstance(spec, dict) or not spec.get("skill_id"):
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
            resolved = (synth.get(spec["skill_id"]) or {}).get("inputs") or {}
        except TrialInputUnavailable:
            # An HONEST refusal (no real data / no derivable columns) must reach the caller
            # as "simulated". It must NOT be swallowed by the blanket handler below, which
            # falls back to ``_simulate_skill_mock`` — a mock that reports "pass".
            raise
        except Exception as exc:  # noqa: BLE001 - a synth miss must not crash the trial;
            # fall back to the honest mock rather than fabricate a green.
            logger.warning("fixture synthesis failed for skill %r: %s",
                           spec.get("skill_id"), exc)
            return None
    _assert_declared_inputs_present(spec, resolved)
    return resolved


def _assert_declared_inputs_present(spec: dict, resolved: dict) -> None:
    """Refuse to run a skill whose declared input has NO frame (OQ-1 = 1-B / OQ-2 = 2-B).

    An absent input used to mean one of two silent-wrongs: a fabricated stand-in frame (whose
    invented columns then made a downstream op fail with "column absent", blaming the user's
    correct mapping), or a mock "pass". Both are replaced by one honest ``simulated`` row that
    names WHICH source still needs data:

      * ``source: "upload"`` → :class:`UploadSampleNotAvailable` — the user's own file is the
        only thing that can ground it;
      * ``source: skill/table`` → :class:`UpstreamOutputMissing` (TD-0197) — names the
        upstream output instead of asking for a sample upload;
      * anything else → :class:`FixtureSynthUnavailable` — nothing could be derived to build it.

    An input produced by an UPSTREAM skill is present here whenever that skill ran (the runner
    chains real outputs forward); when the upstream did not run, the caller has already marked
    this skill ``skipped`` and never reaches this check."""
    skill_name = str(spec.get("name") or spec.get("skill_id") or "")
    for inp in spec.get("inputs") or []:
        if not isinstance(inp, dict):
            continue
        iname = inp.get("name")
        if not iname or iname in resolved:
            continue
        source = str(inp.get("source") or "").lower()
        if source == "upload":
            raise UploadSampleNotAvailable.for_input(
                str(iname), skill_name=skill_name,
                source_label=str(inp.get("description") or "") or skill_name,
            )
        if source in UPSTREAM_SOURCES:  # TD-0197: an upstream output, not a sample file
            raise UpstreamOutputMissing.for_input(
                str(iname), skill_name=skill_name,
                upstream_label=str(inp.get("description") or ""))
        raise FixtureSynthUnavailable.for_input(str(iname), skill_name=skill_name)


def _declared_outputs(spec: Any) -> list[str]:
    """Output names an ``skill_spec`` promises to produce (order-preserving)."""
    if not isinstance(spec, dict):
        return []
    return [str(o["name"]) for o in spec.get("outputs") or []
            if isinstance(o, dict) and o.get("name")]


def _blocked_inputs(spec: Any, blocked_outputs: set[str]) -> list[str]:
    """Declared inputs of ``spec`` that can never arrive because the upstream skill meant to
    produce them did not (R-4)."""
    if not isinstance(spec, dict) or not blocked_outputs:
        return []
    names: list[str] = []
    for inp in spec.get("inputs") or []:
        name = inp.get("name") if isinstance(inp, dict) else None
        if name and str(name) in blocked_outputs and str(name) not in names:
            names.append(str(name))
    return names


def _skip_if_blocked(skill: dict, skill_id: str, blocked_outputs: set[str]) -> dict | None:
    """The honest ``skipped`` row when this skill's input can never arrive, else ``None`` (run
    it). One call so the runner loop expresses the R-4 rule in a single line."""
    blocked_on = _blocked_inputs(skill.get("skill_spec"), blocked_outputs)
    return _skipped_result(skill, skill_id, blocked_on) if blocked_on else None


def _notify(progress_callback: Any, skill_id: str, result: dict) -> None:
    """Fire the per-skill progress callback, swallowing its errors — a UI notification must
    never abort the run (identical behaviour to the inline try/except it replaces)."""
    if not progress_callback:
        return
    try:
        progress_callback(skill_id, result)
    except Exception:  # noqa: BLE001 - progress reporting is best-effort
        pass


def _skipped_result(skill: dict, skill_id: str, blocked_on: list[str]) -> dict:
    """The honest row for a skill that was not run at all (R-4).

    Replaces the false green this spec removes: previously such a skill fell back to a
    freshly synthesized frame of its own and reported ``pass`` — a green step sitting directly
    beneath the failure that made its real input impossible."""
    return {
        "skill_id": skill_id,
        "skill_name": skill.get("name", skill_id),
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
