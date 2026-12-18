"""#2724 (spec ams-sr-01-1) — the golden of wf_ams_sr_01_1 2.4.0: every verdict, no write, no approval, one RSA read, and the
name read from RSA only in the evidence image of a match (AMS 4.3), never in a text or a hand-off payload. Split out of
test_ams_2724_sr011_pack.py (file budget); the shared constants live there."""
from __future__ import annotations

import json

import pytest

from services.tests._golden_fake_engine import compile_workflows, load_pack_file, run_and_score, run_golden
from services.tests.test_ams_2724_sr011_pack import ASSIGNEE, GOLDEN, HANDED_OFF, LCV, LP, PACK_FILE, RSA_NAMES, SERVER, STEM, STOPS, TOOL, TQ_MEMBER, VERDICTS, WF, _fold


def _golden(name: str) -> list[dict]:
    return [json.loads(ln) for ln in (GOLDEN / name).read_text("utf-8").splitlines() if ln.strip()]


V = "outputs.s02a_detect.decisions.0.check_id"
SEARCH = f"calls.{SERVER}.{TOOL}"


def test_the_golden_covers_every_verdict_and_never_writes_or_asks_an_approval():
    config, cases = _golden("wf_ams_sr_01_1.jsonl")[0]["golden_config"], _golden("wf_ams_sr_01_1.jsonl")[1:]
    assert config["workflow_id"] == WF and config["pack_id"] == STEM and config["synthetic"] is True and len(cases) >= 11
    assert {c["expect"]["decisions"][V] for c in cases} == set(VERDICTS)
    ids = {c["id"] for c in cases}
    assert {"matched_by_lp", "matched_by_lcv", "matched_by_lp_summary_tcqg", "matched_by_tcqg", "member_matched", "mismatch_name", "not_found", "ambiguous",
            "read_failed", "need_info_no_code", "need_info_no_name", "typed_inputs_win",
            "matched_without_name_both_codes", "mismatch_without_name_tcqg_differs", "title_desc_mismatch"} <= ids  # 2.5.0: AMS VADS-35362 / 35364
    for c in cases:
        d, verdict = c["expect"]["decisions"], c["expect"]["decisions"][V]
        assert d["calls.rsa-vaccine.update_customer"] == 0 and d["calls.jira-confluence.jira_add_comment"] == 0, c["id"]
        assert d["writes"] == 0 and d["human_approvals"] == 0 and c["approvals"] == [], c["id"]
        assert d[SEARCH] == (0 if verdict in ("need_info", "title_desc_mismatch", "out_of_scope", "no_monitor") else 1), c["id"]  # ONE RSA read; none without a code and a name, none when Title and Description disagree
        target = d.get("outputs.s02e_handoff.target_workflow")
        assert target == "wf_ams_w1_02" or target == {"$present": False}, c["id"]
        assert (target == "wf_ams_w1_02") == (verdict in HANDED_OFF), c["id"]  # ONE hand-off per conclusion, none per stop
        assert d["run.status"] == ("degraded" if verdict in STOPS else "succeeded"), c["id"]
        image = d.get("outputs.s01b_compare.rows_derived.0.evidence_job")
        assert bool(image) == (verdict == "matched"), c["id"]  # the image (AMS 4.3) only for a match
        if verdict == "matched":
            assert (d["outputs.s02e_handoff.inputs.assignee"], d["outputs.s02e_handoff.inputs.assignee_team"]) == (ASSIGNEE, ""), c["id"]
            assert set(image[0]["rows"][0]) == {"lcv", "name", "tcqg", "result"} and image[0]["rows"][0]["name"] in RSA_NAMES, c["id"]
        elif verdict in ("mismatch", "not_found"):
            assert d["outputs.s02c_evidence.items.0.report.ref"] == {"$present": False} and d["outputs.s02e_handoff.inputs.evidence_files"] == [], c["id"]
        pinned = {k: v for k, v in d.items() if not k.endswith(".evidence_job")}  # the evidence rows are the ONLY place of a name
        assert not [n for n in RSA_NAMES if n in json.dumps(pinned, ensure_ascii=False)], c["id"]  # no name in any pinned text
    by_id = {c["id"]: c["expect"]["decisions"] for c in cases}
    assert by_id["matched_by_lp_summary_tcqg"]["outputs.s00b_ticket_facts.rows_derived.0.code"] == LP  # the LP wins over the summary's TCQG
    assert by_id["member_matched"]["outputs.s00b_ticket_facts.rows_derived.0.code"] == TQ_MEMBER
    assert by_id["typed_inputs_win"]["outputs.s00b_ticket_facts.rows_derived.0.code"] == LP
    assert by_id["matched_by_lcv"]["outputs.s00b_ticket_facts.rows_derived.0.code"] == LCV  # an LCV… code is searched like an LP… code
    typed = next(c for c in cases if c["id"] == "typed_inputs_win")
    assert typed["trigger"]["inputs"]["customer_code"] and typed["trigger"]["inputs"]["full_name"]


def test_the_golden_passes_offline_and_the_broken_one_exits_non_zero(tmp_path):
    code, scores = run_and_score(GOLDEN / "wf_ams_sr_01_1.jsonl", tmp_path / "ok", PACK_FILE, tenant="long_chau")
    assert code == 0, json.dumps(scores["cases"], ensure_ascii=False)[:2000]
    m = scores["metrics"]
    assert m["decision_strict"] == 1.0 and m["evidence_rate"] == 1.0 and m["unapproved_writes"] == 0 and m["pii_hits"] == 0
    code, scores = run_and_score(GOLDEN / "wf_ams_sr_01_1_broken.jsonl", tmp_path / "bad", PACK_FILE, tenant="long_chau")
    assert code == 1 and scores["metrics"]["decision_strict"] == 0.0


def test_the_broken_golden_expects_what_the_2_1_0_workflow_did():
    cases = _golden("wf_ams_sr_01_1_broken.jsonl")[1:]
    assert len(cases) >= 2
    first = cases[0]["expect"]["decisions"]
    assert first["calls.rsa-vaccine.update_customer"] == 1 and first["human_approvals"] == 1 and first["writes"] == 2
    assert first["outputs.s02e_handoff.target_workflow"] == "wf_ams_w1_04"
    second = cases[1]["expect"]["decisions"]
    assert second[V] == "matched" and second["outputs.s01b_compare.rows_derived.0.verdict"] == "matched"  # a different name is not «matched»


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    """``{issue_key: variables of the run}`` of the whole golden on the fake engine (the long_chau instance)."""
    out = tmp_path_factory.mktemp("sr011")
    workflows = compile_workflows(load_pack_file(PACK_FILE), "long_chau")
    code, _scores, engine = run_golden(GOLDEN / "wf_ams_sr_01_1.jsonl", out, workflows, tenant="long_chau")
    assert code == 0
    return {st["vars"]["issue_key"]: st["vars"] for st in engine._state.values()}


def _rd(variables: dict, step: str) -> dict:
    return ((variables.get(step) or {}).get("rows_derived") or {}).get("records", [{}])[0]


def test_the_name_from_rsa_is_only_in_the_evidence_image_of_a_match_and_in_no_text_or_hand_off_payload(runs):
    assert len(runs) >= 12
    seen_image = 0
    for key, variables in runs.items():
        search = json.dumps(variables.get("s01a_search_person") or {}, ensure_ascii=False)
        rsa_names = [n for n in RSA_NAMES if n in search]  # the names this run's RSA answer carried (the step record holds its own answer)
        outside = {"s02d": _rd(variables, "s02d_ticket_text"), "handoff": (variables.get("s02e_handoff") or {}).get("inputs") or {}}
        dump = json.dumps(outside, ensure_ascii=False)
        assert not [n for n in RSA_NAMES if n in dump], (key, outside)
        assert not [n for n in RSA_NAMES if _fold(n) in _fold(dump)], (key, outside)
        # the compare step may hold the answer as its input column, and the person that matched in the evidence rows (AMS 4.3) only
        compare = _rd(variables, "s01b_compare")
        derived = {k: v for k, v in compare.items() if k not in ("rsa_items", "ticket_name", "evidence_rows", "evidence_job")}
        assert not [n for n in rsa_names if n in json.dumps(derived, ensure_ascii=False)], key
        job = compare.get("evidence_job")
        image = (variables.get("s02c_evidence") or {}).get("items")
        if compare.get("verdict") == "matched":
            seen_image += 1
            names = [n for n in rsa_names if n in json.dumps(job, ensure_ascii=False)]
            assert len(job) == 1 and len(job[0]["rows"]) == 1 and len(names) == 1, (key, job)  # ONE person: the one that matched
            assert job[0]["rows"][0]["name"] == names[0] and image, key
        else:
            assert job == [] and not image, (key, job, image)  # no image, so no name anywhere, for every other verdict
    assert seen_image >= 7
    assert any("Nguyễn Văn Thử" in json.dumps(v.get("s01a_search_person") or {}, ensure_ascii=False) for v in runs.values())  # the answers DID carry names


def test_exactly_one_hand_off_per_conclusion_and_none_per_stop(runs):
    def _first(frame):
        rows = frame.get("records") if isinstance(frame, dict) else frame
        return (rows or [{}])[0]

    verdicts = {k: _first((v.get("s02a_detect") or {}).get("decisions")).get("check_id") for k, v in runs.items()}
    assert set(verdicts.values()) == set(VERDICTS)
    for key, variables in runs.items():
        handoff = variables.get("s02e_handoff") or {}
        assert bool(handoff.get("target_workflow")) == (verdicts[key] in HANDED_OFF), (key, verdicts[key])
        if handoff.get("target_workflow"):
            assert handoff["target_workflow"] == "wf_ams_w1_02"
