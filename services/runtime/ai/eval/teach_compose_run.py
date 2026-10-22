"""Teach-compose golden runner — drives the REAL teach flow through the ingress (T-12, R-2).

    python -m services.runtime.ai.eval.teach_compose_run \
        --out data/teach-compose-golden/runs/<ts>/ [--limit N] [--concurrency 2]

Per golden case, exactly what a person does on the Portal "Dạy việc" screen, over HTTP:
``POST /teach/from-requirement`` (the description, with the sample files' column headers
written under it the way a person pastes them) → wait for ``analyze_status`` → ``POST
/teach/{id}/propose`` → ``GET /teach/{id}`` + ``GET /teach/{id}/skills/{skill}/spec`` per
card. The raw answers are stored; scoring (``teach_compose_score``) is a separate, free,
deterministic step.

Why the ingress, never an in-process client: rules §5.8 / §7.1 — a TestClient bypasses the
ingress rewrite, Keycloak and the real model tier (false pass).

* **Resume** — ``results.jsonl`` is append-only; ids already there are skipped.
* **Budget** — the model is self-hosted ($0, ``llm_cost``), so the guard is wall-clock:
  ``--max-minutes`` stops scheduling new cases; ``--limit`` caps the case count.
* **TLS** — verification off ONLY for the local self-signed hosts (``tls_verify_for``);
  ``agentos.test`` has no hosts entry, so the socket dials ``--connect-to`` (default
  ``127.0.0.1``) with ``Host: agentos.test`` (= ``curl --resolve``). A target outside the v3
  host family (hostname without ``agentos``) is refused.

Every session it creates is named ``golden-tc-…``; ``--cleanup`` deletes them afterwards.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse, urlunparse

import httpx

from .kb_golden_run import DEFAULT_PASSWORD, done_ids, tls_verify_for
from .teach_compose_score import DEFAULT_GOLDEN, load_cases

DEFAULT_BASE = "https://agentos.test:8443/api"
DEFAULT_USER = "finance.lead"
NAME_PREFIX = "golden-tc-"
_TERMINAL_ANALYZE = frozenset({"analyzed", "failed"})
_GUARD_MARKERS = ("guard", "blocked", "policy_violation", "content_policy")
#: Transient answers a person would simply retry (the Portal does): a dependency blip on
#: analyze (503) and the propose race "analysis changed while composing" (422 + this code).
#: Each retry is recorded on the result (``retries``) so it never hides in the score.
_RETRIES, _RETRY_WAIT_S = 3, 5.0
_STALE_ANALYSIS_CODE = "WORKFLOW_CONTRACT_INVALID"


def render_description(case: dict) -> str:
    """The description plus the sample files' headers, as a person would paste them."""
    lines = [case["description"].strip()]
    samples = case.get("samples") or []
    if samples:
        lines += ["", "File mẫu đính kèm (dòng tiêu đề):"]
        lines += [f"- {s['file']}: " + " | ".join(s["columns"]) for s in samples]
    return "\n".join(lines)


def dial(base_url: str, connect_to: str | None) -> tuple[str, dict[str, str]]:
    """(url to connect to, extra headers) — keeps ``Host`` when dialing another address."""
    parsed = urlparse(base_url)
    if "agentos" not in (parsed.hostname or ""):
        raise SystemExit(f"refusing a target outside the v3 host family: {base_url}")
    if not connect_to or connect_to == parsed.hostname:
        return base_url.rstrip("/"), {}
    netloc = connect_to + (f":{parsed.port}" if parsed.port else "")
    host = parsed.hostname + (f":{parsed.port}" if parsed.port else "")
    return urlunparse(parsed._replace(netloc=netloc)).rstrip("/"), {"Host": host}


def _blocked(status: int, body: Any) -> bool:
    text = json.dumps(body, ensure_ascii=False, default=str).lower()
    return status in (400, 403, 422, 451) and any(m in text for m in _GUARD_MARKERS)


def _json(resp: httpx.Response) -> Any:
    try:
        return resp.json()
    except ValueError:
        return resp.text[:2000]


class TeachClient:
    def __init__(self, http: httpx.AsyncClient, base: str, user: str, password: str):
        self._http, self._base, self._user, self._password = http, base, user, password
        self._token: str | None = None
        self._lock = asyncio.Lock()

    async def headers(self) -> dict[str, str]:
        async with self._lock:
            if not self._token:
                resp = await self._http.post(f"{self._base}/auth/login", json={
                    "username": self._user, "password": self._password})
                resp.raise_for_status()
                body = resp.json()
                self._token = body.get("access_token") or body.get("token")
                if not self._token:
                    raise RuntimeError(f"login for {self._user} returned no token")
        return {"Authorization": f"Bearer {self._token}", "accept-language": "vi"}

    async def call(self, method: str, path: str, **kw: Any) -> httpx.Response:
        resp = await self._http.request(method, f"{self._base}{path}",
                                        headers=await self.headers(), **kw)
        if resp.status_code == 401:  # the access token outlived a long run — log in again
            async with self._lock:
                self._token = None
            resp = await self._http.request(method, f"{self._base}{path}",
                                            headers=await self.headers(), **kw)
        return resp

    async def call_retrying(self, rec: dict, what: str, method: str, path: str,
                            retry_on: Any, **kw: Any) -> httpx.Response:
        """``call`` that retries a transient answer (``retry_on(resp)``), logging each."""
        resp = await self.call(method, path, **kw)
        for _ in range(_RETRIES):
            if not retry_on(resp):
                break
            rec["retries"].append({"step": what, "status": resp.status_code})
            await asyncio.sleep(_RETRY_WAIT_S)
            resp = await self.call(method, path, **kw)
        return resp


def _dependency_blip(resp: httpx.Response) -> bool:
    return resp.status_code in (502, 503, 504)


def _stale_analysis(resp: httpx.Response) -> bool:
    return resp.status_code == 422 and _STALE_ANALYSIS_CODE in resp.text


async def run_case(client: TeachClient, case: dict, *, analyze_timeout: float,
                   poll: float) -> dict[str, Any]:
    started = time.perf_counter()
    rec: dict[str, Any] = {"id": case["id"], "category": case.get("category"),
                           "status": "error", "error": None, "session_id": None,
                           "propose_status": None, "propose": None, "session": None,
                           "specs": {}, "timings": {}, "retries": []}
    try:
        resp = await client.call_retrying(rec, "from-requirement", "POST",
                                          "/teach/from-requirement", _dependency_blip, data={
            "description": render_description(case),
            "name": f"{NAME_PREFIX}{case['id']}-{int(time.time())}"})
        body = _json(resp)
        if resp.status_code >= 400:
            rec["status"] = "blocked" if _blocked(resp.status_code, body) else "error"
            rec["error"] = f"from-requirement HTTP {resp.status_code}: {str(body)[:400]}"
            return rec
        sid = (body.get("data") or {}).get("session_id")
        rec["session_id"] = sid
        deadline = time.perf_counter() + analyze_timeout
        session: dict = {}
        while time.perf_counter() < deadline:
            got = await client.call("GET", f"/teach/{sid}")
            session = (_json(got) or {}).get("data") or {}
            if session.get("analyze_status") in _TERMINAL_ANALYZE:
                break
            await asyncio.sleep(poll)
        rec["timings"]["analyze_s"] = round(time.perf_counter() - started, 1)
        if session.get("analyze_status") != "analyzed":
            err = session.get("analysis_error")
            rec["status"] = "blocked" if _blocked(422, err) else "error"
            rec["error"] = f"analyze_status={session.get('analyze_status')} {str(err)[:400]}"
            rec["session"] = session
            return rec
        resp = await client.call_retrying(rec, "propose", "POST", f"/teach/{sid}/propose",
                                          lambda r: _stale_analysis(r) or _dependency_blip(r))
        rec["propose_status"], rec["propose"] = resp.status_code, _json(resp)
        rec["timings"]["propose_s"] = round(time.perf_counter() - started, 1)
        got = await client.call("GET", f"/teach/{sid}")
        rec["session"] = (_json(got) or {}).get("data") or {}
        cards = ((rec["session"].get("team_proposal") or {}).get("skills")) or []
        for card in cards:
            if isinstance(card, dict) and card.get("id"):
                spec = await client.call("GET", f"/teach/{sid}/skills/{card['id']}/spec")
                if spec.status_code == 200:
                    rec["specs"][card["id"]] = (_json(spec) or {}).get("data")
        if resp.status_code >= 400:
            # A refused propose can be the right answer (a clarifying question) — the
            # scorer decides; the run only labels it.
            rec["status"] = "blocked" if _blocked(resp.status_code, rec["propose"]) else "ok"
            rec["error"] = f"propose HTTP {resp.status_code}"
        else:
            rec["status"] = "ok"
    except (httpx.HTTPError, RuntimeError) as exc:
        rec["error"] = f"{type(exc).__name__}: {exc}"
    rec["timings"]["total_s"] = round(time.perf_counter() - started, 1)
    return rec


async def execute(cases: list[dict], *, base: str, headers: dict[str, str], verify: bool,
                  user: str, password: str, concurrency: int, max_minutes: float,
                  analyze_timeout: float, results_path: Path,
                  cleanup: bool) -> dict[str, Any]:
    started = time.perf_counter()
    stop_at = started + max_minutes * 60 if max_minutes > 0 else float("inf")
    semaphore, lock = asyncio.Semaphore(max(1, concurrency)), asyncio.Lock()
    done = skipped = 0
    created: list[str] = []
    async with httpx.AsyncClient(verify=verify, timeout=300.0, headers=headers) as http:
        client = TeachClient(http, base, user, password)
        with results_path.open("a", encoding="utf-8") as sink:

            async def worker(case: dict) -> None:
                nonlocal done, skipped
                async with semaphore:
                    if time.perf_counter() >= stop_at:
                        skipped += 1
                        return
                    rec = await run_case(client, case, analyze_timeout=analyze_timeout,
                                         poll=3.0)
                    async with lock:
                        sink.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
                        sink.flush()
                        done += 1
                        if rec.get("session_id"):
                            created.append(rec["session_id"])
                        print(f"[run] {done}/{len(cases)} {case['id']} {rec['status']} "
                              f"{rec['timings'].get('total_s')}s", file=sys.stderr)

            await asyncio.gather(*(worker(c) for c in cases))
        if cleanup:
            for sid in created:
                await client.call("DELETE", f"/teach/{sid}")
    return {"completed": done, "skipped_on_budget": skipped, "sessions": len(created),
            "cleaned_up": cleanup, "elapsed_s": round(time.perf_counter() - started, 1)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the teach-compose golden via the API")
    parser.add_argument("--golden", default=DEFAULT_GOLDEN)
    parser.add_argument("--out", required=True, help="run dir for results.jsonl")
    parser.add_argument("--base-url", default=DEFAULT_BASE)
    parser.add_argument("--connect-to", default="127.0.0.1",
                        help="address to dial for the base host ('' = resolve normally)")
    parser.add_argument("--user", default=DEFAULT_USER)
    parser.add_argument("--password", default=DEFAULT_PASSWORD)
    parser.add_argument("--only", action="append", default=[], help="case id (repeatable)")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--max-minutes", type=float, default=90.0)
    parser.add_argument("--analyze-timeout", type=float, default=300.0)
    parser.add_argument("--cleanup", action="store_true", help="delete the sessions created")
    parser.add_argument("--no-resume", action="store_true")
    args = parser.parse_args(argv)

    cases = load_cases(Path(args.golden))
    if args.only:
        cases = [c for c in cases if c["id"] in set(args.only)]
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    results_path = out_dir / "results.jsonl"
    already = set() if args.no_resume else done_ids(results_path)
    pending = [c for c in cases if c["id"] not in already][: args.limit]
    base, headers = dial(args.base_url, args.connect_to or None)
    verify = tls_verify_for(args.base_url)
    print(f"[run] golden={len(cases)} resumed={len(already)} pending={len(pending)} "
          f"base={args.base_url} dial={base} tls_verify={verify}", file=sys.stderr)
    if not pending:
        print("[run] nothing to do", file=sys.stderr)
        return 0
    summary = asyncio.run(execute(
        pending, base=base, headers=headers, verify=verify, user=args.user,
        password=args.password, concurrency=args.concurrency, max_minutes=args.max_minutes,
        analyze_timeout=args.analyze_timeout, results_path=results_path,
        cleanup=args.cleanup))
    summary.update({"golden_file": args.golden, "base_url": args.base_url, "user": args.user,
                    "cost_source": "self-hosted openai_compat tiers ($0, llm_cost)"})
    (out_dir / "run.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2),
                                      encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
