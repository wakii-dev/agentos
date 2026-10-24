"""Simulated student of the v3 teaching loop (spec teach-compose-v2 T-24, R-24, D-27).

Deterministic. It reads ONLY the loop view the Portal shows (``GET /teach/{id}/lesson``,
``teach-skill-loop.schema.json``), never the Process IR; ``element_id`` / ``cursor`` are opaque
route addresses as in the Portal, never matched on. Per-skill expectations never reach the
server (D-31). One decision per view (:meth:`Student.decide`):

1. Match the cursor skill to an expected skill by folded keyword in its name / explanation,
   preferring the right kind and an equal test table; no hit ⇒ "Bước này không cần."; cursor
   done with an expected skill missing ⇒ ``add_missing``. Sentences go where the Portal sends
   them (``POST /teach/{id}/chat``, routed by the server, D-36); a ``pending_route`` is answered
   like the Portal button ("Bước X", the skill the student was talking about).
2. Compare the after-table with ``expected_output`` (numbers by value; ordered for row steps,
   unordered for aggregate/join/reconcile/output/notification; ``key_outcome`` for reconcile)
   ⇒ equal: "Đúng rồi" (lock); else classify (``rows_extra|rows_missing|values_wrong|
   columns_wrong|kind_wrong|pending``) and say ``corrections[when]``, else ``fallback``.
3. Wiring: Tím's proposal = expected edges ⇒ confirm; else say ``wiring`` once.
4. Exam: upload ``expected_result`` and run; a fail ⇒ ``exam_fallback`` once.

Each script line is said at most once. Pass ⇔ exam pass at the final ``ir_digest`` (the scorer
re-checks it); fail ⇔ script exhausted or a named error. No turn cap (§C-8): turns and clicks
are report-only; the harness safety stop is 60 wall-clock minutes per case (aborted).
Dialects: ``cases_v3.json`` (``ref`` S1…, ``{Sn}`` placeholders, ``wiring_edges``, ``compare``)
and ``heldout_v3.json`` ``_meta.conventions`` (letters A… = ``skills[]``, kinds
``merge/report/notify``, ``expected_edges``, no ``compare``).
"""
from __future__ import annotations

import asyncio
import json
import re
import time
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Callable

from .teach_compose_run_v2 import asks_for_credentials, fold, match_answer

#: Loop-view keys the student may read (all Portal-visible members of the contract).
PORTAL_KEYS = frozenset({
    "phase", "cursor", "ir_digest", "draft_version", "skills", "wiring", "exam",
    "pending_route", "pending_unlock", "element_id", "letter", "name", "kind", "state",
    "explanation", "test", "question", "inputs", "rule_text", "result", "test_digest",
    "rows_after", "truncated", "table", "columns", "rows", "outcome", "cells",
    "edges", "confirmed", "checks", "ok", "proposal_digest", "readback", "match_pct",
    "reason", "text"})
CASE_SAFETY_S = 3600.0  # harness stop, not a product cap (D-27)
REMOVE_TEXT = "Bước này không cần."
OUTCOME_LABEL = {"match": "khớp", "mismatch": "lệch", "missing_right": "thiếu bên phải",
                 "missing_left": "thiếu bên trái"}
_HELDOUT_KINDS = {"merge": {"merge_concat", "join"}, "report": {"output"},
                  "notify": {"notification"}, "clean": {"clean", "aggregate"}}
_UNORDERED_KINDS = {"aggregate", "join", "reconcile", "output", "notification"}
_RETRY_CODES = {"SKILL_TEST_STALE", "DRAFT_VERSION_STALE", "WIRING_STALE"}
_BLIP_RETRIES, _BLIP_WAIT_S = 4, 5.0
_DATE_TIME = re.compile(r"^(\d{4}-\d{2}-\d{2})[T ]00:00:00(\.0+)?$")


def letter_of(i: int) -> str:
    out = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        out = chr(65 + r) + out
    return out


def normalize_case(case: dict) -> dict:
    """One internal script from either dialect (module docstring)."""
    heldout = "expected_edges" in case
    skills = []
    for i, s in enumerate(case.get("skills") or []):
        raw = s["match"]["kind"]
        kinds = set(raw if isinstance(raw, list) else [raw])
        if heldout:
            kinds = set().union(*(_HELDOUT_KINDS.get(k, {k}) for k in kinds))
        skills.append({"ref": s.get("ref") or letter_of(i), "kinds": kinds,
                       "raw_kinds": raw if isinstance(raw, list) else [raw],
                       "keywords": [fold(k) for k in s["match"].get("keywords") or [] if fold(k)],
                       "expected": s["expected_output"],
                       "corrections": {c["when"]: c["text"] for c in s.get("corrections") or []},
                       "fallback": s.get("fallback")})
    refs = {s["ref"] for s in skills}
    wiring = case.get("wiring") or ""
    if heldout:  # fixture letters → placeholders, so system letters can be put in
        wiring = re.sub(r"\b([A-Z]{1,3})\b",
                        lambda m: "{%s}" % m.group(1) if m.group(1) in refs else m.group(1),
                        wiring)
    return {"id": case["id"], "dialect": "heldout_v3" if heldout else "cases_v3",
            "skills": skills, "add_missing": list(case.get("add_missing") or []),
            "wiring": wiring, "edges": case.get("expected_edges") or case.get("wiring_edges")
            or [], "exam": case["expected_result"], "exam_fallback": case.get("exam_fallback"),
            "answers": list(case.get("answers") or []),
            "k": (case.get("budget") or {}).get("k", len(skills))}


# ── table comparison (AD-T1B-4) ──────────────────────────────────────────────


def _num(x: Any) -> float | None:
    if isinstance(x, bool):
        return None
    if isinstance(x, (int, float)):
        return float(x)
    if isinstance(x, str) and re.fullmatch(r"-?\d+(\.\d+)?", x.strip()):
        return float(x)
    return None


def _canon(x: Any) -> str:
    if isinstance(x, float) and x.is_integer():
        return str(int(x))
    return "" if x is None else str(x).strip()


def same(actual: Any, expected: Any) -> bool:
    """Numbers by value; a string by its text (``"0000123"`` ≠ 123, ``"123"`` = 123)."""
    if expected is None or expected == "":
        return actual is None or actual == ""
    if isinstance(expected, bool) or isinstance(actual, bool):
        return actual == expected
    if isinstance(expected, (int, float)):
        a = _num(actual)
        return a is not None and abs(a - expected) <= 1e-9 * max(1.0, abs(expected))
    if isinstance(actual, (int, float)):
        return _canon(actual) == expected.strip()
    a = _canon(actual)
    m = _DATE_TIME.match(a)
    return (m.group(1) if m else a) == expected.strip()


def after_table(skill: dict) -> tuple[list[str], list[list[Any]], list[str]]:
    """(columns, rows, outcomes) of the rows the step keeps (dropped rows left out)."""
    table = skill["test"]["table"]
    kept = [r for r in table["rows"] if r["outcome"] != "dropped"]
    return list(table["columns"]), [list(r["cells"]) for r in kept], [r["outcome"] for r in kept]


def _project(columns: list[str], rows: list[list[Any]], outcomes: list[str],
             want: list[str]) -> list[list[Any]] | None:
    """Rows on the expected columns (exact name, else folded); the outcome is the
    Portal's per-row label of a reconcile when the table has no such column."""
    folded = [fold(c) for c in columns]
    idx: list[int | None] = []
    for w in want:
        if w in columns:
            idx.append(columns.index(w))
        elif folded.count(fold(w)) == 1:
            idx.append(folded.index(fold(w)))
        elif fold(w) == "ket qua" and outcomes and all(o in OUTCOME_LABEL for o in outcomes):
            idx.append(None)
        else:
            return None
    return [[OUTCOME_LABEL[o] if i is None else row[i] for i in idx]
            for row, o in zip(rows, outcomes)]


def _row_eq(a: list[Any], e: list[Any]) -> bool:
    return len(a) == len(e) and all(
        fold(x) == fold(y) if isinstance(y, str) and fold(y) in {fold(v) for v in
                                                                 OUTCOME_LABEL.values()}
        else same(x, y) for x, y in zip(a, e))


def _residue(actual: list[list[Any]], expected: list[list[Any]]) -> tuple[int, int]:
    """(#expected rows not found, #actual rows unmatched) as multisets."""
    left = list(actual)
    missing = 0
    for e in expected:
        hit = next((i for i, a in enumerate(left) if _row_eq(a, e)), None)
        if hit is None:
            missing += 1
        else:
            left.pop(hit)
    return missing, len(left)


def classify(view_skill: dict, exp: dict, kinds: set[str], keys: list[str]) -> str | None:
    """None when the skill's after-table equals ``exp``; else the mismatch class."""
    if view_skill["kind"] not in kinds:
        return "kind_wrong"
    test = view_skill.get("test")
    if not test or test["result"] == "pending":
        return "pending"
    columns, rows, outcomes = after_table(view_skill)
    mode = exp.get("compare") or ("unordered" if view_skill["kind"] in _UNORDERED_KINDS
                                  else "ordered")
    want, expected = list(exp["columns"]), [list(r) for r in exp["rows"]]
    if mode == "key_outcome":
        got = _project(columns, rows, outcomes, list(keys) + ["Kết quả"])
        if got is None:
            return "columns_wrong"
        actual = [["|".join(_canon(v) for v in r[:-1]), r[-1]] for r in got]
        mode = "unordered"
    else:
        actual = _project(columns, rows, outcomes, want)
        if actual is None:
            return "columns_wrong"
    if test["truncated"]:
        actual = actual + [[object()] * len(want)] * max(0, test["rows_after"] - len(actual))
    if mode == "ordered" and len(actual) == len(expected) and all(
            _row_eq(a, e) for a, e in zip(actual, expected)):
        return None
    missing, extra = _residue(actual, expected)
    if not missing and not extra:
        return None if mode != "ordered" else "values_wrong"
    if missing and extra:
        return "values_wrong" if len(actual) == len(expected) else (
            "rows_extra" if len(actual) > len(expected) else "rows_missing")
    return "rows_missing" if missing else "rows_extra"


def edges_equal(actual: list[list[str]], specs: list[Any]) -> bool:
    """Every expected edge (``any_of`` = alternatives) matched by one distinct actual edge,
    and no actual edge left over."""
    pool = [tuple(e) for e in actual]
    for spec in sorted(specs, key=lambda s: isinstance(s, dict)):
        alts = [tuple(a) for a in spec["any_of"]] if isinstance(spec, dict) else [tuple(spec)]
        hit = next((a for a in alts if a in pool), None)
        if hit is None:
            return False
        pool.remove(hit)
    return not pool


# ── the student ──────────────────────────────────────────────────────────────


@dataclass
class Action:
    kind: str  # next|test|lock|unlock|chat|route|wiring|wiring_propose|wiring_confirm|exam
    #            |done|fail
    element: str | None = None
    body: dict = field(default_factory=dict)
    tag: str = ""  # what was said / why (report)


CONTENT = {"chat", "wiring"}


class Student:
    def __init__(self, case: dict):
        self.script = normalize_case(case)
        self.by_ref = {s["ref"]: s for s in self.script["skills"]}
        self.assign: dict[str, str] = {}  # system letter → expected ref
        self.said: set[str] = set()
        self.content_turns = 1  # the description
        self.clicks: Counter = Counter()
        self.per_ref: dict[str, Counter] = {r: Counter() for r in self.by_ref}
        self.exams: list[dict] = []
        self.locked: set[str] = set()
        self.target: str | None = None  # letter of the skill the last sentence was about
        self._seen: Counter = Counter()

    # -- helpers
    def _say(self, key: str, kind: str, text: str | None, element: str | None = None,
             ref: str | None = None) -> Action | None:
        if not text or key in self.said:
            return None
        self.said.add(key)
        if ref:
            self.per_ref[ref]["corrections"] += 1
        body = {"text": text} if kind != "chat" else {"message": text}
        return Action(kind, element, body, key)

    def _route(self, view: dict, pending: dict) -> Action:
        """Answer a topic-router proposal like the Portal button: the skill meant."""
        letters = {s["element_id"]: s["letter"] for s in view["skills"]}
        meant = [letters[c] for c in pending["candidates"] if letters.get(c) == self.target]
        if not meant:
            return self._fail("ROUTE_UNRESOLVED", f"meant {self.target}")
        return Action("route", body={"message": f"Bước {meant[0]}"}, tag=f"route:{meant[0]}")

    def _match(self, sk: dict) -> str | None:
        if sk["letter"] in self.assign:
            return self.assign[sk["letter"]]
        ex = sk["explanation"]
        hay = " " + fold(" ".join([sk["name"], ex["rule_text"]]
                                  + [i["name"] for i in ex["inputs"]])) + " "
        taken = set(self.assign.values())
        best, best_key = None, None
        for i, s in enumerate(self.script["skills"]):
            hits = sum(1 for k in s["keywords"] if f" {k} " in hay)
            if s["ref"] in taken or not hits:
                continue
            equal = bool(sk.get("test")) and classify(
                sk, s["expected"], s["kinds"], self.script["exam"]["keys"]) is None
            key = (sk["kind"] in s["kinds"], equal, hits, -i)
            if best_key is None or key > best_key:
                best, best_key = s["ref"], key
        if best:
            self.assign[sk["letter"]] = best
        return best

    def _letters(self) -> dict[str, str]:
        return {ref: letter for letter, ref in self.assign.items()}

    def wiring_text(self) -> str | None:
        refs = self._letters()
        names = re.findall(r"\{([A-Z0-9]+)\}", self.script["wiring"])
        if any(n not in refs for n in names):
            return None
        return re.sub(r"\{([A-Z0-9]+)\}", lambda m: refs[m.group(1)], self.script["wiring"])

    def _fail(self, code: str, detail: str = "") -> Action:
        return Action("fail", tag=code, body={"detail": detail})

    # -- one decision
    def decide(self, view: dict) -> Action:
        exam = view.get("exam")
        if exam and (not self.exams or self.exams[-1]["ir_digest"] != exam["ir_digest"]
                     or self.exams[-1]["result"] != exam["result"]):
            self.exams.append({k: exam.get(k) for k in ("result", "ir_digest", "match_pct")})
        for sk in view["skills"]:
            if sk["state"] == "locked" and sk["letter"] in self.assign:
                self.locked.add(self.assign[sk["letter"]])
        if exam and exam["result"] == "pass" and exam["ir_digest"] == view["ir_digest"]:
            return Action("done", tag="exam_pass")
        act = (self._route(view, view["pending_route"]) if view.get("pending_route")
               else self._decide(view))
        sig = (act.kind, act.element, view["ir_digest"])  # a click that changes no IR …
        if act.kind not in CONTENT and act.kind not in ("done", "fail"):
            self._seen[sig] += 1
            if self._seen[sig] > 3:  # … 4 times is a loop: harness guard, not a turn cap
                return self._fail("NO_PROGRESS", f"{act.kind} repeated on the same view")
        if act.kind in CONTENT:
            self.content_turns += 1
            self.target = next((s["letter"] for s in view["skills"]
                                if s["element_id"] == view["cursor"]), None)
        elif act.kind not in ("done", "fail"):
            self.clicks[act.kind] += 1
        return act

    def _decide(self, view: dict) -> Action:
        unlock = view.get("pending_unlock")
        if unlock:
            return Action("unlock", unlock["element_id"],
                          {"expect_version": view["draft_version"]}, "pending_unlock")
        phase = view["phase"]
        if phase == "plan":
            return Action("next", body={"expect_version": view["draft_version"]}, tag="plan")
        if phase == "skills":
            return self._skills(view)
        if phase == "wiring":
            return self._wiring(view)
        return self._exam(view)

    def _skills(self, view: dict) -> Action:
        cur = next((s for s in view["skills"] if s["element_id"] == view["cursor"]), None)
        if cur is None:
            for sk in view["skills"]:
                self._match(sk)
            taken = set(self.assign.values())
            for s in self.script["skills"]:
                if s["ref"] not in taken:
                    text = next((a["text"] for a in self.script["add_missing"]
                                 if a.get("ref") == s["ref"] or (not a.get("ref") and
                                 a.get("kind") in s["raw_kinds"]
                                 and f"add:{a['text']}" not in self.said)), None)
                    act = self._say(f"add:{text}", "chat", text, ref=s["ref"])
                    return act or self._fail("script_exhausted", f"add_missing {s['ref']}")
            return Action("next", body={"expect_version": view["draft_version"]},
                          tag="skills_done")
        ref = self._match(cur)
        if ref is None:
            act = self._say(f"remove:{cur['letter']}", "chat", REMOVE_TEXT, cur["element_id"])
            return act or self._fail("script_exhausted", f"remove {cur['letter']}")
        exp = self.by_ref[ref]
        if cur["state"] == "locked":
            return Action("next", body={"expect_version": view["draft_version"]}, tag="locked")
        q = cur.get("question")
        if q and asks_for_credentials(q):
            return self._fail("CREDENTIAL_QUESTION", q["text"])
        if not cur.get("test") or (cur["state"] == "proposed" and not q):
            return Action("test", cur["element_id"], tag=cur["letter"])
        when = "pending" if q else classify(cur, exp["expected"], exp["kinds"],
                                           self.script["exam"]["keys"])
        if when is None:
            if cur["test"]["result"] == "explain_mismatch":
                return self._fail("EXPLAIN_MISMATCH", cur["letter"])
            return Action("lock", cur["element_id"], {"test_digest": cur["test"]["test_digest"],
                                                      "expect_version": view["draft_version"]},
                          cur["letter"])
        text = exp["corrections"].get(when)
        if when == "pending" and not text and q:
            text = (match_answer(q, self.script["answers"]) or {}).get("text")
        act = (self._say(f"{ref}:{when}", "chat", text, cur["element_id"], ref)
               or self._say(f"{ref}:fallback", "chat", exp["fallback"], cur["element_id"], ref))
        if act and act.tag.endswith(":fallback"):
            self.per_ref[ref]["fallback"] += 1
        return act or self._fail("script_exhausted", f"{ref} {when}")

    def _wiring(self, view: dict) -> Action:
        w = view.get("wiring")
        if w and w["confirmed"]:
            return Action("next", body={"expect_version": view["draft_version"]}, tag="wired")
        letters = self.assign
        if w and all(e[0] in letters and e[1] in letters for e in w["edges"]) and edges_equal(
                [[letters[a], letters[b]] for a, b in w["edges"]], self.script["edges"]):
            if not all(c["ok"] for c in w["checks"]):
                return self._fail("WIRING_CHECK_FAILED", w["readback"] if "readback" in w
                                  else "")
            return Action("wiring_confirm", body={"proposal_digest": w["proposal_digest"],
                                                  "expect_version": view["draft_version"]})
        if not w and "wiring:tim" not in self.said:
            self.said.add("wiring:tim")
            return Action("wiring_propose", body={"text": None}, tag="wiring:tim")
        text = self.wiring_text()
        if text is None:
            return self._fail("UNMAPPED_SKILL", "a wiring ref has no matched skill")
        return self._say("wiring", "wiring", text) or self._fail("script_exhausted", "wiring")

    def _exam(self, view: dict) -> Action:
        exam = view.get("exam")
        if not exam or exam["ir_digest"] != view["ir_digest"]:
            return Action("exam", body={"keys": list(self.script["exam"]["keys"])})
        act = self._say("exam_fallback", "chat", self.script["exam_fallback"])
        return act or self._fail("script_exhausted", f"exam {exam['result']}")

    def summary(self) -> dict:
        locked_first = [r for r, c in self.per_ref.items() if not c["corrections"]
                        and r in self.locked]
        return {"content_turns": self.content_turns, "clicks": dict(self.clicks),
                "clicks_total": sum(self.clicks.values()), "k": self.script["k"],
                "skills": {r: dict(c) for r, c in self.per_ref.items()},
                "first_try": len(locked_first), "locked": sorted(self.locked),
                "matched": sorted(self.assign.values()),
                "said": sorted(self.said), "exams": self.exams}


# ── the lesson drive (network through an injected api) ───────────────────────


def error_code(body: Any) -> str:
    if isinstance(body, dict):
        for part in (body, body.get("detail"), body.get("error")):
            if isinstance(part, dict):
                code = part.get("error") or part.get("code")
                if isinstance(code, str):
                    return code
            elif isinstance(part, str) and re.fullmatch(r"[A-Z][A-Z0-9_]+", part):
                return part
    return ""


async def drive(api: Any, student: Student, rec: dict, *, safety_s: float = CASE_SAFETY_S,
                clock: Callable[[], float] = time.monotonic) -> dict:
    """Run one lesson to its end; fills ``rec`` (``outcome``, ``final_view``, counts)."""
    rec.update({"outcome": "fail", "fail_reason": None, "fail_detail": None, "log": []})
    deadline = clock() + safety_s
    upload_id: str | None = None
    view: dict | None = None
    try:
        while True:
            if clock() > deadline:
                rec.update(status="aborted", fail_reason="aborted")
                break
            status, view = await api.view()
            if status >= 400:
                rec.update(fail_reason=f"HTTP_{status}", fail_detail=str(view)[:300])
                view = None
                break
            act = student.decide(view)
            rec["log"].append({"do": act.kind, "letter": next(
                (s["letter"] for s in view["skills"] if s["element_id"] == act.element), None),
                "tag": act.tag})
            if act.kind == "done":
                rec["outcome"] = "pass"
                break
            if act.kind == "fail":
                rec.update(fail_reason=act.tag, fail_detail=act.body.get("detail"))
                break
            if act.kind == "exam" and upload_id is None:
                status, upload_id = await api.upload_expected(student.script["exam"])
                if status >= 400 or not upload_id:
                    rec.update(fail_reason=f"UPLOAD_HTTP_{status}")
                    break
            if act.kind == "exam":
                act.body["expected_upload_id"] = upload_id
            for _ in range(_BLIP_RETRIES):  # a dependency blip is retried, as a person would
                status, body = await api.act(act)
                if status not in (502, 503, 504):
                    break
                rec.setdefault("retries", []).append({"step": act.kind, "status": status})
                await asyncio.sleep(_BLIP_WAIT_S)
            if status >= 400 and error_code(body) not in _RETRY_CODES:
                rec.update(fail_reason=error_code(body) or f"HTTP_{status}",
                           fail_detail=json.dumps(body, ensure_ascii=False, default=str)[:300])
                break
    finally:
        rec["final_view"] = view
        rec.update(student.summary())
    if rec.get("status") != "aborted":
        rec["status"] = "ok"
    return rec


__all__ = ["CASE_SAFETY_S", "Action", "PORTAL_KEYS", "Student", "after_table", "classify",
           "drive", "edges_equal", "error_code", "letter_of", "normalize_case", "same"]
