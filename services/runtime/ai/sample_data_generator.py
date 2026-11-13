"""G7 — AI Sample Data Generator for trial runs.

Two responsibilities:

1. ``generate_sample_data`` — heuristic JSON fixtures (input/expected_output) per
   skill in a team proposal, used by the proposal-preview UI.
2. ``generate_spec_fixtures`` — REAL pandas-DataFrame input fixtures derived from a
   validated ``skill_spec`` so the live ``/trial`` endpoint runs an HONEST contract
   trial through the interpreter (not a JSON mock). The synthesized frames carry the
   columns the spec's operations actually touch (dedupe keys, rename sources, cast
   targets, predicate columns, declared output schema) PLUS deliberately-dirty rows
   (nulls, duplicates, CANCELLED status) so the skills have real work to do — and
   so the acceptance criteria (``nulls==0``, ``max_count==1``) are meaningfully
   asserted rather than trivially satisfied.

Tool name (UI path): submit_sample_data (per addendum B5).
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger("agentos.ai.sample_data_generator")

# Injection defense patterns (reuse from directive_parser)
from .injection_defense import INJECTION_PATTERNS as _INJECTION_PATTERNS  # noqa: E402  (late import after logger; single source)


def _sanitize(text: str) -> str:
    for pat in _INJECTION_PATTERNS:
        text = pat.sub("[REDACTED]", text)
    return text


def _is_mock_mode(mock: bool | None) -> bool:
    from services.api.config import llm_mock_enabled
    return llm_mock_enabled(mock)


_SKILL_TYPE_SAMPLES: dict[str, dict[str, Any]] = {
    "fetch": {
        "input": {"url": "https://api.example.com/data", "method": "GET", "params": {"date": "2026-05-24"}},
        "expected_output": {"rows": 150, "status": "success", "data_preview": [{"id": 1, "amount": 1000}]},
    },
    "transform": {
        "input": {"records": [{"id": 1, "raw_amount": "1,000.50"}], "rules": ["parse_currency"]},
        "expected_output": {"transformed": [{"id": 1, "amount": 1000.50}], "count": 1},
    },
    "validate": {
        "input": {"records": [{"id": 1, "amount": 1000}], "threshold": 500},
        "expected_output": {"valid": 1, "invalid": 0, "flagged": []},
    },
    "reconcile": {
        "input": {"source_a": [{"id": 1, "amount": 1000}], "source_b": [{"id": 1, "amount": 1000}]},
        "expected_output": {"matched": 1, "discrepancies": 0, "details": []},
    },
    "report": {
        "input": {"data": [{"category": "matched", "count": 145}], "format": "xlsx"},
        "expected_output": {"file_path": "/tmp/report_2026-05-24.xlsx", "rows_written": 145},
    },
    "notify": {
        "input": {"recipients": ["lead@example.com"], "subject": "Report Ready", "body": "Review required"},
        "expected_output": {"sent": True, "recipient_count": 1},
    },
    "approve": {
        "input": {"item_id": "report_001", "approver_role": "accounting_lead"},
        "expected_output": {"status": "pending_approval", "assigned_to": "accounting_lead"},
    },
}

_DEFAULT_SAMPLE = {
    "input": {"data": {"key": "value"}, "config": {}},
    "expected_output": {"status": "success", "result": {}},
}


def _generate_mock_fixtures(team_proposal: dict, analysis: dict) -> dict[str, dict]:
    """Deterministic heuristic: build plausible fixtures from analysis.data_sources."""
    skills = team_proposal.get("skills", [])
    data_sources = analysis.get("data_sources", []) if analysis else []
    fixtures: dict[str, dict] = {}

    for skill in skills:
        skill_id = skill.get("id", skill.get("name", "unknown"))
        skill_type = skill.get("skill_type", "transform")
        base = _SKILL_TYPE_SAMPLES.get(skill_type, _DEFAULT_SAMPLE).copy()

        # Enrich input with data source info if available
        sample_input = dict(base["input"])
        sample_output = dict(base["expected_output"])

        if skill_type == "fetch" and data_sources:
            ds = data_sources[0]
            sample_input["url"] = ds.get("access_method", sample_input.get("url", ""))
            sample_input["source_name"] = ds.get("name", "")

        config = skill.get("config_draft", {})
        if config:
            sample_input["config"] = {k: v for k, v in list(config.items())[:3]}

        fixtures[skill_id] = {"input": sample_input, "expected_output": sample_output}

    return fixtures


def generate_sample_data(
    team_proposal: dict,
    analysis: dict,
    *,
    llm: Any | None = None,
    mock: bool | None = None,
) -> dict:
    """Generate sample data fixtures for trial run.

    Returns: {ok, data: {fixtures: {<skill_id>: {input, expected_output}}}, error?}
    """
    if not team_proposal or not team_proposal.get("skills"):
        return {"ok": False, "error": "EMPTY_TEAM", "data": None}

    # Sanitize any string fields in team_proposal
    for skill in team_proposal.get("skills", []):
        if "mission" in skill:
            skill["mission"] = _sanitize(str(skill["mission"]))

    if _is_mock_mode(mock):
        fixtures = _generate_mock_fixtures(team_proposal, analysis or {})
        return {"ok": True, "data": {"fixtures": fixtures}}

    # Real LLM path (future): use tool_use with submit_sample_data schema
    # For now, fall back to mock
    fixtures = _generate_mock_fixtures(team_proposal, analysis or {})
    return {"ok": True, "data": {"fixtures": fixtures}}


# ── Real DataFrame fixtures for the contract trial ───────────────────────────
#
# The frame-synthesis internals live in ``_fixture_synth`` (file-size guardrail);
# the public entry points below assemble them per skill / pipeline.
from .trial_input_errors import FixtureSynthUnavailable  # noqa: E402
from ._fixture_synth import (  # noqa: E402  (re-exported for tests/consumers)
    _collect_columns,
    _status_drop_value,
    synthesize_input as _synthesize_input,
)


def generate_spec_fixtures(skill_spec: dict, *, rows: int = 6) -> dict[str, dict[str, Any]]:
    """Synthesize real DataFrame INPUT fixtures for a single ``skill_spec``.

    Output shape::

        {<skill_id>: {"inputs": {<input_name>: DataFrame | list[DataFrame]}}}

    consumable by ``contract_trial_runner`` (``inputs`` is passed straight to
    ``Interpreter.run_skill_spec``). The frames carry the columns the spec's ops
    touch plus dirty/duplicate rows so cleaning + dedupe have work and the
    acceptance criteria are non-trivially asserted.
    """
    if not isinstance(skill_spec, dict) or not skill_spec.get("skill_id"):
        raise ValueError("generate_spec_fixtures requires a skill_spec with skill_id")

    skill_id = skill_spec["skill_id"]
    inputs: dict[str, Any] = {}
    for inp in skill_spec.get("inputs", []) or []:
        iname = inp.get("name")
        if not iname or _is_upload_input(inp):
            continue
        inputs[iname] = _synthesize_input(skill_spec, inp, rows=rows)
    return {skill_id: {"inputs": inputs}}


def _is_upload_input(inp: dict) -> bool:
    """An input the user supplies by UPLOADING their own file.

    spec trial-sample-grounding OQ-1 = 1-B: such an input is never synthesized — the point of
    the check is to exercise the op-chain against that file's REAL columns, so a stand-in frame
    can only produce a verdict about data the user never provided. Leaving it ABSENT here is
    what lets ``trial_runner._fixture_inputs_for`` refuse honestly (``simulated`` + a reason)
    instead of running on fabricated columns.
    """
    return isinstance(inp, dict) and str(inp.get("source") or "").lower() == "upload"


def _downstream_required_columns(skill_specs: list[dict], spec: dict) -> list[str]:
    """Columns that skills DOWNSTREAM of ``spec`` read off its output(s).

    spec trial-sample-grounding OQ-3 = 3-A. Without this a source skill is un-groundable: the
    deterministic intake builder gives an ingest skill a single identity ``merge/concat`` op and
    an output with no declared schema, so ``_collect_columns`` finds nothing on it — every
    column that matters (a group key, an aggregation field) is declared on the CONSUMER. This
    walks output→input edges transitively, so an ingest skill still gets grounded when a
    pass-through step sits between it and the op that names the columns.

    Deliberate trade-off: a transitive walk can over-collect (a column produced by an
    intermediate step then read further down is requested here too). An EXTRA column on a
    synthesized input is inert; a MISSING one produces the "column absent" error this spec
    exists to remove — so over-collecting is the safe direction.
    """
    by_input: dict[str, list[tuple[dict, str]]] = {}
    for other in skill_specs:
        if not isinstance(other, dict):
            continue
        for inp in other.get("inputs") or []:
            name = inp.get("name") if isinstance(inp, dict) else None
            if name:
                by_input.setdefault(str(name), []).append((other, str(name)))

    def _output_names(s: dict) -> list[str]:
        return [str(o["name"]) for o in s.get("outputs") or []
                if isinstance(o, dict) and o.get("name")]

    columns: list[str] = []
    visited: set[int] = {id(spec)}
    queue: list[str] = _output_names(spec)
    while queue:
        out_name = queue.pop(0)
        for consumer, input_name in by_input.get(out_name, []):
            if id(consumer) in visited:
                continue
            visited.add(id(consumer))
            consumer_columns, _rename_back = _collect_columns(consumer, input_name)
            for col in consumer_columns:
                if col not in columns:
                    columns.append(col)
            queue.extend(_output_names(consumer))
    return columns


def generate_pipeline_fixtures(
    skill_specs: list[dict], *, rows: int = 6
) -> dict[str, dict[str, Any]]:
    """Fixtures for a multi-skill pipeline.

    Only SOURCE skills (those whose inputs are not produced by an upstream skill's
    output) get synthesized frames; downstream skills receive their inputs at
    runtime via cross-step wiring (``build_workflow_definition``), so this returns
    fixtures keyed by every skill but with synthesized ``inputs`` only where the
    input names are not satisfied by another skill's declared output.
    """
    produced: set[str] = set()
    for spec in skill_specs:
        for out in spec.get("outputs", []) or []:
            if out.get("name"):
                produced.add(out["name"])

    result: dict[str, dict[str, Any]] = {}
    for spec in skill_specs:
        aid = spec.get("skill_id")
        if not aid:
            continue
        # OQ-3 = 3-A: ground this skill's synthesized inputs with the columns its DOWNSTREAM
        # consumers will read — computed once per skill, not per input.
        required = _downstream_required_columns(skill_specs, spec)
        inputs: dict[str, Any] = {}
        for inp in spec.get("inputs", []) or []:
            iname = inp.get("name")
            if not iname or iname in produced:
                continue  # supplied by an upstream skill at runtime
            if _is_upload_input(inp):
                continue  # OQ-1 = 1-B: the user's own file is never synthesized
            try:
                inputs[iname] = _synthesize_input(
                    spec, inp, rows=rows, required_columns=required
                )
            except FixtureSynthUnavailable:
                # Leave the input ABSENT and keep building the rest of the pipeline: the
                # refusal must land on the ONE skill that cannot be grounded (as an honest
                # ``simulated`` row from ``trial_runner._fixture_inputs_for``), not abort
                # fixture generation for the whole team.
                logger.info(
                    "no synthesizable columns for %s.%s — skill will report simulated",
                    aid, iname,
                )
        result[aid] = {"inputs": inputs}
    return result


__all__ = [
    "generate_sample_data",
    "generate_spec_fixtures",
    "generate_pipeline_fixtures",
    # Re-exported from ``_fixture_synth`` for tests / introspection.
    "_collect_columns",
    "_status_drop_value",
]
