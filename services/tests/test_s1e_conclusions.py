"""digital-worker-factory S1e — TD-1977: array-valued pack-table cells + the generated
"conclusion → masterdata PL code + labels" table; every W3 hand-back carries both.

Before: table cells were scalar only, so W1-02 never received the ``labels`` list a
conclusion implies, and INC-13.1/16.x handed back a rule id as the PL.
"""
from __future__ import annotations

import copy
import sys
from pathlib import Path

import pytest

from services.runtime.activities import handoff as handoff_mod
from services.runtime.workforce_seed import load_pack
from services.runtime.workforce_seed.pack_tables import table_problems
from services.tests._golden_fake_engine import compile_workflows, run_golden

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts")]

import _pack_from_template_conclusions as conc  # noqa: E402

GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
W3, TENANT = "ams-w3-finance-reconciliation", "long_chau"
TABLE = {"name": "t", "version": "1.0.0",
         "columns": [{"name": "k", "type": "string"}, {"name": "labels", "type": "array"}],
         "rows": [{"k": "a", "labels": ["Data_Bravo", "Data_Platform"]}, {"k": "b", "labels": []}]}


# ── array cells ───────────────────────────────────────────────────────────────


def test_an_array_column_holds_a_list_of_texts():
    assert table_problems({"tables": [TABLE]}) == []


@pytest.mark.parametrize("cell", ["Data_Bravo", [1, 2], [["x"]], [{"a": 1}], ["x"] * 21])
def test_an_array_cell_that_is_not_a_short_list_of_texts_is_refused(cell):
    bad = copy.deepcopy(TABLE)
    bad["rows"][0]["labels"] = cell
    assert any("labels" in p for p in table_problems({"tables": [bad]}))


def test_a_person_inside_an_array_cell_is_refused():
    bad = copy.deepcopy(TABLE)
    bad["rows"][0]["labels"] = ["Payment", "an.nguyen@example.com"]
    assert any("person" in p for p in table_problems({"tables": [bad]}))


# ── conclusions from the template cell ───────────────────────────────────────


def test_conclusions_of_the_pilot_cells():
    codes = {"TADS": ["PL1.1", "Data"], "VADS": ["Vaccine", "Goric"]}
    one = conc.rows("INC-01.1", "TADS, VADS",
                    "Bước 5: PL=Data, Label=Data_Bravo, DataPlatform; Bước 5: PL=PL1", codes, {})
    assert [(r["conclusion"], r["pl"], r["in_masterdata"], r["labels"]) for r in one] == [
        ("pl_data", "Data", True, ["Data_Bravo", "DataPlatform"]), ("pl_pl1", "PL1", False, [])]
    sixteen = conc.rows("INC-16.1", "VADS",
                        "Bước 5: 'PL1 : Payment'; Bước 5: PL=Data; Bước 5: '1 Payment'", codes, {})
    assert [(r["conclusion"], r["pl"], r["in_masterdata"]) for r in sixteen] == [
        ("pl_pl1_payment", "PL1 : Payment", False), ("pl_data", "Data", False),
        ("pl_1_payment", "1 Payment", False)]
    thirteen = conc.rows("INC-13.1", "TADS",
                         "Báo group monitor BCQ + tag DEV trực Payment; Bước 5: Label Payment",
                         codes, {})
    assert thirteen == [{"use_case": "INC-13.1", "project": "TADS", "conclusion": "label_payment",
                         "pl": None, "in_masterdata": False, "labels": ["Payment"]}]
    # only a REVIEWED alias maps a text to a code — never a guess
    aliased = conc.rows("INC-16.1", "TADS", "Bước 5: 'PL1 : Payment'", codes,
                        {"aliases": {"PL1 : Payment": "PL1.1"}})
    assert (aliased[0]["pl"], aliased[0]["in_masterdata"]) == ("PL1.1", True)


def test_the_w3_pack_ships_the_generated_table_and_a_lookup_before_each_hand_back():
    pack = load_pack(W3)
    table = next(t for t in pack["tables"] if t["name"] == "ams_w3_conclusions")
    assert {c["name"]: c["type"] for c in table["columns"]}["labels"] == "array"
    # #2302 (spec ams-inc-12-1-aegis): ams_w3_conclusions 1.1.0 extends the generated rows with
    # the authored INC-12.1 / INC-12.3 conclusions (ICT5, PIS not found, no match)
    assert {r["use_case"] for r in table["rows"]} == {"INC-01.1", "INC-05.1", "INC-13.1",
                                                       "INC-16.1", "INC-16.2", "INC-12.1",
                                                       "INC-12.2", "INC-12.3", "INC-12.4"}
    concluded = {r["use_case"] for r in table["rows"]} - {"INC-12.1", "INC-12.3", "INC-12.4", "INC-12.2"}
    for wf in pack["workflows"]:
        steps = wf["definition"]["steps"]
        if wf["id"] == "wf_ams_inc_12_1":  # 2.0.0: lookup by the authored rows, then W1-02
            by = {s["id"]: s for s in steps}
            assert by["s06b_conclusion"]["inputs"]["reference"] == "${table.ams_w3_conclusions}"
            assert {"pl", "labels"} <= set(by["s06g_handoff"]["params"]["handoff_inputs"])
            continue
        at = next(i for i, s in enumerate(steps) if s["id"].endswith("_handoff"))
        if wf["source_ref"].rsplit(":", 1)[-1] not in concluded:
            # S4: INC-12.1 / INC-19.1 — the template names no conclusion, so no table row
            # and no lookup; AMS gives the PL (run input) and the hand-back carries it
            assert "pl" in steps[at]["params"]["handoff_inputs"], wf["id"]
            continue
        assert steps[at - 1]["id"].endswith("_conclusion")
        assert steps[at - 1]["inputs"]["reference"] == "${table.ams_w3_conclusions}"
        assert "labels" in steps[at]["params"]["handoff_inputs"]


# ── the hand-back carries PL + labels (shared golden engine) ─────────────────


def _handed_back(monkeypatch, tmp_path, name: str) -> list[dict]:
    seen: list[dict] = []
    real = handoff_mod.allowed_target

    def spy(payload, target_id, tenant_id):
        seen.append(dict(payload.get("inputs") or {}))
        return real(payload, target_id, tenant_id)

    monkeypatch.setattr(handoff_mod, "allowed_target", spy)
    code, _, _ = run_golden(GOLDEN / f"{name}.jsonl", tmp_path,
                            compile_workflows(load_pack(W3), TENANT), tenant=TENANT)
    assert code == 0
    return seen


def _pl_labels(seen: list) -> set[tuple]:
    return {(i.get("pl"), tuple(i.get("labels") or ())) for i in seen}


def test_inc05_hands_back_the_data_labels_as_a_list(monkeypatch, tmp_path):
    seen = _handed_back(monkeypatch, tmp_path, "wf_ams_inc_05_1")
    assert ("Data", ("Data_Bravo", "Data_Platform")) in _pl_labels(seen)
    assert ("PL1", ()) in _pl_labels(seen)


def test_inc16_hands_back_the_template_pl_text_not_a_rule_id(monkeypatch, tmp_path):
    seen = _handed_back(monkeypatch, tmp_path, "wf_ams_inc_16_1")
    assert {pl for pl, _ in _pl_labels(seen)} == {"PL1 : Payment", "Data", "1 Payment"}


# ── a table that crossed the boundary as a frame envelope is indexable ──────────


def test_a_frame_envelope_indexes_its_records_like_the_list_form():
    """A frame carrying column lineage crosses the activity boundary as an envelope
    (``perf.table_transport.frame_to_inline``); ``${s.decisions.0.check_id}`` must read
    its first record — before, it resolved to None and a ``|| default`` silently won."""
    from services.runtime.perf.table_transport import FRAME_ENVELOPE_KIND
    from services.runtime.refs import FRAME_ENVELOPE_KIND as REFS_KIND, walk_path

    assert REFS_KIND == FRAME_ENVELOPE_KIND
    env = {"__kind__": FRAME_ENVELOPE_KIND, "columns": ["check_id"],
           "records": [{"check_id": "pl_pl1"}], "_column_lineage": {}}
    out = {"s": {"decisions": env}}
    assert walk_path(out, ["s", "decisions", "0", "check_id"]) == "pl_pl1"
    assert walk_path(out, ["s", "decisions", "1", "check_id"]) is None
    assert walk_path(out, ["s", "decisions", "records"]) == env["records"]
    assert walk_path(out, ["s", "decisions", "0"], index_lists=False) is None  # pre-patch run


# ── generator: a hand-back of a concluding use case looks its conclusion up ─────


def test_the_generator_adds_a_conclusion_lookup_before_a_concluding_hand_back():
    import json as _json

    import _pack_from_template_build as build
    import _pack_from_template_flow as flow_mod
    from _pack_from_template_source import CATALOG, CONFIG, load_config

    library = build.load_library(ROOT / "services/runtime/workforce_seed/packs")
    skill = _json.loads(CATALOG.BINDINGS.read_text(encoding="utf-8"))["rows"]["INC-16.1#3"]["skill"]
    row = {"worker": "W9", "wf_name": "Quy trình INC-16.1", "rw": "Đọc", "team": "ams",
           "wf": "INC-16.1", "tt": "3", "skill": skill, "type": "detect", "system": "Jira",
           "who": "Agent"}  # naming-ignore: template "Ai làm" value (external data)
    worker = {"code": "W9", "name": "Thử nghiệm", "tenant": "long_chau", "level": "L2 – ghi",
              "team": "ams", "scope": ""}
    rows = conc.rows("INC-16.1", "VADS", "Bước 5: PL=Data; Bước 5: '1 Payment'", {}, {})

    def build_with(conclusions):
        flow = flow_mod.Flow(team="ams", cfg=load_config(), conclusions=conclusions)
        _, pack, _ = build.build_pack(
            worker, [row], {"INC-16.1": ["long_chau"]}, {}, library, "s", "Book-v1",
            _json.loads(CONFIG.read_text(encoding="utf-8"))["approver_hints"],
            notify_channels=load_config()["notify_channels"], flow=flow)
        return pack

    plain = build_with({})
    assert [s["id"] for s in plain["workflows"][0]["definition"]["steps"]] == [
        "s03a_detect", "s03b_handoff"]
    pack = build_with({"INC-16.1": rows})
    steps = pack["workflows"][0]["definition"]["steps"]
    assert [s["id"] for s in steps] == ["s03a_detect", "s03b_conclusion", "s03c_handoff"]
    assert steps[1]["skill_ref"]["skill_id"] == "table_lookup"
    assert steps[1]["inputs"] == {"reference": "${table.ams_w9_conclusions}",
                                  "rows": [{"use_case": "INC-16.1", "conclusion": "TODO_AUTHOR"}]}
    # ONE table per worker pack (E2E-4: a team-wide name split across packs never installs)
    table = next(t for t in pack["tables"] if t["name"] == "ams_w9_conclusions")
    assert [r["conclusion"] for r in table["rows"]] == ["pl_data", "pl_1_payment"]


# ── a table name belongs to one pack per tenant (E2E-4) ──────────────────────


def test_no_two_shipped_worker_packs_share_a_table_name_in_a_tenant():
    """The loader refuses the second pack (``pack_tables._install``); on kind W2/W4 could
    not install behind W3's team-wide ``ams_conclusions``."""
    from _pack_lint_context import default_library_paths, table_owners

    clashes = {}
    for name, owners in table_owners(default_library_paths()).items():
        packs = sorted(owners)
        for i, a in enumerate(packs):
            for b in packs[i + 1:]:
                if owners[a] & owners[b] or "*" in owners[a] | owners[b]:
                    clashes.setdefault(name, []).append((a, b))
    assert clashes == {}


def test_pack_lint_names_a_table_another_pack_ships_into_the_same_tenant():
    from _pack_lint_context import build_context
    from pack_lint import lint_pack

    ctx = build_context()
    w2 = load_pack("ams-w2-order-payment-investigation")
    assert not [f for f in lint_pack(w2, ctx) if f.check == "tables"]
    clash = copy.deepcopy(w2)
    clash["tables"][0]["name"] = "ams_w3_conclusions"
    found = [f for f in lint_pack(clash, ctx) if f.check == "tables"]
    assert any("ams-w3-finance-reconciliation" in f.message for f in found), found
