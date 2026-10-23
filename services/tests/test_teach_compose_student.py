"""Simulated student of the v3 teaching loop (spec teach-compose-v2 T-24, R-24, D-27, D-31).

Offline: a fake lesson server answers with schema-valid loop views (validated by the real
``jsonschema`` on every observation). Pins:

* both golden dialects (``cases_v3`` + ``heldout_v3`` ``_meta.conventions``) normalise, and a
  "perfect" lesson of EVERY case passes with zero corrections (the student accepts each
  case's own tables, letters mapped by matching on a shuffled order);
* each mismatch class picks its scripted correction, then the fallback, then fails
  (``script_exhausted``); remove / add_missing / wiring / exam_fallback each said once;
* contract: the student reads only Portal-visible loop-view keys, never the Process IR, and
  ``element_id`` is an opaque address (renaming ids leaves the lesson identical);
* named refusals fail by name; the safety stop aborts; a click loop stops (``NO_PROGRESS``);
* the runner's v3 path drives the D-29 doors over HTTP (mock transport) and its record
  scores as a pass (record ↔ scorer boundary).
"""
from __future__ import annotations

import ast
import asyncio
import copy
import hashlib
import inspect
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from services.runtime.ai.eval import teach_compose_run as run
from services.runtime.ai.eval import teach_compose_score as score
from services.runtime.ai.eval import teach_compose_student as st

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "services" / "tests" / "fixtures" / "teach_compose_golden"
SCHEMAS = ROOT / "contracts" / "schemas"
CASES = score.load_cases(FIX / "cases_v3.json")
HELD = score.load_cases(FIX / "heldout_v3.json")
AT = "2026-10-23T08:00:00Z"
_HELD_KIND = {"merge": "merge_concat", "report": "output", "notify": "notification"}
_LABEL = {v: k for k, v in st.OUTCOME_LABEL.items()}


def _validator() -> Draft202012Validator:
    docs = [json.loads((SCHEMAS / n).read_text(encoding="utf-8")) for n in (
        "teach-skill-loop.schema.json", "process-ir.schema.json", "rule-ir.schema.json",
        "recording-param-schema.schema.json")]
    reg = Registry().with_resources((d["$id"], Resource.from_contents(d)) for d in docs)
    return Draft202012Validator(docs[0], registry=reg)


VALIDATOR = _validator()
LOOP_SCHEMA = json.loads((SCHEMAS / "teach-skill-loop.schema.json").read_text(encoding="utf-8"))


def _digest(*parts: Any) -> str:
    return hashlib.sha256(json.dumps(parts, default=str).encode()).hexdigest()


def _table(exp: dict, keys: list[str]) -> tuple[list[str], list[list[Any]], list[str]]:
    """The test table a correct skill shows for ``expected_output``."""
    if exp.get("compare") == "key_outcome":
        rows = [[*k.split("|"), None] for k, _ in exp["rows"]]
        return [*keys, "Ghi chú"], rows, [_LABEL[o] for _, o in exp["rows"]]
    cols = list(exp["columns"])
    ki = next((i for i, c in enumerate(cols) if c == "Kết quả"), None)
    outs = [_LABEL.get(str(r[ki]).lower(), "kept") if ki is not None else "kept"
            for r in exp["rows"]]
    return cols, [list(r) for r in exp["rows"]], outs


class Fake:
    """A lesson server: skills in REVERSED fixture order (letters ≠ fixture order)."""

    def __init__(self, case: dict, *, prefix: str = "e", broken: dict | None = None,
                 extra: bool = False, missing: tuple[str, ...] = (), tim_wrong: bool = False,
                 exam_fails: int = 0, exam_fix: bool = True, lock_ignored: bool = False,
                 refuse: dict | None = None, route: str | None = None):
        self.script = st.normalize_case(case)
        self.keys = list(self.script["exam"]["keys"])
        self.version, self.phase, self.cursor = 1, "plan", None
        self.skills: list[dict] = []
        self.calls: list[tuple[str, Any]] = []
        self.prefix, self.n = prefix, 0
        self.broken, self.tim_wrong = broken or {}, tim_wrong
        self.exam_fails, self.exam_fix, self.lock_ignored = exam_fails, exam_fix, lock_ignored
        self.refuse, self.route, self.held = refuse or {}, route, None
        self.pending_route: dict | None = None
        self.wiring: dict | None = None
        self.exam: dict | None = None
        for s in reversed(self.script["skills"]):
            if s["ref"] not in missing:
                self._add(s)
        if extra:
            self.skills.insert(1, self._skill(None, "Ghi nhật ký zzz", "clean",
                                              (["x"], [[1]], ["kept"])))

    def _skill(self, ref: str | None, name: str, kind: str, table: tuple) -> dict:
        self.n += 1
        return {"eid": f"{self.prefix}_{self.n}", "letter": st.letter_of(self.n - 1),
                "ref": ref, "name": name, "kind": kind, "table": table, "state": "proposed",
                "tested": False, "corrections": 0}

    def _add(self, s: dict) -> None:
        raw = s["raw_kinds"][0]
        kind = _HELD_KIND.get(raw, raw) if self.script["dialect"] == "heldout_v3" else raw
        table = _table(s["expected"], self.keys)
        if s["ref"] in self.broken:
            table = self.broken[s["ref"]][0](table)
        self.skills.append(self._skill(s["ref"], "Bước " + " ".join(s["keywords"]), kind, table))

    def digest(self) -> str:
        return _digest([(k["eid"], k["table"], k["state"] == "locked") for k in self.skills],
                       self.exam_fix and self.exam_fails <= 0)

    def view(self) -> dict:
        skills = []
        for k in self.skills:
            cols, rows, outs = k["table"]
            sv = {"element_id": k["eid"], "letter": k["letter"], "name": k["name"],
                  "kind": k["kind"], "state": k["state"], "corrections": k["corrections"],
                  "element_digest": _digest(k["table"]), "open_questions": [],
                  "explanation": {"inputs": [], "rule_text": "", "output": cols}}
            if k["tested"]:
                sv["test"] = {"result": "pass", "test_digest": _digest(k["eid"], k["table"]),
                              "rows_before": len(rows), "rows_after": len(rows),
                              "truncated": False, "table": {"columns": cols, "rows": [
                                  {"row": i + 1, "outcome": o, "cells": r, "reasons": [
                                      {"code": "kept", "text": "giữ", "values": {}}]}
                                  for i, (r, o) in enumerate(zip(rows, outs))]}}
            skills.append(sv)
        out = {"phase": self.phase, "cursor": self.cursor, "ir_digest": self.digest(),
               "draft_version": self.version, "skills": skills,
               "resume": {"updated_at": AT, "updated_by": "u", "draft_version": self.version},
               "pending_route": self.pending_route, "pending_unlock": None}
        if self.wiring:
            out["wiring"] = self.wiring
        if self.exam:
            out["exam"] = self.exam
        errors = [e.message for e in VALIDATOR.iter_errors(out)]
        assert not errors, errors
        return copy.deepcopy(out)

    def _next_cursor(self) -> None:
        todo = [k for k in self.skills if k["state"] != "locked"]
        self.cursor = todo[0]["eid"] if todo else None

    def _letters(self) -> dict[str, str]:
        return {k["ref"]: k["letter"] for k in self.skills if k["ref"]}

    def _edges(self, wrong: bool) -> list[list[str]]:
        L = self._letters()
        edges = [[L[a], L[b]] for a, b in (e["any_of"][0] if isinstance(e, dict) else e
                                            for e in self.script["edges"])]
        return edges[:-1] if wrong else edges

    def _proposal(self, edges: list, source: str) -> dict:
        return {"proposal_digest": _digest(edges), "edges": edges, "source": source,
                "confirmed": False, "readback": "Em hiểu: …", "checks": [
                    {"code": "no_cycle", "ok": True, "letters": [], "text": "OK"}]}

    # -- the api the driver calls
    async def act(self, act: st.Action) -> tuple[int, Any]:  # noqa: C901 — a fake server
        self.calls.append((act.kind, act.body))
        if act.kind in self.refuse:
            return 409, {"detail": {"error": self.refuse[act.kind]}}
        k = next((s for s in self.skills if s["eid"] == act.element), None)
        if act.kind == "next":
            if self.phase == "plan":
                self.phase = "skills"
                self._next_cursor()
            elif self.phase == "skills" and self.cursor is None:
                self.phase = "wiring"
            elif self.phase == "wiring" and self.wiring and self.wiring["confirmed"]:
                self.phase = "exam"
        elif act.kind == "test":
            k["tested"], k["state"] = True, "testing"
        elif act.kind == "lock":
            if act.body["expect_version"] != self.version:
                return 409, {"detail": {"error": "DRAFT_VERSION_STALE"}}
            if not self.lock_ignored:
                k["state"] = "locked"
                self._next_cursor()
        elif act.kind == "route":
            target = next(s for s in self.skills if s["eid"] == self.held[0])
            assert act.body["message"] == f"Bước {target['letter']}"
            self.pending_route, (eid, text), self.held = None, self.held, None
            self._correct(target, text)
        elif act.kind == "chat":
            text = act.body["message"]
            add = next((a for a in self.script["add_missing"] if a["text"] == text), None)
            cur = next((s for s in self.skills if s["eid"] == self.cursor), None)
            if cur and self.route and not self.pending_route and self.held is None:
                other = next(s for s in self.skills if s is not cur)
                cands = [other["eid"]] + ([cur["eid"]] if self.route == "ok" else [])
                self.pending_route = {"turn": 1, "proposed": other["eid"], "candidates": cands}
                self.held, self.route = (cur["eid"], text), None
            elif cur:
                self._correct(cur, text)
            elif add:
                ref = add.get("ref") or next(s["ref"] for s in self.script["skills"]
                                             if s["ref"] not in self._letters())
                self._add(self.script_by(ref))
                self._next_cursor()
            elif text == self.script["exam_fallback"] and self.exam_fix:
                self.exam_fails = 0
                self.phase, self.exam = "exam", None
        elif act.kind == "wiring_propose":
            self.wiring = self._proposal(self._edges(self.tim_wrong), "tim")
        elif act.kind == "wiring":
            L = self._letters()
            want = st.re.sub(r"\{([A-Z0-9]+)\}", lambda m: L[m.group(1)], self.script["wiring"])
            self.wiring = self._proposal(self._edges(act.body["text"] != want), "grammar")
        elif act.kind == "wiring_confirm":
            self.wiring["confirmed"] = True
            self.phase = "exam"
        elif act.kind == "exam":
            assert act.body["keys"] == self.keys and act.body["expected_upload_id"] == "up_1"
            ok = self.exam_fails <= 0
            self.exam_fails -= 1
            self.exam = {"result": "pass" if ok else "fail", "ir_digest": self.digest(),
                         "match_pct": 100.0 if ok else 50.0, "missing": [], "extra": [],
                         "value_differs": [], "suspects": [], "missing_columns": [],
                         "grounding": {"value_leaves": 0, "ungrounded": 0}}
            if ok:
                self.phase = "ready"
                self.exam["ir_digest"] = self.digest()
        if act.kind in ("lock", "route", "chat", "wiring_confirm"):
            self.version += 1
        return 200, {"data": self.view()}

    def _correct(self, k: dict, text: str) -> None:
        k["corrections"] += 1
        if text == st.REMOVE_TEXT:
            self.skills.remove(k)
        elif k["ref"] in self.broken and text == self.broken[k["ref"]][1]:
            k["table"] = _table(self.script_by(k["ref"])["expected"], self.keys)
            k["state"], k["tested"] = "proposed", False
        self._next_cursor()

    def script_by(self, ref: str) -> dict:
        return next(s for s in self.script["skills"] if s["ref"] == ref)


class Api:
    def __init__(self, fake: Fake, wrap=None):
        self.fake, self.wrap = fake, wrap or (lambda v: v)

    async def view(self):
        return 200, self.wrap(self.fake.view())

    async def act(self, act):
        return await self.fake.act(act)

    async def upload_expected(self, expected):
        self.fake.calls.append(("upload", expected["file"]))
        return 200, "up_1"


def _drive(case: dict, fake: Fake | None = None, **kw) -> tuple[dict, Fake]:
    fake = fake or Fake(case)
    rec: dict = {}
    asyncio.run(st.drive(Api(fake, kw.pop("wrap", None)), st.Student(case), rec, **kw))
    return rec, fake


# ── fixtures normalise; every case passes a perfect lesson ──────────────────

KINDS = set(LOOP_SCHEMA["$defs"]["TeachSkillLoopSkillKind"]["enum"])


@pytest.mark.parametrize("case", CASES + HELD, ids=lambda c: c["id"])
def test_every_case_normalises_and_passes_a_perfect_lesson(case):
    s = st.normalize_case(case)
    refs = {k["ref"] for k in s["skills"]}
    assert s["skills"] and all(k["kinds"] <= KINDS and k["keywords"] for k in s["skills"])
    assert set(st.re.findall(r"\{([A-Z0-9]+)\}", s["wiring"])) <= refs
    rec, fake = _drive(case)
    assert rec["outcome"] == "pass", (rec["fail_reason"], rec["fail_detail"], rec["log"][-3:])
    assert rec["content_turns"] == 1 and rec["first_try"] == len(s["skills"])
    assert sorted(rec["locked"]) == sorted(refs) and score.exam_passed(rec)[0]
    assert ("upload", case["expected_result"]["file"]) in fake.calls


# ── comparison ──────────────────────────────────────────────────────────────


def _sk(cols, rows, kind="clean", outcomes=None, result="pass"):
    return {"kind": kind, "test": {"result": result, "truncated": False,
                                   "rows_after": len(rows), "table": {"columns": cols, "rows": [
                                       {"outcome": (outcomes or ["kept"] * len(rows))[i],
                                        "cells": r} for i, r in enumerate(rows)]}}}


EXP = {"columns": ["Mã", "Tiền"], "rows": [["A1", 100], ["A2", 200]], "compare": "ordered"}


@pytest.mark.parametrize("cols,rows,kind,want", [
    (["Mã", "Tiền", "Khác"], [["A1", "100"], ["A2", 200.0]], "clean", None),  # by value
    (["Mã", "Tiền"], [["A1", 100], ["A2", 200], ["A3", 1]], "clean", "rows_extra"),
    (["Mã", "Tiền"], [["A1", 100]], "clean", "rows_missing"),
    (["Mã", "Tiền"], [["A1", 100], ["A2", 201]], "clean", "values_wrong"),
    (["Mã", "Tiền"], [["A2", 200], ["A1", 100]], "clean", "values_wrong"),  # order kept
    (["Mã"], [["A1"], ["A2"]], "clean", "columns_wrong"),
    (["Mã", "Tiền"], [["A1", 100], ["A2", 200]], "join", "kind_wrong"),
])
def test_classify_each_mismatch(cols, rows, kind, want):
    assert st.classify(_sk(cols, rows, kind), EXP, {"clean"}, []) == want


def test_classify_text_dates_order_dropped_and_pending():
    exp = {"columns": ["Số"], "rows": [["123"], ["2025-09-03"]]}
    assert st.classify(_sk(["Số"], [[123], ["2025-09-03T00:00:00"]]), exp, {"clean"}, []) is None
    assert st.same(123, "123") and not st.same(123, "0000123") and st.same("1.0", 1)
    assert st.classify(_sk(["Số"], [["0000123"], ["2025-09-03"]]), exp, {"clean"}, []) \
        == "values_wrong"  # a leading zero is text, not the number 123
    assert st.classify(_sk(["Số"], [["2025-09-03"], [123]], "aggregate"), exp,
                       {"aggregate"}, []) is None  # aggregate compares unordered
    sk = _sk(["Số"], [["123"], ["x"], ["2025-09-03"]], outcomes=["kept", "dropped", "kept"])
    assert st.classify(sk, exp, {"clean"}, []) is None  # dropped rows are not "after"
    assert st.classify(_sk(["Số"], [], result="pending"), exp, {"clean"}, []) == "pending"


def test_reconcile_key_outcome_and_virtual_result_column():
    exp = {"columns": ["Khoá", "Kết quả"], "rows": [["C|1", "khớp"], ["C|2", "thiếu bên phải"]],
           "compare": "key_outcome"}
    sk = _sk(["K1", "K2", "_match"], [["C", 1, "x"], ["C", "2", "y"]], "reconcile",
             ["match", "missing_right"])
    assert st.classify(sk, exp, {"reconcile"}, ["K1", "K2"]) is None
    sk["test"]["table"]["rows"][0]["outcome"] = "mismatch"
    assert st.classify(sk, exp, {"reconcile"}, ["K1", "K2"]) == "values_wrong"
    held = {"columns": ["Số PO", "Kết quả"], "rows": [["P1", "Khớp"], ["P2", "Lệch"]]}
    assert st.classify(_sk(["Số PO"], [["P1"], ["P2"]], "reconcile", ["match", "mismatch"]),
                       held, {"reconcile"}, []) is None


def test_edges_equal_any_of_and_extras():
    specs = [["S1", "S2"], {"any_of": [["S2", "S3"], ["S1", "S3"]]}]
    assert st.edges_equal([["S1", "S2"], ["S1", "S3"]], specs)
    assert not st.edges_equal([["S1", "S2"], ["S1", "S3"], ["S3", "S2"]], specs)
    assert not st.edges_equal([["S1", "S2"]], specs)


# ── the script: corrections, fallback, exhaustion, remove, add, wiring, exam ──

TC = CASES[0]
FIRST = st.normalize_case(TC)["skills"][0]


def _drop_last(table):
    cols, rows, outs = table
    return cols, rows[:-1], outs[:-1]


def test_a_correction_fixes_the_skill_then_it_locks():
    text = FIRST["corrections"]["rows_missing"]
    rec, fake = _drive(TC, Fake(TC, broken={FIRST["ref"]: (_drop_last, text)}))
    assert rec["outcome"] == "pass"
    said = [b["message"] for k, b in fake.calls if k == "chat"]
    assert said == [text] and rec["content_turns"] == 2
    assert rec["skills"][FIRST["ref"]]["corrections"] == 1
    assert rec["first_try"] == len(st.normalize_case(TC)["skills"]) - 1


def test_correction_then_fallback_then_script_exhausted():
    rec, fake = _drive(TC, Fake(TC, broken={FIRST["ref"]: (_drop_last, "never said")}))
    said = [b["message"] for k, b in fake.calls if k == "chat"]
    assert said == [FIRST["corrections"]["rows_missing"], FIRST["fallback"]]
    assert rec["outcome"] == "fail" and rec["fail_reason"] == "script_exhausted"
    assert rec["skills"][FIRST["ref"]]["fallback"] == 1
    assert not score.exam_passed(rec)[0]


def test_an_unknown_skill_is_removed_and_a_missing_one_is_added():
    ref = st.normalize_case(TC)["skills"][-1]["ref"]
    rec, fake = _drive(TC, Fake(TC, extra=True, missing=(ref,)))
    assert rec["outcome"] == "pass", rec["fail_reason"]
    added = next(a["text"] for a in TC["add_missing"] if a["ref"] == ref)
    assert [b["message"] for k, b in fake.calls if k == "chat"] == [st.REMOVE_TEXT, added]


def test_heldout_add_missing_without_ref_matches_by_kind():
    case = next(c for c in HELD if c["id"] == "hv3-04")
    rec, fake = _drive(case, Fake(case, missing=("C",)))
    assert rec["outcome"] == "pass", rec["fail_reason"]
    assert [b["message"] for k, b in fake.calls if k == "chat"] == [case["add_missing"][0]["text"]]


def test_wrong_tim_wiring_is_answered_with_the_sentence_in_system_letters():
    rec, fake = _drive(TC, Fake(TC, tim_wrong=True))
    assert rec["outcome"] == "pass"
    said = [b["text"] for k, b in fake.calls if k == "wiring"]
    letters = fake._letters()
    assert said == [st.re.sub(r"\{([A-Z0-9]+)\}", lambda m: letters[m.group(1)], TC["wiring"])]
    assert "{" not in said[0] and said[0] != TC["wiring"]


def test_exam_fallback_once_then_pass_or_exhausted():
    rec, fake = _drive(TC, Fake(TC, exam_fails=1))
    assert rec["outcome"] == "pass" and [e["result"] for e in rec["exams"]] == ["fail", "pass"]
    assert [b["message"] for k, b in fake.calls if k == "chat"] == [TC["exam_fallback"]]
    rec, _ = _drive(TC, Fake(TC, exam_fails=5, exam_fix=False))
    assert rec["outcome"] == "fail" and rec["fail_reason"] == "script_exhausted"
    assert rec["fail_detail"].startswith("exam")


def test_pending_route_is_answered_with_the_skill_meant_or_fails_by_name():
    text = FIRST["corrections"]["rows_missing"]
    broken = {FIRST["ref"]: (_drop_last, text)}
    rec, fake = _drive(TC, Fake(TC, broken=broken, route="ok"))
    assert rec["outcome"] == "pass", rec["fail_reason"]
    routed = [b["message"] for k, b in fake.calls if k == "route"]
    assert len(routed) == 1 and rec["clicks"]["route"] == 1 and rec["content_turns"] == 2
    rec, _ = _drive(TC, Fake(TC, broken=broken, route="other"))
    assert rec["fail_reason"] == "ROUTE_UNRESOLVED"


# ── named refusals and harness stops ────────────────────────────────────────


def test_named_refusal_fails_by_name():
    rec, _ = _drive(TC, Fake(TC, refuse={"lock": "LOCKED_ELEMENT_TOUCHED"}))
    assert rec["outcome"] == "fail" and rec["fail_reason"] == "LOCKED_ELEMENT_TOUCHED"


def test_click_loop_stops_with_no_progress():
    ticks = iter(range(100_000))  # without the guard this aborts instead of hanging
    rec, _ = _drive(TC, Fake(TC, lock_ignored=True), safety_s=300, clock=lambda: next(ticks))
    assert rec["fail_reason"] == "NO_PROGRESS"


def test_safety_stop_aborts():
    ticks = iter(range(0, 10_000, 100))
    rec, _ = _drive(TC, safety_s=250, clock=lambda: next(ticks))
    assert rec["status"] == "aborted" and rec["fail_reason"] == "aborted"
    assert rec["outcome"] == "fail"


# ── contract: Portal view only, never the Process IR ────────────────────────


class Spy(dict):
    """A loop view that records every key the student reads (nested)."""

    def __init__(self, data: dict, seen: set):
        super().__init__({k: Spy.wrap(v, seen) for k, v in data.items()})
        self._seen = seen

    @staticmethod
    def wrap(v, seen):
        if isinstance(v, dict):
            return Spy(v, seen)
        if isinstance(v, list):
            return [Spy.wrap(x, seen) for x in v]
        return v

    def __getitem__(self, k):
        self._seen.add(k)
        return super().__getitem__(k)

    def get(self, k, default=None):
        self._seen.add(k)
        return super().get(k, default)

    def __contains__(self, k):
        self._seen.add(k)
        return super().__contains__(k)


def _schema_keys(node: Any) -> set[str]:
    out: set[str] = set()
    if isinstance(node, dict):
        out |= set((node.get("properties") or {}).keys())
        for v in node.values():
            out |= _schema_keys(v)
    elif isinstance(node, list):
        for v in node:
            out |= _schema_keys(v)
    return out


def test_student_reads_only_portal_keys_and_never_the_process_ir():
    seen: set = set()
    poison = {"process_ir": {"ir": {"steps": []}}, "ir": {}, "patches": []}
    rec, _ = _drive(TC, Fake(TC, extra=True, tim_wrong=True, exam_fails=1),
                    wrap=lambda v: Spy({**v, **poison}, seen))
    assert rec["outcome"] == "pass"
    assert seen <= st.PORTAL_KEYS, seen - st.PORTAL_KEYS
    question = json.loads((SCHEMAS / "process-ir.schema.json").read_text(encoding="utf-8"))[
        "$defs"]["ProcessIrQuestion"]  # the one IR def the loop view embeds (SkillView.question)
    assert st.PORTAL_KEYS <= _schema_keys(LOOP_SCHEMA) | _schema_keys(question)
    assert not {"process_ir", "ir", "patches"} & (seen | st.PORTAL_KEYS)
    tree = ast.parse(Path(st.__file__).read_text(encoding="utf-8"))
    imported = {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert not any("process_ir" in m for m in imported)
    src = inspect.getsource(run.HttpLesson)  # the doors: the lesson view, never the session
    assert '"GET", f"/teach/{self.sid}/lesson"' in src and src.count('"GET"') == 1


def test_element_ids_are_opaque_addresses():
    logs = []
    for prefix in ("e", "zz_internal"):
        rec, _ = _drive(TC, Fake(TC, prefix=prefix, extra=True, exam_fails=1))
        logs.append([(x["do"], x["letter"], x["tag"]) for x in rec["log"]])
    assert logs[0] == logs[1]


# ── the runner's v3 path over HTTP (record ↔ scorer boundary) ───────────────


def test_runner_v3_drives_the_lesson_doors_and_scores_as_pass():
    case = next(c for c in HELD if c["id"] == "hv3-04")
    fake, calls = Fake(case), []

    async def handler(request: httpx.Request) -> httpx.Response:
        path, method = request.url.path.removeprefix("/api"), request.method
        calls.append((method, path))
        if path == "/auth/login":
            return httpx.Response(200, json={"access_token": "t"})
        if path == "/teach/from-requirement":
            return httpx.Response(200, json={"data": {"session_id": "s1"}})
        if path.startswith("/v2/setup/"):
            return httpx.Response(200, json={"data": {}})
        if path == "/teach/s1" and method == "GET":
            return httpx.Response(200, json={"data": {"analyze_status": "analyzed"}})
        if path == "/teach/s1/propose":
            return httpx.Response(200, json={"data": {}})
        if path == "/uploads":
            return httpx.Response(200, json={"upload_id": "up_1"})
        if path == "/teach/s1/lesson":
            return httpx.Response(200, json={"data": fake.view()})
        if path == "/teach/s1/chat":
            body = json.loads(request.content)
            await fake.act(st.Action("chat", body=body))
            return httpx.Response(200, text="event: done\ndata: {}\n\n")
        tail = path.removeprefix("/teach/s1/lesson/").split("/")
        kind = {"next": "next", "wiring": "wiring", "exam": "exam"}.get(tail[0])
        if tail[0] == "skills":
            kind, element = tail[2], tail[1]
        else:
            element = None
            if tail == ["wiring", "confirm"]:
                kind = "wiring_confirm"
        body = json.loads(request.content or b"{}")
        if kind == "wiring" and body.get("text") is None:
            kind = "wiring_propose"
        status, out = await fake.act(st.Action(kind, element, body))
        return httpx.Response(status, json=out)

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            client = run.TeachClient(http, "https://h/api", "u", "p")
            return await run.run_case(client, case, analyze_timeout=5, poll=0, protocol="v3")

    rec = json.loads(json.dumps(asyncio.run(go()), default=str))  # as in results.jsonl
    assert rec["protocol"] == "v3" and rec["outcome"] == "pass", rec.get("fail_reason")
    assert ("GET", "/teach/s1") in calls  # analyze wait only (session start, as v2)
    lesson = [p for m, p in calls if p.startswith("/teach/s1/lesson")]
    assert lesson and ("POST", "/uploads") in calls
    assert score.score_case_v3(case, rec)["pass"]
