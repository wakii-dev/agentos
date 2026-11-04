"""A TEST env asks Jira for its test tickets, not a page of real ones (GitLab #1822).

``narrow_jql_to_test`` / ``test_scoped_arguments`` (``triggers/ticket_query``): with
``AGENTOS_TICKET_POLL_SUMMARY_PREFIXES`` set, a READ's ``jql`` is AND-ed with a summary
search per prefix BEFORE the capped search runs (W1-03 took the 50 oldest of ~881 real
tickets, then filtered ⇒ 0); prod (no prefix) and writes are unchanged.
"""
from __future__ import annotations

from datetime import datetime, timezone

from services.runtime.triggers import ticket_query as tq

JQL = 'project in (TADS) AND status = "1. Confirm" ORDER BY updated ASC'


def test_jql_gets_a_summary_filter_before_order_by():
    got = tq.narrow_jql_to_test(JQL, ("AI TEST", "TEST AI"))
    assert got == ('(project in (TADS) AND status = "1. Confirm") AND (summary ~ "\\"ai test\\"" '
                   'OR summary ~ "\\"aitest\\"" OR summary ~ "\\"test ai\\"" '
                   'OR summary ~ "\\"testai\\"") ORDER BY updated ASC')


def test_no_prefix_or_no_order_by():
    assert tq.narrow_jql_to_test(JQL, ()) == JQL
    assert tq.narrow_jql_to_test("project = X", ("AI TEST",)) == (
        '(project = X) AND (summary ~ "\\"ai test\\"" OR summary ~ "\\"aitest\\"")')


def test_scoped_arguments_reads_only(monkeypatch):
    monkeypatch.setenv("AGENTOS_TICKET_POLL_SUMMARY_PREFIXES", "AI TEST")
    read = tq.test_scoped_arguments({"jql": "project = X", "max_results": 50}, effects="read")
    assert 'summary ~ "\\"ai test\\""' in read["jql"] and read["max_results"] == 50
    assert tq.test_scoped_arguments({"jql": "project = X"}, effects="write") == {
        "jql": "project = X"}
    assert tq.test_scoped_arguments({"issue_key": "X-1"}, effects="read") == {"issue_key": "X-1"}
    monkeypatch.setenv("AGENTOS_TICKET_POLL_SUMMARY_PREFIXES", "")
    assert tq.test_scoped_arguments({"jql": "project = X"}, effects="read") == {
        "jql": "project = X"}


def test_poll_arguments_carry_the_test_filter():
    schema = {"properties": {"jql": {"type": "string"}}, "required": ["jql"]}
    since = datetime(2026, 11, 4, 8, 0, tzinfo=timezone.utc)
    args = tq.build_poll_arguments(schema, query=JQL, since=since, test_prefixes=("AI TEST",))
    assert args["jql"].startswith('((project in (TADS) AND status = "1. Confirm") AND updated')
    assert 'summary ~ "\\"ai test\\""' in args["jql"]
    assert args["jql"].endswith("ORDER BY updated ASC")
