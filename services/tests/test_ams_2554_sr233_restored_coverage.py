"""SR-23.3: coverage of the old flow that still applies to the order-lookup flow (fix round 1, B-5)."""
import itertools

from services.tests.test_ams_2085_sr233_pack import (
    FOUND, W2, _cases, _load, _records, _run_case, _steps, compile_workflows,
)

TOOLS = {"mcp_jira_jira_get_issue", "mcp_ict_order_read_get_order_check_snapshot",
         "mcp_ict_einvoice_read_get_e_invoice_by_trans_code",
         "mcp_ict_einvoice_read_get_temp_e_invoice_by_trans_code"}
STOPS = ("jira_unread", "missing_info", "stale_order", "no_monitor", "lookup_denied", "lookup_error",
         "order_not_found")
ISSUED = {"einvoice_issued", "einvoice_issued_unchecked", "mismatch_found", "einvoice_not_compared"}
CHECK = "outputs.s03a_detect.decisions.0.check_id"
FACTS = "outputs.s02e_einvoice_facts.rows_derived.0."


def test_reads_are_the_aegis_tools_and_nothing_is_written():
    """The exact set of tools (all read-only) and zero writes in every recorded case."""
    steps = _steps()
    tools = {s["skill_ref"]["skill_id"] for s in steps.values() if s["skill_ref"]["skill_id"].startswith("mcp_")}
    assert tools == TOOLS
    for sid in ("s01a_get_order_check_snapshot", "s02a_get_einvoice_by_trans_code",
                "s02b_get_temp_einvoice_by_trans_code"):
        assert steps[sid]["for_each"]["on_item_error"] == "continue"  # degrade to a resolvable stop
    pack = _load(W2)
    server = next(s for s in pack["mcp_servers"] if s["server_key"] == "ict-einvoice-read")
    assert (server["allow_tools"], server["token_strategy"], server["transport"]) == (
        ["getEInvoiceByTransCode", "getTempEInvoiceByTransCode"], "user", "aegis")
    order = next(s for s in pack["mcp_servers"] if s["server_key"] == "ict-order-read")
    assert "getOrderCheckSnapshot" in order["allow_tools"] and order["transport"] == "aegis"
    assert steps["s03e_handoff"]["params"]["target_workflow"] == "wf_ams_w1_02"
    cases = _cases()
    assert all(c["expect"]["decisions"]["writes"] == 0 for c in cases.values())
    # nothing but the four read tools is ever named by a golden expectation
    called = {k.split(".", 2)[1] for c in cases.values() for k in c["expect"]["decisions"] if k.startswith("calls.")}
    assert called == {"ict-order-read", "ict-einvoice-read", "jira"}


def test_conclusions_are_exclusive_and_cover_every_reachable_fact_row():
    rules = _steps()["s03a_detect"]["params"]["rules"]
    assert {r["id"] for r in rules} == set(STOPS) | {
        "order_not_completed", "einvoice_not_read", "mismatch_found", "einvoice_temp_only",
        "einvoice_not_compared", "einvoice_issued_unchecked", "einvoice_issued"}

    def hits(row):
        return [r["id"] for r in rules if all(
            row[c["column"]] > c["value"] if c["op"] == ">" else row[c["column"]] == c["value"]
            for c in r["conditions"])]

    for stop in STOPS:  # every stop wins whatever the e-invoice columns say
        for state in itertools.product((0, 1), repeat=3):
            row = {"order_verdict": stop, "order_found": 0, "complete": state[0], "completed": 0,
                   "unread": state[1], "issued": state[2], "temp_only": 0, "not_compared": 0, "unchecked": 0,
                   "mismatches": 0}
            assert hits(row) == [stop], (stop, state)
    states = {"issued": dict(issued=1, not_compared=0, unchecked=0, temp_only=0, unread=0),
              "issued_unchecked": dict(issued=1, not_compared=0, unchecked=1, temp_only=0, unread=0),
              "issued_not_original": dict(issued=1, not_compared=1, unchecked=0, temp_only=0, unread=0),
              "temp_only": dict(issued=0, not_compared=0, unchecked=0, temp_only=1, unread=0),
              "unread": dict(issued=0, not_compared=0, unchecked=0, temp_only=0, unread=1)}
    for completed, state, mismatches in itertools.product((0, 1), states, (0, 1, 2)):
        if state != "issued" and mismatches:
            continue  # unreachable: a mismatch needs a compared created-new invoice
        row = {"order_verdict": "order_read", "order_found": 1, "complete": 1, "completed": completed,
               "mismatches": mismatches, **states[state]}
        expected = {"issued": "mismatch_found" if mismatches else "einvoice_issued",
                    "issued_unchecked": "einvoice_issued_unchecked", "issued_not_original": "einvoice_not_compared",
                    "temp_only": "einvoice_temp_only", "unread": "einvoice_not_read"}[state]
        assert hits(row) == [expected if completed else "order_not_completed"], row
    # a read order never reaches the e-invoice verdicts without the facts that decide them
    row = {"order_verdict": "order_read", "order_found": 1, "complete": 1, "completed": 1, "mismatches": 0,
           **states["issued"]}
    assert hits(row) == ["einvoice_issued"]


def test_the_issue_kind_is_decoded_exactly_never_by_truncation():
    """invoiceType is an integer code (1 new, 2 replacement, 3 cancelled, 4 adjusted). Anything else
    (1.5, true, 5, text) is never read as «tạo mới»; an absent type is «không rõ loại phát hành»."""
    from services.runtime.specs.expr_engine import ExprEngine

    expr = {d["as"]: d["expr"] for d in _steps()["s02e_einvoice_facts"]["params"]["derivations"]}["issue_kind_text"]

    def kind(doc):
        return ExprEngine().evaluate(expr, {"col": {"einvoice_doc": doc}})

    for code, word in ((1, "tạo mới"), (2, "thay thế"), (3, "huỷ"), (4, "điều chỉnh"), ("2", "thay thế"), (1.0, "tạo mới")):
        assert kind({"invoiceType": code}) == word, code
    for odd in (1.5, 2.9, True, 5, "abc", "", [1], {"a": 1}):
        assert kind({"invoiceType": odd}).startswith("loại phát hành"), odd
    assert kind({"invoiceType": None}) == kind({"numBill": "1"}) == "không rõ loại phát hành"
    assert kind(None) == ""


def test_malformed_invoice_types_are_not_compared_by_the_live_workflow():
    definitions = compile_workflows(_load(W2), "fptshop")

    _, run = _run_case(FOUND, definitions)
    row = _records(run, "s02e_einvoice_facts")[0]
    assert row["original_issue"] == 1 and row["issue_kind_text"] == "tạo mới"
    for case in ("d5_replacement_invoice_shown_not_passed", "d6_cancelled_invoice_not_compared",
                 "d7_adjusted_invoice_not_compared", "d8_invoice_without_type_not_compared"):
        _, run = _run_case(case, definitions)
        row = _records(run, "s02e_einvoice_facts")[0]
        assert (row["original_issue"], row["number_checked"], row["date_checked"], row["mismatches"]) == (0, 0, 0, 0), case
        assert _records(run, "s03a_detect", "decisions")[0]["check_id"] == "einvoice_not_compared", case


def _scope(number_checked, date_checked, number_why, date_why):
    from services.runtime.specs.expr_engine import ExprEngine

    expr = next(d["expr"] for d in _steps()["s02e_einvoice_facts"]["params"]["derivations"]
                if d["as"] == "compare_scope")
    return ExprEngine().evaluate(expr, {"col": {"number_checked": number_checked, "date_checked": date_checked,
                                               "number_why": number_why, "date_why": date_why}})


def test_the_comparison_scope_is_derived_from_the_deciding_columns_only():
    why = ("lý do số", "lý do ngày")
    assert _scope(1, 1, *why) == "đã so: số hóa đơn, ngày hóa đơn"
    assert _scope(1, 0, *why) == "đã so: số hóa đơn; chưa so: ngày hóa đơn — lý do ngày"
    assert _scope(0, 1, *why) == "đã so: ngày hóa đơn; chưa so: số hóa đơn — lý do số"
    assert _scope(0, 0, *why) == "chưa so được mục nào: số hóa đơn — lý do số; ngày hóa đơn — lý do ngày"
    expr = next(d["expr"] for d in _steps()["s02e_einvoice_facts"]["params"]["derivations"]
                if d["as"] == "compare_scope")
    for column in ("number_checked", "date_checked", "number_why", "date_why"):
        assert f"col['{column}']" in expr
    assert "phiếu không nêu" not in expr and "không đọc được" not in expr  # the words live in the *_why columns


def test_every_issued_outcome_of_the_golden_pins_a_scope_consistent_with_its_checks():
    pinned = {}
    for name, case in _cases().items():
        decisions = case["expect"]["decisions"]
        if decisions.get(CHECK) not in ISSUED:
            continue
        assert FACTS + "compare_scope" in decisions, name
        pinned[name] = decisions
    assert len(pinned) >= 12
    for name, decisions in pinned.items():
        scope = decisions[FACTS + "compare_scope"]
        compared = decisions[CHECK] in {"einvoice_issued", "mismatch_found"}
        assert scope.startswith("đã so: ") == compared, (name, scope)
        if decisions[CHECK] == "einvoice_issued_unchecked":
            assert scope.startswith("chưa so được mục nào: "), (name, scope)
    assert {d[CHECK] for d in pinned.values()} == ISSUED
