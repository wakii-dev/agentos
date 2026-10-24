"""R-16 outcome numbers of the teach-compose golden (spec teach-compose-v2 R-16, D-11).

Harness mapping (rules §0): **Observability** — the four numbers R-16 asks for, computed
deterministically from what the golden runner stored, printed beside strict by
``teach_compose_report`` (``--run`` / ``--mean``):

* **propose latency** p50 / p95 of the turn-1 ``POST /teach/{id}/propose`` call
  (``timings.propose_call_s``; a run recorded before that field falls back to
  ``propose_s − analyze_s`` and says so in ``source``). Gate shape: p50 v2 ≤ 2 × p50 v1
  (:func:`latency_ratio`).
* **tokens per session** — ``ai_invocations`` rows (an export, see :func:`load_invocations`)
  attributed to a case by its wall-clock ``window`` (``started_at`` … ``ended_at``,
  written by ``teach_compose_run``). The window is the only join key the table offers
  (extraction calls carry no session id), so a row that falls in two cases' windows is
  never guessed: those cases are counted ``ambiguous`` and left out — run the lane with
  ``--concurrency 1`` to attribute every case.
* **rule compile coverage** = compiled / (compiled + pending) over the IR steps that carry
  a rule in the draft after the last answer turn: compiled = a step node (``ir_element``
  ``stp_…``) whose spec runs a rule op (``teach_rule_check.RULE_KINDS``); pending = a
  pending step node expected to become a ``transform`` (conservative: a pending merge
  counts against coverage). ``None`` for a v1 draft (no IR elements).
* **rule phrasings** (``rule_phrasings_v2.json``) — :func:`run_phrasings`: each phrasing is
  taught as a one-line request over its sample file, extracted by the REAL v2 extractor
  (``extract_process_ir`` → ``prepare_ir``), compiled and dry-run by ``compose_from_ir``
  under the fixture's run date, and the last step's frame is compared with the expected
  rows; ``--repeat 3`` ⇒ mean-of-3 pass rate, exit 1 under 0.9.

    python -m services.runtime.ai.eval.teach_compose_outcome phrasings \
        --phrasings - --repeat 3 < services/tests/fixtures/teach_compose_golden/rule_phrasings_v2.json
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import statistics
import sys
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from .teach_compose_extract import _ops

#: R-16 thresholds (spec §Requirements).
COVERAGE_MIN = 0.9
PHRASINGS_MIN = 0.9
LATENCY_RATIO_MAX = 2.0
_PENDING = "pending"


# ── latency ──────────────────────────────────────────────────────────────────────────

def _quantile(values: Sequence[float], q: float) -> float:
    """Linear-interpolated quantile (``statistics.quantiles`` inclusive method)."""
    vals = sorted(values)
    if len(vals) == 1:
        return vals[0]
    return statistics.quantiles(vals, n=100, method="inclusive")[round(q * 100) - 1]


def propose_latency(results: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """``{n, p50, p95, source}`` of the turn-1 propose call, seconds; ``n = 0`` ⇒ ``None``s."""
    vals, fallback = [], 0
    for rec in results:
        t = rec.get("timings") or {}
        if isinstance(t.get("propose_call_s"), (int, float)):
            vals.append(float(t["propose_call_s"]))
        elif isinstance(t.get("propose_s"), (int, float)) and \
                isinstance(t.get("analyze_s"), (int, float)):
            vals.append(float(t["propose_s"]) - float(t["analyze_s"]))
            fallback += 1
    if not vals:
        return {"n": 0, "p50": None, "p95": None, "source": None}
    return {"n": len(vals), "p50": round(_quantile(vals, 0.5), 2),
            "p95": round(_quantile(vals, 0.95), 2),
            "source": "propose_call_s" if not fallback else
            f"propose_s-analyze_s ({fallback}/{len(vals)})"}


def latency_ratio(v2: Mapping[str, Any], v1: Mapping[str, Any]) -> dict[str, Any]:
    """p50 v2 / p50 v1 and whether it is within :data:`LATENCY_RATIO_MAX`."""
    if not v2.get("p50") or not v1.get("p50"):
        return {"ratio": None, "ok": None}
    ratio = round(v2["p50"] / v1["p50"], 3)
    return {"ratio": ratio, "ok": ratio <= LATENCY_RATIO_MAX}


# ── tokens per session ───────────────────────────────────────────────────────────────

def _instant(value: Any) -> dt.datetime | None:
    try:
        at = dt.datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return at if at.tzinfo else at.replace(tzinfo=dt.UTC)


def load_invocations(path: Path) -> list[dict[str, Any]]:
    """``ai_invocations`` export, CSV with a header (``created_at, feature, input_tokens,
    output_tokens`` at least — the ``\\copy … csv header`` of the handoff) or JSONL."""
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".jsonl":
        rows = [json.loads(line) for line in text.splitlines() if line.strip()]
    else:
        rows = list(csv.DictReader(text.splitlines()))
    out = []
    for row in rows:
        at = _instant(row.get("created_at"))
        if at is None:
            raise ValueError(f"ai_invocations row without a readable created_at: {row}")
        out.append({"at": at, "feature": str(row.get("feature") or ""),
                    "tokens": int(row.get("input_tokens") or 0)
                    + int(row.get("output_tokens") or 0)})
    return out


def session_tokens(results: Sequence[Mapping[str, Any]],
                   invocations: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Tokens per case from the invocations inside its window; overlapping windows that
    share a row ⇒ ``ambiguous`` (never split by guess). ``teach_ir`` = the v2 extractor's
    share (feature ``teach_ir.<element>``)."""
    windows: dict[int, tuple[dt.datetime, dt.datetime]] = {}
    for i, rec in enumerate(results):
        w = rec.get("window") or {}
        start, end = _instant(w.get("started_at")), _instant(w.get("ended_at"))
        if start and end:
            windows[i] = (start, end)
    owners = [[i for i, (s, e) in windows.items() if s <= row["at"] <= e]
              for row in invocations]
    ambiguous = {i for ids in owners if len(ids) > 1 for i in ids}
    per_case: list[dict[str, Any]] = []
    for i in windows:
        if i in ambiguous:
            continue
        rows = [invocations[j] for j, ids in enumerate(owners) if ids == [i]]
        per_case.append({"id": str(results[i].get("id")),
                         "total": sum(r["tokens"] for r in rows),
                         "teach_ir": sum(r["tokens"] for r in rows
                                         if r["feature"].startswith("teach_ir.")),
                         "calls": len(rows)})
    totals = [c["total"] for c in per_case]
    return {"cases": len(results), "windowed": len(windows), "attributed": len(per_case),
            "ambiguous": sorted({str(results[i].get("id")) for i in ambiguous}),
            "mean": round(statistics.fmean(totals), 1) if totals else None,
            "p50": _quantile(totals, 0.5) if totals else None,
            "per_case": per_case}


# ── rule compile coverage ────────────────────────────────────────────────────────────

def _final(rec: Mapping[str, Any]) -> Mapping[str, Any]:
    final = rec.get("final")
    return final if isinstance(final, Mapping) and final.get("session") else rec


def _element(node: Mapping[str, Any]) -> str:
    data = node.get("data") if isinstance(node.get("data"), Mapping) else {}
    return str(node.get("ir_element") or data.get("ir_element") or "")


def rule_counts(rec: Mapping[str, Any]) -> tuple[int, int] | None:
    """(compiled, pending) rule steps of a record's last draft; ``None`` = no IR draft."""
    from services.runtime.ai.teach_rule_check import RULE_KINDS

    draft = _final(rec)
    nodes = [n for n in ((draft.get("session") or {}).get("current_graph") or {}).get("nodes")
             or [] if isinstance(n, Mapping)]
    steps = [n for n in nodes if _element(n).startswith("stp_")]
    if not any(_element(n) for n in nodes):
        return None
    specs = draft.get("specs") or {}
    compiled = sum(1 for n in steps if n.get("type") != _PENDING
                   and _ops(specs.get(str(n.get("id")))) & RULE_KINDS)
    pending = sum(1 for n in steps if n.get("type") == _PENDING
                  and n.get("expected_kind") == "transform")
    return compiled, pending


def compile_coverage(results: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    counts = [c for c in (rule_counts(r) for r in results) if c is not None]
    compiled, pending = sum(c for c, _ in counts), sum(p for _, p in counts)
    total = compiled + pending
    return {"compiled": compiled, "pending": pending,
            "coverage": round(compiled / total, 4) if total else None}


def outcome(results: Sequence[Mapping[str, Any]],
            invocations: Sequence[Mapping[str, Any]] | None = None) -> dict[str, Any]:
    """The R-16 block of one run (tokens only when an export is given)."""
    out = {"latency": propose_latency(results), "coverage": compile_coverage(results)}
    if invocations is not None:
        out["tokens"] = session_tokens(results, invocations)
    return out


def render_outcome(o: Mapping[str, Any]) -> str:
    lat, cov = o["latency"], o["coverage"]
    parts = [f"propose p50 {lat['p50']}s · p95 {lat['p95']}s (n {lat['n']})",
             f"rule coverage {cov['coverage']} ({cov['compiled']}/"
             f"{cov['compiled'] + cov['pending']}, ≥ {COVERAGE_MIN})"]
    tok = o.get("tokens")
    parts.append("tokens/session —" if tok is None else
                 f"tokens/session mean {tok['mean']} · p50 {tok['p50']} "
                 f"({tok['attributed']}/{tok['cases']} attributed, "
                 f"{len(tok['ambiguous'])} ambiguous)")
    return "R-16: " + " · ".join(parts)


# ── rule phrasings (real extractor → compile → dry run) ─────────────────────────────

Extractor = Callable[[list[str], list[dict[str, Any]]], tuple[Mapping[str, Any], list[str]]]


def model_extractor(tenant_id: str) -> Extractor:
    """The v2 extraction + deterministic preparation, as ``propose_v2`` runs them."""
    from services.notifications.channels import CHANNEL_PHRASES
    from services.runtime.ai.process_ir.assemble import prepare_ir
    from services.runtime.ai.process_ir.extract import SampleFile, extract_process_ir

    def run(turns: list[str], samples: list[dict[str, Any]]):
        files = [SampleFile(file=s["file"], columns=tuple(s["columns"]),
                            rows=tuple(tuple(r) for r in s["rows"])) for s in samples]
        ex = extract_process_ir(turns, files, tenant_id=tenant_id)
        prepared = prepare_ir(ex.partial_ir(), turns=ex.turns, channels=CHANNEL_PHRASES,
                              samples=samples)  # recipient policy None = closed
        return prepared.ir, ex.turns
    return run


def _norm(v: Any) -> Any:
    """The fixture's value convention: 7.0 == 7, a midnight date == 'YYYY-MM-DD'."""
    if isinstance(v, dt.datetime):
        return v.strftime("%Y-%m-%d") if (v.hour, v.minute, v.second) == (0, 0, 0) \
            else v.isoformat()
    if hasattr(v, "item"):
        v = v.item()
    if v is None or (isinstance(v, float) and v != v):
        return None
    return int(v) if isinstance(v, float) and v.is_integer() else v


def run_clock(run_date: str | None) -> dict:
    """The frozen run clock of a phrasing set (10:00 in the default schedule zone)."""
    from zoneinfo import ZoneInfo

    from services.runtime.ai.trial_runner import trial_clock
    from services.runtime.run_param_check import DEFAULT_SCHEDULE_TZ

    if not run_date:
        return trial_clock()
    d = dt.date.fromisoformat(run_date)
    return trial_clock(dt.datetime(d.year, d.month, d.day, 10, tzinfo=ZoneInfo(DEFAULT_SCHEDULE_TZ)))


def check_phrasing(case: Mapping[str, Any], extractor: Extractor, clock: dict) -> dict[str, Any]:
    """One phrasing: extract → compile + dry run → compare the last step's frame."""
    from services.runtime.ai.process_ir.compose import compose_from_ir

    from .teach_compose_run import render_description

    sample = {"file": f"{case['id']}.csv", "columns": list(case["columns"]),
              "rows": [list(r) for r in case["rows"]]}
    turns = [render_description({"description": case["phrasing"], "samples": [sample]})]
    row: dict[str, Any] = {"id": case["id"], "kind": case.get("kind"), "pass": False}
    try:
        ir, seen = extractor(turns, [sample])
        composed = compose_from_ir(ir, turns=seen, samples=[sample], run_clock=clock)
    except Exception as exc:  # noqa: BLE001 - one phrasing's failure is its verdict, recorded
        row["error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
        return row
    steps = [str(s["id"]) for s in ir.get("steps") or [] if isinstance(s, Mapping)]
    pending = [_element(n) for n in composed.current_graph["nodes"] if n.get("type") == _PENDING]
    frame = next((composed.dry_run.frames[s] for s in reversed(steps)
                  if s in composed.dry_run.frames), None)
    if pending or frame is None:
        row["error"] = f"pending {pending}" if pending else "no step frame"
        return row
    aggregate = "aggregate" in _ops(composed.skill_specs)
    got = [[_norm(v) for v in r] for r in frame["rows"]]
    want = [[_norm(v) for v in r] for r in case["expected_rows"]]
    cols, exp_cols = list(frame["columns"]), list(case["expected_columns"])
    if aggregate:  # group order and the measure column's name are not part of the claim
        got, want = sorted(map(json.dumps, got)), sorted(map(json.dumps, want))
        same_cols = len(cols) == len(exp_cols) and cols[:-1] == exp_cols[:-1]
    else:
        same_cols = cols == exp_cols
    row["pass"] = same_cols and got == want
    if not row["pass"]:
        row["error"] = "columns differ" if not same_cols else "rows differ"
        row["got"] = {"columns": cols, "rows": frame["rows"][:20]}
    return row


def run_phrasings(data: Mapping[str, Any], extractor: Extractor, *, repeat: int = 3
                  ) -> dict[str, Any]:
    """Mean-of-``repeat`` pass rate over the phrasing set (fresh extraction each run)."""
    clock = run_clock(str((data.get("_meta") or {}).get("run_date") or "") or None)
    phrasings = list(data.get("phrasings") or [])
    runs = []
    for _ in range(max(1, repeat)):
        rows = [check_phrasing(p, extractor, clock) for p in phrasings]
        runs.append({"pass_rate": round(sum(r["pass"] for r in rows) / len(rows), 4)
                     if rows else 0.0, "rows": rows})
    rates = [r["pass_rate"] for r in runs]
    mean = round(statistics.fmean(rates), 4)
    return {"phrasings": len(phrasings), "repeat": len(runs), "rates": rates, "mean": mean,
            "min": min(rates), "gate": "pass" if mean >= PHRASINGS_MIN else "fail",
            "runs": runs}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="R-16 rule-phrasing runner (teach compose v2)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    ph = sub.add_parser("phrasings")
    ph.add_argument("--phrasings", default="-", help="fixture path, '-' = stdin")
    ph.add_argument("--repeat", type=int, default=3)
    ph.add_argument("--tenant", default="__default__")
    ph.add_argument("--out", default="", help="write the JSON report here ('' = stdout only)")
    args = parser.parse_args(argv)
    raw = sys.stdin.read() if args.phrasings == "-" else Path(args.phrasings).read_text("utf-8")
    report = run_phrasings(json.loads(raw), model_extractor(args.tenant), repeat=args.repeat)
    text = json.dumps(report, ensure_ascii=False, indent=2, default=str)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)
    print(f"[phrasings] mean {report['mean']} min {report['min']} rates {report['rates']} "
          f"(≥ {PHRASINGS_MIN}) ⇒ {report['gate'].upper()}", file=sys.stderr)
    return 0 if report["gate"] == "pass" else 1


__all__ = ["COVERAGE_MIN", "LATENCY_RATIO_MAX", "PHRASINGS_MIN", "check_phrasing",
           "compile_coverage", "latency_ratio", "load_invocations", "model_extractor",
           "outcome", "propose_latency", "render_outcome", "rule_counts", "run_clock",
           "run_phrasings", "session_tokens"]


if __name__ == "__main__":
    sys.exit(main())
