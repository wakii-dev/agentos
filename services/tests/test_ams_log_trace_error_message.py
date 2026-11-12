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

from services.runtime.specs.expr_engine import evaluate as ev
from services.runtime.tools.mcp_redact_items import (ITEM_FIELD_DROPPED, MAX_LIST_ITEMS, problems,
                                                     redact_at_hub)
from services.tests._golden_fake_engine import compile_workflows, load_pack_file, run_golden

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden" / "wf_ams_log_trace.jsonl"
#: R-7 (ams-log-trace-multi-chain): the error tools are served by <chain>-log-errors
FIXTURE = ROOT / "tools" / "mcp_mock" / "fixtures" / "ict-log-errors.json"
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


def _err(run: dict, source: str) -> dict:
    """The answer of the ONE error step (for_each over the sources the profile saw failing,
    wf 2.0.0) for ``source``."""
    sources = [s["source"] for s in _records(run["outputs"]["s02q_profiles"]["rows_derived"])[0][
        "err_sources"]]
    return run["outputs"]["s03i_errors"]["items"][sources.index(source)]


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
    for step in ("s03i_errors", "s03j_err_table", "s03l_err_rows", "s04_identify", "s04c_timeline",
                 "s07a_shown", "s06_conclusion", "s07_reply"):
        text = json.dumps(run["outputs"][step], ensure_ascii=False, default=str)
        if step == "s03i_errors":  # masked at the hub, before any step output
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
    assert _err(run, "rsa_order")["tool_error"]
    assert "hits" not in _err(run, "rsa_order")
    assert f"HTTP 500 · {NO_MESSAGE} · log mock-log-2101" in _lines(run)[0]


def test_a_run_without_a_failed_row_makes_no_error_call(engine):
    run = _run_of(engine, "00000TEST00000001")
    steps = {s["step_id"]: s["status"] for s in run["steps"]}
    assert run["outputs"]["s03i_errors"]["count"] == 0  # no source with a failed line: no call
    assert steps["s03j_err_table"] == "skipped" and steps["s03k_err_join"] == "skipped"
    assert "❌" not in _reply(run)


def test_a_source_without_a_failed_row_makes_no_error_call(engine):
    run = _run_of(engine, "00000TEST00000002")
    sources = [s["source"] for s in _records(run["outputs"]["s02q_profiles"]["rows_derived"])[0][
        "err_sources"]]
    assert sources == ["rsa_order"] and run["outputs"]["s03i_errors"]["count"] == 1


def test_each_error_step_is_a_degrading_published_definition():
    """wf 2.0.0: ONE error step, bound per source row to <chain>-log-errors (R-6, R-7)."""
    pack = load_pack_file(PACK)
    library = {s["skill_id"]: s for s in load_pack_file("library-log-center.json")["skills"]}
    steps = {s["id"]: s for s in pack["workflows"][0]["definition"]["steps"]}
    ref = steps["s03i_errors"]["skill_ref"]
    entry = library[ref["skill_id"]]
    assert (ref["version"], entry["version"], entry["status"]) == ("1.0.0", "1.0.0", "published")
    servers = {s["server_key"]: s for s in pack["mcp_servers"]}
    (op,) = entry["spec"]["operations"]
    targets = {(t["server"], t["tool"]) for t in op["params"]["allowed_targets"]}
    assert {("ict-log-errors", tool) for tool in ERROR_TOOLS.values()} <= targets
    for server, tool in targets:
        assert server.endswith("-log-errors") and tool in servers[server]["allow_tools"]
    assert op["params"]["on_tool_error"] == "degrade"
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


# ── senior review !364 ───────────────────────────────────────────────────────

MSG = {"field": "hits", "keys": ["message"]}


def _hub(value):
    return redact_at_hub({"hits": [{"id": "a", "message": value}]}, MSG)["hits"][0]


def test_a_bare_84_mobile_is_masked_only_when_it_is_one_ungrouped_run():
    assert _hub("Mã đơn 84512345678")["message"] == "Mã đơn «PHONE_NUMBER»"


@pytest.mark.parametrize("text", ["Tổng tiền 84.300.000.000 cho hợp đồng", "84-300-000-000",
                                  "SKU 84300-000-000"])
def test_a_grouped_amount_or_a_longer_code_stays(text):
    assert _hub(text)["message"] == text


def test_the_shared_redactor_keeps_reading_a_bare_84_as_no_phone():
    from services.runtime.ai.redactor_patterns import is_vn_phone

    assert not is_vn_phone("84900000999", "84900000999")  # issue on the shared redactor


@pytest.mark.parametrize("text", [
    "Bearer " + "eyJhbGciOiJIUzI1NiJ9" + ".eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcdefghijk",
    "api_key=" + "sk-" + "a" * 40,
    "gọi https://x.test/a?token=abc123 lỗi",
    "gọi https://x.test/a?b=1&accessToken=abc123 lỗi",
    "postgres://u:" + "p@db.test/x",
])
def test_a_credential_shaped_message_is_dropped(text):
    before = ITEM_FIELD_DROPPED.labels("secret")._value.get()
    assert _hub(text) == {"id": "a"}
    assert ITEM_FIELD_DROPPED.labels("secret")._value.get() == before + 1


@pytest.mark.parametrize(("text", "kept"), [
    ("connect 10.20.30.40:5432 refused", "connect «INTERNAL_HOST» refused"),
    ("host 192.168.1.2 lỗi", "host «INTERNAL_HOST» lỗi"),
    ("host 172.16.0.9:80 lỗi", "host «INTERNAL_HOST» lỗi"),
    ("Tổng 10.200.100.000 đ", "Tổng 10.200.100.000 đ"),  # a money amount is not an address
    ("host 8.8.8.8 lỗi", "host 8.8.8.8 lỗi"),
])
def test_an_internal_address_is_masked_and_the_sentence_stays(text, kept):
    assert _hub(text)["message"] == kept


@pytest.mark.parametrize("value", [{"a": FAKE_NAME}, 123, True, ["x", {"k": FAKE_NAME}], [1]])
def test_a_value_that_is_not_text_never_passes_raw(value):
    before = ITEM_FIELD_DROPPED.labels("shape")._value.get()
    assert _hub(value) == {"id": "a"}
    assert ITEM_FIELD_DROPPED.labels("shape")._value.get() == before + 1


def test_a_field_or_an_item_of_the_wrong_shape_does_not_pass_raw():
    assert redact_at_hub({"hits": FAKE_NAME, "total": 1}, MSG) == {"total": 1}
    assert redact_at_hub({"hits": [FAKE_NAME, {"id": "a"}]}, MSG) == {"hits": [{"id": "a"}]}
    assert redact_at_hub({"hits": None}, MSG) == {"hits": None}
    assert _hub(None) == {"id": "a", "message": None}


def test_a_long_list_is_capped_and_a_redactor_fault_is_metered(monkeypatch):
    from services.runtime.ai import redactor

    assert len(_hub(["x"] * (MAX_LIST_ITEMS + 5))["message"]) == MAX_LIST_ITEMS
    monkeypatch.setattr(redactor.Redactor, "redact",
                        lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("down")))
    before = ITEM_FIELD_DROPPED.labels("redactor_fault")._value.get()
    assert _hub("x") == {"id": "a"}
    assert ITEM_FIELD_DROPPED.labels("redactor_fault")._value.get() == before + 1


def test_repeats_outside_the_newest_rows_are_one_line_with_the_message(engine):
    """Newest 20 of 30 identical failures: one line ×30 with the message, the reply says the 10
    older lines have none. Also one line with an object message costs only itself."""
    run = _run_of(engine, "00000TEST00000023")
    (line,) = _lines(run)
    assert "×30" in line and "HTTP 409 · ❌ Hết hàng · log mock-log-2301 … mock-log-2330" in line
    assert "câu lỗi khác" not in line and run["status"] == "succeeded"
    assert "số dòng lỗi cũ hơn không có câu riêng theo nguồn: rsa_order: 10" in _reply(run)
    assert "tool_error" not in _err(run, "rsa_order")
    newest = _err(run, "rsa_order")["hits"][0]
    assert newest["id"] == "mock-log-2330" and "message" not in newest


def test_the_reply_tells_a_tool_failure_from_a_line_without_a_message(engine):
    down = _reply(_run_of(engine, "00000TEST00000021"))
    assert "Công cụ lấy câu lỗi đang lỗi, chưa có câu lỗi của nguồn rsa_order" in down
    empty = _reply(_run_of(engine, "00000TEST00000022"))
    assert NO_MESSAGE in empty and "Công cụ lấy câu lỗi đang lỗi" not in empty
    assert "dòng lỗi cũ hơn" not in empty


def test_dedupe_keeps_the_message_of_a_dropped_duplicate():
    rows = [{"k": "a", "t": 100, "m": ""}, {"k": "a", "t": 105, "m": "Hết hàng"},
            {"k": "a", "t": 500, "m": ""}]
    assert ev("dedupe_rows(r, ['k'], 't', 10, 'm')", {"r": rows}) == [
        {"k": "a", "t": 100, "m": "Hết hàng"}, {"k": "a", "t": 500, "m": ""}]
    assert ev("dedupe_rows(r, ['k'], prefer_column='m')", {"r": rows}) == [
        {"k": "a", "t": 100, "m": "Hết hàng"}]
    assert ev("dedupe_rows(r, ['k'])", {"r": rows}) == [rows[0]]  # default unchanged
    assert rows[0]["m"] == ""  # the input is not changed


def test_collapse_takes_the_text_from_the_group_and_counts_different_texts():
    rows = [{"k": "a", "t": "1", "i": "x1", "m": ""}, {"k": "a", "t": "2", "i": "x2", "m": "A"},
            {"k": "a", "t": "3", "i": "x3", "m": "B"}, {"k": "b", "t": "4", "i": "x4", "m": ""}]
    first, second = ev("collapse_runs(r, ['k'], 't', 'i', 'm')", {"r": rows})
    assert (first["run_count"], first["m"], first["run_text_count"]) == (3, "B", 2)
    assert (second["m"], second["run_text_count"]) == ("", 0)


def test_the_pack_keeps_the_message_of_a_later_duplicate_on_the_line_it_keeps():
    """The pack's own s07a: the tool answers newest rows, s07a keeps the oldest of a duplicate."""
    from services.tests.test_ams_log_trace_support_view import _row, _s07a

    rows = [_row(1, status=409, ts_sec=1000), _row(2, status=409, ts_sec=1005, error_message="Hết hàng")]
    (line,) = _s07a(rows)["listed"]
    assert (line["id"], line["error_message"]) == ("mock-log-1", "Hết hàng")


def test_the_pack_keeps_the_message_of_a_later_failed_view():
    from services.tests.test_ams_log_trace_support_view import _row, _s07a

    view = {"importance": "view", "status": 400, "listed_action": "Xem đơn"}
    got = _s07a([_row(1, ts_sec=1000, **view), _row(2, ts_sec=9000, error_message="Không tìm thấy", **view)])
    assert got["failed_views"].endswith("· log mock-log-1 · ❌ Không tìm thấy")
