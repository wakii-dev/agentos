"""#2241: W1-02 ``s04_narrative`` never gets the Jira editmeta (#2335: nor any s02e column).

``s02e_transform`` carries the ticket's whole Jira edit metadata (``edit_fields`` + its
index ``ef``, ~180K characters on a real TADS ticket) to look up option ids. Handing the
whole row to the narrative put that metadata in the prompt (~98K tokens) and the NER layer
of the redactor OOM-killed the worker (dev EKS 2026-11-17). The context now names columns.
"""

from __future__ import annotations

import json

from services.tests._golden_fake_engine import compile_workflows, run_golden
from services.tests.test_s1_w1_02_pic_evidence import W1_02_NARRATIVE
from services.tests.test_s1_w1_pack import GOLDEN as W1_GOLDEN
from services.tests.test_s1_w1_pack import TENANT as W1_TENANT
from services.tests.test_s1_w1_pack import _pack as w1_pack

#: The golden case whose Jira editmeta has allowed values (PL option list).
_CASE = "pl_not_in_allowed_values_skips_pl"


def _narrative_context(tmp_path) -> tuple[dict, dict]:
    """``(s04_narrative context as resolved for the model, s02e_transform row)``."""
    from services.runtime.executor import _resolve_value

    lines = (W1_GOLDEN / "wf_ams_w1_02.jsonl").read_text("utf-8").splitlines()
    case = next(c for c in map(json.loads, lines[1:]) if c["id"] == _CASE)
    golden = tmp_path / "w1.jsonl"
    golden.write_text("\n".join([lines[0], json.dumps(case, ensure_ascii=False)]) + "\n",
                      "utf-8")
    _code, _scores, engine = run_golden(golden, tmp_path / "out",
                                        compile_workflows(w1_pack(), W1_TENANT),
                                        tenant=W1_TENANT)
    (state,) = engine._state.values()
    step = next(s for s in state["compiled"].definition["steps"] if s["id"] == W1_02_NARRATIVE)
    context = _resolve_value(step["inputs"], state["vars"])["context"]
    row = state["vars"]["s02e_transform"]["rows_derived"]["records"][0]
    return context, row


def test_narrative_context_leaves_the_jira_editmeta_out(tmp_path):
    context, row = _narrative_context(tmp_path)
    assert row["edit_fields"] and row["ef"]  # the metadata IS in the row W1-02 computes
    text = json.dumps(context, ensure_ascii=False, default=str)
    assert "allowed_values" not in text
    # #2335 (spec ams-use-case-contract R-6, coordinator decision): the context reads no
    # s02e_transform column at all any more — the #2241 class (a whole row in the prompt)
    # cannot come back through a named column either
    assert "due" not in context


def test_narrative_context_keeps_only_problem_and_conclusion(tmp_path):
    """#2335 replaces #2241's list of 13 s02e columns: the model drafts problem / data checked /
    conclusion only, so it gets the ticket's own text (and, on a run with a conclusion, the use
    case's conclusion — ``s04k_conclusion_narrative``) — no PL, due date, assignee or check note to restate
    (those are the Jira fields / the comment)."""
    context, _row = _narrative_context(tmp_path)
    # this run has no conclusion (no reply from a use case) ⇒ the problem-only draft (#2335
    # review P2): the ticket's own text and nothing else
    assert set(context) == {"issue_key", "summary", "description"}
