"""#2303 — the shared block ``ams_monitor_chosen`` (khuôn «Monitor do người chạy chọn», #2218) and
``include_blocks`` on a hand-written fragment, offline, no DB.

* The block's one step IS the ``s00m_monitor_email`` step hand-copied into INC-15.1 / SR-22.2 /
  INC-07.1 / INC-19.1 (same skill, version, params) — a new use case includes it instead.
* A fragment may now carry ``include_blocks``: INC-19.1 rewritten on the block (its own s00m gone,
  ``s00b`` reading ``${ib_monitor_email.email?}``) finishes with the block step right before
  ``s00b`` and still passes its golden (and its ``_broken`` twin stays red).
* Refusals stay loud: an unknown block, a host that does not declare ``monitor``.

Red when reverted: test 2 (``include_blocks`` is not a fragment key ⇒ FinishError) and test 1.
"""
from __future__ import annotations

import copy
import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts")]

import _pack_from_template_blocks as BLOCKS  # noqa: E402
import _pack_from_template_finish as fin  # noqa: E402
import _pack_from_template_include as INCLUDE  # noqa: E402
import pack_from_template as cli  # noqa: E402
from _pack_from_template_build import _level  # noqa: E402
from _pack_from_template_source import CATALOG  # noqa: E402

W2 = "ams-w2-order-payment-investigation"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
HAND_COPIED = ("wf_ams_inc_15_1", "wf_ams_sr_22_2", "wf_ams_inc_07_1", "wf_ams_inc_19_1")
ENTRY = {"block": "ams_monitor_chosen",
         "params": {"source_ref": "AMS-Top20-v02!Worker-Workflow-Skill:INC-19.1#0.1m"},
         "before": "s00b_ticket_facts"}


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def library():
    from _pack_from_template_build import load_library

    return load_library(cli.PACK_DIR)


def _level_of(server: str, tool: str) -> str:
    return _level(CATALOG.TOOL_LEVEL[(server, tool)])


def _on_block(fragment: dict) -> dict:
    """INC-19.1's fragment with its hand-copied s00m replaced by the shared block."""
    frag = copy.deepcopy(fragment)
    steps = frag["workflow"]["definition"]["steps"]
    steps[:] = [s for s in steps if s["id"] != "s00m_monitor_email"]
    s00b = next(s for s in steps if s["id"] == "s00b_ticket_facts")
    s00b["depends_on"] = ["s00a_jira_get_issue"]
    s00b["inputs"]["rows"][0]["monitor_email"] = "${ib_monitor_email.email?}"
    frag["include_blocks"] = [copy.deepcopy(ENTRY)]
    return frag


def _finish_w2(tmp_path: Path, library, frag: dict) -> dict:
    frags = tmp_path / "fragments"
    shutil.copytree(INCLUDE.FRAGMENT_DIR, frags)
    (frags / "wf_ams_inc_19_1.json").write_text(json.dumps(frag, ensure_ascii=False), "utf-8")
    return fin.finish(_load(cli.DRAFT_DIR / f"{W2}.json"), _load(cli.AUTHORING_DIR / f"{W2}.json"),
                      library, _level_of, W2, fragments=frags)


def test_the_block_is_the_step_hand_copied_into_the_four_workflows():
    block = BLOCKS.load_block("ams_monitor_chosen", "test")
    assert block["requires_inputs"] == ["monitor"] and block["exit_step"] == "ib_monitor_email"
    (step,) = block["steps"]
    shipped = {w["id"]: w for w in _load(cli.PACK_DIR / f"{W2}.json")["workflows"]}
    for wf_id in HAND_COPIED:
        copied = next(s for s in shipped[wf_id]["definition"]["steps"] if s["id"] == "s00m_monitor_email")
        for key in ("type", "skill_ref", "params"):
            assert copied[key] == step[key], (wf_id, key)


def test_a_fragment_on_the_block_finishes_and_keeps_its_golden(tmp_path, library):
    from services.tests._golden_fake_engine import compile_workflows, run_golden

    frag = _on_block(_load(INCLUDE.FRAGMENT_DIR / "wf_ams_inc_19_1.json"))
    pack = _finish_w2(tmp_path, library, frag)
    wf = next(w for w in pack["workflows"] if w["id"] == "wf_ams_inc_19_1")
    ids = [s["id"] for s in wf["definition"]["steps"]]
    assert ids.index("ib_monitor_email") == ids.index("s00b_ticket_facts") - 1
    by_id = {s["id"]: s for s in wf["definition"]["steps"]}
    assert by_id["ib_monitor_email"]["source_ref"] == ENTRY["params"]["source_ref"]
    assert "ib_monitor_email" in by_id["s00b_ticket_facts"]["depends_on"]
    assert "include_blocks" not in json.dumps(wf)  # finish-time only, never shipped
    workflows = compile_workflows(pack, "long_chau")
    code, scores, _ = run_golden(GOLDEN / "wf_ams_inc_19_1.jsonl", tmp_path / "ok", workflows,
                                 tenant="long_chau")
    assert code == 0, [c["id"] for c in scores["cases"] if not c["strict"]]
    code, _, _ = run_golden(GOLDEN / "wf_ams_inc_19_1_broken.jsonl", tmp_path / "broken", workflows,
                            tenant="long_chau")
    assert code == 1


@pytest.mark.parametrize(("mutate", "match"), [
    (lambda f: f["include_blocks"][0].update(block="no_such_block"), "no block file"),
    (lambda f: f["workflow"]["definition"].update(
        inputs=[i for i in f["workflow"]["definition"]["inputs"] if i["name"] != "monitor"]),
     r"does not declare input\(s\) \['monitor'\]"),
    (lambda f: f["include_blocks"][0].update(before="s99_nowhere"), "is not a step of the workflow"),
    (lambda f: f["include_blocks"][0].update(params={}), r"required param\(s\) \['source_ref'\]"),
])
def test_a_wrong_block_entry_in_a_fragment_is_refused(tmp_path, library, mutate, match):
    frag = _on_block(_load(INCLUDE.FRAGMENT_DIR / "wf_ams_inc_19_1.json"))
    mutate(frag)
    with pytest.raises(fin.FinishError, match=match):
        _finish_w2(tmp_path, library, frag)
