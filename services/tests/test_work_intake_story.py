"""Spec work-intake T-8 — story shape, link rule, hours, checklist, lifecycle table.

The 10 prototype examples (the served seed ``work_intake/seed_examples.json``, generated
from the locked prototype ``docs/prototypes/work-intake.html``, its sha256 recorded in
the seed) and the test-only sidecar ``fixtures/work_intake/prototype_expected.json`` (what
the PROTOTYPE itself computes: NEED_ALL/has, hours) — the server must agree with it,
example by example.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from services.runtime import work_intake as wi
from services.runtime.work_intake import examples as wi_examples
from services.runtime.work_intake import story as st

ROOT = Path(__file__).resolve().parents[2]
SEED = wi_examples.load()  # the ONE served seed (AD-17); the expected values: test sidecar
EXPECTED = {e["index"]: e for e in json.loads(
    (Path(__file__).parent / "fixtures" / "work_intake" / "prototype_expected.json")
    .read_text(encoding="utf-8"))["expected"]}
EXAMPLES = [{**e, "expected": EXPECTED[e["index"]]} for e in SEED["examples"]]


def test_the_seed_comes_from_the_locked_prototype():
    data = (ROOT / SEED["source"]).read_bytes()
    assert hashlib.sha256(data).hexdigest() == SEED["sha256"]
    assert SEED["version"] == f"prototype-{SEED['sha256'][:12]}"
    assert (ROOT / SEED["generator"]).is_file()  # D13: regenerable from the repo
    assert len(EXAMPLES) == 10
    assert sorted(EXPECTED) == [e["index"] for e in SEED["examples"]]  # sidecar ↔ seed 1:1
    # the prototype has examples for its three modes; vaccine / lab (tenant long_chau) have none
    assert {e["mode"] for e in EXAMPLES} == {"office", "fptshop", "longchau"}
    assert {e["mode"] for e in EXAMPLES} <= set(wi.WORKPLACE_MODES)


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda e: f"ex{e['index']}")
def test_every_prototype_example_is_a_valid_story(example):
    assert st.validate_story(example["story"]) == example["story"]


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda e: f"ex{e['index']}")
def test_checklist_and_hours_match_the_prototype(example):
    items = st.checklist(example["title"], example["story"], example["mode"], example["files"])
    assert items == example["expected"]["checklist"]
    assert st.format_hours(st.hours_per_month(example["story"])) == \
        example["expected"]["hours_text"]


# ── validate_story ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("story, where", [
    ({"surprise": 1}, "story"),
    ({"steps": [{"key": "s1", "colour": "red"}]}, "steps/0"),
    ({"steps": [{"key": "s1", "where": "moon"}]}, "steps/0/where"),
    ({"steps": [{"key": "s1", "actions": ["x" * 301]}]}, "steps/0/actions/0"),
    ({"steps": [{"key": "s1", "actions": ["a"] * 21}]}, "steps/0/actions"),
    ({"steps": [{"key": f"s{i}"} for i in range(21)]}, "steps"),
    ({"volume": {"n": -1}}, "volume/n"),
    ({"volume": {"per": "year"}}, "volume/per"),
    ({"run_mode": {"kind": "sometimes"}}, "run_mode/kind"),
    ({"pii_attested": "yes"}, "pii_attested"),
    ({"steps": [{"where": "email"}]}, "steps/0"),
])
def test_a_story_outside_the_schema_is_a_422_naming_the_path(story, where):
    with pytest.raises(wi.WorkIntakeValidationError) as err:
        st.validate_story(story)
    assert where in str(err.value)


def test_semantic_rules_beyond_the_schema():
    with pytest.raises(wi.WorkIntakeValidationError, match="trùng"):
        st.validate_story({"steps": [{"key": "s1"}, {"key": "s1"}]})
    for bad in ("2027-02-30", "15/01/2027", "2027-1-5"):
        with pytest.raises(wi.WorkIntakeValidationError, match="go_live"):
            st.validate_story({"go_live": {"date": bad}})
    with pytest.raises(wi.WorkIntakeValidationError, match="access_link"):
        st.validate_story({"steps": [{"key": "s1", "access_link": "javascript:alert(1)"}]})
    assert st.validate_story({}) == {}
    with pytest.raises(wi.WorkIntakeValidationError):
        st.validate_story(["not", "an", "object"])


def test_validate_story_returns_a_copy():
    story = {"steps": [{"key": "s1", "actions": ["a"]}]}
    out = st.validate_story(story)
    out["steps"][0]["actions"].append("b")
    assert story["steps"][0]["actions"] == ["a"]


# links (R-10, D20, D21, D24, D27, D28): test_work_intake_links.py


# ── hours (P:368) ────────────────────────────────────────────────────────────

@pytest.mark.parametrize("n, per, minutes, hours, text", [
    (1, "week", 180, 12.0, "12"), (3, "week", 20, 4.0, "4"), (1, "day", 20, 8.6667, "8,7"),
    (2, "week", 20, 2.6667, "2,7"), (10, "day", 20, 86.6667, "87"), (1, "month", 3, 0.05, "0,1"),
    (1, "month", 9, 0.15, "0,1"), (2, "month", 60, 2.0, "2")])
def test_hours_per_month_and_its_text(n, per, minutes, hours, text):
    story = {"volume": {"n": n, "per": per, "minutes": minutes}}
    assert st.hours_per_month(story) == pytest.approx(hours, abs=1e-4)
    assert st.format_hours(st.hours_per_month(story)) == text


def test_hours_need_both_count_and_minutes():
    assert st.hours_per_month({"volume": {"n": 2, "per": "day"}}) is None
    assert st.hours_per_month({"volume": {"minutes": 30}}) is None
    assert st.hours_per_month({}) is None
    assert st.format_hours(None) == "0"


# ── checklist (NEED_ALL, P:290) ──────────────────────────────────────────────

def test_workplace_options_follow_the_tenant():
    """UAT 17/12: each option is a (mode, chain) PAIR; the frt hub has one office per chain."""
    assert wi.workplace_options_for("fptshop") == (("office", "fptshop"), ("fptshop", "fptshop"))
    assert wi.workplace_options_for("long_chau") == (
        ("office", "long_chau"), ("longchau", "long_chau"), ("vaccine", "long_chau"),
        ("lab", "long_chau"))
    assert wi.workplace_options_for("frt") == (("office", "fptshop"), ("office", "long_chau"))
    for other in ("new_chain", None):  # unlisted: every mode, chain = the tenant itself
        assert wi.workplace_options_for(other) == tuple((m, other or "")
                                                        for m in wi.WORKPLACE_MODES)
    assert set(st.MODE_UNIT) == set(wi.WORKPLACE_MODES)
    assert (st.MODE_UNIT["vaccine"], st.MODE_UNIT["lab"]) == ("trung tâm tiêm", "lab")


def test_workplace_label_names_the_chain():
    assert st.workplace_label("office", "FPTShop") == "Khối văn phòng"
    assert st.workplace_label("office", "FPTShop", hub=True) == "Khối văn phòng FPTShop"
    assert st.workplace_label("fptshop", "FPTShop") == "Shop FPTShop"
    assert st.workplace_label("longchau", "Long Châu") == "Nhà thuốc Long Châu"
    assert st.workplace_label("vaccine", "Long Châu") == "Tiêm chủng Long Châu"
    assert st.workplace_label("lab", "Long Châu") == "Lab Long Châu"
    assert st.workplace_label("lab", None) == "Lab"


def test_go_live_is_required_only_in_the_office_mode():
    for mode in wi.WORKPLACE_MODES:
        item = st.checklist("t", {}, mode, [])[-1]
        assert item["key"] == "go_live" and item["required"] is (mode == "office")


def test_each_checklist_item_reads_its_own_input():
    full = EXAMPLES[0]
    assert st.missing_checklist(st.checklist(full["title"], full["story"], "office",
                                             full["files"])) == []
    story = full["story"]
    cases = {
        "title": ("", story, full["files"]),
        "steps": (full["title"], {**story, "steps": [{"key": "s1", "where": "email",
                                                     "actions": ["  "]}]}, full["files"]),
        "input_files": (full["title"], story,
                        [{**f, "status": "removed"} if f["role"] == "input" else f
                         for f in full["files"]]),
        "volume_count": (full["title"], {**story, "volume": {**story["volume"], "n": 0}},
                         full["files"]),
        "volume_minutes": (full["title"], {**story, "volume": {**story["volume"],
                                                               "minutes": None}}, full["files"]),
        "run_mode": (full["title"], {**story, "run_mode": {}}, full["files"]),
        "recipient": (full["title"], {**story, "recipient": " "}, full["files"]),
        "pic": (full["title"], {**story, "pic_name": None}, full["files"]),
        "go_live": (full["title"], {**story, "go_live": {}}, full["files"]),
    }
    for key, (title, story_, files) in cases.items():
        assert st.missing_checklist(st.checklist(title, story_, "office", files)) == [key]


def test_run_text_follows_the_chip_rules():
    assert st.run_text({"run_mode": {"kind": "schedule", "detail": "8 giờ"}}) == \
        "Tự động theo lịch: 8 giờ"
    assert st.run_text({"run_mode": {"kind": "manual", "detail": "x"}}) == \
        "Tôi bấm chạy khi cần (thủ công)"
    assert st.run_text({"run_mode": {"kind": "other", "detail": "sau khi chốt sổ"}}) == \
        "sau khi chốt sổ"
    assert st.run_text({"run_mode": {"kind": "other"}}) == "Khác"
    assert st.run_text({}) == ""


# ── lifecycle (spec §Design "Vòng đời") ──────────────────────────────────────

def test_the_transition_table_covers_every_status_with_legal_targets():
    assert set(wi.TRANSITIONS) == set(wi.STATUSES)
    for targets in wi.TRANSITIONS.values():
        assert set(targets) <= set(wi.STATUSES)
    assert wi.TRANSITIONS["live"] == ()


@pytest.mark.parametrize("current, target", [
    ("draft", "asking"), ("asking", "submitted"), ("asking", "duplicate"),
    ("submitted", "approved"), ("need_info", "triaging"), ("approved", "in_build"),
    ("in_build", "live"), ("rejected", "triaging")])
def test_legal_moves_pass(current, target):
    wi.check_transition(current, target, submitted=True)


@pytest.mark.parametrize("current, target", [
    ("draft", "submitted"), ("draft", "duplicate"), ("submitted", "live"),
    ("live", "triaging"), ("asking", "approved"), ("need_info", "approved")])
def test_illegal_moves_are_409(current, target):
    with pytest.raises(wi.WorkIntakeConflict):
        wi.check_transition(current, target, submitted=True)


def test_a_never_submitted_ticket_cannot_be_reopened():
    with pytest.raises(wi.WorkIntakeConflict, match="chưa từng gửi"):
        wi.check_transition("withdrawn", "triaging", submitted=False)
    wi.check_transition("withdrawn", "triaging", submitted=True)
    with pytest.raises(wi.WorkIntakeValidationError):
        wi.check_transition("open", "triaging", submitted=True)


def test_the_vocabularies_are_the_db_checks():
    from services.runtime.migrations import _status_vocab as vocab

    assert wi.STATUSES == vocab.values("work_intake", "status")
    assert wi.APPROVE_LANES == ("teach", "factory", "kb")
    assert wi.ATTACHMENT_ROLES == ("input", "result", "other")
