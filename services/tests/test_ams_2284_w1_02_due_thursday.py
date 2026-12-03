"""#2284 (AMS chốt 2026-11-18) — W1-02 ``s02e_transform`` Due date lands on the THURSDAY right
after the Wednesday train.

Rule: ``sla_days`` unchanged (High +7 / Medium +14 / Low +20), then
``train_days = ((4 - dt_weekday(base_date)) % 7) or 7`` for High / Medium / Low (a base date
that is already a Thursday moves to the Thursday of the next week, #2705 — W1-02 1.57.1; #2284
had kept it), Critical = the creation date. ``duedate_override`` still wins.

Offline, no DB: the finished pack's own derivations run through ``specs.expr_engine`` (as the
``column_derive`` op runs them), on a ``created`` parsed at the boundary like the step's
``column_formats`` does.

Red when reverted: the old expression ``((3 - dt_weekday(..)) % 7) or 1`` lands on the
Wednesday itself (and the next Wednesday when the base is one), so every example below fails;
the #2284 expression without ``or 7`` keeps a Thursday base date, so the Thursday-base
examples (and the TADS-68139 one) fail.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
FINISHED = PACKS / "ams-w1-ticket-coordination.json"
AUTHORING = PACKS / "authoring/ams-w1-ticket-coordination.json"
W1_02, STEP = "wf_ams_w1_02", "s02e_transform"
#: the date columns of the step, in the order the op derives them (all that the rule reads)
DATE_COLUMNS = ("sla_days", "base_date", "train_days", "due_date_rule", "due_date")
CREATED_FORMAT = "%Y-%m-%dT%H:%M:%S.%f%z"  # the step's column_formats.created


def _derivations() -> dict[str, str]:
    wf = next(w for w in json.loads(FINISHED.read_text("utf-8"))["workflows"] if w["id"] == W1_02)
    step = next(s for s in wf["definition"]["steps"] if s["id"] == STEP)
    assert step["params"]["column_formats"]["created"] == CREATED_FORMAT
    return {d["as"]: d["expr"] for d in step["params"]["derivations"]}


def _find_train_days(node) -> list[str]:
    """Every ``train_days`` expression under *node* (the overlay nests the step deeper)."""
    found: list[str] = []
    if isinstance(node, dict):
        if node.get("as") == "train_days":
            found.append(node["expr"])
        for value in node.values():
            found += _find_train_days(value)
    elif isinstance(node, list):
        for value in node:
            found += _find_train_days(value)
    return found


def _due(priority: str, created: str, override: str = "") -> dict:
    """The step's date columns for one ticket (``created`` = ``YYYY-MM-DD``, 10:00 +0700)."""
    from services.runtime.specs.expr_engine import evaluate

    exprs = _derivations()
    col = {"priority": priority, "duedate_override": override,
           "created": datetime.strptime(f"{created}T10:00:00.000+0700", CREATED_FORMAT)}
    for name in DATE_COLUMNS:
        col[name] = evaluate(exprs[name], {"col": col})
    return col


#: (priority, created, base date, due date) — the AMS examples of 2026-11-18 (+ Wed / Thu High),
#: with a Thursday base date moved a week (#2705) and the real ticket TADS-68139
EXAMPLES = [
    ("High", "2026-11-17", "2026-11-24", "2026-11-26"),     # created Tue → base Tue → Thu
    ("High", "2026-11-18", "2026-11-25", "2026-11-26"),     # created Wed → base Wed → next day
    ("High", "2026-11-19", "2026-11-26", "2026-12-03"),     # created Thu → base Thu → next week
    ("High", "2026-11-20", "2026-11-27", "2026-12-03"),     # created Fri → base Fri → next Thu
    ("Medium", "2026-11-17", "2026-12-01", "2026-12-03"),
    ("Low", "2026-11-20", "2026-12-10", "2026-12-17"),      # base already a Thursday → +7
    ("High", "2026-12-03", "2026-12-10", "2026-12-17"),     # TADS-68139 (was 2026-12-10)
    ("Critical", "2026-11-17", "2026-11-17", "2026-11-17"),  # due = created, no train
]


@pytest.mark.parametrize(("priority", "created", "base", "due"), EXAMPLES)
def test_due_date_lands_on_the_thursday_after_the_train(priority, created, base, due):
    col = _due(priority, created)
    assert col["base_date"].strftime("%Y-%m-%d") == base
    assert col["due_date_rule"] == col["due_date"] == due


def test_a_base_date_on_thursday_moves_a_full_week_and_critical_never_moves():
    assert _due("High", "2026-11-19")["train_days"] == 7
    assert _due("Low", "2026-11-20")["train_days"] == 7
    assert _due("High", "2026-12-03")["train_days"] == 7  # TADS-68139
    assert _due("Critical", "2026-11-18")["train_days"] == 0


@pytest.mark.parametrize("priority", ["High", "Medium", "Low"])
def test_every_creation_weekday_ends_on_a_thursday_one_to_seven_days_after_the_sla_date(priority):
    """Generic over the weekday (not one case): 14 consecutive creation days."""
    first = datetime(2026, 11, 9)
    for offset in range(14):
        created = (first + timedelta(days=offset)).strftime("%Y-%m-%d")
        col = _due(priority, created)
        due = datetime.strptime(col["due_date"], "%Y-%m-%d")
        assert due.isoweekday() == 4, (priority, created, col["due_date"])
        assert 1 <= (due.date() - col["base_date"].date()).days <= 7, (priority, created)


def test_the_ticket_duedate_override_still_wins():
    col = _due("High", "2026-11-17", override="2026-12-01")
    assert col["due_date"] == "2026-12-01" and col["due_date_rule"] == "2026-11-26"


def test_pack_and_overlay_carry_the_same_new_train_days_expression():
    finished = _derivations()["train_days"]
    assert "((4 - dt_weekday(col['base_date'])) % 7) or 7" in finished
    assert "3 - dt_weekday" not in finished and " or 1" not in finished
    assert _find_train_days(json.loads(AUTHORING.read_text("utf-8"))) == [finished]
