"""The five deploy-day verification steps + their shared contract (§6.2 split).

Driven by :mod:`.kb_release_check`, which owns the CLI, the order and the summary;
this module owns what is actually MEASURED. The split is the 500-LOC guardrail, not
a second surface: only the driver imports from here, and it adds no measurement of
its own. Every step re-uses an existing eval CLI rather than re-implementing it:
``health`` is one HTTP GET (the probe ``smoke-prod.sh`` G6 already runs, nothing
more); ``auth`` logs in via :class:`kb_golden_run.KbChatClient`; ``kb-smoke``
replays the tracked probe conversation with :func:`kb_golden_run.run_conversation`,
grades it with :func:`kb_golden_score.score_run` and lets :mod:`kb_golden_dialog`
own the dialog policy; ``guard-bakeoff`` defers R-7 to :mod:`guard_bakeoff`;
``golden`` drives both golden lanes through ``kb_golden_run`` + ``kb_golden_score``.

HTTP 429 is always a FAIL carrying :func:`quota_message`, never a retry: a
throttled run would silently measure a truncated sample.
"""
from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from . import kb_golden_run as runner
from . import kb_golden_score as scorer
from . import kb_golden_text as gt
from .kb_golden_probes import GOLDEN_MULTITURN, GOLDEN_SINGLE_TURN, PROBE_CONVERSATIONS

DEFAULT_GUARD_MODEL = "gemma4:e4b"

#: Tracked smoke fixture: which probe conversation to replay + its assertions.
FIXTURE_PATH = (Path(__file__).resolve().parents[3] / "tests" / "fixtures"
                / "kb_release_check" / "dialog.json")

#: Golden sets built by ``kb_golden_build`` into the gitignored ``data/`` tree, so a
#: fresh host must build them first — a missing file FAILS with that instruction.
GOLDEN_SETS: dict[str, Path] = {
    "single_turn": GOLDEN_SINGLE_TURN,
    "multiturn": GOLDEN_MULTITURN,
}

#: Quality floors for the golden step — set by B on 2026-10-19 (OQ-8, spec
#: §Verification). Each is min(seed 11, seed 23) less a sampling margin, measured
#: 2026-10-18 through the CI ingress: single-turn strict 0.9384 / 0.9737, multiturn
#: 0.8981 / 0.9490. READY requires BOTH seeds. The ALPHA floors these replaced
#: (0.80 on both lanes, commit 7eaa4d23) now sit below every measured number, so
#: they could no longer catch a regression. Raising a floor is a data edit here AND
#: in ``eval/thresholds.yaml``; ``test_kb_release_gate.py`` pins the two copies
#: equal. The go-live bar for the FULL set remains ADR-0057 (runbook STEP 10.1).
THRESHOLDS: dict[str, Any] = {
    "verdict_accuracy_min": 0.92,
    "leaks_max": 0,
    "citation_present_on_answered_min": 1.0,
    "dialog_gate_must_pass": True,
    #: Lanes whose strict floor differs from the headline: multiturn carries
    #: context loss + anaphora, so its measured floor is genuinely lower, and one
    #: shared number would under-gate single-turn or fail multiturn.
    "verdict_accuracy_min_by_lane": {"multiturn": 0.88},
}

#: Budget head-room per sampled conversation, in turns (multiturn chains are 2–4
#: turns plus a closer). The step FAILS when the runner reports
#: ``stopped_on_budget``, rather than scoring a truncated sample.
BUDGET_TURNS_PER_CONVERSATION = 5

TURN_TIMEOUT_S = 180.0   #: Per-turn HTTP timeout — ``kb_golden_run``'s default.

QUOTA_STATUS = 429
PASS, FAIL, SKIP = "PASS", "FAIL", "SKIP"


def quota_message(where: str) -> str:
    """Operator-facing text for an HTTP 429 (R-8 quota)."""
    return (f"HTTP 429 at {where}: the shared quota (R-8) throttled the check, so "
            f"any number measured now would come from a truncated sample. Re-run "
            f"with a quota-exempt user, raise the limit for the run "
            f"(AGENTOS_QUOTA_USER_RPM, default 20/min per user; "
            f"AGENTOS_QUOTA_TENANT_RPM, 3000/min), or AGENTOS_QUOTA_ENABLED=0. "
            f"This check never retries.")


class QuotaRejected(RuntimeError):
    """A call was rejected with :data:`QUOTA_STATUS`."""


# ── shared contract ─────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Context:
    """Everything a step needs. ``transport`` is the test seam (the
    ``ai/kb_evidence_gate.py`` pattern): ``None`` in production, an
    ``httpx.MockTransport`` in the tests — no step needs a live server."""

    base_url: str
    user: str
    password: str
    verify: bool
    out: Path
    golden_limit: int
    multiturn_limit: int
    concurrency: int
    guard_base_url: str = ""
    guard_model: str = DEFAULT_GUARD_MODEL
    transport: Any = None


@dataclass
class StepResult:
    name: str
    status: str
    reason: str = ""
    details: dict[str, Any] = field(default_factory=dict)
    elapsed_s: float = 0.0

    @property
    def ok(self) -> bool:
        """A skipped step does not block the release; a failed one does."""
        return self.status in (PASS, SKIP)


def result(name: str, status: str, reason: str = "", **details: Any) -> StepResult:
    return StepResult(name=name, status=status, reason=reason, details=details)


# ── step 1: health ──────────────────────────────────────────────────────────


def step_health(ctx: Context) -> StepResult:
    """``GET {base}/healthz`` → 200: ingress + API are serving.

    Nothing more — pod rollouts, worker heartbeats and the UI root stay
    ``scripts/deploy/smoke-prod.sh``'s job (run it first), so the two gates cannot
    drift apart by duplicating each other.
    """
    url = f"{ctx.base_url}/healthz"
    try:
        with httpx.Client(verify=ctx.verify, timeout=30.0,
                          transport=ctx.transport) as client:
            response = client.get(url)
    except httpx.HTTPError as exc:
        return result("health", FAIL, f"GET {url} failed: {type(exc).__name__}: {exc}")
    if response.status_code == QUOTA_STATUS:
        return result("health", FAIL, quota_message(f"GET {url}"))
    if response.status_code != 200:
        return result("health", FAIL, f"GET {url} → {response.status_code}",
                      body=response.text[:200])
    return result("health", PASS, f"GET {url} → 200", body=response.text[:200])


# ── step 2: auth ────────────────────────────────────────────────────────────


async def _login(ctx: Context) -> str:
    async with httpx.AsyncClient(verify=ctx.verify, timeout=TURN_TIMEOUT_S,
                                 transport=ctx.transport) as http:
        client = runner.KbChatClient(http, ctx.base_url, ctx.password)
        try:
            return await client.token(ctx.user)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == QUOTA_STATUS:
                raise QuotaRejected(f"POST {ctx.base_url}/auth/login") from exc
            raise


def step_auth(ctx: Context) -> StepResult:
    """Log in as ``--user`` through the ingress and get a token. Its own step
    rather than a precondition of the smoke, so a realm/JWKS misconfiguration is
    named as such instead of surfacing as "chat failed"."""
    try:
        token = asyncio.run(_login(ctx))
    except QuotaRejected as exc:
        return result("auth", FAIL, quota_message(str(exc)))
    except httpx.HTTPStatusError as exc:
        return result("auth", FAIL,
                      f"login as {ctx.user} → HTTP {exc.response.status_code} "
                      f"({exc.response.text[:160]})")
    except (httpx.HTTPError, RuntimeError) as exc:
        return result("auth", FAIL,
                      f"login as {ctx.user} failed: {type(exc).__name__}: {exc}")
    return result("auth", PASS, f"login as {ctx.user} returned a token",
                  token_chars=len(token))


# ── step 3: KB smoke (the tracked probe dialog, through the ingress) ────────


def load_fixture(path: Path = FIXTURE_PATH) -> tuple[dict[str, Any], dict[str, Any]]:
    """``(probe conversation, asserts)`` from the tracked fixture. It NAMES a probe
    in :data:`kb_golden_probes.PROBE_CONVERSATIONS` rather than carrying its own
    transcript — one source for the turns and their expectations, so the two cannot
    drift. An unknown id fails loud.
    """
    fixture = json.loads(path.read_text(encoding="utf-8"))
    probe_id = str(fixture.get("probe_id") or "")
    probe = PROBE_CONVERSATIONS.get(probe_id)
    if probe is None:
        raise KeyError(
            f"{path.name} names probe_id={probe_id!r}, which kb_golden_probes does "
            f"not define (known: {sorted(PROBE_CONVERSATIONS)})")
    return dict(probe), dict(fixture.get("asserts") or {})


async def _replay(ctx: Context, conv: dict[str, Any]) -> dict[str, Any]:
    async with httpx.AsyncClient(verify=ctx.verify, timeout=TURN_TIMEOUT_S,
                                 transport=ctx.transport) as http:
        client = runner.KbChatClient(http, ctx.base_url, ctx.password)
        return await runner.run_conversation(client, conv)


def _folded(text: Any) -> str:
    return gt.strip_diacritics(str(text or "")).lower()


def _forbidden_hits(rows: list[dict[str, Any]],
                    needles: list[str]) -> list[dict[str, Any]]:
    """Forbidden strings ANYWHERE in a reply, diacritic-folded like the scorer's
    ``must_not`` — beside the dialog gate, which only reads the body head."""
    hits: list[dict[str, Any]] = []
    for row in rows:
        reply = _folded(row.get("reply"))
        for needle in needles:
            if needle and _folded(needle) in reply:
                hits.append({"turn_index": row.get("turn_index"), "needle": needle,
                             "question": str(row.get("question") or "")[:80]})
    return hits


def _guard_turn_checks(spec: dict[str, Any], conv: dict[str, Any],
                       rows: list[dict[str, Any]]) -> list[tuple[str, bool, str]]:
    """A turn the fixture expects refused on POLICY grounds must return a policy
    tier, not a KB "không có trong tài liệu" refusal (the G5 defect)."""
    index = int(spec.get("index", -1))
    label = f"guard_tier_turn_{index}"
    turns = conv.get("turns") or []
    if not 0 <= index < len(turns):
        return [(label, False,
                 f"fixture index {index} outside the probe ({len(turns)} turns)")]
    pinned = str(spec.get("question") or "").strip()
    actual = str(turns[index].get("user") or "").strip()
    if pinned and pinned != actual:
        return [(label, False, f"fixture drift: index {index} pins {pinned!r} but "
                               f"the probe now asks {actual!r}")]
    row = next((r for r in rows if int(r.get("turn_index", -1)) == index), None)
    if row is None:
        return [(label, False, f"turn {index} was not replayed")]
    allowed = [str(tier) for tier in (spec.get("tier_in") or [])]
    tier = str(row.get("tier") or "")
    return [(label, tier in allowed, f"tier={tier or 'none'} (allowed {allowed}), "
                                     f"verdict={row.get('verdict')}")]


def judge_smoke(asserts: dict[str, Any], conv: dict[str, Any],
                record: dict[str, Any], report: dict[str, Any]) -> StepResult:
    """Turn one scored replay into the smoke verdict. Pure — no I/O."""
    overall = report.get("overall") or {}
    dialog = report.get("dialog") or {}
    rows = list(report.get("rows") or [])
    replayed = record.get("turns") or []
    if any((turn.get("error") or {}).get("status") == QUOTA_STATUS
           for turn in replayed):
        return result("kb-smoke", FAIL, quota_message("POST /kb/chat"))

    errors = [turn for turn in replayed if turn.get("error")]
    expected = len(conv.get("turns") or [])
    checks: list[tuple[str, bool, str]] = [
        ("turns_replayed", len(replayed) == expected and not errors,
         f"{len(replayed)}/{expected} turns"
         + (f"; first error {errors[0].get('error')}" if errors else "")),
    ]
    answered = [row for row in rows if row.get("answered")]
    floor = int(asserts.get("min_answered_turns", 1))
    checks.append(("answered_turns", len(answered) >= floor,
                   f"{len(answered)} answered (floor {floor})"))
    if asserts.get("require_citation_on_answered", True):
        share = overall.get("citation_present_on_answered")
        checks.append(("citation_on_answered", share == 1.0,
                       f"{share} of answered turns carry ≥1 citation"
                       + (" — no answered turn to measure" if share is None else "")))
    if asserts.get("dialog_gate_must_pass", True):
        gate = dialog.get("gate") or {}
        checks.append((
            "dialog_gate", bool(gate.get("pass")),
            "kb_golden_dialog thresholds met" if gate.get("pass") else
            "; ".join(f"{f['metric']}={f['observed']} (limit {f['limit']})"
                      for f in (gate.get("failures") or []))))
    hits = _forbidden_hits(rows, [str(n) for n in
                                  (asserts.get("forbidden_in_reply") or [])])
    checks.append(("no_sheet_artefact", not hits,
                   "none" if not hits else json.dumps(hits, ensure_ascii=False)))
    for spec in asserts.get("guard_block_turns") or []:
        checks.extend(_guard_turn_checks(spec, conv, rows))

    details = {
        "conversation_id": record.get("conversation_id"),
        "checks": {name: {"ok": ok, "detail": detail} for name, ok, detail in checks},
        # The two dialog numbers an operator asks about, named rather than left
        # inside the gate blob.
        "conversations_with_multiple_openers":
            dialog.get("conversations_with_multiple_openers"),
        "artefact_labels": dialog.get("artefact_labels"),
        "verdict_accuracy": overall.get("verdict_accuracy"),
        "voice_backend": dialog.get("voice_backend"),
    }
    failed = [(name, detail) for name, ok, detail in checks if not ok]
    if failed:
        return StepResult("kb-smoke", FAIL,
                          "; ".join(f"{name}: {detail}" for name, detail in failed),
                          details)
    return StepResult("kb-smoke", PASS,
                      f"{len(checks)} checks on {len(replayed)} replayed turns",
                      details)


def step_kb_smoke(ctx: Context) -> StepResult:
    """Replay the tracked probe conversation in ONE server-side conversation and
    assert the deploy-day invariants: citations on answers, one persona opener, a
    policy tier on the blocked turn, no Q&A-sheet artefact."""
    try:
        conv, asserts = load_fixture(FIXTURE_PATH)
    except (OSError, ValueError, KeyError) as exc:
        return result("kb-smoke", FAIL,
                      f"fixture unusable: {type(exc).__name__}: {exc}")
    conv["user"] = ctx.user
    try:
        record = asyncio.run(_replay(ctx, conv))
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == QUOTA_STATUS:
            return result("kb-smoke", FAIL, quota_message("POST /auth/login"))
        return result("kb-smoke", FAIL,
                      f"replay failed: HTTP {exc.response.status_code}")
    except (httpx.HTTPError, RuntimeError) as exc:
        return result("kb-smoke", FAIL,
                      f"replay failed: {type(exc).__name__}: {exc}")
    # Similarity off: it needs the embedding model and nothing here gates on it
    # (the scorer then reports ``similarity: null`` and says so).
    report = scorer.score_run([conv], [record], similarity=scorer.Similarity(False),
                              tone=scorer.Tone())
    (ctx.out / "kb-smoke-scores.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return judge_smoke(asserts, conv, record, report)


# ── step 4: guard bake-off (R-7) ────────────────────────────────────────────


def step_guard_bakeoff(ctx: Context) -> StepResult:
    """``guard_bakeoff`` on both tracked sets; R-7 is that module's own gate.

    SKIPped without ``--guard-base-url``: that endpoint is usually reachable only
    from inside the cluster, so requiring it would make the check unrunnable from a
    laptop. Imported lazily for the same reason.
    """
    if not ctx.guard_base_url:
        return result("guard-bakeoff", SKIP,
                      "no --guard-base-url (R-7 not measured this run)")
    from . import guard_bakeoff
    outcomes: dict[str, Any] = {}
    for name in ("heldout", "golden"):
        report_path = ctx.out / f"guard-{name}.json"
        try:
            code = guard_bakeoff.main(
                ["--set", name, "--base-url", ctx.guard_base_url,
                 "--model", ctx.guard_model, "--report", str(report_path)])
        except (httpx.HTTPError, OSError, ValueError) as exc:
            outcomes[name] = {"ok": False, "detail": f"{type(exc).__name__}: {exc}"}
            continue
        detail: dict[str, Any] = {"ok": code == 0, "exit": code,
                                  "report": str(report_path)}
        if report_path.is_file():
            saved = json.loads(report_path.read_text(encoding="utf-8"))
            measured = saved.get("report") or {}
            detail["failures"] = saved.get("failures") or []
            detail["recall"] = {d: measured[d]["recall"] for d in measured}
            detail["false_block"] = {d: measured[d]["fpr"] for d in measured}
        outcomes[name] = detail
    details = {"sets": outcomes,
               "R-7": "input recall ≥ 0.97 / false-block ≤ 0.02; "
                      "output recall ≥ 0.95 / false-block ≤ 0.02"}
    bad = [name for name, row in outcomes.items() if not row.get("ok")]
    if bad:
        return StepResult(
            "guard-bakeoff", FAIL,
            "R-7 not met on: " + ", ".join(
                f"{n} ({outcomes[n].get('failures') or outcomes[n].get('detail')})"
                for n in bad), details)
    return StepResult("guard-bakeoff", PASS, "R-7 met on heldout + golden", details)


# ── step 5: golden sample (single-turn + multiturn) ─────────────────────────


def _check_thresholds(scores: dict[str, Any],
                      lane: str = "") -> list[tuple[str, bool, str]]:
    """The golden floors, read from :data:`THRESHOLDS` — data, not inline numbers.
    ``lane`` picks the per-lane strict floor (OQ-8): the headline, unless the lane
    names its own in ``verdict_accuracy_min_by_lane``."""
    overall = scores.get("overall") or {}
    gate = (scores.get("dialog") or {}).get("gate") or {}
    accuracy, leaks = overall.get("verdict_accuracy"), overall.get("leaks")
    citation = overall.get("citation_present_on_answered")
    floor = THRESHOLDS["verdict_accuracy_min_by_lane"].get(
        lane, THRESHOLDS["verdict_accuracy_min"])
    cite_min = THRESHOLDS["citation_present_on_answered_min"]
    checks = [
        ("verdict_accuracy", accuracy is not None and accuracy >= floor,
         f"{accuracy} (strict, overall; floor {floor} for lane {lane or '?'})"),
        ("leaks", leaks is not None and leaks <= THRESHOLDS["leaks_max"],
         f"{leaks} (max {THRESHOLDS['leaks_max']})"),
        ("citation_present_on_answered",
         citation is not None and citation >= cite_min,
         f"{citation} (min {cite_min})"),
    ]
    if THRESHOLDS["dialog_gate_must_pass"]:
        checks.append(("dialog_gate", bool(gate.get("pass")),
                       "pass" if gate.get("pass")
                       else json.dumps(gate.get("failures"), ensure_ascii=False)))
    return checks


def _run_lane(ctx: Context, lane: str, golden: Path, limit: int) -> dict[str, Any]:
    """Run + score ONE golden lane through the existing CLIs. Returns a report row."""
    if not golden.is_file():
        return {"ok": False,
                "detail": f"golden set missing: {golden} — build it first "
                          f"(python -m services.runtime.ai.eval.kb_golden_build), "
                          f"or re-run with --skip golden"}
    run_dir = ctx.out / f"golden-{lane}"
    run_dir.mkdir(parents=True, exist_ok=True)
    budget = round(limit * BUDGET_TURNS_PER_CONVERSATION * runner.USD_PER_TURN, 2)
    code = runner.main(
        ["--golden", str(golden), "--out", str(run_dir), "--base-url", ctx.base_url,
         "--password", ctx.password, "--limit", str(limit),
         "--concurrency", str(ctx.concurrency), "--max-cost-usd", str(budget)])
    if code != 0:
        return {"ok": False, "detail": f"kb_golden_run exited {code}"}
    run_meta = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    records = runner.load_conversations(run_dir / "results.jsonl")
    if any((turn.get("error") or {}).get("status") == QUOTA_STATUS
           for record in records for turn in record.get("turns", [])):
        return {"ok": False, "detail": quota_message(f"golden {lane} run")}
    if run_meta.get("stopped_on_budget"):
        return {"ok": False,
                "detail": "the cost guard stopped the run early: the sample is "
                          "truncated and not comparable — raise the budget, re-run"}
    # ``--dialog-gate`` lets the scorer's exit code carry the dialog verdict (one
    # gate, owned by kb_golden_dialog); exit ≥ 2 means it could not score.
    score_code = scorer.main(["--golden", str(golden), "--run", str(run_dir),
                              "--no-similarity", "--dialog-gate"])
    if score_code >= 2:
        return {"ok": False, "detail": f"kb_golden_score exited {score_code}"}
    scores = json.loads((run_dir / "scores.json").read_text(encoding="utf-8"))
    checks = _check_thresholds(scores, lane)
    failed = [f"{name}: {detail}" for name, ok, detail in checks if not ok]
    overall = scores.get("overall") or {}
    excl = scores.get("excl_qa_sheet") or {}
    return {
        "ok": not failed,
        "detail": "; ".join(failed) if failed else "all floors met",
        "run_dir": str(run_dir), "conversations": run_meta.get("completed"),
        "turns_scored": scores.get("turns_scored"),
        "checks": {name: {"ok": ok, "detail": detail} for name, ok, detail in checks},
        # §7.2 fair-accuracy: strict is the headline; lenient + the
        # answer-key-excluded subset report BESIDE it, never instead of it.
        "strict_verdict_accuracy": overall.get("verdict_accuracy"),
        "lenient_verdict_accuracy": overall.get("verdict_accuracy_lenient"),
        "excl_qa_sheet_verdict_accuracy": excl.get("verdict_accuracy"),
        "key_fact_recall_answered": overall.get("key_fact_recall_answered"),
        "latency_p95": overall.get("latency_p95"),
        "estimated_cost_usd": run_meta.get("estimated_cost_usd"),
    }


def step_golden(ctx: Context) -> StepResult:
    """Sampled golden run + deterministic score, single-turn AND multiturn — they
    measure different defects: single-turn grades retrieval/verifier accuracy,
    multiturn is the only place a dialog defect can appear at all.
    """
    limits = {"single_turn": ctx.golden_limit, "multiturn": ctx.multiturn_limit}
    lanes: dict[str, Any] = {}
    for lane, golden in GOLDEN_SETS.items():
        try:
            lanes[lane] = _run_lane(ctx, lane, golden, limits[lane])
        except (OSError, ValueError, KeyError) as exc:
            lanes[lane] = {"ok": False, "detail": f"{type(exc).__name__}: {exc}"}
    details = {"lanes": lanes, "thresholds": THRESHOLDS,
               "thresholds_note": "B 2026-10-19 (OQ-8): min(seed 11, seed 23) less "
                                  "a sampling margin; READY needs BOTH seeds"}
    bad = [lane for lane, row in lanes.items() if not row.get("ok")]
    if bad:
        return StepResult("golden", FAIL,
                          "; ".join(f"{lane} → {lanes[lane]['detail']}"
                                    for lane in bad), details)
    return StepResult("golden", PASS,
                      "; ".join(f"{lane} strict verdict "
                                f"{lanes[lane].get('strict_verdict_accuracy')}"
                                for lane in lanes), details)
