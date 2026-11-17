"""#2241: W1-02 ``s04_narrative`` gets the columns it summarises, never the Jira editmeta.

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
    assert row["edit_fields"] and row["ef"]  # the metadata IS in the row the context reads
    text = json.dumps(context, ensure_ascii=False, default=str)
    assert "allowed_values" not in text
    assert not {"edit_fields", "ef", "chain_map", "pl_rows"} & set(context["due"])


def test_narrative_context_keeps_what_the_summary_needs(tmp_path):
    context, row = _narrative_context(tmp_path)
    due = context["due"]
    for col in ("sla_days", "due_date", "due_date_rule", "assignee_final", "pl_list",
                "pl_unmatched", "skip_note", "ticket_note_block"):
        assert due[col] == row[col], col
    assert due["pl_unmatched"]  # this case: the PL is not an allowed value on Jira
