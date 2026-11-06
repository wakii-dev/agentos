"""Pack ``ams-log-trace`` #1879 (spec ams-log-trace-worker R-22, AD-11): a failed action shows the
error message the system answered, redacted, without opening Kibana.

The shared fake engine EXECUTES the pack on the mock contract (golden cases
``failed_action_message_redacted``, ``error_tool_down_run_goes_on``,
``error_detail_without_trace``). Pinned (red when the property is broken):
  * the message is on the line of its own log row (by id), also without a trace;
  * a name and a phone in the message never reach the reply or any table step output;
  * a run with no failed row makes no error call; a source with no failed row makes none;
  * a tool error or an empty answer reads "chưa lấy được câu lỗi", the run succeeds;
  * only the declared fields of the tool answer are read; the length cap is data.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.tools.mcp_redact_items import problems, redact_at_hub
from services.tests._golden_fake_engine import compile_workflows, load_pack_file, run_golden

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden" / "wf_ams_log_trace.jsonl"
FIXTURE = ROOT / "tools" / "mcp_mock" / "fixtures" / "ict-log-read.json"
PACK = "ams-log-trace.json"
ERROR_TOOLS = {"rsa_order": "searchRsaOrderErrorLogs", "rsa_ecom": "searchRsaEcomErrorLogs",
               "einvoice": "searchEinvoiceErrorLogs",
               "payment_gateway": "searchPaymentGatewayErrorLogs"}
FAKE_NAME, FAKE_PHONE = "Nguyễn Văn An", "0912 000 111"  # synthetic, fixture 00000TEST00000020
NO_MESSAGE = "❌ chưa lấy được câu lỗi"


def _records(value):
    return value.get("records") if isinstance(value, dict) else value


def _reply(run: dict) -> str:
    return _records(run["outputs"]["s07_reply"]["rows_derived"])[0]["reply"]


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    workflows = compile_workflows(load_pack_file(PACK), "fptshop", deploy_env="ci")
    code, _scores, eng = run_golden(GOLDEN, tmp_path_factory.mktemp("g"), workflows,
                                    tenant="fptshop")
    assert code == 0
    return eng


def _run_of(engine, anchor: str) -> dict:
    return next(r for r in engine.runs.values() if "s07_reply" in r["outputs"]
                and _reply(r).startswith(f"Truy vết thao tác cho mốc {anchor} "))


def _lines(run: dict) -> list[str]:
    return [ln for ln in _reply(run).split("\n") if ln.startswith("- ")]


def test_a_failed_action_shows_its_message_on_its_own_line(engine):
    (_ok, failed, unknown) = _lines(_run_of(engine, "00000TEST00000002"))
    assert failed.endswith("HTTP 500 · ❌ Hệ thống tồn kho tạm thời không phản hồi · log mock-log-0006")
    assert "❌" not in unknown and "❌" not in _ok


def test_a_failed_view_shows_its_message_in_its_sentence(engine):
    reply = _reply(_run_of(engine, "00000TEST00000010"))
    assert ("Lượt xem/tra cứu bị lỗi: GET /api/v1/deposit-cancel/approval-by-order-code · HTTP 400 · "
            "log mock-log-1003 · ❌ Không tìm thấy phiếu cọc của đơn.") in reply


def test_a_name_and_a_phone_in_the_message_never_reach_the_reply_or_a_table(engine):
    run = _run_of(engine, "00000TEST00000020")
    line = _lines(run)[1]
    assert "Đơn hàng đã được hoàn tất bởi «NAME_1»" in line and "· log mock-log-2001" in line
    assert FAKE_NAME not in _reply(run) and FAKE_PHONE not in _reply(run)
    for step in ("s03i_err_rsa_order", "s03j_err_table", "s03l_err_rows", "s04_identify", "s04c_timeline", "s07a_shown",
                 "s06_conclusion", "s07_reply"):
        text = json.dumps(run["outputs"][step], ensure_ascii=False, default=str)
        if step == "s03i_err_rsa_order":  # masked at the hub, before any step output
            assert "NAME_1" in text
        assert FAKE_NAME not in text and FAKE_PHONE not in text, step


def test_the_message_is_cut_by_the_limit_in_the_data(engine):
    limits = next(t for t in load_pack_file(PACK)["tables"] if t["name"] == "log_trace_limits")
    cap = limits["rows"][0]["max_error_message_chars"]
    line = _lines(_run_of(engine, "00000TEST00000020"))[3]
    message = line.split("❌ ", 1)[1].split(" · log ", 1)[0]
    assert message.endswith("…") and len(message) == cap + 1


def test_a_validation_message_list_shows_its_first_sentence(engine):
    line = _lines(_run_of(engine, "00000TEST00000020"))[2]
    assert "❌ Mã khuyến mãi không hợp lệ · log mock-log-2002" in line
    assert "Thiếu mã cửa hàng" not in line


def test_a_row_without_a_trace_is_joined_by_its_id_and_detail_is_read(engine):
    payment, einvoice = _lines(_run_of(engine, "00000TEST00000022"))
    assert "HTTP 409 · ❌ Giao dịch đang được xử lý · log mock-log-2201" in payment
    assert f"HTTP 404 · {NO_MESSAGE} · log mock-log-2202" in einvoice  # a body with no message


def test_a_tool_error_degrades_and_the_run_succeeds(engine):
    run = _run_of(engine, "00000TEST00000021")
    assert run["status"] == "succeeded"
    assert run["outputs"]["s03i_err_rsa_order"]["tool_error"]
    assert "hits" not in run["outputs"]["s03i_err_rsa_order"]
    assert f"HTTP 500 · {NO_MESSAGE} · log mock-log-2101" in _lines(run)[0]


def test_a_run_without_a_failed_row_makes_no_error_call(engine):
    run = _run_of(engine, "00000TEST00000001")
    steps = {s["step_id"]: s["status"] for s in run["steps"]}
    for source in ERROR_TOOLS:
        assert steps[f"s03i_err_{source}"] == "skipped"
    assert steps["s03j_err_table"] == "skipped" and steps["s03k_err_join"] == "skipped"
    assert "❌" not in _reply(run)


def test_a_source_without_a_failed_row_makes_no_error_call(engine):
    steps = {s["step_id"]: s["status"] for s in _run_of(engine, "00000TEST00000002")["steps"]}
    assert steps["s03i_err_rsa_order"] != "skipped"
    for source in ("rsa_ecom", "einvoice", "payment_gateway"):
        assert steps[f"s03i_err_{source}"] == "skipped"


def test_each_error_step_is_a_degrading_published_definition():
    pack = load_pack_file(PACK)
    library = {s["skill_id"]: s for s in load_pack_file("library-ict-log.json")["skills"]}
    steps = {s["id"]: s for s in pack["workflows"][0]["definition"]["steps"]}
    for source, tool in ERROR_TOOLS.items():
        ref = steps[f"s03i_err_{source}"]["skill_ref"]
        entry = library[ref["skill_id"]]
        assert (ref["version"], entry["version"], entry["status"]) == ("1.0.0", "1.0.0", "published")
        assert entry["tools"] == [tool] and tool in pack["mcp_servers"][0]["allow_tools"]
        (op,) = entry["spec"]["operations"]
        assert op["params"]["on_tool_error"] == "degrade" and op["params"]["tool"] == tool
        assert op["params"]["redact_items"] == {"field": "hits", "keys": ["message", "detail"]}


def test_the_contract_carries_no_body_header_or_stack_field():
    tools = {t["name"]: t for t in json.loads(FIXTURE.read_text(encoding="utf-8"))["tools"]}
    for tool in ERROR_TOOLS.values():
        items = tools[tool]["output_schema"]["properties"]["hits"]["items"]
        assert items["additionalProperties"] is False
        assert set(items["properties"]) <= {"id", "ts", "method", "path", "status", "trace_id",
                                            "message", "detail"}
        for field, schema in items["properties"].items():
            assert "null" in schema["type"], field
        assert tools[tool]["output_schema"]["required"] == []
        assert set(tools[tool]["input_schema"]["properties"]) == {"phrase", "from", "to"}


def test_the_hub_masks_names_and_phones_and_keeps_the_sentence():
    decl = {"field": "hits", "keys": ["message", "detail"]}
    answer = {"total": 1, "hits": [{"id": "a", "path": "/p", "message": [
        f"Đơn đã xong bởi {FAKE_NAME}, SĐT {FAKE_PHONE}", "Đơn hàng đã được hoàn tất"],
        "detail": "84912000111"}]}
    item = redact_at_hub(answer, decl)["hits"][0]
    assert item["message"][0].startswith("Đơn đã xong bởi «") and item["path"] == "/p"
    assert FAKE_NAME not in item["message"][0] and FAKE_PHONE not in item["message"][0]
    assert item["message"][1] == "Đơn hàng đã được hoàn tất" and "84912000111" not in item["detail"]
    assert redact_at_hub(answer, None) is answer


def test_a_redactor_fault_drops_the_field_never_the_raw_text(monkeypatch):
    from services.runtime.ai import redactor

    def boom(*_a, **_k):
        raise RuntimeError("redactor down")

    monkeypatch.setattr(redactor.Redactor, "redact", boom)
    out = redact_at_hub({"hits": [{"id": "a", "message": FAKE_NAME}]},
                        {"field": "hits", "keys": ["message"]})
    assert out == {"hits": [{"id": "a"}]}


@pytest.mark.parametrize("bad", [{"field": "hits"}, {"field": "", "keys": ["m"]},
                                 {"field": "hits", "keys": []}, {"field": "h", "keys": ["m"], "x": 1}])
def test_a_bad_declaration_fails_the_build(bad):
    assert problems(bad)
