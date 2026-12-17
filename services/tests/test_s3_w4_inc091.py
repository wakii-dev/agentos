"""INC-09.1 1.21.0 on aegis (spec ams-inc-09-1-aegis, #2176 / #3039 / #3215 / #3253 / #3328 / #3340) — the shipped W4
pack, offline and PURE (no PG, no conftest: ``pytest --noconftest``).

Pinned (red when the property is broken):
  * no log step, server, table or variable (R-41, 11.A); the reads are the ticket (owner credential) and, AS THE
    TICKET'S MONITOR (for_each actor_from + item_actor_sso), the order trace (at most ONE linked order), the warranty
    contracts and the return orders of the ORIGIN order (R-45, 11.E); the soft read is only the return read;
  * every rule constant comes from ams_w4_inc_09_1_constants through ONE step (no '7' / '3' literal in a rule,
    AD-76); the table installs (pack_tables) and "7" / "3" stay strings;
  * exactly ONE hand-off per conclusion route — WF-W1-02 (team: PL ICT1 classify-only, team ict ⇒ 1. Confirm) or
    WF-W1-04 (Monitor / requester, keep_status) — never both, and the no_handback tail never adds a second (no_handback.tail_handoff);
  * the texts of 11.D: «chưa tra log», no forbidden phrase, no Jira status name; ticket_note ≤ 3 900 on long data and still ends with «Kết luận … Hướng xử lý» (+ the picture line, #3253); ICT text cleaned of
    markup; every regex ≤ 200 characters;
  * the other six W4 workflows are unchanged vs the shipped base, ams_w4_conclusions keeps its 6 columns;
  * the new tool contracts declare only the fields of 11.L / 11.N (no contract number / barcode / IMEI / customer).
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
import subprocess

import pytest

from services.tests import _inc091_oracle as O
from services.tests import _inc091_pipeline as P

PACK_ID = "ams-w4-channel-integration-check"
WF = P.WF
READS = {"s01a_get_order_trace_by_order_code": ("ict-order-read", "getOrderTraceByOrderCode"),
         "s01c_get_linked_order": ("ict-order-read", "getOrderTraceByOrderCode"),
         "s03a_get_transactions_by_order_code": ("ict-warranty-read", "getWarrantyTransactionsByOrderCode"),
         "s05a_get_return_orders_by_order_code": ("ict-return-read", "getReturnOrdersByOrderCode")}
LOG_WORDS = ("s02", "s03c", "s03d", "ict-log-", "has_log", "log_failed", "unparsable", "failed_attempts",
             "other_block", "remark", "ams_w4_log_sources", "searchReturn", "searchPis")
FORBIDDEN = ("không có log", "không thấy bản ghi lỗi", "trong hạn lưu log", "đọc log lỗi", "đọc được log",
             "active claim", "products data not found", "boltech từ chối", "sau khi thử lại", "log center",
             "boltech đã hủy", "đã hủy thành công với boltech", "boltech đã được hủy",
             "hợp đồng bảo hành boltech liên quan đều đã được hủy", "chưa từng tách", "đơn không có boltech")
STATUS_RE = re.compile(r"(?i)(^|[^0-9])[0-9]{1,2}[.] *(open|re-open|reopen|confirm|in progress|testing|done|closed|"
                       r"resolved|cancel+ed)([^a-z]|$)")
ROUTES = ("team", "monitor", "requester", "none")


def _pack() -> dict:
    return P.load_pack()


def _wf(pack: dict) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == WF)


def _text(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)


# ── shape ─────────────────────────────────────────────────────────────────────────────────────────────────────
def test_version_status_and_the_five_servers_with_their_identity():
    pack = _pack()
    wf = _wf(pack)
    assert (wf["version"], wf["status"]) == ("1.21.0", "published")
    assert wf["definition"]["mcp_server_strategies"] == {
        "jira-requester-read": "skill_owner_secret", "ict-order-read": "item_actor_sso",
        "ict-warranty-read": "item_actor_sso", "ict-return-read": "item_actor_sso",
        "jira-files": "skill_owner_secret"}  # #3328: the pictures of the ticket (A8)
    by = {s["server_key"]: s for s in pack["mcp_servers"]}
    assert "getOrderTraceByOrderCode" in by["ict-order-read"]["allow_tools"]
    assert by["ict-warranty-read"]["allow_tools"] == ["getWarrantyTransactionsByOrderCode"]
    assert by["ict-return-read"]["allow_tools"] == ["getReturnOrdersByOrderCode"]
    for key in ("ict-order-read", "ict-warranty-read", "ict-return-read"):
        assert (by[key]["transport"], by[key]["delegation_level"]) == ("aegis", "L0"), key
        assert by[key]["base_url"].endswith(f"/mcp/{key}")
    assert not [k for k in by if k.startswith("ict-log")]


def test_no_log_step_server_table_or_variable():
    pack = _pack()
    text = _text(_wf(pack)["definition"]["steps"])
    assert [w for w in LOG_WORDS if w in text] == []
    assert "ams_w4_log_sources" not in {t["name"] for t in pack["tables"]}


def test_every_ict_read_runs_as_the_ticket_monitor_and_the_secondary_reads_are_soft():
    from services.tests._golden_fake_engine import compiled_definition

    st = P.steps(_pack())
    for sid in READS:
        fe = st[sid]["for_each"]
        assert (fe["actor_from"], fe["as"], fe["max_items"], fe["on_item_error"]) == (
            "${item.monitor_email}", "item", 1, "continue"), sid
    compiled = {s["id"]: s for s in compiled_definition(_pack(), WF)["steps"]}
    for sid, (server, tool) in READS.items():
        inputs = compiled[sid]["inputs"]
        assert (inputs["server"], inputs["tool"], inputs["compiled_effects"]) == (server, tool, "read"), sid
        assert ("on_tool_error" in inputs) == (sid in ("s03a_get_transactions_by_order_code",
                                                       "s05a_get_return_orders_by_order_code")), sid
    assert "on_tool_error" not in compiled["s00a_jira_get_issue"]["inputs"]  # A1: hard ticket read


def test_at_most_one_linked_order_and_warranty_returns_by_the_origin_code():
    st = P.steps(_pack())
    assert st["s01c_get_linked_order"]["for_each"]["over"] == "${s01b_trace.rows_derived.0.b_items}"
    assert st["s01c_get_linked_order"]["guard"] == "s01b_trace.rows_derived.0.need_b == 1"
    assert st["s03a_get_transactions_by_order_code"]["for_each"]["over"] == "${s01d_origin.rows_derived.0.lookup_items}"
    lookup = next(d for d in st["s01d_origin"]["params"]["derivations"] if d["as"] == "lookup_items")
    assert "'order_code': col['orig_code']" in lookup["expr"] and "order_codes" not in lookup["expr"]
    assert st["s05b_package_rows"]["inputs"]["rows"][0]["lookup"] == "${s01d_origin.rows_derived.0.orig_code}"
    reads = [s for s in st.values() if s.get("for_each") and "order_trace" in json.dumps(s.get("skill_ref"))]
    assert len(reads) == 2  # order A + one linked order, never a third


def test_the_rule_constants_come_only_from_the_constants_step():
    st = P.steps(_pack())
    for sid, step in st.items():
        if sid == "s00d_constants":
            continue
        for d in (step.get("params") or {}).get("derivations") or []:
            e = d["expr"]
            assert not re.search(r"== *'7'|== *'3'|!= *'3'|== *\"7\"|\[1, 2\]|== *13\b|== *4\b", e), (sid, d["as"])
    for sid in ("s01b_trace", "s01d_origin"):
        assert st[sid]["inputs"]["rows"][0]["k_split"] == "${s00d_constants.rows_derived.0.k_split}"
    assert st["s03b_contracts"]["inputs"]["rows"][0]["k_trans"] == "${s00d_constants.rows_derived.0.k_trans}"
    assert st["s00d_constants"]["inputs"]["rows"][0]["consts"] == "${table.ams_w4_inc_09_1_constants}"


def test_the_constants_table_installs_typed_and_a_number_for_a_string_is_refused():
    from services.runtime.workforce_seed.pack_tables import table_problems

    pack = _pack()
    t = next(x for x in pack["tables"] if x["name"] == "ams_w4_inc_09_1_constants")
    assert table_problems({"tables": [t]}) == []
    assert len(t["rows"]) == 1
    assert {c["name"]: c["type"] for c in t["columns"]}["split_order_type"] == "string"
    bad = copy.deepcopy(t)
    bad["rows"][0]["split_order_type"] = 7
    assert table_problems({"tables": [bad]})
    k = P.consts(pack)  # bound by name like install, read through the pack's own step
    assert k["k_split"] == "7" and isinstance(k["k_split"], str)
    assert k["k_trans"] == "3" and isinstance(k["k_trans"], str)


def test_a_constant_of_the_wrong_type_stops_the_run_at_the_constants_step():
    pack = copy.deepcopy(_pack())
    P.table(pack, "ams_w4_inc_09_1_constants")[0]["boltech_trans_type"] = 3
    with pytest.raises(Exception, match="sai kiểu"):
        P.consts(pack)


# ── exactly one hand-off ─────────────────────────────────────────────────────────────────────────────────────
def _handoffs(pack: dict) -> dict[str, dict]:
    return {sid: s for sid, s in P.steps(pack).items()
            if (s.get("skill_ref") or {}).get("skill_id") == "workflow_handoff"}


def handoffs_per_route(pack: dict) -> dict[str, list[str]]:
    from services.runtime.specs.guard import eval_guard_tristate

    out = {}
    for route in ROUTES:
        vars_ = {"s06b_pick": {"rows_derived": [{"route": route}]}}
        out[route] = sorted(sid for sid, s in _handoffs(pack).items() if eval_guard_tristate(s["guard"], vars_))
    return out


def test_exactly_one_hand_off_per_route_and_none_when_there_is_no_conclusion():
    assert handoffs_per_route(_pack()) == {"team": ["s06g_handoff"],
                                           "monitor": ["s06f_reply_handoff"], "requester": ["s06f_reply_handoff"],
                                           "none": []}


def test_two_hand_offs_running_together_is_caught():
    pack = copy.deepcopy(_pack())
    P.steps(pack)["s06f_reply_handoff"]["guard"] = "s06b_pick.rows_derived.0.route in ['monitor', 'requester', 'team']"
    assert handoffs_per_route(pack)["team"] == ["s06f_reply_handoff", "s06g_handoff"]


def test_the_routes_of_every_conclusion_are_a_known_route():
    rows = P.table(_pack(), "ams_w4_inc_09_1_guidance")
    assert {r["route"] for r in rows} <= set(ROUTES)
    by = {r["code"]: r["route"] for r in rows}
    assert by["C30"] == "team"
    assert {by[c] for c in ("C14", "C18", "B7", "B8", "B9", "B10", "C22", "B4a", "B4b", "B5", "B6", "B2")} == {"monitor"}
    assert {by[c] for c in ("A4", "A5", "A7", "A4m", "A5m", "B3a", "N1", "N2", "C31", "C32", "C33")} == {
        "requester"}
    assert not {"C5", "C6", "C7", "C9", "C12", "C16", "C17", "C19", "C20", "C21"} & set(by)  # #3215: dropped


def test_the_no_handback_tail_never_adds_a_second_hand_off():
    from services.runtime.specs.no_handback import tail_handoff

    contract = {"targets": ["wf_ams_w1_02", "wf_ams_w1_04"], "target_workflow": "wf_ams_w1_02",
                "handoff_inputs": {"issue_key": "FADS-1", "no_conclusion": True}, "reason_input": "no_conclusion_reason"}
    for target in ("wf_ams_w1_02", "wf_ams_w1_04"):
        results = {"s06": {"handoff": True, "target_workflow": target}}
        for status in ("succeeded", "degraded", "failed"):
            assert tail_handoff(contract, status=status, error="x", results=results) is None, (target, status)
    assert tail_handoff(contract, status="degraded", error="x", results={}) is not None  # route none: W1-02 asks AMS


def test_the_w1_02_hand_off_follows_the_no_error_pattern_and_the_w1_04_one_keeps_the_status():
    st = P.steps(_pack())
    g = st["s06g_handoff"]["params"]
    assert (g["target_workflow"], g["item_key"], g["single_card"]) == ("wf_ams_w1_02", "${issue_key}:conclusion", True)
    assert g["item_version"] == "${s00v_requester_version.rows_derived.0.version}"
    assert g["handoff_inputs"]["skip_narrative"] is True
    for k in ("pl_classify_only", "reply_only", "reply_to_testing"):  # #3215: a team hand-off is a plain hand-over
        assert g["handoff_inputs"][k] == "${s06e_ticket_text.rows_derived.0.handoff_" + k + "}"
    assert g["handoff_inputs"]["pl"] == "${s06b_pick.rows_derived.0.handoff_pl}"
    assert set(g["business_keys"]) >= {"assignee_team", "pl", "monitor", "ticket_note"}
    f = st["s06f_reply_handoff"]["params"]
    # #3060: also through WF-W1-02 (Epic), which hands on to WF-W1-04 keeping the status
    assert (f["target_workflow"], f["handoff_inputs"]["reply_only"], f["item_key"]) == (
        "wf_ams_w1_02", True, "${issue_key}:conclusion")
    assert f["handoff_inputs"]["pl_classify_only"] is True and "reply_to_testing" not in f["handoff_inputs"]
    assert "awaiting_requester" in f["business_keys"]  # #3215 Q6: no Due date when the requester must answer
    guide = {r["conclusion"]: r for r in P.table(_pack(), "ams_w4_inc_09_1_guidance")}
    assert (guide["return_open_handoff"]["pl"], guide["return_open_handoff"]["team"]) == ("ICT1", "ict")
    # #3215: the team is a TEAM key (W1-02 team_handover ⇒ its PIC), never a person named in this pack
    assert guide["return_open_handoff"]["team"] in ("ict", "")


# ── texts ────────────────────────────────────────────────────────────────────────────────────────────────────
def test_the_texts_say_chua_tra_log_and_name_no_forbidden_phrase_or_jira_status():
    rows = P.table(_pack(), "ams_w4_inc_09_1_guidance")
    for r in rows:
        blob = " ".join(str(r[k]) for k in ("reason", "guidance", "reply_result", "reply_cause", "reply_action"))
        low = blob.lower()
        assert [f for f in FORBIDDEN if f in low] == [], r["conclusion"]
        assert not STATUS_RE.search(blob), r["conclusion"]
        if "log" in low:
            assert "chưa tra log" in low, r["conclusion"]
        assert all(len(str(v)) <= 500 for v in r.values())
    st = P.steps(_pack())
    assert st["s06d_evidence"]["inputs"]["source_note"] == "${s06b_pick.rows_derived.0.source_note}"
    note = next(d for d in st["s06b_pick"]["params"]["derivations"] if d["as"] == "source_note")["expr"]
    assert "chưa tra log" not in note and "chưa đọc được hợp đồng bảo hành" in note


def test_every_regex_is_at_most_200_characters():
    text = _text(_wf(_pack())["definition"]["steps"])
    for m in re.finditer(r"regex_(?:match|extract|findall)\((?:[^,]+), '((?:[^'\\]|\\.)*)'", text):
        assert len(m.group(1).encode().decode("unicode_escape")) <= 200, m.group(1)[:80]


def _note(details, **over) -> dict:
    st = P.steps(_pack())
    row = {k: "" for k in st["s06e_ticket_text"]["inputs"]["rows"][0]}
    row.update({"route": "team", "reason": "Lý do [~x] {code}|y", "guidance": "Hướng xử lý mẫu.", "greeting": False,
                "details": details, "order_code": P.load_pack() and "000000000000000000000011",
                "orig_code": "000000000000000000000011", "split_code": "000000000000000000000022",
                "order_status": "Hoàn tất " * 20, "pay": "Tiền mặt, " * 40,
                "evidence_ref": "minio://x", "evidence_filename": "boltech-evidence-run_0000000000000000.png",
                "typed_note": "", "reporter": "nv.mau", "reporter_name": "nv.mau",
                **over})
    return P.derive(st["s06e_ticket_text"], [row])[0]


def test_ticket_note_stays_within_3900_with_two_codes_and_long_package_data_and_keeps_the_conclusion():
    long = ["gói 009%05d (Đặc quyền [ưu đãi] {combo} | dài " % i + "x" * 300 + ")" for i in range(300)]
    for details in (long, [], ["gói 00925035 (BH): Đã trả xong"]):
        n = _note(details)["ticket_note"]
        assert len(n) <= 3900
        assert "*Kết luận:* " in n and "*Hướng xử lý:* " in n and n.endswith("|thumbnail!")  # #3253
        assert "000000000000000000000011" in n and "000000000000000000000022" in n
    n = _note(long)["ticket_note"]
    # #3253: the only «|» is the picture line's own; ICT text can add none
    assert "[~" not in n and "{" not in n and "[ưu" not in n and n.count("|") == 1 and n.count("!") == 2


def test_the_ticket_note_and_the_image_show_the_vietnamese_status_never_the_english_upstream_name():
    """#3215 (review P2-1): the real system names the status in English (Completed / FullReturn / PartialReturn); the
    name the team and the requester read comes from the CODE through ams_w4_status_map (read only)."""
    st = P.steps(_pack())
    ref = "${s01d_origin.rows_derived.0.order_status}"
    assert st["s06e_ticket_text"]["inputs"]["rows"][0]["order_status"] == ref
    assert st["s06d_evidence"]["inputs"]["header"][0]["order_status"] == ref
    pl = P.Pipeline(_pack())
    for code, upstream, vi in ((3, "FullReturn", "Trả hàng toàn phần"), (5, "PartialReturn", "Trả hàng một phần"),
                               (4, "Completed", "Hoàn tất")):
        shown = pl.trace(O.order(O.A, orderStatus=code, orderStatusName=upstream), None, "ok")["order_status"]
        note = _note(["gói 00925035 (BH): Đang chờ"], order_status=shown)["ticket_note"]
        assert f"Trạng thái đơn: {vi};" in note and upstream not in note, (code, note[:200])


def test_the_requester_reply_has_no_markup_a_greeting_and_waits_for_the_requester():
    r = _note([], route="requester", greeting=True, reply_result="Kết quả [~a] {b}", reply_cause="Nguyên nhân",
              reply_action="Việc cần làm")
    assert r["reply_greeting"] == "Dear anh/chị [~nv.mau],"
    assert "[~a]" not in r["result_c"] and "{b}" not in r["result_c"]
    assert r["awaiting_requester"] is True  # #3215 Q6: Bước 8 sends no Due date
    assert _note([], route="monitor")["awaiting_requester"] is False
    t = _note([], route="team")  # a team hand-over is plain: no classify-only / reply-only / testing flags
    assert (t["handoff_pl_classify_only"], t["handoff_reply_only"], t["handoff_reply_to_testing"]) == (False,) * 3


# ── the rest of the pack is unchanged ─────────────────────────────────────────────────────────────────────────
#: origin/ci under #3060 (INC-09.1 and INC-18.1 changed together). A fixed commit, not HEAD / origin/ci: once the change is committed (or merged) those refs
#: already hold it and the diff below would be empty.
BASE_SHA = "bb8585342e68db468fee47685ceca7a5744a329e"


def _base() -> dict:
    out = subprocess.run(["git", "show", f"{BASE_SHA}:services/runtime/workforce_seed/packs/{PACK_ID}.json"],
                         cwd=P.ROOT, capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def _h(obj) -> str:
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def test_only_the_inc_09_1_workflow_and_its_guidance_table_changed():
    base, new = _base(), _pack()
    assert [w["id"] for w in base["workflows"]] == [w["id"] for w in new["workflows"]]
    for b, n in zip(base["workflows"], new["workflows"]):
        if b["id"] not in (WF, "wf_ams_inc_18_1", "wf_ams_inc_02_1"):  # 02.1: #3183
            assert _h(b) == _h(n), b["id"]
    bt, nt = {t["name"]: t for t in base["tables"]}, {t["name"]: t for t in new["tables"]}
    assert set(bt) == set(nt)
    assert [k for k in bt if bt[k] != nt[k]] == [
        "ams_w4_inc_09_1_constants", "ams_w4_inc_09_1_guidance", "ams_w4_inc_18_1_conclusions"]
    assert {k: v for k, v in base.items() if k not in ("workflows", "tables", "_comment")} == \
        {k: v for k, v in new.items() if k not in ("workflows", "tables", "_comment")}
    assert new["_comment"][-len(base["_comment"]):] == base["_comment"]


# ── tool contracts ───────────────────────────────────────────────────────────────────────────────────────────
NO_FIELD = ("barcode", "imei", "serial", "customer", "phone", "email", "employee", "createdby",
            "amount", "total", "price", "paymentcode", "transactionvendor")


def _names(node):
    if isinstance(node, dict):
        for k, v in (node.get("properties") or {}).items():
            yield k
            yield from _names(v)
        for key in ("items",):
            if isinstance(node.get(key), dict):
                yield from _names(node[key])
        for br in node.get("anyOf") or []:
            yield from _names(br)


@pytest.mark.parametrize(("server", "tool"), sorted(set(READS.values())))
def test_the_new_tool_contracts_carry_no_sensitive_field_and_close_every_object(server, tool):
    doc = json.loads((P.ROOT / "tools/mcp_mock/fixtures" / f"{server}.json").read_text(encoding="utf-8"))
    schema = next(t for t in doc["tools"] if t["name"] == tool)["output_schema"]
    # contractNumberProvider is the spec-12 allowlisted source field (dropped inside s03b — see the egress test)
    assert [n for n in _names(schema)
            if n != "contractNumberProvider" and any(f in n.lower() for f in NO_FIELD)] == []

    def objects(node):
        if isinstance(node, dict):
            if node.get("type") == "object" or "properties" in node:
                yield node
            for v in list((node.get("properties") or {}).values()) + [node.get("items")] + list(node.get("anyOf") or []):
                yield from objects(v)
    assert all(o.get("additionalProperties") is False for o in objects(schema))


def test_only_the_fields_of_11n_are_widened():
    doc = json.loads((P.ROOT / "tools/mcp_mock/fixtures/ict-order-read.json").read_text(encoding="utf-8"))
    p = next(t for t in doc["tools"] if t["name"] == "getOrderTraceByOrderCode")["output_schema"]["properties"]
    wide = ["string", "integer", "number", "boolean", "null"]
    assert p["orderType"]["type"] == p["orderIdBase"]["type"] == wide
    assert p["details"]["anyOf"][0]["items"]["properties"]["quantity"]["type"] == wide
    assert (p["orderCode"]["type"], p["orderStatus"]["type"]) == (["string", "null"], ["integer", "number", "null"])  # C-09: aegis openapi orderStatus number
    assert p["details"]["anyOf"][0]["items"]["properties"]["itemCode"]["type"] == ["string", "null"]
    doc = json.loads((P.ROOT / "tools/mcp_mock/fixtures/ict-warranty-read.json").read_text(encoding="utf-8"))
    tool = doc["tools"][0]
    assert tool["name"] == "getWarrantyTransactionsByOrderCode"
    props = tool["input_schema"]["properties"]
    assert list(props) == ["orderCode"] and tool["input_schema"]["required"] == ["orderCode"]  # #3151: aegis !538
    order_codes = props["orderCode"]
    assert order_codes["type"] == "string"
    # the 20–25-digit constraint lives in the description (the ict-order-read precedent): a
    # `pattern` here would block the stock engine's example_value synthesis (owner 07/12 —
    # no shared-engine change; aegis frt-guard tool-args enforces the declared schema, ADR-029,
    # and the workflow's s00c gate keeps ^[0-9]{20,25}(?!\n)$)
    assert "pattern" not in order_codes and "items" not in order_codes
    assert "20" in order_codes["description"]
    item = tool["output_schema"]["properties"]["items"]["items"]
    assert list(item["properties"]) == ["orderCode", "warrantyItemCode", "warrantyItemName", "statusCode",
                                        "statusName", "providerName", "startDate", "endDate", "transType",
                                        "contractNumberProvider"]
    assert item["properties"]["transType"]["type"] == ["string", "integer", "boolean", "null"]
    assert "type" not in item["properties"]["contractNumberProvider"]  # wrong type ⇒ hpc null, not a fault
    assert (item["properties"]["statusCode"]["type"], item["properties"]["warrantyItemCode"]["type"]) == (
        ["integer", "null"], "string")


def test_the_warranty_call_sends_the_one_string_orderCode_aegis_558_needs():
    """#3151 / aegis !538: the warranty skill's input is ONE string `order_code`, bound to the tool arg
    `orderCode` (aegis wraps [code] for the upstream itself, like ict-return-read); the hub's
    render_arguments passes it untouched, the tool's input gate accepts it, and the STOCK contract
    trial proves the call. The old array arg `orderCodes` is refused by the gate."""
    from services.runtime.skills.contract_trial import bind_usage, trial
    from services.runtime.tools.mcp_arg_format import render_arguments
    from services.runtime.workforce_seed import load_pack
    import tools.mcp_mock as mock
    from tools.mcp_mock import load_fixture

    entry = next(e for e in load_pack("library-ict-sales")["skills"]
                 if e["skill_id"] == "mcp_ict_warranty_read_get_warranty_transactions_by_order_code")
    assert entry["version"] == "1.0.0" and [p["name"] for p in entry["parameters"]] == ["order_code"]
    spec = bind_usage(entry, {"order_code": "000000000000000000000011"})
    args = spec["operations"][0]["params"]["arguments"]
    assert args == {"orderCode": "000000000000000000000011"}  # one string, not an array
    schema = next(t for t in load_fixture("ict-warranty-read")["tools"]
                  if t["name"] == "getWarrantyTransactionsByOrderCode")["input_schema"]
    assert render_arguments(args, schema) == args
    mock.validate_arguments("ict-warranty-read", "getWarrantyTransactionsByOrderCode", args)
    assert trial(mock, entry)
    with pytest.raises(Exception):  # the retired array shape must not pass the tool's input gate
        mock.validate_arguments("ict-warranty-read", "getWarrantyTransactionsByOrderCode",
                                {"orderCodes": ["000000000000000000000011"]})


def test_the_pipeline_step_binds_one_code_to_the_new_skill_input():
    """#3151: s03a passes `order_code` (the item's one code) to warranty skill ..._order_code 1.0.0 — red if the step
    goes back to the array `order_codes` of 1.1.0."""
    st = P.steps(_pack())["s03a_get_transactions_by_order_code"]
    assert st["params"] == {"order_code": "${item.order_code}"}
    assert st["skill_ref"] == {"skill_id": "mcp_ict_warranty_read_get_warranty_transactions_by_order_code",
                               "version": "1.0.0"}


# ── deliberate structure errors (brief: log step back, actor_from dropped, contract by the split code) ────────
def test_a_log_step_added_back_is_caught():
    pack = copy.deepcopy(_pack())
    _wf(pack)["definition"]["steps"].insert(6, {"id": "s02a_search_return_complete_logs", "type": "ai_generated",
                                                "skill_ref": {"skill_id": "mcp_ict_log_read_search_return_complete_logs",
                                                              "version": "1.1.0"}})
    assert [w for w in LOG_WORDS if w in _text(_wf(pack)["definition"]["steps"])]


def test_dropping_actor_from_is_caught():
    pack = copy.deepcopy(_pack())
    P.steps(pack)["s03a_get_transactions_by_order_code"]["for_each"].pop("actor_from")
    missing = [sid for sid in READS if "actor_from" not in P.steps(pack)[sid]["for_each"]]
    assert missing == ["s03a_get_transactions_by_order_code"]
