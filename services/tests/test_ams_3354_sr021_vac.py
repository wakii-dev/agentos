"""#3354 SR-02.1-VAC (VADS) như SR-22.1 / SR-02.2: mọi kết luận (Bước 5 và Bước 8) qua W1-02 với Type Support Request, comment Bước 5
theo mẫu SR-22.1, lệch mã đơn Tiêu đề / Description, UC tự hỏi MỘT comment gộp (W1 bảng ``ams_use_case_fields`` required_in_use_case=true).

Mỗi hành vi có mutant: pack với đúng một chỗ sửa bị gỡ ⇒ ca golden / lượt chạy thật trên fake engine đỏ. Offline, không DB.
"""
from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from services.tests._golden_fake_engine import GoldenEngine, GoldenMocks, compile_workflows, run_golden
from services.tests.test_ams_2126_sr231_pack import _platform_evidence_filenames

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
W2, W1 = PACKS / "ams-w2-order-payment-investigation.json", PACKS / "ams-w1-ticket-coordination.json"
OVERLAY = PACKS / "authoring/ams-w2-order-payment-investigation.json"
GOLDEN_DIR = ROOT / "services/tests/fixtures/workflow_golden"
WF, TENANT = "wf_ams_sr_02_1_vac", "long_chau"
A, B = "58002613731795850222234", "58002734191795775040436"
BASE = {"attachments": [], "labels": [], "links": [], "status": "Open", "reporter": "sangpt19", "reporter_name": "sangpt19",
        "monitor": "monitor.mau", "monitor_email": "monitor.mau@mock.example", "monitor_name": "Monitor Mẫu", "issuetype": "Incident"}
SERVERS = ("jira-requester-read", "vac-order-check-read")


def _load(path):
    return json.loads(path.read_text("utf-8"))


def wf_of(pack, wid=WF):
    return next(w for w in pack["workflows"] if w["id"] == wid)


def steps_of(pack, wid=WF):
    return {s["id"]: s for s in wf_of(pack, wid)["definition"]["steps"]}


def golden_fails(pack, wid, tenant, ids):
    """Ids of the golden cases (of workflow ``wid``) that fail strictly on the (mutated) pack."""
    lines = (GOLDEN_DIR / f"{wid}.jsonl").read_text("utf-8").splitlines()
    picked = [lines[0]] + [ln for ln in lines[1:] if json.loads(ln)["id"] in ids]
    assert len(picked) == len(ids) + 1, ids
    with TemporaryDirectory(dir=ROOT) as tmp:
        path = Path(tmp) / "g.jsonl"
        path.write_text("\n".join(picked) + "\n", "utf-8")
        with _platform_evidence_filenames():
            _rc, scores = run_golden(path, Path(tmp) / "run", compile_workflows(pack, tenant), tenant=tenant)[:2]
    return {c["id"] for c in scores["cases"] if not c["strict"]}


def mutate(pack, wid, step, as_, old, new):
    pack = json.loads(json.dumps(pack))
    d = next(x for x in steps_of(pack, wid)[step]["params"]["derivations"] if x["as"] == as_)
    assert old in d["expr"], (step, as_, old)
    d["expr"] = d["expr"].replace(old, new)
    return pack


def desc(so, text="Nhờ anh chị kiểm tra giúp em đơn này thực tế user nào thao tác ạ"):
    return f"||*Shop*|58032|\n||*SO/Chứng từ*|{so}|\n||*Mô tả*|{text}|\n||*Người báo*|sangpt19|"


def run_ticket(summary, description, comments=(), key="VADS-90401", pack=None, ledger=()):
    issue = dict(BASE, key=key, summary=summary, description=description, comments=list(comments))
    mocks = GoldenMocks({s: f"http://mcp-mock-{s}.agentos.svc.cluster.local:8000" for s in SERVERS})
    mocks.state(SERVERS[0]).seed_records([{"key": key, "outputs": {"jira_get_issue": issue}}])
    if ledger:
        mocks.state("agentos-tool-invocations").seed_records(list(ledger))
    engine = GoldenEngine(compile_workflows(pack or _load(W2), TENANT), mocks, tenant=TENANT)
    with _platform_evidence_filenames():
        r = engine._start({"workflow_id": f"{WF}.{TENANT}", "inputs": {"issue_key": key, "issue_type": "Incident", "project_key": "VADS"}},
                          "finance.lead")
    assert r.status_code == 200, r.text
    run = engine.runs[r.json()["run_id"]]
    run["order_calls"] = sum(mocks.state(SERVERS[1]).stats()["calls"].values())
    return run


def handoff(run):
    return (run["outputs"].get("s03e_handoff") or {}).get("inputs") or {}


def comment_of(run):
    return handoff(run).get("team_comment") or ""


def comment(text, who="sangpt19"):
    return {"author": who, "author_name": who, "created": "2026-12-17T10:00:00.000+0700", "body": text}


# --------------------------------------------------------------------------------------------- pack shape
def test_every_conclusion_goes_through_w1_02_and_no_w1_04_lane_is_left():
    steps = steps_of(_load(W2))
    assert "s03f_reply_handoff" not in steps
    hand = [s for s in steps.values() if s["skill_ref"]["skill_id"] == "workflow_handoff"]
    assert [s["id"] for s in hand] == ["s03e_handoff"] and hand[0]["params"]["allowed_targets"] == ["wf_ams_w1_02"]
    assert hand[0]["params"]["handoff_inputs"]["issue_type_to"] == "${s03d_ticket_text.rows_derived.0.issue_type_to}"
    assert "wf_ams_w1_04" not in json.dumps(wf_of(_load(W2))["definition"], ensure_ascii=False)


def test_versions_overlay_note_and_the_w1_rows_that_hand_the_ask_to_the_use_case():
    pack = _load(W2)
    assert pack["pack_version"] == _load(OVERLAY)["pack"]["pack_version"] == "0.7.110"
    assert wf_of(pack)["version"] == "1.4.0" and wf_of(pack, "wf_ams_sr_23_1")["version"] == "1.2.0"
    assert sum("#3354" in n for n in pack["_comment"]) == 1
    assert "ams_use_case_fields 1.62.0 của W1" in next(n for n in pack["_comment"] if "#3354" in n)  # the note names the shipped table version
    w1 = _load(W1)
    table = next(t for t in w1["tables"] if t["name"] == "ams_use_case_fields")
    rows = {(r["project"], r["use_case"]): r for r in table["rows"]}
    assert table["version"] == "1.62.0"
    assert rows[("VADS", "SR-02.1-VAC")]["required_in_use_case"] is True and rows[("FADS", "SR-23.1")]["required_in_use_case"] is True
    assert rows[("VADS", "SR-02.2-VAC")]["required_in_use_case"] is False  # only the two UCs of #3354 change


# --------------------------------------------------------------------------------------------- 1. enough info
def test_enough_info_gives_the_step_5_template_in_one_comment_with_image_type_and_team():
    run = run_ticket(f"Check thao tác trên đơn {A}", desc(A))
    got = handoff(run)
    assert run["outputs"]["s03e_handoff"]["target_workflow"] == "wf_ams_w1_02" and run["order_calls"] == 1
    assert got["team_comment"].startswith("Dear {assignee}, Reporter cần kiểm tra thông tin như sau:\nUser cần kiểm tra: ")
    assert f"\nMã đơn hàng: {A}\nThời gian: " in got["team_comment"] and "\nMong muốn: Nhờ anh chị kiểm tra" in got["team_comment"]
    assert got["issue_type_to"] == "Support Request" and got["assignee_team"] == "rsa_vaccine" and got["pl"] == "Vaccine"
    assert got["evidence_filename"] and got["evidence_ref"] and not got.get("reply_result") and not got.get("reply_cause")


# --------------------------------------------------------------------------------------------- 2. missing: one merged ask
def test_missing_description_asks_once_to_the_reporter_by_the_monitor_without_reading_the_order():
    run = run_ticket(f"Check thao tác trên đơn {A}", f"||*SO/Chứng từ*|{A}|")
    got = handoff(run)
    assert run["order_calls"] == 0 and got["issue_type_to"] == "Support Request"
    assert got["team_comment"] == "Dear [~sangpt19], nhờ anh/chị bổ sung thêm thông tin còn thiếu: nội dung cần kiểm tra (mục Mô tả)."
    assert got["assignee"] == "Monitor Mẫu" and got["confirmed"] is False and not got.get("pl") and not got.get("assignee_team")
    again = run_ticket(f"Check thao tác trên đơn {A}", f"||*SO/Chứng từ*|{A}|")  # same ticket version ⇒ same dedupe key + version
    assert comment_of(again) == comment_of(run)
    sp = steps_of(_load(W2))["s03e_handoff"]["params"]
    assert sp["item_key"] == "${issue_key}:conclusion" and sp["item_version"] == "${s00v_requester_version.rows_derived.0.version}"


# --------------------------------------------------------------------------------------------- 3. wrong order
def test_not_found_mismatch_and_over_cap_each_ask_once_in_the_agreed_words():
    nf = run_ticket("Check thao tác", desc("58002999991799999999999"), key="VADS-90402")
    assert comment_of(nf) == ("Dear [~sangpt19] check thấy đơn hàng 58002999991799999999999 không tồn tại, "
                              "nhờ anh/ chị check và chỉnh sửa lại Description cho đúng giúp em")
    mis = run_ticket(f"Check thao tác trên đơn {A}", desc(B), key="VADS-90403")
    assert comment_of(mis) == (f"Dear [~sangpt19] Thông tin mã đơn hàng chưa khớp ở Tiêu đề ({A}) và Description ({B}), "
                               "nhờ anh/ chị kiểm tra lại") and mis["order_calls"] == 0
    codes = ", ".join(f"580020000000000000000{n:02d}" for n in range(1, 12))
    over = run_ticket("Check nhiều đơn", desc(codes), key="VADS-90404")
    assert comment_of(over) == "Dear [~sangpt19], nhờ anh/chị tách ticket, mỗi ticket tối đa 10 mã đơn tiêm chủng (ticket này có hơn 10 mã)."
    assert over["order_calls"] == 0
    for run in (nf, mis, over):
        assert handoff(run)["assignee"] == "Monitor Mẫu" and handoff(run)["confirmed"] is False and handoff(run)["issue_type_to"] == "Support Request"


def test_several_errors_are_one_numbered_comment():
    run = run_ticket(f"Check thao tác trên đơn {A}", f"||*SO/Chứng từ*|{B}|", key="VADS-90405")
    assert comment_of(run) == (
        "Dear [~sangpt19], chưa đủ cơ sở để kiểm tra, nhờ anh/chị check lại và chỉnh sửa/bổ sung lên Description các thông tin như sau:\n"
        f"1) Thông tin mã đơn hàng chưa khớp ở Tiêu đề ({A}) và Description ({B})\n2) Thiếu thông tin: nội dung cần kiểm tra (mục Mô tả)")


# --------------------------------------------------------------------------------------------- 4. the reporter adds by comment
def test_a_comment_with_the_right_order_settles_a_mismatch_and_a_new_comment_fills_the_description():
    settled = run_ticket(f"Check thao tác trên đơn {A}", desc(B), [comment(f"Số đơn đúng: {B}")], key="VADS-90406")
    assert settled["order_calls"] == 1 and f"Mã đơn hàng: {B}\n" in comment_of(settled) and "{assignee}" in comment_of(settled)
    filled = run_ticket("Check thao tác", f"||*SO/Chứng từ*|{A}|", [comment("Mô tả: nhờ kiểm tra ai hoàn tất đơn này")], key="VADS-90407")
    assert filled["order_calls"] == 1 and "Mong muốn: nhờ kiểm tra ai hoàn tất đơn này" in comment_of(filled)
    still = run_ticket(f"Check thao tác trên đơn {A}", desc(B), [comment("Em xin lỗi, em sẽ gửi lại")], key="VADS-90408")
    assert "chưa khớp" in comment_of(still) and still["order_calls"] == 0  # a comment without a code does not settle: asks again


# --------------------------------------------------------------------------------------------- goldens + mutants (red when removed)
def _ids(prefix="vac_3354_"):
    return [json.loads(ln)["id"] for ln in (GOLDEN_DIR / f"{WF}.jsonl").read_text("utf-8").splitlines()[1:] if json.loads(ln)["id"].startswith(prefix)]


def test_golden_cases_exist_for_each_new_behaviour():
    assert len(_ids()) >= 6


def test_mutant_without_issue_type_to_turns_the_conclusion_cases_red():
    pack = json.loads(json.dumps(_load(W2)))
    del steps_of(pack)["s03e_handoff"]["params"]["handoff_inputs"]["issue_type_to"]
    ids = _ids() + ["vac_found_real_completed"]
    assert golden_fails(pack, WF, TENANT, ids) >= {"vac_found_real_completed", "vac_3354_title_description_mismatch_asks_once"}


def test_mutant_without_the_mismatch_rule_turns_the_mismatch_cases_red():
    pack = mutate(_load(W2), WF, "s00b_ticket_facts", "order_mismatch", "1 if len(col['summary_order_codes'])", "0 if len(col['summary_order_codes'])")
    got = golden_fails(pack, WF, TENANT, _ids())
    assert {"vac_3354_title_description_mismatch_asks_once", "vac_3354_mismatch_and_missing_description_one_numbered_comment"} <= got


def test_mutant_that_ignores_the_comment_code_turns_the_settle_case_red():
    pack = mutate(_load(W2), WF, "s00b_ticket_facts", "comment_settles", "1 if len(col['summary_order_codes'])", "0 if len(col['summary_order_codes'])")
    assert "vac_3354_mismatch_settled_by_the_reporter_comment_reads_that_order" in golden_fails(pack, WF, TENANT, _ids())


# --------------------------------------------------------------------------------------------- review fix: exclusion source (ROOT: red when removed)
EXCL = "${s00l_comment_history.rows_derived.0._excluded_indexes?}"
BOT_T, HUMAN_T = "2026-12-17T09:00:00.000+0700", "2026-12-17T10:00:00.000+0700"
OLD_CODE = "58002000000000000000001"


def ledger_row(key, created, tenant):
    return {"tenant_id": tenant, "status": "succeeded", "tool_name": "jira_add_comment", "request_redacted": {"issue_key": key},
            "response_redacted": {"created": created, "id": "1"}}


def without_exclusion(pack, wid, source_ref):
    """Mutant: every consumer of the exclusion source (the ledger-based list of AgentOS' own comments) gets an empty list."""
    pack = json.loads(json.dumps(pack))
    raw = json.dumps(wf_of(pack, wid)["definition"], ensure_ascii=False)
    assert source_ref in raw
    wf_of(pack, wid)["definition"] = json.loads(raw.replace(json.dumps(source_ref)[1:-1], ""))
    return pack


def test_a_bot_comment_with_an_old_code_is_ignored_and_the_later_human_code_is_used():
    key = "VADS-90411"
    comments = [comment(f"Số đơn cũ {OLD_CODE}", who="agentos") | {"created": BOT_T}, comment(f"Số đơn đúng: {B}") | {"created": HUMAN_T}]
    led = [ledger_row(key, BOT_T, TENANT)]
    ok = run_ticket(f"Check thao tác trên đơn {A}", desc(B), comments, key=key, ledger=led)
    assert ok["status"] == "succeeded" and ok["order_calls"] == 1 and f"Mã đơn hàng: {B}\n" in comment_of(ok) and OLD_CODE not in comment_of(ok)
    # red when the exclusion source is removed: the bot's old code is read as a second order
    bad = run_ticket(f"Check thao tác trên đơn {A}", desc(B), comments, key=key, ledger=led, pack=without_exclusion(_load(W2), WF, EXCL))
    assert bad["order_calls"] == 2 and bad["status"] != "succeeded"
