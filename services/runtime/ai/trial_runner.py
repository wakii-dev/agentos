"""G7 / R-11 / R-13 — Trial Runner: execute a team proposal for REAL.

Walks the orchestration graph in topological order and runs each skill's
``skill_spec`` through the SAME interpreter production uses (``contract_trial_runner``
→ ``Interpreter.run_skill_spec``). The result is HONEST — pass / fail / error /
simulated — never a false green (R-11). ``_simulate_skill_mock`` is kept ONLY for
genuinely un-spec'd skills (a node the user has not yet turned into operations).

Two modes (R-13):
  * Mode A — run the op-chain on the user's UPLOADED SAMPLE data (or, absent a
    sample, on synthesized ``generate_spec_fixtures`` frames). A fast logic check;
    NO browser fetch (a recording fetch op honestly shows "simulated").
  * Mode B — run the REAL flow: consume Fetch data resolved by the production
    upload/URL/API/live boundaries and replay taught browser recordings, then run
    real transforms. The definitive check the publish gate needs.
    HONEST LIMIT (senior review): each skill still runs on its OWN inputs — the real
    downloaded frame feeds the fetch skill's op-chain, but a DOWNSTREAM skill whose
    input is produced by an upstream skill runs on a synthesized stand-in frame
    (``generate_spec_fixtures``), NOT the upstream's actual output. Cross-skill data
    chaining is a known follow-up; until then a Mode B green certifies real per-skill
    execution + a real fetch, not a fully chained pipeline replay.

PUBLISH GATE (enforced by the routes/gate lane, NOT here): a ``"simulated"`` skill /
overall result NEVER satisfies the activation gate. ``run_real_trial`` therefore sets
``overall_status="simulated"`` whenever ANY skill ran simulated, so the gate has one
clean boolean to read (``data.real_pass``). This module only REPORTS honest status; it
never decides publish.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from .trial_graph import PendingWalk, _topological_order  # noqa: F401 (re-export)
from .trial_input_errors import TrialInputUnavailable
from .trial_map import fold_maps_onto_bodies
# Input resolution + the R-4 skip decision live in ``trial_inputs`` (file-size health, same
# reason ``trial_recording`` was split out below). Re-exported so existing callers/tests that
# import these off ``trial_runner`` keep resolving unchanged.
from .trial_inputs import (  # noqa: F401
    _SKIPPED,
    _assert_declared_inputs_present,
    _blocked_inputs,
    _declared_outputs,
    _fixture_inputs_for,
    _notify,
    _skip_if_blocked,
    _skipped_result,
)

logger = logging.getLogger("agentos.ai.trial_runner")

# Verdict roll-ups + the ``_SIMULATED`` constant they interpret live in ``trial_verdict``
# (file-size health). Re-exported so callers/tests importing them here keep resolving.
from .trial_verdict import _SIMULATED, _gate_status, _status_rollup  # noqa: E402,F401


def _is_mock_mode(mock: bool | None) -> bool:
    from services.api.config import llm_mock_enabled
    return llm_mock_enabled(mock)


def trial_clock(now: datetime | None = None) -> dict:
    """The frozen run clock a pre-activation run stamps (``_param_clock``, spec
    teach-compose-v2 D-7): a rule naming ``run_date`` needs one and fails loud without it.
    The trial is "a run started now" in the default schedule zone (no workflow yet)."""
    from services.runtime.run_param_check import DEFAULT_SCHEDULE_TZ, param_clock

    return param_clock(now or datetime.now(ZoneInfo(DEFAULT_SCHEDULE_TZ)))


def _run_contract_trial(
    spec: dict, fixture_inputs: dict, *, fetch_data: dict | None = None,
    template_files: dict[str, bytes] | None = None, run_clock: dict | None = None,
) -> dict:
    """Bridge the async contract trial into this sync runner.

    Safe because run_trial is invoked via ``asyncio.to_thread`` (worker thread,
    no running event loop), so ``asyncio.run`` is valid here. ``fetch_data`` (R-11
    Mode B) is the recording-replay download(s) keyed by op id — forwarded so the
    interpreter's fetch op returns the real frame instead of fail-closing.
    ``template_files`` (``{input_name: workbook bytes}``) lets a template report fill the
    uploaded sample workbook (spec excel-multi-sheet-selection R-9) — parity with the
    intake dry-run lane.
    """
    import asyncio

    from services.runtime.specs.trial import contract_trial_runner

    extra: dict = {"template_files": dict(template_files)} if template_files else {}
    if run_clock:  # ``run_date`` reads ``run_inputs[_param_clock]`` (operations/transform.py)
        from services.runtime.run_param_check import PARAM_CLOCK_KEY
        extra["run_inputs"] = {PARAM_CLOCK_KEY: run_clock}
    coro = contract_trial_runner(spec, fixture_inputs, extra=extra or None,
                                 fetch_data=fetch_data)
    try:
        return asyncio.run(coro)
    except Exception as exc:  # never let a trial crash take down the whole run
        # If asyncio.run() itself rejected (e.g. a running loop), the coroutine
        # was never awaited — close it to avoid a leaked "never awaited" warning.
        coro.close()
        logger.warning("contract trial failed: %s", exc)
        return {"status": "error", "mode": "executed",
                "output_summary": f"trial crashed: {exc}", "error": "TRIAL_CRASH"}


def _simulate_skill_mock(skill: dict, fixture: dict | None) -> dict:
    """Mock simulation: pass unless config_draft is missing required keys."""
    config = skill.get("config_draft", {})
    skill_type = skill.get("skill_type", "transform")

    # Heuristic: fetch skills need a url or source
    if skill_type == "fetch" and not config.get("url") and not config.get("source"):
        return {
            "status": "warning",
            "output_summary": "Missing 'url' or 'source' in config_draft",
            "error": "INCOMPLETE_CONFIG",
        }

    output = ""
    if fixture and fixture.get("expected_output"):
        eo = fixture["expected_output"]
        if "rows" in eo:
            output = f"Retrieved {eo['rows']} rows"
        elif "matched" in eo:
            output = f"Matched {eo['matched']} records"
        elif "transformed" in eo:
            output = f"Transformed {len(eo['transformed'])} records"
        else:
            output = "Completed successfully"
    else:
        output = f"Skill '{skill.get('name', 'unknown')}' executed"

    return {"status": "pass", "output_summary": output}


def _execute_skill(
    skill: dict, skill_id: str, fixture: dict | None, *, fetch_data: dict | None = None,
    template_files: dict[str, bytes] | None = None, run_clock: dict | None = None,
) -> tuple[dict, str]:
    """Run ONE skill and return ``(result_payload, skill_mode)``.

    Spec'd skill → real interpreter (``_run_contract_trial``, honest pass/fail/error/
    simulated). Un-spec'd skill → honest mock (``_simulate_skill_mock``, ``simulated``).
    ``fetch_data`` (Mode B) threads the recording-replay download into the fetch op."""
    spec = skill.get("skill_spec")
    try:
        fx_inputs = _fixture_inputs_for(skill, fixture)
    except TrialInputUnavailable as exc:
        # spec trial-sample-grounding: no real data for an input ⇒ no real verdict for this
        # skill. Same honest lane a fetch-without-data takes (FetchNotAvailable → simulated),
        # so the trial gains no new status and the publish gate — which refuses ANY simulated
        # row — stays closed. NEVER a fabricated frame, never the mock's "pass".
        return {
            "skill_id": skill_id,
            "skill_name": skill.get("name", skill_id),
            "status": _SIMULATED,
            "output_summary": exc.summary(),
            "mode": _SIMULATED,
            "error_meta": exc.meta(),
        }, _SIMULATED, None
    if isinstance(spec, dict) and spec.get("skill_id") and fx_inputs is not None:
        sim = _run_contract_trial(
            spec, fx_inputs, fetch_data=fetch_data, template_files=template_files,
            **({"run_clock": run_clock} if run_clock else {}),
        )
        # The contract trial reports its OWN honest mode — "executed" for a real
        # run, "simulated" for a fail-closed fetch/LLM. Never override it.
        skill_mode = sim.get("mode", "executed")
    else:
        # Genuinely un-spec'd node — the only place the legacy mock is allowed, and
        # it is always marked "simulated" so the gate never treats it as a real pass.
        sim = _simulate_skill_mock(skill, fixture)
        skill_mode = _SIMULATED
    # The raw produced frames ({output_name: DataFrame}) — pulled OUT of the persisted
    # result (DataFrames are not JSON-safe) and returned separately so ``run_real_trial``
    # can chain them into downstream skills (the production ${ref} behaviour).
    outputs = sim.get("outputs") if isinstance(sim, dict) else None
    result: dict[str, Any] = {
        "skill_id": skill_id,
        "skill_name": skill.get("name", skill_id),
        "status": sim["status"],
        "output_summary": sim.get("output_summary", ""),
        "mode": skill_mode,
    }
    if sim.get("error"):
        result["error"] = sim["error"]
    if sim.get("error_meta"):
        # Display-only friendly-error envelope (error_code/op_id/available_columns/
        # did_you_mean/detail) from contract_trial_runner. Propagated so the trial UI
        # renders a clear Vietnamese message + a concrete CTA (open the failing skill's
        # Đặc tả) instead of the raw technical OperationError line. WITHOUT this the
        # envelope is dropped and the result column shows the bare English exception.
        result["error_meta"] = sim["error_meta"]
    if sim.get("acceptance"):
        result["acceptance"] = sim["acceptance"]
    if sim.get("warnings"):
        result["warnings"] = sim["warnings"]
    return result, skill_mode, (outputs if isinstance(outputs, dict) else None)


def run_trial(
    team_proposal: dict,
    current_graph: dict,
    sample_fixtures: dict,
    *,
    mock: bool | None = None,
    progress_callback: Any | None = None,
) -> dict:
    """Execute a trial run against sample data (the proposal-preview entry).

    D1 FIXED: a spec'd skill now runs through the REAL interpreter even when the
    preview fixture only carries a ``"input"`` JSON sketch — ``_fixture_inputs_for``
    falls back to ``generate_spec_fixtures`` to synthesize real DataFrame inputs, so
    the dead ``fixture.get("inputs")`` branch is gone and every spec'd skill earns an
    honest pass/fail/error/simulated (no more blanket mock "pass").

    This is the SAMPLE-logic path (Mode A flavour) and does NOT replay recordings —
    a recording fetch op therefore fail-closes to "simulated", correctly. For the
    real end-to-end (Mode B) run that the publish gate requires, use
    ``run_real_trial``.

    Returns: {ok, data: {overall_status, duration_ms, results: [...], mode}}
    """
    if not team_proposal or not team_proposal.get("skills"):
        return {"ok": False, "error": "EMPTY_TEAM", "data": None}

    skills = team_proposal["skills"]
    skill_map = {a.get("id", a.get("name", "")): a for a in skills}
    order = _topological_order(current_graph) if current_graph else [a.get("id", "") for a in skills]

    results: list[dict] = []
    total_ms = 0
    any_simulated = False

    for skill_id in order:
        skill = skill_map.get(skill_id)
        if not skill:
            continue
        start = time.perf_counter()
        fixture = sample_fixtures.get(skill_id)
        result, skill_mode, _outputs = _execute_skill(skill, skill_id, fixture)
        elapsed_ms = max(1, int((time.perf_counter() - start) * 1000))
        result["duration_ms"] = elapsed_ms
        if skill_mode == _SIMULATED or result.get("status") == _SIMULATED:
            any_simulated = True
        results.append(result)
        total_ms += elapsed_ms
        _notify(progress_callback, skill_id, result)

    return {
        "ok": True,
        "data": {
            "overall_status": _status_rollup(results),
            "duration_ms": total_ms,
            "results": results,
            # The trial as a whole is a pre-activate SAMPLE run (no real fetch), so any
            # recording-backed skill is simulated → the team is not publish-ready on
            # this path alone. "real_pass" is the gate's clean boolean.
            "mode": "sample",
            "real_pass": False,
            "any_simulated": any_simulated,
        },
    }


def run_real_trial(
    team_proposal: dict,
    current_graph: dict,
    *,
    mode: str = "A",
    sample_fixtures: dict | None = None,
    real_inputs_by_skill: dict[str, dict] | None = None,
    fetch_data_by_skill: dict[str, dict] | None = None,
    run_id: str | None = None,
    tenant_id: str | None = None,
    session_worker_map: dict | None = None,
    store: Any | None = None,
    activity_uow: Any | None = None,
    activity_now: Any | None = None,
    progress_callback: Any | None = None,
    template_files: dict[str, bytes] | None = None,
    teach_session_id: str | None = None,
    uploaded_samples: Any | None = None,
) -> dict:
    """REAL trial entry for the two-mode publish flow (R-11 + R-13). Routes call this.

    Parameters (the clean signature for the routes lane)
    team_proposal, current_graph
        The proposal + its orchestration graph (topo order drives execution).
    mode
        ``"A"`` = sample-logic only (NO browser fetch — a recording op shows
        "simulated"); ``"B"`` = real end-to-end (replay the taught recording +
        bind the real session → the downloaded frame feeds the interpreter).
    sample_fixtures
        ``{skill_id: {"inputs": {name: DataFrame}}}`` — the user's UPLOADED sample
        (Mode A's fast logic check). Absent → ``generate_spec_fixtures`` synthesizes.
    real_inputs_by_skill
        Explicit Mode-B inputs, taking precedence over sample fixtures per skill.
    run_id, tenant_id, session_worker_map, store
        The run context Mode B's recording replay needs — ``store`` (recording load +
        artifact register), ``tenant_id`` (tenant-scope the replay), and
        ``session_worker_map`` (``{session_key: worker_id}`` bound at run-start; the
        replay reads the right login session through it). Missing any of these for a
        recording-backed skill → that skill's fetch is HONESTLY "simulated"
        (FetchNotAvailable), never a false green.
    template_files
        ``{input_name: workbook bytes}`` of the uploaded samples, so a report deliverable
        with ``template.input`` fills that workbook instead of failing "không tìm thấy
        workbook mẫu" (a trial has no run-form inputs to read it from).
    teach_session_id
        Mode B: a skill whose data a MACHINE downloads takes its real frame from the step's
        last fresh PASSING test replay (``trial_device_evidence``, teach-recorded R-10).
    uploaded_samples
        The session's samples; an ``output`` slot's header is the expected final shape when
        the report declares none (``trial_output_check``, R-4 teach-unpivot-honest-build).

    Returns the trial result envelope. ``real_pass`` is True ONLY when Mode B AND every skill
    ran for real (no simulated) AND none failed — the single boolean the publish gate
    reads. (A simulated result NEVER yields ``real_pass``.)
    """
    if not team_proposal or not team_proposal.get("skills"):
        return {"ok": False, "error": "EMPTY_TEAM", "data": None}
    if mode not in ("A", "B"):
        return {"ok": False, "error": "INVALID_MODE", "data": None}

    skills, current_graph = team_proposal["skills"], fold_maps_onto_bodies(current_graph)  # R-7
    skill_map = {a.get("id", a.get("name", "")): a for a in skills}
    node_map = {
        n.get("id"): n for n in (current_graph.get("nodes") or [])
        if isinstance(n, dict) and n.get("id")
    }
    order = _topological_order(current_graph) if current_graph else [a.get("id", "") for a in skills]
    sample_fixtures = sample_fixtures or {}
    real_inputs_by_skill = real_inputs_by_skill or {}
    fetch_data_by_skill = fetch_data_by_skill or {}
    session_worker_map = session_worker_map or {}

    results: list[dict] = []
    total_ms = 0
    any_simulated = False
    # Chain real outputs across topo order, mirroring production ${ref} blackboard.
    # downstream skill whose declared input names a produced output consumes the REAL
    # This prevents downstream skills from silently using independent synth fixtures.
    produced_outputs: dict[str, Any] = {}
    # R-4 (spec trial-sample-grounding): outputs an upstream skill DECLARED but never produced
    # (errored / simulated / skipped). See ``trial_inputs._skipped_result`` for why substituting
    # a synthesized frame here produced a green step sitting under a failed one.
    blocked_outputs: set[str] = set()
    # teach-compose-v2 D-6: a pending node is skipped with its reason, its input passed through.
    pending, run_clock = PendingWalk(current_graph), trial_clock()

    for skill_id in order:
        result = pending.skip(skill_id, produced_outputs, blocked_outputs)
        if result is not None:
            results.append(result)
            _notify(progress_callback, skill_id, result)
            continue
        skill = skill_map.get(skill_id)
        if not skill:
            continue
        start = time.perf_counter()

        # R-4: an input that can never arrive ⇒ do not run, and do not substitute a frame.
        # Applies BEFORE the activity-step branch too — a dataset activity node's declared
        # inputs are the same blackboard names, so it must honour the same fail-closed rule
        # instead of silently running on a blocked input.
        result = _skip_if_blocked(skill, skill_id, blocked_outputs)
        if result is not None:
            result["duration_ms"] = max(1, int((time.perf_counter() - start) * 1000))
            blocked_outputs.update(_declared_outputs(skill.get("skill_spec")))
            results.append(result)
            _notify(progress_callback, skill_id, result)
            continue

        # Deterministic I/O skill_types (dataset period-read / dataset-sink / trial sandbox)
        # have no interpreter operation — they declare ``_activity``/``_inputs`` on the graph
        # node instead of an ``skill_spec``. Run them through the shared activity registry.
        from .trial_activity import activity_step_for, execute_activity_for_mode
        activity_step = activity_step_for(skill, node_map.get(skill_id))
        if activity_step is not None:
            successors = [e.get("target") for e in (current_graph.get("edges") or [])
                          if e.get("source") == skill_id]
            result, succeeded = execute_activity_for_mode(
                mode, skill, skill_id, activity_step,
                candidate_fixtures=[sample_fixtures.get(s) or {} for s in successors],
                blackboard=produced_outputs, run_id=run_id or "trial", tenant_id=tenant_id,
                store=store,
                activity_uow=activity_uow, activity_now=activity_now)
            elapsed_ms = max(1, int((time.perf_counter() - start) * 1000))
            result["duration_ms"] = elapsed_ms
            results.append(result)
            total_ms += elapsed_ms
            _notify(progress_callback, skill_id, result)
            if not succeeded:
                # R-4: this activity's declared outputs never materialized ⇒ block its
                # dependents, same rule the interpreter branch enforces below.
                blocked_outputs.update(_declared_outputs(skill.get("skill_spec")))
                break
            continue

        # Per-skill fixture: an explicit real-inputs mapping (Mode B caller-resolved)
        # wins; else the uploaded/synthesized sample fixture.
        fixture = sample_fixtures.get(skill_id)
        if skill_id in real_inputs_by_skill:
            fixture = {"inputs": real_inputs_by_skill[skill_id]}

        # Chain: override the fixture's inputs with REAL upstream outputs for any declared
        # input whose name matches a produced output. A produced frame always wins over a
        # synthetic one (it is the actual upstream result the production run would pass).
        spec = skill.get("skill_spec")
        if isinstance(spec, dict):
            chained = {
                inp.get("name"): produced_outputs[inp["name"]]
                for inp in (spec.get("inputs") or [])
                if isinstance(inp, dict) and inp.get("name") in produced_outputs
            }
            if chained:
                base = dict((fixture or {}).get("inputs") or {})
                base.update(chained)
                fixture = {**(fixture or {}), "inputs": base}

        # Mode B replays the taught recording through the production resolver.
        fetch_data = dict(fetch_data_by_skill.get(skill_id) or {})
        fetch_receipts: dict = {}
        replay_failure = evidence = None
        if mode == "B":
            from .trial_device_evidence import device_evidence
            evidence_data, evidence = device_evidence(
                skill, store=store, tenant_id=tenant_id, teach_session_id=teach_session_id)
            fetch_data.update(evidence_data)
            replay_data, replay_failure = _replay_recording_fetch(
                skill, run_id=run_id, tenant_id=tenant_id,
                session_worker_map=session_worker_map, store=store,
                reference_time=activity_now, runtime_inputs=(fixture or {}).get("inputs") or {},
            )
            if replay_data:
                replay_data, fetch_receipts = _split_replay_payload(replay_data)
                fetch_data.update(replay_data)

        result, skill_mode, outputs = _execute_skill(
            skill, skill_id, fixture, fetch_data=fetch_data or None,
            template_files=template_files, run_clock=run_clock,
        )
        _attach_fetch_receipt(outputs, fetch_receipts, current_graph, skill_id, produced_outputs)
        if evidence is not None:
            result["device_evidence"] = evidence
        # Display-only replay diagnosis; never changes the honest status.
        if replay_failure and result.get("status") == _SIMULATED:
            _apply_replay_failure(result, replay_failure)
        # Feed this skill's REAL produced frames forward to its dependents.
        if outputs:
            produced_outputs[skill_id] = outputs
            for out_name, frame in outputs.items():
                if out_name:
                    produced_outputs[out_name] = frame
        # R-4: whatever this skill declared but did NOT produce blocks its dependents.
        if result.get("status") in ("error", "fail", _SIMULATED):
            blocked_outputs.update(
                name for name in _declared_outputs(skill.get("skill_spec"))
                if name not in produced_outputs
            )
        elapsed_ms = max(1, int((time.perf_counter() - start) * 1000))
        result["duration_ms"] = elapsed_ms
        if skill_mode == _SIMULATED or result.get("status") == _SIMULATED:
            any_simulated = True
        results.append(result)
        total_ms += elapsed_ms
        _notify(progress_callback, skill_id, result)

    pending.flag(results, skill_map)
    overall = _gate_status(results)
    # The publish gate's clean boolean: a REAL green from Mode B with nothing simulated.
    real_pass = (mode == "B" and overall == "pass" and not any_simulated)
    data = {"overall_status": overall, "duration_ms": total_ms, "results": results,
            "mode": "real_end_to_end" if mode == "B" else "sample",
            "real_pass": real_pass, "any_simulated": any_simulated}
    # R-4: "every step ran" is not "the output is what was asked" — compare + preview.
    from .trial_output_check import attach_output_check
    attach_output_check(data, skill_map, results, produced_outputs, uploaded_samples)
    return {"ok": True, "data": data}


from .trial_recording import (  # noqa: E402,F401
    _replay_recording_fetch, _test_run_fetch_data, apply_replay_failure as _apply_replay_failure,
    attach_fetch_receipt as _attach_fetch_receipt,
    split_replay_payload as _split_replay_payload,
)
