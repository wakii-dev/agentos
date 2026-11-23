"""spec ams-approval-card-ticket-info R-9 (T-1) — description clipping (AD-13), captured_at
(AD-12) and the two output shapes. No database."""
from __future__ import annotations

import asyncio
import re

import pytest

from services.runtime import approval_ticket as at

ISO = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+00:00$")


@pytest.mark.parametrize("n", [1, 1999, 2000])
def test_up_to_limit_is_kept_verbatim(n) -> None:
    assert at.clip_description("a" * n) == "a" * n


def test_zero_and_blank_and_non_string_give_none() -> None:
    for v in ("", "   \n\t ", None, 5, ["x"], {"a": 1}, b"x"):
        assert at.clip_description(v) is None


def test_over_limit_total_is_exactly_2000_with_ellipsis() -> None:
    out = at.clip_description("a" * 2001)
    assert len(out) == 2000 and out.endswith("…") and out[:-1] == "a" * 1999
    assert len(at.clip_description("a" * 50000)) == 2000


def test_cut_at_last_newline_in_second_half() -> None:
    text = "a" * 1500 + "\n" + "b" * 1000
    out = at.clip_description(text)
    assert out == "a" * 1500 + "…"


def test_newline_in_first_half_is_ignored_and_trailing_space_removed() -> None:
    out = at.clip_description("a" * 100 + "\n" + "b" * 3000)
    assert len(out) == 2000 and "\n" in out and out.endswith("b…")
    out = at.clip_description("a" * 1200 + "   \n" + "b" * 1000)
    assert out == "a" * 1200 + "…"  # the cut line's trailing blanks go


def test_crlf_normalised_and_ends_trimmed() -> None:
    assert at.clip_description("\r\n  line1\r\nline2\rline3  \n\n") == "line1\nline2\nline3"


def test_vietnamese_and_emoji_count_by_code_point() -> None:
    text = "ế" * 1998 + "😀" + "x" * 10
    out = at.clip_description(text)
    assert len(out) == 2000 and out.endswith("…") and "😀" in out
    short = "Lỗi thanh toán 😀 ví"
    assert at.clip_description(short) == short


class _Store:
    def __init__(self, steps=None):
        self.steps = steps or []

    def get_run(self, run_id):
        return {"run_id": run_id, "workflow_id": "wf_ams_desc", "inputs": {"issue_key": "TADS-1"}}

    def list_steps(self, run_id):
        return self.steps

    def list_approvals(self, **kw):
        return []


def _enrich(store, payload=None, **kw):
    return asyncio.run(at.enrich_card(store, "r1", payload, definition={
        "domain": "ams", "steps": [{"id": "g", "activity": "mcp_call", "inputs": {
            "tool": "jira_get_issue", "arguments": {"issue_key": "${issue_key}"}}}]}, **kw))


def test_view_from_issue_flat_and_nested_description_shapes() -> None:
    assert at.view_from_issue({"description": "flat"}, "A-1")["description"] == "flat"
    nested = at.view_from_issue({"fields": {"description": "nested"}}, "A-1")
    assert nested["description"] == "nested"
    both = at.view_from_issue({"description": "top", "fields": {"description": "n"}}, "A-1")
    assert both["description"] == "top"
    for bad in (None, "", "  ", 7, {"type": "doc"}, ["x"]):
        assert "description" not in at.view_from_issue({"description": bad}, "A-1")
        assert "description" not in at.view_from_issue({"fields": {"description": bad}}, "A-1")
    assert "description" not in at.view_from_issue(None, "A-1")


def test_view_from_issue_reporter_semantics_and_field_clipping() -> None:
    v = at.view_from_issue({"reporter": "nva", "reporter_name": "Nguyễn A"}, "A-1")
    assert v["reporter"] == "Nguyễn A"
    assert at.view_from_issue({"reporter": "nva"}, "A-1")["reporter"] == "nva"
    # "" stays "" (a missing value falls through, an empty one does not)
    assert at.view_from_issue({"reporter": "nva", "reporter_name": ""}, "A-1")["reporter"] == ""
    assert at.view_from_issue({}, "A-1")["reporter"] == ""
    long = at.view_from_issue({"summary": "t" * 500, "priority": "p" * 500, "status": "s" * 500,
                               "reporter_name": "r" * 500, "monitor_name": "m" * 500}, "A-1")
    assert len(long["title"]) == 200
    assert all(len(long[k]) == 100 for k in ("priority", "status", "reporter", "monitor"))
    assert set(long) == {"issue_key", "title", "priority", "reporter", "status", "monitor"}


def test_only_known_fields_are_kept_never_comments_or_links() -> None:
    issue = {"summary": "s", "comments": [{"body": "c"}], "attachments": [1],
             "links": [2], "assignee": "x"}
    assert set(at.view_from_issue(issue, "A-1")) == {
        "issue_key", "title", "priority", "reporter", "status"}


def test_declared_description_is_clipped_and_captured_at_is_the_servers() -> None:
    declared = {"issue_key": "TADS-1", "title": "T", "description": "x" * 5000,
                "captured_at": "1999-01-01T00:00:00+07:00"}
    view = _enrich(_Store(), {"ticket_view": declared})["ticket_view"]
    assert len(view["description"]) == 2000 and view["description"].endswith("…")
    assert ISO.match(view["captured_at"]) and view["captured_at"] != declared["captured_at"]


def test_blank_declared_description_has_no_key() -> None:
    view = _enrich(_Store(), {"ticket_view": {"issue_key": "TADS-1", "title": "T",
                                              "description": "  \n "}})["ticket_view"]
    assert "description" not in view


@pytest.mark.parametrize("output,expected", [
    ({"key": "TADS-1", "summary": "S", "description": "flat desc"}, "flat desc"),
    ({"key": "TADS-1", "summary": "S", "fields": {"description": "nested desc"}}, "nested desc"),
])
def test_description_travels_from_step_output_in_both_shapes(output, expected) -> None:
    steps = [{"step_id": "g", "status": "succeeded", "outputs": output}]
    view = _enrich(_Store(steps))["ticket_view"]
    assert view["description"] == expected and ISO.match(view["captured_at"])


def test_description_from_injected_reader_is_clipped() -> None:
    async def reader(key):
        return {"summary": "S", "description": "y" * 3000}

    view = _enrich(_Store(), reader=reader)["ticket_view"]
    assert len(view["description"]) == 2000


def test_key_only_degraded_card_has_captured_at_and_no_description() -> None:
    view = _enrich(_Store())["ticket_view"]
    assert set(view) == {"issue_key", "captured_at"} and ISO.match(view["captured_at"])
