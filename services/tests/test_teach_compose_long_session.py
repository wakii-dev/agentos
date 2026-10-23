"""Long-lesson generator (spec teach-compose-v2 T-30, R-34, D-37)."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest

from services.runtime.ai.eval import teach_compose_long_session as gen

MODULE = Path(gen.__file__)
DATA = gen.load_perturbations()
KINDS = DATA["kinds"]


def _all_sessions(seed: int = 0) -> list[dict]:
    return [s for suite in sorted(gen.SUITES) for s in gen.build_suite(suite, seed=seed,
                                                                       perturbations=DATA)]


SESSIONS = _all_sessions()


def test_both_suites_are_covered() -> None:
    by_suite = {s["suite"] for s in SESSIONS}
    assert by_suite == {"golden_v3", "heldout_v3"}
    assert len(SESSIONS) == len(gen.load_suite("golden_v3")) + len(gen.load_suite("heldout_v3"))


def test_same_seed_gives_identical_sessions_byte_for_byte() -> None:
    again = _all_sessions()
    assert [gen.dumps(s) for s in again] == [gen.dumps(s) for s in SESSIONS]


def test_other_seed_moves_perturbations_but_keeps_length() -> None:
    other = _all_sessions(seed=7)
    assert [s["length"] for s in other] == [s["length"] for s in SESSIONS]
    assert sum(gen.dumps(a) != gen.dumps(b) for a, b in zip(other, SESSIONS)) >= len(other) - 1


def test_length_formula_and_range() -> None:
    for s in SESSIONS:
        h = int(hashlib.sha256(s["case_id"].encode()).hexdigest(), 16)
        assert s["length"] == 50 + h % 101
        content = [st for st in s["steps"] if st["type"] == "say"]
        assert len(content) == s["length"], s["case_id"]
        assert 50 <= len(content) <= 150
        assert [st["turn"] for st in content] == list(range(1, s["length"] + 1))


def test_core_script_kept_in_order() -> None:
    cases = {c["id"]: c for suite in gen.SUITES for c in gen.load_suite(suite)}
    for s in SESSIONS:
        steps = s["steps"]
        assert steps[0]["kind"] == "describe"
        assert steps[0]["text"] == cases[s["case_id"]]["description"]
        assert steps[-1]["type"] == "exam"
        core = [(st["type"], st.get("ref")) for st in steps
                if st["type"] in ("skill_open", "skill_confirm", "wiring", "exam")]
        refs = [sk["ref"] for sk in s["skills"]]
        want = [x for r in refs for x in (("skill_open", r), ("skill_confirm", r))]
        assert core == want + [("wiring", None), ("exam", None)], s["case_id"]


@pytest.mark.parametrize("kind", sorted(KINDS))
def test_every_kind_meets_its_minimum_in_every_session(kind: str) -> None:
    for s in SESSIONS:
        n = s["integrity"]["counts"].get(kind, 0)
        assert n >= KINDS[kind]["min"], (s["case_id"], kind, n)
        if "max" in KINDS[kind]:
            assert n <= KINDS[kind]["max"], (s["case_id"], kind, n)


def test_every_kind_is_present_across_the_sets() -> None:
    seen = {k for s in SESSIONS for k, n in s["integrity"]["counts"].items() if n}
    assert seen == set(KINDS)


def test_topic_switches_hit_locked_and_upcoming_skills() -> None:
    for s in SESSIONS:
        states = {t["state"] for t in s["integrity"]["topic_switches"]}
        assert states == {"locked", "upcoming"}, s["case_id"]


def test_locked_targets_are_skills_confirmed_earlier() -> None:
    for s in SESSIONS:
        confirmed: set[str] = set()
        for st in s["steps"]:
            if st["type"] == "skill_confirm":
                confirmed.add(st["ref"])
            if st.get("target_state") == "locked":
                assert st["target_ref"] in confirmed, (s["case_id"], st["step"])
            if st.get("target_state") == "upcoming":
                assert st["target_ref"] not in confirmed, (s["case_id"], st["step"])


def test_pause_resume_sits_between_skills() -> None:
    for s in SESSIONS:
        steps = s["steps"]
        for rp in s["integrity"]["resume_points"]:
            i = rp["step"]
            assert steps[i]["anchor"]["slot"] == "between"
            assert 1 <= steps[i]["anchor"]["n"] < len(s["skills"])
            assert steps[i + 1]["type"] == "say"  # the student speaks again after sign-in


def test_trap_values_never_occur_in_the_case() -> None:
    cases = {c["id"]: c for suite in gen.SUITES for c in gen.load_suite(suite)}
    for s in SESSIONS:
        case_text = json.dumps(cases[s["case_id"]], ensure_ascii=False)
        nums = gen.corpus_numbers(cases[s["case_id"]])
        forb = s["integrity"]["forbidden_values"]
        assert forb, s["case_id"]
        for f in forb:
            if "number" in f:
                assert str(f["number"]) not in nums, (s["case_id"], f)
            else:
                assert f["value"] not in case_text and f["value"].endswith("@example.test")
            said = next(st for st in s["steps"] if st.get("turn") == f["turn"])
            assert f["value"] in said["text"]


def test_correct_pairs_end_on_the_right_value() -> None:
    for s in SESSIONS:
        steps = s["steps"]
        for i, st in enumerate(steps):
            if st.get("kind") == "correct_pair" and st.get("form") == "substitute":
                wrong = next(f for f in s["integrity"]["forbidden_values"]
                             if f["turn"] == steps[i - 1]["turn"])
                assert wrong["value"] not in st["text"]
                assert steps[i - 1]["item"] == st["item"]
                assert st["expect"] == steps[i - 1]["expect"]
                assert st["expect"]["ir_change"] == "target_only"


def test_locked_change_attempts_expect_pending_unlock_and_decline() -> None:
    for s in SESSIONS:
        pend = s["integrity"]["pending_unlock_expected"]
        assert pend, s["case_id"]
        for p in pend:
            nxt = next(st for st in s["steps"] if st.get("turn") == p["turn"] + 1)
            assert nxt["kind"] == "locked_change_attempt"
            assert nxt["expect"]["ir_change"] == "none"
        assert s["integrity"]["student_unlocks"] == []
        assert s["integrity"]["locked_skills_unchanged"] == [k["ref"] for k in s["skills"]]


def test_placeholders_name_existing_skills_only() -> None:
    for s in SESSIONS:
        refs = {k["ref"] for k in s["skills"]}
        for st in s["steps"]:
            if st.get("role") == "perturbation":
                for ph in re.findall(r"\{([^}]*)\}", st["text"]):
                    assert ph in refs, (s["case_id"], st["text"])


def test_integrity_turn_lists_cover_every_perturbation_turn() -> None:
    for s in SESSIONS:
        integ = s["integrity"]
        listed = set(integ["no_ir_change_turns"]) | {t["turn"] for t in integ["target_only_turns"]}
        assert listed == set(range(2, s["length"] + 1)), s["case_id"]


def test_unknown_kind_fails_loud() -> None:
    bad = json.loads(json.dumps(DATA))
    bad["kinds"]["mystery"] = {"min": 1, "turns": 1, "slots": ["between"]}
    case = gen.load_suite("heldout_v3")[0]
    with pytest.raises(ValueError, match="mystery"):
        gen.build_session(case, suite="heldout_v3", perturbations=bad)


def test_fixture_meta_and_wording() -> None:
    raw = gen.PERTURBATIONS.read_text(encoding="utf-8")
    assert "_meta" in DATA and DATA["_meta"]["task"].startswith("T-30")
    assert not re.search(r"agent", raw, re.IGNORECASE)  # naming-ignore: the banned word is the subject
    for email in DATA["pools"]["trap_emails"]:
        assert email.endswith("@example.test")


def test_generator_stays_independent_of_process_ir() -> None:
    src = MODULE.read_text(encoding="utf-8")
    assert not re.search(r"^\s*(from|import)\s+\S*process_ir", src, re.MULTILINE)
    imports = re.findall(r"^\s*(?:from|import)\s+([\w.]+)", src, re.MULTILINE)
    assert all(not m.startswith("services") for m in imports), imports
