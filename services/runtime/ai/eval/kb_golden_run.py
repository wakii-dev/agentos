"""Golden-set runner — drives the REAL KB chatbot through the ingress (T-26).

    python -m services.runtime.ai.eval.kb_golden_run \
        --limit 60 --sample-seed 7 --concurrency 4 --max-cost-usd 1 \
        --out data/knowledge-base/golden/runs/<ts>/

Why the ingress and not an in-process ``TestClient``: a ``uvicorn``/pytest run
bypasses ingress path rewriting, the SSE bus, Keycloak auth and the real
retrieval stack, which is exactly how a route mismatch once passed a green test
suite (``.kiro/steering/rules.md`` §5.8). Everything here therefore speaks
HTTP to ``https://agentops.test/api``, logs in with the seeded demo user of the
conversation's tenant, and reads the production SSE vocabulary
(``delta`` / ``rewrite`` / ``tool_call`` / ``done`` / ``error``).

Three properties the runner has to have because a full set is thousands of LLM
turns:

* **Resume** — ``results.jsonl`` is append-only and read back on start, so an
  interrupted run continues instead of re-paying for finished conversations.
* **Budget guard** — turns are counted against ``--max-cost-usd`` at
  :data:`USD_PER_TURN` (the spec's Haiku estimate; ``done.data`` carries no cost
  field today, so the estimate is the honest number and is labelled as such). The
  reported ``estimated_cost_usd`` charges only turns that reached a model tier
  (:data:`MODEL_TIERS`, TD-0305); the guard still reserves every turn up front.
  The estimate is printed BEFORE the first request.
* **Stratified sampling** — ``--limit`` round-robins across kinds after a seeded
  shuffle, so a 60-conversation smoke still covers every kind instead of 60
  ``direct`` rows.

Turns inside one conversation run sequentially (the follow-ups depend on the
server-side conversation state); conversations run concurrently up to
``--concurrency``.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import random
import sys
import time
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from ..kb_answer_frames import TIER_COMPOSER
from .kb_golden_probes import TENANT_USERS

DEFAULT_BASE = "https://agentops.test/api"
DEFAULT_PASSWORD = "demo"  # noqa: S105 — the seeded local demo realm password

#: Cost estimate per generated turn (spec §Context: Haiku ≈ $0.006/câu). Used by
#: the budget guard because the ``done`` frame does not report spend.
USD_PER_TURN = 0.006

#: ``done.tier`` values that reached the answer composer (a paid model call on a paid
#: tier). FAQ / smalltalk / refusal / cache / clarify tiers make no composer call, so
#: TD-0305 stops charging them. Self-hosted ``openai_compat`` is $0 (``llm_cost``) —
#: the figure is then an upper bound, which ``cost_source`` states.
MODEL_TIERS = frozenset({TIER_COMPOSER})


def model_turns(record: dict[str, Any]) -> int:
    """How many of a conversation record's turns reached a model tier (TD-0305)."""
    return sum(1 for t in record.get("turns") or []
               if ((t.get("done") or {}).get("tier")) in MODEL_TIERS)

#: Hosts whose certificate is the local self-signed kind ingress cert. TLS
#: verification is disabled ONLY for these; any other host keeps verification on,
#: so pointing the runner at a shared environment can never silently downgrade.
#: ``agentos.test`` is the v3 kind ingress (https://agentos.test:8443 — the host is
#: matched without its port, so both the v2 :443 and the v3 :8443 ingress resolve
#: here). It was missing until T-39, which made every v3 run die with
#: CERTIFICATE_VERIFY_FAILED and forced an in-process shim in the perf driver
#: (removed with this fix — docs/_handoff/v3-chang1-w1-perf-done.md IR-3).
_SELF_SIGNED_HOSTS = frozenset({"agentops.test", "agentos.test", "localhost", "127.0.0.1"})

_TERMINAL_EVENTS = frozenset({"done", "error"})


def tls_verify_for(base_url: str) -> bool:
    """``False`` only for the local self-signed ingress (see above)."""
    host = (urlparse(base_url).hostname or "").lower()
    return host not in _SELF_SIGNED_HOSTS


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
    """Fold one turn's frames into the observed record.

    ``delta`` text is concatenated as a fallback reply: a stream that dies before
    ``done`` still shows what the user saw, which is what makes such a turn
    diagnosable instead of just "missing".
    """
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
    """Thin async client for ``/auth/login`` + ``/kb/chat`` (SSE)."""

    def __init__(self, client: httpx.AsyncClient, base_url: str, password: str):
        self._client = client
        self._base = base_url.rstrip("/")
        self._password = password
        self._tokens: dict[str, str] = {}
        self._lock = asyncio.Lock()

    async def token(self, username: str) -> str:
        async with self._lock:
            cached = self._tokens.get(username)
            if cached:
                return cached
            response = await self._client.post(
                f"{self._base}/auth/login",
                json={"username": username, "password": self._password})
            response.raise_for_status()
            body = response.json()
            token = body.get("access_token") or body.get("token")
            if not token:
                raise RuntimeError(f"login for {username} returned no token")
            self._tokens[username] = token
            return token

    async def ask(self, username: str, message: str, *,
                  conversation_id: str | None) -> dict[str, Any]:
        """One turn. Returns the observed record plus wall-clock latency."""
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
                return {"done": None, "error": {"error": "HTTP_ERROR",
                                                "status": response.status_code,
                                                "detail": response.text[:300]},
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


async def run_conversation(client: KbChatClient, conv: dict[str, Any]) -> dict[str, Any]:
    username = conv.get("user") or TENANT_USERS.get(conv["tenant"], "")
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
                  results_path: Path, timeout: float) -> dict[str, Any]:
    """Run every conversation, appending to ``results.jsonl`` as they finish."""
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
    async with httpx.AsyncClient(verify=verify, timeout=timeout,
                                 limits=limits) as http:
        client = KbChatClient(http, base_url, password)
        with results_path.open("a", encoding="utf-8") as sink:

            async def worker(conv: dict[str, Any]) -> None:
                nonlocal spent_turns, stopped_early, completed, composer_turns
                async with semaphore:
                    async with lock:
                        if budget_turns and spent_turns >= budget_turns:
                            stopped_early = True
                            return
                        spent_turns += len(conv["turns"])
                    record = await run_conversation(client, conv)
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

    return {"completed": completed, "turns_charged": spent_turns,
            "model_turns": composer_turns,
            "estimated_cost_usd": round(composer_turns * USD_PER_TURN, 4),
            "stopped_on_budget": stopped_early,
            "elapsed_s": round(time.perf_counter() - started, 1)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the KB golden set via the API")
    parser.add_argument("--golden", default="data/knowledge-base/golden/conversations.jsonl")
    parser.add_argument("--out", required=True, help="run dir for results.jsonl")
    parser.add_argument("--base-url", default=DEFAULT_BASE)
    parser.add_argument("--password", default=DEFAULT_PASSWORD)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--sample-seed", type=int, default=1)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--max-cost-usd", type=float, default=5.0)
    parser.add_argument("--timeout", type=float, default=180.0)
    parser.add_argument("--no-resume", action="store_true",
                        help="re-run conversations already in results.jsonl")
    args = parser.parse_args(argv)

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
    if not pending:
        print("[run] nothing to do", file=sys.stderr)
        return 0
    if not tls_verify_for(args.base_url):
        print(f"[run] TLS verification OFF for local self-signed host "
              f"{urlparse(args.base_url).hostname}", file=sys.stderr)

    summary = asyncio.run(execute(
        pending, base_url=args.base_url, password=args.password,
        concurrency=args.concurrency, max_cost_usd=args.max_cost_usd,
        results_path=results_path, timeout=args.timeout))
    summary.update({"golden_file": str(golden), "base_url": args.base_url,
                    "limit": args.limit, "sample_seed": args.sample_seed,
                    "concurrency": args.concurrency,
                    "usd_per_turn": USD_PER_TURN,
                    "cost_source": ("estimate: model_turns (done.tier in MODEL_TIERS) × "
                                    "usd_per_turn; done.data carries no cost field; "
                                    "self-hosted openai_compat is $0 so this is an "
                                    "upper bound there")})
    (out_dir / "run.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
