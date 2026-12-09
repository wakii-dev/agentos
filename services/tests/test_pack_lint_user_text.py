"""pack_lint ``user_text`` (#2361, spec ams-use-case-contract R-12): an approval card's title /
summary and an evidence image's title / footer / columns show no run id, system / field / tool
name or zone name; today's violators sit in ``scripts/.user-text-baseline.tsv`` (ratchet: a new
hit is a finding, a listed row with no hit any more is a finding). Offline, on the shipped packs.
Red when reverted: each test."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts")]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
W2 = "ams-w2-order-payment-investigation"
INC08 = "wf_ams_inc_08_1"


def _pack(stem: str = W2) -> dict:
    return json.loads((PACKS / f"{stem}.json").read_text("utf-8"))


def _step(pack: dict, step_id: str, workflow: str = INC08) -> dict:
    wf = next(w for w in pack["workflows"] if w["id"] == workflow)
    return next(s for s in wf["definition"]["steps"] if s["id"] == step_id)


def test_every_shipped_pack_matches_the_baseline_exactly():
    from _pack_lint_user_text import check_user_text

    for path in sorted(p for p in PACKS.glob("*.json") if not p.name.startswith("library-")):
        assert check_user_text(json.loads(path.read_text("utf-8"))) == [], path.name


def test_inc08_the_acceptance_use_case_is_clean_and_not_in_the_baseline():
    from _pack_lint_user_text import BASELINE, load_baseline, user_text_hits

    # #2947: stop reasons are scanned too and INC-08.1's still carry hits (baseline, tech-debt);
    # the acceptance claim stays what it was: its cards and evidence images are clean.
    cards = [r for r in load_baseline(BASELINE) if r[1] == INC08
             and not _step(_pack(), r[2]).get("degrade_when_skipped")]
    assert not cards
    wf = copy.deepcopy(next(w for w in _pack()["workflows"] if w["id"] == INC08))
    for step in wf["definition"]["steps"]:
        step.pop("degrade_when_skipped", None)
    assert user_text_hits(wf) == []


@pytest.mark.parametrize(("field", "text", "label"), [
    ("source_note", "Dữ liệu đọc qua API", "API"),
    ("source_note", "lượt run_aff7d213b9cc4bd4", "mã lượt chạy"),
    ("source_note", "đọc ${run_id}", "run_id"),               # a reference, caught before it prints
    ("source_note", "kết luận isPayment", "isPayment"),
    ("title", "Đơn trên RSA ICT", "RSA"),
    ("title", "Đơn trên OMS", "OMS"),
    ("title", "trường customfield_10530", "customfield"),
    ("title", "bước s03f_evidence", "mã bước"),
    ("title", "gọi jira_update_issue", "tên tool / trường"),
    ("title", "Kiểm tra (bước 5)", "(bước N)"),
    ("source_note", "Lúc 10:00 (Asia/Ho_Chi_Minh)", "tên múi giờ"),
])
def test_one_forbidden_string_in_the_evidence_image_is_a_finding(field, text, label):
    """Red-check: add one string to INC-08.1's image title / footer ⇒ a finding that names it
    (a snake_case id also reads as a tool / field name: overlapping patterns, each its own row)."""
    from _pack_lint_user_text import check_user_text

    pack = _pack()
    step = _step(pack, "s03f_evidence")
    step["inputs"][field] = f"{text} " + step["inputs"][field]
    found = check_user_text(pack)
    assert found and {f.check for f in found} == {"user_text"}
    assert any(f"«{label}»" in f.message for f in found)
    assert all(f.where.endswith("s03f_evidence") for f in found)


def test_a_column_name_of_the_image_and_a_derived_title_literal_are_scanned():
    from _pack_lint_user_text import check_user_text

    pack = _pack()
    _step(pack, "s03f_evidence")["params"]["column_map"][1]["as"] = "isPayment"
    assert [f.check for f in check_user_text(pack)] == ["user_text"]
    pack = _pack()  # the title is a reference: its literal is read where the derivation writes it
    derive = next(d for d in _step(pack, "s03e_ticket_text")["params"]["derivations"]
                  if d["as"] == "image_title")
    derive["expr"] = "'Kết luận từ RSA: ' + " + derive["expr"]
    found = check_user_text(pack)
    assert len(found) == 1 and "«RSA»" in found[0].message


def test_an_approval_card_title_and_summary_are_scanned():
    from _pack_lint_user_text import user_text_hits

    wf = copy.deepcopy(next(w for w in _pack("ams-w1-ticket-coordination")["workflows"]
                            if w["id"] == "wf_ams_w1_02"))
    approval = next(s for s in wf["definition"]["steps"] if s.get("type") == "approval")
    approval["payload"] = {"title": "KEY · Gắn PL", "summary": "Trường customfield_10530 chưa ghi"}
    assert "customfield" in [label for sid, label in user_text_hits(wf) if sid == approval["id"]]


def test_a_baseline_row_that_no_longer_hits_is_a_finding():
    from _pack_lint_user_text import BASELINE, check_user_text, load_baseline

    stale = (W2, INC08, "s03f_evidence", "RSA")
    found = check_user_text(_pack(), baseline=load_baseline(BASELINE) | {stale})
    assert len(found) == 1 and "xoá dòng" in found[0].message


def test_the_baseline_is_wired_into_pack_lint():
    import pack_lint

    assert "check_user_text" in {c.__name__ for c in pack_lint._DOCUMENT_CHECKS}


W1 = "ams-w1-ticket-coordination"


def _w1_step(workflow: str, step_id: str) -> dict:
    wf = next(w for w in _pack(W1)["workflows"] if w["id"] == workflow)
    return next(s for s in wf["definition"]["steps"] if s["id"] == step_id)


@pytest.mark.parametrize("where", ["reason", "case"])
def test_a_workflow_code_in_a_stop_reason_is_a_finding(where):
    """#2947: the chat answered «… đã chuyển AMS gắn Monitor» + mã quy trình from a ``degrade_when_skipped``
    reason, a text the lint did not read. Red when ``_stop_reasons`` is dropped from ``_shown``."""
    from _pack_lint_user_text import user_text_hits

    wf = copy.deepcopy(next(w for w in _pack(W1)["workflows"] if w["id"] == "wf_ams_w1_01"))
    step = next(s for s in wf["definition"]["steps"] if s["id"] == "s07c_action")
    clean = [label for sid, label in user_text_hits(wf) if sid == "s07c_action"]
    assert "mã quy trình" not in clean            # the shipped reasons carry no workflow code
    degrade = step["degrade_when_skipped"]
    if where == "reason":
        degrade["reason"] = "Chưa chạy (W1-02)."
    else:
        degrade["cases"][0]["reason"] = "Đã chuyển sang quy trình W1-02."
    assert "mã quy trình" in [label for sid, label in user_text_hits(wf) if sid == "s07c_action"]


def test_the_why_of_an_approval_card_is_scanned():
    from _pack_lint_user_text import user_text_hits

    wf = copy.deepcopy(next(w for w in _pack(W1)["workflows"] if w["id"] == "wf_ams_w1_02"))
    approval = next(s for s in wf["definition"]["steps"] if s.get("type") == "approval")
    approval["payload"] = {"title": "KEY", "summary": "Gắn PL", "why": "Chuyển WF-W1-04 xử lý"}
    assert "mã quy trình" in [label for sid, label in user_text_hits(wf) if sid == approval["id"]]


def test_the_chat_stop_reasons_of_w1_01_and_w1_02_name_no_workflow():
    """#2947: the three W1-01 hand-off steps and the W1-02 reply / continue steps (the text a
    person reads in the chat) are free of a workflow code."""
    from _pack_lint_user_text import user_text_hits

    for workflow, steps in (("wf_ams_w1_01", ("s07c_action", "s07c_exam_action",
                                              "s07c_order_action")),
                            ("wf_ams_w1_02", ("s08_reply_handoff", "s08k_reply_handoff",
                                              "s09_continue_w1_01"))):
        wf = next(w for w in _pack(W1)["workflows"] if w["id"] == workflow)
        for sid, label in user_text_hits(wf):
            assert not (sid in steps and label == "mã quy trình"), (workflow, sid)
