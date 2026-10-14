"""Closed-loop load test for the KB chatbot through the ingress (R-16, TD-0313).

    python -m services.runtime.ai.eval.kb_load_test \
        --base-url https://agentops.test/api --levels 1,2,4,8,12 \
        --duration-s 60 --questions data/knowledge-base/golden/conversations.jsonl \
        --out data/knowledge-base/load/runs/<ts>/

For each concurrency level it runs that many closed-loop "users" for
``--duration-s`` (send a turn, wait for the full SSE answer, send the next),
recording per-turn **time to first frame** + **total** latency, the ``verdict``
/ ``tier`` from the ``done`` frame, and the HTTP status / stream error. It also
watches two ``kubectl``-free signals that pin down the TD-0313 failure mode:
``/healthz`` latency every second (a rising value = the single uvicorn event
loop being starved, the exact thing that SIGKILLed the pod), and ``/metrics``
before/after each level for ``agentops_llm_inflight_calls`` +
``agentops_llm_concurrency_rejected_total`` (the Stage-1 semaphore in
``ai/llm_concurrency.py``).

Through the ingress, not an in-process client — bypassing ingress + SSE bus +
the single-worker loop would miss the contention TD-0313 is about
(``.kiro/steering/rules.md`` §5.8). Login + SSE plumbing is **reused** from
:mod:`.kb_golden_run` (``KbChatClient`` auth, ``parse_sse_lines`` /
``collect_turn`` wire format); only the first-frame stopwatch is new.

**Saturation point** = first level whose p95 total latency exceeds ``2×`` the
lowest level's, or whose error rate exceeds ``1%``. No network runs at import
time, so the pure helpers are unit-testable without a cluster.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from collections import Counter
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import httpx

from .kb_golden_probes import TENANT_USERS
from .kb_golden_run import (
    DEFAULT_BASE,
    DEFAULT_PASSWORD,
    KbChatClient,
    collect_turn,
    parse_sse_lines,
    tls_verify_for,
)
from .kb_load_test_report import render_report

DEFAULT_LEVELS = "1,2,4,8,12"
DEFAULT_DURATION_S = 60.0
DEFAULT_TENANT = "fptshop"

#: Let server-side in-flight calls drain between levels so each level starts from
#: a clean baseline metric snapshot and recovered ``/healthz``.
COOLDOWN_S = 3.0
#: Ceiling for one ``/healthz`` probe — a starved loop should surface as a high
#: latency sample, not an exception, so the ceiling is generous.
HEALTHZ_TIMEOUT_S = 15.0

#: Saturation thresholds (task brief / R-16 acceptance).
P95_SATURATION_MULTIPLE = 2.0
ERROR_RATE_SATURATION = 0.01

_TERMINAL_EVENTS = frozenset({"done", "error"})


# ── questions ────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Question:
    """One stateless load question + the identity that should ask it."""

    text: str
    tenant: str
    user: str


def normalize_questions(records: Iterable[dict[str, Any]]) -> list[Question]:
    """Flatten assorted record shapes into single-turn load questions.

    Accepts both a golden ``conversations.jsonl`` row
    (``{tenant, turns:[{user}]}`` — the first turn is used, since follow-ups
    need server-side conversation state a stateless load turn does not carry) and
    a plain ``{question|message, tenant?, user?}`` row. The login identity is the
    row's explicit ``user`` or the seeded demo user for its tenant
    (``TENANT_USERS``), so the driver authenticates exactly as kb_golden_run.
    """
    out: list[Question] = []
    for rec in records:
        tenant = str(rec.get("tenant") or DEFAULT_TENANT)
        user = str(rec.get("user") or TENANT_USERS.get(tenant)
                   or TENANT_USERS[DEFAULT_TENANT])
        text = rec.get("question") or rec.get("message")
        if not text:
            turns = rec.get("turns") or []
            if turns:
                text = turns[0].get("user")
        if not text:
            continue
        out.append(Question(text=str(text), tenant=tenant, user=user))
    return out


def load_questions(path: Path) -> list[Question]:
    with path.open(encoding="utf-8") as fh:
        records = [json.loads(line) for line in fh if line.strip()]
    return normalize_questions(records)


def parse_levels(spec: str) -> list[int]:
    """``"1,2,4,8,12"`` → ``[1, 2, 4, 8, 12]`` (ramp order preserved)."""
    levels: list[int] = []
    for token in spec.split(","):
        token = token.strip()
        if not token:
            continue
        value = int(token)
        if value < 1:
            raise ValueError(f"concurrency level must be >= 1, got {value}")
        levels.append(value)
    if not levels:
        raise ValueError(f"no concurrency levels parsed from {spec!r}")
    return levels


# ── pure stats ───────────────────────────────────────────────────────────────


def percentile(values: Iterable[float | None], q: float) -> float | None:
    """Nearest-rank percentile (``q`` in 0..1), ``None`` on empty.

    Same method as ``kb_golden_score._percentile`` so a latency number here lines
    up with the golden report's; kept local because that one is private and this
    is the load test's public, tested contract.
    """
    present = sorted(v for v in values if isinstance(v, (int, float)))
    if not present:
        return None
    index = min(len(present) - 1, max(0, int(round(q * (len(present) - 1)))))
    return round(float(present[index]), 3)


def parse_prometheus(text: str) -> dict[str, float]:
    """Sum sample values by bare metric name across all label sets.

    Enough of the Prometheus text exposition format for scalar families: skips
    ``#`` HELP/TYPE lines, reads ``name{labels} value`` or ``name value``, and
    folds label sets together (so ``..._rejected_total{feature=...}`` across
    features becomes one running total). The value sits after the last ``}``
    (label values here never contain ``}``); a trailing timestamp is ignored.
    """
    totals: dict[str, float] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "{" in line:
            name = line[:line.index("{")]
            rest = line[line.rindex("}") + 1:].strip()
        else:
            name, _, rest = line.partition(" ")
            rest = rest.strip()
        parts = rest.split()
        if not parts:
            continue
        try:
            value = float(parts[0])
        except ValueError:
            continue
        totals[name] = totals.get(name, 0.0) + value
    return totals


def llm_signals(totals: dict[str, float]) -> dict[str, float | None]:
    """Pull the TD-0313 concurrency signals out of a parsed /metrics snapshot."""
    return {
        "inflight": totals.get("agentops_llm_inflight_calls"),
        "rejected_total": totals.get("agentops_llm_concurrency_rejected_total", 0.0),
        "limit": totals.get("agentops_llm_concurrency_limit"),
    }


def detect_saturation(levels: list[dict[str, Any]], *,
                      p95_multiple: float = P95_SATURATION_MULTIPLE,
                      max_error_rate: float = ERROR_RATE_SATURATION) -> dict[str, Any]:
    """First level (ascending concurrency) whose p95 total latency exceeds
    ``p95_multiple``× the lowest level's, or whose error rate exceeds
    ``max_error_rate``. ``saturated=False`` if no level trips in the range run."""
    if not levels:
        return {"saturated": False, "concurrency": None, "reasons": [],
                "baseline_p95": None, "baseline_concurrency": None}
    ordered = sorted(levels, key=lambda lvl: lvl["concurrency"])
    baseline = ordered[0]
    base_p95 = baseline.get("total_p95")
    for level in ordered:
        reasons: list[str] = []
        p95 = level.get("total_p95")
        if base_p95 and p95 is not None and p95 > p95_multiple * base_p95:
            reasons.append(
                f"p95 {p95:.2f}s > {p95_multiple:g}× baseline {base_p95:.2f}s")
        if level.get("error_rate", 0.0) > max_error_rate:
            reasons.append(
                f"error rate {level['error_rate'] * 100:.1f}% > {max_error_rate * 100:g}%")
        if reasons:
            return {"saturated": True, "concurrency": level["concurrency"],
                    "reasons": reasons, "baseline_p95": base_p95,
                    "baseline_concurrency": baseline["concurrency"]}
    return {"saturated": False, "concurrency": None, "reasons": [],
            "baseline_p95": base_p95, "baseline_concurrency": baseline["concurrency"]}


# ── per-turn execution ───────────────────────────────────────────────────────


@dataclass
class TurnResult:
    ok: bool
    status: int | None
    ttff_s: float | None
    total_s: float
    verdict: str | None
    tier: str | None
    error: str | None
    tenant: str
    concurrency: int


async def timed_ask(http: httpx.AsyncClient, base_url: str, token: str,
                    question: Question, *, concurrency: int,
                    timeout: float) -> TurnResult:
    """One stateless KB turn, timing time-to-first-frame and total.

    Reuses the production SSE vocabulary via ``parse_sse_lines`` /
    ``collect_turn`` (imported from kb_golden_run, not reimplemented); the only
    addition over ``KbChatClient.ask`` is the first-frame stopwatch. TTFF is the
    wall time to the first fully-parsed SSE frame; a non-2xx or a transport error
    is a recorded failure, never a crash that aborts the level.
    """
    headers = {"Authorization": f"Bearer {token}", "Accept": "text/event-stream"}
    started = time.perf_counter()
    ttff: float | None = None
    status: int | None = None
    frames: list[tuple[str, dict[str, Any]]] = []
    try:
        async with http.stream("POST", f"{base_url}/kb/chat", headers=headers,
                               json={"message": question.text},
                               timeout=timeout) as response:
            status = response.status_code
            if response.status_code >= 300:
                await response.aread()
                return TurnResult(False, status, None,
                                  round(time.perf_counter() - started, 3), None,
                                  None, f"HTTP_{status}", question.tenant,
                                  concurrency)
            buffer: list[str] = []
            async for line in response.aiter_lines():
                buffer.append(line)
                if line == "":
                    new = list(parse_sse_lines(buffer))
                    buffer.clear()
                    if new and ttff is None:
                        ttff = round(time.perf_counter() - started, 3)
                    frames.extend(new)
                    if frames and frames[-1][0] in _TERMINAL_EVENTS:
                        break
            if buffer:
                frames.extend(parse_sse_lines([*buffer, ""]))
    except (httpx.HTTPError, asyncio.TimeoutError) as exc:
        return TurnResult(False, status, ttff,
                          round(time.perf_counter() - started, 3), None, None,
                          type(exc).__name__, question.tenant, concurrency)
    observed = collect_turn(frames)
    done = observed.get("done") or {}
    error = observed.get("error")
    return TurnResult(
        ok=error is None, status=status or 200, ttff_s=ttff,
        total_s=round(time.perf_counter() - started, 3),
        verdict=done.get("verdict"), tier=done.get("tier"),
        error=(error or {}).get("error") if error else None,
        tenant=question.tenant, concurrency=concurrency)


async def poll_healthz(http: httpx.AsyncClient, base_url: str) -> dict[str, Any]:
    """One ``/healthz`` probe. A starved event loop surfaces as a high latency
    sample (or an error) — the TD-0313 symptom this watches for. ``/healthz``
    is reached through the ingress (``/api`` is stripped) with no auth."""
    started = time.perf_counter()
    try:
        response = await http.get(f"{base_url}/healthz", timeout=HEALTHZ_TIMEOUT_S)
        return {"latency_s": round(time.perf_counter() - started, 3),
                "ok": response.status_code == 200, "status": response.status_code}
    except (httpx.HTTPError, asyncio.TimeoutError) as exc:
        return {"latency_s": round(time.perf_counter() - started, 3),
                "ok": False, "status": type(exc).__name__}


async def fetch_metrics(http: httpx.AsyncClient,
                        base_url: str) -> dict[str, float | None] | None:
    """Snapshot the TD-0313 LLM concurrency signals from ``/metrics``
    (best-effort — a scrape failure records ``None`` rather than aborting)."""
    try:
        response = await http.get(f"{base_url}/metrics", timeout=HEALTHZ_TIMEOUT_S)
        if response.status_code != 200:
            return None
        return llm_signals(parse_prometheus(response.text))
    except (httpx.HTTPError, asyncio.TimeoutError):
        return None


# ── level execution ──────────────────────────────────────────────────────────


async def run_level(http: httpx.AsyncClient, client: KbChatClient, base_url: str,
                    questions: list[Question], concurrency: int, duration_s: float,
                    timeout: float, sink: Any) -> tuple[list[TurnResult],
                                                        list[dict[str, Any]], float]:
    """Closed-loop: ``concurrency`` users send back-to-back turns until the
    duration elapses; a background task probes ``/healthz`` every second."""
    deadline = time.perf_counter() + duration_s
    results: list[TurnResult] = []
    healthz: list[dict[str, Any]] = []
    stop = asyncio.Event()
    started = time.perf_counter()

    async def drive_user(worker_id: int) -> None:
        cursor = worker_id
        while time.perf_counter() < deadline:
            question = questions[cursor % len(questions)]
            cursor += max(1, concurrency)
            token = await client.token(question.user)
            result = await timed_ask(http, base_url, token, question,
                                     concurrency=concurrency, timeout=timeout)
            results.append(result)
            if sink is not None:
                sink.write(json.dumps(asdict(result), ensure_ascii=False) + "\n")

    async def monitor() -> None:
        while not stop.is_set():
            sample = await poll_healthz(http, base_url)
            sample["t"] = round(time.perf_counter() - started, 1)
            healthz.append(sample)
            try:
                await asyncio.wait_for(stop.wait(), timeout=1.0)
            except asyncio.TimeoutError:
                pass

    monitor_task = asyncio.create_task(monitor())
    await asyncio.gather(*(drive_user(w) for w in range(concurrency)))
    stop.set()
    await monitor_task
    return results, healthz, time.perf_counter() - started


def summarize_level(concurrency: int, results: list[TurnResult],
                    healthz: list[dict[str, Any]], elapsed: float,
                    before: dict[str, float | None] | None,
                    after: dict[str, float | None] | None) -> dict[str, Any]:
    """Fold one level's raw turns + probes into reportable statistics."""
    total = len(results)
    errors = sum(1 for r in results if not r.ok)
    ok_latency = [r.total_s for r in results if r.ok]
    ttffs = [r.ttff_s for r in results if r.ttff_s is not None]
    hz_latency = [h["latency_s"] for h in healthz if h.get("latency_s") is not None]
    rejected_delta = None
    if (before and after and before.get("rejected_total") is not None
            and after.get("rejected_total") is not None):
        rejected_delta = round(after["rejected_total"] - before["rejected_total"], 1)
    return {
        "concurrency": concurrency,
        "turns": total,
        "errors": errors,
        "error_rate": round(errors / total, 4) if total else 0.0,
        "throughput_rps": round(total / elapsed, 3) if elapsed > 0 else 0.0,
        "elapsed_s": round(elapsed, 1),
        "ttff_p50": percentile(ttffs, 0.5),
        "ttff_p95": percentile(ttffs, 0.95),
        "total_p50": percentile(ok_latency, 0.5),
        "total_p95": percentile(ok_latency, 0.95),
        "verdicts": dict(Counter(r.verdict or "none" for r in results)),
        "tiers": dict(Counter(r.tier or "none" for r in results)),
        "statuses": dict(Counter(str(r.status) for r in results)),
        "healthz_polls": len(healthz),
        "healthz_errors": sum(1 for h in healthz if not h.get("ok")),
        "healthz_max_s": max(hz_latency) if hz_latency else None,
        "healthz_p95_s": percentile(hz_latency, 0.95),
        "llm_before": before,
        "llm_after": after,
        "rejected_delta": rejected_delta,
    }


async def run_load_test(*, base_url: str, levels: list[int], duration_s: float,
                        questions: list[Question], password: str, timeout: float,
                        out_dir: Path) -> dict[str, Any]:
    """Ramp every level in order, writing raw turns to ``turns.jsonl`` as they
    finish, and return the structured report."""
    verify = tls_verify_for(base_url)
    limits = httpx.Limits(max_connections=max(16, max(levels) * 4),
                          max_keepalive_connections=max(8, max(levels) * 2))
    level_stats: list[dict[str, Any]] = []
    async with httpx.AsyncClient(verify=verify, timeout=timeout,
                                 limits=limits) as http:
        client = KbChatClient(http, base_url, password)
        for username in sorted({q.user for q in questions}):
            await client.token(username)  # warm login — fail fast on bad creds
        with (out_dir / "turns.jsonl").open("w", encoding="utf-8") as sink:
            for concurrency in levels:
                before = await fetch_metrics(http, base_url)
                results, healthz, elapsed = await run_level(
                    http, client, base_url, questions, concurrency, duration_s,
                    timeout, sink)
                after = await fetch_metrics(http, base_url)
                stats = summarize_level(concurrency, results, healthz, elapsed,
                                        before, after)
                level_stats.append(stats)
                print(f"[load] concurrency={concurrency} turns={stats['turns']} "
                      f"p95={stats['total_p95']}s rps={stats['throughput_rps']} "
                      f"err={stats['error_rate'] * 100:.1f}% "
                      f"healthz_max={stats['healthz_max_s']}s", file=sys.stderr)
                await asyncio.sleep(COOLDOWN_S)
    return {
        "meta": {
            "base_url": base_url,
            "levels": levels,
            "duration_s": duration_s,
            "question_count": len(questions),
            "tls_verify": verify,
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        },
        "levels": level_stats,
        "saturation": detect_saturation(level_stats),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Closed-loop load test for the KB chatbot (R-16, TD-0313)")
    parser.add_argument("--base-url", default=DEFAULT_BASE)
    parser.add_argument("--levels", default=DEFAULT_LEVELS,
                        help="comma-separated concurrency levels, e.g. 1,2,4,8,12")
    parser.add_argument("--duration-s", type=float, default=DEFAULT_DURATION_S,
                        help="closed-loop duration per level (seconds)")
    parser.add_argument("--questions", required=True,
                        help="JSONL of questions, or a golden conversations.jsonl")
    parser.add_argument("--out", required=True, help="output directory")
    parser.add_argument("--password", default=DEFAULT_PASSWORD)
    parser.add_argument("--timeout", type=float, default=180.0)
    args = parser.parse_args(argv)

    try:
        levels = parse_levels(args.levels)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    questions_path = Path(args.questions)
    if not questions_path.is_file():
        print(f"ERROR: questions file not found: {questions_path}", file=sys.stderr)
        return 2
    questions = load_questions(questions_path)
    if not questions:
        print(f"ERROR: no questions parsed from {questions_path}", file=sys.stderr)
        return 2
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    if not tls_verify_for(args.base_url):
        print(f"[load] TLS verification OFF for local self-signed host "
              f"{httpx.URL(args.base_url).host}", file=sys.stderr)
    print(f"[load] levels={levels} duration={args.duration_s:g}s/level "
          f"questions={len(questions)} → {out_dir}", file=sys.stderr)

    try:
        report = asyncio.run(run_load_test(
            base_url=args.base_url, levels=levels, duration_s=args.duration_s,
            questions=questions, password=args.password, timeout=args.timeout,
            out_dir=out_dir))
    except (httpx.HTTPError, RuntimeError) as exc:
        print(f"ERROR: load test could not start: {exc}", file=sys.stderr)
        return 2

    (out_dir / "load_test.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "load_test.html").write_text(render_report(report), encoding="utf-8")
    print(json.dumps(report["saturation"], ensure_ascii=False, indent=2))
    print(str(out_dir / "load_test.html"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
