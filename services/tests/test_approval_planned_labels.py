"""#2361 (spec ams-use-case-contract R-12): a card row says what will happen in the approver's
words — the technical tool / field ids stay in the row for the gate and the collapsed details.

One source: ``tools/approval_labels.json``. Red when reverted:
  * ``describe_action`` adds no ``label``/``lines``              → test_write_tools_*, test_unknown_*
  * a field id shown raw / the ``unknown_field`` fallback gone   → test_field_ids_*
  * an unlabeled tool passes silently                            → test_unlabeled_*
  * W1-02 title keeps ``[MODE ASSIGN]`` / ``(bước N)``, the card shows the skipped-field
    line or lacks the decision hint                             → test_w1_02_card_*
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.specs.expr_engine import evaluate
from services.runtime.tools.approval_preview import describe_action

PACK = (Path(__file__).resolve().parents[1]
        / "runtime/workforce_seed/packs/ams-w1-ticket-coordination.json")


def _row(tool: str, arguments: dict, server: str = "jira-write") -> dict:
    return describe_action({"step_id": "s06", "server": server, "tool": tool,
                            "arguments": arguments}, strategy="item_actor_pat", owner="o",
                           runner="r", browse_url="https://jira.test/browse/{key}")


def test_write_tools_read_in_the_approvers_words():
    fields = {"duedate": "2026-11-26", "assignee": {"name": "a"}, "customfield_11114": {"name": "m"},
              "customfield_10530": [{"id": "1"}]}
    row = _row("jira_update_issue", {"issue_key": "FADS-1", "fields": fields})
    assert row["lines"] == ["Sẽ ghi lên Jira: PL · Người phụ trách · Hạn · Monitor"]
    assert _row("jira_add_comment", {"issue_key": "FADS-1", "comment_body": "Chào bạn"})["lines"] \
        == ["Comment lên ticket: Chào bạn"]
    assert _row("jira_add_attachment", {"issue_key": "FADS-1", "file_ref": "x", "mime": "image/png"}
                )["lines"] == ["Đính kèm: ảnh bằng chứng"]
    assert _row("jira_add_attachment", {"issue_key": "FADS-1", "file_ref": "x",
                                        "mime": "application/pdf"})["lines"] == ["Đính kèm: tệp"]
    assert _row("jira_add_attachment", {"file_ref": "x"})["lines"] == ["Đính kèm: tệp"]
    for tool, args in (("jira_update_issue", {"fields": fields}),
                       ("jira_add_comment", {"comment_body": "x"})):
        text = " ".join(_row(tool, args)["lines"])
        assert "customfield_" not in text and "jira_" not in text


def test_the_row_keeps_what_the_decision_gate_and_details_read():
    row = describe_action({"step_id": "s06", "server": "jira-write", "tool": "jira_update_issue",
                           "actor": "a@x.vn", "arguments": {"issue_key": "FADS-1",
                                                            "fields": {"duedate": "d"}}},
                          strategy="item_actor_pat", owner="o", runner="r", browse_url="")
    assert (row["step_id"], row["actor_ref"], row["tool"]) == ("s06", "a@x.vn", "jira_update_issue")
    assert "duedate" in row["arguments"]["fields"]


def test_field_ids_unknown_to_the_map_show_as_another_field_never_as_the_id():
    row = _row("jira_update_issue", {"fields": {"customfield_99999": "v", "duedate": "d"}})
    assert row["lines"] == ["Sẽ ghi lên Jira: Hạn · trường khác"]
    assert "99999" not in row["lines"][0]
    assert _row("jira_update_issue", {"fields": json.dumps({"customfield_10530": 1})})["lines"] \
        == ["Sẽ ghi lên Jira: PL"]


def test_unlabeled_tool_keeps_the_old_row_and_is_flagged_not_silent():
    row = _row("some_new_tool", {"issue_key": "FADS-1", "x": "y"}, server="other")
    assert row["unlabeled"] is True and "lines" not in row and "label" not in row
    assert row["arguments"]["x"] == "y"
    assert "unlabeled" not in _row("jira_add_comment", {"comment_body": "c"})


def test_an_absent_argument_leaves_its_line_out():
    assert _row("jira_add_comment", {"issue_key": "FADS-1"})["lines"] == []


# ── W1-02 card (pack) ────────────────────────────────────────────────────────────

CARDS = ("s05_approval", "s05c_conclusion_approval", "s05t_confirm_approval", "s05a_assign_approval")
HINT = "Duyệt để ghi lên Jira; Từ chối nếu kết luận chưa đúng."
HINTS = {"s05_approval": HINT, "s05c_conclusion_approval": HINT,
         "s05t_confirm_approval": "Duyệt để chuyển trạng thái ticket; Từ chối nếu chưa nên chuyển.",
         "s05a_assign_approval": "Duyệt để gắn người phụ trách; Từ chối nếu chưa đúng người."}


def _steps() -> dict[str, dict]:
    wf = next(w for w in json.loads(PACK.read_text("utf-8"))["workflows"]
              if w["id"] == "wf_ams_w1_02")
    return {s["id"]: s for s in wf["definition"]["steps"]}


def _derivation(step: str, name: str) -> str:
    return next(d["expr"] for d in _steps()[step]["params"]["derivations"] if d["as"] == name)


@pytest.mark.parametrize("conclusion", [True, False])
def test_w1_02_card_title_has_no_mode_tag_and_no_step_number(conclusion):
    col = {"issue_key": "FADS-52332", "run_mode": "AUTO", "conclusion_run": conclusion}
    col["card_title"] = evaluate(_derivation("s00_run_inputs", "card_title"), {"col": col})
    title = evaluate(_derivation("s00_run_inputs", "card_title_run"), {"col": col})
    assert title.startswith("FADS-52332 · Gắn ") and title.endswith("và chuyển team dự án")
    assert "ASSIGN" not in title and "[" not in title and "(bước" not in title
    if conclusion:
        assert title == "FADS-52332 · Gắn PL và chuyển team dự án"


def test_w1_02_card_summary_has_no_skipped_field_line_and_ends_with_the_hint():
    steps = _steps()
    for card in CARDS:
        summary = steps[card]["payload"]["summary"]
        assert summary.endswith("\n\n" + HINTS[card]), card
        assert "Trường chưa ghi" not in summary and "skip_note" not in summary, card
    plan = _derivation("s02e_transform", "card_plan_note")
    assert "Trường chưa ghi" not in plan and "skip_note" not in plan
    # the system-side note stays where the logs read it
    assert _derivation("s02e_transform", "skip_note")
