"""#3343 slice B (spec jira-transition-start-date T-5, R-1 / R-4 / R-5 / R-6 / R-7, D-2, D-5) —
WF-W1-02 2.4.0 writes Start Date after EVERY Jira transition, through the library's ONE rule
(``mcp_jira_write_jira_transition@1.1.0`` declares the follow-up ``start_date_on_transition``):

* the six transitions (s06qe, s07c, s07hc, s07t3, s07kc, s07kmc) are pinned to 1.1.0 and each is
  followed by ``<lane>_now`` (clock_now) → ``<lane>_start_stamp`` (start_date_stamp) →
  ``<lane>_start_date`` (jira_update_issue); lint ``follow_up`` finds nothing on W1-02, and a
  cluster taken away (or a write that may run without the stamp's ``write``) is a finding;
* the target status is the one the lane already picked (``<pick>.matched.0.to``, s06qe:
  ``s06qd_confirm_target.rows_derived.0.target``), the edit meta is ``s02b``'s — names read from
  the pack, not guessed;
* the write runs per item like its transition (same actor) and behind the same approval(s) — no
  new card;
* the old way is gone: no ``start_write`` / Start Date key in ``s02e_transform``, no
  ``start_on_conclusion`` input in W1-02 nor in any seed workflow;
* on the fake engine (golden case ``start_date_written_after_confirm_3343``) the run that starts
  at 23:50 on D and moves the ticket at 08:00 on D+1 writes Start Date = D+1 on the same ticket,
  after the transition (R-1).

Each test is red when its rule is reverted. Offline, no DB.
"""
from __future__ import annotations

import copy
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts")]

from _pack_lint_context import build_context  # noqa: E402
from _pack_lint_follow_up import check_follow_ups  # noqa: E402

PACKS = ROOT / "services" / "runtime" / "workforce_seed" / "packs"
W1 = PACKS / "ams-w1-ticket-coordination.json"
MOVE, WRITE = "mcp_jira_write_jira_transition", "mcp_jira_write_jira_update_issue"
EDIT_META = "${s02b_jira_get_edit_fields.items}"
#: transition → (clock, stamp, write, the target status it moves to)
CLUSTERS = {
    "s06qe_jira_transition": ("s06qf_now", "s06qg_start_stamp", "s06qh_start_date",
                              "${s06qd_confirm_target.rows_derived.0.target}"),
    "s07c_jira_transition": ("s07d_now", "s07e_start_stamp", "s07f_start_date",
                             "${s07b_transition.matched.0.to}"),
    "s07hc_jira_transition": ("s07hd_now", "s07he_start_stamp", "s07hf_start_date",
                              "${s07hb_transition.matched.0.to}"),
    "s07t3_jira_transition": ("s07t4_now", "s07t5_start_stamp", "s07t6_start_date",
                              "${s07t2_transition.matched.0.to}"),
    "s07kc_jira_transition": ("s07kd_now", "s07ke_start_stamp", "s07kf_start_date",
                              "${s07kb_transition.matched.0.to}"),
    "s07kmc_jira_transition": ("s07kmd_now", "s07kme_start_stamp", "s07kmf_start_date",
                               "${s07kmb_transition.matched.0.to}"),
}
#: what a person must not read on the card (the same idea as lint user_text)
CODE_TEXT = re.compile(r"\bw\d+-\d{2}\b|\bs\d{2}[a-z]*\d*_[a-z0-9_]+|customfield_|#\d{3,}", re.I)


def _pack() -> dict:
    return json.loads(W1.read_text("utf-8"))


def _w102(pack: dict | None = None) -> dict:
    return next(w for w in (pack or _pack())["workflows"] if w["id"] == "wf_ams_w1_02")


def _steps(wf: dict) -> dict[str, dict]:
    return {s["id"]: s for s in wf["definition"]["steps"]}


@pytest.fixture(scope="module")
def ctx():
    return build_context()


def _findings(wf: dict, ctx) -> list:
    return check_follow_ups(wf, ctx, "$")


# ── R-4: every transition of W1-02 carries the cluster, lint is the gate ──────


def test_w1_02_is_2_4_0_and_every_transition_is_pinned_to_the_declaring_version():
    wf = _w102()
    assert wf["version"] == "2.7.0" and _pack()["pack_version"] == "0.1.4"
    moves = {s["id"]: s["skill_ref"]["version"] for s in wf["definition"]["steps"]
             if (s.get("skill_ref") or {}).get("skill_id") == MOVE}
    assert moves == dict.fromkeys(CLUSTERS, "1.1.0")


def test_lint_finds_no_follow_up_gap_in_w1_02(ctx):
    assert _findings(_w102(), ctx) == []


@pytest.mark.parametrize("move", sorted(CLUSTERS))
def test_taking_a_cluster_away_is_a_finding(ctx, move):
    wf = copy.deepcopy(_w102())
    gone = set(CLUSTERS[move][:3])
    wf["definition"]["steps"] = [s for s in wf["definition"]["steps"] if s["id"] not in gone]
    [finding] = _findings(wf, ctx)
    assert finding.message.startswith(f"{move!r} must be followed by clock_now")
    assert "[start_date_on_transition]" in finding.message


@pytest.mark.parametrize("part", [0, 1, 2])
def test_taking_one_part_away_is_a_finding(ctx, part):
    wf = copy.deepcopy(_w102())
    sid = CLUSTERS["s07c_jira_transition"][part]
    wf["definition"]["steps"] = [s for s in wf["definition"]["steps"] if s["id"] != sid]
    [finding] = _findings(wf, ctx)
    assert "'s07c_jira_transition' must be followed by" in finding.message
    assert "missing or not wired" in finding.message


def test_a_write_that_ignores_the_stamp_is_a_finding(ctx):
    """R-6 / AD-2: the write runs only when the stamp says so — never ``fields: {}`` to Jira."""
    wf = copy.deepcopy(_w102())
    steps = _steps(wf)
    steps["s07kf_start_date"]["guard"] = steps["s07kc_jira_transition"]["guard"]
    [finding] = _findings(wf, ctx)
    assert "not guarded by the declaring step's guard" in finding.message


def test_a_write_under_another_actor_is_a_finding(ctx):
    """R-7: same items, same actor as the transition."""
    wf = copy.deepcopy(_w102())
    _steps(wf)["s07hf_start_date"]["for_each"]["over"] = "${s04c_actor.rows_derived}"
    [finding] = _findings(wf, ctx)
    assert "for_each differs" in finding.message


# ── D-2: the cluster reads data the flow already has ─────────────────────────


@pytest.mark.parametrize("move", sorted(CLUSTERS))
def test_each_cluster_reads_the_picked_target_and_the_edit_meta(move):
    steps = _steps(_w102())
    now, stamp, write, target = CLUSTERS[move]
    mv = steps[move]
    assert steps[now]["skill_ref"] == {"skill_id": "clock_now", "version": "1.0.0"}
    assert steps[now]["inputs"] == {"rows": [{"target_status": target, "edit_fields": EDIT_META}]}
    assert steps[now]["depends_on"] == [move] and steps[now]["guard"] == mv["guard"]
    assert steps[stamp]["skill_ref"] == {"skill_id": "start_date_stamp", "version": "1.0.0"}
    assert steps[stamp]["inputs"] == {"rows": f"${{{now}.rows_derived}}"}
    assert steps[stamp]["depends_on"] == [now] and steps[stamp]["guard"] == mv["guard"]
    assert steps[write]["skill_ref"]["skill_id"] == WRITE
    assert steps[write]["params"] == {"issue_key": mv["params"]["issue_key"],
                                      "fields": f"${{{stamp}.rows_derived.0.fields}}"}
    assert steps[write]["guard"] == f"({mv['guard']}) and ({stamp}.rows_derived.0.write)"
    # the names the cluster reads exist: the pick step and its output / the edit-meta read
    pick = target.removeprefix("${").split(".", 1)[0]
    assert pick in steps and "s02b_jira_get_edit_fields" in steps
    assert target.split(".")[1] in ("matched", "rows_derived")


@pytest.mark.parametrize("move", sorted(CLUSTERS))
def test_the_write_shares_the_transitions_actor_and_approvals(move):
    """R-7: per item like the transition (same Monitor's PAT), behind the same card(s)."""
    from services.runtime.tools.mcp_gate import _gating_approvals

    wf = _w102()
    steps = _steps(wf)
    write = CLUSTERS[move][2]
    assert steps[write]["for_each"] == steps[move]["for_each"]
    listed = wf["definition"]["steps"]
    gates = {s["id"] for s in _gating_approvals(listed, move)}
    assert gates and {s["id"] for s in _gating_approvals(listed, write)} == gates


def test_no_approval_was_added_and_the_card_text_names_no_code():
    steps = _steps(_w102())
    cluster = {sid for parts in CLUSTERS.values() for sid in parts[:3]}
    assert not [sid for sid in cluster if steps[sid].get("type") == "approval"]
    for _now, _stamp, write, _target in CLUSTERS.values():
        texts = [steps[write]["approval_text"], steps[write]["approval_condition"]]
        assert all(t and not CODE_TEXT.search(t) for t in texts), (write, texts)


# ── R-5: the old way is gone ─────────────────────────────────────────────────


def test_s02e_no_longer_writes_start_date():
    s02e = _steps(_w102())["s02e_transform"]
    names = [d["as"] for d in s02e["params"]["derivations"]]
    fields = next(d["expr"] for d in s02e["params"]["derivations"] if d["as"] == "fields")
    assert "start_write" not in names and "customfield_10403" not in fields
    row = s02e["inputs"]["rows"][0]
    assert not {"start_on_conclusion", "run_started", "will_confirm"} & set(row)
    assert "run_started" not in s02e["params"]["column_formats"]


def test_w1_02_has_no_start_on_conclusion_input():
    assert "start_on_conclusion" not in {i["name"] for i in _w102()["definition"]["inputs"]}


def test_no_seed_workflow_passes_start_on_conclusion_nor_names_the_start_date_field():
    """Grep of the seed workflows (their definitions; a pack's ``_comment`` is history): no
    ``start_on_conclusion`` anywhere, and the Start Date field only as library data."""
    seen = []
    for path in sorted(PACKS.glob("ams-*.json")):
        for wf in json.loads(path.read_text("utf-8")).get("workflows") or []:
            text = json.dumps(wf, ensure_ascii=False)
            seen += [(path.name, wf["id"], token) for token in ("start_on_conclusion",
                                                                "customfield_10403")
                     if token in text]
    assert seen == []


# ── R-1: on the fake engine, the day the step runs, after the transition ─────


CASE = "start_date_written_after_confirm_3343"
NO_MOVE_CASE = "start_date_not_written_without_a_transition_3343"
WRITES = ("jira_add_attachment", "jira_add_comment", "jira_update_issue", "jira_transition")


def _writes(tmp_path, monkeypatch, case_id: str = CASE, **engine_kw) -> list[tuple[str, dict]]:
    from services.tests import _golden_fake_engine as fe
    from services.tests import test_s1_w1_pack as base

    lines = (base.GOLDEN / "wf_ams_w1_02.jsonl").read_text("utf-8").splitlines()
    case = next(c for c in map(json.loads, lines[1:]) if c["id"] == case_id)
    golden = tmp_path / f"{case_id}.jsonl"
    golden.write_text("\n".join([lines[0], json.dumps(case, ensure_ascii=False)]) + "\n", "utf-8")
    seen: list[tuple[str, dict]] = []
    real = fe.GoldenMocks.run

    def run(self, server, tool, arguments, **kw):
        if tool in WRITES:
            seen.append((tool, arguments))
        return real(self, server, tool, arguments, **kw)

    monkeypatch.setattr(fe.GoldenMocks, "run", run)
    definitions = fe.compile_workflows(base._pack(), base.TENANT)
    rc, scores = base._score(definitions, golden, tmp_path / "out", **engine_kw)
    assert rc == 0, [c for c in scores["cases"] if not c["strict"]]
    return seen


def test_start_date_is_the_day_the_transition_runs_not_the_day_the_run_started(
        tmp_path, monkeypatch):
    header = json.loads((ROOT / "services/tests/fixtures/workflow_golden/wf_ams_w1_02.jsonl")
                        .read_text("utf-8").splitlines()[0])["golden_config"]
    assert header["system_now"] == "2026-10-21T08:00:00+07:00"  # D+1, 08:00 (approval time)
    writes = _writes(tmp_path, monkeypatch,
                     clock={"at": "2026-10-20T23:50:00+07:00", "tz": "Asia/Ho_Chi_Minh"})
    assert [t for t, _ in writes] == ["jira_add_comment", "jira_update_issue", "jira_transition",
                                      "jira_update_issue"]
    (_, first), (_, move), (_, stamp) = writes[1], writes[2], writes[3]
    assert "customfield_10403" not in first["fields"]          # s02e no longer writes it
    assert stamp == {"issue_key": move["issue_key"], "fields": {"customfield_10403": "2026-10-21"}}


def test_a_run_that_does_not_move_the_ticket_writes_no_start_date(tmp_path, monkeypatch):
    """B 2026-12-18: no transition ⇒ no Start Date, even when the project has the field in its edit meta
    (before, ``s02e_transform`` wrote it whenever the run could confirm)."""
    writes = _writes(tmp_path, monkeypatch, NO_MOVE_CASE)
    assert [t for t, _ in writes] == ["jira_update_issue"]
    assert "customfield_10403" not in writes[0][1]["fields"]


def test_the_golden_clock_must_name_its_offset():
    from services.tests._golden_fake_clock import fixed_now

    assert fixed_now(None) == {}
    with pytest.raises(ValueError, match="UTC offset"):
        fixed_now("2026-10-21T08:00:00")
