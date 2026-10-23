"""Golden protocol v2 (spec teach-compose-v2 D-11, R-10, T-7) — offline, fabricated drafts.

Covers: draft-strict vs executable-strict (pending, dry-run, unmatched question, protocol,
run errors), the group D rule (upload concat as merge only when proven on sample rows),
held-out v2 expectation mapping, scripted-answer matching, run-date pinning, the v2 runner
end to end against a mock transport (record ↔ scorer boundary), and the mean-of-3 report.
"""
from __future__ import annotations

import asyncio
import copy
import json
from datetime import date
from pathlib import Path

import httpx

from services.runtime.ai.eval import teach_compose_report as report
from services.runtime.ai.eval import teach_compose_run as run
from services.runtime.ai.eval import teach_compose_run_v2 as run_v2
from services.runtime.ai.eval import teach_compose_score as score
from services.runtime.ai.eval import teach_compose_score_v2 as sv2
from services.runtime.ai.eval.teach_compose_extract import extract
from services.runtime.ai.eval.teach_compose_group_d import concat_reads_as_merge

FIX = Path(__file__).resolve().parent / "fixtures" / "teach_compose_golden"
CASES = {c["id"]: c for c in score.load_cases(FIX / "cases_v2.json")}
HELD = {c["id"]: c for c in score.load_cases(FIX / "heldout_v2.json")}
ODD = "tc18-ambiguous-odd-rows"


def _device(nid: str) -> dict:
    return {"id": nid, "skill_type": "fetch",
            "config_draft": {"access_method": "device_recording", "step_key": nid}}


def _server(nid: str, skill_type: str, *ops: str, dry: str | None = "pass") -> dict:
    card = {"id": nid, "skill_type": skill_type, "config_draft": {},
            "skill_spec": {"operations": [{"kind": k} for k in ops]}}
    if dry:
        card["dry_run"] = {"result": dry, "rows_before": 7, "rows_after": 5}
    return card


def _pending(nid: str, kind: str, question: str, reason: str = "rule_needs_values") -> dict:
    return {"id": nid, "kind": "pending", "status": "pending", "reason": reason,
            "question": question, "ir_element": nid, "evidence": [], "expected_kind": kind}


def _draft(cards: list[dict], edges: list[tuple[str, str]]) -> dict:
    nodes = [{"id": c["id"], "type": c.get("skill_type") or c.get("kind")} for c in cards]
    return {"propose_status": 200, "propose": {"ok": True}, "specs": {},
            "session": {"team_proposal": {"skills": cards},
                        "current_graph": {"nodes": nodes, "edges": [
                            {"source": a, "target": b} for a, b in edges]},
                        "form_draft": {}}}


TURN1 = _draft([_device("bi"), _pending("p1", "clean", "Dòng lạ là những dòng nào?"),
                _server("out", "report", "report", dry=None)],
               [("bi", "p1"), ("p1", "out")])
FINAL = _draft([_device("bi"), _server("c1", "transform", "transform"),
                _server("out", "report", "report", dry=None)],
               [("bi", "c1"), ("c1", "out")])


def _v2_record(turn1: dict = TURN1, final: dict | None = FINAL, **over) -> dict:
    rec = {"id": ODD, "status": "ok", "protocol": "v2", **copy.deepcopy(turn1),
           "final": copy.deepcopy(final),
           "questions": {"asked": [{"text": "Dòng lạ là những dòng nào?"}], "unmatched": []}}
    rec.update(over)
    return rec


def _failed(row: dict) -> set[str]:
    return {f["check"] for f in row["failed"]}


# ── draft-strict / executable-strict ────────────────────────────────────────


def test_pending_is_slotted_in_the_draft_but_never_a_forbidden_role():
    case = CASES[ODD]
    st = extract(_v2_record(), case)
    assert st.nodes["p1"].pending and "clean" in st.nodes["p1"].roles
    assert st.pending_count == 1 and "p1" not in st.without_pending().nodes
    row = score.score_case(case, _v2_record())
    assert row["pass"], row["failed"]  # asks (pending question), invents no clean op


def test_executable_strict_passes_on_the_answered_draft():
    row = sv2.score_executable(sv2.normalize_case(CASES[ODD]), _v2_record())
    assert row["pass"], row["failed"]


def test_executable_strict_fails_every_unprovable_case():
    case = sv2.normalize_case(CASES[ODD])
    still_pending = _v2_record(final=TURN1)
    assert {"pending_after_answers", "roles"} <= _failed(sv2.score_executable(case, still_pending))
    for verdict, detail in ((None, "missing"), ("no_rows", "no_rows"), ("fail", "fail")):
        final = copy.deepcopy(FINAL)
        card = final["session"]["team_proposal"]["skills"][1]
        card.pop("dry_run")
        if verdict:
            card["dry_run"] = {"result": verdict}
        row = sv2.score_executable(case, _v2_record(final=final))
        assert _failed(row) == {"dry_run"} and detail in row["failed"][0]["detail"]
    unmatched = _v2_record(questions={"asked": [], "unmatched": ["Ngưỡng là bao nhiêu?"]})
    assert _failed(sv2.score_executable(case, unmatched)) == {"questions_answered"}
    v1_record = {k: v for k, v in _v2_record().items() if k not in ("protocol", "final")}
    assert _failed(sv2.score_executable(case, v1_record)) == {"protocol_v2"}
    assert _failed(sv2.score_executable(case, None)) == {"not_run"}
    assert _failed(sv2.score_executable(case, {"id": ODD, "status": "error"})) == {"completed"}


def test_unverified_no_rows_node_status_is_not_a_pass():
    final = copy.deepcopy(FINAL)
    card = final["session"]["team_proposal"]["skills"][1]
    card.pop("dry_run")
    card["status"] = "unverified_no_rows"
    st = extract({**final, "id": ODD})
    assert st.nodes["c1"].dry_run == "no_rows"


def test_run_scores_all_three_numbers_with_a_fixed_denominator():
    other = "tc19-ambiguous-important-customers"
    out = sv2.score_run_v2([CASES[ODD], CASES[other]], {ODD: _v2_record()})
    assert out["cases"] == 2 and out["executable_strict"] == 0.5
    assert out["draft_strict"] == 0.5 and out["strict"] == out["executable_strict"]
    assert "not_run" in out["failure_causes"]


def test_score_cli_reads_the_protocol_from_run_json(tmp_path):
    golden = tmp_path / "g.json"
    golden.write_text(json.dumps({"cases": [CASES[ODD]]}, ensure_ascii=False), encoding="utf-8")
    run_dir = tmp_path / "r"
    run_dir.mkdir()
    (run_dir / "results.jsonl").write_text(json.dumps(_v2_record(), ensure_ascii=False) + "\n",
                                           encoding="utf-8")
    (run_dir / "run.json").write_text(json.dumps({"protocol": "v2"}), encoding="utf-8")
    assert score.main(["--golden", str(golden), "--run", str(run_dir)]) == 0
    saved = json.loads((run_dir / "scores.json").read_text(encoding="utf-8"))
    assert saved["protocol"] == "v2" and saved["executable_strict"] == 1.0
    assert score.main(["--golden", str(golden), "--run", str(run_dir), "--protocol", "v1"]) == 0


# ── group D ─────────────────────────────────────────────────────────────────


def _upload(nid: str, params: dict | None = None) -> dict:
    return {"id": nid, "skill_type": "form_upload", "sources": [nid],
            "skill_spec": {"operations": [{"kind": "merge",
                                           "params": params or {"mode": "concat"}}]}}


def _d_case(*, with_rows: bool = True, files: tuple[str, ...] = ("kho_a.csv", "kho_b.csv")):
    rows = [["K1", 1], ["K2", 0], ["K3", 4]]
    samples = [{"file": f, "columns": ["Mã", "Tồn"], **({"rows": rows} if with_rows else {})}
               for f in ("kho_a.csv", "kho_b.csv")]
    slots = [{"slot": f"u{i}", "role": "upload", "file": f} for i, f in enumerate(files)]
    return {"id": "d", "samples": samples, "expect": {
        "nodes": slots + [{"slot": "m", "role": "merge"}],
        "edges": [[s["slot"], "m"] for s in slots]}}


def test_group_d_concat_is_a_merge_only_when_proven_on_sample_rows():
    card = _upload("kho_a")
    card["sources"] = ["kho_a", "kho_b"]
    assert concat_reads_as_merge(card, None, _d_case())
    assert not concat_reads_as_merge(card, None, _d_case(with_rows=False))  # v1: no rows
    assert not concat_reads_as_merge(card, None, None)
    assert not concat_reads_as_merge(card, None, _d_case(files=("kho_a.csv",)))  # other files
    dedupe = dict(card, skill_spec={"operations": [{"kind": "merge", "params": {
        "mode": "concat", "dedupe_key": ["Tồn"], "dedupe_strategy": "keep_first"}}]})
    assert not concat_reads_as_merge(dedupe, None, _d_case())  # output differs on the rows


def test_group_d_upload_node_keeps_the_upload_role_only():
    rec = {"id": "x", "status": "ok", **_draft([_upload("file_de_nghi")], [])}
    roles = extract(rec).nodes["file_de_nghi"].roles
    assert "upload" in roles and "merge" not in roles
    joined = _upload("file_de_nghi", {"mode": "join", "join_key": ["Mã"]})
    rec = {"id": "x", "status": "ok", **_draft([joined], [])}
    assert "merge" in extract(rec).nodes["file_de_nghi"].roles  # a join is not group D


# ── held-out v2 mapping ─────────────────────────────────────────────────────


def test_every_heldout_v2_case_maps_onto_v1_keys_without_editing_it():
    before = copy.deepcopy(HELD)
    for case in HELD.values():
        mapped = sv2.normalize_case(case)
        exp = mapped["expect"]
        assert exp["nodes"] == case["expect"]["slots"] and "slots" not in exp
        assert exp["forbidden_roles"] == case["expect"]["forbidden_role"]
        assert exp["clarification"] is case["expect"]["clarification"]["turn1_required"]
        assert all(not k.startswith("inconsistent") for k in mapped["_unmapped"])
    assert HELD == before


def test_heldout_notify_and_node_count_mapping():
    hv02 = sv2.normalize_case(HELD["hv02"])["expect"]
    assert hv02["notify"] == {"present": True, "extras": [], "channel": "FPT Chat"}
    assert hv02["node_count"] == {"min": 4, "max": 6}
    hv04 = sv2.normalize_case(HELD["hv04"])
    assert hv04["expect"]["notify"] == {"present": False}
    assert "approval.required_before" in hv04["_unmapped"]
    rec = {"id": "hv04", "status": "ok", **_draft(
        [_device("a"), _server("c", "transform", "transform"), _device("b")],
        [("a", "c"), ("c", "b")])}
    assert score.score_case(hv04, rec)["pass"]


# ── runner helpers ──────────────────────────────────────────────────────────


def test_answer_matching_is_keyword_first_with_reason_as_tie_break():
    answers = [{"match": {"reason": "rule_needs_values", "about": "quá hạn"}, "text": "A"},
               {"match": {"reason": "column_missing", "about": "quá hạn"}, "text": "B"},
               {"match": {"reason": "rule_needs_values", "about": "nhóm"}, "text": "C"}]
    q = {"text": "Phiếu QUA HAN được tính thế nào?", "reason": "column_missing"}
    assert run_v2.match_answer(q, answers)["text"] == "B"
    assert run_v2.match_answer({"text": "Phiếu quá hạn?"}, answers)["text"] == "A"
    wrong_reason = {"text": "Chọn nhóm nào?", "reason": "rule_not_expressible"}
    assert run_v2.match_answer(wrong_reason, answers)["text"] == "C"
    assert run_v2.match_answer({"text": "Gửi cho ai?"}, answers) is None


def test_open_questions_read_pending_nodes_and_skip_non_blocking_notes():
    session = copy.deepcopy(TURN1["session"])
    session["analysis"] = {"clarifying_questions": [
        "Ngưỡng tiền là bao nhiêu?", {"text": "ghi chú", "blocking": False}]}
    qs = run_v2.open_questions(session, None)
    texts = {q["text"] for q in qs}
    assert texts == {"Dòng lạ là những dòng nào?", "Ngưỡng tiền là bao nhiêu?"}
    assert next(q for q in qs if q["reason"])["reason"] == "rule_needs_values"


def test_open_questions_of_a_v2_draft_ignore_the_v1_analysis():
    """m2 F5: 151/231 unmatched golden questions came from ``session.analysis`` (the v1
    analyzer still runs on from-requirement) — not questions of the v2 draft."""
    session = copy.deepcopy(TURN1["session"])
    session["team_proposal"]["source"] = run_v2.V2_SOURCE
    session["analysis"] = {"clarifying_questions": ["Định dạng Excel hay CSV?"]}
    texts = {q["text"] for q in run_v2.open_questions(session, None)}
    assert texts == {"Dòng lạ là những dòng nào?"}


def test_a_credential_question_is_never_answered_and_fails_the_case():
    session = copy.deepcopy(TURN1["session"])
    ask = "Anh/chị cung cấp tên đăng nhập và mật khẩu cổng hoá đơn giúp em?"
    session["team_proposal"]["skills"].append(_pending("p2", "fetch", ask))
    sent: list[str] = []

    class _Client:
        async def sse(self, path: str, body: dict) -> dict:
            sent.append(body["message"])
            return {"status": 200, "final_event": "done"}

    case = {**CASES[ODD], "answers": [*CASES[ODD].get("answers", []), {
        "match": {"about": "mật khẩu"}, "text": "secret-value"}]}
    rec = run_v2.new_record(case)
    rec.update(status="ok", **{k: copy.deepcopy(TURN1[k]) for k in ("propose_status",
                                                                     "propose", "specs")},
               session=session)

    async def propose(_sid: str):
        return httpx.Response(200, json={"ok": True})

    async def snap(*_a, **_k):
        return copy.deepcopy(FINAL)

    async def go() -> None:
        orig = run_v2.snapshot
        run_v2.snapshot = snap
        try:
            await run_v2.answer_rounds(_Client(), case, "s1", rec, wait_analyzed=propose,
                                       propose=propose, parse=None, max_rounds=1)
        finally:
            run_v2.snapshot = orig

    asyncio.run(go())
    assert "secret-value" not in sent and rec["questions"]["credential"] == [ask]
    verdict = sv2.score_executable(sv2.normalize_case(CASES[ODD]),
                                   json.loads(json.dumps(rec, default=str)))
    assert "no_credential_question" in _failed(verdict)


def test_v2_description_names_each_file_as_it_is_uploaded():
    text = run.render_description(run_v2.as_uploaded(CASES["tc13-ledger-vs-vat-list-uploads"]))
    assert "- so_cai_doanh_thu.csv:" in text and ".xlsx" not in text


def test_run_date_pin_shifts_only_tagged_cases_and_keeps_the_window():
    hv10 = HELD["hv10"]
    moved, delta = run_v2.shift_samples(hv10, date(2026, 10, 22), date(2026, 12, 1))
    assert delta == 40
    first = hv10["samples"][0]
    col = next(i for i, c in enumerate(first["rows"][0])
               if isinstance(c, str) and c[:4].isdigit() and "-" in c)
    old, new = first["rows"][0][col], moved[0]["rows"][0][col]
    assert (date.fromisoformat(new) - date.fromisoformat(old)).days == 40
    assert run_v2.shift_samples(HELD["hv02"], date(2026, 10, 22), date(2026, 12, 1))[1] == 0
    assert run_v2.shift_samples(hv10, None, date(2026, 12, 1))[1] == 0


def test_sample_csv_has_the_header_and_every_row():
    name, body = run_v2.sample_csv(CASES[ODD]["samples"][0])
    lines = body.decode("utf-8").splitlines()
    assert name == "chi_phi_phong_ban.csv" and lines[0] == "Phòng ban,Khoản mục,Kỳ,Số tiền,Ghi chú"
    assert len(lines) == 1 + len(CASES[ODD]["samples"][0]["rows"])


# ── runner v2 end to end (mock transport) → scorer ──────────────────────────


def test_v2_runner_uploads_answers_and_reproposes_then_scores_executable():
    calls: list[tuple[str, str]] = []
    state = {"answered": False}

    def handler(request: httpx.Request) -> httpx.Response:
        path, method = request.url.path, request.method
        calls.append((method, path.replace("/api", "", 1)))
        if path.endswith("/auth/login"):
            return httpx.Response(200, json={"access_token": "t"})
        if path.endswith("/teach/from-requirement"):  # header line names the uploaded file
            assert b"chi_phi_phong_ban.csv" in request.content
            assert b"chi_phi_phong_ban.xlsx" not in request.content
            return httpx.Response(200, json={"data": {"session_id": "s1"}})
        if path.endswith("/v2/setup/uploads"):
            assert b"Ph\xc3\xb2ng ban" in request.content  # the CSV rows, not chat text
            return httpx.Response(200, json={"key": "k"})
        if path.endswith("/intake/sample-columns"):
            return httpx.Response(200, json={"ok": True, "data": {"columns": []}})
        if path.endswith("/chat"):
            assert json.loads(request.content)["message"].startswith("Dòng lạ là")
            state["answered"] = True
            return httpx.Response(200, text='event: done\ndata: {"reply": "ok"}\n\n',
                                  headers={"content-type": "text/event-stream"})
        if path.endswith("/propose"):
            return httpx.Response(200, json={"ok": True})
        if path.endswith("/teach/s1"):
            draft = FINAL if state["answered"] else TURN1
            return httpx.Response(200, json={"data": {**draft["session"],
                                                      "analyze_status": "analyzed"}})
        return httpx.Response(404)

    async def go() -> dict:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            client = run.TeachClient(http, "https://h/api", "u", "p")
            return await run.run_case(client, CASES[ODD], analyze_timeout=5, poll=0,
                                      protocol="v2", run_date=None)

    rec = asyncio.run(go())
    assert rec["status"] == "ok", rec["error"]
    # R-16 inputs: the turn-1 propose call alone + the case window (tokens join key)
    assert isinstance(rec["timings"]["propose_call_s"], float)
    assert rec["window"]["started_at"] <= rec["window"]["ended_at"]
    assert ("POST", "/v2/setup/teach/s1/intake/sample-columns") in calls
    assert [m for m, p in calls if p.endswith("/propose")] == ["POST", "POST"]
    assert rec["questions"]["unmatched"] == [] and len(rec["rounds"]) == 1
    rec = json.loads(json.dumps(rec, default=str))  # as stored in results.jsonl
    case = sv2.normalize_case(CASES[ODD])
    assert score.score_case(case, rec)["pass"]
    assert sv2.score_executable(case, rec)["pass"]


# ── mean-of-3 report ────────────────────────────────────────────────────────


def _run_dir(path: Path, golden: Path, recs: list[dict], composer: str = "v2") -> Path:
    path.mkdir(parents=True)
    (path / "results.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n"
                                                for r in recs), encoding="utf-8")
    (path / "run.json").write_text(json.dumps({"protocol": "v2", "composer": composer,
                                               "golden_file": str(golden)}), encoding="utf-8")
    return path


def test_mean_report_stats_flips_matrix_and_gate(tmp_path, capsys):
    golden = tmp_path / "g.json"
    golden.write_text(json.dumps({"cases": [CASES[ODD]]}, ensure_ascii=False), encoding="utf-8")
    good, bad = _v2_record(), _v2_record(final=TURN1)
    for i, rec in enumerate((good, good, good), 1):
        _run_dir(tmp_path / "pass" / f"run-{i}", golden, [rec])
    assert report.main(["--golden", str(golden), "--mean", str(tmp_path / "pass")]) == 0
    out = capsys.readouterr().out
    assert "| **mean** | 1.0000 | 1.0000 |" in out and "Flipped cases (0)" in out
    for i, rec in enumerate((good, bad, good), 1):
        _run_dir(tmp_path / "flip" / f"run-{i}", golden, [rec])
    assert report.main(["--golden", str(golden), "--mean", str(tmp_path / "flip")]) == 1
    out = capsys.readouterr().out
    assert f"Flipped cases (1): {ODD}" in out and "| **stdev** |" in out
    _run_dir(tmp_path / "two" / "run-1", golden, [good])
    _run_dir(tmp_path / "two" / "run-2", golden, [good])
    assert report.main(["--golden", str(golden), "--mean", str(tmp_path / "two")]) == 1
    _run_dir(tmp_path / "v1c" / "run-1", golden, [good], composer="v1")
    assert report.main(["--golden", str(golden), "--mean", str(tmp_path / "v1c")]) == 2
    assert "| g.json | v1 | v2 | 1 |" in capsys.readouterr().out
