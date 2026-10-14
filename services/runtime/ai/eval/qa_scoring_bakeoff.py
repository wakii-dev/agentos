"""D8 — generic model×case bake-off / golden-calibration harness for QA scoring.

Formalises the throwaway POC scorer (repo-root ``score_run.py`` + the gitignored
``tmp/qa_*_e2e.py``) into a REUSABLE, config-driven harness that lives with the
other eval tools (``services/runtime/ai/eval/``).

What it does (all generic — the pharmacist rubric is just one ``RubricConfig``):

    given (rubric, list[cases], list[model tiers])
      → for every (model_tier × case): run the LLM judge + deterministic aggregate
      → collect a cell {model, case_id, total, per_step, latency, intent}
      → OPTIONALLY, when a human-golden file is supplied, compute per-step MAE,
        total MAE and agreement of each model vs the human scores.

The golden file is DEFERRED (a human labels it later); the harness must accept it
WITHOUT any code change — so ``compute_calibration`` is a pure function keyed off a
golden dict, and the CLI takes ``--golden <path>``. Until a golden exists the
harness still produces the raw bake-off table (model×case scores + latency).

Design (mirrors the ScoringPipeline seams so it is testable without an LLM/DB):
    * ``run_bakeoff`` takes an injectable ``evaluate_fn`` (default
      :func:`~services.runtime.scoring.evaluate.evaluate_rubric`) and ``service`` —
      a mock judge is a drop-in, so the aggregation + MAE math unit-test with no LLM.
    * ``cases_from_input`` reuses the D5 ``fetch_conversations`` connector, so the
      CLI can bake off over xlsx / pg cases with zero new IO code (DRY).
    * MAE / agreement arithmetic is factored into small PURE functions
      (:func:`_mae`, :func:`compute_calibration`) so it is exactly unit-tested.

No use-case text lives here; nothing is per-case hardcoded (architecture-conformance
§1). The golden dataset itself is customer-labelled data → it is NEVER committed
(the case xlsx + any golden under docs/requirements/** stays gitignored).
"""
from __future__ import annotations

import argparse
import json
import logging
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable

from services.runtime.scoring import (
    InputConfig,
    RubricConfig,
    aggregate,
    evaluate_rubric,
    fetch_conversations,
    pharma_chat_v1,
)

logger = logging.getLogger("agentops.eval.qa_bakeoff")

# The judge signature — mirrors evaluate_rubric so the real judge is the default and
# a mock is a drop-in for tests.
EvaluateFn = Callable[..., dict[str, Any]]


# ── Data shapes ───────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class BakeoffCase:
    """One conversation/document to score. ``intent`` is optional (let the judge
    classify when ``None``)."""
    case_id: str
    text: str
    intent: str | None = None


@dataclass(frozen=True)
class BakeoffCell:
    """The result of scoring ONE case with ONE model tier."""
    model_tier: str
    model_id: str
    case_id: str
    intent: str
    total: float
    max_total: float
    per_step: dict[str, float]  # {step_id: score}
    latency_s: float
    error: str = ""


@dataclass(frozen=True)
class ModelCalibration:
    """How well one model tier agrees with the human golden scores."""
    model_tier: str
    n_cases: int              # cases that had a golden entry
    total_mae: float          # mean |model_total - human_total|
    per_step_mae: dict[str, float]  # {step_id: mean |model - human|}
    agreement: float          # fraction of cases within ``tolerance`` on total


@dataclass(frozen=True)
class BakeoffReport:
    """The full bake-off outcome — the raw cells plus (optional) per-model
    calibration vs a human golden."""
    rubric_id: str
    tiers: list[str]
    cases: int
    cells: list[BakeoffCell]
    calibration: dict[str, ModelCalibration] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "rubric_id": self.rubric_id,
            "tiers": self.tiers,
            "cases": self.cases,
            "cells": [asdict(c) for c in self.cells],
            "calibration": {k: asdict(v) for k, v in self.calibration.items()},
        }


# ── Core: run the model×case grid ─────────────────────────────────────────────


def _resolve_model_id(tier: str) -> str:
    """Best-effort provenance: the concrete model id a tier resolves to. Never
    fails the run (falls back to the tier name on any config-read error)."""
    try:
        from services.api.config import get_llm_tier_config

        return get_llm_tier_config(tier).get("model", tier)
    except Exception:  # noqa: BLE001 - provenance only
        return tier


def run_bakeoff(
    rubric: RubricConfig,
    cases: list[BakeoffCase],
    tiers: list[str],
    *,
    evaluate_fn: EvaluateFn | None = None,
    service: Any = None,
) -> list[BakeoffCell]:
    """Score every (tier × case) and return one :class:`BakeoffCell` each.

    The LLM judges per-step (via ``evaluate_fn``); :func:`aggregate` computes the
    deterministic total. A failing cell is captured (``error`` set, ``total=0``) so
    one bad case never aborts the whole grid.
    """
    evaluate_fn = evaluate_fn or evaluate_rubric
    cells: list[BakeoffCell] = []
    for tier in tiers:
        model_id = _resolve_model_id(tier)
        for case in cases:
            t0 = time.perf_counter()
            try:
                ev = evaluate_fn(
                    case.text, rubric, tier=tier, intent=case.intent, service=service,
                )
                result = aggregate(
                    rubric=rubric,
                    intent=ev["intent"],
                    per_step=ev["per_step"],
                    communication_deduction=ev.get("communication_deduction", 0.0),
                    critical_pct=ev.get("critical_pct", 0.0),
                    critical_reason=ev.get("critical_reason", ""),
                )
                latency = time.perf_counter() - t0
                cells.append(BakeoffCell(
                    model_tier=tier,
                    model_id=model_id,
                    case_id=case.case_id,
                    intent=result.intent,
                    total=result.total,
                    max_total=result.max_total,
                    per_step={s.step_id: s.score for s in result.steps},
                    latency_s=round(latency, 3),
                ))
            except Exception as exc:  # noqa: BLE001 - capture, don't abort the grid
                latency = time.perf_counter() - t0
                logger.warning("bakeoff cell failed tier=%s case=%s: %s", tier, case.case_id, exc)
                cells.append(BakeoffCell(
                    model_tier=tier, model_id=model_id, case_id=case.case_id,
                    intent="", total=0.0, max_total=rubric.total_max, per_step={},
                    latency_s=round(latency, 3), error=str(exc),
                ))
    return cells


# ── Golden calibration (pure, unit-tested arithmetic) ──────────────────────────


def load_golden(path: str | Path) -> dict[str, dict[str, Any]]:
    """Load a human-golden score file (deferred artifact).

    Schema (generic, rubric-agnostic)::

        { "<case_id>": {"total": <number>, "per_step": {"<step_id>": <number>, ...}},
          ... }

    ``per_step`` is optional per case (total-only golden is allowed). Returns ``{}``
    for a missing/empty path so the harness stays runnable before a golden exists.
    """
    if not path:
        return {}
    p = Path(path)
    if not p.exists():
        logger.warning("golden file not found: %s (skipping calibration)", p)
        return {}
    data = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"golden file must be a JSON object keyed by case_id: {p}")
    return data


def _mae(pairs: list[tuple[float, float]]) -> float:
    """Mean absolute error over (predicted, actual) pairs. ``0.0`` for no pairs."""
    if not pairs:
        return 0.0
    return round(sum(abs(a - b) for a, b in pairs) / len(pairs), 4)


def compute_calibration(
    cells: list[BakeoffCell],
    golden: dict[str, dict[str, Any]],
    *,
    tolerance: float = 1.0,
) -> dict[str, ModelCalibration]:
    """Per model tier, compare bake-off cells to the human golden.

    For each tier: total MAE = mean |model_total − human_total| over cases present in
    both; per-step MAE = mean |model − human| per step id; agreement = fraction of
    cases whose total is within ``tolerance`` of the human total. Cases missing from
    the golden (or errored cells) are skipped. Pure — no IO.
    """
    if not golden:
        return {}
    by_tier: dict[str, list[BakeoffCell]] = {}
    for c in cells:
        by_tier.setdefault(c.model_tier, []).append(c)

    out: dict[str, ModelCalibration] = {}
    for tier, tier_cells in by_tier.items():
        total_pairs: list[tuple[float, float]] = []
        step_pairs: dict[str, list[tuple[float, float]]] = {}
        within = 0
        n = 0
        for c in tier_cells:
            g = golden.get(c.case_id)
            if not g or c.error:
                continue
            n += 1
            h_total = float(g.get("total", 0.0) or 0.0)
            total_pairs.append((c.total, h_total))
            if abs(c.total - h_total) <= tolerance:
                within += 1
            for step_id, h_score in (g.get("per_step") or {}).items():
                if step_id in c.per_step:
                    step_pairs.setdefault(step_id, []).append(
                        (c.per_step[step_id], float(h_score or 0.0))
                    )
        per_step_mae = {sid: _mae(pairs) for sid, pairs in step_pairs.items()}
        out[tier] = ModelCalibration(
            model_tier=tier,
            n_cases=n,
            total_mae=_mae(total_pairs),
            per_step_mae=per_step_mae,
            agreement=round(within / n, 4) if n else 0.0,
        )
    return out


def bake_off(
    rubric: RubricConfig,
    cases: list[BakeoffCase],
    tiers: list[str],
    *,
    golden: dict[str, dict[str, Any]] | None = None,
    evaluate_fn: EvaluateFn | None = None,
    service: Any = None,
    tolerance: float = 1.0,
) -> BakeoffReport:
    """End-to-end: run the grid, then calibrate vs golden when one is provided."""
    cells = run_bakeoff(rubric, cases, tiers, evaluate_fn=evaluate_fn, service=service)
    calibration = compute_calibration(cells, golden or {}, tolerance=tolerance)
    return BakeoffReport(
        rubric_id=rubric.id, tiers=list(tiers), cases=len(cases),
        cells=cells, calibration=calibration,
    )


# ── Case loading (reuses the D5 fetch connector — DRY) ────────────────────────


def cases_from_input(input_cfg: InputConfig, *, dsn: str | None = None) -> list[BakeoffCase]:
    """Load cases via the generic D5 fetch connector (xlsx / pg / …). Reuses the
    existing IO so the bake-off adds no new reader (DRY)."""
    records = fetch_conversations(input_cfg, dsn=dsn)
    return [BakeoffCase(case_id=r.id, text=r.text, intent=r.intent or None) for r in records]


# ── CLI ────────────────────────────────────────────────────────────────────────


def _print_report(report: BakeoffReport) -> None:
    print(f"rubric={report.rubric_id}  tiers={report.tiers}  cases={report.cases}")
    print("=" * 88)
    print(f"{'tier':<10} {'case_id':<26} {'intent':<14} {'total':>6} {'max':>5} {'lat(s)':>7}")
    for c in report.cells:
        flag = f"  ERR {c.error[:40]}" if c.error else ""
        print(f"{c.model_tier:<10} {c.case_id[:26]:<26} {c.intent[:14]:<14} "
              f"{c.total:>6.2f} {c.max_total:>5.1f} {c.latency_s:>7.2f}{flag}")
    if report.calibration:
        print("=" * 88)
        print("CALIBRATION vs golden:")
        for tier, cal in report.calibration.items():
            print(f"  {tier:<10} n={cal.n_cases} total_MAE={cal.total_mae} "
                  f"agreement={cal.agreement}  per_step_MAE={cal.per_step_mae}")


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint. Example::

        python -m services.runtime.ai.eval.qa_scoring_bakeoff \
            --input '{"source":"xlsx","conn":{"path":"<file>.xlsx"},
                      "fields":{"id":"session_id","text":"full_conversation"}}' \
            --tiers standard,heavy --golden path/to/golden.json --out report.json
    """
    ap = argparse.ArgumentParser(description="QA scoring model×case bake-off / golden calibration")
    ap.add_argument("--input", help="InputConfig JSON (D5 fetch connector). Omit for --demo.")
    ap.add_argument("--tiers", default="standard", help="comma-separated LLM tiers (light|standard|heavy)")
    ap.add_argument("--golden", default="", help="path to human-golden score JSON (optional/deferred)")
    ap.add_argument("--tolerance", type=float, default=1.0, help="total-score agreement tolerance")
    ap.add_argument("--dsn", default=None, help="Postgres DSN override (pg input source)")
    ap.add_argument("--out", default="", help="write the report JSON to this path")
    ap.add_argument("--demo", action="store_true", help="use the seed pharma_chat_v1 rubric fixture")
    args = ap.parse_args(argv)

    logging.basicConfig(level=logging.INFO)
    rubric = pharma_chat_v1()  # any RubricConfig; the seed fixture is the default
    tiers = [t.strip() for t in args.tiers.split(",") if t.strip()]
    if not args.input:
        ap.error("--input is required (an InputConfig JSON describing the cases)")
    cases = cases_from_input(InputConfig.from_dict(json.loads(args.input)), dsn=args.dsn)
    golden = load_golden(args.golden)
    report = bake_off(rubric, cases, tiers, golden=golden, tolerance=args.tolerance)
    _print_report(report)
    if args.out:
        Path(args.out).write_text(json.dumps(report.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\nreport written → {args.out}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())


__all__ = [
    "BakeoffCase", "BakeoffCell", "ModelCalibration", "BakeoffReport",
    "run_bakeoff", "compute_calibration", "load_golden", "bake_off", "cases_from_input",
]
