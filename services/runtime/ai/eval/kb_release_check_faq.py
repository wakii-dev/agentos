"""Release-check step ``faq-golden`` (spec kb-faq-admin-restore R-1, T-12).

The FAQ-generation golden is a release gate (RCA §6): a change of model, tier, prompt,
``extra_body``, payload or gate of ``kb_derive`` must not ship when the generated FAQ got
worse than v2. Running that golden takes ~20 documents through ingest + kb_derive on
the worker (tens of minutes), so — like the declarative gate mode — this step does NOT
measure: it grades a run that ``kb_faq_golden_run`` + ``kb_faq_golden_score`` already
produced, passed as ``--faq-golden-run DIR`` (default ``<evidence dir>/faq-golden``).

Grading is re-derived, never trusted: the limits are read from the SHIPPED
``thresholds.yaml: kb_faq_golden.gates`` and applied to the run's ``overall`` numbers
through the scorer's own :func:`kb_faq_golden_score.gate_rows` (one rule), so a run
scored against an older or locally edited gate file cannot pass on its own say-so.
Any extra non-PASS row the scorer recorded (a manifest document missing from the run)
is carried over.

Outcomes: PASS only when every row is PASS. FAIL on a miss, AND — fail-loud, never
SKIP — when the run dir or its ``scores.json`` is missing, unreadable, or a gate is
NOT_CHECKABLE: "Không kiểm được" is never "Đạt".
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .kb_release_check_steps import FAIL, PASS, Context, StepResult, result

STEP_NAME = "faq-golden"
#: Evidence-dir sub-directory used when ``--faq-golden-run`` is not given.
DEFAULT_SUBDIR = "faq-golden"


@dataclass(frozen=True)
class FaqContext(Context):
    """:class:`Context` + the scored FAQ golden run (``--faq-golden-run``). A subclass
    here because ``kb_release_check_steps`` is at its 500-LOC budget (AD-2)."""

    faq_golden_run: str | None = None


def run_dir_of(ctx: Context) -> Path:
    """The scored FAQ golden run this check grades (``--faq-golden-run``)."""
    explicit = getattr(ctx, "faq_golden_run", None)
    return Path(explicit) if explicit else ctx.out / DEFAULT_SUBDIR


def grade(scores: dict[str, Any], gates: dict[str, Any]) -> list[dict[str, Any]]:
    """Gate rows for ``scores`` under ``gates`` (+ the scorer's extra non-PASS rows)."""
    from .kb_faq_golden_score import gate_rows

    rows = gate_rows(scores.get("overall") or {}, gates)
    known = {r["metric"] for r in rows}
    rows += [dict(r) for r in scores.get("gates") or []
             if r.get("metric") not in known and r.get("status") != PASS]
    return rows


def step_faq_golden(ctx: Context) -> StepResult:
    """Grade the scored FAQ golden run against the shipped thresholds."""
    from .kb_faq_golden_metrics import load_config

    run_dir = run_dir_of(ctx)
    scores_path = run_dir / "scores.json"
    if not scores_path.is_file():
        return result(STEP_NAME, FAIL,
                      f"no scored FAQ golden at {scores_path} — run kb_faq_golden_run + "
                      "kb_faq_golden_score and pass --faq-golden-run DIR (not measured "
                      "is not a pass)", run=str(run_dir))
    try:
        scores = json.loads(scores_path.read_text(encoding="utf-8"))
        gates = load_config()["gates"]
    except (OSError, ValueError) as exc:
        return result(STEP_NAME, FAIL, f"cannot grade {scores_path}: "
                      f"{type(exc).__name__}: {exc}", run=str(run_dir))
    rows = grade(scores if isinstance(scores, dict) else {}, gates)
    bad = [r for r in rows if r.get("status") != PASS]
    details = {"run": str(run_dir), "gates": rows,
               "embedding_model": scores.get("embedding_model"),
               "variant": {k: (v or {}).get("value")
                           for k, v in (scores.get("variant") or {}).items()
                           if str(k).startswith("kb.faq.")}}
    if bad:
        return result(STEP_NAME, FAIL, "; ".join(
            f"{r['metric']} = {r.get('observed')} ({r.get('status')}, needs {r.get('limit')})"
            for r in bad), **details)
    return result(STEP_NAME, PASS, f"{len(rows)} FAQ golden gates pass ({run_dir.name})",
                  **details)


__all__ = ["DEFAULT_SUBDIR", "FaqContext", "STEP_NAME", "grade", "run_dir_of", "step_faq_golden"]
