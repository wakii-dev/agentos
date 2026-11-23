"""#2367 T-1 — the ONE naming rule: use-case code at the head of a workflow name
(spec ams-workflow-name-prefix R-3, D-2, D-3) and the ``finish()`` overlay flag."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts")]
import _pack_from_template_finish as fin  # noqa: E402
import _pack_from_template_names as NAMES  # noqa: E402
import pack_from_template as cli  # noqa: E402
from _pack_from_template_build import _level  # noqa: E402
from _pack_from_template_source import CATALOG  # noqa: E402

STEM = "ams-w7-data-export"


@pytest.mark.parametrize(("source_ref", "code"), [
    ("AMS-Top20-v02!Worker-Workflow-Skill:INC-03.1", "INC-03.1"),
    ("AMS-Top20-v02!Worker-Workflow-Skill:SR-24.01", "SR-24.01"),
    ("AMS-Top20-v02!Worker-Workflow-Skill:WF-W1-01", "WF-W1-01"),
    ("spec:ams-log-trace-multi-chain", None),
    ("AMS-Top20-v02!Worker-Workflow-Skill:SR-10.1#grant", None),
    ("", None), (None, None), (7, None),
])
def test_code_of_reads_only_the_trailing_code(source_ref, code) -> None:
    assert NAMES.code_of(source_ref) == code


def test_code_prefixed_is_idempotent_and_refuses_another_code() -> None:
    once = NAMES.code_prefixed("Tạo kho và shop", "SR-05.1")
    assert once == "SR-05.1 - Tạo kho và shop"
    assert NAMES.code_prefixed(once, "SR-05.1") == once
    assert NAMES.code_prefixed("Tạo kho", None) == "Tạo kho"
    with pytest.raises(NAMES.NameCodeError):
        NAMES.code_prefixed("SR-09.1 - Phân quyền IAM", "SR-05.1")


def test_apply_to_workflow_names_both_holders_on_their_own() -> None:
    wf = {"source_ref": "x:WF-W1-03", "name": "Theo dõi SLA",
          "definition": {"name": "Nhắc ticket im lặng"}}
    assert NAMES.apply_to_workflow(wf) is True
    assert wf["name"] == "WF-W1-03 - Theo dõi SLA"
    assert wf["definition"]["name"] == "WF-W1-03 - Nhắc ticket im lặng"
    assert NAMES.apply_to_workflow(wf) is False  # second run: nothing to do
    grant = {"source_ref": "x:SR-10.1#grant", "name": "Cấp quyền", "definition": {"name": "Cấp quyền"}}
    assert NAMES.apply_to_workflow(grant) is False and grant["name"] == "Cấp quyền"


def test_bump_patch() -> None:
    assert NAMES.bump_patch("1.10.1") == "1.10.2"
    with pytest.raises(ValueError):
        NAMES.bump_patch("1.10")


# ── finish(): overlay flag ``pack.name_code_prefix`` ─────────────────────────────────────

def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def library():
    from _pack_from_template_build import load_library
    return load_library(cli.PACK_DIR)


def _finish(overlay: dict, library) -> dict:
    return fin.finish(_load(cli.DRAFT_DIR / f"{STEM}.json"), overlay, library,
                      lambda s, t: _level(CATALOG.TOOL_LEVEL[(s, t)]), STEM)


def test_finish_with_flag_prefixes_both_names_and_never_ships_the_flag(library) -> None:
    overlay = _load(cli.AUTHORING_DIR / f"{STEM}.json")
    assert overlay["pack"]["name_code_prefix"] is True
    pack = _finish(copy.deepcopy(overlay), library)
    assert "name_code_prefix" not in pack
    for wf in pack["workflows"]:
        code = NAMES.code_of(wf["source_ref"])
        assert code and wf["name"].startswith(code + " - ")
        assert wf["definition"]["name"].startswith(code + " - ")
    off = copy.deepcopy(overlay)
    off["pack"]["name_code_prefix"] = False
    plain = _finish(off, library)
    assert not any(w["name"].startswith(("SR-", "INC-")) for w in plain["workflows"])


def test_finish_refuses_a_non_bool_flag(library) -> None:
    overlay = _load(cli.AUTHORING_DIR / f"{STEM}.json")
    overlay["pack"]["name_code_prefix"] = "yes"
    with pytest.raises(fin.FinishError, match="name_code_prefix"):
        _finish(overlay, library)


def test_finish_applies_after_include_so_fragments_are_named(monkeypatch) -> None:
    """The step runs on ``pack['workflows']`` after ``INCLUDE.include`` (D-1): a fragment
    workflow appended there is named like a draft one."""
    pack = {"workflows": [{"id": "wf_frag", "source_ref": "x:INC-13.1", "name": "Lệch quỹ",
                           "definition": {"name": "Lệch quỹ"}}]}
    NAMES.prefix_names(pack, True, "stem", fin.FinishError)
    assert pack["workflows"][0]["name"] == "INC-13.1 - Lệch quỹ"
    bad = {"workflows": [{"id": "wf_x", "source_ref": "x:INC-13.1", "name": "SR-01.1 - Y",
                          "definition": {"name": "Y"}}]}
    with pytest.raises(fin.FinishError, match="wf_x"):
        NAMES.prefix_names(bad, True, "stem", fin.FinishError)
    NAMES.prefix_names(bad, None, "stem", fin.FinishError)  # flag absent: untouched
    assert bad["workflows"][0]["name"] == "SR-01.1 - Y"
