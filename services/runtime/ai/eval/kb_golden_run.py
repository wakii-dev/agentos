"""Golden-set runner — drives the REAL KB chatbot through the ingress (T-26).

    python -m services.runtime.ai.eval.kb_golden_run \
        --limit 60 --sample-seed 7 --concurrency 4 --max-cost-usd 1 \
        --out tmp/kb-golden-runs/<ts>/   # --golden defaults to the tracked fixture

Why the ingress and not an in-process ``TestClient``: a ``uvicorn``/pytest run
bypasses ingress path rewriting, the SSE bus, Keycloak auth and the real
retrieval stack, which is exactly how a route mismatch once passed a green test
suite (``.kiro/steering/rules.md`` §5.8). Everything here therefore speaks
HTTP to ``https://agentos.test:8443/api``, logs in with the seeded demo user of the
conversation's tenant, and reads the production SSE vocabulary
(``delta`` / ``rewrite`` / ``tool_call`` / ``done`` / ``error``). ``--transport bff``
logs in through the BFF (OIDC form, session cookie + CSRF, ``/bff/api/kb/chat``)
for a realm whose test client has no direct grant (TD-1201,
:mod:`.kb_golden_transport_bff`); the recorded turns are the same shape.

The login credential is **not** defaulted onto a shared host: ``--password`` →
``KB_CHECK_PASSWORD`` → ``demo`` for a LOCAL dev host only, through the one rule
in :mod:`.kb_eval_auth` (R-11). Prefer the env var — ``argv`` is ``ps``-readable.
Identity matters as much as credentials: pass ``--user-for TENANT=USERNAME`` for
any run used as evidence (see the ``--user-for`` help and §Verification).

Three properties the runner has to have because a full set is thousands of LLM
turns:

* **Resume** — ``results.jsonl`` is append-only and read back on start, so an
  interrupted run continues instead of re-paying for finished conversations.
* **Budget guard** — turns are counted against ``--max-cost-usd`` at
  :data:`USD_PER_TURN` (the spec's Haiku estimate; ``done.data`` carries no cost
  field today, so the estimate is the honest number and is labelled as such); the
  REPORTED cost charges only :data:`MODEL_TIERS` turns (TD-0305).
  The estimate is printed BEFORE the first request.
* **Stratified sampling** — ``--limit`` round-robins across kinds after a seeded
  shuffle, so a 60-conversation smoke still covers every kind instead of 60
  ``direct`` rows.

Turns inside one conversation run sequentially (the follow-ups depend on the
server-side conversation state); conversations run concurrently up to
``--concurrency``.

**Quota pacing** (``--min-interval-s``, default :data:`DEFAULT_MIN_INTERVAL_S`)
keeps one account under the server's per-user quota and retries a 429 for the
time the server asks for. It lives here rather than in a wrapper script because
the alternative was disabling the quota on the environment under test — which
measures a configuration nobody runs — or monkey-patching this module from
``tmp/`` (TD-0351), where the pacing could silently stop matching the runner.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from .kb_eval_auth import (
    LOCAL_DEV_PASSWORD, PASSWORD_ENV, is_local_dev_host, local_ingress_transport,
    resolve_password, tls_verify_for,
)
from .kb_golden_probes import GOLDEN_SINGLE_TURN, TENANT_USERS
from .kb_golden_switch import ChatbotPaused, assert_answering
from .kb_golden_quota import (  # noqa: F401 - MAX_QUOTA_RETRIES/QUOTA_STATUS re-exported
    DEFAULT_MIN_INTERVAL_S,
    MAX_QUOTA_RETRIES,
    QUOTA_STATUS,
    QUOTA_USER_RPM,
)
from .kb_golden_tiers import MODEL_TIERS, model_turns  # noqa: F401 - re-exported
# The SSE reader + ROPC client live in ``kb_golden_transport`` (TD-1201); re-exported
# because ``kb_load_test`` / ``kb_release_check_steps`` / tests import them from here.
from .kb_golden_transport import KbChatClient, collect_turn, parse_sse_lines  # noqa: F401
from .kb_golden_transport_bff import TRANSPORTS

DEFAULT_BASE = "https://agentos.test:8443/api"

#: Deprecated alias of ``kb_eval_auth.LOCAL_DEV_PASSWORD`` for ``kb_load_test``; not an
#: argparse default (R-11) — routing ``kb_load_test`` through ``resolve_password`` is TD-0518.
DEFAULT_PASSWORD = LOCAL_DEV_PASSWORD

#: Cost estimate per turn (spec §Context: Haiku ≈ $0.006/câu) — ``done`` reports no spend.
USD_PER_TURN = 0.006

# ── sampling / resume ────────────────────────────────────────────────────────


def load_conversations(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def stratified_sample(conversations: list[dict[str, Any]], limit: int | None,
                      seed: int) -> list[dict[str, Any]]:
    """Seeded shuffle inside each kind, then round-robin across kinds."""
    if limit is None or limit >= len(conversations):
        return conversations
    buckets: dict[str, list[dict[str, Any]]] = {}
    for conv in conversations:
        buckets.setdefault(conv.get("kind", "unknown"), []).append(conv)
    rng = random.Random(seed)
    for rows in buckets.values():
        rng.shuffle(rows)
    picked: list[dict[str, Any]] = []
    order = sorted(buckets)
    cursor = 0
    while len(picked) < limit and any(buckets[k] for k in order):
        kind = order[cursor % len(order)]
        if buckets[kind]:
            picked.append(buckets[kind].pop())
        cursor += 1
    return picked


def done_ids(results_path: Path) -> set[str]:
    """Conversation ids already present in ``results.jsonl`` (resume support)."""
    if not results_path.is_file():
        return set()
    found: set[str] = set()
    with results_path.open(encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            try:
                found.add(json.loads(line)["id"])
            except (json.JSONDecodeError, KeyError):
                continue  # a torn last line from a killed run — re-run that id
    return found


# ── execution ────────────────────────────────────────────────────────────────


def resolve_user(conv: dict[str, Any],
                 user_for: dict[str, str] | None = None) -> str:
    """Which account asks this conversation.

    ``--user-for`` wins over the id baked in by the builder, because the identity
    is a property of the ENVIRONMENT (which realm, which seeded accounts), not of
    the generated data: the same ``conversations.jsonl`` is replayed on kind and
    on CI, where the employee accounts differ.
    """
    tenant = conv.get("tenant") or ""
    return ((user_for or {}).get(tenant)
            or conv.get("user")
            or TENANT_USERS.get(tenant, ""))


async def run_conversation(client: KbChatClient, conv: dict[str, Any], *,
                           user_for: dict[str, str] | None = None) -> dict[str, Any]:
    username = resolve_user(conv, user_for)
    conversation_id: str | None = None
    turns: list[dict[str, Any]] = []
    for index, turn in enumerate(conv["turns"]):
        observed = await client.ask(username, turn["user"],
                                    conversation_id=conversation_id)
        done = observed.get("done") or {}
        conversation_id = done.get("conversation_id") or conversation_id
        turns.append({"index": index, "user": turn["user"], **observed})
        if observed.get("error"):
            break
    return {"id": conv["id"], "kind": conv["kind"], "tenant": conv["tenant"],
            "user": username, "conversation_id": conversation_id, "turns": turns}


async def execute(conversations: list[dict[str, Any]], *, base_url: str,
                  password: str, concurrency: int, max_cost_usd: float,
                  results_path: Path, timeout: float,
                  min_interval_s: float = 0.0, user_for: dict[str, str] | None = None,
                  preflight: bool = False, transport_kind: str = "ropc") -> dict[str, Any]:
    """Run every conversation, appending to ``results.jsonl`` as they finish.
    ``preflight`` (the CLI): refuse to start while a tenant's chatbot is paused (R-40).
    ``transport_kind`` picks the login + chat door (:data:`TRANSPORTS`, TD-1201)."""
    spent_turns = 0
    composer_turns = 0
    budget_turns = int(max_cost_usd / USD_PER_TURN) if max_cost_usd > 0 else 0
    stopped_early = False
    semaphore = asyncio.Semaphore(max(1, concurrency))
    lock = asyncio.Lock()
    completed = 0
    started = time.perf_counter()

    verify = tls_verify_for(base_url)
    limits = httpx.Limits(max_connections=max(4, concurrency * 2))
    # No hosts entry for the local ingress: dial loopback, keep Host + SNI (kb_eval_auth).
    transport = local_ingress_transport() if is_local_dev_host(base_url) else None
    async with httpx.AsyncClient(verify=verify, timeout=timeout, limits=limits,
                                 transport=transport) as http:
        client = TRANSPORTS[transport_kind](http, base_url, password,
                                            min_interval_s=min_interval_s)
        if preflight:
            probe_http, probe_base, probe_token = client.preflight()
            await assert_answering(probe_http, probe_base,
                                   {c["tenant"]: resolve_user(c, user_for)
                                    for c in conversations}, probe_token)
        with results_path.open("a", encoding="utf-8") as sink:

            async def worker(conv: dict[str, Any]) -> None:
                nonlocal spent_turns, stopped_early, completed, composer_turns
                async with semaphore:
                    async with lock:
                        if budget_turns and spent_turns >= budget_turns:
                            stopped_early = True
                            return
                        spent_turns += len(conv["turns"])
                    record = await run_conversation(client, conv, user_for=user_for)
                    async with lock:
                        sink.write(json.dumps(record, ensure_ascii=False) + "\n")
                        sink.flush()
                        completed += 1
                        composer_turns += model_turns(record)
                        if completed % 10 == 0:
                            rate = completed / max(1e-6, time.perf_counter() - started)
                            print(f"[run] {completed}/{len(conversations)} "
                                  f"({rate:.2f} conv/s)", file=sys.stderr)

            await asyncio.gather(*(worker(c) for c in conversations))

    return {"completed": completed, "turns_charged": spent_turns, "model_turns": composer_turns,
            "estimated_cost_usd": round(composer_turns * USD_PER_TURN, 4),
            "stopped_on_budget": stopped_early,
            "elapsed_s": round(time.perf_counter() - started, 1)}


def parse_user_for(raw: str) -> tuple[str, str]:
    """``TENANT=USERNAME`` for ``--user-for``; unknown tenant fails loud."""
    tenant, _, username = raw.partition("=")
    tenant, username = tenant.strip(), username.strip()
    if not tenant or not username:
        raise argparse.ArgumentTypeError(
            f"--user-for must be 'tenant=username', got {raw!r}")
    if tenant not in TENANT_USERS:
        raise argparse.ArgumentTypeError(
            f"unknown tenant {tenant!r}; expected one of {sorted(TENANT_USERS)}")
    return tenant, username


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the KB golden set via the API")
    parser.add_argument("--golden", default=str(GOLDEN_SINGLE_TURN))
    parser.add_argument("--out", required=True, help="run dir for results.jsonl")
    parser.add_argument("--base-url", default=DEFAULT_BASE)
    parser.add_argument("--password", default=None,
                        help=f"prefer {PASSWORD_ENV} — argv is readable via ps; "
                             f"'{LOCAL_DEV_PASSWORD}' is defaulted for a LOCAL "
                             "dev host only, a non-local host without a password "
                             "is refused (R-11)")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--sample-seed", type=int, default=1)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--max-cost-usd", type=float, default=5.0)
    parser.add_argument("--timeout", type=float, default=180.0)
    parser.add_argument("--min-interval-s", type=float,
                        default=DEFAULT_MIN_INTERVAL_S,
                        help="minimum seconds between two turns of the SAME user "
                             f"(default {DEFAULT_MIN_INTERVAL_S}, derived to stay "
                             f"under {QUOTA_USER_RPM} req/min/user); 0 disables "
                             "pacing")
    parser.add_argument("--user-for", action="append", default=[],
                        type=parse_user_for, metavar="TENANT=USERNAME",
                        help="ask this tenant's conversations as USERNAME instead "
                             "of the id in the golden file (repeatable) — use an "
                             "employee account that carries the departments claim")
    parser.add_argument("--transport", choices=sorted(TRANSPORTS), default="ropc",
                        help="ropc: POST /api/auth/login + Bearer (default); bff: "
                             "/bff/auth/oidc/start → Keycloak form → session cookie + "
                             "CSRF on /bff/api/kb/chat, for a realm without direct "
                             "grant (TD-1201). --base-url stays the …/api URL")
    parser.add_argument("--no-resume", action="store_true",
                        help="re-run conversations already in results.jsonl")
    args = parser.parse_args(argv)
    user_for = dict(args.user_for)

    # BEFORE any work (no run dir, no golden read): a non-local host with no
    # password is refused rather than tried with the seeded demo credential.
    try:
        password = resolve_password(args.base_url, args.password, os.environ)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    golden = Path(args.golden)
    if not golden.is_file():
        print(f"ERROR: golden set not found: {golden} (run kb_golden_build first)",
              file=sys.stderr)
        return 2
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    results_path = out_dir / "results.jsonl"

    conversations = load_conversations(golden)
    selected = stratified_sample(conversations, args.limit, args.sample_seed)
    already = set() if args.no_resume else done_ids(results_path)
    pending = [c for c in selected if c["id"] not in already]
    turns = sum(len(c["turns"]) for c in pending)

    print(f"[run] golden={len(conversations)} selected={len(selected)} "
          f"resumed={len(selected) - len(pending)} pending={len(pending)} "
          f"turns={turns}", file=sys.stderr)
    print(f"[run] estimated cost ≈ ${turns * USD_PER_TURN:.2f} "
          f"(at ${USD_PER_TURN}/turn); budget ${args.max_cost_usd:.2f}",
          file=sys.stderr)
    if args.min_interval_s > 0:
        print(f"[run] pacing {args.min_interval_s}s/user "
              f"(≈{60.0 / args.min_interval_s:.0f} req/min/user, quota "
              f"{QUOTA_USER_RPM})", file=sys.stderr)
    else:
        print("[run] pacing OFF — expect 429s if the server quota is enabled",
              file=sys.stderr)
    if user_for:
        print(f"[run] identity override: {user_for}", file=sys.stderr)
    else:
        print("[run] WARNING: no --user-for — this run asks as the golden file's "
              f"own accounts ({sorted(TENANT_USERS.values())}), and NONE of them "
              "carries the 'departments' claim (only finance.approver does), so "
              "multi-scope retrieval becomes ask-back that a real employee never "
              "sees. Pass --user-for TENANT=USERNAME for any run used as "
              "evidence (R-11 · TD-0519).", file=sys.stderr)
    if not pending:
        print("[run] nothing to do", file=sys.stderr)
        return 0
    if not tls_verify_for(args.base_url):
        print(f"[run] TLS verification OFF for local self-signed host "
              f"{urlparse(args.base_url).hostname}", file=sys.stderr)

    try:  # R-40: a paused tenant (kill switch) stops the run before its first turn
        summary = asyncio.run(execute(
            pending, base_url=args.base_url, password=password,
            concurrency=args.concurrency, max_cost_usd=args.max_cost_usd,
            results_path=results_path, timeout=args.timeout,
            min_interval_s=args.min_interval_s, user_for=user_for, preflight=True,
            transport_kind=args.transport))
    except ChatbotPaused as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    summary.update({"golden_file": str(golden), "base_url": args.base_url,
                    "limit": args.limit, "sample_seed": args.sample_seed,
                    "concurrency": args.concurrency, "transport": args.transport,
                    "min_interval_s": args.min_interval_s,
                    "user_for": user_for,
                    "usd_per_turn": USD_PER_TURN,
                    "cost_source": "estimate: model_turns × usd_per_turn (no cost field "
                                   "in done; upper bound — self-hosted is $0)"})
    (out_dir / "run.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
