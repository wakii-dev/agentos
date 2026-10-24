"""S1c-data — list access ``${a.list.0.x}`` on every resolver (pilot G-2, W1-01#1.2).

The same path must resolve to the same value on the Temporal body
(``workflow_resolve._resolve``), the dev executor (``executor._resolve_value``) and the
shared guard (``specs.guard``); the activate-time static check must accept it.
"""
from __future__ import annotations

import pandas as pd
import pytest

from services.runtime.executor import _resolve_value
from services.runtime.refs import walk_path
from services.runtime.specs.guard import eval_guard, neutralize_fallbacks
from services.runtime.workflow_resolve import _resolve

# The W1 pilot shape: a jira_get_issue result with an attachment list.
VARS = {"s01a_jira_get_issue": {"key": "AMS-101",
                                "attachments": [{"id": "9001"}, {"id": "9002"}]},
        "s04": {"rows_mapped": pd.DataFrame([{"pl": "PL1", "role": "Dev phụ trách"}])}}


@pytest.mark.parametrize("resolve", [_resolve, _resolve_value])
def test_index_into_a_list_on_both_engines(resolve):
    assert resolve("${s01a_jira_get_issue.attachments.0.id}", VARS) == "9001"
    assert resolve("${s01a_jira_get_issue.attachments.1.id}", VARS) == "9002"
    assert resolve("id ${s01a_jira_get_issue.attachments.1.id}!", VARS) == "id 9002!"


@pytest.mark.parametrize("resolve", [_resolve, _resolve_value])
def test_an_out_of_range_index_fails_loud_on_both_engines(resolve):
    from services.runtime.refs import UnresolvedReferenceError

    assert resolve("${s01a_jira_get_issue.attachments.7.id}", VARS) is None
    with pytest.raises(UnresolvedReferenceError):
        resolve("${s01a_jira_get_issue.attachments.7.id}", VARS, fail_loud=True)


def test_a_frame_row_reads_like_the_records_row_of_the_other_engine():
    frame = walk_path(VARS, ["s04", "rows_mapped", "0", "pl"])
    records = walk_path({"s04": {"rows_mapped": [{"pl": "PL1"}]}}, ["s04", "rows_mapped", "0",
                                                                     "pl"])
    assert frame == records == "PL1"


def test_a_guard_reads_an_indexed_path():
    assert eval_guard("s01a_jira_get_issue.attachments.1.id == '9002'", VARS, default=False)
    assert not eval_guard("s01a_jira_get_issue.attachments.0.id == '9002'", VARS,
                          default=True)


def test_the_activate_time_check_accepts_an_indexed_guard():
    from services.runtime.ai.activate_flow import _invalid_guards

    ok = {"steps": [{"id": "a", "guard": "s01.issues.0.priority == 'High' and x > 1"}]}
    bad = {"steps": [{"id": "b", "guard": "s01.issues.0.priority =="}]}
    assert _invalid_guards(ok) == []
    assert [sid for sid, _ in _invalid_guards(bad)] == ["b"]
    assert neutralize_fallbacks("a.b.0.c > 1") == "indexedvalue > 1"
