"""Evidence-gate bake-off — which gate implementation should we deploy? (T-12).

    python -m services.runtime.ai.eval.kb_bakeoff --out tmp/bakeoff
    python -m services.runtime.ai.eval.kb_bakeoff --jsonl data/knowledge-base/golden/gate.jsonl

ADR-0049 §4 refuses to pick a decision model off a leaderboard: the published
boards have no Vietnamese column and the source self-declares BETA. So the model
is chosen by MEASUREMENT on a Vietnamese labelled set (:mod:`.kb_bakeoff_data`),
over four axes:

==============  ==============================================================
accuracy        share of items whose verdict at the candidate's threshold
                matches the gold label — plus precision/recall on *refuse*,
                because R-15's target is "≥ 80% of refusals stop at the gate"
calibration     **ECE** over :data:`BINS` reliability bins. A gate is a
                THRESHOLD on a probability, so a miscalibrated 0.9 is worse
                than a well-calibrated 0.6. This is the axis a pure accuracy
                bake-off misses, and the reason a YES/NO classifier (score
                1.0 or 0.0, nothing in between) scores badly here by design
latency         p50 / p95 per item — the gate sits on a live user turn
cost            summed from ``ai_invocations`` over the run window, so the
                figure is the audited one rather than an estimate
==============  ==============================================================

Candidates (``--candidates``; default: everything that can run):

``e5_knn``
    The retrieval signal alone — cosine(question, best passage) through the
    configured embedding provider. Zero marginal cost; the baseline a model has
    to beat to justify a GPU (spec OQ-12).
``decision``
    The decision tier (:mod:`services.runtime.ai.llm_decision`) — ``P(YES)``
    from logprobs. SKIPPED with a recorded reason while ``LLM_DECISION_ENABLED``
    is unset, which is the state the platform ships in today (spec T-13).
``light_llm``
    The ``light`` generation tier asked for one word — the degrade candidate
    ADR-0049 §5 names.

**Tests never call a paid API.** Candidates are plain injectable objects
(:class:`Candidate`), so the unit tests drive the whole scoring + report path
with local fakes; only a human running the CLI against a configured endpoint
makes a network call.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence

from services.time_utils import utc_now_iso

from .kb_bakeoff_data import GateItem, load_jsonl_items, load_pack_items

#: Reliability-diagram bins (10 × 0.1) — the ECE denominator.
BINS = 10

#: Decision threshold for a candidate that does not declare one.
DEFAULT_THRESHOLD = 0.5

#: Default cosine cut for the kNN baseline. Provisional like τ itself: the point
#: of the bake-off is to replace both with measured values (ADR-0049 §4).
E5_THRESHOLD_DEFAULT = 0.6

#: ``ai_invocations.feature`` the light-tier classifier bills to — distinct from
#: the chatbot's own feature so bake-off spend stays separable in the audit.
LIGHT_FEATURE = "kb_gate_classify"


# ── candidates ───────────────────────────────────────────────────────────────


@dataclass
class Candidate:
    """One gate implementation under test.

    ``score`` returns ``P(sufficient)`` in ``[0, 1]``, or ``None`` when this
    candidate cannot judge the item — counted as a SKIP, never as a wrong
    answer, so a partially-available candidate is not flattered or punished.
    ``threshold`` is the cut it would deploy with. ``unavailable`` carries a
    human-readable reason when the candidate cannot run at all.
    """

    name: str
    score: Callable[[GateItem], float | None]
    threshold: float = DEFAULT_THRESHOLD
    note: str = ""
    unavailable: str = ""
    #: ``ai_invocations.feature`` values this candidate bills to (cost join).
    cost_features: tuple[str, ...] = ()


def e5_knn_candidate(threshold: float = E5_THRESHOLD_DEFAULT) -> Candidate:
    """Cosine(question, best passage) through the configured embedding provider.

    Uses the asymmetric e5 prefixes (``query:`` / ``passage:``) from the shared
    :mod:`services.runtime.knowledge.embedding` helpers, so the number describes
    the SAME vector space production retrieval uses. Under the mock backend (CI)
    the score is hash noise — there, the harness is what is under test, not a
    model.
    """
    def _score(item: GateItem) -> float | None:
        from services.runtime.knowledge.embedding import (
            get_embedding_provider, instruction_prefix,
        )

        texts = [str(p.get("text") or "") for p in item.passages if p.get("text")]
        if not texts:
            return None
        provider = get_embedding_provider()
        model = str(getattr(provider, "model_id", ""))
        q_vec = provider.embed(
            [instruction_prefix(model, "query") + item.question], kind="query")[0]
        p_prefix = instruction_prefix(model, "passage")
        p_vecs = provider.embed([p_prefix + t for t in texts], kind="passage")
        best = max(sum(a * b for a, b in zip(q_vec, vec)) for vec in p_vecs)
        # Vectors are L2-normalised, so the dot product is a cosine in [-1, 1];
        # rescale to [0, 1] to be comparable with a probability.
        return max(0.0, min(1.0, (best + 1.0) / 2.0))

    return Candidate(
        name="e5_knn", score=_score, threshold=threshold,
        note="cosine(question, best passage), rescaled to [0,1]")


def decision_candidate() -> Candidate:
    """The decision tier reading ``P(YES)`` from logprobs (ADR-0049)."""
    from services.runtime.ai import kb_evidence_gate, llm_decision

    if not llm_decision.enabled():
        return Candidate(
            name="decision", score=lambda item: None,
            note="decision tier, P(YES) from logprobs",
            unavailable="LLM_DECISION_ENABLED is unset — no decision model is "
                        "deployed (spec OQ-12/OQ-13; T-13 degrade mode)")
    cfg = llm_decision.tier_config()

    def _score(item: GateItem) -> float | None:
        return kb_evidence_gate.p_sufficient(item.question, item.passages)

    return Candidate(
        name=f"decision:{cfg.get('model') or '?'}", score=_score,
        threshold=kb_evidence_gate.threshold(),
        note="decision tier, P(YES) from logprobs",
        cost_features=(f"decision.{kb_evidence_gate.FEATURE}",))


def light_llm_candidate() -> Candidate:
    """The ``light`` generation tier asked for one word — ADR-0049 §5 degrade.

    No probability is available, so the score is 1.0/0.0. That is deliberately
    visible in the reliability diagram: a binary classifier cannot be
    threshold-tuned, which is the argument for a logprobs-capable tier.
    """
    from services.runtime.ai import kb_evidence_gate

    def _score(item: GateItem) -> float | None:
        from services.runtime.ai.llm_service import LLMService

        system_prompt, user_prompt = kb_evidence_gate.build_prompt(
            item.question, item.passages)
        response = LLMService().complete(
            feature=LIGHT_FEATURE, system_prompt=system_prompt,
            user_prompt=user_prompt, model_tier="light", max_tokens=4,
            temperature=0.0, metadata={"dataset_kind": "synthetic"})
        word = (response.text or "").strip().upper()
        if word.startswith("YES"):
            return 1.0
        if word.startswith("NO"):
            return 0.0
        return None

    return Candidate(
        name="light_llm", score=_score, threshold=DEFAULT_THRESHOLD,
        note="light tier as a YES/NO classifier (no probability)",
        cost_features=(LIGHT_FEATURE,))


def default_candidates() -> list[Candidate]:
    """Every candidate, in report order (baseline first)."""
    return [e5_knn_candidate(), decision_candidate(), light_llm_candidate()]


# ── scoring ──────────────────────────────────────────────────────────────────


@dataclass
class Scored:
    """Per-item outcome for one candidate."""

    item_id: str
    gold: bool
    score: float | None
    predicted: bool | None
    latency_s: float
    error: str = ""


def _percentile(values: Sequence[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return round(ordered[0], 4)
    index = min(len(ordered) - 1,
                max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return round(ordered[index], 4)


def reliability_bins(rows: Sequence[Scored], bins: int = BINS) -> list[dict[str, Any]]:
    """Reliability diagram: per bin, mean predicted score vs observed frequency."""
    buckets: list[list[Scored]] = [[] for _ in range(bins)]
    for row in rows:
        if row.score is None:
            continue
        index = min(bins - 1, max(0, int(row.score * bins)))
        buckets[index].append(row)
    out: list[dict[str, Any]] = []
    for index, bucket in enumerate(buckets):
        scores = [float(r.score) for r in bucket if r.score is not None]
        out.append({
            "lo": round(index / bins, 3), "hi": round((index + 1) / bins, 3),
            "count": len(bucket),
            "mean_score": round(statistics.fmean(scores), 4) if scores else None,
            "observed": (round(sum(1 for r in bucket if r.gold) / len(bucket), 4)
                         if bucket else None),
        })
    return out


def expected_calibration_error(rows: Sequence[Scored],
                               bins: int = BINS) -> float | None:
    """ECE — the count-weighted mean gap between confidence and accuracy.

    ``None`` when no item produced a score (a candidate that could not run), so
    a skipped candidate never shows up as perfectly calibrated.
    """
    scored = [r for r in rows if r.score is not None]
    if not scored:
        return None
    total = 0.0
    for bucket in reliability_bins(scored, bins):
        if not bucket["count"] or bucket["observed"] is None:
            continue
        gap = abs(float(bucket["mean_score"]) - float(bucket["observed"]))
        total += (bucket["count"] / len(scored)) * gap
    return round(total, 4)


def run_candidate(candidate: Candidate,
                  items: Sequence[GateItem]) -> dict[str, Any]:
    """Score every item with one candidate and summarise the result."""
    rows: list[Scored] = []
    for item in items:
        start = time.perf_counter()
        score: float | None = None
        error = ""
        try:
            score = candidate.score(item)
        except Exception as exc:  # noqa: BLE001 - one bad item must not void a run
            # Recorded per item (and surfaced in the report) instead of being
            # re-raised: a bake-off over 200 items is worthless if item 7 ends it.
            error = f"{type(exc).__name__}: {exc}"
        elapsed = time.perf_counter() - start
        if score is not None:
            score = max(0.0, min(1.0, float(score)))
        rows.append(Scored(
            item_id=item.id, gold=item.sufficient, score=score,
            predicted=None if score is None else score >= candidate.threshold,
            latency_s=elapsed, error=error))
    return summarise(candidate, rows)


def summarise(candidate: Candidate, rows: Sequence[Scored]) -> dict[str, Any]:
    """Accuracy / refuse precision-recall / calibration / latency for one run."""
    judged = [r for r in rows if r.predicted is not None]
    latencies = [r.latency_s for r in judged]
    correct = sum(1 for r in judged if r.predicted == r.gold)
    # "Refuse" is the positive class: R-15 is about catching unanswerable turns.
    true_refuse = sum(1 for r in judged if not r.gold and r.predicted is False)
    pred_refuse = sum(1 for r in judged if r.predicted is False)
    gold_refuse = sum(1 for r in judged if not r.gold)
    return {
        "candidate": candidate.name,
        "note": candidate.note,
        "unavailable": candidate.unavailable,
        "threshold": candidate.threshold,
        "items": len(rows),
        "judged": len(judged),
        "skipped": len(rows) - len(judged),
        "errors": sum(1 for r in rows if r.error),
        "accuracy": round(correct / len(judged), 4) if judged else None,
        "refuse_precision": (round(true_refuse / pred_refuse, 4)
                             if pred_refuse else None),
        "refuse_recall": (round(true_refuse / gold_refuse, 4)
                          if gold_refuse else None),
        "ece": expected_calibration_error(rows),
        "bins": reliability_bins(rows),
        "latency_p50": _percentile(latencies, 50),
        "latency_p95": _percentile(latencies, 95),
        "cost_features": list(candidate.cost_features),
        "rows": [
            {"id": r.item_id, "gold": r.gold, "score": r.score,
             "predicted": r.predicted, "latency_s": round(r.latency_s, 4),
             "error": r.error}
            for r in rows
        ],
    }


# ── cost from ai_invocations ─────────────────────────────────────────────────


def cost_for_features(conn: Any, features: Sequence[str], *,
                      since_iso: str) -> dict[str, Any]:
    """Audited spend for ``features`` since ``since_iso`` (``ai_invocations``).

    Read from the audit table rather than recomputed, so the bake-off reports the
    same number the cost dashboard does. Parameterised SQL — ``features`` is
    bound as an array, never interpolated.
    """
    if not features:
        return {"calls": 0, "cost_usd": 0.0, "tokens_in": 0, "tokens_out": 0}
    with conn.cursor() as cur:
        cur.execute(
            "SELECT count(*) AS calls, "
            "       COALESCE(sum(cost_usd), 0) AS cost_usd, "
            "       COALESCE(sum(input_tokens), 0) AS tokens_in, "
            "       COALESCE(sum(output_tokens), 0) AS tokens_out "
            "FROM ai_invocations "
            "WHERE feature = ANY(%s) AND created_at >= %s",
            (list(features), since_iso))
        row = cur.fetchone() or {}
    return {
        "calls": int(row.get("calls") or 0),
        "cost_usd": round(float(row.get("cost_usd") or 0.0), 6),
        "tokens_in": int(row.get("tokens_in") or 0),
        "tokens_out": int(row.get("tokens_out") or 0),
    }


# ── run ──────────────────────────────────────────────────────────────────────


@dataclass
class BakeoffReport:
    """The whole run, as the JSON/HTML renderers consume it."""

    items: int
    positives: int
    negatives: int
    started: str
    candidates: list[dict[str, Any]] = field(default_factory=list)
    costs: dict[str, dict[str, Any]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "started": self.started, "items": self.items,
            "positives": self.positives, "negatives": self.negatives,
            "candidates": self.candidates, "costs": self.costs,
        }


def run(items: Sequence[GateItem],
        candidates: Iterable[Candidate] | None = None,
        *, conn: Any = None) -> dict[str, Any]:
    """Run every candidate over ``items``.

    ``conn`` (a migrated Postgres connection with ``row_factory=dict_row``)
    attaches audited cost; without it the cost section is simply absent, which is
    how the unit tests run.
    """
    started = utc_now_iso()
    report = BakeoffReport(
        items=len(items),
        positives=sum(1 for i in items if i.sufficient),
        negatives=sum(1 for i in items if not i.sufficient),
        started=started)
    pool = list(candidates if candidates is not None else default_candidates())
    for candidate in pool:
        report.candidates.append(run_candidate(candidate, items))
        if conn is not None and candidate.cost_features:
            report.costs[candidate.name] = cost_for_features(
                conn, candidate.cost_features, since_iso=started)
    return report.to_dict()


def _cli_connection() -> Any:
    """A read-only ``dict_row`` connection for the cost join.

    No migration pass (unlike the golden-pack CLI): this harness only READS
    ``ai_invocations`` on an already-deployed database, so creating schema here
    would be a side effect nobody asked for.
    """
    import psycopg
    from psycopg.rows import dict_row

    from services.api.config import get_db_url

    return psycopg.connect(get_db_url(), row_factory=dict_row)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="KB evidence-gate bake-off (T-12)")
    parser.add_argument("--jsonl", help="labelled-set export (never committed)")
    parser.add_argument("--pack-dir", help="synthetic pack directory")
    parser.add_argument("--out", default="tmp/bakeoff", help="output directory")
    parser.add_argument("--candidates", default="",
                        help="comma-separated subset: e5_knn,decision,light_llm")
    parser.add_argument("--no-cost", action="store_true",
                        help="skip the ai_invocations cost join (no DB needed)")
    args = parser.parse_args(argv)

    items = (load_jsonl_items(args.jsonl) if args.jsonl
             else load_pack_items(args.pack_dir))
    if not items:
        print("kb_bakeoff: labelled set is empty", file=sys.stderr)
        return 2
    wanted = {name.strip() for name in args.candidates.split(",") if name.strip()}
    chosen = [c for c in default_candidates()
              if not wanted or c.name.split(":")[0] in wanted]
    conn = None if args.no_cost else _cli_connection()
    try:
        report = run(items, chosen, conn=conn)
    finally:
        if conn is not None:
            conn.close()

    from .kb_bakeoff_report import render

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "bakeoff.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "bakeoff.html").write_text(render(report), encoding="utf-8")
    print(f"kb_bakeoff: {report['items']} items → {out_dir}/bakeoff.html")
    for summary in report["candidates"]:
        if summary["unavailable"]:
            print(f"  {summary['candidate']}: SKIPPED — {summary['unavailable']}")
        else:
            print(f"  {summary['candidate']}: accuracy={summary['accuracy']} "
                  f"ece={summary['ece']} p95={summary['latency_p95']}s")
    return 0


__all__ = [
    "BINS", "DEFAULT_THRESHOLD", "E5_THRESHOLD_DEFAULT", "LIGHT_FEATURE",
    "BakeoffReport", "Candidate", "GateItem", "Scored", "cost_for_features",
    "decision_candidate", "default_candidates", "e5_knn_candidate",
    "expected_calibration_error", "light_llm_candidate", "load_jsonl_items",
    "load_pack_items", "main", "reliability_bins", "run", "run_candidate",
    "summarise",
]


if __name__ == "__main__":  # pragma: no cover - CLI
    raise SystemExit(main())
