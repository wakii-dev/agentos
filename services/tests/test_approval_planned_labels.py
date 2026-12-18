"""#2361 (spec ams-use-case-contract R-12): a card row says what will happen in the approver's
words — the technical tool / field ids stay in the row for the gate and the collapsed details.

One source: ``tools/approval_labels.json``. Red when reverted:
  * ``describe_action`` adds no ``label``/``lines``              → test_write_tools_*, test_unknown_*
  * a field id shown raw / the ``unknown_field`` fallback gone   → test_field_ids_*
  * the «<tên>: <giá trị>» reading (approval-card-concise R-3/R-4) → test_the_fields_*, test_value_*,
    test_approval_values_*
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
    assert row["lines"] == ["PL: 1 · Người phụ trách: a · Hạn: 26/11/2026 · Monitor: m"]
    assert _row("jira_add_comment", {"issue_key": "FADS-1", "comment_body": "Chào bạn"})["lines"] \
        == ["Chào bạn"]
    assert _row("jira_add_attachment", {"issue_key": "FADS-1", "filename": "a.png", "mime": "image/png"}
                )["lines"] == ["Đính kèm: ảnh bằng chứng"]
    assert _row("jira_add_attachment", {"issue_key": "FADS-1", "filename": "a.pdf",
                                        "mime": "application/pdf"})["lines"] == ["Đính kèm: tệp"]
    assert _row("jira_add_attachment", {"filename": "a"})["lines"] == ["Đính kèm: tệp"]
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
    assert row["lines"] == ["Hạn: d · trường khác: v"]
    assert "99999" not in row["lines"][0]
    assert _row("jira_update_issue", {"fields": json.dumps({"customfield_10530": 1})})["lines"] \
        == ["PL: 1"]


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


# ── #2361: the labels read the arguments the W1-02 steps REALLY pass; reject-only rows ───────────

def _compiled_w1_02() -> list[dict]:
    from services.tests import test_s1_w1_pack as base
    from services.tests._golden_fake_engine import compiled_definition

    return compiled_definition(base._pack(), "wf_ams_w1_02")["steps"]


def _plan_time_arguments(steps: list[dict], card: str, step: dict) -> dict:
    """The arguments a card row has when the card is made: the step's own compiled argument
    names, minus those that read a step that runs AFTER the card (not resolvable yet — e.g. the
    transition id); a reference is filled with a sample, a literal stays."""
    import re

    from services.runtime.tools.mcp_egress_bindings import _descendants

    later = _descendants(steps, card)
    out = {}
    for name, value in (step["inputs"].get("arguments") or {}).items():
        if isinstance(value, str):
            # A ``${post_step || pre_step}`` fallback resolves from ``pre_step`` at card time
            # (same ``||`` semantics as ``executor._lookup`` / ``workflow_resolve._lookup``).
            unresolved = False
            for expr in re.findall(r"\$\{([^}]+)\}", value):
                roots = [alt.strip().split(".", 1)[0] for alt in expr.split("||")]
                if all(r in later for r in roots):
                    unresolved = True
                    break
            if unresolved:
                continue
        literal = isinstance(value, str) and not value.startswith("${")
        out[name] = value if literal or not isinstance(value, str) else (
            {"duedate": "d"} if name == "fields" else "x")
    return out


# the W1-02 write steps of the conclusion card and of its rejection, by id
W1_02_WRITES = (("s05c_conclusion_approval", ("s06ka_jira_add_attachment", "s06kb_jira_add_comment",
                                              "s06kc_jira_update_issue", "s07kc_jira_transition")),)


@pytest.mark.parametrize("step_id", W1_02_WRITES[0][1])
def test_every_w1_02_write_row_has_a_readable_line_from_its_real_arguments(step_id):
    """Red when a label line reads an argument name the step does not pass (the card row is
    then empty — FADS-52332, run_2bc188ff47b34db5)."""
    steps = _compiled_w1_02()
    step = next(s for s in steps if s["id"] == step_id)
    arguments = _plan_time_arguments(steps, W1_02_WRITES[0][0], step)
    row = describe_action({"step_id": step_id, "server": step["inputs"]["server"],
                           "tool": step["inputs"]["tool"], "arguments": arguments},
                          strategy="item_actor_pat", owner="o", runner="r", browse_url="")
    assert not row.get("unlabeled"), step_id
    if step_id.startswith("s07kc_"):  # a transition: its main sentence says it all, no line
        assert row["lines"] == [], (step_id, row.get("lines"))
        return
    assert [line for line in row["lines"] if line], (step_id, arguments, row.get("lines"))


def test_the_reject_only_write_is_labeled_even_when_its_fields_are_not_known_yet():
    """Its ``fields`` come from a step that runs after the card: the row keeps the tool label
    (the Portal shows «Nếu từ chối: <label>»), never an unlabeled technical row."""
    steps = _compiled_w1_02()
    step = next(s for s in steps if s["id"] == "s05kr_jira_update_issue")
    row = describe_action({"step_id": step["id"], "server": step["inputs"]["server"],
                           "tool": step["inputs"]["tool"],
                           "arguments": _plan_time_arguments(steps, "s05c_conclusion_approval", step)},
                          strategy="item_actor_pat", owner="o", runner="r", browse_url="")
    assert row["label"] == "Ghi trường lên ticket" and not row.get("unlabeled")


def test_the_attachment_and_transition_lines_read_the_real_arguments():
    assert _row("jira_add_attachment", {"filename": "a.png", "mime": "image/png"})["lines"] \
        == ["Đính kèm: ảnh bằng chứng"]
    assert _row("jira_add_attachment", {"filename": "a.pdf", "mime": "application/pdf"})["lines"] \
        == ["Đính kèm: tệp"]
    # the main sentence already says it all: no second line repeating it
    assert _row("jira_transition", {"issue_key": "FADS-1"})["lines"] == []


def test_a_reject_only_step_row_is_marked_apart_from_the_approve_rows():
    """The approval step's own ``on_reject_steps`` is the one source: red when the marking
    (``mark_reject_only`` / ``_reject_only_ids``) is removed."""
    from services.runtime.tools.approval_preview import (
        ON_REJECT_KEY, _reject_only_ids, mark_reject_only)

    steps = _compiled_w1_02()
    reject_only = _reject_only_ids({"steps": steps}, "s05c_conclusion_approval")
    assert "s05kr_jira_update_issue" in reject_only and "s06kc_jira_update_issue" not in reject_only
    rows = [{"step_id": "s05kr_jira_update_issue[0]"}, {"step_id": "s06kc_jira_update_issue[0]"},
            {"step_id": "s07kc_jira_transition"}]
    mark_reject_only(rows, reject_only)
    assert [bool(r.get(ON_REJECT_KEY)) for r in rows] == [True, False, False]
    assert _reject_only_ids({"steps": steps}, None) == set()


# ── spec approval-card-concise R-3 / R-4: «<tên>: <giá trị>», the comment as its own text ───────

TADS_69177_FIELDS = {"customfield_10101": "TADS-6550", "customfield_10403": "2026-12-18",
                     "customfield_10530": [{"id": "17929"}], "customfield_11114": {"name": "10001"},
                     "duedate": "2026-12-31", "labels": ["GORIC", "Oshin"]}
TADS_69177_LINE = ("PL: GORIC · Hạn: 31/12/2026 · Ngày bắt đầu: 18/12/2026 · Epic: TADS-6550 · "
                   "Monitor: monitor01 (10001) · Nhãn: GORIC, Oshin")


def _update_row(fields, approval_values=None) -> dict:
    cand = {"step_id": "s06kc[0]", "server": "jira-write", "tool": "jira_update_issue",
            "arguments": {"issue_key": "TADS-69177", "fields": fields}}
    if approval_values is not None:
        cand["approval_values"] = approval_values
    return describe_action(cand, strategy="item_actor_pat", owner="o", runner="r", browse_url="")


def test_the_fields_of_one_real_card_read_as_name_and_value(monkeypatch):
    from services.runtime import directory_subject as ds

    monkeypatch.setattr(ds, "subject_of", lambda ref: "monitor01")
    row = _update_row(TADS_69177_FIELDS, {"customfield_10530": "GORIC",
                                          "customfield_11114": "monitor01@example.invalid"})
    assert row["lines"] == [TADS_69177_LINE]
    assert "Sẽ cập nhật" not in row["lines"][0]


def test_a_value_the_step_does_not_name_shows_raw_and_no_field_is_dropped():
    row = _update_row(TADS_69177_FIELDS)  # no approval_values: PL = its id, Monitor = its code
    assert row["lines"] == [TADS_69177_LINE.replace("PL: GORIC", "PL: 17929").replace(
        "monitor01 (10001)", "10001")]


def test_an_email_the_directory_cannot_name_stays_the_email(monkeypatch):
    from services.runtime import directory_subject as ds
    from services.runtime.keycloak_client import DirectoryUnavailableError

    def down(ref):
        raise DirectoryUnavailableError("down")

    values = {"customfield_11114": "monitor01@example.invalid"}
    fields = {"customfield_11114": {"name": "10001"}}
    monkeypatch.setattr(ds, "subject_of", down)
    assert _update_row(fields, values)["lines"] == ["Monitor: monitor01@example.invalid (10001)"]
    monkeypatch.setattr(ds, "subject_of", lambda ref: None)
    assert _update_row(fields, values)["lines"] == ["Monitor: monitor01@example.invalid (10001)"]


@pytest.mark.parametrize(("raw", "named", "expected"), [
    ({"id": "9"}, "GORIC", "PL: GORIC"),                        # id only ⇒ the name alone
    ([{"id": "9"}, {"id": "8"}], "A, B", "PL: A, B"),
    ({"name": "x"}, "GORIC", "PL: GORIC (x)"),                  # a real raw value follows
    ("GORIC", "GORIC", "PL: GORIC"),                            # same ⇒ not repeated
    (None, "GORIC", "PL: GORIC"),
    ("x", "", "PL: x"),                                         # blank reading ⇒ raw
])
def test_the_step_reading_of_a_field_and_its_raw_value(raw, named, expected):
    assert _update_row({"customfield_10530": raw}, {"customfield_10530": named})["lines"] == [expected]


@pytest.mark.parametrize(("value", "expected"), [
    ("2026-12-31", "Hạn: 31/12/2026"), ("2026-12-31T10:00", "Hạn: 2026-12-31T10:00"),
    ({"value": "v"}, "Hạn: v"), ({"key": "K-1"}, "Hạn: K-1"), (["a", {"name": "b"}], "Hạn: a, b"),
    ({"id": "7"}, "Hạn: 7"), ("", "Hạn: (trống)"), (None, "Hạn: (trống)"),
])
def test_value_formats(value, expected):
    assert _update_row({"duedate": value})["lines"] == [expected]


def test_a_value_reads_through_the_same_masking_as_every_argument():
    row = _update_row({"labels": "s3://bucket/secret-key.png"})
    assert "secret-key" not in row["lines"][0]


def test_a_comment_line_is_the_comment_and_a_transition_has_none():
    assert _row("jira_add_comment", {"comment_body": "Dear, xử lý giúp em"})["lines"] \
        == ["Dear, xử lý giúp em"]
    assert _row("jira_transition", {"issue_key": "X-1"})["lines"] == []


# ── the candidate carries the step's approval_values, resolved now ───────────────────────────────

def _card_steps(approval_values) -> list[dict]:
    write = {"id": "s_upd", "activity": "mcp_call", "depends_on": ["appr"],
             "inputs": {"server": "jira-write", "tool": "jira_update_issue",
                        "arguments": {"issue_key": "${item.key}", "fields": {"duedate": "d"}}},
             "for_each": {"as": "item", "over": "${rows}"}}
    plain = {**write, "id": "s_plain", "inputs": {**write["inputs"], "arguments": {"fields": {}}}}
    plain.pop("for_each")
    if approval_values is not None:
        write["approval_values"] = plain["approval_values"] = approval_values
    return [{"id": "appr", "type": "approval"}, write, plain]


def _candidates(approval_values) -> dict[str, dict]:
    from services.runtime.executor import _resolve_value
    from services.runtime.tools.mcp_egress_bindings import egress_candidates

    rows = egress_candidates(_card_steps(approval_values), "appr",
                             {"rows": [{"key": "A-1", "mon": "m@x.vn"}], "pl": "GORIC"},
                             _resolve_value)
    return {r["step_id"].split("[", 1)[0]: r for r in rows}


def test_approval_values_are_resolved_for_a_plain_step_and_per_for_each_item():
    got = _candidates({"customfield_10530": "${pl || ''}", "customfield_11114": "${item.mon || ''}",
                       "labels": "${nowhere.x}"})
    # a for_each item sees ``item``; a plain step does not (``|| ''`` ⇒ empty); an entry that cannot
    # resolve at all is left out, never kept as a half-resolved template
    assert got["s_upd"]["approval_values"] == {"customfield_10530": "GORIC",
                                               "customfield_11114": "m@x.vn"}
    assert got["s_plain"]["approval_values"] == {"customfield_10530": "GORIC",
                                                 "customfield_11114": ""}


@pytest.mark.parametrize("declared", [None, {}, "not a mapping", ["x"], {"labels": "${nowhere.x}"}])
def test_no_approval_values_key_unless_something_resolved(declared):
    got = _candidates(declared)
    assert "approval_values" not in got["s_upd"] and "approval_values" not in got["s_plain"]
