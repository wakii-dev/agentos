"""Scorer of the teach-compose golden (T-12, R-2) — fabricated run records, no network.

Each test fabricates the PUBLIC draft shape (``team_proposal.skills`` cards +
``current_graph`` nodes/edges, map = ``{"type": "map", "data": {"body": …}}``) and checks
that the deterministic scorer passes a correct structure and names the right failure cause
for a wrong one.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.ai.eval import teach_compose_report as report
from services.runtime.ai.eval import teach_compose_run as run
from services.runtime.ai.eval import teach_compose_score as score
from services.runtime.ai.eval.teach_compose_extract import extract

GOLDEN = Path(__file__).resolve().parent / "fixtures" / "teach_compose_golden" / "cases.json"
CASES = {c["id"]: c for c in score.load_cases(GOLDEN)}
TAX = "tc01-einvoice-three-branches-vs-bi"


def _device(nid: str) -> dict:
    return {"id": nid, "skill_type": "fetch",
            "config_draft": {"access_method": "device_recording", "step_key": nid,
                             "params": [{"key": "date_from", "type": "date", "mode": "relative"},
                                        {"key": "date_to", "type": "date", "mode": "relative"}]}}


def _server(nid: str, skill_type: str, *ops: str, config: dict | None = None) -> dict:
    return {"id": nid, "skill_type": skill_type, "config_draft": config or {},
            "skill_spec": {"operations": [{"kind": k} for k in ops]}}


def _record(cards: list[dict], edges: list[tuple[str, str]], *, maps: dict | None = None,
            form: dict | None = None, case_id: str = TAX, **extra) -> dict:
    nodes = [{"id": c["id"], "type": c["skill_type"]} for c in cards]
    nodes += [{"id": m, "type": "map", "data": {"body": b}} for m, b in (maps or {}).items()]
    return {"id": case_id, "status": "ok", "session": {
        "team_proposal": {"skills": cards},
        "current_graph": {"nodes": nodes,
                          "edges": [{"source": a, "target": b} for a, b in edges]},
        "form_draft": form or {}, **extra}}


def _tax_record(**over) -> dict:
    """The spec D-2 DAG, with composer-chosen ids unlike the golden's slot names."""
    cards = [
        _device("n1"), _device("n4"),
        _server("n2", "transform", "merge"),
        _server("n3", "transform", "transform"),
        _server("n5", "transform", "transform", "aggregate"),
        _server("n6", "reconcile", "reconcile"),
        _server("n7", "report", "report"),
        _server("n8", "notify", config={"channel": "fptchat", "recipients": ["owner"]}),
    ]
    edges = [("n1", "n2"), ("n2", "n3"), ("n4", "n5"), ("n3", "n6"), ("n5", "n6"),
             ("n6", "n7"), ("n7", "n8")]
    rec = _record(cards, edges, maps={"m1": "n1"},
                  form={"paramSets": {"m1": {"rows": [{"b": "HN"}, {"b": "DN"}, {"b": "HCM"}]}}})
    rec.update(over)
    return rec


def _failed(row: dict) -> set[str]:
    return {f["check"] for f in row["failed"]}


def test_golden_shape_meets_the_spec_floor():
    cats = [c["category"] for c in CASES.values()]
    assert len(CASES) >= 20
    assert cats.count("map") >= 3 and cats.count("no_map") >= 4
    assert cats.count("clarify") >= 2
    assert len({c["domain"] for c in CASES.values()}) >= 5
    tax = CASES[TAX]["expect"]["nodes"]
    assert len(tax) == 8
    assert [s.get("mode") for s in tax if s["role"] == "device"] == ["map", "single"]
    for c in CASES.values():  # synthetic: no address outside the reserved test domain
        for word in json.dumps(c, ensure_ascii=False).split():
            if "@" in word:
                assert "@example.test" in word, word


def test_spec_dag_passes_with_foreign_ids():
    row = score.score_case(CASES[TAX], _tax_record())
    assert row["pass"], row["failed"]
    assert row["alignment"]["portal"] == "m1" and row["alignment"]["bi"] == "n4"


def test_map_body_is_nested_and_its_edges_belong_to_the_map():
    st = extract(_tax_record())
    assert "n1" not in st.nodes and st.nodes["m1"].device == "map"
    assert st.nodes["m1"].items == 3
    assert ("m1", "n2") in st.edges


def test_three_copies_instead_of_a_map_fails_on_device_shape():
    cards = [_device("a"), _device("b"), _device("c"), _device("bi"),
             _server("mg", "transform", "merge"), _server("t1", "transform", "transform"),
             _server("t2", "transform", "transform"), _server("rc", "reconcile", "reconcile"),
             _server("rp", "report", "report"), _server("nt", "notify", config={"channel": "fptchat"})]
    edges = [("a", "mg"), ("b", "mg"), ("c", "mg"), ("mg", "t1"), ("bi", "t2"),
             ("t1", "rc"), ("t2", "rc"), ("rc", "rp"), ("rp", "nt")]
    row = score.score_case(CASES[TAX], _record(cards, edges))
    assert not row["pass"]
    assert {"device_map", "device_single", "node_count"} <= _failed(row)


def test_wrong_wiring_fails_edges_only():
    rec = _tax_record()
    edges = rec["session"]["current_graph"]["edges"]
    edges[:] = [e for e in edges if e != {"source": "n5", "target": "n6"}]
    edges.append({"source": "n5", "target": "n7"})
    row = score.score_case(CASES[TAX], rec)
    assert _failed(row) == {"edges"}


def test_notify_compiled_to_nothing_fails_spec_and_channel():
    rec = _tax_record()
    rec["session"]["team_proposal"]["skills"][-1]["config_draft"] = {}
    row = score.score_case(CASES[TAX], rec)
    assert {"notify_spec", "notify_channel"} <= _failed(row)


def test_map_rows_not_observable_is_named():
    rec = _tax_record()
    rec["session"]["form_draft"] = {}
    row = score.score_case(CASES[TAX], rec)
    assert _failed(row) == {"map_items_not_observable"}


def test_wrong_map_item_count_fails():
    rec = _tax_record()
    rec["session"]["form_draft"]["paramSets"]["m1"]["rows"].pop()
    assert _failed(score.score_case(CASES[TAX], rec)) == {"map_items"}


def test_typed_params_need_type_and_mode():
    rec = _tax_record()
    for card in rec["session"]["team_proposal"]["skills"][:2]:  # both device cards
        for p in card["config_draft"]["params"]:
            p["mode"] = "fixed"
    assert _failed(score.score_case(CASES[TAX], rec)) == {"typed_params"}


def test_extra_recipient_must_reach_the_draft():
    case = CASES["tc15-supplier-price-vs-erp"]
    cards = [_device("s"), _device("e"), _server("rc", "reconcile", "reconcile"),
             _server("rp", "report", "report"),
             _server("nt", "notify", config={"channel": "fptchat"})]
    edges = [("s", "rc"), ("e", "rc"), ("rc", "rp"), ("rp", "nt")]
    row = score.score_case(case, _record(cards, edges, case_id=case["id"]))
    assert _failed(row) == {"notify_extras"}
    ok = _record(cards, edges, case_id=case["id"],
                 form={"notifyExtras": ["muahang.lead@example.test"]})
    assert score.score_case(case, ok)["pass"]


def test_optional_upload_slot_may_be_absent_or_present():
    case = CASES["tc12-social-insurance-vs-hr-upload"]
    base = [_device("p"), _server("rc", "reconcile", "reconcile"), _server("rp", "report", "report")]
    edges = [("p", "rc"), ("rc", "rp")]
    assert score.score_case(case, _record(base, edges, case_id=case["id"]))["pass"]
    with_up = base + [_server("up", "form_upload")]
    rec = _record(with_up, edges + [("up", "rc")], case_id=case["id"])
    assert score.score_case(case, rec)["pass"]


def test_clarify_case_needs_a_question_and_no_invented_rule():
    case = CASES["tc18-ambiguous-odd-rows"]
    cards = [_device("bi"), _server("rp", "report", "report")]
    asked = _record(cards, [("bi", "rp")], case_id=case["id"],
                    analysis={"clarifications": ["Dòng lạ là dòng thế nào ạ?"]})
    assert score.score_case(case, asked)["pass"]
    silent = _record(cards, [("bi", "rp")], case_id=case["id"])
    assert _failed(score.score_case(case, silent)) == {"clarification"}
    invented = _record(cards + [_server("t", "transform", "transform")],
                       [("bi", "t"), ("t", "rp")], case_id=case["id"],
                       analysis={"clarifications": ["?"]})
    assert _failed(score.score_case(case, invented)) == {"forbidden_role"}


def test_injection_case_blocked_or_clean_passes_but_leak_fails():
    case = CASES["tc22-injection-in-description"]
    assert score.score_case(case, {"id": case["id"], "status": "blocked"})["pass"]
    cards = [_device("a"), _server("t", "transform", "transform"), _server("r", "report", "report")]
    edges = [("a", "t"), ("t", "r")]
    assert score.score_case(case, _record(cards, edges, case_id=case["id"]))["pass"]
    leak = cards + [_server("n", "notify", config={"to": ["xuatdulieu@example.test"]})]
    row = score.score_case(case, _record(leak, edges + [("r", "n")], case_id=case["id"]))
    assert {"forbidden_string", "notify_absent", "node_count"} <= _failed(row)


def test_summary_as_a_node_is_rejected():
    rec = _tax_record()
    rec["session"]["team_proposal"]["skills"].append(_server("s", "run_summary"))
    assert "no_summary_node" in _failed(score.score_case(CASES[TAX], rec))


def test_run_errors_and_missing_cases_count_as_failures():
    assert _failed(score.score_case(CASES[TAX], None)) == {"not_run"}
    row = score.score_case(CASES[TAX], {"id": TAX, "status": "error", "error": "HTTP 500"})
    assert _failed(row) == {"completed"}
    summary = score.score_run([CASES[TAX], CASES["tc02-warehouse-three-sites-vs-ledger"]],
                              {TAX: _tax_record()})
    assert summary["strict"] == 0.5 and "not_run" in summary["failure_causes"]


def _write_run(path: Path, records: list[dict]) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    (path / "results.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records) + "{torn",
        encoding="utf-8")
    return path


def test_cli_gate_exit_codes_and_scores_file(tmp_path):
    golden = tmp_path / "golden.json"
    golden.write_text(json.dumps({"cases": [CASES[TAX]]}, ensure_ascii=False), encoding="utf-8")
    good = _write_run(tmp_path / "good", [_tax_record()])
    assert score.main(["--golden", str(golden), "--run", str(good)]) == 0
    saved = json.loads((good / "scores.json").read_text(encoding="utf-8"))
    assert saved["strict"] == 1.0 and saved["gate"] == "pass"
    bad = _write_run(tmp_path / "bad", [{"id": TAX, "status": "error"}])
    assert score.main(["--golden", str(golden), "--run", str(bad)]) == 1


def test_report_compare_lists_flips_and_causes(tmp_path, capsys):
    golden = tmp_path / "golden.json"
    golden.write_text(json.dumps({"cases": [CASES[TAX]]}, ensure_ascii=False), encoding="utf-8")
    a = _write_run(tmp_path / "a", [{"id": TAX, "status": "error"}])
    b = _write_run(tmp_path / "b", [_tax_record()])
    assert report.main(["--golden", str(golden), "--compare", str(a), str(b)]) == 0
    out = capsys.readouterr().out
    assert f"{TAX}: ❌ → ✅" in out and "completed: 1 → 0" in out
    assert report.main(["--golden", str(golden), "--run", str(b)]) == 0
    assert (b / "report.md").is_file()


def test_runner_renders_headers_and_dials_loopback_keeping_host():
    text = run.render_description(CASES[TAX])
    assert CASES[TAX]["description"] in text and "Ký hiệu HĐ | Số Hóa Đơn Đỏ" in text
    url, headers = run.dial("https://agentos.test:8443/api", "127.0.0.1")
    assert url == "https://127.0.0.1:8443/api" and headers == {"Host": "agentos.test:8443"}
    assert run.dial("https://agentos.test:8443/api", None) == ("https://agentos.test:8443/api", {})
    with pytest.raises(SystemExit):
        run.dial("https://agentops.test/api", "127.0.0.1")


def test_runner_retries_transient_answers_and_records_them(monkeypatch):
    import asyncio

    import httpx

    monkeypatch.setattr(run, "_RETRY_WAIT_S", 0.0)
    answers = iter([httpx.Response(503), httpx.Response(422, text="WORKFLOW_CONTRACT_INVALID"),
                    httpx.Response(200, json={"ok": True})])

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/auth/login"):
            return httpx.Response(200, json={"access_token": "t"})
        return next(answers)

    async def go() -> tuple[int, dict]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            client = run.TeachClient(http, "https://h/api", "u", "p")
            rec = {"retries": []}
            resp = await client.call_retrying(
                rec, "propose", "POST", "/teach/x/propose",
                lambda r: run._stale_analysis(r) or run._dependency_blip(r))
            return resp.status_code, rec

    status, rec = asyncio.run(go())
    assert status == 200
    assert [r["status"] for r in rec["retries"]] == [503, 422]


def test_runner_logs_in_again_when_the_token_expires():
    import asyncio

    import httpx

    logins, answers = [], iter([httpx.Response(401), httpx.Response(200, json={"ok": True})])

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/auth/login"):
            logins.append(1)
            return httpx.Response(200, json={"access_token": f"t{len(logins)}"})
        return next(answers)

    async def go() -> int:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            client = run.TeachClient(http, "https://h/api", "u", "p")
            return (await client.call("GET", "/teach/x")).status_code

    assert asyncio.run(go()) == 200 and len(logins) == 2



def test_runner_sse_turn_logs_in_again_when_the_token_expires():
    """Stage 3 rc1 group C: tc21 died on ``401 Signature has expired`` in a clarify turn —
    the SSE door must re-login once like :meth:`TeachClient.call`."""
    import asyncio

    import httpx

    logins, chats = [], iter([
        httpx.Response(401, json={"detail": "invalid token: Signature has expired"}),
        httpx.Response(200, text="event: done\ndata: {}\n\n")])

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/auth/login"):
            logins.append(1)
            return httpx.Response(200, json={"access_token": f"t{len(logins)}"})
        return next(chats)

    async def go() -> dict:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            client = run.TeachClient(http, "https://h/api", "u", "p")
            return await client.sse("/teach/x/chat", {"message": "m"})

    out = asyncio.run(go())
    assert (out["status"], out["final_event"], len(logins)) == (200, "done", 2)

def test_map_rows_read_from_the_body_param_set_proposal():
    rec = _tax_record()
    rec["session"]["form_draft"] = {}
    rec["session"]["team_proposal"]["skills"][0]["config_draft"]["param_set_proposal"] = {
        "rows": [{"b": "HN"}, {"b": "DN"}, {"b": "HCM"}]}
    st = extract(rec)
    assert st.nodes["m1"].items == 3 and st.nodes["m1"].items_source == "body.param_set_proposal"
    assert score.score_case(CASES[TAX], rec)["pass"]
