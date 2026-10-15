"""Contract trial runner (skill-fidelity spec, R-07).

Replaces the false-green ``_simulate_skill_mock`` for workers that have a real
``skill_spec``: it runs the spec through the SAME interpreter as production on a
sample fixture, then evaluates the acceptance criteria. The result is honest:

- ``pass``      — executed AND every acceptance criterion met (advisory ones noted);
- ``fail``      — executed but an acceptance criterion was violated;
- ``error``     — the spec could not run (invalid spec, unknown kind, unresolved
                  ref, gated code-gen) — never reported as pass;
- ``simulated`` — a ``fetch`` had no data pre-activation, or an ``llm_generate``
                  step ran on its fail-closed mock (trial never calls the real
                  LLM); the run is a mock, shown as "Mô phỏng (dữ liệu mẫu)",
                  never a silent green (nor a false red on mock output).

There is no real-mode toggle and no fallback path: if anything is missing the
status reflects it. This is the contract that closes the verify loop.
"""

from __future__ import annotations

import difflib
import re
from typing import Any

from services.runtime.operations import FetchNotAvailable, OperationError
from services.runtime.operations._derive_dates import MissingDateFormats
from .acceptance import evaluate_acceptance
from .expr_engine import ExprEngine
from .interpreter import CodeGenNotApproved, Interpreter, InterpreterError

#: A single-quoted column token inside an op error message (e.g. ...field 'Doanh số'...).
_QUOTED_COL_RE = re.compile(r"'([^']{1,80})'")


def _error_meta(exc: Exception, *, include_resolution_hints: bool = False) -> dict:
    """Structured, DISPLAY-ONLY envelope for a failed op — so the trial UI can render a
    friendly message + a CTA instead of a raw exception string. Reads ONLY fields the
    exception already carries (``OperationError.kind``/``op_id``, the interpreter-attached
    ``available_columns``); the raw ``str(exc)`` is preserved in ``detail`` (fail-loud, for
    dev/logs). ``did_you_mean`` is a best-effort difflib nearest-column hint (stdlib,
    display-only — NEVER applied to the engine); on any doubt it stays ``None`` and the FE
    falls back to listing ``available_columns``."""
    cols = getattr(exc, "available_columns", None)
    did_you_mean = None
    if isinstance(cols, list) and cols:
        try:
            m = _QUOTED_COL_RE.search(str(exc))
            if m and m.group(1) not in cols:
                near = difflib.get_close_matches(m.group(1), cols, n=1, cutoff=0.6)
                did_you_mean = near[0] if near else None
        except Exception:  # noqa: BLE001 - a display hint must never break the trial
            did_you_mean = None
    meta: dict = {
        "error_code": getattr(exc, "kind", None) or "EXEC_ERROR",
        "op_id": getattr(exc, "op_id", None),
        "available_columns": cols,
        "did_you_mean": did_you_mean,
        "detail": str(exc),
    }
    # spec derive-date-format R-7 / OQ-1: a derive that reads a TEXT date column with no
    # declared format fails LOUD with the machine-readable column list. Surface it here so
    # the FE can name exactly which column(s) still need a format (and, where the picker is
    # in view, flag their format input) — the backstop for an LLM that missed the column.
    if isinstance(exc, MissingDateFormats) and isinstance(exc.columns, list) and exc.columns:
        meta["missing_date_formats"] = list(exc.columns)
        if include_resolution_hints:
            meta["error_code"] = "DATE_FORMAT_NEEDED"
            meta["column"] = exc.columns[0]
    elif include_resolution_hints and getattr(exc, "error_code", None):
        meta["error_code"] = exc.error_code
        if getattr(exc, "ref", None):
            meta["input_ref"] = exc.ref
    return meta


async def contract_trial_runner(
    skill_spec: dict,
    fixture_inputs: dict[str, Any],
    *,
    expr: ExprEngine | None = None,
    extra: dict[str, Any] | None = None,
    fetch_data: dict[str, Any] | None = None,
) -> dict:
    """Execute ``skill_spec`` on ``fixture_inputs`` and evaluate acceptance.

    ``fetch_data`` (R-11 D2 / Mode B) is the REAL data downloaded by replaying a
    taught browser recording — ``{op_id: DataFrame}``, produced by
    ``resolve_browser_recording_fetch_data`` exactly as the production
    ``run_skill_spec`` activity does (workflow.py:791). When supplied, the
    interpreter's ``fetch`` op returns that downloaded frame instead of raising
    ``FetchNotAvailable`` — so the recording-backed skill executes for REAL and
    earns a genuine pass/fail, never a "simulated". When NOT supplied (Mode A, or a
    Mode-B skill whose recording/session is missing), a recording fetch op has no
    data and the op honestly fail-closes to ``FetchNotAvailable`` → status
    ``simulated`` (never a false green).
    """
    interp = Interpreter(expr=expr)
    # Pre-activation: mark the run as a TRIAL so cost/non-deterministic ops fail
    # closed to a deterministic mock instead of hitting a real provider. The
    # ``llm_generate`` op honours this flag — it NEVER calls the real LLM on
    # sample data (W4 T-4.1 / spec AC-7.1). Other ops ignore it.
    trial_extra = dict(extra or {})
    trial_extra["trial"] = True
    # R-11 D2: thread the recording-replay download(s) into the SAME channel the
    # production activity uses (``ctx.extra["fetch_data"][op_id]`` — operations/
    # fetch.py:28). Merge (never clobber) any fetch_data the caller already put in
    # ``extra``; a live-injected frame for an op wins over nothing.
    if fetch_data:
        merged = dict(trial_extra.get("fetch_data") or {})
        for op_id, frame in fetch_data.items():
            merged.setdefault(op_id, frame)
        trial_extra["fetch_data"] = merged
    # Pre-seed the simulation marker LIST here: the interpreter shallow-copies
    # ``extra``, so sharing the list reference is what lets a mocked llm_generate
    # op report back (it appends its op_id). Non-empty after the run → the trial
    # output contains mock generations → status "simulated", never pass/fail.
    llm_simulated: list[str] = []
    trial_extra["_llm_simulated"] = llm_simulated
    try:
        result = await interp.run_skill_spec(skill_spec, fixture_inputs, extra=trial_extra)
    except FetchNotAvailable as exc:
        return {
            "status": "simulated",
            "mode": "simulated",
            "output_summary": f"Mô phỏng (dữ liệu mẫu) — fetch chưa chạy được: {exc}",
            "error_meta": {"error_code": "fetch", "op_id": getattr(exc, "op_id", None),
                           "detail": str(exc)},
            "acceptance": [],
        }
    except (InterpreterError, OperationError, CodeGenNotApproved) as exc:
        return {
            "status": "error",
            "mode": "executed",
            "output_summary": str(exc),
            "error": "EXEC_ERROR",
            "error_meta": _error_meta(exc),
            "acceptance": [],
        }

    report = evaluate_acceptance(skill_spec, result.outputs, expr_engine=interp.expr)
    status = "pass" if report.passed else "fail"
    mode = "executed"
    acceptance = [
        {"id": r.id, "kind": r.kind, "passed": r.passed, "detail": r.detail}
        for r in report.results
    ]
    summary = report.summary if report.results else _describe_outputs(result.outputs)
    if llm_simulated:
        # An ``llm_generate`` step ran fail-closed on a mock (trial / LLM_MOCK /
        # no key) — the outputs contain placeholder generations, so acceptance
        # verdicts on them are meaningless. Same honest contract as the fetch
        # path above (AC-7.1): "Mô phỏng", never a silent green OR a false red
        # (e.g. a taxonomy invariant failing on the mock label).
        status = "simulated"
        mode = "simulated"
        ops = ", ".join(dict.fromkeys(llm_simulated))
        summary = (
            f"Mô phỏng (dữ liệu mẫu) — bước AI ({ops}) chạy mô phỏng, "
            f"chưa gọi model thật. {summary}"
        )
    out: dict[str, Any] = {
        "status": status,
        "mode": mode,
        "output_summary": summary,
        "acceptance": acceptance,
        # The raw produced frames ({output_name: DataFrame}) — the trial runner threads
        # these to downstream workers so a multi-skill trial CHAINS real outputs (the
        # production blackboard ${ref} behaviour) instead of running each skill on an
        # independent synthetic fixture (which mismatched upstream-produced columns/types).
        # NOT JSON-serializable → the runner must consume + drop these before persisting.
        "outputs": result.outputs,
    }
    if result.warnings:
        out["warnings"] = result.warnings
    return out


def _describe_outputs(outputs: dict[str, Any]) -> str:
    import pandas as pd

    # End-user-facing trial summary (the wizard "Thử nghiệm" result column): plain
    # Vietnamese dimensions, NOT the internal output name (e.g. "transform_1_filter_out")
    # which is meaningless to a non-technical user.
    parts: list[str] = []
    for _name, value in outputs.items():
        frame = value if isinstance(value, pd.DataFrame) else getattr(value, "frame", None)
        if isinstance(frame, pd.DataFrame):
            parts.append(f"{len(frame)} dòng × {len(frame.columns)} cột")
        else:
            parts.append("đã tạo kết quả")
    return "; ".join(parts) or "đã chạy (không có đầu ra)"


__all__ = ["contract_trial_runner"]
