"""A compiled SR-23.3 run independently checks the ticket before calling sales."""
from services.tests.test_ams_2085_sr233_pack import (
    FOUND, GOLDEN, READ, TENANT, W2, _cases, _load, _records, _run_case, compile_workflows,
)


def test_wrong_order_scanner_examples_cannot_start_a_snapshot_or_an_invoice_read():
    definitions = compile_workflows(_load(W2), TENANT)
    scanner = _cases(GOLDEN.with_name("wf_ams_w1_01.jsonl"))
    for name in (
        "wiki_invoice_continuation", "invoice_nested_number", "invoice_nested_references",
        "email_lookup_code_block", "transaction_containing_order", "transaction_denies_order",
        "order_on_following_line", "bare_digits", "short_order_label", "waybill_label",
        "invoice_label_cannot_supply_order", "invoice_number_cannot_supply_order",
        "requester_corrects_order", "conflicting_orders",
    ):
        case = scanner[f"sr233_{name}"]
        jira = case["mock"]["records"]["jira"][0]["outputs"]["jira_get_issue"]
        # No incoming order: a mistaken extraction would immediately be eligible for a read.
        engine, run = _run_case("a_missing_info", definitions, edit_issue=lambda issue: issue.update(
            description=jira["description"], reporter=jira["reporter"], comments=jira["comments"]))
        facts = _records(run, "s00b_ticket_facts")[0]
        assert (facts["code"], facts["present"], facts["pre_stop"]) == ("", [0, 1, 1, 1, 1], "missing_info"), name
        assert run["outputs"][READ]["count"] == 0, name
        for server in ("ict-order-read", "ict-einvoice-read"):
            assert not engine.mocks.state(server).stats()["calls"], (name, server)


def test_an_invalid_monitor_follows_the_missing_monitor_path_before_any_sales_read():
    definitions = compile_workflows(_load(W2), TENANT)
    for address in ("bad..name@example.org", "<a@example.org>", "a@-bad.org", "a@example.org]", "", "abc", "[~70480]", "a b@example.org", "a@", "@example.org", "a@@example.org"):
        engine, run = _run_case(FOUND, definitions, edit_issue=lambda issue: issue.update(monitor_email=address))
        facts = _records(run, "s00b_ticket_facts")[0]
        assert (facts["complete"], facts["lookup"], facts["pre_stop"]) == (1, [], "no_monitor"), address
        assert _records(run, "s03a_detect", "decisions")[0]["check_id"] == "no_monitor"
        for server in ("ict-order-read", "ict-einvoice-read"):
            assert not engine.mocks.state(server).stats()["calls"], (address, server)


# ------------------------------------------------------------------ one order rule in the three places
N, X = "31438106119179359339316", "31438106119179359339317"
_T = "Thời gian tạo, hoàn tất đơn hàng: 25/11/2026 10:20; 11:30"
_I = "Thông tin hóa đơn điện tử: 0000123"
_U = "Mã user thao tác: 106119"
_G = "Mong muốn: kiểm tra giúp thời gian xuất hoá đơn điện tử của đơn hàng"
REST = "\n".join((_T, _I, _U, _G))
WHOLE = f"Số đơn hàng: {N}\n{REST}"


def _case(text, bits, code="", comment=None):
    comments = [] if comment is None else [{"body": comment, "author": "requester", "created": "2026-11-26T00:00:00Z"}]
    return (text, comments, bits, code)


ORDER_RULE_CASES = {
    # every ORDER label, separator and markup the coordinator listed
    "label_colon": _case(WHOLE, "11111", N),
    "label_dash": _case(f"Số đơn hàng - {N}\n{REST}", "11111", N),
    "label_equal": _case(f"Mã đơn hàng = {N}\n{REST}", "11111", N),
    "label_tab": _case(WHOLE.replace("hàng: ", "hàng:\t", 1), "11111", N),
    "label_words_between": _case(f"Số đơn giao dịch: {N}\n{REST}", "11111", N),
    "label_so_plain": _case(f"Mã SO {N}\n{REST}", "11111", N),
    "label_so_colon": _case(f"Số SO: {N}\n{REST}", "11111", N),
    "label_parenthesis": _case(f"Số đơn hàng (SO): {N}\n{REST}", "11111", N),
    "label_after_so": _case(f"Đơn hàng số {N}\n{REST}", "11111", N),
    "wiki_bold": _case("\n".join(("*" + s.split(":")[0] + ":* " + s.split(":", 1)[1].strip()) for s in WHOLE.splitlines()), "11111", N),
    "colour_macro": _case(WHOLE.replace(N, "{color:#172b4d}" + N + "{color}"), "11111", N),
    "unicode_bullets": _case("\n".join("• " + s for s in WHOLE.splitlines()), "11111", N),
    "numbered_bullets": _case("\n".join(f"{i}. {s}" for i, s in enumerate(WHOLE.splitlines(), 1)), "11111", N),
    "requester_shorthand": _case(REST, "11111", N, comment=f"Em gửi mã đơn ạ: {N}"),
    "same_number_twice": _case(WHOLE, "11111", N, comment=f"Em xác nhận số đơn hàng: {N}"),
    "answer_in_comment": _case(f"Số đơn hàng:\n{REST}", "11111", N, comment=f"Em bổ sung:\nMã đơn hàng: {N}"),
    "order_and_waybill": _case(f"{WHOLE}\nMã vận đơn: {X}", "11111", N),
    "order_and_bare_number": _case(f"{WHOLE}\n{X}", "11111", N),
    "order_and_invoice_code": _case(f"{WHOLE}\nMã hóa đơn: {X}", "11111", N),
    "order_and_transaction": _case(f"{WHOLE}\nMã giao dịch: {X}", "11111", N),
    # not an order source: the order stays missing, so nothing is read
    "digits_on_next_line": _case(f"Số đơn hàng:\n{N}\n{REST}", "01111"),
    "wiki_order_next_line": _case(f"*Số đơn:*\n{N}\n{REST}", "01111"),
    "colour_around_label": _case(f"{{color:red}}Mã đơn{{color}}: {N}\n{REST}", "11111", N),
    "bare_digits": _case(f"{N}\n{REST}", "01111"),
    "digits_after_check": _case(f"Check đơn {N}\n{REST}", "01111"),
    "short_label_without_code": _case(f"Đơn {N}\n{REST}", "01111"),
    "order_abbreviation": _case(f"Số ĐH: {N}\n{REST}", "01111"),
    "bare_so": _case(f"SO: {N}\n{REST}", "01111"),
    "waybill_only": _case(f"Mã vận đơn: {N}\n{REST}", "01111"),
    "invoice_code_inline": _case(f"Mã hóa đơn: {N}\n{REST}", "01111"),
    "invoice_code_wiki_next_line": _case(f"*Mã hóa đơn:*\n{N}\n{REST}", "01111"),
    "invoice_header_number": _case(f"Thông tin hóa đơn điện tử: Số: {N}\n{REST.replace(_I, 'Thông tin hóa đơn điện tử: chưa xuất')}", "01111"),
    "invoice_header_two_references": _case(
        f"Thông tin hóa đơn điện tử: mã HĐĐT {N} / số: {N}\n{REST.replace(_I, 'Thông tin hóa đơn điện tử: chưa xuất')}", "01111"),
    "email_lookup_code_block": _case(f"Mã tra cứu trên email:\n{{code}}\n{N}\n{{code}}\n{REST}", "01111"),
    "transaction_containing_order": _case(f"Mã giao dịch đơn hàng: {N}\n{REST}", "01111"),
    "transaction_denying_order": _case(f"Mã giao dịch gốc, không phải đơn: {N}\n{REST}", "01111"),
    "phone_label": _case(f"Số điện thoại: {N}\n{REST}", "01111"),
    # two different labelled values = a conflict: ask once at every gate
    "requester_corrects_order": _case(WHOLE, "01111", "", comment=f"Số đơn đúng: {X}"),
    "two_labelled_orders": _case(f"{WHOLE}\nMã đơn hàng: {X}", "01111", ""),
}


def _order_rule_rows():
    from services.tests import test_ams_2085_sr233_pack as pack

    return [dict(use_case="SR-23.3", required=pack._required_rows(), provided={}, description=text, summary="",
                 comments=comments, attachments=[], agent_comment_times=[])
            for text, comments, *_ in ORDER_RULE_CASES.values()]


def _derive(step, rows):
    import asyncio

    import pandas as pd

    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    frame = pd.DataFrame(rows)
    return asyncio.run(derive_column.execute(step["params"], frame, OpContext(expr=ExprEngine()))).to_dict("records")


def ticket_required_check(rows):
    from services.tests import test_ams_2077_sr223_routing as routing
    from services.tests import test_ams_2085_sr233_pack as pack
    from services.tests._ams_required_check import required_check

    step = pack._steps()["s00l_line_values"]
    assert step["params"] == routing._steps()["s03l_line_values"]["params"]
    prepared = _derive(step, [dict(reporter="requester", reporter_name="", supplied="", excluded_indexes="", **row) for row in rows])
    return required_check([dict(row, required=values["required"], provided={"order_code": values["order_code"]})
                           for row, values in zip(rows, prepared, strict=True)])


def test_one_order_rule_holds_in_the_gate_the_w1_value_step_and_the_w2_facts():
    from services.tests import test_ams_2077_sr223_routing as routing
    from services.tests import test_ams_2085_sr233_pack as pack

    gate = ticket_required_check(_order_rule_rows())
    w1_step, w2_step = routing._steps()["s03r_required_values"], pack._steps()["s00b_ticket_facts"]
    rows = [dict(rules=g["rules"], initial_present=g["present"], text=g["text"], ticket_raw=g["ticket_raw"],
                 provided=g["provided"]) for g in gate]
    w1 = _derive(w1_step, rows)
    patterns = {k: w2_step["inputs"]["rows"][0][k] for k in ("number_date", "date_label")}
    w2 = _derive(w2_step, [dict(row, key=g["key"], incoming_so="", monitor_email_raw="monitor@mock.example",
                                ticket_error="", **patterns) for row, g in zip(rows, gate, strict=True)])
    for (name, (_, _, bits, code)), g, a, b in zip(ORDER_RULE_CASES.items(), gate, w1, w2, strict=True):
        assert "".join(map(str, g["present"])) == bits, (name, "gate")
        assert "".join(map(str, a["present"])) == bits, (name, "W1")
        assert "".join(map(str, b["present"])) == bits, (name, "W2")
        assert a["values"].get("order_code", "") == code and b["code"] == code, name
        assert b["ready"] == (1 if bits == "11111" else 0), name


def test_order_comments_must_come_from_the_requester_and_survive_the_jira_write_ledger():
    definitions = compile_workflows(_load(W2), TENANT)
    case = "a_missing_info"
    key = _cases()[case]["trigger"]["inputs"]["issue_key"]
    when = "2026-11-29T12:00:00.000+0700"
    ledger = {"tenant_id": TENANT, "status": "succeeded", "tool_name": "jira_add_comment",
              "request_redacted": {"issue_key": key}, "response_redacted": {"created": when, "id": "98501"}}
    for author, history, expected in (("nv.mau23", [], N), ("other", [], ""), ("nv.mau23", [ledger], "")):
        def edit(issue):
            issue.update(description=REST, comments=[{"author": author, "created": when, "body": f"Mã đơn: {N}"}])

        engine, run = _run_case(case, definitions, edit_issue=edit, ledger=history)
        assert _records(run, "s00r_required")[0]["present"][0] == bool(expected)
        assert _records(run, "s00b_ticket_facts")[0]["code"] == expected
        assert sum(engine.mocks.state("ict-order-read").stats()["calls"].values()) == bool(expected)


def test_invoice_number_and_date_candidates_keep_leading_zeros_and_respect_boundaries():
    from services.tests import test_ams_2085_sr233_pack as pack

    step = pack._steps()["s00b_ticket_facts"]
    patterns = {k: step["inputs"]["rows"][0][k] for k in ("number_date", "date_label")}
    for content, numbers, dates in (
        ("số 0000123 ngày 25/11/2026, ký hiệu C26TYY", ["0000123"], ["25/11/2026"]),
        ("0000123 / ký hiệu C26TYY", ["0000123"], []),
        ("số 0000123 ký hiệu C26TYY ngày 25/11/2026", ["0000123"], ["25/11/2026"]),
        ("số 00001234567 ngày 25/11/2026", [], []),
        ("số 0000123 ngày 25/11/20260", [], []),
        ("0000123 lần", [], []),
        ("Sai tên công ty: phải là Công ty CP ABC", [], []),
    ):
        row = _order_rule_rows()[0] | {"description": WHOLE.replace(_I, f"Thông tin hóa đơn điện tử: {content}")}
        (g,) = ticket_required_check([row])
        assert g["present"] == [1] * 5, content
        (facts,) = _derive(step, [dict(rules=g["rules"], initial_present=g["present"], provided=g["provided"],
                                       key=g["key"], text=g["text"], ticket_raw=g["ticket_raw"], incoming_so="",
                                       monitor_email_raw="monitor@mock.example", ticket_error="", **patterns)])
        assert (facts["invoice_numbers"], facts["invoice_dates"]) == (numbers, dates), content
