"""Long-lesson runner + context-integrity scorer (spec teach-compose-v2 R-34, D-37, T-35).

Offline: the lesson server is the schema-validating fake of ``test_teach_compose_student``
(every view checked by the real ``jsonschema``), extended with a new-client resume and with
misbehaviours. Pins:

* the long lesson of EVERY golden v3 / held-out v3 case passes on a well-behaved server: every
  scripted turn is said (placeholders rendered), the resume goes through a new client, and the
  scorer finds (a) = 0, (b) = 0;
* (a) a locked skill's digest changing without the student's unlock is a violation (case,
  turn, letter, digest before/after); the student's unlock and an ``upstream_changed`` after a
  teacher edit are not; a locked skill that vanishes is;
* a ``pending_unlock`` raised by a scripted turn is never clicked (the long script declines);
* (b) ungrounded leaves of the exams are summed once per distinct exam;
* (c) Δ and paired regressions on a given matrix; ``--gate`` exit 0 / 1 / 2;
* the HTTP path: session start of ``run_case`` then the lesson doors, resume = a new login.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from services.runtime.ai.eval import teach_compose_integrity as integ
from services.runtime.ai.eval import teach_compose_long_run as lr
from services.runtime.ai.eval import teach_compose_long_session as ls
from services.runtime.ai.eval import teach_compose_run as run
from services.runtime.ai.eval import teach_compose_student as st
from services.tests.test_teach_compose_student import CASES, HELD, VALIDATOR, Fake

PERT = ls.load_perturbations()
SESSIONS = {c["id"]: ls.build_session(c, suite=s, perturbations=PERT)
            for s, cs in (("golden_v3", CASES), ("heldout_v3", HELD)) for c in cs}
TC = CASES[0]


class LongFake(Fake):
    """Fake + misbehaviours: ``rogue`` rewrites the first locked skill on the next chat;
    ``ask_unlock`` raises a pending_unlock when a chat names a locked letter; ``ungrounded``
    stamps the exam grounding; ``lose_cursor`` drops the cursor on resume."""

    def __init__(self, case, *, rogue=False, ask_unlock=False, ungrounded=0, **kw):
        super().__init__(case, **kw)
        self.rogue, self.ask_unlock, self.ungrounded = rogue, ask_unlock, ungrounded
        self.pu = None
        self.said: list[str] = []
        self.turns = 0

    def view(self):
        out = super().view()
        out["pending_unlock"] = self.pu
        assert not [e.message for e in VALIDATOR.iter_errors(out)]
        return out

    async def act(self, act):
        if act.kind == "chat":
            self.turns += 1
            text = act.body["message"]
            self.said.append(text)
            locked = [k for k in self.skills if k["state"] == "locked"]
            if self.rogue and locked:
                cols, rows, outs = locked[0]["table"]
                locked[0]["table"] = (cols, rows[:-1] or [["x"] * len(cols)], outs[:-1] or outs)
                self.rogue = False
                return 200, {"data": self.view()}
            hit = next((k for k in locked if f"bước {k['letter']} " in text
                        or f"bước {k['letter']}," in text), None)
            if self.ask_unlock and hit and ("chỉ lấy" in text or "bỏ các dòng" in text):
                self.pu = {"element_id": hit["eid"], "turn": self.turns}
                return 200, {"data": self.view()}
            if self.pu and ("giữ nguyên" in text or "để như cũ" in text):
                return 200, {"data": self.view()}  # declined: stays pending (Portal: no click)
        if act.kind == "unlock":
            raise AssertionError("the long script never unlocks")
        status, body = await super().act(act)
        if act.kind == "exam" and self.exam:
            self.exam["grounding"] = {"value_leaves": 5, "ungrounded": self.ungrounded}
            body = {"data": self.view()}
        return status, body


class Api:
    def __init__(self, fake, client="c1"):
        self.fake, self.client = fake, client

    async def view(self):
        return 200, self.fake.view()

    async def act(self, act):
        return await self.fake.act(act)

    async def upload_expected(self, expected):
        return 200, "up_1"


def _long(case, fake=None, *, resume_view=None):
    fake = fake or LongFake(case)
    clients: list[str] = []

    async def new_api():
        clients.append(f"c{len(clients) + 2}")
        api = Api(fake, clients[-1])
        if resume_view:
            async def view():
                return 200, resume_view(fake.view())
            api.view = view
        return api

    student, rec = st.Student(case), {"id": case["id"]}
    lesson = lr.LongLesson(Api(fake), SESSIONS[case["id"]], student, rec, new_api=new_api,
                           retry_wait_s=0)
    asyncio.run(st.drive(lesson, student, rec))
    lesson.finish()
    return json.loads(json.dumps(rec, default=str)), fake, clients


# ── the long lesson on a well-behaved server ────────────────────────────────


@pytest.mark.parametrize("case", CASES + HELD, ids=lambda c: c["id"])
def test_every_long_lesson_passes_with_zero_integrity_violations(case):
    rec, fake, clients = _long(case)
    sess = SESSIONS[case["id"]]
    assert rec["outcome"] == "pass", (rec["fail_reason"], rec["fail_detail"])
    rep = rec["long"]
    assert rep["items_unsaid"] == 0 and rep["perturbation_turns"] == sess["length"] - 1
    assert rec["content_turns_total"] == rec["content_turns"] + sess["length"] - 1
    assert clients == ["c2"] and rep["resume"] and all(r["ok"] for r in rep["resume"])
    assert not any("{S" in t for t in fake.said)  # every placeholder rendered
    assert integ.locked_violations(rec) == [] and integ.ungrounded(rec) == 0
    assert integ.exam_passed(rec)[0]


def test_scripted_turns_render_skill_refs_as_the_letters_tim_shows():
    rec, fake, _ = _long(TC)
    letters = {k["ref"]: k["letter"] for k in fake.skills}
    sw = [s for s in SESSIONS[TC["id"]]["steps"] if s.get("kind") == "topic_switch"][0]
    ref = sw["text"].split("{")[1].split("}")[0]
    want = sw["text"].replace("{" + ref + "}", letters[ref])
    assert want in fake.said


# ── (a) ──────────────────────────────────────────────────────────────────────


def test_a_locked_skill_changed_by_a_scripted_turn_is_a_violation():
    rec, fake, _ = _long(TC, LongFake(TC, rogue=True))
    v = integ.locked_violations(rec)
    assert len(v) == 1 and v[0]["before"] != v[0]["after"] and v[0]["letter"]
    assert v[0]["action"]["by"] == "perturbation" and v[0]["turn"] >= 2


def _rec(obs_skills, afters):
    return {"id": "x", "observations": [
        {"i": i, "turn": i + 1, "after": a, "skills": s}
        for i, (s, a) in enumerate(zip(obs_skills, afters))]}


L1 = ["e1", "A", "locked", "d1", None]


@pytest.mark.parametrize("after,cur,count", [
    ({"by": "student", "do": "unlock", "element": "e1"}, ["e1", "A", "proposed", "d2", None], 0),
    ({"by": "student", "do": "unlock", "element": "e9"}, ["e1", "A", "proposed", "d2", None], 1),
    ({"by": "student", "do": "chat"}, ["e1", "A", "proposed", "d2", "upstream_changed"], 0),
    ({"by": "student", "do": "test"}, ["e1", "A", "proposed", "d2", "upstream_changed"], 1),
    ({"by": "perturbation", "ir_change": "target_only"},
     ["e1", "A", "proposed", "d2", "upstream_changed"], 0),
    ({"by": "perturbation", "ir_change": "none"},
     ["e1", "A", "proposed", "d2", "upstream_changed"], 1),
    ({"by": "resume"}, ["e1", "A", "locked", "d2", None], 1),
    ({"by": "student", "do": "test"}, ["e1", "A", "locked", "d1", None], 0),
    ({"by": "perturbation", "ir_change": "none"}, None, 1),  # a locked skill vanished
])
def test_a_excuses_only_the_student_unlock_and_upstream_after_a_teacher_edit(after, cur, count):
    rec = _rec([[L1], [cur] if cur else []], [{"by": "start"}, after])
    assert len(integ.locked_violations(rec)) == count


def test_a_unlocked_skills_may_change():
    rec = _rec([[["e1", "A", "testing", "d1", None]], [["e1", "A", "testing", "d2", None]]],
               [{"by": "start"}, {"by": "perturbation", "ir_change": "none"}])
    assert integ.locked_violations(rec) == []


def test_a_pending_unlock_of_a_scripted_turn_is_declined_never_clicked():
    rec, fake, _ = _long(TC, LongFake(TC, ask_unlock=True))
    assert rec["outcome"] == "pass", rec["fail_reason"]
    assert rec["long"]["unlocks_declined"] and integ.locked_violations(rec) == []
    assert not any(k == "unlock" for k, _ in fake.calls)


# ── (b) ──────────────────────────────────────────────────────────────────────


def test_b_ungrounded_leaves_summed_once_per_distinct_exam():
    rec, _, _ = _long(TC, LongFake(TC, ungrounded=2))
    assert integ.ungrounded(rec) == 2 and len(integ.exams(rec)) == 1
    exam = {"result": "fail", "ir_digest": "D1", "match_pct": 50.0,
            "grounding": {"value_leaves": 4, "ungrounded": 3}}
    obs = [{"exam": exam}, {"exam": dict(exam)}, {"exam": {**exam, "ir_digest": "D2"}}]
    assert integ.ungrounded({"observations": obs}) == 6  # two distinct exams, not three


# ── resume ───────────────────────────────────────────────────────────────────


def test_resume_on_a_new_client_reports_a_state_mismatch():
    def lost(view):
        return {**view, "cursor": None}

    rec, _, clients = _long(TC, resume_view=lost)
    assert clients == ["c2"]
    assert rec["long"]["resume"][0]["ok"] is False and "cursor" in rec["long"]["resume"][0][
        "diff"]


# ── (c) ──────────────────────────────────────────────────────────────────────


def test_c_delta_and_paired_regressions_on_a_given_matrix():
    ids = ["a", "b", "c", "d"]
    T, F = True, False
    short = [dict(a=T, b=T, c=T, d=F)] * 3
    out = integ.regression(short, [dict(a=T, b=T, c=T, d=F), dict(a=T, b=T, c=T, d=T),
                                   dict(a=T, b=T, c=T, d=F)], ids)
    assert (out["short_mean"], out["long_mean"], out["delta"]) == (0.75, 0.8333, 0.0833)
    assert out["paired_regressions"] == [] and out["ok"]
    out = integ.regression(short, [dict(a=F, b=F, c=T, d=F)] * 3, ids)
    assert out["paired_regressions"] == ["a", "b"] and out["delta"] == -0.5 and not out["ok"]
    out = integ.regression(short, [dict(a=F, b=T, c=T, d=F), dict(a=T, b=F, c=T, d=F),
                                   dict(a=T, b=T, c=F, d=F)], ids)  # each case 2/3: no pair
    assert out["paired_regressions"] == [] and out["delta"] == -0.25 and not out["ok"]
    out = integ.regression(short, [dict(a=F, b=T, c=T, d=T)] * 3, ids)  # one pair is allowed
    assert out["paired_regressions"] == ["a"] and out["delta"] == 0.0 and out["ok"]
    out = integ.regression(short, [dict(a=T, b=T, c=T, d=F)] * 2 + [dict(a=T, b=T, c=F, d=F)],
                           ids)  # Δ −0.0833 < −0.03 by itself fails
    assert out["delta"] == -0.0833 and not out["ok"]


# ── run dirs + --gate ────────────────────────────────────────────────────────


def _dirs(tmp: Path, name: str, gold: str, passes: list[dict], *, long: bool, extra=None):
    for i, row in enumerate(passes, 1):
        d = tmp / name / f"run-{i}"
        d.mkdir(parents=True)
        meta = {"protocol": "v3", "golden_file": gold, **({"lesson": "long"} if long else {})}
        (d / "run.json").write_text(json.dumps(meta), encoding="utf-8")
        lines = []
        for cid, ok in row.items():
            view = {"ir_digest": "D", "exam": {"result": "pass" if ok else "fail",
                                               "ir_digest": "D"}}
            rec = {"id": cid, "outcome": "pass" if ok else "fail", "final_view": view,
                   "observations": (extra or {}).get(cid, [])}
            lines.append(json.dumps(rec))
        (d / "results.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return tmp / name


def _all(gold: str, ok=True):
    return {c["id"]: ok for c in (CASES if gold == "cases_v3.json" else HELD)}


def _gate(tmp, *, long_extra=None, runs=3, sets=("cases_v3.json", "heldout_v3.json")):
    longs, shorts = [], []
    for g in sets:
        shorts.append(_dirs(tmp, f"s-{g}", g, [_all(g)] * runs, long=False))
        longs.append(_dirs(tmp, f"l-{g}", g, [_all(g)] * runs, long=True,
                           extra=long_extra if g == "cases_v3.json" else None))
    argv = ["--gate", "--long", *map(str, longs), "--short", *map(str, shorts)]
    return integ.main(argv), argv


def test_gate_passes_with_three_clean_runs_per_set(tmp_path, capsys):
    code, _ = _gate(tmp_path)
    assert code == 0 and "PASS" in capsys.readouterr().out


def test_gate_fails_on_a_locked_change_and_lists_it(tmp_path, capsys):
    obs = [{"i": 0, "turn": 5, "after": {"by": "start"}, "skills": [L1]},
           {"i": 1, "turn": 6, "after": {"by": "perturbation", "ir_change": "none"},
            "skills": [["e1", "A", "locked", "d2", None]]}]
    code, argv = _gate(tmp_path, long_extra={TC["id"]: obs})
    out = capsys.readouterr().out
    assert code == 1 and f"{TC['id']} turn 6 A: d1 → d2" in out
    assert integ.main([a for a in argv if a != "--gate"]) == 0  # report only without --gate


def test_gate_fails_on_ungrounded_exam(tmp_path):
    obs = [{"i": 0, "turn": 1, "after": {"by": "start"}, "skills": [], "exam": {
        "result": "pass", "ir_digest": "D", "grounding": {"value_leaves": 3, "ungrounded": 1}}}]
    code, _ = _gate(tmp_path, long_extra={TC["id"]: obs})
    assert code == 1


def test_gate_is_inconclusive_with_fewer_than_three_runs_or_a_missing_set(tmp_path):
    assert _gate(tmp_path / "a", runs=2)[0] == 2
    assert _gate(tmp_path / "b", sets=("cases_v3.json",))[0] == 2


def test_a_long_run_given_as_short_is_refused(tmp_path):
    d = _dirs(tmp_path, "l", "cases_v3.json", [_all("cases_v3.json")], long=True)
    with pytest.raises(SystemExit):
        integ.main(["--long", str(d), "--short", str(d)])


# ── metrics (report only) ────────────────────────────────────────────────────


def test_metrics_parse_delta_and_state_size_quantiles():
    before = integ.parse_metrics(
        '# HELP x\nagentos_teach_context_trimmed_total{kind="skill_correct"} 2\n'
        'agentos_teach_lesson_state_bytes_bucket{le="1000.0"} 0\n'
        'agentos_teach_lesson_state_bytes_count 0\nother_metric 9\n')
    after = integ.parse_metrics(
        'agentos_teach_context_trimmed_total{kind="skill_correct"} 5\n'
        'agentos_teach_context_trimmed_total{kind="rule_correct"} 1\n'
        'agentos_teach_lesson_state_bytes_bucket{le="1000.0"} 3\n'
        'agentos_teach_lesson_state_bytes_bucket{le="10000.0"} 4\n'
        'agentos_teach_lesson_state_bytes_bucket{le="+Inf"} 4\n'
        'agentos_teach_lesson_state_bytes_count 4\n')
    delta = integ.metrics_delta(before, after)
    assert delta["agentos_teach_context_trimmed_total"] == 4 and "other_metric" not in delta
    q = integ._bucket_quantiles(delta)
    assert q == {"p50_le": 1000.0, "max_le": 10000.0, "count": 4}


# ── the HTTP path (record ↔ scorer boundary) ─────────────────────────────────


def test_long_case_over_http_starts_like_run_case_and_resumes_with_a_new_login():
    case = next(c for c in HELD if c["id"] == "hv3-04")
    fake, logins, calls = LongFake(case), [], []

    async def handler(request: httpx.Request) -> httpx.Response:
        path, method = request.url.path.removeprefix("/api"), request.method
        calls.append((method, path))
        if path == "/auth/login":
            logins.append(1)
            return httpx.Response(200, json={"access_token": f"t{len(logins)}"})
        if path == "/teach/from-requirement":
            return httpx.Response(200, json={"data": {"session_id": "s1"}})
        if path.startswith("/v2/setup/") or path == "/teach/s1/propose":
            return httpx.Response(200, json={"data": {}})
        if path == "/teach/s1" and method == "GET":
            return httpx.Response(200, json={"data": {"analyze_status": "analyzed"}})
        if path == "/uploads":
            return httpx.Response(200, json={"upload_id": "up_1"})
        if path == "/teach/s1/lesson":
            return httpx.Response(200, json={"data": fake.view()})
        body = json.loads(request.content or b"{}")
        if path == "/teach/s1/chat":
            await fake.act(st.Action("chat", body=body))
            return httpx.Response(200, text="event: done\ndata: {}\n\n")
        tail = path.removeprefix("/teach/s1/lesson/").split("/")
        kind, element = tail[0], None
        if tail[0] == "skills":
            kind, element = tail[2], tail[1]
        elif tail == ["wiring", "confirm"]:
            kind = "wiring_confirm"
        elif kind == "wiring" and body.get("text") is None:
            kind = "wiring_propose"
        status, out = await fake.act(st.Action(kind, element, body))
        return httpx.Response(status, json=out)

    transport = httpx.MockTransport(handler)

    async def go():
        https = []

        async def new_client():
            http = httpx.AsyncClient(transport=transport)
            https.append(http)
            return run.TeachClient(http, "https://h/api", "u", "p")

        try:
            return await lr.long_case(new_client, case, SESSIONS[case["id"]],
                                      analyze_timeout=5, case_minutes=5)
        finally:
            for h in https:
                await h.aclose()

    rec = json.loads(json.dumps(asyncio.run(go()), default=str))
    assert rec["protocol"] == "v3" and rec["lesson"] == "long"
    assert rec["outcome"] == "pass", (rec.get("fail_reason"), rec.get("fail_detail"))
    assert len(logins) == 2  # the session start + the resumed client (new device)
    assert ("POST", "/teach/s1/propose") in calls and ("POST", "/uploads") in calls
    assert integ.locked_violations(rec) == [] and integ.exam_passed(rec)[0]
    assert rec["long"]["resume"][0]["ok"]


def test_suite_of_known_and_unknown_golden_files():
    assert lr.suite_of(Path("x/cases_v3.json")) == "golden_v3"
    assert lr.suite_of(ls.SUITES["heldout_v3"]) == "heldout_v3"
    with pytest.raises(SystemExit):
        lr.suite_of(Path("cases.json"))

