"""Factory S2a — C&B manual-file error detection, measured (spec R-8: recall ≥ 0.80, HRB-12).

The checks of WF-HR-02 run through the PUBLISHED library definitions, exactly as bound
by a usage (``bind_usage`` + the interpreter): uploaded file → row rule check → in-file
duplicate rows → comparison with the payroll system rows. A line is DETECTED when any of
them lists it. Measured on a SYNTHETIC file (``fixtures/s2/cb_adjustment_file.json``,
no real data) whose planted problems include values no rule can see — the remaining
share is what the Tiền lương approval reviews ("Đảm bảo 80%").

Deterministic: same file ⇒ same number. Recall below the threshold fails the gate.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.skills.contract_trial import bind_usage
from services.runtime.workforce_seed import load_pack

FIXTURE = Path(__file__).parent / "fixtures" / "s2" / "cb_adjustment_file.json"
#: spec digital-worker-factory R-8 (HR): "bắt lỗi file C&B recall ≥ 0.80".
RECALL_THRESHOLD = 0.80


def _entry(pack_id: str, skill_id: str) -> dict:
    return next(e for e in load_pack(pack_id)["skills"]
                if e["skill_id"] == skill_id and e["version"] == "1.0.0")


def _run(pack_id: str, skill_id: str, params: dict, inputs: dict) -> dict:
    from services.runtime.specs.interpreter import Interpreter

    spec = bind_usage(_entry(pack_id, skill_id), params)
    frames = {k: pd.DataFrame(v) if isinstance(v, list) else v for k, v in inputs.items()}
    return asyncio.run(Interpreter().run_skill_spec(
        spec, frames, extra={"run_id": "cb", "step_id": "cb"})).outputs


def detect(fx: dict) -> dict[str, set[str]]:
    """``{line: {finding, …}}`` the WF-HR-02 checks list for the file of ``fx``."""
    rows = _run("library-table", "uploaded_table_intake", {}, {"file": fx["rows"]})["rows"]
    found: dict[str, set[str]] = {}

    def note(frame: pd.DataFrame, finding) -> None:
        for _, r in frame.iterrows():
            for f in (finding(r) if callable(finding) else [finding]):
                found.setdefault(str(r["line"]), set()).add(f)

    errors = _run("library-rules", "row_rule_check", {"checks": fx["checks"]},
                  {"rows": rows})["exceptions"]
    note(errors, lambda r: str(r["check_id"]).split("; "))
    dups = _run("library-reconcile", "row_duplicate_flag",
                {"keys": fx["duplicate_keys"], "finding": "trung_trong_file"},
                {"rows": rows})["duplicates"]
    note(dups, "trung_trong_file")
    compared = _run("library-reconcile", "keyed_reconcile",
                    {"keys": fx["system_keys"], "compare_fields": [], "tolerance": 0},
                    {"left": rows, "right": fx["system_rows"]})["reconciled"]
    in_system = compared[compared["_match"].isin(["match", "mismatch"]) & compared["line"].notna()]
    note(in_system, "trung_he_thong")
    return found


def score(fx: dict, found: dict[str, set[str]]) -> dict:
    bad = set(fx["truth"])
    hit = bad & set(found)
    clean_flagged = set(found) - bad
    by_class: dict[str, list[int]] = {}
    for line, label in fx["truth"].items():
        tally = by_class.setdefault(label, [0, 0])
        tally[1] += 1
        tally[0] += line in found
    return {"recall": len(hit) / len(bad), "precision": len(hit) / max(1, len(found)),
            "missed": sorted(bad - hit), "false_flags": sorted(clean_flagged),
            "by_class": by_class}


@pytest.fixture(scope="module")
def fx() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_the_fixture_is_synthetic(fx):
    assert all(r["employee_id"] is None or "MOCK" in r["employee_id"] or not r["employee_id"].strip()
               for r in fx["rows"])
    assert len(fx["rows"]) >= 50 and len(fx["truth"]) >= 20


def test_cb_file_error_detection_meets_the_recall_threshold(fx):
    result = score(fx, detect(fx))
    assert result["recall"] >= RECALL_THRESHOLD, result
    assert result["false_flags"] == [], result  # a clean line is never flagged
    # the misses are only what no rule can see — the approval reviews them
    assert {fx["truth"][line] for line in result["missed"]} <= {"sai_gia_tri_khong_luat"}
    assert round(result["recall"], 3) == 0.905  # 19 / 21, pinned: a regression is visible


def test_each_finding_names_the_planted_problem(fx):
    found = detect(fx)
    for line, label in fx["truth"].items():
        if label != "sai_gia_tri_khong_luat":
            assert label in found[line], (line, label, found.get(line))


def test_without_the_system_comparison_recall_drops(fx):
    """The comparison part the generator adds after the payroll read (S2a rule) is load-
    bearing: without it the lines already recorded on the system are missed."""
    found = detect({**fx, "system_rows": [{"employee_id": "NV-MOCK-0000", "period": "2000-01",
                                          "item": "x", "amount": 0}]})
    result = score(fx, found)
    assert {"D-48", "D-49"} <= set(result["missed"])
