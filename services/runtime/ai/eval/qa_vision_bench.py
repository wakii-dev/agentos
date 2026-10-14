"""V4 (Stage-4 vision) — text-tier vs vision-tier benchmark on image conversations.

A thin runner (reuses the D5 fetch connector + D3 judge + D4 aggregate — no new IO,
DRY) that answers the question Stage-4 exists to answer: *does routing an
image-bearing conversation to a vision-language model change the score, and can the
VL model read a photo the text model cannot?*

For every case that carries ≥1 image url it scores TWO arms with the SAME rubric:

    * ``text``   — ``evaluate_rubric(text, rubric, tier=text_tier, use_vision=False)``
                   the text model, images IGNORED (it only sees the transcript).
    * ``vision`` — ``evaluate_rubric(text, rubric, vision_tier=vision_tier,
                   use_vision=True)`` the VL model, images ATTACHED.

then reports per-case ``delta = vision_total − text_total`` and each arm's latency,
plus a verdict flagging the case(s) where the two disagree most (the vision model
saw something in the photo the text model missed). Everything is generic — the
pharmacist rubric is just one ``RubricConfig``; nothing per-case is hardcoded.

Testable without an LLM: ``run_vision_bench`` takes an injectable ``evaluate_fn`` so
the arm/delta bookkeeping unit-tests with a mock judge (no network).
"""
from __future__ import annotations

import argparse
import json
import logging
import time
from dataclasses import asdict, dataclass
from typing import Any, Callable

from services.runtime.scoring import (
    InputConfig,
    RubricConfig,
    aggregate,
    evaluate_rubric,
    extract_image_urls,
    pharma_chat_v1,
)

logger = logging.getLogger("agentops.eval.qa_vision_bench")

EvaluateFn = Callable[..., dict[str, Any]]


@dataclass(frozen=True)
class VisionBenchRow:
    """One image case scored on both arms. ``delta`` = vision − text total."""
    case_id: str
    n_images: int
    intent_text: str
    intent_vision: str
    text_total: float
    vision_total: float
    delta: float
    max_total: float
    text_latency_s: float
    vision_latency_s: float
    text_error: str = ""
    vision_error: str = ""


def _score_arm(
    text: str, rubric: RubricConfig, *, tier: str, vision_tier: str,
    use_vision: bool, evaluate_fn: EvaluateFn, service: Any,
    metadata: dict | None = None,
) -> tuple[float, str, float, str]:
    """Score ONE arm → ``(total, intent, latency_s, error)``. A failure is captured
    (never aborts the grid): ``error`` set, ``total=0``. ``metadata`` is threaded to
    the judge so it satisfies the LLM dataset-gate (dataset_kind) when the deploy runs
    synthetic-only."""
    t0 = time.perf_counter()
    try:
        ev = evaluate_fn(
            text, rubric, tier=tier, vision_tier=vision_tier,
            use_vision=use_vision, service=service, metadata=metadata,
        )
        result = aggregate(
            rubric=rubric, intent=ev["intent"], per_step=ev["per_step"],
            communication_deduction=ev.get("communication_deduction", 0.0),
            critical_pct=ev.get("critical_pct", 0.0),
            critical_reason=ev.get("critical_reason", ""),
        )
        return result.total, result.intent, round(time.perf_counter() - t0, 3), ""
    except Exception as exc:  # noqa: BLE001 - capture, don't abort
        logger.warning("vision-bench arm failed use_vision=%s: %s", use_vision, exc)
        return 0.0, "", round(time.perf_counter() - t0, 3), str(exc)


def run_vision_bench(
    rubric: RubricConfig,
    cases: list[Any],
    *,
    text_tier: str = "standard",
    vision_tier: str = "vision",
    evaluate_fn: EvaluateFn | None = None,
    service: Any = None,
    metadata: dict | None = None,
) -> list[VisionBenchRow]:
    """Score every image-bearing case on the text arm and the vision arm.

    ``cases`` are anything with ``.case_id`` + ``.text`` (e.g. the bake-off
    ``BakeoffCase``); cases with NO image url are skipped (the benchmark is about
    images). Returns one :class:`VisionBenchRow` per image case. ``metadata`` (e.g.
    ``{"dataset_kind":"synthetic"}``) is threaded to the judge to satisfy the LLM
    dataset-gate under a synthetic-only deploy."""
    evaluate_fn = evaluate_fn or evaluate_rubric
    rows: list[VisionBenchRow] = []
    for case in cases:
        urls = extract_image_urls(case.text)
        if not urls:
            continue
        t_total, t_intent, t_lat, t_err = _score_arm(
            case.text, rubric, tier=text_tier, vision_tier=vision_tier,
            use_vision=False, evaluate_fn=evaluate_fn, service=service, metadata=metadata,
        )
        v_total, v_intent, v_lat, v_err = _score_arm(
            case.text, rubric, tier=text_tier, vision_tier=vision_tier,
            use_vision=True, evaluate_fn=evaluate_fn, service=service, metadata=metadata,
        )
        rows.append(VisionBenchRow(
            case_id=case.case_id, n_images=len(urls),
            intent_text=t_intent, intent_vision=v_intent,
            text_total=t_total, vision_total=v_total,
            delta=round(v_total - t_total, 3), max_total=rubric.total_max,
            text_latency_s=t_lat, vision_latency_s=v_lat,
            text_error=t_err, vision_error=v_err,
        ))
    return rows


def _print_bench(rows: list[VisionBenchRow], *, text_tier: str, vision_tier: str) -> None:
    print(f"text_tier={text_tier}  vision_tier={vision_tier}  image_cases={len(rows)}")
    print("=" * 92)
    print(f"{'case_id':<24} {'imgs':>4} {'text':>6} {'vision':>7} {'delta':>7} "
          f"{'t_lat':>7} {'v_lat':>7}")
    for r in rows:
        flag = ""
        if r.text_error or r.vision_error:
            flag = "  ERR"
        print(f"{r.case_id[:24]:<24} {r.n_images:>4} {r.text_total:>6.2f} "
              f"{r.vision_total:>7.2f} {r.delta:>+7.2f} {r.text_latency_s:>7.2f} "
              f"{r.vision_latency_s:>7.2f}{flag}")
    if rows:
        biggest = max(rows, key=lambda r: abs(r.delta))
        print("=" * 92)
        if abs(biggest.delta) > 0:
            print(f"VISION ADVANTAGE: case {biggest.case_id} delta={biggest.delta:+.2f} "
                  f"(vision {biggest.vision_total:.2f} vs text {biggest.text_total:.2f}) — "
                  "the VL model scored the photo content the text model could not read.")
        else:
            print("No score delta on these cases (text and vision agreed).")


def main(argv: list[str] | None = None) -> int:
    """CLI. Example::

        python -m services.runtime.ai.eval.qa_vision_bench \
            --input '{"source":"xlsx","conn":{"path":"<cases>.xlsx"},
                      "fields":{"id":"session_id","text":"full_conversation"}}' \
            --text-tier standard --vision-tier vision --out bench.json
    """
    from services.runtime.ai.eval.qa_scoring_bakeoff import cases_from_input

    ap = argparse.ArgumentParser(description="QA scoring text-vs-vision benchmark on image cases")
    ap.add_argument("--input", required=True, help="InputConfig JSON (D5 fetch connector)")
    ap.add_argument("--text-tier", default="standard", help="text LLM tier (no images)")
    ap.add_argument("--vision-tier", default="vision", help="vision LLM tier (images attached)")
    ap.add_argument("--dsn", default=None, help="Postgres DSN override (pg input source)")
    ap.add_argument("--dataset-kind", default="synthetic",
                    help="LLM dataset-gate kind threaded to the judge (synthetic|demo|production)")
    ap.add_argument("--out", default="", help="write the benchmark JSON to this path")
    args = ap.parse_args(argv)

    logging.basicConfig(level=logging.INFO)
    rubric = pharma_chat_v1()
    cases = cases_from_input(InputConfig.from_dict(json.loads(args.input)), dsn=args.dsn)
    rows = run_vision_bench(rubric, cases, text_tier=args.text_tier, vision_tier=args.vision_tier,
                            metadata={"dataset_kind": args.dataset_kind})
    _print_bench(rows, text_tier=args.text_tier, vision_tier=args.vision_tier)
    if args.out:
        from pathlib import Path

        Path(args.out).write_text(
            json.dumps([asdict(r) for r in rows], ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"\nbenchmark written → {args.out}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())


__all__ = ["VisionBenchRow", "run_vision_bench"]
