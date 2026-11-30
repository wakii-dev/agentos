"""#2589 (vận hành TADS-67787, 30/11/2026): W1-02 does not post a conclusion comment that is already on the ticket.

A use case re-run (W1-01 re-scan, target upgrade, a manual chat run) that reaches the same conclusion hands W1-02 the
same comment. ``s04e_comment_text`` compares it — accent-folded, lower-cased, spaces and line breaks collapsed — with
the comments ``s02a_jira_get_issue`` read; a match sets ``dup_comment`` and every attachment + comment step of the
three lanes skips. The field writes (s06c / s06hc / s06kc) are not touched.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
W1 = ROOT / "services" / "runtime" / "workforce_seed" / "packs" / "ams-w1-ticket-coordination.json"
WRITES = ("s06a_jira_add_attachment", "s06b_jira_add_comment", "s06ha_jira_add_attachment",
          "s06hb_jira_add_comment", "s06ka_jira_add_attachment", "s06kb_jira_add_comment")
CLAUSE = "not s04e_comment_text.rows_derived.0.dup_comment"


def _w1_02() -> dict:
    pack = json.loads(W1.read_text("utf-8"))
    return next(w for w in pack["workflows"] if w["id"] == "wf_ams_w1_02")


def _steps() -> dict:
    return {s["id"]: s for s in _w1_02()["definition"]["steps"]}


def _dup(comment_body: str, existing) -> bool:
    from services.runtime.specs.expr_engine import evaluate

    step = _steps()["s04e_comment_text"]
    col = {"comment_body": comment_body, "existing_comments": existing}
    for d in step["params"]["derivations"]:
        if d["as"] in ("body_key", "dup_comment"):
            col[d["as"]] = evaluate(d["expr"], {"col": col})
    return col["dup_comment"]


BODY = "Kiểm 2 đơn:\n- Đơn 8020: trạng thái Đơn hủy ⇒ đơn đã huỷ nhưng AR chưa có phiếu chi — nhờ anh/chị [~KhiemHT] kiểm tra giúp."


def test_the_same_conclusion_already_on_the_ticket_is_a_duplicate():
    jira_form = BODY.replace("\n", "\r\n").replace("Kiểm", "KIỂM") + "  "  # Jira line breaks, case, trailing space
    assert _dup(BODY, [{"id": "1", "body": "[~a] nhắc 24 giờ"}, {"id": "2", "body": jira_form}]) is True


def test_a_different_conclusion_or_no_comment_is_posted():
    assert _dup(BODY, [{"id": "1", "body": BODY.replace("Đơn hủy", "Hoàn tất")}]) is False
    assert _dup(BODY, []) is False
    assert _dup(BODY, None) is False
    assert _dup("", [{"id": "1", "body": ""}]) is False  # an empty body is never a duplicate


def test_every_attachment_and_comment_step_skips_a_duplicate_and_field_writes_do_not():
    steps = _steps()
    for sid in WRITES:
        assert steps[sid]["guard"].endswith(CLAUSE), sid
    for sid in ("s06c_jira_update_issue", "s06hc_jira_update_issue", "s06kc_jira_update_issue"):
        assert "dup_comment" not in steps[sid]["guard"], sid
    s04e = steps["s04e_comment_text"]
    assert s04e["inputs"]["rows"][0]["existing_comments"] == "${s02a_jira_get_issue.comments?}"
    assert "s02a_jira_get_issue" in s04e["depends_on"]


def test_version_moved():
    assert _w1_02()["version"] == "1.55.0"
