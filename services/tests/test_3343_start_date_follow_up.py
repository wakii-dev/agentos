"""#3343 (spec jira-transition-start-date T-3 / T-4, D-3 / D-4, AD-1..AD-3) — the Start Date
cluster after every Jira transition.

* library DATA: ``mcp_jira_write_jira_transition@1.1.0`` declares ``start_date_on_transition``
  (clock_now → start_date_stamp → jira_update_issue); ``start_date_stamp@1.0.0`` decides by
  data: a target outside ``skip_statuses`` and a ``date`` field in the edit meta ⇒ write;
* lint ``follow_up``: a value bound in ``params`` counts like ``inputs``; ``${@self.params.x}``
  is the declaring step's own parameter; a step with only author inputs follows by
  ``depends_on``; a declared ``guard`` ⇒ exactly declaring guard AND that condition (by
  conjuncts); ``inherit_for_each`` ⇒ the same ``for_each``;
* generator: binds params where the definition takes them, copies the declaring parameter,
  writes the guard and the ``for_each`` — and what it writes lints clean.

Each test is red when its rule is reverted.
"""
from __future__ import annotations

import asyncio
import copy
import datetime as dt
import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from services.runtime.skills.contract_trial import bind_usage
from services.runtime.workforce_seed import load_pack

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts")]

import _pack_from_template_flow as flow_mod  # noqa: E402
import _pack_from_template_library as lib_mod  # noqa: E402
import _pack_from_template_parts as parts  # noqa: E402
from _pack_lint_follow_up import check_follow_ups  # noqa: E402

PACK_DIR = ROOT / "services" / "runtime" / "workforce_seed" / "packs"
MOVE, WRITE = "mcp_jira_write_jira_transition", "mcp_jira_write_jira_update_issue"
DATE_FIELD = [{"id": "summary", "schema_type": "string"},
              {"id": "customfield_10403", "schema_type": "date"}]
GUARD = "s06qa.rows_derived.0.confirm_go and s06qd.rows_derived.0.go"
FOR_EACH = {"as": "item", "actor_from": "${item.monitor_email}", "max_items": 1,
            "on_item_error": "fail", "over": "${s05z_actor.rows_derived}"}


def _entry(pack_id: str, skill_id: str, version: str = "1.0.0") -> dict:
    return next(e for e in load_pack(pack_id)["skills"]
                if e["skill_id"] == skill_id and e["version"] == version)


def _decl() -> dict:
    return _entry("library-atlassian-aegis", MOVE, "1.1.0")["spec"]["provenance"]["follow_up"]


# ── start_date_stamp: the decision is data ───────────────────────────────────


def _stamp(**row) -> dict:
    from services.runtime.specs.interpreter import Interpreter

    spec = bind_usage(_entry("library-table", "start_date_stamp"), {})
    result = asyncio.run(Interpreter().run_skill_spec(
        spec, {"rows": pd.DataFrame([row])}, extra={"run_id": "r1", "step_id": "s1"}))
    (out,) = result.outputs["rows_derived"].to_dict(orient="records")
    return {"write": bool(out["write"]), "fields": out["fields"]}


WRITE_ON = {"write": True, "fields": {"customfield_10403": "2026-12-18"}}
WRITE_OFF = {"write": False, "fields": {}}


@pytest.mark.parametrize("target", ["3. Testing", "1. Confirm", " 2.\u00a0In  progress "])
def test_a_target_outside_the_skip_list_writes_the_day(target):
    assert _stamp(now_date="2026-12-18", target_status=target, edit_fields=DATE_FIELD) == WRITE_ON


@pytest.mark.parametrize("target", ["9. Closed", "10. CANCELLED", "10.  cancelled", ""])
def test_a_skipped_or_unknown_target_writes_nothing(target):
    assert _stamp(now_date="2026-12-18", target_status=target, edit_fields=DATE_FIELD) == WRITE_OFF


@pytest.mark.parametrize("edit_fields", [
    [{"id": "summary", "schema_type": "string"}],                # the project has no Start Date
    [{"id": "customfield_10403", "schema_type": "string"}],      # not a date field
    [], None])
def test_no_date_field_in_the_edit_meta_writes_nothing_and_does_not_fail(edit_fields):
    assert _stamp(now_date="2026-12-18", target_status="3. Testing",
                  edit_fields=edit_fields) == WRITE_OFF


@pytest.mark.parametrize("now_date", ["", "18/12/2026"])
def test_no_valid_day_writes_nothing(now_date):
    assert _stamp(now_date=now_date, target_status="3. Testing", edit_fields=DATE_FIELD) == WRITE_OFF


def test_the_skip_list_and_the_field_are_row_data_not_code():
    assert _stamp(now_date="2026-12-18", target_status="3. Testing", edit_fields=DATE_FIELD,
                  skip_statuses=["3. TESTING"]) == WRITE_OFF
    assert _stamp(now_date="2026-12-18", target_status="9. Closed", edit_fields=DATE_FIELD,
                  skip_statuses=[]) == WRITE_ON
    other = [{"id": "customfield_1", "schema_type": "date"}]
    assert _stamp(now_date="2026-12-18", target_status="3. Testing", edit_fields=other,
                  field_id="customfield_1") == {"write": True,
                                                "fields": {"customfield_1": "2026-12-18"}}


def test_clock_now_then_stamp_carry_the_author_row_to_the_write(monkeypatch):
    """The cluster as a run reads it: the author's row goes into clock_now, its output into the
    stamp — the day is the system day when the step runs, in the run's zone (R-1: overnight)."""
    from services.runtime.operations import clock_now
    from services.runtime.run_param_check import PARAM_CLOCK_KEY
    from services.runtime.specs.interpreter import Interpreter

    monkeypatch.setattr(clock_now, "system_now",
                        lambda: dt.datetime(2026, 12, 18, 1, 0, tzinfo=dt.timezone.utc))
    extra = {"run_id": "r1", "step_id": "s1", "run_inputs": {
        PARAM_CLOCK_KEY: {"at": "2026-12-17T23:50:00+07:00", "tz": "Asia/Ho_Chi_Minh"}}}
    now = asyncio.run(Interpreter().run_skill_spec(
        bind_usage(_entry("library-table", "clock_now"), {}),
        {"rows": pd.DataFrame([{"target_status": "1. Confirm", "edit_fields": DATE_FIELD}])},
        extra=extra)).outputs["rows_derived"]
    out = asyncio.run(Interpreter().run_skill_spec(
        bind_usage(_entry("library-table", "start_date_stamp"), {}), {"rows": now},
        extra=extra)).outputs["rows_derived"].to_dict(orient="records")[0]
    assert out["fields"] == {"customfield_10403": "2026-12-18"} and bool(out["write"])


# ── the declaration ─────────────────────────────────────────────────────────


def test_the_transition_declares_the_cluster_as_data():
    decl = _decl()
    assert lib_mod.follow_up_problem(decl) is None
    assert decl["id"] == "start_date_on_transition"
    assert [(s["definition"], s["inputs"], s.get("author_inputs"), s.get("guard"),
             s.get("inherit_for_each")) for s in decl["steps"]] == [
        ("clock_now", {}, ["rows"], None, None),
        ("start_date_stamp", {"rows": "${@prev.rows_derived}"}, None, None, None),
        (WRITE, {"issue_key": "${@self.params.issue_key}",
                 "fields": "${@prev.rows_derived.0.fields}"}, None,
         "@prev.rows_derived.0.write", True)]


@pytest.mark.parametrize("mutate", [
    lambda d: d["steps"][2]["inputs"].update(issue_key="${@prev.params.issue_key}"),
    lambda d: d["steps"][2]["inputs"].update(fields="${s07.fields}"),
    lambda d: d["steps"][2]["inputs"].update(fields="${@self.rows..x}"),
    lambda d: d["steps"][0].pop("author_inputs"),                 # nothing binds it at all
    lambda d: d["steps"][2].update(guard="s06qa.rows_derived.0.go"),   # reads outside
    lambda d: d["steps"][2].update(guard="@prev.rows_derived.0.write and ("),
    lambda d: d["steps"][2].update(inherit_for_each="yes"),
])
def test_a_malformed_declaration_fails_loud(mutate):
    decl = copy.deepcopy(_decl())
    mutate(decl)
    assert lib_mod.follow_up_problem(decl) is not None


# ── lint ─────────────────────────────────────────────────────────────────────


CTX = SimpleNamespace(library={(MOVE, v): _entry("library-atlassian-aegis", MOVE, v)
                               for v in ("1.0.0", "1.1.0")})


def _cluster(t: str, guard: str = GUARD) -> list[dict]:
    return [
        {"id": t, "skill_ref": {"skill_id": MOVE, "version": "1.1.0"}, "guard": guard,
         "params": {"issue_key": "${item.key}", "transition_id": "${s06qd.transition_id}"},
         "for_each": copy.deepcopy(FOR_EACH)},
        {"id": f"{t}_now", "skill_ref": {"skill_id": "clock_now"}, "depends_on": [t],
         "guard": guard,
         "inputs": {"rows": [{"target_status": "1. Confirm", "edit_fields": "${s02.items}"}]}},
        {"id": f"{t}_stamp", "skill_ref": {"skill_id": "start_date_stamp"},
         "depends_on": [f"{t}_now"], "inputs": {"rows": f"${{{t}_now.rows_derived}}"}},
        {"id": f"{t}_write", "skill_ref": {"skill_id": WRITE}, "depends_on": [f"{t}_stamp"],
         "guard": f"{guard} and {t}_stamp.rows_derived.0.write",
         "params": {"issue_key": "${item.key}", "fields": f"${{{t}_stamp.rows_derived.0.fields}}"},
         "for_each": copy.deepcopy(FOR_EACH)},
    ]


def _wf(*steps) -> dict:
    return {"definition": {"steps": [s for group in steps for s in group]}}


def _lint(wf: dict) -> list:
    return check_follow_ups(wf, CTX, "$")


def _step(wf: dict, sid: str) -> dict:
    return next(s for s in wf["definition"]["steps"] if s["id"] == sid)


def _drop(wf: dict, sid: str) -> dict:
    wf["definition"]["steps"] = [s for s in wf["definition"]["steps"] if s["id"] != sid]
    return wf


def test_the_full_cluster_wired_through_params_lints_clean():
    assert _lint(_wf(_cluster("t"))) == []
    # the write's two values may also sit in inputs
    wf = _wf(_cluster("t"))
    _step(wf, "t_write")["inputs"] = _step(wf, "t_write").pop("params")
    assert _lint(wf) == []


@pytest.mark.parametrize("sid, missing", [("t_now", "clock_now"),
                                          ("t_stamp", "start_date_stamp"),
                                          ("t_write", WRITE)])
def test_a_missing_part_of_the_cluster_is_refused(sid, missing):
    [finding] = _lint(_drop(_wf(_cluster("t")), sid))
    assert missing in finding.message and "missing or not wired" in finding.message
    assert "[start_date_on_transition]" in finding.message


def test_every_version_of_the_transition_is_held_to_the_declaration():
    wf = _wf(_cluster("t"))
    _step(wf, "t")["skill_ref"]["version"] = "1.0.0"
    assert _lint(wf) == []
    assert _lint(_drop(wf, "t_now"))


def test_one_cluster_does_not_serve_two_transitions():
    """The clock binds only author inputs, so it is tied to ITS transition by depends_on."""
    wf = _wf(_cluster("t"), _cluster("u")[:1])
    [finding] = _lint(wf)
    assert finding.message.startswith("'u' must be followed by clock_now")
    _step(wf, "t_now")["depends_on"] = ["s02"]
    assert len(_lint(wf)) == 2


@pytest.mark.parametrize("mutate", [
    lambda w: _step(w, "t_write")["params"].update(issue_key="${issue_key}"),  # another ticket
    lambda w: _step(w, "t")["params"].pop("issue_key"),       # nothing to copy
    lambda w: _step(w, "t_write")["params"].update(fields="${t_now.rows_derived.0.fields}"),
    lambda w: _step(w, "t_write").update(inputs={"issue_key": "${other}"}),  # contradicts params
    lambda w: _step(w, "t_now").pop("inputs"),               # the author row left out
    lambda w: _step(w, "t_stamp")["inputs"].update(rows="${t.result}"),
])
def test_a_step_bound_to_another_value_is_refused(mutate):
    wf = _wf(_cluster("t"))
    mutate(wf)
    assert _lint(wf) and "not wired" in _lint(wf)[0].message


@pytest.mark.parametrize("guard", [
    "",                                                        # would send fields {} to Jira
    GUARD,                                                     # the declaring guard only
    "t_stamp.rows_derived.0.write",                            # the condition only
    f"{GUARD} and t_stamp.rows_derived.0.write and s09.x",     # skippable on its own
    f"{GUARD} and t_now.rows_derived.0.write",                 # another step's value
])
def test_the_write_carries_exactly_the_declaring_guard_and_the_condition(guard):
    wf = _wf(_cluster("t"))
    _step(wf, "t_write")["guard"] = guard
    assert "not guarded by the declaring step's guard" in _lint(wf)[0].message


def test_the_guard_is_compared_by_conjuncts_not_text():
    wf = _wf(_cluster("t"))
    _step(wf, "t_write")["guard"] = ("t_stamp.rows_derived.0.write and "
                                     "(s06qd.rows_derived.0.go) and s06qa.rows_derived.0.confirm_go")
    assert _lint(wf) == []
    # an ``or`` guard: ``A or B and W`` (what the fixture writes) is not ``(A or B) and W``
    wf = _wf(_cluster("t", guard="s06qa.x or s06qd.y"))
    assert "not guarded" in _lint(wf)[0].message
    _step(wf, "t_write")["guard"] = "(s06qa.x or s06qd.y) and t_stamp.rows_derived.0.write"
    assert _lint(wf) == []


def test_a_clock_or_stamp_with_a_guard_of_its_own_is_refused():
    wf = _wf(_cluster("t"))
    _step(wf, "t_stamp")["guard"] = "s09.go"
    assert "guarded (may be skipped)" in _lint(wf)[0].message


@pytest.mark.parametrize("mutate", [
    lambda w: _step(w, "t_write").pop("for_each"),
    lambda w: _step(w, "t_write")["for_each"].update(actor_from="${item.assignee_email}"),
    lambda w: _step(w, "t_write")["for_each"].update(over="${s04c_actor.rows_derived}"),
])
def test_the_write_runs_per_item_like_the_transition(mutate):
    wf = _wf(_cluster("t"))
    mutate(wf)
    assert "for_each differs" in _lint(wf)[0].message


# ── generator ────────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def library():
    import _pack_from_template_build as build

    return build.load_library(PACK_DIR)


def _generate(library, move_step: dict) -> list[dict]:
    move = next(d for d in library if d.skill_id == MOVE and d.version == "1.1.0")
    out = parts._follow_ups([("mapped", move, [], None)], library, "mapped", ValueError)
    flow, wf_ctx, steps, prev = flow_mod.Flow(), {}, [], None
    for i, (_status, d, _keys, special) in enumerate(out):
        step = {"id": f"s07{'abcd'[i]}", "depends_on": [prev] if prev else [],
                "skill_ref": {"skill_id": d.skill_id, "version": d.version},
                "params": {p: flow_mod.TODO_AUTHOR for p in d.required_params}}
        if i == 0:
            step.update(copy.deepcopy(move_step))
        parts.fill(step, special, flow, wf_ctx)
        parts.after_step(step, d, flow, wf_ctx)
        steps.append(step)
        prev = step["id"]
    return steps


def test_the_generator_writes_the_cluster_lint_accepts(library):
    steps = _generate(library, {"guard": GUARD, "for_each": FOR_EACH,
                                "params": {"issue_key": "${item.key}", "transition_id": "7"}})
    move, now, stamp, write = steps
    assert [s["skill_ref"]["skill_id"] for s in steps] == [
        MOVE, "clock_now", "start_date_stamp", WRITE]
    assert now["inputs"] == {"rows": flow_mod.TODO_AUTHOR}
    assert "guard" not in now and "for_each" not in now and "for_each" not in stamp
    assert stamp["inputs"] == {"rows": "${s07b.rows_derived}"}
    assert "inputs" not in write  # both values are parameters of the write definition
    assert write["params"] == {"issue_key": "${item.key}",
                               "fields": "${s07c.rows_derived.0.fields}"}
    assert write["guard"] == f"({GUARD}) and (s07c.rows_derived.0.write)"
    assert write["for_each"] == FOR_EACH and write["for_each"] is not move["for_each"]
    now["inputs"]["rows"] = [{"target_status": "1. Confirm", "edit_fields": "${s02.items}"}]
    assert _lint({"definition": {"steps": steps}}) == []


def test_the_generator_without_a_declaring_guard_or_items(library):
    steps = _generate(library, {"params": {"issue_key": "", "transition_id": "7"}})
    write = steps[-1]
    assert write["guard"] == "s07c.rows_derived.0.write" and "for_each" not in write
    assert write["params"]["issue_key"] == flow_mod.TODO_AUTHOR  # nothing to copy yet
