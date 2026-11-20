"""``include_blocks`` of ``--finish`` (spec ams-w1-intake-skills T-4, AD-7).

A SYNTHETIC block (tmp dir, ``BLOCK_DIR`` monkeypatched) inserted into the shipped H6
draft's ``wf_hr_08``: steps land right before ``before`` whose ``depends_on`` gains the
block's ``exit_step``; ``{{param}}`` tokens are filled; every refusal is a
``FinishError``; the finished output is byte-identical on a re-run.
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts")]

import _pack_from_template_blocks as BLOCKS  # noqa: E402
import _pack_from_template_finish as fin  # noqa: E402
import pack_from_template as cli  # noqa: E402
from _pack_from_template_build import _level, dump  # noqa: E402
from _pack_from_template_source import CATALOG  # noqa: E402

H6, WF, BEFORE = "hr-h6-social-insurance", "wf_hr_08", "s01b_get_ticket"
TABLE = "hr_leave_type_codes"  # authored in the H6 overlay
INSIDE_HR = {"skill_id": "mcp_lc_inside_hr_get_resigned_employees", "version": "1.0.0"}


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def library():
    from _pack_from_template_build import load_library

    return load_library(cli.PACK_DIR)


def _level_of(server: str, tool: str) -> str:
    return _level(CATALOG.TOOL_LEVEL[(server, tool)])


def _block() -> dict:
    """Two steps: a root lookup on a pack table, then the gate (``exit_step``)."""
    return {"_comment": ["synthetic block (test)"],
            "params": {"label": {"description": "a text param", "required": True},
                       "codes": {"description": "a whole-value param", "required": False,
                                 "default": ["A"]}},
            "requires_inputs": ["ticket"],
            "steps": [
                {"id": "ib_lookup", "type": "ai_generated", "depends_on": [],
                 "skill_ref": {"skill_id": "table_lookup", "version": "1.0.0"},
                 "inputs": {"rows": "${ticket}", "reference": f"${{table.{TABLE}}}"},
                 "params": {"left_on": ["code"], "right_on": ["code"],
                            "note": "kiểm {{label}} trước", "codes": "{{codes}}"}},
                {"id": "ib_gate", "type": "ai_generated", "depends_on": ["ib_lookup"],
                 "skill_ref": {"skill_id": "table_lookup", "version": "1.0.0"},
                 "inputs": {"rows": "${ib_lookup.data}", "reference": f"${{table.{TABLE}}}"},
                 "params": {"left_on": ["code"], "right_on": ["code"]}}],
            "exit_step": "ib_gate"}


def _overlay(entry: dict | None = None) -> dict:
    overlay = copy.deepcopy(_load(cli.AUTHORING_DIR / f"{H6}.json"))
    overlay.pop("include_workflows", None)
    overlay["workflows"][WF]["include_blocks"] = [
        entry or {"block": "toy", "params": {"label": "mã nghỉ"}, "before": BEFORE}]
    return overlay


@pytest.fixture()
def blocks(tmp_path, monkeypatch):
    monkeypatch.setattr(BLOCKS, "BLOCK_DIR", tmp_path)

    def write(block: dict, name: str = "toy") -> None:
        (tmp_path / f"{name}.json").write_text(json.dumps(block, ensure_ascii=False),
                                               encoding="utf-8")
    write(_block())
    return write


def _finish(overlay: dict, library) -> dict:
    return fin.finish(_load(cli.DRAFT_DIR / f"{H6}.json"), overlay, library, _level_of, H6)


def _steps(pack: dict) -> list[dict]:
    return next(w for w in pack["workflows"] if w["id"] == WF)["definition"]["steps"]


def test_block_steps_go_right_before_the_step_which_waits_for_the_gate(blocks, library):
    plain = _steps(_finish(_overlay({"block": "toy", "params": {"label": "x"},
                                     "before": BEFORE}), library))
    ids = [s["id"] for s in plain]
    k = ids.index(BEFORE)
    assert ids[k - 2:k + 1] == ["ib_lookup", "ib_gate", BEFORE]
    by_id = {s["id"]: s for s in plain}
    assert by_id["ib_lookup"]["depends_on"] == []  # a block root stays a root
    assert by_id[BEFORE]["depends_on"] == ["s01a_search_tickets", "ib_gate"]  # kept + gate
    assert "include_blocks" not in next(w for w in _finish(_overlay(), library)["workflows"]
                                        if w["id"] == WF)


def test_params_fill_text_and_whole_values(blocks, library):
    params = {s["id"]: s for s in _steps(_finish(_overlay(), library))}["ib_lookup"]["params"]
    assert params["note"] == "kiểm mã nghỉ trước"
    assert params["codes"] == ["A"]  # the default, as a value (not text)
    overlay = _overlay({"block": "toy", "params": {"label": "y", "codes": ["B", "C"]},
                        "before": BEFORE})
    params = {s["id"]: s for s in _steps(_finish(overlay, library))}["ib_lookup"]["params"]
    assert (params["note"], params["codes"]) == ("kiểm y trước", ["B", "C"])


def test_the_finished_pack_is_byte_identical_on_a_rerun(blocks, library):
    assert dump(_finish(_overlay(), library)) == dump(_finish(_overlay(), library))


def _edit(**changes):
    block = _block()
    for key, value in changes.items():
        block[key] = value
    return block


@pytest.mark.parametrize(("block", "entry", "match"), [
    (_edit(extra=1), None, "not an authored value"),
    (None, {"block": "toy", "params": {"label": "x"}, "before": BEFORE, "after": "s"},
     "not an authored value"),
    (None, {"block": "../toy", "before": BEFORE}, "file stem"),
    (None, {"block": "nope", "params": {"label": "x"}, "before": BEFORE}, "no block file"),
    (None, {"block": "toy", "before": BEFORE}, r"required param\(s\) \['label'\]"),
    (None, {"block": "toy", "params": {"label": "x", "other": 1}, "before": BEFORE},
     "not params of the block"),
    (None, {"block": "toy", "params": {"label": ["not", "text"]}, "before": BEFORE},
     r"token\(s\) \['\{\{label\}\}'\] left"),
    (_edit(steps=[{**_block()["steps"][0], "params": {"x": "{{ghost}}"}},
                  _block()["steps"][1]]), None, "left after the params"),
    (_edit(steps=[{**_block()["steps"][0], "id": "s01a_search_tickets"}]), None,
     "starts with 'ib_'"),
    (None, {"block": "toy", "params": {"label": "x"}, "before": "s99_none"},
     "is not a step of the workflow"),
    (_edit(requires_inputs=["ticket", "order_code"]), None,
     r"does not declare input\(s\) \['order_code'\]"),
    (_edit(steps=[{**_block()["steps"][0],
                   "inputs": {"rows": "${ticket}", "reference": "${table.other_pack}"}},
                  _block()["steps"][1]]), None, r"binds table\(s\) \['other_pack'\]"),
    (_edit(exit_step="ib_none"), None, "exit_step"),
    (_edit(steps=[{**_block()["steps"][1], "depends_on": ["s01a_search_tickets"]}],
           exit_step="ib_gate"), None, "outside the block"),
])
def test_refusals(blocks, library, block, entry, match):
    if block is not None:
        blocks(block)
    with pytest.raises(fin.FinishError, match=match):
        _finish(_overlay(entry), library)


def test_an_id_already_in_the_workflow_is_refused(blocks, library):
    overlay = _overlay()
    overlay["workflows"][WF]["include_blocks"].append(
        {"block": "toy", "params": {"label": "x"}, "before": BEFORE})  # same block twice
    with pytest.raises(fin.FinishError, match=r"step id\(s\) \['ib_gate', 'ib_lookup'\]"):
        _finish(overlay, library)


def test_a_table_of_another_pack_binds_only_when_listed_external(blocks, library):
    steps = _block()["steps"]
    steps[0]["inputs"]["reference"] = "${table.other_pack}"
    blocks(_edit(steps=steps, external_tables=["other_pack"]))
    ids = [s["id"] for s in _steps(_finish(_overlay(), library))]
    assert "ib_lookup" in ids


def test_a_fragment_on_a_block_keeps_the_block_s_external_tables(blocks, library, tmp_path):
    """#2333 (review P3): a hand-written fragment that ``include_blocks`` a block reading another
    pack's table finishes — the fragment-level check counts the block's ``external_tables``
    (before: the block step passed the block check, then the fragment check refused it)."""
    from services.tests.test_s1d_finish import _finish_with, _fragment, _h6_overlay, _write

    steps = _block()["steps"]
    steps[0]["inputs"]["reference"] = "${table.other_pack}"
    steps[1]["inputs"]["reference"] = "${table.other_pack}"
    blocks(_edit(steps=steps, requires_inputs=["from_date"], external_tables=["other_pack"]))
    frag = _fragment()
    frag["include_blocks"] = [{"block": "toy", "params": {"label": "x"}, "before": "s02_lookup"}]
    frags = tmp_path / "fragments"
    frags.mkdir()
    _write(frags, frag_a=frag)
    overlay = _h6_overlay()
    overlay["include_workflows"] = ["frag_a"]
    pack = _finish_with(overlay, library, frags)
    wf = next(w for w in pack["workflows"] if w["id"] == frag["workflow"]["id"])
    assert {"ib_lookup", "ib_gate"} <= {s["id"] for s in wf["definition"]["steps"]}
    assert "other_pack" not in {t["name"] for t in pack["tables"]}


def test_a_server_the_pack_does_not_declare_is_refused_unless_the_block_brings_it(
        blocks, library):
    draft = _load(cli.DRAFT_DIR / f"{H6}.json")
    assert "lc-inside-hr" not in {s["server_key"] for s in draft["mcp_servers"]}
    steps = _block()["steps"]
    steps.insert(0, {"id": "ib_read", "type": "ai_generated", "depends_on": [],
                     "skill_ref": INSIDE_HR,
                     "params": {"from_date": "${queue_since}", "to_date": "${queue_since}"}})
    blocks(_edit(steps=steps))
    with pytest.raises(fin.FinishError, match="calls server 'lc-inside-hr'"):
        _finish(_overlay(), library)
    server = {"server_key": "lc-inside-hr", "display_name": "Inside (synthetic)",
              "token_strategy": "user", "transport": "aegis", "delegation_level": "L0",
              "allow_tools": ["getResignedEmployees"]}
    blocks(_edit(steps=steps, mcp_servers=[server]))
    pack = _finish(_overlay(), library)
    assert "lc-inside-hr" in {s["server_key"] for s in pack["mcp_servers"]}
