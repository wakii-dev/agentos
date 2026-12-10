"""Generic activity-step execution for the in-process trial harness.

The normal trial lane executes ``skill_spec`` operations through the interpreter.
Deterministic I/O skill_types have no interpreter operation; their graph node instead
declares ``_activity`` and ``_inputs`` (the same metadata preserved by ``dsl_bridge``).
This module gives those nodes an honest execution path through the shared activity
registry while retaining the trial runner's in-memory blackboard.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

_REF = re.compile(r"^\$\{([^}]+)\}$")
_NODE_META = frozenset({
    "label", "title", "desc", "description", "stepType", "_activity",
    "_capability", "_inputs", "_config_source", "_ai_generated",
})


@dataclass(frozen=True)
class TrialActivityStep:
    """Resolved activity declaration carried by a trial graph node."""

    name: str
    inputs: dict[str, Any]
    config: dict[str, Any]


def activity_step_for(skill: dict, node: dict | None) -> TrialActivityStep | None:
    """Return a generic activity declaration, or ``None`` for interpreter skills.

    Runtime-to-graph uses private ``_activity``/``_inputs`` keys.  Accepting the
    public spelling too keeps this helper useful for a runtime-shaped graph supplied
    directly by tests/CLI without introducing a skill_type-specific branch.
    """
    from .activity_graph import activity_binding, bind_activity_node
    node = bind_activity_node(node or {})
    draft = skill.get("config_draft") if isinstance(skill.get("config_draft"), dict) else {}
    canonical = activity_binding(node)
    name = ((canonical or (None, {}, {}))[0] or skill.get("activity")
            or draft.get("_activity"))
    if not isinstance(name, str) or not name.strip():
        return None
    bindings = (canonical or (None, {}, {}))[1]
    config = {k: v for k, v in draft.items() if not k.startswith("_")}
    config.update((canonical or (None, {}, {}))[2])
    return TrialActivityStep(name=name.strip(), inputs=dict(bindings or {}), config=config)


def _lookup(ref: str, values: dict[str, Any]) -> Any:
    cur: Any = values
    for part in ref.split("."):
        if not isinstance(cur, dict) or part not in cur:
            raise ValueError(f"trial activity input reference {ref!r} is unresolved")
        cur = cur[part]
    return cur


def _resolve(value: Any, values: dict[str, Any]) -> Any:
    if isinstance(value, str):
        match = _REF.fullmatch(value.strip())
        return _lookup(match.group(1), values) if match else value
    if isinstance(value, dict):
        return {k: _resolve(v, values) for k, v in value.items()}
    if isinstance(value, list):
        return [_resolve(v, values) for v in value]
    return value


async def execute_trial_activity(
    step: TrialActivityStep,
    *,
    run_id: str,
    tenant_id: str | None,
    store: Any,
    blackboard: dict[str, Any],
    activity_uow: Any | None,
    activity_now: Any | None = None,
    task_id: str | None = None,
) -> dict[str, Any]:
    """Dispatch one activity using production registry and trial-scoped context."""
    from services.runtime.activities import activity_kwargs, get as get_activity

    fn = get_activity(step.name)
    resolved = _resolve(step.inputs, blackboard)
    ctx = {
        "run_id": run_id,
        "task_id": task_id or step.name,
        "store": store,
        "inputs": resolved,
        "vars": {**blackboard, "chain": tenant_id},
        "initiator": "trial",
    }
    if activity_uow is not None:
        ctx["activity_uow"] = activity_uow
    if activity_now is not None:
        ctx["now"] = activity_now
    result = await fn(ctx, **activity_kwargs(fn, {"_step_config": step.config, **resolved}))
    if not isinstance(result, dict):
        raise TypeError(f"trial activity {step.name!r} returned non-object output")
    return result


def run_trial_activity(step: TrialActivityStep, **kwargs: Any) -> dict[str, Any]:
    """Synchronous bridge used by ``run_real_trial``'s worker-thread runner."""
    import asyncio

    return asyncio.run(execute_trial_activity(step, **kwargs))


def run_in_transaction_sandbox(runner, *args: Any, store: Any, **kwargs: Any) -> Any:
    """Run a synchronous trial callback inside the generic rollback-only DB UoW."""
    from services.runtime.activities._db_uow import transaction_sandbox

    if store is None:
        raise RuntimeError("Mode B activity trial requires a store for its transaction sandbox")
    with transaction_sandbox(store) as uow:
        return runner(*args, store=store, activity_uow=uow, **kwargs)


def run_trial_with_optional_sandbox(
    runner, team: dict, graph: dict, *, mode: str, store: Any = None, **kwargs: Any
) -> Any:
    """Open a rollback sandbox iff a real trial contains registered activities."""
    from datetime import datetime, timezone

    # One immutable clock input for every activity in this trial. Creating it here,
    # outside the per-skill loop, prevents a long run crossing midnight from changing
    # the meaning of a relative reporting period between steps.
    kwargs.setdefault("activity_now", datetime.now(timezone.utc))
    nodes = graph.get("nodes") or []
    skills = {a.get("id"): a for a in (team.get("skills") or []) if isinstance(a, dict)}
    has_activities = any(
        activity_step_for(skills.get(node.get("id"), {}), node) is not None
        for node in nodes if isinstance(node, dict)
    )
    if mode == "B" and has_activities:
        return run_in_transaction_sandbox(
            runner, team, graph, mode=mode, store=store, **kwargs
        )
    return runner(team, graph, mode=mode, store=store, **kwargs)


def execute_activity_skill(
    skill: dict, skill_id: str, step: TrialActivityStep, *, run_id: str,
    tenant_id: str | None, store: Any, blackboard: dict[str, Any], activity_uow: Any,
    activity_now: Any | None = None,
) -> tuple[dict[str, Any], bool]:
    """Execute one activity skill and convert its outcome to the trial envelope."""
    import logging

    try:
        outputs = run_trial_activity(
            step, run_id=run_id, tenant_id=tenant_id, store=store,
            blackboard=blackboard, activity_uow=activity_uow,
            activity_now=activity_now, task_id=skill_id,
        )
        publish_activity_outputs(blackboard, skill_id, outputs)
        return ({
            "skill_id": skill_id,
            "skill_name": skill.get("name", skill_id),
            "status": "pass",
            "output_summary": "Activity executed successfully",
            "mode": "executed",
        }, True)
    except Exception as exc:  # activity failure is an honest red trial
        logging.getLogger("agentos.ai.trial_runner").exception(
            "trial activity %s failed", step.name
        )
        return ({
            "skill_id": skill_id,
            "skill_name": skill.get("name", skill_id),
            "status": "error",
            "output_summary": str(exc),
            "error": type(exc).__name__,
            "mode": "executed",
        }, False)


def execute_sample_activity_skill(
    skill: dict, skill_id: str, step: TrialActivityStep, *,
    candidate_fixtures: list[dict], blackboard: dict[str, Any], run_id: str,
    tenant_id: str | None, activity_now: Any,
) -> tuple[dict[str, Any], bool] | None:
    """Publish a synthetic source frame for Mode A without database access.

    TD-0501: a malformed step config (bad ``period``, coverage mode…) raises ValueError in
    ANY branch; it becomes ONE step ``error`` envelope here instead of escaping the trial."""
    try:
        return _sample_activity_outcome(
            skill, skill_id, step, candidate_fixtures=candidate_fixtures,
            blackboard=blackboard, run_id=run_id, tenant_id=tenant_id,
            activity_now=activity_now)
    except ValueError as exc:
        return ({"skill_id": skill_id, "skill_name": skill.get("name", skill_id),
                 "status": "error", "output_summary": str(exc),
                 "error": type(exc).__name__, "mode": "simulated"}, False)


def _sample_activity_outcome(
    skill: dict, skill_id: str, step: TrialActivityStep, *,
    candidate_fixtures: list[dict], blackboard: dict[str, Any], run_id: str,
    tenant_id: str | None, activity_now: Any,
) -> tuple[dict[str, Any], bool] | None:
    if step.name == "dataset_store":
        from services.runtime.activities.dataset_completeness import (
            build_fetch_envelope, expected_dates,
        )
        resolved = _resolve(step.inputs, blackboard)
        rows = resolved.get("rows") or []
        dataset_id = f"trial-synthetic:{skill_id}"
        from services.runtime.activities.source_coverage import (
            COVERAGE_MODE_RUN_INPUT, build_recording_receipt, normalize_coverage_config,
        )
        mode, _timezone_name = normalize_coverage_config(step.config)
        date_range = blackboard.get("date_range") or {}
        params = ({"date_from": date_range.get("from"), "date_to": date_range.get("to")}
                  if mode == COVERAGE_MODE_RUN_INPUT and isinstance(date_range, dict) else {})
        receipt = build_recording_receipt(
            recording_id="trial-synthetic", param_keys=list(params), dynamic_params=params,
            requested_params=params, reference_at=activity_now,
        )
        envelope = build_fetch_envelope(
            {"run_id": run_id, "task_id": skill_id,
             "inputs": {"_inputs": blackboard}, "vars": {"chain": tenant_id}},
            step.config, dataset_id=dataset_id, portal="trial", fetch_receipt=receipt,
        )
        dates = expected_dates(envelope["requested_start"], envelope["requested_end"])
        daily = [{"business_date": value.isoformat(), "rows_fetched": 0,
                  "rows_inserted": 0, "rows_updated": 0,
                  "rows_noop": 0, "rows_deduped": 0} for value in dates]
        if rows:
            daily[0]["rows_fetched"] = len(rows)
            daily[0]["rows_noop"] = len(rows)
        outputs = {
            "dataset_id": dataset_id, "fetch_id": envelope["fetch_id"],
            "rows_in": len(rows), "rows_inserted": 0, "rows_updated": 0,
            "rows_noop": len(rows), "rows_deduped": 0, "version_bumped": 0,
            "business_date_range": [dates[0].isoformat(), dates[-1].isoformat()],
            "expected_dates_count": len(dates), "covered_dates_count": len(dates),
            "daily_coverage": daily, "source": "portal", "run_id": run_id,
        }
        publish_activity_outputs(blackboard, skill_id, outputs)
        return ({"skill_id": skill_id, "skill_name": skill.get("name", skill_id),
                 "status": "simulated", "output_summary": "Synthetic coverage recorded",
                 "mode": "simulated"}, True)
    if step.name != "dataset_read":
        return None
    import pandas as pd
    frame = next((value for fixture in candidate_fixtures
                  for value in (fixture.get("inputs") or {}).values()
                  if isinstance(value, pd.DataFrame)), None)
    if frame is None:
        frame = pd.DataFrame(columns=["business_date", "natural_key"])
    from services.api.config import settings
    from services.runtime.activities.dataset_period import resolve_dataset_period
    period_start, period_end = resolve_dataset_period(
        step.config.get("period"), activity_now,
        max_lookback_days=settings.dataset_read_max_lookback)
    ref = step.config.get("dataset_ref") or {}
    from services.runtime.activities.dataset_completeness import expected_dates
    required = expected_dates(period_start, period_end)
    synthetic_daily = blackboard.get("daily_coverage")
    if isinstance(synthetic_daily, list):
        covered = {str(item.get("business_date")) for item in synthetic_daily
                   if isinstance(item, dict)}
        missing = [value.isoformat() for value in required if value.isoformat() not in covered]
        if missing:
            return ({"skill_id": skill_id, "skill_name": skill.get("name", skill_id),
                     "status": "error", "mode": "simulated",
                     "output_summary": "DATASET_PERIOD_INCOMPLETE: " + ", ".join(missing),
                     "error": "ValueError"}, False)
    else:
        covered = {value.isoformat() for value in required}
    outputs = {"frame": frame.copy(deep=True),
               "dataset_id": ref.get("dataset_id") or "trial-synthetic",
               "period_start": period_start.isoformat(), "period_end": period_end.isoformat(),
               "rows_read": len(frame),
               "business_dates_present": sorted({str(v) for v in frame.get("business_date", [])}),
               "expected_dates_count": len(required), "covered_dates_count": len(covered),
               "missing_dates": [],
               "version_policy": "latest_then_active", "tenant_id": tenant_id,
               "run_id": run_id, "redaction_applied": False, "pii_columns": [],
               "pii_policy_verified": False}
    publish_activity_outputs(blackboard, skill_id, outputs)
    return ({"skill_id": skill_id, "skill_name": skill.get("name", skill_id),
             "status": "simulated",
             "output_summary": "Synthetic contract executed; PII policy was not verified",
             "mode": "simulated", "warnings": ["PII_POLICY_UNVERIFIED"]}, True)


def execute_activity_for_mode(
    mode: str, skill: dict, skill_id: str, step: TrialActivityStep, *,
    candidate_fixtures: list[dict], blackboard: dict[str, Any], run_id: str,
    tenant_id: str | None, store: Any, activity_uow: Any, activity_now: Any,
) -> tuple[dict[str, Any], bool]:
    if mode == "B":
        return execute_activity_skill(
            skill, skill_id, step, run_id=run_id, tenant_id=tenant_id, store=store,
            blackboard=blackboard, activity_uow=activity_uow, activity_now=activity_now)
    outcome = execute_sample_activity_skill(
        skill, skill_id, step, candidate_fixtures=candidate_fixtures,
        blackboard=blackboard, run_id=run_id, tenant_id=tenant_id,
        activity_now=activity_now)
    return outcome or ({"skill_id": skill_id, "skill_name": skill.get("name", skill_id),
                        "status": "simulated", "mode": "simulated",
                        "output_summary": "Activity is not executed in sample mode"}, True)


def publish_activity_outputs(
    blackboard: dict[str, Any], step_id: str, outputs: dict[str, Any]
) -> None:
    """Mirror executor blackboard semantics: namespaced plus first-writer flat keys."""
    blackboard[step_id] = outputs
    for key, value in outputs.items():
        blackboard.setdefault(key, value)


__all__ = [
    "TrialActivityStep", "activity_step_for", "execute_trial_activity", "run_trial_activity",
    "run_in_transaction_sandbox", "run_trial_with_optional_sandbox", "execute_activity_skill",
    "execute_sample_activity_skill",
    "execute_activity_for_mode",
    "publish_activity_outputs",
]
