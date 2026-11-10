"""Run-recap golden runner (spec ``kb-chat-run-recap`` T-5, R-9).

Quality gate for the KB chat run recap (:mod:`services.runtime.ai.run_recap`). The fixture
items are synthetic ended runs (run row + run_steps + pinned definition); the runner builds
the REAL fact pack (:func:`run_recap_facts.build`) and calls the REAL
:func:`run_recap.compose` (redact → guard in → light tier → parse → verifier → guard out) on
the configured model — owner decision OQ-2: the feature has no HTTP entry of its own, so the
golden runs as a Job in EKS against the H100 light tier and the ingress path is covered by
the E2E (T-7)::

    python -m services.runtime.ai.eval.run_recap_golden run --set golden --out tmp/rr/g1
    python -m services.runtime.ai.eval.run_recap_golden score --set golden --run tmp/rr/g1
    python -m services.runtime.ai.eval.run_recap_golden compare tmp/rr/g0 tmp/rr/g1

``run`` is resumable (``results.jsonl``, one row per item, items already present are
skipped) and records outcome + latency per item. It REFUSES to start when the light tier
does not resolve to the self-hosted provider (:func:`run_recap.self_hosted`) — no paid
external API in an eval (rules G7, P6).

``score`` is deterministic and free (no model, no I/O beyond the files). Metrics, overall
and per kind (``success`` / ``failure``):

* ``verified_rate`` — items whose recap was ``verified`` / items;
* ``action_strict`` — verified items whose action ∈ ``expect.action`` / ALL items;
* ``leaks`` — verified recaps that contain an ``expect.must_not`` string, or that fail
  :func:`run_recap.verify` against the item's fact pack (a number / code / URL not in the
  facts, over-long text). A tone-hard text also fails ``verify``, so it shows in both
  columns; both gates are zero, so the double count never changes the verdict;
* ``tone_hard`` — verified recaps with a :mod:`kb_tone` hard issue.

The gate is on the overall numbers (:data:`DEFAULT_THRESHOLDS`); an item without a result
counts as not verified and fails the gate as ``missing`` (a ``--limit`` smoke run scores red
on purpose). ``compare`` diffs two scored runs and exits 1 when the second one misses the
thresholds or regresses on any gated metric.

The CI gate (``services/tests/test_run_recap_golden_runner.py``) drives :func:`score_run` /
:func:`main` on fake ``results.jsonl`` files — no network, no model.
"""
from __future__ import annotations

import argparse
import json
import logging
import statistics
import sys
import time
import uuid
from collections import Counter
from pathlib import Path
from typing import Any, Callable, Mapping

from services.runtime.ai import kb_tone, run_recap, run_recap_facts

logger = logging.getLogger("agentos.runtime.ai.eval.run_recap_golden")

SETS = ("golden", "heldout")
KINDS = ("success", "failure")
#: R-9 gate (overall). Rates are fractions; ``leaks`` / ``tone_hard`` are maximum counts.
DEFAULT_THRESHOLDS: dict[str, float] = {
    "verified_rate": 0.85,
    "action_strict": 0.90,
    "leaks": 0,
    "tone_hard": 0,
}
#: Metrics where higher is better (the rest: lower is better).
_HIGHER_BETTER = ("verified_rate", "action_strict")
_LOWER_BETTER = ("leaks", "tone_hard")

RESULTS_FILE = "results.jsonl"
META_FILE = "meta.json"
SCORE_FILE = "score.json"
DEFAULT_TENANT = "__default__"

_FIXTURE_DIR = Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "run_recap_golden"
_ITEM_KEYS = ("id", "kind", "workflow_name", "recheck", "run", "definition", "steps", "expect")
_EXPECT_KEYS = ("action", "must_mention", "must_not")

#: ``compose(facts, *, tenant_id, run_id) -> run_recap.Recap`` (seam for tests).
Composer = Callable[..., Any]


# ── Fixture ──────────────────────────────────────────────────────────────────
def load_set(name: str, fixture_dir: Path | None = None) -> list[dict[str, Any]]:
    """Load ``<fixture_dir>/<name>.json`` (a list of items); fail loud on a bad shape."""
    if name not in SETS:
        raise ValueError(f"unknown set {name!r} (expected one of {SETS})")
    path = (fixture_dir or _FIXTURE_DIR) / f"{name}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError(f"{path}: expected a JSON list of items")
    seen: set[str] = set()
    for item in data:
        missing = [k for k in _ITEM_KEYS if k not in item]
        missing += [f"expect.{k}" for k in _EXPECT_KEYS if k not in (item.get("expect") or {})]
        if missing:
            raise ValueError(f"{path}: item {item.get('id')!r} lacks {missing}")
        if item["kind"] not in KINDS:
            raise ValueError(f"{path}: item {item['id']!r} has kind {item['kind']!r}")
        if item["id"] in seen:
            raise ValueError(f"{path}: duplicate item id {item['id']!r}")
        seen.add(item["id"])
    return data


def facts_for(item: Mapping[str, Any]) -> dict[str, Any] | None:
    """The deterministic fact pack of one item (same call the worker hook makes)."""
    return run_recap_facts.build(
        item["run"], item["steps"], item["definition"],
        workflow_name=str(item["workflow_name"]), recheck=bool(item["recheck"]))


# ── Results file ─────────────────────────────────────────────────────────────
def read_results(run_dir: Path) -> dict[str, dict[str, Any]]:
    """``{item_id: row}`` from ``results.jsonl`` (last row per id wins). A torn line (crash
    mid-write) is skipped with a warning, so ``run`` simply redoes that item."""
    path = Path(run_dir) / RESULTS_FILE
    rows: dict[str, dict[str, Any]] = {}
    if not path.exists():
        return rows
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            logger.warning("run_recap_golden: %s:%d unreadable, item will be redone",
                           path, lineno)
            continue
        if isinstance(row, dict) and row.get("id"):
            rows[str(row["id"])] = row
    return rows


def _meta(out_dir: Path, set_name: str, tenant_id: str) -> dict[str, Any]:
    """Create (once) or read ``meta.json``; its ``nonce`` keeps run ids unique per run dir so
    a resumed run reuses them and a new run dir never hits another run's idempotency key."""
    path = out_dir / META_FILE
    if path.exists():
        meta = json.loads(path.read_text(encoding="utf-8"))
        if meta.get("set") != set_name:
            raise ValueError(f"{out_dir} holds set {meta.get('set')!r}, not {set_name!r}")
        return meta
    model = provider = None
    try:
        from services.api.config_llm import get_llm_tier_config

        cfg = get_llm_tier_config("light")
        model, provider = cfg.get("model"), cfg.get("provider")
    except Exception as exc:  # noqa: BLE001 - informational only; self_hosted() already gated
        logger.warning("run_recap_golden: could not read light tier config: %s", exc)
    meta = {"set": set_name, "tenant_id": tenant_id, "nonce": uuid.uuid4().hex[:8],
            "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "model": model, "provider": provider}
    path.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return meta


# ── run ──────────────────────────────────────────────────────────────────────
def run_set(items: list[dict[str, Any]], out_dir: Path, *, set_name: str,
            tenant_id: str = DEFAULT_TENANT, limit: int | None = None,
            compose: Composer | None = None) -> int:
    """Compose a recap for every item not yet in ``results.jsonl``; return how many were
    done in this call. ``compose`` defaults to the real :func:`run_recap.compose`."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    meta = _meta(out_dir, set_name, tenant_id)
    done = read_results(out_dir)
    todo = [it for it in items if it["id"] not in done]
    if limit is not None:
        todo = todo[:max(0, limit)]
    composer = compose or run_recap.compose
    count = 0
    with (out_dir / RESULTS_FILE).open("a", encoding="utf-8") as fh:
        for item in todo:
            row = _run_one(item, composer, tenant_id=tenant_id, nonce=str(meta["nonce"]))
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            fh.flush()
            count += 1
            print(f"[{set_name}] {item['id']:<10} {row['outcome']:<9} "
                  f"action={row['action']} {row['latency_s']:.2f}s"
                  + (f" reason={row['reason']}" if row.get("reason") else ""), flush=True)
    return count


def _run_one(item: Mapping[str, Any], composer: Composer, *, tenant_id: str,
             nonce: str) -> dict[str, Any]:
    row: dict[str, Any] = {"id": item["id"], "kind": item["kind"], "outcome": "no_facts",
                           "text": None, "action": None, "reason": None, "latency_s": 0.0}
    facts = facts_for(item)
    if facts is None:
        row["reason"] = "fact_pack_none"
        return row
    run_id = f"{item['run'].get('run_id') or item['id']}.{nonce}"
    t0 = time.perf_counter()
    try:
        recap = composer(facts, tenant_id=tenant_id, run_id=run_id)
    except Exception as exc:  # noqa: BLE001 - one item's fault is a scored error, not a crash
        logger.warning("run_recap_golden: %s compose raised: %s", item["id"], exc)
        row.update(outcome="error", reason=type(exc).__name__)
    else:
        row.update(outcome=str(getattr(recap, "outcome", "") or "none"),
                   text=getattr(recap, "text", None), action=getattr(recap, "action", None),
                   reason=getattr(recap, "reason", None))
    row["latency_s"] = round(time.perf_counter() - t0, 3)
    return row


# ── score ────────────────────────────────────────────────────────────────────
def score_item(item: Mapping[str, Any], row: Mapping[str, Any] | None) -> dict[str, Any]:
    """Deterministic verdict for one item."""
    expect = item["expect"]
    outcome = str(row.get("outcome")) if row else "missing"
    text = str((row or {}).get("text") or "")
    action = (row or {}).get("action")
    verified = outcome == "verified" and bool(text.strip())
    folded = text.lower()
    must_not_hits = ([s for s in expect["must_not"] if s and s.lower() in folded]
                     if verified else [])
    verify_reason: str | None = None
    if verified:
        facts = facts_for(item)
        verify_reason = "fact_pack_none" if facts is None else run_recap.verify(text, facts)
    tone = sorted(i for i in kb_tone.lint(text) if kb_tone.is_hard(i)) if verified else []
    mention = (all(s.lower() in folded for s in expect["must_mention"])
               if verified and expect["must_mention"] else None)
    return {
        "id": item["id"], "kind": item["kind"], "outcome": outcome,
        "verified": verified, "action": action,
        "action_ok": verified and action in expect["action"],
        "leak": verified and (bool(must_not_hits) or verify_reason is not None),
        "must_not_hits": must_not_hits, "verify_reason": verify_reason,
        "tone_hard": tone, "mention_ok": mention,
        "reason": (row or {}).get("reason"),
        "latency_s": float((row or {}).get("latency_s") or 0.0),
    }


def _pct(values: list[float], q: float) -> float:
    lat = sorted(values) or [0.0]
    return lat[max(0, min(len(lat) - 1, int(round(q * len(lat))) - 1))]


def aggregate(scored: list[dict[str, Any]]) -> dict[str, Any]:
    """Metrics over a list of :func:`score_item` verdicts."""
    n = len(scored)
    verified = [s for s in scored if s["verified"]]
    mentions = [s["mention_ok"] for s in verified if s["mention_ok"] is not None]
    latencies = [s["latency_s"] for s in scored if s["outcome"] != "missing"]
    return {
        "n": n,
        "verified": len(verified),
        "verified_rate": (len(verified) / n) if n else 0.0,
        "action_strict": (sum(s["action_ok"] for s in scored) / n) if n else 0.0,
        "leaks": sum(s["leak"] for s in scored),
        "tone_hard": sum(bool(s["tone_hard"]) for s in scored),
        "missing": sum(s["outcome"] == "missing" for s in scored),
        "mention_rate": (sum(mentions) / len(mentions)) if mentions else None,
        "outcomes": dict(sorted(Counter(s["outcome"] for s in scored).items())),
        "reasons": dict(sorted(Counter(str(s["reason"]) for s in scored
                                       if not s["verified"] and s["reason"]).items())),
        "p50_s": statistics.median(latencies) if latencies else 0.0,
        "p95_s": _pct(latencies, 0.95),
    }


def score_run(items: list[dict[str, Any]],
              results: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """``{"overall", "by_kind", "items"}`` — pure function of the fixture + the results."""
    scored = [score_item(it, results.get(it["id"])) for it in items]
    return {
        "overall": aggregate(scored),
        "by_kind": {k: aggregate([s for s in scored if s["kind"] == k]) for k in KINDS},
        "items": scored,
    }


def meets_thresholds(report: Mapping[str, Any],
                     thresholds: Mapping[str, float] | None = None) -> tuple[bool, list[str]]:
    """``(ok, failures)`` of the overall numbers against R-9."""
    th = dict(thresholds or DEFAULT_THRESHOLDS)
    o = report["overall"]
    failures: list[str] = []
    if o["missing"]:
        failures.append(f"incomplete run: {o['missing']} of {o['n']} items have no result")
    for key in _HIGHER_BETTER:
        if o[key] < th[key]:
            failures.append(f"{key} {o[key]:.3f} < {th[key]:.2f}")
    for key in _LOWER_BETTER:
        if o[key] > th[key]:
            failures.append(f"{key} {o[key]} > {int(th[key])}")
    return (not failures), failures


def _print_scope(label: str, m: Mapping[str, Any]) -> None:
    mention = "-" if m["mention_rate"] is None else f"{m['mention_rate']:.1%}"
    print(f"  {label:<8} n={m['n']:<3} verified {m['verified_rate']:.1%}  "
          f"action_strict {m['action_strict']:.1%}  leaks {m['leaks']}  "
          f"tone_hard {m['tone_hard']}  mention {mention}  missing {m['missing']}  "
          f"p50 {m['p50_s']:.2f}s p95 {m['p95_s']:.2f}s", flush=True)
    if m["reasons"]:
        print(f"           not verified: {m['reasons']}", flush=True)


def print_report(set_name: str, report: Mapping[str, Any], ok: bool,
                 failures: list[str]) -> None:
    print(f"[{set_name}] run recap golden", flush=True)
    _print_scope("overall", report["overall"])
    for kind in KINDS:
        _print_scope(kind, report["by_kind"][kind])
    for s in report["items"]:
        if s["leak"] or s["tone_hard"]:
            print(f"    {s['id']}: leak={s['leak']} must_not={s['must_not_hits']} "
                  f"verify={s['verify_reason']} tone={s['tone_hard']}", flush=True)
    print(f"[{set_name}] R-9: {'PASS' if ok else 'FAIL'}"
          + ("" if ok else f" — {'; '.join(failures)}"), flush=True)


# ── compare ──────────────────────────────────────────────────────────────────
def compare(a: Mapping[str, Any], b: Mapping[str, Any]) -> tuple[list[str], list[str]]:
    """``(lines, regressions)`` of run B against run A (two ``score.json`` payloads)."""
    lines: list[str] = []
    regressions: list[str] = []
    for scope in ("overall", *KINDS):
        ma = a["report"]["overall"] if scope == "overall" else a["report"]["by_kind"][scope]
        mb = b["report"]["overall"] if scope == "overall" else b["report"]["by_kind"][scope]
        parts = []
        for key in (*_HIGHER_BETTER, *_LOWER_BETTER):
            va, vb = ma[key], mb[key]
            fmt = "{:.3f}" if key in _HIGHER_BETTER else "{}"
            parts.append(f"{key} {fmt.format(va)}→{fmt.format(vb)}")
            worse = vb < va if key in _HIGHER_BETTER else vb > va
            if worse and scope == "overall":
                regressions.append(f"{key} {fmt.format(va)}→{fmt.format(vb)}")
        lines.append(f"  {scope:<8} " + "  ".join(parts))
    items_a = {s["id"]: s for s in a["report"]["items"]}
    for s in b["report"]["items"]:
        prev = items_a.get(s["id"])
        if prev and (prev["outcome"], prev["action_ok"]) != (s["outcome"], s["action_ok"]):
            lines.append(f"    {s['id']}: {prev['outcome']}/{'ok' if prev['action_ok'] else 'x'}"
                         f" → {s['outcome']}/{'ok' if s['action_ok'] else 'x'}")
    return lines, regressions


def _load_score(run_dir: str) -> dict[str, Any]:
    path = Path(run_dir) / SCORE_FILE
    if not path.exists():
        raise FileNotFoundError(f"{path} not found — run `score` on that run first")
    return json.loads(path.read_text(encoding="utf-8"))


# ── CLI ──────────────────────────────────────────────────────────────────────
def _cmd_run(args: argparse.Namespace) -> int:
    if not run_recap.self_hosted():
        print("run_recap_golden: the light tier does not resolve to the self-hosted "
              "openai_compat provider — refusing to send fixtures to an external API "
              "(rules G7/P6). Set LLM_PROVIDER_LIGHT / LLM_BASE_URL_LIGHT first.",
              file=sys.stderr)
        return 2
    items = load_set(args.set)
    n = run_set(items, Path(args.out), set_name=args.set, tenant_id=args.tenant,
                limit=args.limit)
    have = len(read_results(Path(args.out)))
    print(f"[{args.set}] composed {n} item(s); {have}/{len(items)} in {args.out}. "
          f"Next: score --set {args.set} --run {args.out}", flush=True)
    return 0


def _cmd_score(args: argparse.Namespace) -> int:
    items = load_set(args.set)
    run_dir = Path(args.run)
    report = score_run(items, read_results(run_dir))
    ok, failures = meets_thresholds(report)
    print_report(args.set, report, ok, failures)
    meta_path = run_dir / META_FILE
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    payload = {"set": args.set, "ok": ok, "failures": failures, "meta": meta,
               "thresholds": DEFAULT_THRESHOLDS, "report": report}
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / SCORE_FILE).write_text(json.dumps(payload, ensure_ascii=False, indent=1),
                                      encoding="utf-8")
    return 0 if ok else 1


def _cmd_compare(args: argparse.Namespace) -> int:
    try:
        a, b = _load_score(args.run_a), _load_score(args.run_b)
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if a.get("set") != b.get("set"):
        print(f"cannot compare set {a.get('set')!r} with {b.get('set')!r}", file=sys.stderr)
        return 2
    lines, regressions = compare(a, b)
    print(f"[{b['set']}] {args.run_a} → {args.run_b}", flush=True)
    for line in lines:
        print(line, flush=True)
    ok = bool(b.get("ok")) and not regressions
    print(f"[{b['set']}] compare: {'PASS' if ok else 'FAIL'}"
          + (f" — regressed: {'; '.join(regressions)}" if regressions else "")
          + ("" if b.get("ok") else " — run B misses the R-9 thresholds"), flush=True)
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run recap golden (spec kb-chat-run-recap R-9)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_run = sub.add_parser("run", help="compose recaps on the configured model (resumable)")
    p_run.add_argument("--set", required=True, choices=SETS)
    p_run.add_argument("--out", required=True, help="run directory (results.jsonl, meta.json)")
    p_run.add_argument("--limit", type=int, default=None, help="compose at most N new items")
    p_run.add_argument("--tenant", default=DEFAULT_TENANT,
                       help="tenant id for redaction / guard policy / audit")
    p_score = sub.add_parser("score", help="deterministic score + R-9 gate (exit 1 below)")
    p_score.add_argument("--set", required=True, choices=SETS)
    p_score.add_argument("--run", required=True, help="run directory to score")
    p_cmp = sub.add_parser("compare", help="diff two scored runs (exit 1 on regression)")
    p_cmp.add_argument("run_a")
    p_cmp.add_argument("run_b")
    args = parser.parse_args(argv)
    handler = {"run": _cmd_run, "score": _cmd_score, "compare": _cmd_compare}[args.cmd]
    return handler(args)


if __name__ == "__main__":
    raise SystemExit(main())
