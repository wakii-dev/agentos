"""#2302 AD-69 — wf_ams_inc_12_1 2.1.6 (owner 2026-11-27; real run on CI of a ticket whose order
code does not exist).

"Not found" is the source system's ANSWER, not a lookup error:

* **PIS** — ``GET /api/v3/transaction/{orderCode}/status`` of pis-app answers an order it has no
  transaction for with HTTP **404** ``PIS_ERROR:00404`` (pis-core answers ``[]``; the 403
  ``PISCoreAPI:00404`` AD-5 assumed belongs to another pis-core endpoint). Without a contract
  rule the aegis hook left it ``reason=http`` — a system fault that held the hand-off, the run
  failed. The tool contract now declares ``x-agentos-absent-on: [404]`` +
  ``x-agentos-presence: "found"`` (as ``lc-voucher-read``), ``s04b_pis_facts.not_found`` reads
  ``found == false``.
* **Order** — OMS answers an unknown order code with HTTP **403** ``OMSAPI:00602``, passed through
  by BE RSA; the platform keeps it as ``report[].upstream_code`` (AD-62) and a 403 of the system
  itself is a business answer. ``s03c_order_facts.not_found`` reads that code; any OTHER 403 code
  is still a lookup error, labelled by its code.

Both absent ⇒ ``need_info`` «kiểm tra lại mã đơn» (AD-31); only PIS absent ⇒ ``pis_not_found``.
Red when reverted: the six golden cases named here and every mutation below."""
from __future__ import annotations

import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from services.runtime.run_faults import BUSINESS, SYSTEM, classify
from services.runtime.tools import mcp_person_pat
from services.runtime.tools.mcp_aegis_result import ABSENT_KEY, PRESENCE_KEY, tool_error_hook
from services.runtime.tools.mcp_client_hub import CallIdentity, McpCallError
from services.runtime.tools.mcp_item_actor_sso import ITEM_ACTOR_SSO, refused_for_item_actor
from services.runtime.workforce_seed import load_pack
from services.tests._golden_fake_engine import GoldenMocks, compile_workflows, run_golden
from services.tests._w3_inc121_doubles import INC121, doubles

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tools" / "mcp_mock" / "fixtures"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden" / f"{INC121}.jsonl"
PACK_ID = "ams-w3-finance-reconciliation"
PIS_TOOL, OMS_GONE, PIS_GONE = "getTransactionStatusByOrderCode", "OMSAPI:00602", "PIS_ERROR:00404"
BOTH = ("c121_order_and_pis_not_found_real_codes", "c123_online_order_and_pis_not_found_real_codes")
PIS_ONLY = ("c121_pis_not_found_404", "c123_pis_not_found_404")
REFUSED = ("c121_order_refused_other_403_code", "c123_online_order_refused_other_403_code")
CASES = (*BOTH, *PIS_ONLY, *REFUSED)
S03 = {"c121": "s03a_get_order_check_snapshot", "c123": "s03b_get_order_by_order_code"}
S04A = "s04a_get_transaction_status_by_order_code"
#: the body pis-app answered on CI (shape; synthetic text)
TEXT_404 = "call failed, status: 404, response: " + json.dumps(
    {"coreUrl": "/api/v3/transaction/MOCK/status", "status": 404,
     "error": {"code": PIS_GONE, "message": "Không tồn tại giao dịch (mẫu)", "details": "(mẫu)",
               "validationErrors": None, "config": {}}}, ensure_ascii=False)
TEXT_OMS = "call failed, status: 403, response: " + json.dumps(
    {"coreUrl": "/api/v1/order/MOCK?isReal=true", "status": 403,
     "error": {"code": OMS_GONE, "message": "OrderCode MOCK không tồn tại (mẫu)"}},
    ensure_ascii=False)
POLICY = SimpleNamespace(token_strategy=ITEM_ACTOR_SSO, tenant_id="fptshop",
                         server_key="ict-order-read", transport="aegis", zone="internal")
WHO = CallIdentity(kind="user", sub="monitor.mau01@mock.example", token="")


@pytest.fixture()  # not autouse: the plain runner (compare_tests) resolves named fixtures only
def system(monkeypatch):
    monkeypatch.setattr(mcp_person_pat, "system_of", lambda conn, **kw: "ict")
    monkeypatch.setattr(mcp_person_pat, "system_label", lambda conn, **kw: "Hệ thống (mẫu)")


def _schema(server: str, tool: str) -> dict:
    doc = json.loads((FIXTURES / f"{server}.json").read_text(encoding="utf-8"))
    return next(t for t in doc["tools"] if t["name"] == tool)["output_schema"]


def _error(text: str) -> dict:
    return {"isError": True, "content": [{"type": "text", "text": text}]}


def _wf(pack: dict) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == INC121)


def _derivation(pack: dict, step: str, name: str) -> dict:
    found = next(s for s in _wf(pack)["definition"]["steps"] if s["id"] == step)
    return next(d for d in found["params"]["derivations"] if d["as"] == name)


def _first(value):
    rows = value["records"] if isinstance(value, dict) and "records" in value else value
    return rows[0]


def _as_the_hub(monkeypatch, strategies: dict[str, str]) -> None:
    """A refusal of an ``item_actor_sso`` server reaches the engine through the real
    ``refused_for_item_actor`` (the neutral sentence, the code beside it — AD-62)."""
    original = GoldenMocks.run

    def run(self, server, tool, arguments, **kw):
        try:
            return original(self, server, tool, arguments, **kw)
        except McpCallError as exc:
            policy = SimpleNamespace(**{**vars(POLICY), "server_key": server,
                                        "token_strategy": strategies.get(server, "user")})
            mapped = refused_for_item_actor(exc, None, policy, WHO)
            if mapped is exc:
                raise
            raise mapped from None

    monkeypatch.setattr(GoldenMocks, "run", run)


def _run(tmp_path: Path, monkeypatch, pack: dict, *, hub: bool = False, before=None):
    head, *cases = GOLDEN.read_text(encoding="utf-8").splitlines()
    path = tmp_path / GOLDEN.name   # the doubles are picked by the golden's file name
    path.write_text("\n".join([head, *(c for c in cases if json.loads(c)["id"] in CASES)]) + "\n",
                    encoding="utf-8")
    out = tmp_path / "out"
    out.mkdir()
    kw = doubles(monkeypatch)
    if hub:
        _as_the_hub(monkeypatch, _wf(pack)["definition"]["mcp_server_strategies"])
    if before:
        before()
    code, scores, _ = run_golden(path, out, compile_workflows(pack, "fptshop"),
                                 tenant="fptshop", **kw)
    runs = {r["id"]: r["run"] for r in (json.loads(line) for line in (
        out / "results.jsonl").read_text(encoding="utf-8").splitlines())}
    return code, {c["id"] for c in scores["cases"] if not c["strict"]}, runs


def _check_id(run: dict) -> str:
    return _first(run["outputs"]["s06a_detect"]["decisions"])["check_id"]


# ── the contracts ─────────────────────────────────────────────────────────────

def test_the_pis_contract_declares_404_as_its_absent_answer():
    schema = _schema("ict-pis-read", PIS_TOOL)
    assert (schema[ABSENT_KEY], schema[PRESENCE_KEY], schema["required"]) == ([404], "found", [])
    assert schema["properties"]["found"]["type"] == "boolean"
    hook = tool_error_hook(qualified=f"ict-pis-read.{PIS_TOOL}", output_schema=schema,
                           is_write=False)
    assert hook(_error(TEXT_404)) == {"found": False}   # an answer: no error, no retry, no fault


def test_a_pis_403_or_5xx_is_still_an_error():
    hook = tool_error_hook(qualified=f"ict-pis-read.{PIS_TOOL}",
                           output_schema=_schema("ict-pis-read", PIS_TOOL), is_write=False)
    with pytest.raises(McpCallError) as refused:   # the compatibility path of AD-5 / AD-62
        hook(_error('call failed, status: 403, response: {"error":{"code":"PISCoreAPI:00404"}}'))
    assert (refused.value.code, refused.value.upstream_code) == ("upstream_forbidden",
                                                                 "PISCoreAPI:00404")
    for status in (500, 502, 504):   # the generic path: reason http, a system fault
        assert hook(_error(f"call failed, status: {status}, response: {{}}")) is None
    assert classify("http", "") == SYSTEM


@pytest.mark.parametrize("tool", ["getOrderCheckSnapshot", "getOrderByOrderCode"])
def test_an_unknown_order_stays_a_403_with_its_code_and_is_a_business_answer(tool):
    schema = _schema("ict-order-read", tool)
    assert ABSENT_KEY not in schema   # a 403 is also a real refusal: never "no rows" by status
    hook = tool_error_hook(qualified=f"ict-order-read.{tool}", output_schema=schema,
                           is_write=False)
    with pytest.raises(McpCallError) as refused:
        hook(_error(TEXT_OMS))
    exc = refused.value
    assert (exc.reason, exc.code, exc.upstream_code) == ("not_permitted", "upstream_forbidden",
                                                         OMS_GONE)
    assert classify(exc.reason, exc.code) == BUSINESS   # the hand-off is not held


# ── the conclusions, as the hub delivers the answers ─────────────────────────

def test_pack_reads_both_answers():
    pack = load_pack(PACK_ID)
    assert _wf(pack)["version"] == "2.9.5"  # 2.9.5 #3355 (vòng 3); 2.9.4 #3355 (vòng 2); 2.9.3 #3355 (review: mọi ICT5); 2.9.2 #3355; 2.9.1 #3335 (cắt bình luận); 2.9.0 #3335; 2.8.4 #3337; 2.8.3 #3246; 2.8.1 #3181 review; 2.8.0 #3181; 2.7.1 #3071; 2.7.0 #3059; 2.6.1 #2958; 2.6.0 #2932; 2.5.0 #2903 (log part only when read); 2.4.0 #2903; 2.3.0 spec ams-inc-12-1-ncc-log (log NCC lại); 2.2.1 #2783 (reroute stop is a reviewed stop); 2.2.0 #2783; 2.1.8 #2782; 2.1.6 AD-69; 2.1.7 AD-70 (comment dạng bảng)
    assert f"== '{OMS_GONE}'" in _derivation(pack, "s03c_order_facts", "not_found")["expr"]
    assert "col['not_found'] == 0" in _derivation(pack, "s03c_order_facts", "lookup_failed")["expr"]
    pis = _derivation(pack, "s04b_pis_facts", "not_found")["expr"]
    assert pis.startswith("1 if map_value('found', col['pis'], None) == False or ")
    assert "PISCoreAPI:00404" in pis   # the compatibility path


def test_not_found_concludes_and_hands_off_under_item_actor_sso(tmp_path, monkeypatch, system):
    code, red, runs = _run(tmp_path, monkeypatch, load_pack(PACK_ID), hub=True)
    assert code == 0 and not red, red
    for case in BOTH:
        run, out = runs[case], runs[case]["outputs"]
        row = out[S03[case[:4]]]["report"][0]
        assert (row["status"], row["upstream_code"]) == ("failed", OMS_GONE)
        assert OMS_GONE not in row["error"] and "không tồn tại" not in row["error"]  # neutral
        assert out[S04A]["report"][0]["status"] == "succeeded"
        assert out[S04A]["items"] == [{"found": False}]
        facts = _first(out["s04c_facts"]["rows_derived"])
        assert (run["status"], _check_id(run), facts["system_error"]) == ("succeeded",
                                                                         "need_info", 0)
        assert "kiểm tra lại mã đơn" in facts["asks"][0]
        assert out["s06f_reply_handoff"]["target_workflow"] == "wf_ams_w1_02"
    for case in PIS_ONLY:
        run = runs[case]
        assert (run["status"], _check_id(run)) == ("succeeded", "pis_not_found")
        assert run["outputs"]["s06f_reply_handoff"]["target_workflow"] == "wf_ams_w1_02"
    for case in REFUSED:   # another 403 code: a lookup error, told to the Monitor by its code
        run = runs[case]
        facts = _first(run["outputs"]["s04c_facts"]["rows_derived"])
        assert (run["status"], _check_id(run), facts["order_error_label"]) == (
            "degraded", "lookup_error", "mã OMSAPI:00403")
        text = _first(run["outputs"]["s06e_ticket_text"]["rows_derived"])
        assert text["reply_greeting"] == ""   # not a question to the requester


def test_a_real_pis_answer_with_no_field_is_not_a_found_order():
    """``found`` of s04b does not count the presence field the contract adds: an answer that
    carries nothing else is still "nothing read", as before 2.1.6."""
    from services.runtime.specs.expr_engine import evaluate

    pack = load_pack(PACK_ID)
    found = _derivation(pack, "s04b_pis_facts", "found")["expr"]
    for pis, want in (({"found": True}, 0), ({}, 0), (None, 0),
                      ({"found": True, "internalReferenceCode": "MOCK"}, 1),
                      ({"internalReferenceCode": "MOCK"}, 1)):
        assert evaluate(found, {"col": {"pis": pis, "not_found": 0}}) == want, pis


# ── mutations ────────────────────────────────────────────────────────────────

def test_mutation_without_the_absent_contract_the_run_fails_as_on_ci(tmp_path, monkeypatch):
    """The failure of the real run: PIS 404 with no contract rule ⇒ ``reason=http`` ⇒ a system
    fault ⇒ the hand-off is held and the run fails."""
    def drop_contract():
        import tools.mcp_mock as mcp_mock

        load = mcp_mock.load_fixture

        def load_fixture(server_key: str) -> dict:
            data = copy.deepcopy(load(server_key))
            if server_key == "ict-pis-read":
                for tool in data["tools"]:
                    tool["output_schema"].pop(ABSENT_KEY, None)
            return data

        monkeypatch.setattr(mcp_mock, "load_fixture", load_fixture)

    code, red, runs = _run(tmp_path, monkeypatch, load_pack(PACK_ID), before=drop_contract)
    assert code == 1 and red == {*BOTH, *PIS_ONLY}, red
    for case in (*BOTH, *PIS_ONLY):
        run = runs[case]
        row = run["outputs"][S04A]["report"][0]
        assert (row["status"], row["reason"]) == ("failed", "http")
        if _check_id(run) == "lookup_error":  # #2932: no hand-off to hold — degraded, no comment
            assert run["status"] == "degraded", case
            assert "s06f_reply_handoff" not in run["outputs"], case
            continue
        assert run["status"] == "failed" and "SystemFaultHeld" in str(run.get("error")), case


def test_mutation_without_the_oms_rule_an_unknown_order_is_a_lookup_error(tmp_path, monkeypatch):
    pack = copy.deepcopy(load_pack(PACK_ID))
    _derivation(pack, "s03c_order_facts", "not_found")["expr"] = "0"
    code, red, runs = _run(tmp_path, monkeypatch, pack)
    assert code == 1 and red == set(BOTH), red
    assert {_check_id(runs[c]) for c in BOTH} == {"lookup_error"}


def test_mutation_without_the_found_rule_pis_absent_is_not_read(tmp_path, monkeypatch):
    pack = copy.deepcopy(load_pack(PACK_ID))
    item = _derivation(pack, "s04b_pis_facts", "not_found")
    item["expr"] = item["expr"].replace("map_value('found', col['pis'], None) == False or ", "")
    code, red, runs = _run(tmp_path, monkeypatch, pack)
    assert code == 1 and red == {*BOTH, *PIS_ONLY}, red
    assert {_check_id(runs[c]) for c in PIS_ONLY} == {"not_matched"}


def test_mutation_any_403_code_read_as_not_found_turns_the_refusals_red(tmp_path, monkeypatch):
    pack = copy.deepcopy(load_pack(PACK_ID))
    item = _derivation(pack, "s03c_order_facts", "not_found")
    assert item["expr"].count(f"== '{OMS_GONE}'") == 1
    item["expr"] = item["expr"].replace(f"== '{OMS_GONE}'", "!= ''")
    code, red, runs = _run(tmp_path, monkeypatch, pack)
    assert code == 1 and red == set(REFUSED), red
    assert {_check_id(runs[c]) for c in REFUSED} != {"lookup_error"}
