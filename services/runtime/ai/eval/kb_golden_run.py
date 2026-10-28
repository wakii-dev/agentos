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
(``delta`` / ``rewrite`` / ``tool_call`` / ``done`` / ``error``).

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
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from .kb_eval_auth import (
    LOCAL_DEV_PASSWORD, PASSWORD_ENV, is_local_dev_host, local_ingress_transport,
    login_with_retry, resolve_password, tls_verify_for,
)
from .kb_golden_probes import GOLDEN_SINGLE_TURN, TENANT_USERS
from .kb_golden_switch import ChatbotPaused, assert_answering
from .kb_golden_quota import (
    DEFAULT_MIN_INTERVAL_S,
    MAX_QUOTA_RETRIES,
    QUOTA_RETRY_FALLBACK_S,
    QUOTA_STATUS,
    QUOTA_USER_RPM,
    UserPacer,
    retry_after_s,
)
from .kb_golden_tiers import MODEL_TIERS, model_turns  # noqa: F401 - re-exported

DEFAULT_BASE = "https://agentos.test:8443/api"

#: Deprecated alias of ``kb_eval_auth.LOCAL_DEV_PASSWORD`` for ``kb_load_test``; not an
#: argparse default (R-11) — routing ``kb_load_test`` through ``resolve_password`` is TD-0518.
DEFAULT_PASSWORD = LOCAL_DEV_PASSWORD

#: Cost estimate per turn (spec §Context: Haiku ≈ $0.006/câu) — ``done`` reports no spend.
USD_PER_TURN = 0.006

_TERMINAL_EVENTS = frozenset({"done", "error"})


# ── SSE ──────────────────────────────────────────────────────────────────────


def parse_sse_lines(lines: Iterable[str]) -> Iterator[tuple[str, dict[str, Any]]]:
    """Yield ``(event, data)`` from raw SSE lines.

    A pure generator over lines so it is unit-testable without a server. Follows
    the wire format the API emits (``event:`` then ``data:``, frames separated by
    a blank line): the event name is remembered until its ``data:`` arrives, a
    frame without a name defaults to ``message``, and undecodable JSON surfaces
    as a synthetic ``error`` rather than being swallowed.
    """
    event = ""
    for raw in lines:
        line = raw.rstrip("\r\n")
        if not line:
            event = ""
            continue
        if line.startswith(":"):
            continue
        field, _, value = line.partition(":")
        value = value[1:] if value.startswith(" ") else value
        if field == "event":
            event = value.strip()
        elif field == "data":
            try:
                payload = json.loads(value) if value else {}
            except json.JSONDecodeError as exc:
                yield "error", {"error": "SSE_DECODE_FAILED", "detail": str(exc),
                                "raw": value[:200]}
                event = ""
                continue
            yield (event or "message"), payload
            event = ""


def collect_turn(frames: Iterable[tuple[str, dict[str, Any]]]) -> dict[str, Any]:
    """Fold one turn's frames into the observed record. ``delta`` text is concatenated
    as a fallback reply: a stream that dies before ``done`` still shows what the user
    saw, which makes such a turn diagnosable instead of just "missing"."""
    deltas: list[str] = []
    observed: dict[str, Any] = {"rewrite": None, "tool_calls": [], "done": None,
                                "error": None}
    for event, data in frames:
        if event == "delta":
            deltas.append(str(data.get("text") or ""))
        elif event == "rewrite":
            observed["rewrite"] = data.get("standalone_question")
        elif event == "tool_call":
            observed["tool_calls"].append(data.get("name"))
        elif event == "done":
            observed["done"] = data
        elif event == "error":
            observed["error"] = data
    observed["stream_text"] = "".join(deltas)
    return observed


# ── client ───────────────────────────────────────────────────────────────────


class KbChatClient:
    """Thin async client for ``/auth/login`` + ``/kb/chat`` (SSE). ``min_interval_s``
    paces requests per user under the server quota (default 0 = unpaced, as the load
    test / release check expect; the golden CLI passes :data:`DEFAULT_MIN_INTERVAL_S`)."""

    def __init__(self, client: httpx.AsyncClient, base_url: str, password: str,
                 *, min_interval_s: float = 0.0):
        self._client = client
        self._base = base_url.rstrip("/")
        self._password = password
        self._tokens: dict[str, str] = {}
        self._lock = asyncio.Lock()
        self._pacer = UserPacer(min_interval_s)

    async def token(self, username: str) -> str:
        async with self._lock:
            cached = self._tokens.get(username)
            if cached:
                return cached
            response = await login_with_retry(
                self._client.post, f"{self._base}/auth/login",
                {"username": username, "password": self._password})
            response.raise_for_status()
            body = response.json()
            token = body.get("access_token") or body.get("token")
            if not token:
                raise RuntimeError(f"login for {username} returned no token")
            self._tokens[username] = token
            return token

    async def ask(self, username: str, message: str, *,
                  conversation_id: str | None) -> dict[str, Any]:
        """One turn: paced under the per-user quota, retried on a 429.

        Up to :data:`MAX_QUOTA_RETRIES` extra attempts, each waiting what the server
        asked for (:func:`retry_after_s`); the LAST attempt's record is returned, so a
        turn still throttled keeps its 429 ("quota", not "quality"). A 401 drops the
        cached token and logs in again once: a run outlives one access token."""
        observed: dict[str, Any] = {}
        for attempt in range(MAX_QUOTA_RETRIES + 1):
            await self._pacer.wait(username)
            observed = await self._ask_once(username, message,
                                            conversation_id=conversation_id)
            error = observed.get("error") or {}
            if error.get("status") == 401 and attempt == 0:
                self._tokens.pop(username, None)
                continue
            if error.get("status") != QUOTA_STATUS or attempt == MAX_QUOTA_RETRIES:
                return observed
            wait_s = float(error.get("retry_after") or QUOTA_RETRY_FALLBACK_S)
            print(f"[run] {QUOTA_STATUS} for {username}: waiting {wait_s:.1f}s "
                  f"(retry {attempt + 1}/{MAX_QUOTA_RETRIES})", file=sys.stderr)
            await asyncio.sleep(wait_s)
        return observed

    async def _ask_once(self, username: str, message: str, *,
                        conversation_id: str | None) -> dict[str, Any]:
        """One HTTP exchange. Returns the observed record plus wall-clock latency."""
        headers = {"Authorization": f"Bearer {await self.token(username)}",
                   "Accept": "text/event-stream"}
        body: dict[str, Any] = {"message": message}
        if conversation_id:
            body["conversation_id"] = conversation_id
        started = time.perf_counter()
        frames: list[tuple[str, dict[str, Any]]] = []
        async with self._client.stream("POST", f"{self._base}/kb/chat",
                                       headers=headers, json=body) as response:
            if response.status_code >= 300:
                await response.aread()
                error = {"error": "HTTP_ERROR", "status": response.status_code,
                         "detail": response.text[:300]}
                if response.status_code == QUOTA_STATUS:
                    error["retry_after"] = retry_after_s(response)
                return {"done": None, "error": error,
                        "rewrite": None, "tool_calls": [], "stream_text": "",
                        "latency_s": round(time.perf_counter() - started, 3)}
            buffer: list[str] = []
            async for line in response.aiter_lines():
                buffer.append(line)
                if line == "":
                    frames.extend(parse_sse_lines(buffer))
                    buffer.clear()
                    if frames and frames[-1][0] in _TERMINAL_EVENTS:
                        break
            if buffer:
                frames.extend(parse_sse_lines([*buffer, ""]))
        observed = collect_turn(frames)
        observed["latency_s"] = round(time.perf_counter() - started, 3)
        return observed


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
                  preflight: bool = False) -> dict[str, Any]:
    """Run every conversation, appending to ``results.jsonl`` as they finish.
    ``preflight`` (the CLI): refuse to start while a tenant's chatbot is paused (R-40)."""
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
        client = KbChatClient(http, base_url, password,
                              min_interval_s=min_interval_s)
        if preflight:
            await assert_answering(http, base_url, {c["tenant"]: resolve_user(c, user_for)
                                                    for c in conversations}, client.token)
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
            min_interval_s=args.min_interval_s, user_for=user_for, preflight=True))
    except ChatbotPaused as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    summary.update({"golden_file": str(golden), "base_url": args.base_url,
                    "limit": args.limit, "sample_seed": args.sample_seed,
                    "concurrency": args.concurrency,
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
