"""#2367 T-3 — every finished AMS workflow with a use-case code in ``source_ref`` carries
``<code> - `` at the head of its names (spec ams-workflow-name-prefix R-1, R-2, R-5).

Scans the shipped ``workforce_seed/packs/ams-*.json`` (not drafts, not authoring). Red on
``origin/ci`` 93616fd8 (53 workflows without the code), red again when a code is removed.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts")]
import _pack_from_template_names as NAMES  # noqa: E402

PACKS = ROOT / "services/runtime/workforce_seed/packs"
#: R-2: no code in ``source_ref`` ⇒ the name stays as authored.
NO_CODE = {"wf_ams_log_trace", "wf_ams_access_grant"}
MIN_AMS_WORKFLOWS = 63  # measured on 93616fd8; >= so a new workflow does not break the test


def _workflows() -> list[dict]:
    out = []
    for path in sorted(PACKS.glob("ams-*.json")):
        out += json.loads(path.read_text(encoding="utf-8")).get("workflows") or []
    return out


def test_scan_sees_every_ams_workflow() -> None:
    assert len(_workflows()) >= MIN_AMS_WORKFLOWS


def test_every_coded_ams_workflow_name_starts_with_its_code() -> None:
    missing = []
    for wf in _workflows():
        code = NAMES.code_of(wf.get("source_ref"))
        if code is None:
            continue
        names = (wf.get("name") or "", (wf.get("definition") or {}).get("name") or "")
        if not all(n.startswith(code + NAMES.SEPARATOR) for n in names):
            missing.append((wf["id"], code, names[0][:40]))
    assert not missing, f"{len(missing)} AMS workflow(s) without the use-case code: {missing}"


def test_list_name_and_run_page_name_are_the_same() -> None:
    """AD-4 (B 2026-11-20, option 1a): the card title reads ``definition.name``, the list
    reads ``name`` — they must agree so the approver finds the workflow on the card."""
    differ = [(wf["id"], wf["name"], (wf.get("definition") or {}).get("name"))
              for wf in _workflows() if wf["name"] != (wf.get("definition") or {}).get("name")]
    assert not differ, differ


def test_workflows_without_a_code_keep_their_name() -> None:
    seen = {wf["id"]: wf for wf in _workflows() if wf["id"] in NO_CODE}
    assert set(seen) == NO_CODE, "an exception is gone: update NO_CODE"
    for wid, wf in seen.items():
        assert NAMES.code_of(wf.get("source_ref")) is None, wid
        assert not wf["name"].startswith(("INC-", "SR-", "WF-")), wid


def test_rule_is_red_when_a_code_is_removed() -> None:
    wf = next(w for w in _workflows() if NAMES.code_of(w.get("source_ref")))
    code = NAMES.code_of(wf["source_ref"])
    stripped = wf["name"][len(code + NAMES.SEPARATOR):]
    assert not stripped.startswith(code + NAMES.SEPARATOR)
    assert NAMES.code_prefixed(stripped, code) == wf["name"]
