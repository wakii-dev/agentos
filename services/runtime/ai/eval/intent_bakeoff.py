"""Intent router bake-off — prove a decision model before it is switched on (T-20, R-11).

    # on kind, inside the api pod, against a SCRATCH database (the runner seeds it):
    python -m services.runtime.ai.eval.intent_bakeoff run \\
        --sets golden,heldout,factory --modes vi --out tmp/intent-bakeoff/<date>
    # score runs that already exist (e.g. intent_golden_run tier on / off):
    python -m services.runtime.ai.eval.intent_bakeoff score --out <dir> \\
        --from golden:retrieval_only=<run_off> --from golden:decision@decision=<run_on>
    python -m services.runtime.ai.eval.intent_bakeoff compare <old>/bakeoff.json <new>/bakeoff.json

ADR-0094 / ADR-0063: intent classification is a closed choice made by retrieval (Stage A)
plus a SPECIALISED decision model (Stage B); a general LLM is only ever the baseline. So
the model is chosen by MEASUREMENT on the Vietnamese golden / held-out / factory sets,
through the SAME production path as ``intent_golden_run`` (``gateway.gateway_turn``:
guard-skip + audit-off are the only deviations, both reported):

* **retrieval_only** — Stage A + clarify alone (``intent.decision_enabled`` off).
* **decision@<tier>** — Stage B on the model a PLATFORM TIER is configured with
  (``config_llm.get_llm_tier_config``; nothing is hard-coded). Role from config, not
  from a name list: a model that also serves a text-generation tier (``light`` /
  ``standard`` / ``heavy``) is the **general_llm baseline** (R-0: never selectable);
  a model whose id carries a Jev-class marker the spec lists is **jev_class**; any
  other configured model is **decision_small** (e.g. the guard-size E4B).

Selection gate (spec §Chọn model, "Cổng chọn", one rule): only ``decision_small`` /
``jev_class`` / ``finetuned`` candidates are eligible; on EVERY set (1) the R-12
thresholds (``intent_golden_score.meets_thresholds``) and held-out within 0.03 of golden,
(2) strict ≥ retrieval_only + 0.03 and kb_misroute ≤ retrieval_only, (3) strict ≥
general_llm baseline − 0.01, (4) Stage-B p95 < 300 ms. Several pass ⇒ the lowest p95.
None ⇒ exit 3 (T-20b fine-tune path); the decision stays OFF.

Tests drive the whole scoring + gate path with doubles (no model, no network).
"""
from __future__ import annotations

import contextlib
import dataclasses
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping, Sequence

from services.time_utils import utc_now_iso

ROLE_RETRIEVAL = "retrieval_only"
ROLE_SMALL = "decision_small"
ROLE_JEV = "jev_class"
ROLE_FINETUNED = "finetuned"
ROLE_GENERAL = "general_llm"
ELIGIBLE_ROLES = (ROLE_SMALL, ROLE_JEV, ROLE_FINETUNED)

#: Tiers whose configured model is offered as a Stage-B candidate.
CANDIDATE_TIERS = ("decision", "guard", "light", "standard")
#: Text-generation tiers: a model serving one of them is a general LLM (R-0 baseline).
GENERAL_TIERS = ("light", "standard", "heavy")
#: Model-id markers of the Jev-class decision models the spec lists (§Chọn model:
#: Quyet-1.0, torchcast-decision, Winnow); a configured model is classed by its id.
JEV_MARKERS = ("quyet", "torchcast-decision", "winnow", "decider")

#: Gate constants (spec §Chọn model). Not tuned to make a run pass.
MIN_GAIN_OVER_RETRIEVAL = 0.03
MAX_LOSS_TO_GENERAL = 0.01
MAX_STAGE_B_P95_MS = 300.0
MAX_HELDOUT_DROP = 0.03
#: ``compare``: a drop larger than this on a gated number of the same candidate fails.
REGRESSION_TOLERANCE = 0.01

DECISION_FEATURES = ("decision.intent.t1", "decision.intent.t1.wants_action")


@dataclass(frozen=True)
class Candidate:
    """One router configuration under test."""

    name: str
    role: str
    #: decision-tier config this candidate reads (``None`` for retrieval_only).
    endpoint: Mapping[str, Any] | None = None
    tier: str = ""
    model: str = ""
    unavailable: str = ""

    @property
    def uses_model(self) -> bool:
        return self.endpoint is not None


def _role_of(model: str, base_url: str, general: set[tuple[str, str]]) -> str:
    if (base_url, model) in general:
        return ROLE_GENERAL
    lowered = model.lower()
    if any(marker in lowered for marker in JEV_MARKERS):
        return ROLE_JEV
    return ROLE_SMALL


def discover_candidates(tiers: Sequence[str] = CANDIDATE_TIERS, *,
                        tier_config: Callable[[str], Mapping[str, Any]] | None = None,
                        decision_config: Callable[[], Mapping[str, Any]] | None = None,
                        ) -> list[Candidate]:
    """retrieval_only + one Stage-B candidate per distinct configured (endpoint, model)."""
    from services.api.config_llm import get_decision_tier_config, get_llm_tier_config

    tier_config = tier_config or get_llm_tier_config
    decision = dict((decision_config or get_decision_tier_config)())
    resolved: dict[str, dict[str, Any]] = {}
    for tier in dict.fromkeys([*tiers, *GENERAL_TIERS]):
        cfg = dict(tier_config(tier))
        if tier == "decision":
            cfg["base_url"] = decision.get("base_url") or ""
        resolved[tier] = cfg
    general = {(str(resolved[t].get("base_url") or ""), str(resolved[t].get("model") or ""))
               for t in GENERAL_TIERS}
    out = [Candidate(ROLE_RETRIEVAL, ROLE_RETRIEVAL)]
    seen: set[tuple[str, str]] = set()
    for tier in tiers:
        cfg = resolved[tier]
        base_url, model = str(cfg.get("base_url") or ""), str(cfg.get("model") or "")
        name = f"decision@{tier}"
        if cfg.get("provider") != "openai_compat" or not base_url or not model:
            out.append(Candidate(name, ROLE_SMALL, tier=tier, model=model,
                                 unavailable="tier not configured with an openai_compat "
                                             "endpoint (logprobs needed)"))
            continue
        if (base_url, model) in seen:
            continue
        seen.add((base_url, model))
        endpoint = {"enabled": True, "provider": "openai_compat", "base_url": base_url,
                    "model": model, "api_key": cfg.get("api_key") or "",
                    "top_logprobs": decision.get("top_logprobs") or 8}
        out.append(Candidate(name, _role_of(model, base_url, general), endpoint,
                             tier=tier, model=model))
    if not any(c.role == ROLE_JEV for c in out):
        out.append(Candidate("decision@jev_class", ROLE_JEV,
                             unavailable="no platform tier is configured with a Jev-class "
                                         "model (spec OQ-7: licence/endpoint not provided)"))
    return out


@contextlib.contextmanager
def candidate_scope(candidate: Candidate, *, mode: str = "vi") -> Iterator[None]:
    """Run the REAL gateway as ``candidate`` for this process (eval seam, like
    ``intent_golden_run._skip_guard``): the tenant settings snapshot gets
    ``decision_enabled`` + ``card_language_mode``; the decision tier reads the
    candidate's endpoint. Restored on exit."""
    from services.runtime.ai import llm_decision
    from services.runtime.intent import config as intent_config

    saved_load, saved_tier = intent_config.load, llm_decision.tier_config

    def _load(tenant_id: str | None) -> Any:
        return dataclasses.replace(saved_load(tenant_id),
                                   decision_enabled=candidate.uses_model,
                                   card_language_mode=mode)

    intent_config.load = _load  # type: ignore[assignment]
    if candidate.endpoint is not None:
        endpoint = dict(candidate.endpoint)
        llm_decision.tier_config = lambda: dict(endpoint)  # type: ignore[assignment]
        llm_decision.reset_probe_cache()
    try:
        yield
    finally:
        intent_config.load = saved_load  # type: ignore[assignment]
        llm_decision.tier_config = saved_tier  # type: ignore[assignment]


def _percentile(values: Sequence[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round(fraction * (len(ordered) - 1)))))
    return round(float(ordered[index]), 1)


def summarise(rows: list[dict], meta: Mapping[str, Any] | None = None,
              cost: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """The golden scorer's report + Stage-B latency/coverage + audited tokens."""
    from .intent_golden_score import evaluate

    report = evaluate(rows, dict(meta or {}))
    stage_b = [float((r.get("t1") or {}).get("latency_ms") or 0.0) for r in rows
               if (r.get("t1") or {}).get("latency_ms") is not None]
    keep = ("n", "strict_accuracy", "wrong_route", "wrong_route_effectful", "rbac_leak",
            "kb_misroute", "clarify_precision", "family_accuracy", "clarify_rate",
            "ece_t1", "t1_turns", "p50_latency_s", "p95_latency_s", "errors", "by_cause")
    out = {k: report[k] for k in keep if k in report}
    out.update({"stage_b_p50_ms": _percentile(stage_b, 0.50),
                "stage_b_p95_ms": _percentile(stage_b, 0.95),
                "stage_b_share": round(len(stage_b) / max(1, len(rows)), 4),
                "tokens": dict(cost or {})})
    return out


def gate(report: Mapping[str, Any]) -> dict[str, Any]:
    """Apply the ONE selection gate to a bake-off report. Pure.

    ``report["results"]`` = ``{set: {candidate: summary}}``; ``report["candidates"]`` =
    the candidate list (``name``/``role``). Returns ``{selected, passed, checks}``."""
    from .intent_golden_score import meets_thresholds

    roles = {c["name"]: c["role"] for c in report.get("candidates", ())}
    results: Mapping[str, Mapping[str, Mapping[str, Any]]] = report.get("results", {})
    checks: dict[str, list[str]] = {}
    for name, role in roles.items():
        if role not in ELIGIBLE_ROLES:
            continue
        reasons: list[str] = []
        for set_name, by_cand in results.items():
            mine = by_cand.get(name)
            if not mine:
                reasons.append(f"{set_name}: not run")
                continue
            ok, failures = meets_thresholds(dict(mine))
            reasons += [f"{set_name}: {f}" for f in failures] if not ok else []
            base = by_cand.get(ROLE_RETRIEVAL)
            if base:
                if mine["strict_accuracy"] < base["strict_accuracy"] + MIN_GAIN_OVER_RETRIEVAL:
                    reasons.append(f"{set_name}: strict {mine['strict_accuracy']:.4f} < "
                                   f"retrieval {base['strict_accuracy']:.4f} + "
                                   f"{MIN_GAIN_OVER_RETRIEVAL}")
                if mine.get("kb_misroute", 0.0) > base.get("kb_misroute", 0.0):
                    reasons.append(f"{set_name}: kb_misroute above retrieval_only")
            else:
                reasons.append(f"{set_name}: no retrieval_only run to compare with")
            for other, other_role in roles.items():
                theirs = by_cand.get(other)
                if other_role == ROLE_GENERAL and theirs and (
                        mine["strict_accuracy"]
                        < theirs["strict_accuracy"] - MAX_LOSS_TO_GENERAL):
                    reasons.append(f"{set_name}: strict more than {MAX_LOSS_TO_GENERAL} "
                                   f"below the general-LLM baseline {other}")
            p95 = mine.get("stage_b_p95_ms")
            if p95 is None or p95 >= MAX_STAGE_B_P95_MS:
                reasons.append(f"{set_name}: Stage-B p95 {p95} ms not < {MAX_STAGE_B_P95_MS}")
        golden, held = (results.get("golden", {}).get(name), results.get("heldout", {}).get(name))
        if golden and held and held["strict_accuracy"] < golden["strict_accuracy"] - MAX_HELDOUT_DROP:
            reasons.append(f"heldout strict drops more than {MAX_HELDOUT_DROP} below golden")
        checks[name] = reasons
    passed = sorted((n for n, r in checks.items() if not r),
                    key=lambda n: max((results[s].get(n, {}).get("stage_b_p95_ms") or 0.0)
                                      for s in results))
    return {"selected": passed[0] if passed else None, "passed": passed, "checks": checks}


def run_set(items: Sequence[dict], candidate: Candidate, *, mode: str,
            run_item: Callable[[dict], dict], conn: Any = None) -> tuple[list[dict], dict]:
    """Every item through ``run_item`` inside ``candidate_scope``; audited tokens."""
    started = utc_now_iso()
    with candidate_scope(candidate, mode=mode):
        rows = [run_item(item) for item in items]
    cost: dict[str, Any] = {}
    if conn is not None and candidate.uses_model:
        from .kb_bakeoff import cost_for_features

        cost = cost_for_features(conn, DECISION_FEATURES, since_iso=started)
    return rows, cost


def bakeoff(sets: Mapping[str, Sequence[dict]], candidates: Sequence[Candidate], *,
            run_item: Callable[[str, dict], dict], meta: Mapping[str, Mapping[str, Any]],
            modes: Sequence[str] = ("vi",), conn: Any = None,
            preflight: Callable[[Candidate], str] | None = None) -> dict[str, Any]:
    """Run every (candidate × card-language mode) over every set; apply the gate."""
    report: dict[str, Any] = {"started": utc_now_iso(), "modes": list(modes),
                              "candidates": [], "results": {}}
    runnable: list[Candidate] = []
    for cand in candidates:
        reason = cand.unavailable or (preflight(cand) if preflight and cand.uses_model else "")
        for mode in (modes if cand.uses_model else ("vi",)):
            name = cand.name if mode == "vi" or not cand.uses_model else f"{cand.name}/{mode}"
            report["candidates"].append({"name": name, "role": cand.role, "tier": cand.tier,
                                         "model": cand.model, "mode": mode,
                                         "unavailable": reason})
            if not reason:
                runnable.append(dataclasses.replace(cand, name=name))
    for set_name, items in sets.items():
        by_cand: dict[str, Any] = {}
        for cand in runnable:
            mode = cand.name.split("/", 1)[1] if "/" in cand.name else "vi"
            started = time.perf_counter()
            rows, cost = run_set(items, cand, mode=mode, conn=conn,
                                 run_item=lambda item, s=set_name: run_item(s, item))
            summary = summarise(rows, meta.get(set_name), cost)
            summary["elapsed_s"] = round(time.perf_counter() - started, 1)
            by_cand[cand.name] = summary
        report["results"][set_name] = by_cand
    report["gate"] = gate(report)
    return report


def write_report(report: Mapping[str, Any], out_dir: Path) -> Path:
    from .intent_bakeoff_report import render_markdown

    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "bakeoff.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "bakeoff.md").write_text(render_markdown(report), encoding="utf-8")
    return path


def exit_code(report: Mapping[str, Any]) -> int:
    """0 = a candidate passed the gate · 3 = none passed (T-20b; decision stays off)."""
    return 0 if (report.get("gate") or {}).get("selected") else 3


def main(argv: Sequence[str] | None = None) -> int:
    from .intent_bakeoff_cli import build_parser, dispatch

    parser = build_parser()
    return dispatch(parser.parse_args(argv))


__all__ = [
    "CANDIDATE_TIERS", "DECISION_FEATURES", "ELIGIBLE_ROLES", "GENERAL_TIERS",
    "JEV_MARKERS", "MAX_STAGE_B_P95_MS", "ROLE_FINETUNED", "ROLE_GENERAL", "ROLE_JEV",
    "ROLE_RETRIEVAL", "ROLE_SMALL", "Candidate", "bakeoff", "candidate_scope",
    "discover_candidates", "exit_code", "gate", "main", "run_set", "summarise",
    "write_report",
]


if __name__ == "__main__":  # pragma: no cover - CLI
    sys.exit(main())
