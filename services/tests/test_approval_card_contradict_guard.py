"""Phiếu duyệt không liệt kê việc chắc chắn không chạy sau phiếu đó (spec approval-card-concise R-5).

A card is open only while its own guard is true (and it is checked again after an approver edits an
input: ``approval_amendments.own_guard`` / ``recheck_problem``). A write below the card whose guard
needs the OPPOSITE of one of the card's conjuncts (``not X`` against ``X``) can never run after it,
yet #2511's ``settled_false`` never settles it while the card has editable inputs.

Red when reverted:
  * ``guard_algebra.contradicts`` / the ``drop_contradicted`` branch of ``egress_candidates`` gone
    → every test below with ``drop_contradicted=True``;
  * the real W1-02 manual card still lists the auto-approve lane (comment, fields, transition).
Pure; the W1-02 definition is the shipped pack.
"""
from __future__ import annotations

import pytest

from services.runtime.executor import _resolve_value
from services.runtime.specs.guard_algebra import contradicts
from services.runtime.tools.mcp_egress_bindings import CONTRADICT_GUARD_PATCH, egress_candidates

# ── contradicts: the exact shape only ────────────────────────────────────────────────────────


@pytest.mark.parametrize(("card", "guard"), [
    ("a and b", "not a and c"),                                   # the step needs not-A, card has A
    ("a and not b", "b and c"),                                   # the card has not-B, step needs B
    ("(a and b)", "((x and not a) and y)"),                       # brackets / nested and
    ("s.rows.0.flag", "not s.rows.0.flag and s.rows.0.other"),    # list-index path, same text
    ("x == 'a'", "y and not x == 'a'"),                           # a comparison is one conjunct
    ("a || b", "not a || b"),                                     # ``||`` fallback run is one name
])
def test_contradicts_when_one_top_level_conjunct_is_the_not_of_the_other(card, guard):
    assert contradicts(card, guard) is True


@pytest.mark.parametrize(("card", "guard"), [
    ("a", "not a or c"),                  # an ``or`` is one opaque conjunct: proves nothing
    ("a or b", "not a"),                  # the card's conjunct is the whole ``or``
    ("a", "not (a and b)"),               # not of a different (compound) expression
    ("a", "a and b"),                     # same polarity
    ("not a", "not a and b"),
    ("a", "not b"),                       # different names
    ("s.rows.0.flag", "not s.rows.1.flag"),
    ("x == 'a || b'", "not x == 'a||b'"),  # string literals are compared verbatim
    ("", "not a"), (None, "not a"), ("a", ""), ("a", None),
    ("a and", "not a"), ("a", "not a and"),  # unparseable on either side
])
def test_contradicts_proves_nothing_otherwise(card, guard):
    assert contradicts(card, guard) is False


# ── egress_candidates(drop_contradicted=...) ─────────────────────────────────────────────────


def _write(step_id: str, guard: str | None, *, for_each: bool = False) -> dict:
    step = {"id": step_id, "activity": "mcp_call", "depends_on": ["appr"],
            "inputs": {"server": "jira-write", "tool": "jira_add_comment", "compiled_effects": "write",
                       "arguments": {"issue_key": "TADS-1", "body": "x"}}}
    if guard is not None:
        step["guard"] = guard
    if for_each:
        step["for_each"] = {"as": "item", "over": "${rows}", "actor_from": "${item.who}"}
    return step


def _steps(card_extra: dict | None = None) -> list[dict]:
    card = {"id": "appr", "type": "approval", "guard": "lane and manual", **(card_extra or {})}
    return [card, _write("s_auto", "lane and not manual"), _write("s_manual", "lane and manual"),
            _write("s_free", None), _write("s_each", "lane and not manual", for_each=True)]


def _ids(steps, *, drop: bool, vars_=None) -> list[str]:
    rows = egress_candidates(steps, "appr", vars_ if vars_ is not None else {"rows": [{"who": "a@x.vn"}]},
                             _resolve_value, drop_contradicted=drop)
    return [r["step_id"].split("[", 1)[0] for r in rows]


def test_a_write_whose_guard_contradicts_the_card_is_left_off_for_plain_and_for_each_steps():
    assert _ids(_steps(), drop=True) == ["s_manual", "s_free"]


def test_without_the_flag_the_card_is_unchanged():
    assert _ids(_steps(), drop=False) == ["s_auto", "s_manual", "s_free", "s_each"]
    assert CONTRADICT_GUARD_PATCH == "approval-card-contradict-guard-v1"


def test_a_card_that_does_not_recheck_its_guard_drops_nothing():
    """``amend_recheck_guard: false`` ⇒ ``own_guard`` is None: the card's guard may be false
    again after an amendment, so nothing is certain."""
    steps = _steps({"amend_recheck_guard": False})
    assert _ids(steps, drop=True) == ["s_auto", "s_manual", "s_free", "s_each"]


def test_a_card_without_a_guard_drops_nothing():
    steps = _steps()
    del steps[0]["guard"]
    assert _ids(steps, drop=True) == ["s_auto", "s_manual", "s_free", "s_each"]


# ── the real W1-02 manual-assignee card (run_df2d65f9f6e34c7e) ───────────────────────────────

CARD = "s05cm_conclusion_manual_approval"
AUTO_LANE = ("s06ka_", "s06kb_", "s06kc_", "s07kc_")


def _w1_02_steps() -> list[dict]:
    from services.tests import test_s1_w1_pack as base
    from services.tests._golden_fake_engine import compiled_definition

    return compiled_definition(base._pack(), "wf_ams_w1_02")["steps"]


def _w1_02_vars() -> dict:
    return {
        "issue_key": "TADS-69177",
        "s00_run_inputs": {"rows_derived": [{"final_assign_manual": True, "reply_ready": False}]},
        "s02h_ticket_state": {"rows_derived": [{"conclusion_lane": True}]},
        "s02e_transform": {"rows_derived": [{"fields": {"duedate": "2026-12-31"}}]},
        "s04c_actor": {"rows_derived": [{"key": "TADS-69177", "monitor_email": "monitor01@example.invalid"}]},
        "s04d_evidence_items": {"rows_derived": [{"evidence_items": [
            {"key": "TADS-69177", "ref": "x", "filename": "a.png"}]}]},
        "s04e_comment_text": {"rows_derived": [{"comment_body": "Dear, xử lý giúp em"}]},
        "reply_only": False,
    }


def _w1_02_rows(*, drop_contradicted: bool, drop_settled: bool = False) -> list[str]:
    rows = egress_candidates(_w1_02_steps(), CARD, _w1_02_vars(), _resolve_value,
                             drop_settled=drop_settled, drop_contradicted=drop_contradicted)
    return [r["step_id"] for r in rows]


@pytest.mark.parametrize("drop_settled", [False, True])
def test_the_manual_card_no_longer_lists_the_auto_approve_lane(drop_settled):
    got = _w1_02_rows(drop_contradicted=True, drop_settled=drop_settled)
    assert not [s for s in got if s.startswith(AUTO_LANE)], got
    assert any(s.startswith("s06kmc_jira_update_issue") for s in got), got  # the manual lane stays


def test_without_the_fix_the_manual_card_lists_the_auto_approve_lane():
    got = _w1_02_rows(drop_contradicted=False)
    for prefix in ("s06kb_", "s06kc_", "s07kc_"):
        assert any(s.startswith(prefix) for s in got), (prefix, got)
