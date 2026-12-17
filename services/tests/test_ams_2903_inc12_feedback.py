"""#2903 (spec ams-inc-12-ams-feedback, AMS feedback 09/12) — wf_ams_inc_12_1 2.5.0 / 12_2 1.5.0.

Offline (no DB): the shipped packs' own expressions. Locked here: Epic FADS-20845 (scan rows +
conclusion table + hand-off), no check-table PNG anywhere, the short «ask for more» comment for
``need_code`` / ``need_info`` only. The shipped pack, the draft, the overlay and the tool binding
say the same thing (``finish == pack`` cannot be the gate: it is red on ci before this change).
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.operations import derive_column
from services.runtime.operations.base import OpContext
from services.runtime.specs.expr_engine import ExprEngine, evaluate
from services.tests._golden_fake_engine import compile_workflows, run_golden
from services.tests._pack_step_params import effective_steps
from services.tests._w3_inc121_doubles import doubles as inc121_doubles
from services.tests._w3_inc122_doubles import doubles as inc122_doubles

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
W3, W1 = "ams-w3-finance-reconciliation", "ams-w1-ticket-coordination"
WF121, WF122 = "wf_ams_inc_12_1", "wf_ams_inc_12_2"
EPIC = "FADS-20845"
UCS = ("INC-12.1", "INC-12.2", "INC-12.3", "INC-12.4")


def _json(rel: str) -> dict:
    return json.loads((PACKS / rel).read_text(encoding="utf-8"))


def _wf(pack: dict, wid: str) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == wid)


def _steps(wid: str, rel: str = f"{W3}.json") -> dict:
    return {s["id"]: s for s in _wf(_json(rel), wid)["definition"]["steps"]}


def _table(rel: str, name: str) -> dict:
    doc = _json(rel)
    return next(t for t in doc.get("tables", doc.get("pack", {}).get("tables")) if t["name"] == name)


def test_versions():
    pack = _json(f"{W3}.json")
    assert (_wf(pack, WF121)["version"], _wf(pack, WF122)["version"]) == ("2.9.4", "1.9.1")
    assert _table(f"{W3}.json", "ams_w3_conclusions")["version"] == "1.5.0"
    assert _table(f"{W1}.json", "ams_use_case_fields")["version"] == "1.61.0"
    assert _wf(_json(f"{W1}.json"), "wf_ams_w1_01")["version"] == "1.123.0"


# ── Epic at the scan (D-1) ──


@pytest.mark.parametrize("use_case, route, monitor_only", [
    ("INC-12.1", WF121, False), ("INC-12.2", WF122, True),
    ("INC-12.3", WF121, False), ("INC-12.4", WF122, True)])
def test_the_scan_plans_the_epic_and_w1_02_writes_it_unless_monitor_only(use_case, route,
                                                                        monitor_only):
    w1 = _json(f"{W1}.json")
    steps = effective_steps(_wf(w1, "wf_ams_w1_01")["definition"]["steps"])
    plan = next(s for s in steps if s["id"] == "s07d_fields")
    col = {k: _table(f"{W1}.json", v[len("${table."):-1])["rows"]
           for k, v in plan["inputs"]["rows"][0].items()
           if isinstance(v, str) and v.startswith("${table.")}
    col |= {"key": "FADS-1", "project_key": "FADS", "use_case": use_case, "route": route,
            "ticket_monitor": "39668", "ticket_pl": "", "ticket_assignee": "",
            "status": "0. Open"}
    for d in plan["params"]["derivations"]:
        col[d["as"]] = evaluate(d["expr"], {"col": col})
    assert (col["epic"], col["monitor_only"]) == (EPIC, monitor_only)
    d = {x["as"]: x["expr"] for x in
         _steps("wf_ams_w1_02", f"{W1}.json")["s02e_transform"]["params"]["derivations"]}
    w102 = {"epic": col["epic"], "ef": ["customfield_10101"], "monitor_only_on": monitor_only}
    assert evaluate(d["epic_ok"], {"col": w102}) is (not monitor_only)


@pytest.mark.parametrize("wid, use_case, monitor_only", [
    (WF121, "INC-12.1", False), (WF122, "INC-12.2", True)])
def test_the_manual_path_plans_and_hands_off_the_epic(wid, use_case, monitor_only):
    """D-1, MANUAL / KB Chat: the intake block's ``ib_fields_plan`` reads the same table row, so
    the Epic reaches W1-02 through ``ib_fields_handoff`` (guard ⇒ not on a monitor_only run)."""
    steps = _steps(wid)
    plan = effective_steps([steps["ib_fields_plan"]])[0]
    row = dict(plan["inputs"]["rows"][0])
    assert row["use_case"] == use_case
    col = {k: (_table(f"{W1}.json", v[len("${table."):-1])["rows"]
               if isinstance(v, str) and v.startswith("${table.") else v)
           for k, v in row.items()}
    col |= {"key": "FADS-1", "project_key": "FADS", "ticket_monitor": "39668",
            "ticket_pl": "", "ticket_assignee": "", "status": "0. Open"}
    for d in plan["params"]["derivations"]:
        col[d["as"]] = evaluate(d["expr"], {"col": col})
    assert (col["epic"], col["monitor_only"]) == (EPIC, monitor_only)
    hand = steps["ib_fields_handoff"]["params"]
    assert hand["handoff_inputs"]["epic"] == "${ib_fields_plan.rows_derived.0.epic || ''}"
    assert "epic" in hand["business_keys"]


# ── Epic at the conclusion (D-2) ──


def test_the_conclusion_table_and_the_hand_off_carry_the_epic():
    for rel in (f"{W3}.json", f"authoring/{W3}.json"):
        table = _table(rel, "ams_w3_conclusions")
        assert {"name": "epic", "type": "string"} in table["columns"]
        got = {(r["use_case"], r["conclusion"]): r for r in table["rows"] if r["epic"]}
        # #3059: every classified branch carries the Epic, not ICT5 alone
        assert set(got) == {(u, c) for u in UCS
                            for c in ("ict5", "need_code", "need_info", "not_matched")} \
            | {(u, "pis_not_found") for u in ("INC-12.1", "INC-12.3")} \
            | {(u, "ams_choose") for u in ("INC-12.2", "INC-12.4")}, rel
        assert {r["epic"] for r in got.values()} == {EPIC}
        for use_case in ("INC-12.2", "INC-12.4"):
            row = got[(use_case, "ams_choose")]
            assert (row["pl"], row["labels"], row["in_masterdata"]) == (None, [], False)
    for wid in (WF121, WF122):
        params = _steps(wid)["s06g_handoff"]["params"]
        assert params["handoff_inputs"]["epic"] == "${s06b_conclusion.rows_mapped.0.epic?}"
        assert "epic" in params["business_keys"]
    assert _steps(WF122)["s06b_conclusion"]["guard"] == (
        "s06a_detect.decisions.0.check_id in "
        "['need_code', 'need_info', 'ict5', 'ams_choose', 'not_matched']")


@pytest.mark.parametrize("wid, doubles, concluding", [
    (WF121, inc121_doubles, {"ict5"}), (WF122, inc122_doubles, {"ict5", "ams_choose"})])
def test_every_concluding_golden_run_reads_the_epic(tmp_path, monkeypatch, wid, doubles,
                                                    concluding):
    golden = ROOT / "services/tests/fixtures/workflow_golden" / f"{wid}.jsonl"
    pack = _json(f"{W3}.json")
    code, _scores, _ = run_golden(golden, tmp_path, compile_workflows(pack, "fptshop"),
                                  tenant="fptshop", **doubles(monkeypatch))
    assert code == 0
    seen = set()
    for line in (tmp_path / "results.jsonl").read_text(encoding="utf-8").splitlines():
        run = json.loads(line)["run"]
        steps = {s["step_id"]: s["status"] for s in run["steps"]}
        if steps.get("s06g_handoff") != "succeeded":
            continue
        top = run["outputs"]["s06a_detect"]["decisions"]
        top = (top["records"] if isinstance(top, dict) else top)[0]["check_id"]
        rows = run["outputs"]["s06b_conclusion"]["rows_mapped"]
        row = (rows["records"] if isinstance(rows, dict) else rows)[0]
        assert row["epic"] == EPIC, top
        if top == "ams_choose":
            assert not row["pl"]
        seen.add(top)
    assert seen == concluding


# ── No check-table image (D-3) ──


@pytest.mark.parametrize("wid", [WF121, WF122])
def test_no_step_makes_or_attaches_a_check_image(wid):
    shipped = _wf(_json(f"{W3}.json"), wid)
    overlay = _json(f"authoring/{W3}.json")["workflows"][wid]
    draft = _wf(_json(f"drafts/{W3}.json"), wid)
    for doc in (shipped, overlay, draft):
        text = json.dumps(doc, ensure_ascii=False).lower()
        for gone in ("table_evidence_image", "s06d_evidence", "evidence_files", "evidence_ref",
                     "ảnh bằng chứng", "tệp bằng chứng"):
            assert gone not in text, gone
    # old bot PNGs still on open tickets stay out of the requester's images
    assert "bot_image_pattern" in json.dumps(shipped)


def test_the_binding_no_longer_generates_the_image_step():
    bindings = (ROOT / "docs/specs/_tools/dwf-tool-bindings.json").read_text(encoding="utf-8")
    data = json.loads(bindings)
    for key in ("INC-12.1#6", "INC-12.2#6"):
        entry = next(v for k, v in _walk(data) if k == key)
        assert "table_evidence_image" not in json.dumps(entry)


def _walk(node):
    if isinstance(node, dict):
        for k, v in node.items():
            yield k, v
            yield from _walk(v)


@pytest.mark.parametrize("wid", [WF121, WF122])
def test_pack_draft_and_overlay_agree_on_the_changed_steps(wid):
    shipped, draft = _steps(wid), _steps(wid, f"drafts/{W3}.json")
    overlay = _json(f"authoring/{W3}.json")["workflows"][wid]
    assert overlay["version"] == _wf(_json(f"{W3}.json"), wid)["version"]
    for steps in (shipped, draft):
        assert steps["s06e_ticket_text"]["depends_on"] == ["s06c_result"]
    assert shipped["s06e_ticket_text"]["title"] == draft["s06e_ticket_text"]["title"]
    ov = overlay["steps"]
    for sid in ("s04c_facts", "s06e_ticket_text"):
        assert ov[sid]["params"]["derivations"] == shipped[sid]["params"]["derivations"], sid
        assert ov[sid]["inputs"] == shipped[sid]["inputs"], sid
    for sid in ("s06f_reply_handoff", "s06g_handoff"):
        assert ov[sid]["params"]["handoff_inputs"] == shipped[sid]["params"]["handoff_inputs"], sid


# ── The short «ask for more» comment (D-4) ──

INTRO = "nhờ anh/chị bổ sung thông tin còn thiếu:"
ASK = "ảnh trạng thái giao dịch đang pending (màn mRSA / PIM, thấy mã giao dịch)"


def _text(wid: str, check_id: str, **kw) -> dict:
    step = _steps(wid)["s06e_ticket_text"]
    row = {name: "" for name in step["inputs"]["rows"][0]}
    row |= {"check_id": check_id, "asks": [], "missing": [], "reporter_name": "requester.mock"}
    if wid == WF121:
        row |= {"txns": [], "fetch_failed_count": 0, "images_ok": 0, "ticket_read": 1,
                "order_found": 1, "order_failed": 0, "pis_found": 1, "pis_not_found": 0,
                "branch": "INC-12.1"}
    else:
        row |= {"rows": [], "choose": [], "unqueried": [], "total_codes": 1, "is124": 0,
                "ticket_branch": "INC-12.2", "images_ok": 0, "image_failed": 0}
    row |= kw
    out = asyncio.run(derive_column.execute(step["params"], pd.DataFrame([row]),
                                            OpContext(expr=ExprEngine())))
    return out.iloc[0].to_dict()


def test_need_code_is_one_sentence_and_the_missing_items():
    got = _text(WF121, "need_code", missing=["mã shop", "mã đơn hàng"],
                missing_text="mã shop, mã đơn hàng")
    assert got["reply_body"] == \
        f"Dear anh/chị [~requester.mock], {INTRO}\n- mã shop\n- mã đơn hàng"
    item = "mã giao dịch thu hộ FRT (5 số mã shop + 20–35 chữ/số, ví dụ trên phiếu thu hộ)"
    got = _text(WF122, "need_code", missing=[item], missing_text=item)
    assert got["reply_body"] == f"Dear anh/chị [~requester.mock], {INTRO}\n- {item}"


@pytest.mark.parametrize("wid", [WF121, WF122])
def test_need_info_drops_the_leading_thieu_and_keeps_requests_as_written(wid):
    got = _text(wid, "need_info", asks=[f"thiếu {ASK}", "gửi lại ảnh a.png"])
    assert got["reply_body"] == \
        f"Dear anh/chị [~requester.mock], {INTRO}\n- {ASK}\n- gửi lại ảnh a.png"


@pytest.mark.parametrize("wid", [WF121, WF122])
@pytest.mark.parametrize("check_id", ["need_code", "need_info"])
def test_no_item_never_sends_a_bare_intro_and_no_reporter_has_no_tag(wid, check_id):
    got = _text(wid, check_id, reporter_name="", reporter="")
    assert got["reply_action"]
    assert got["reply_body"] == f"Dear anh/chị, {INTRO}\n- {got['reply_action']}"


def test_the_item_limits_stay():
    many = [f"mục {i} " + "x" * 300 for i in range(12)]
    body = _text(WF121, "need_info", asks=many)["reply_body"].split("\n")[1:]
    assert len(body) == 6 and body[-1] == "- … và 7 mục khác"
    assert all(len(line) <= 182 for line in body)
    body = _text(WF122, "need_info", asks=many)["reply_body"].split("\n")[1:]
    assert len(body) == 10
    got = _text(WF122, "need_info", asks=["ảnh [~x] {code} a|b"])["reply_body"]
    assert got.endswith("- ảnh (@x) (code) a/b")


@pytest.mark.parametrize("wid, check_id", [
    (WF121, "pis_not_found"), (WF121, "not_matched"),
    (WF122, "not_matched")])
def test_result_comments_keep_their_shape(wid, check_id):
    body = _text(wid, check_id, action_row="Việc cần làm (mẫu).")["reply_body"]
    assert "Kết quả:" in body.replace("*", "") and "Kết luận:" in body.replace("*", "")
    assert INTRO not in body and "bằng chứng" not in body


# ── The provider-log read is a side read (owner, 2026-12-09) ──

LOG_PART = ", log gọi nhà cung cấp."
@pytest.mark.parametrize("log_checked, log_unread, said", [
    (1, 0, True),      # a PIS transaction was looked up and the log was read
    (1, 1, False),     # the log read failed (degraded / tool_error): the part is dropped
    (1, 2, False),
    (0, 0, False)])    # no PIS transaction ⇒ the log read never ran
def test_12_1_names_the_provider_log_only_when_it_was_read(log_checked, log_unread, said):
    got = _text(WF121, "pis_not_found", action_row="Việc cần làm (mẫu).",
                log_checked=log_checked, log_unread=log_unread)
    posted = "\n".join(v for v in got.values() if isinstance(v, str))
    assert "Đã kiểm: trạng thái đơn, giao dịch PIS, ảnh requester gửi" in posted
    assert (LOG_PART in posted) == said
    assert "chưa tra log" not in posted and "lỗi tra log" not in posted


_COMPARED = ("reply_body", "ticket_note", "reply_greeting", "reply_result", "reply_cause",
             "reply_action")


def _records(value) -> list:
    return value["records"] if isinstance(value, dict) and "records" in value else value or []


def _runs(out: Path, monkeypatch) -> dict:
    golden = ROOT / "services/tests/fixtures/workflow_golden" / f"{WF121}.jsonl"
    run_golden(golden, out, compile_workflows(_json(f"{W3}.json"), "fptshop"),
               tenant="fptshop", **inc121_doubles(monkeypatch))
    lines = (out / "results.jsonl").read_text(encoding="utf-8").splitlines()
    return {r["id"]: r["run"] for r in map(json.loads, lines)}


def _decided(run: dict) -> dict:
    outputs = run["outputs"]
    text = _records((outputs.get("s06e_ticket_text") or {}).get("rows_derived"))
    return {
        "status": run["status"],
        "steps": {s["step_id"]: s["status"] for s in run["steps"]
                  if not s["step_id"].startswith(("s04c_search", "s04d"))},
        "check": [r["check_id"] for r in
                  _records((outputs.get("s06a_detect") or {}).get("decisions"))],
        "conclusion": [(r.get("pl"), r.get("labels"), r.get("epic")) for r in
                       _records((outputs.get("s06b_conclusion") or {}).get("rows_mapped"))],
        "text": {k: (text[0].get(k) or "").replace(LOG_PART, ".") for k in _COMPARED} if text else {},
    }


def test_a_refused_log_key_changes_nothing_but_the_log_part_of_the_comment(tmp_path,
                                                                           monkeypatch):
    import tools.mcp_mock as mock

    read = _runs(tmp_path / "ok", monkeypatch)
    real = mock.resolve_output

    def refused(server, tool, *args, **kw):
        if server != "ict-log-read":
            return real(server, tool, *args, **kw)
        return {"$tool_error": 'call failed, status: 401, response: {"status":401}'}

    monkeypatch.setattr(mock, "resolve_output", refused)
    blind = _runs(tmp_path / "auth", monkeypatch)
    looked = [i for i, r in blind.items()
              if (r["outputs"].get("s04c_search_pis_partner_call_logs") or {}).get("count")]
    assert looked
    for case in looked:
        items = blind[case]["outputs"]["s04c_search_pis_partner_call_logs"]["items"]
        assert {i["tool_error"] for i in items if i} == {"auth"}, case
        assert _decided(blind[case]) == _decided(read[case]), case
        for value in _records(blind[case]["outputs"]["s06e_ticket_text"]["rows_derived"]):
            posted = (value.get("reply_body") or "") + (value.get("ticket_note") or "")
            assert "tra log" not in posted and "log NCC" not in posted, case
            assert LOG_PART not in posted, case
