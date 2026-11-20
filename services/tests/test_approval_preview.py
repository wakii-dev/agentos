"""approval-preview: a card row says what runs, on which ticket, with whose credential."""
from services.runtime.tools.approval_preview import CUT_MARK, MAX_VALUE_CHARS, describe_action

CAND = {"step_id": "s05", "server": "jira-write", "tool": "jira_add_comment", "conditional": True,
        "arguments": {"issue_key": "TADS-1", "comment_body": "x" * (MAX_VALUE_CHARS + 5)}}


def _row(strategy, url="https://jira.test/browse/{key}"):
    return describe_action(CAND, strategy=strategy, owner="own", runner="run", browse_url=url)


def test_owner_credential_and_link():
    row = _row("skill_owner_secret")
    assert (row["actor"], row["actor_name"]) == ("owner", "own")
    assert row["ticket_url"] == "https://jira.test/browse/TADS-1"
    assert row["conditional"] is True
    assert len(row["arguments"]["comment_body"]) == MAX_VALUE_CHARS
    assert row["arguments"]["comment_body"].endswith(CUT_MARK)  # #2335: the cut is visible


def test_approver_has_no_name_yet():
    assert (_row("approver_pat")["actor"], _row("approver_pat")["actor_name"]) == ("approver", "")


def test_unknown_strategy_and_no_template():
    row = _row(None, url="")
    assert row["actor"] == "unknown" and row["ticket_url"] == ""


def test_a_value_within_the_limit_is_kept_whole_without_a_mark():
    whole = "y" * MAX_VALUE_CHARS
    row = describe_action({**CAND, "arguments": {"issue_key": "TADS-1", "comment_body": whole}},
                          strategy=None, owner="", runner="", browse_url="")
    assert row["arguments"]["comment_body"] == whole
