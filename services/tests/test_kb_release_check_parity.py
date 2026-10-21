"""kb-v2-port T-18 — the v2-parity rows of the declarative release gate.

Spec ``docs/specs/kb-v2-port.html`` §Verification: the port must be ≥ v2's latest
within ±1 point (ADR-0057), per seed, on the corpus v2 measured. The baseline is
DATA in ``thresholds.yaml`` (``parity:``); ``kb_release_check_parity`` turns it
into gate rows. These tests build an evidence dir whose golden file IS the parity
corpus by writing a copy of the shipped thresholds with the baseline's sha256
pointed at a temp golden — every number below is the SHIPPED v2 number.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
import yaml

from services.runtime.ai.eval import kb_release_check as rc
from services.tests.test_kb_release_gate import _evidence, _scores, _write

#: v2 wave-4 kind corpus A (thresholds.yaml `parity:`), seed 11 / seed 23.
V2_STRICT = {11: 0.9600, 23: 0.9699}


def _parity_run(tmp_path: Path, *, seed: int = 11, limit: int = 200,
                **scores) -> tuple[Path, Path]:
    """Evidence whose golden matches the shipped parity baseline, + its gate file."""
    run = _evidence(tmp_path, **scores)
    golden = tmp_path / "corpus-a.jsonl"
    golden.write_text('{"id": "g_direct_000001", "turns": []}\n', encoding="utf-8")
    _write(run / "golden-single_turn/run.json",
           {"golden_file": str(golden), "sample_seed": seed, "limit": limit})
    shipped = yaml.safe_load(rc.THRESHOLDS_PATH.read_text(encoding="utf-8"))
    shipped["parity"]["baselines"][0]["golden_sha256"] = hashlib.sha256(
        golden.read_bytes()).hexdigest()
    thresholds = tmp_path / "thresholds.yaml"
    thresholds.write_text(yaml.safe_dump(shipped, allow_unicode=True), encoding="utf-8")
    return run, thresholds


def _gate(run: Path, thresholds: Path) -> tuple[int, dict]:
    code = rc.main(["--run", str(run), "--thresholds", str(thresholds)])
    return code, json.loads((run / "gate.json").read_text(encoding="utf-8"))


def _parity(gate: dict) -> list[dict]:
    return [r for r in gate["rows"] if "v2 parity" in (r["detail"] or "")
            or r["report"] == "parity"]


def _at_v2(seed: int) -> dict:
    """Scores exactly at v2's numbers for ``seed`` (the floor is v2 − 0.01)."""
    base = rc.load_thresholds()["parity"]["baselines"][0]["seeds"][seed]
    pick = {k.split(".", 1)[0]: v for k, v in base.items()}
    return _scores(overall={"verdict_accuracy": pick["golden_single_turn"]},
                   excl_qa={"verdict_accuracy": pick["golden_single_turn_excl_qa"]})


class TestParityRows:
    def test_a_run_at_v2_numbers_passes_every_parity_row(self, tmp_path: Path):
        run, thresholds = _parity_run(tmp_path, golden_single_turn=_at_v2(11))
        code, gate = _gate(run, thresholds)
        rows = _parity(gate)
        assert {r["report"] for r in rows} == {
            "golden_single_turn", "golden_single_turn_excl_qa",
            "golden_single_turn_multiturn", "golden_single_turn_paraphrase"}
        assert all(r["status"] == rc.PASS for r in rows), rows
        assert code == 0

    def test_more_than_one_point_under_v2_fails_and_says_why(self, tmp_path: Path):
        """RED when parity rows are dropped: 0.9499 clears the 0.92 fixed floor, so
        ONLY the parity row (v2 0.9600 − 0.01) can stop it."""
        scores = _at_v2(11)
        scores["overall"]["verdict_accuracy"] = 0.9499
        run, thresholds = _parity_run(tmp_path, golden_single_turn=scores)
        code, gate = _gate(run, thresholds)
        failed = [r for r in gate["rows"] if r["status"] == rc.FAIL]
        assert [(r["report"], r["metric"]) for r in failed] == [
            ("golden_single_turn", "verdict_accuracy")]
        assert "v2 parity" in failed[0]["detail"] and ">= 0.95" in failed[0]["limit"]
        assert code == 1

    def test_the_floor_follows_the_seed(self, tmp_path: Path):
        """0.955 is inside seed 11's floor (0.95) but under seed 23's (0.9599)."""
        scores = _at_v2(23)
        scores["overall"]["verdict_accuracy"] = 0.955
        ok, _ = _gate(*_parity_run(tmp_path / "s11", seed=11, golden_single_turn=scores))
        bad, _ = _gate(*_parity_run(tmp_path / "s23", seed=23, golden_single_turn=scores))
        assert (ok, bad) == (0, 1)
        assert round(V2_STRICT[23] - 0.01, 4) > 0.955 >= round(V2_STRICT[11] - 0.01, 4)

    @pytest.mark.parametrize("seed, limit", [(7, 200), (11, 60)])
    def test_the_parity_corpus_sampled_another_way_is_not_checkable(
            self, tmp_path: Path, seed: int, limit: int):
        """A release run on the gate corpus that cannot be compared must not pass."""
        run, thresholds = _parity_run(tmp_path, seed=seed, limit=limit,
                                      golden_single_turn=_at_v2(11))
        code, gate = _gate(run, thresholds)
        blocked = [r for r in _parity(gate) if r["status"] == rc.NOT_CHECKABLE]
        assert len(blocked) == 1 and "seeds [11, 23] at --limit 200" in blocked[0]["detail"]
        assert code == 1

    def test_missing_run_json_is_not_checkable(self, tmp_path: Path):
        run, thresholds = _parity_run(tmp_path, golden_single_turn=_at_v2(11))
        (run / "golden-single_turn/run.json").unlink()
        code, gate = _gate(run, thresholds)
        assert [r["status"] for r in _parity(gate)] == [rc.NOT_CHECKABLE]
        assert code == 1

    def test_another_corpus_is_informational_not_gated(self, tmp_path: Path):
        """baseline_v1 (or any golden v2 gave no parity number for) adds no row."""
        code, gate = _gate(_evidence(tmp_path), rc.THRESHOLDS_PATH)
        assert _parity(gate) == []
        notes = [r for r in gate["informational"] if r["report"] == "parity"]
        assert len(notes) == 1 and "not the corpus v2 measured" in notes[0]["reason"]
        assert code == 0


class TestParityData:
    def test_the_shipped_baseline_is_v2_wave4_corpus_a(self):
        """Spec §Context / §Verification numbers, verbatim. RED on a silent edit."""
        base = rc.load_thresholds()["parity"]
        assert base["tolerance"] == 0.01
        (only,) = base["baselines"]
        assert only["limit"] == 200 and len(only["golden_sha256"]) == 64
        assert only["seeds"] == {
            11: {"golden_single_turn.verdict_accuracy": 0.9600,
                 "golden_single_turn_excl_qa.verdict_accuracy": 0.9770,
                 "golden_single_turn_multiturn.verdict_accuracy": 0.9346,
                 "golden_single_turn_paraphrase.verdict_accuracy": 0.8750},
            23: {"golden_single_turn.verdict_accuracy": 0.9699,
                 "golden_single_turn_excl_qa.verdict_accuracy": 0.9756,
                 "golden_single_turn_multiturn.verdict_accuracy": 0.9388,
                 "golden_single_turn_paraphrase.verdict_accuracy": 0.9375}}

    @pytest.mark.parametrize("mutate, message", [
        (lambda p: p.update(tolerance=1.5), "tolerance"),
        (lambda p: p["baselines"][0].pop("golden_sha256"), "golden_sha256"),
        (lambda p: p["baselines"][0]["seeds"][11].update({"verdict_accuracy": 0.9}),
         "<report>.<metric>"),
        (lambda p: p["baselines"][0]["seeds"][11].update({"typo.verdict_accuracy": 0.9}),
         "<report>.<metric>"),
    ])
    def test_a_malformed_parity_block_fails_loud(self, tmp_path: Path, mutate, message):
        shipped = yaml.safe_load(rc.THRESHOLDS_PATH.read_text(encoding="utf-8"))
        mutate(shipped["parity"])
        bad = tmp_path / "bad.yaml"
        bad.write_text(yaml.safe_dump(shipped, allow_unicode=True), encoding="utf-8")
        with pytest.raises(rc.ThresholdError, match=message.replace(".", r"\.")):
            rc.load_thresholds(bad)
