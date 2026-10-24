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

**Protocol v3** (spec teach-compose-v2 T-24, D-27, ``--protocol v3``): the same session start
and sample uploads as v2, then the simulated student (:mod:`teach_compose_student`) teaches
the lesson through the D-29 doors only (``/teach/{id}/lesson…``, ``/uploads``, chat) until
the exam passes or its script is exhausted; ``--case-minutes`` (default 60) is the harness
safety stop per case (aborted = fail, reported apart), not a turn cap.

**Protocol v2** (spec teach-compose-v2 D-11, ``--protocol v2``): sample rows are uploaded
through the Portal upload path and scripted answers are sent through the chat route, then
the draft is proposed again — see :mod:`teach_compose_run_v2`. ``--repeat N`` makes N
independent runs (fresh sessions each) under ``<out>/run-1 … run-N``. ``--run-date``
pins the date the ``run_date``-tagged cases were authored against. v1 is unchanged.

R-16 (both protocols): ``timings.propose_call_s`` = the turn-1 propose call alone, and
``window`` = the case's wall-clock ``started_at`` / ``ended_at`` (UTC) — the join key of
the tokens-per-session report (``teach_compose_outcome``; run ``--concurrency 1`` so no
two windows overlap).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Awaitable, Callable
from urllib.parse import urlparse, urlunparse

import httpx

from .kb_golden_run import DEFAULT_PASSWORD, done_ids, tls_verify_for
from . import teach_compose_run_v2 as v2
from . import teach_compose_student as st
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


class HttpLesson:  # protocol v3 (T-24)
    """The lesson doors of D-29 over the runner's ``TeachClient`` (Portal calls only; the
    session document with the Process IR, ``GET /teach/{id}``, is never read)."""

    _PATHS = {"next": "next", "test": "skills/{e}/test", "lock": "skills/{e}/lock",
              "unlock": "skills/{e}/unlock", "wiring": "wiring", "wiring_propose": "wiring",
              "wiring_confirm": "wiring/confirm", "exam": "exam"}

    def __init__(self, client: Any, sid: str, parse: Callable[[Any], Any]):
        self.client, self.sid, self.parse = client, sid, parse

    def _unwrap(self, resp: Any) -> tuple[int, Any]:
        body = self.parse(resp)
        if isinstance(body, dict) and isinstance(body.get("data"), dict):
            body = body["data"]
        return resp.status_code, body

    async def view(self) -> tuple[int, Any]:
        return self._unwrap(await self.client.call("GET", f"/teach/{self.sid}/lesson"))

    async def act(self, act: st.Action) -> tuple[int, Any]:
        if act.kind in ("chat", "route"):  # sentences and route buttons go to the teach chat
            out = await self.client.sse(f"/teach/{self.sid}/chat", act.body)
            return (out["status"] if out.get("final_event") != "error" else 500), out
        path = self._PATHS[act.kind].format(e=act.element)
        return self._unwrap(await self.client.call(
            "POST", f"/teach/{self.sid}/lesson/{path}", json=act.body))

    async def upload_expected(self, expected: dict) -> tuple[int, str | None]:
        name, body = v2.sample_csv(expected)
        resp = await self.client.call("POST", "/uploads", files={"file": (name, body,
                                                                         "text/csv")})
        status, data = self._unwrap(resp)
        return status, (data or {}).get("upload_id") if isinstance(data, dict) else None


async def run_lesson(client: Any, sid: str, case: dict, rec: dict, parse: Callable,
                     safety_s: float = st.CASE_SAFETY_S) -> dict:
    student = st.Student(case)
    try:
        return await asyncio.wait_for(st.drive(HttpLesson(client, sid, parse), student, rec,
                                            safety_s=safety_s), timeout=safety_s + 60)
    except TimeoutError:
        rec.update(status="aborted", outcome="fail", fail_reason="aborted")
        rec.update(student.summary())
        return rec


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

    async def sse(self, path: str, body: dict) -> dict[str, Any]:
        """One SSE turn (``POST``) read to its terminal frame (``done`` / ``ask_user`` /
        ``error``) — the way the Portal reads ``/teach/{id}/chat``. A 401 (the token
        outlived a long run) logs in again once, like :meth:`call`."""
        last = await self._sse_once(path, body)
        if last["status"] == 401:
            async with self._lock:
                self._token = None
            last = await self._sse_once(path, body)
        return last

    async def _sse_once(self, path: str, body: dict) -> dict[str, Any]:
        event, last = "", {"status": 0, "final_event": None, "events": 0}
        async with self._http.stream("POST", f"{self._base}{path}", json=body,
                                     headers=await self.headers()) as resp:
            last["status"] = resp.status_code
            if resp.status_code >= 400:
                last["body"] = (await resp.aread()).decode("utf-8", "replace")[:400]
                return last
            async for line in resp.aiter_lines():
                if line.startswith("event:"):
                    event = line[6:].strip()
                elif line.startswith("data:") and event:
                    last["events"] += 1
                    if event in ("done", "ask_user", "error"):
                        last["final_event"] = event
                        last["data"] = line[5:].strip()[:400]
                        break
        return last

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


async def _wait_analyzed(client: TeachClient, sid: str, timeout: float,
                         poll: float) -> dict:
    deadline = time.perf_counter() + timeout
    session: dict = {}
    while time.perf_counter() < deadline:
        got = await client.call("GET", f"/teach/{sid}")
        session = (_json(got) or {}).get("data") or {}
        if session.get("analyze_status") in _TERMINAL_ANALYZE:
            break
        await asyncio.sleep(poll)
    return session


async def run_case(client: TeachClient, case: dict, *, analyze_timeout: float,
                   poll: float, protocol: str = "v1", max_rounds: int = 3,
                   run_date: date | None = None, case_minutes: float = 60.0,
                   lesson: Callable[..., Awaitable[Any]] | None = None) -> dict[str, Any]:
    """One case. ``lesson`` (protocol v3) drives the lesson after the canonical session start
    (default :func:`run_lesson`; the long-lesson runner passes its own, T-35)."""
    started = time.perf_counter()
    wall = datetime.now(UTC)  # R-16: the case's window joins its ai_invocations rows
    rec: dict[str, Any] = {"id": case["id"], "category": case.get("category"),
                           "status": "error", "error": None, "session_id": None,
                           "propose_status": None, "propose": None, "session": None,
                           "specs": {}, "timings": {}, "retries": []}
    staged = protocol in ("v2", "v3")  # sample rows uploaded through the Portal path
    if staged:
        rec = {**v2.new_record(case), "protocol": protocol}
    try:
        resp = await client.call_retrying(rec, "from-requirement", "POST",
                                          "/teach/from-requirement", _dependency_blip, data={
            # v2: the pasted header lines name each file as it is uploaded
            "description": render_description(v2.as_uploaded(case) if staged else case),
            "name": f"{NAME_PREFIX}{case['id']}-{int(time.time())}"})
        body = _json(resp)
        if resp.status_code >= 400:
            rec["status"] = "blocked" if _blocked(resp.status_code, body) else "error"
            rec["error"] = f"from-requirement HTTP {resp.status_code}: {str(body)[:400]}"
            return rec
        sid = (body.get("data") or {}).get("session_id")
        rec["session_id"] = sid
        if staged:
            samples, shift = v2.shift_samples(case, run_date, date.today())
            rec["run_date_pin"], rec["date_shift_days"] = (
                run_date.isoformat() if run_date else None), shift
            if not await v2.upload_samples(client, sid, samples, rec):
                return rec
        session = await _wait_analyzed(client, sid, analyze_timeout, poll)
        rec["timings"]["analyze_s"] = round(time.perf_counter() - started, 1)
        if session.get("analyze_status") != "analyzed":
            err = session.get("analysis_error")
            rec["status"] = "blocked" if _blocked(422, err) else "error"
            rec["error"] = f"analyze_status={session.get('analyze_status')} {str(err)[:400]}"
            rec["session"] = session
            return rec

        async def propose(session_id: str) -> httpx.Response:
            return await client.call_retrying(
                rec, "propose", "POST", f"/teach/{session_id}/propose",
                lambda r: _stale_analysis(r) or _dependency_blip(r))

        t_propose = time.perf_counter()
        resp = await propose(sid)
        rec["timings"]["propose_call_s"] = round(time.perf_counter() - t_propose, 2)
        rec.update(await v2.snapshot(client, sid, resp, _json))
        rec["timings"]["propose_s"] = round(time.perf_counter() - started, 1)
        if resp.status_code >= 400:
            # A refused propose can be the right answer (a clarifying question) — the
            # scorer decides; the run only labels it.
            rec["status"] = "blocked" if _blocked(resp.status_code, rec["propose"]) else "ok"
            rec["error"] = f"propose HTTP {resp.status_code}"
        else:
            rec["status"] = "ok"
        if protocol == "v3" and rec["propose_status"] < 500:
            # a refused plan (a question) is the lesson's first state — the student reads it
            await (lesson or run_lesson)(client, sid, case, rec, _json,
                                         safety_s=case_minutes * 60)
        elif protocol == "v2" and rec["status"] == "ok":
            async def analyzed(session_id: str) -> dict:
                return await _wait_analyzed(client, session_id, analyze_timeout, poll)

            await v2.answer_rounds(client, case, sid, rec, wait_analyzed=analyzed,
                                   propose=propose, parse=_json, max_rounds=max_rounds)
    except (httpx.HTTPError, RuntimeError) as exc:
        rec["status"] = "error"
        rec["error"] = f"{type(exc).__name__}: {exc}"
    rec["timings"]["total_s"] = round(time.perf_counter() - started, 1)
    rec["window"] = {"started_at": wall.isoformat(), "ended_at": datetime.now(UTC).isoformat()}
    return rec


async def execute(cases: list[dict], *, base: str, headers: dict[str, str], verify: bool,
                  user: str, password: str, concurrency: int, max_minutes: float,
                  analyze_timeout: float, results_path: Path,
                  cleanup: bool, case_kw: dict | None = None) -> dict[str, Any]:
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
                                         poll=3.0, **(case_kw or {}))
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


def _pinned_date(arg: str, golden: Path) -> date | None:
    """``--run-date``: ``none`` ⇒ no shift; empty ⇒ the fixture's ``_meta.date``."""
    if arg.lower() == "none":
        return None
    if not arg:
        data = json.loads(golden.read_text(encoding="utf-8"))
        arg = str(((data.get("_meta") or {}) if isinstance(data, dict) else {}).get("date") or "")
    return date.fromisoformat(arg) if arg else None


def run_once(args: argparse.Namespace, cases: list[dict], out_dir: Path,
             extra: dict[str, Any]) -> dict[str, Any] | None:
    out_dir.mkdir(parents=True, exist_ok=True)
    results_path = out_dir / "results.jsonl"
    already = set() if args.no_resume else done_ids(results_path)
    pending = [c for c in cases if c["id"] not in already][: args.limit]
    base, headers = dial(args.base_url, args.connect_to or None)
    verify = tls_verify_for(args.base_url)
    print(f"[run] {out_dir} golden={len(cases)} resumed={len(already)} pending={len(pending)} "
          f"protocol={args.protocol} base={args.base_url} dial={base} tls_verify={verify}",
          file=sys.stderr)
    if not pending:
        print("[run] nothing to do", file=sys.stderr)
        return None
    case_kw: dict[str, Any] = {}
    if args.protocol in ("v2", "v3"):
        case_kw = {"protocol": args.protocol, "max_rounds": args.max_rounds,
                   "run_date": extra.get("_run_date"), "case_minutes": args.case_minutes}
    summary = asyncio.run(execute(
        pending, base=base, headers=headers, verify=verify, user=args.user,
        password=args.password, concurrency=args.concurrency, max_minutes=args.max_minutes,
        analyze_timeout=args.analyze_timeout, results_path=results_path,
        cleanup=args.cleanup, case_kw=case_kw))
    summary.update({"golden_file": args.golden, "base_url": args.base_url, "user": args.user,
                    "cost_source": "self-hosted openai_compat tiers ($0, llm_cost)"})
    summary.update({k: v for k, v in extra.items() if not k.startswith("_")})
    (out_dir / "run.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2),
                                      encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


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
    parser.add_argument("--protocol", choices=("v1", "v2", "v3"), default="v1")
    parser.add_argument("--case-minutes", type=float, default=60.0,
                        help="v3: harness safety stop per case (aborted = fail), not a turn cap")
    parser.add_argument("--repeat", type=int, default=1,
                        help="independent runs (fresh sessions) under <out>/run-1..N")
    parser.add_argument("--max-rounds", type=int, default=3, help="v2 answer rounds")
    parser.add_argument("--run-date", default="",
                        help="v2: date run_date-tagged cases were authored against "
                             "(YYYY-MM-DD; '' = fixture _meta.date; 'none' = no shift)")
    parser.add_argument("--composer", default="unknown",
                        help="label of the composer under test (v1|v2) for the report matrix")
    args = parser.parse_args(argv)

    golden = Path(args.golden)
    cases = load_cases(golden)
    if args.only:
        cases = [c for c in cases if c["id"] in set(args.only)]
    pinned = _pinned_date(args.run_date, golden) if args.protocol in ("v2", "v3") else None
    extra: dict[str, Any] = {"protocol": args.protocol, "composer": args.composer,
                             "run_date_pin": pinned.isoformat() if pinned else None,
                             "_run_date": pinned}
    out = Path(args.out)
    if args.repeat <= 1:
        run_once(args, cases, out, extra)
        return 0
    for i in range(1, args.repeat + 1):
        run_once(args, cases, out / f"run-{i}", {**extra, "repeat_index": i,
                                                 "repeat_of": args.repeat})
    return 0


if __name__ == "__main__":
    sys.exit(main())
