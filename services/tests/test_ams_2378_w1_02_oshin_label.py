"""#2378 — W1-02 labels every ticket it writes with the tracking label «Oshin» (AMS early-phase tracking).

``s02e_transform`` builds the ``fields`` object that ``s06c`` / ``s06kc`` write to Jira after the card
is approved. Jira replaces the whole ``labels`` list, so the new ``labels_final`` derivation merges
the labels already on the ticket (``ticket_labels`` = ``s02a_jira_get_issue.labels``), the run's
``labels`` input and the tracking label(s) of the pack table ``ams_ticket_tracking_labels`` —
empty skipped, duplicates dropped, order kept. «Oshin» is DATA of the pack (that table), not text
in an expression: an empty table writes no tracking label. The rejection branch
(``s05r_*`` / ``s05kr_*``) builds its own ``fields`` and never carries labels.

Offline, no DB: the pack's own bindings resolved with ``executor._resolve_value`` and its
expressions run through ``specs.expr_engine`` (as ``column_derive`` does).
Red when reverted: every test below.
"""
from __future__ import annotations

import json

import pytest

from services.tests.test_ams_w1_02_conclusion_approval import (
    _derive, _pack, _resolve, _run_vars, _steps, _tables,
)

#: s02e columns the date op computes (the offline run takes ``due_date`` preset instead)
DATE_COLUMNS = {"sla_days", "base_date", "train_days", "due_date_rule", "due_date"}
TRACKING = "Oshin"
CREATED = "2026-10-20T09:15:00.000+0700"


def _s02e(*, ticket_labels=None, labels=None, tracking=None, **inputs) -> dict:
    """``s02e_transform`` columns on one run, the row resolved from the pack's own bindings.
    ``ticket_labels`` = the labels ``s02a_jira_get_issue`` read (``None`` ⇒ the key is absent);
    ``tracking`` = the rows of ``ams_ticket_tracking_labels`` (``None`` ⇒ the pack's own)."""
    from services.runtime.specs.expr_engine import evaluate

    run = {"project_key": "TADS", **inputs}
    if labels is not None:
        run["labels"] = labels
    vars_ = _run_vars(**run)
    if tracking is not None:
        vars_["table"]["ams_ticket_tracking_labels"] = tracking
    ticket = {**vars_["s02a_jira_get_issue"], "created": CREATED, "priority": "High"}
    if ticket_labels is not None:
        ticket["labels"] = ticket_labels
    vars_.update({"s02a_jira_get_issue": ticket,
                  "s02b_jira_get_edit_fields": {"items": []},
                  "s02c_team_pic": {"rows_mapped": [{"assignee": ""}]},
                  "s01_mapping": {"rows_mapped": [{"assignee": "TrungTM7"}]}})
    step = _steps()["s02e_transform"]
    col = _resolve(step["inputs"]["rows"][0], vars_)
    col["due_date"] = "2026-10-29"
    for d in step["params"]["derivations"]:
        if d["as"] not in DATE_COLUMNS:
            col[d["as"]] = evaluate(d["expr"], {"col": col})
    return col


# ── the label is pack data, wired from the ticket and the table ──────────────

def test_the_tracking_label_is_a_pack_table_row_not_text_in_an_expression():
    table = next(t for t in _pack()["tables"] if t["name"] == "ams_ticket_tracking_labels")
    assert table["rows"] == [{"label": TRACKING}] and [c["name"] for c in table["columns"]] == ["label"]
    s02e = _steps()["s02e_transform"]
    assert TRACKING not in json.dumps(s02e["params"], ensure_ascii=False)
    row = s02e["inputs"]["rows"][0]
    assert row["ticket_labels"] == "${s02a_jira_get_issue.labels?}"
    assert row["tracking_cfg"] == "${table.ams_ticket_tracking_labels}"
    fields = next(d for d in s02e["params"]["derivations"] if d["as"] == "fields")["expr"]
    assert "['labels', col['labels_final']]" in fields and "col['labels']]" not in fields


def test_labels_final_is_derived_before_fields():
    order = [d["as"] for d in _steps()["s02e_transform"]["params"]["derivations"]]
    assert order.index("tracking_labels") < order.index("labels_final") < order.index("fields")


# ── (a) approved run: the old labels are kept, «Oshin» is added, no duplicate ─

def test_the_fields_keep_the_ticket_labels_and_the_input_labels_and_add_the_tracking_label():
    col = _s02e(ticket_labels=["Data_Bravo", "Keep"], labels=["Extra", "Keep", ""])
    assert col["tracking_labels"] == [TRACKING]
    assert col["labels_final"] == ["Data_Bravo", "Keep", "Extra", TRACKING]  # order kept, one Keep
    assert col["fields"]["labels"] == ["Data_Bravo", "Keep", "Extra", TRACKING]


def test_a_ticket_without_labels_gets_the_tracking_label_alone():
    for ticket_labels in (None, []):
        assert _s02e(ticket_labels=ticket_labels)["fields"]["labels"] == [TRACKING]


@pytest.mark.parametrize("run", [{}, {"handoff": False}], ids=["handoff", "run_by_hand"])
def test_every_lane_with_a_conclusion_carries_the_label(run):
    """#2411: only these lanes — a monitor_only / fields_only / transition_only / assign_only
    lane writes no tracking label (services/tests/test_ams_2411_2413_w1_label_assignee_classify)."""
    assert _s02e(ticket_labels=["Data_Bravo"], **run)["fields"]["labels"] == ["Data_Bravo", TRACKING]


# ── (b) the ticket already has «Oshin»: not repeated ─────────────────────────

@pytest.mark.parametrize(("ticket_labels", "labels", "want"), [
    (["Oshin", "Data_Bravo"], None, ["Oshin", "Data_Bravo"]),
    (["Data_Bravo"], ["Oshin"], ["Data_Bravo", "Oshin"]),
    (["Oshin"], ["Oshin", "Oshin"], ["Oshin"]),
])
def test_an_existing_tracking_label_is_not_repeated(ticket_labels, labels, want):
    assert _s02e(ticket_labels=ticket_labels, labels=labels)["fields"]["labels"] == want


# ── data switch: no row / an empty label ⇒ no tracking label ─────────────────

@pytest.mark.parametrize("tracking", [[], [{"label": ""}], [{"label": None}]],
                         ids=["no_row", "empty_label", "null_label"])
def test_an_empty_table_switches_the_tracking_label_off(tracking):
    col = _s02e(ticket_labels=["Data_Bravo"], tracking=tracking)
    assert col["tracking_labels"] == [] and col["fields"]["labels"] == ["Data_Bravo"]
    assert "labels" not in _s02e(tracking=tracking)["fields"]


def test_the_label_follows_the_table_row():
    col = _s02e(ticket_labels=["Data_Bravo"], tracking=[{"label": "Track2"}])
    assert col["fields"]["labels"] == ["Data_Bravo", "Track2"]


# ── (c) the rejection branch never writes it ─────────────────────────────────

@pytest.mark.parametrize(("rejecter", "write"), [("s05r_rejecter", "s05r_jira_update_issue"),
                                                 ("s05kr_rejecter", "s05kr_jira_update_issue")])
def test_a_rejected_card_writes_no_tracking_label(rejecter, write):
    steps = _steps()
    assert steps[write]["params"]["fields"] == f"${{{rejecter}.rows_derived.0.fields}}"
    for sid in (rejecter, write):
        assert TRACKING not in json.dumps(steps[sid], ensure_ascii=False), sid
        assert "s02e_transform" not in json.dumps(steps[sid]["params"]), sid
    row = {"who": "", "reason": "", "monitors": _tables()["ams_monitors"],
           "edit_fields": [{"id": "customfield_11114"}]}
    fields = _derive(steps[rejecter], row)["fields"]
    assert "labels" not in fields and TRACKING not in json.dumps(fields)


def test_the_approved_writes_send_the_fields_of_s02e():
    steps = _steps()
    assert steps["s06c_jira_update_issue"]["params"]["fields"] == "${s02e_transform.rows_derived.0.fields}"
    # #2587: s06kc narrows assignee post-approval via override_fields || s02e_transform.fields
    assert steps["s06kc_jira_update_issue"]["params"]["fields"] == (
        "${s05cz_actor.rows_derived.0.override_fields || s02e_transform.rows_derived.0.fields}")
