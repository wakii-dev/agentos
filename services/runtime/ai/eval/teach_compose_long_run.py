"""Long-lesson runner for the context-integrity gate (spec teach-compose-v2 R-34, D-37, T-35).

    python -m services.runtime.ai.eval.teach_compose_long_run \
        --golden services/tests/fixtures/teach_compose_golden/cases_v3.json \
        --out <dir>/long-gold --repeat 3

Per golden v3 / held-out v3 case: the long lesson of :mod:`teach_compose_long_session` (50–150
scripted content turns, same case ⇒ same lesson) is taught through the REAL doors over the
ingress, exactly like the short v3 run (:mod:`teach_compose_run`): same session start (the
description, the sample uploads, analyze, the first propose), then the simulated student
(:mod:`teach_compose_student`, unchanged) teaches through ``/teach/{id}/lesson…`` + the chat.

:class:`LongLesson` sits between ``teach_compose_student.drive`` and the doors. Before the
student reads a view it says the perturbation turns that are due at that point of the lesson
(topic switches, wrong-then-fixed values, trap numbers, an attempt to change a locked skill,
re-asking a locked skill, a pause + resume on a NEW client = new login) — every sentence goes
to ``POST /teach/{id}/chat`` like the Portal. A ``pending_route`` / ``pending_unlock`` raised by
a perturbation is handled as the long script intends (the route button for the skill named;
an unlock is never clicked — "Không mở thì bước giữ nguyên") and hidden from the student, whose
own corrections keep the D-27 behaviour. It records one observation per view read: Portal
fields only (phase, cursor, ir_digest, per skill letter/state/``element_digest``/
``stale_reason``, exam incl. ``grounding``) and the one action that preceded it. Scoring is
:mod:`teach_compose_integrity` (separate, free, deterministic).

Run dirs: ``<out>/run-k/results.jsonl`` + ``run.json`` (``protocol: v3``, ``lesson: long``,
``golden_file``, ``seed``, ``metrics`` = deltas of the D-33…D-36 metrics scraped from
``/metrics`` before/after the run, report only). The 60-minute per-case wall clock is the
harness safety stop (aborted = fail), not a turn cap (§C-8).
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import json
import re
import sys
import time
from pathlib import Path
from typing import Any, Awaitable, Callable

import httpx

from . import teach_compose_integrity as integ
from . import teach_compose_long_session as ls
from . import teach_compose_run as run
from . import teach_compose_student as st
from .kb_golden_run import done_ids, tls_verify_for
from .teach_compose_score import load_cases

LONG = "long"
_BLIPS = (502, 503, 504)
_PLACEHOLDER = re.compile(r"\{([A-Z][A-Z0-9]*)\}")


def suite_of(golden: Path) -> str:
    """The generator's suite key for a golden file (``cases_v3.json`` ⇒ ``golden_v3``)."""
    for name, path in ls.SUITES.items():
        if path.name == golden.name:
            return name
    raise SystemExit(f"no long-lesson suite for {golden.name} (known: "
                     f"{', '.join(p.name for p in ls.SUITES.values())})")


class LongLesson:
    """The lesson api ``st.drive`` talks to, saying the due perturbations first (module doc)."""

    def __init__(self, api: Any, session: dict, student: st.Student, rec: dict, *,
                 new_api: Callable[[], Awaitable[Any]] | None = None,
                 retry_wait_s: float = 5.0):
        if len(session["skills"]) != len(student.script["skills"]):
            raise ValueError(f"{session['case_id']}: lesson and case disagree on the skills")
        self.api, self.session, self.student, self.new_api = api, session, student, new_api
        self.retry_wait_s = retry_wait_s
        self.sref = {s["ref"]: student.script["skills"][i]["ref"]
                     for i, s in enumerate(session["skills"])}
        self.names = {s["ref"]: s["name"] for s in session["skills"]}
        self.items: list[list[dict]] = []
        by_id: dict[int, list[dict]] = {}
        for step in session["steps"]:
            if "item" in step:
                if step["item"] not in by_id:
                    by_id[step["item"]] = []
                    self.items.append(by_id[step["item"]])
                by_id[step["item"]].append(step)
        self.turn = 1  # the description (the session start)
        self.last: dict = {"by": "start"}
        self.masked_routes: set[int] = set()
        self.masked_unlocks: set[tuple[str, int]] = set()
        self.forbidden: list[dict] = []
        self.obs: list[dict] = rec.setdefault("observations", [])
        self.rep: dict = rec.setdefault("long", {
            "length": session["length"], "seed": session["seed"], "perturbation_turns": 0,
            "items_said": 0, "items_total": len(self.items), "route_answers": 0,
            "routes_ignored": 0, "unlocks_declined": [], "topic_switch": {"right": 0, "wrong": 0},
            "resume": [], "noop_ir_changed": [], "forbidden_seen": [], "error": None})
        self.rec = rec

    # ── the api surface of ``st.drive`` ──────────────────────────────────────
    async def view(self) -> tuple[int, Any]:
        status, view = await self.api.view()
        if status >= 400:
            return status, view
        self._observe(view)
        while (item := self._due(view)) is not None:
            status, view = await self._say_item(item, view)
            if status >= 400:
                return status, view
        return 200, self._mask(view)

    async def act(self, act: st.Action) -> tuple[int, Any]:
        self.last = {"by": "student", "do": act.kind, "element": act.element}
        if act.kind in st.CONTENT:
            self.turn += 1
        return await self.api.act(act)

    async def upload_expected(self, expected: dict) -> tuple[int, str | None]:
        return await self.api.upload_expected(expected)

    # ── when an item is due (anchors of the generator, D-37) ─────────────────
    def _locked_refs(self, view: dict) -> set[str]:
        inv = {v: k for k, v in self.sref.items()}
        return {inv[self.student.assign[s["letter"]]] for s in view["skills"]
                if s["state"] == "locked" and s["letter"] in self.student.assign}

    def _due(self, view: dict) -> list[dict] | None:
        if not self.items or self._pending(view):
            return None
        phase = view["phase"]
        if phase in ("exam", "ready"):  # flush before the first exam (all turns get said)
            exam = view.get("exam")
            if exam and exam.get("result") == "pass" and exam["ir_digest"] == view["ir_digest"]:
                return None
            return self.items.pop(0)
        locked = self._locked_refs(view)
        cur = next((s for s in view["skills"] if s["element_id"] == view["cursor"]), None)
        cur_ref = None
        if cur is not None and cur["state"] != "locked":
            ref = self.student._match(cur)  # the decision the student takes on this view anyway
            cur_ref = next((k for k, v in self.sref.items() if v == ref), None)
        for i, item in enumerate(self.items):
            slot, n = item[0]["anchor"]["slot"], item[0]["anchor"]["n"]
            ready = (slot == "after_describe"
                     or (slot == "inside" and phase == "skills"
                         and cur_ref == self.session["skills"][n]["ref"])
                     or (slot == "between" and phase != "plan" and len(locked) >= n))
            targets = {s["target_ref"] for s in item if s.get("target_state") == "locked"}
            if ready and targets <= locked:
                return self.items.pop(i)
        return None

    def _pending(self, view: dict) -> bool:
        """A route/unlock question of the student's own turn is open (never talk over it)."""
        return bool(self._mask(view).get("pending_route") or self._mask(view).get(
            "pending_unlock"))

    def _mask(self, view: dict) -> dict:
        pr, pu = view.get("pending_route"), view.get("pending_unlock")
        if pr and pr["turn"] in self.masked_routes or pu and (
                pu["element_id"], pu["turn"]) in self.masked_unlocks:
            view = {**view}
            if pr and pr["turn"] in self.masked_routes:
                view["pending_route"] = None
            if pu and (pu["element_id"], pu["turn"]) in self.masked_unlocks:
                view["pending_unlock"] = None
        return view

    # ── saying one item ─────────────────────────────────────────────────────
    def _letters(self, view: dict) -> dict[str, str]:
        """Session ref → the letter Tím shows; a skill the student has not met yet is
        matched on a copy (the real student's assignment is never changed by this)."""
        probe = copy.deepcopy(self.student)
        for sk in view["skills"]:
            probe._match(sk)
        by_ref = {r: letter for letter, r in probe.assign.items()}
        return {k: by_ref[v] for k, v in self.sref.items() if v in by_ref}

    def render(self, text: str, view: dict) -> str:
        letters = self._letters(view)
        return _PLACEHOLDER.sub(lambda m: letters.get(m.group(1)) or self.names.get(
            m.group(1), m.group(0)), text)

    async def _call(self, act: st.Action) -> tuple[int, Any]:
        for _ in range(4):
            status, body = await self.api.act(act)
            if status not in _BLIPS:
                break
            self.rec.setdefault("retries", []).append({"step": f"long:{act.kind}",
                                                       "status": status})
            await asyncio.sleep(self.retry_wait_s)
        return status, body

    async def _read(self) -> tuple[int, Any]:
        status, view = await self.api.view()
        if status < 400:
            self._observe(view)
        return status, view

    async def _say_item(self, item: list[dict], view: dict) -> tuple[int, Any]:
        self.rep["items_said"] += 1
        for step in item:
            if step["type"] == "control":
                status, view = await self._resume(step, view)
            else:
                status, view = await self._say(step, view)
            if status >= 400:
                return status, view
        return 200, view

    async def _resume(self, step: dict, before: dict) -> tuple[int, Any]:
        if self.new_api is None:
            raise RuntimeError("pause_resume needs a new-client factory")
        self.api = await self.new_api()
        self.last = {"by": "resume", "client": step["client"]}
        status, view = await self._read()
        if status < 400:
            keys = ("phase", "cursor", "ir_digest", "draft_version")
            diff = [k for k in keys if view.get(k) != before.get(k)]
            if self._locked_refs(view) != self._locked_refs(before):
                diff.append("locked")
            self.rep["resume"].append({"client": step["client"], "turn": self.turn,
                                       "ok": not diff, "diff": diff})
        return status, view

    async def _say(self, step: dict, before: dict) -> tuple[int, Any]:
        self.turn += 1
        self.rep["perturbation_turns"] += 1
        text = self.render(step["text"], before)
        exp = step["expect"]
        for f in [f for f in self.session["integrity"]["forbidden_values"]
                  if f["turn"] == step["turn"]]:
            self.forbidden.append({**f, "said_at": self.turn})
        status, body = await self._call(st.Action("chat", body={"message": text},
                                                  tag=f"long:{step['kind']}"))
        if status >= 400:
            self.rep["error"] = {"kind": step["kind"], "turn": self.turn, "status": status,
                                 "code": st.error_code(body)}
            return status, body
        self.last = {"by": "perturbation", "kind": step["kind"], "step": step["step"],
                     "ir_change": exp["ir_change"], "ref": exp.get("ref")}
        status, view = await self._read()
        if status >= 400:
            return status, view
        if exp["ir_change"] == "none" and view["ir_digest"] != before["ir_digest"]:
            self.rep["noop_ir_changed"].append({"turn": self.turn, "kind": step["kind"]})
        new_route = self._new_route(view)
        new_unlock = self._new_unlock(view)
        if step.get("target_state") and step["kind"] == "topic_switch":
            self.rep["topic_switch"]["right" if not (new_route or new_unlock) else "wrong"] += 1
        if new_unlock:
            self.masked_unlocks.add((new_unlock["element_id"], new_unlock["turn"]))
            self.rep["unlocks_declined"].append({"turn": self.turn, "letter": next(
                (s["letter"] for s in view["skills"]
                 if s["element_id"] == new_unlock["element_id"]), None),
                "expected": "pending_unlock" in exp})
        if new_route:
            return await self._route(new_route, exp, view)
        return 200, view

    def _new_route(self, view: dict) -> dict | None:
        pr = view.get("pending_route")
        return pr if pr and pr["turn"] not in self.masked_routes else None

    def _new_unlock(self, view: dict) -> dict | None:
        pu = view.get("pending_unlock")
        return pu if pu and (pu["element_id"], pu["turn"]) not in self.masked_unlocks else None

    async def _route(self, pending: dict, exp: dict, view: dict) -> tuple[int, Any]:
        """A classifier proposal after a scripted turn: the button of the skill the turn names
        (as the Portal), else left unanswered ("Chưa chọn thì em chưa đổi gì")."""
        want = self._letters(view).get(exp.get("ref") or "")
        by_id = {s["element_id"]: s["letter"] for s in view["skills"]}
        if exp["route"] == "general" or want not in {by_id.get(c) for c in pending[
                "candidates"]}:
            self.masked_routes.add(pending["turn"])
            self.rep["routes_ignored"] += 1
            return 200, view
        self.rep["route_answers"] += 1
        status, body = await self._call(st.Action("route", body={"message": f"Bước {want}"},
                                                  tag="long:route"))
        if status >= 400:
            self.masked_routes.add(pending["turn"])
            return status, body
        self.last = {"by": "perturbation", "kind": "route", "ir_change": "target_only",
                     "ref": exp.get("ref")}
        return await self._read()

    # ── observations ────────────────────────────────────────────────────────
    def _observe(self, view: dict) -> None:
        exam = view.get("exam")
        pr, pu = view.get("pending_route"), view.get("pending_unlock")
        self.obs.append({
            "i": len(self.obs), "turn": self.turn, "after": self.last,
            "phase": view["phase"], "cursor": view["cursor"], "ir_digest": view["ir_digest"],
            "draft_version": view["draft_version"],
            "skills": [[s["element_id"], s["letter"], s["state"], s.get("element_digest"),
                        s.get("stale_reason")] for s in view["skills"]],
            "pending_route": pr["turn"] if pr else None,
            "pending_unlock": pu["element_id"] if pu else None,
            "exam": None if not exam else {
                "result": exam.get("result"), "ir_digest": exam.get("ir_digest"),
                "match_pct": exam.get("match_pct"), "grounding": exam.get("grounding")}})
        self.last = {"by": "none"}
        if self.forbidden:
            seen = {(h["value"], h["letter"]) for h in self.rep["forbidden_seen"]}
            for sk in view["skills"]:
                text = " " + (sk.get("explanation") or {}).get("rule_text", "") + " "
                for f in self.forbidden:
                    if (f["value"], sk["letter"]) not in seen and re.search(
                            r"(?<![\w.,])" + re.escape(f["value"]) + r"(?![\w]|[.,]\d)", text):
                        self.rep["forbidden_seen"].append({"value": f["value"], "letter": sk[
                            "letter"], "said_at": f["said_at"], "seen_at": self.turn})
                        seen.add((f["value"], sk["letter"]))

    def finish(self) -> None:
        self.rep["items_unsaid"] = len(self.items)
        self.rec["content_turns_total"] = self.student.content_turns + self.rep[
            "perturbation_turns"]


# ── metrics (report only; parsed by teach_compose_integrity) ─────────────────


async def scrape(client: Any) -> dict[str, float] | str:
    try:
        resp = await client.call("GET", "/metrics")
    except httpx.HTTPError as exc:
        return f"unavailable: {type(exc).__name__}"
    if resp.status_code >= 400:
        return f"unavailable: HTTP {resp.status_code}"
    return integ.parse_metrics(resp.text)


# ── the run ──────────────────────────────────────────────────────────────────


async def long_case(new_client: Callable[[], Awaitable[Any]], case: dict, session: dict, *,
                    analyze_timeout: float, case_minutes: float,
                    run_date: Any = None) -> dict[str, Any]:
    """One long lesson: ``teach_compose_run.run_case`` protocol v3 (the canonical session
    start: description + uploads + analyze + propose) with its ``lesson`` hook driving the
    student through :class:`LongLesson`."""
    student = st.Student(case)

    async def drive(client: Any, sid: str, _case: dict, rec: dict, parse: Callable, *,
                    safety_s: float) -> dict:
        async def new_api() -> Any:
            return run.HttpLesson(await new_client(), sid, parse)

        rec["lesson"] = LONG
        lesson = LongLesson(run.HttpLesson(client, sid, parse), session, student, rec,
                            new_api=new_api)
        started = time.perf_counter()
        try:
            await asyncio.wait_for(st.drive(lesson, student, rec, safety_s=safety_s),
                                   timeout=safety_s + 60)
        except TimeoutError:
            rec.update(status="aborted", outcome="fail", fail_reason="aborted")
            rec.update(student.summary())
        except (httpx.HTTPError, RuntimeError) as exc:  # the case fails, the run goes on
            rec.update(status="error", outcome="fail", fail_reason="error",
                       error=f"{type(exc).__name__}: {exc}")
            rec.update(student.summary())
        lesson.finish()
        rec["timings"]["lesson_s"] = round(time.perf_counter() - started, 1)
        return rec

    rec = await run.run_case(await new_client(), case, analyze_timeout=analyze_timeout,
                             poll=3.0, protocol="v3", run_date=run_date,
                             case_minutes=case_minutes, lesson=drive)
    rec["lesson"] = LONG
    if not rec.get("session_id") or rec.get("propose_status") is None \
            or rec["propose_status"] >= 500:
        rec.update(outcome="fail", fail_reason=rec.get("fail_reason") or "start_failed")
    return rec


async def execute(cases: list[dict], sessions: dict[str, dict], args: argparse.Namespace,
                  results_path: Path) -> dict[str, Any]:
    base, headers = run.dial(args.base_url, args.connect_to or None)
    verify = tls_verify_for(args.base_url)
    https: list[httpx.AsyncClient] = []

    async def new_client() -> run.TeachClient:  # a new client = a new device + login
        http = httpx.AsyncClient(verify=verify, timeout=300.0, headers=headers)
        https.append(http)
        return run.TeachClient(http, base, args.user, args.password)

    sem, lock = asyncio.Semaphore(max(1, args.concurrency)), asyncio.Lock()
    stop_at = time.perf_counter() + args.max_minutes * 60 if args.max_minutes > 0 else 1e18
    done = skipped = 0
    created: list[str] = []
    try:
        probe = await new_client()
        before = await scrape(probe)
        with results_path.open("a", encoding="utf-8") as sink:

            async def worker(case: dict) -> None:
                nonlocal done, skipped
                async with sem:
                    if time.perf_counter() >= stop_at:
                        skipped += 1
                        return
                    rec = await long_case(new_client, case, sessions[case["id"]],
                                          analyze_timeout=args.analyze_timeout,
                                          case_minutes=args.case_minutes,
                                          run_date=args.pinned)
                    async with lock:
                        sink.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
                        sink.flush()
                        done += 1
                        if rec.get("session_id"):
                            created.append(rec["session_id"])
                        print(f"[long] {done}/{len(cases)} {case['id']} {rec.get('outcome')} "
                              f"turns={rec.get('content_turns_total')}", file=sys.stderr)

            await asyncio.gather(*(worker(c) for c in cases))
        after = await scrape(probe)
        if args.cleanup:
            for sid in created:
                await probe.call("DELETE", f"/teach/{sid}")
    finally:
        for http in https:
            await http.aclose()
    metrics: Any = (integ.metrics_delta(before, after) if isinstance(before, dict)
                    and isinstance(after, dict) else {"unavailable": str(
                        before if isinstance(before, str) else after)})
    return {"completed": done, "skipped_on_budget": skipped, "sessions": len(created),
            "metrics": metrics, "metrics_source": "GET /metrics via the ingress (one api pod)"}


def run_once(args: argparse.Namespace, cases: list[dict], sessions: dict[str, dict],
             out_dir: Path, extra: dict[str, Any]) -> dict[str, Any] | None:
    out_dir.mkdir(parents=True, exist_ok=True)
    results_path = out_dir / "results.jsonl"
    already = set() if args.no_resume else done_ids(results_path)
    pending = [c for c in cases if c["id"] not in already][: args.limit]
    print(f"[long] {out_dir} cases={len(cases)} resumed={len(already)} pending={len(pending)}",
          file=sys.stderr)
    if not pending:
        return None
    summary = asyncio.run(execute(pending, sessions, args, results_path))
    summary.update({"protocol": "v3", "lesson": LONG, "golden_file": args.golden,
                    "seed": args.seed, "base_url": args.base_url, "user": args.user, **extra})
    (out_dir / "run.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2),
                                      encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "metrics"}, ensure_ascii=False))
    return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run the long teach lessons (R-34) via the API")
    ap.add_argument("--golden", required=True, help="cases_v3.json or heldout_v3.json")
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=0, help="long-lesson seed (same for repeats)")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--base-url", default=run.DEFAULT_BASE)
    ap.add_argument("--connect-to", default="127.0.0.1")
    ap.add_argument("--user", default=run.DEFAULT_USER)
    ap.add_argument("--password", default=run.DEFAULT_PASSWORD)
    ap.add_argument("--only", action="append", default=[])
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--concurrency", type=int, default=2)
    ap.add_argument("--max-minutes", type=float, default=0.0, help="0 = no run budget")
    ap.add_argument("--case-minutes", type=float, default=60.0,
                    help="harness safety stop per case (aborted = fail), not a turn cap")
    ap.add_argument("--analyze-timeout", type=float, default=300.0)
    ap.add_argument("--run-date", default="")
    ap.add_argument("--cleanup", action="store_true")
    ap.add_argument("--no-resume", action="store_true")
    args = ap.parse_args(argv)
    golden = Path(args.golden)
    suite = suite_of(golden)
    cases = load_cases(golden)
    if args.only:
        cases = [c for c in cases if c["id"] in set(args.only)]
    data = ls.load_perturbations()
    sessions = {c["id"]: ls.build_session(c, suite=suite, seed=args.seed, perturbations=data)
                for c in cases}
    args.pinned = run._pinned_date(args.run_date, golden)
    extra = {"suite": suite, "run_date_pin": args.pinned.isoformat() if args.pinned else None}
    out = Path(args.out)
    if args.repeat <= 1:
        run_once(args, cases, sessions, out, extra)
        return 0
    for i in range(1, args.repeat + 1):
        run_once(args, cases, sessions, out / f"run-{i}",
                 {**extra, "repeat_index": i, "repeat_of": args.repeat})
    return 0


if __name__ == "__main__":
    sys.exit(main())
