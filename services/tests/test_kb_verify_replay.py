"""#2835 (V) — the old-vs-new number-grounding replay over saved golden runs.

Pure logic (no DB, no cluster): the cluster read is replaced by ``--chunks-json``.
What is pinned: a flip is detected in both directions, the exit code follows the
strict-correct flag, and a cited chunk that is gone is counted, never passed.
"""
from __future__ import annotations

import json

import pytest

from services.runtime.ai import kb_number_grounding as grounding
from services.runtime.ai.eval import kb_verify_replay as replay

_NUMBERED = ("1. Vợ sinh thường: nghỉ 6 ngày.\n2. Vợ sinh phẫu thuật: nghỉ 9 ngày.\n"
             "3. Vợ sinh đôi: nghỉ 11 ngày.")
_DERIVED = "Sinh mổ được nghỉ nhiều hơn sinh thường 3 ngày."
_COPIED = "Vợ sinh phẫu thuật được nghỉ 9 ngày."


def _conversation(ident, *replies, verdict="answered", chunk=7):
    return {"id": ident, "turns": [
        {"index": i, "user": f"q{i}", "done": {
            "reply": reply, "verdict": verdict, "tier": "T2",
            "citations": [{"chunk_id": chunk, "snippet": "…"}]}}
        for i, reply in enumerate(replies)]}


def _scores(*rows):
    return {"rows": [{"conversation_id": ident, "turn_index": index, "verdict_match": ok,
                      "key_facts_missing": [], "leak": False}
                     for ident, index, ok in rows]}


def _run(tmp_path, name, results, scores=None):
    run_dir = tmp_path / name
    run_dir.mkdir()
    (run_dir / "results.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in results), encoding="utf-8")
    if scores is not None:
        (run_dir / "scores.json").write_text(json.dumps(scores), encoding="utf-8")
    return str(run_dir)


def _chunks(tmp_path, mapping):
    path = tmp_path / "chunks.json"
    path.write_text(json.dumps(mapping, ensure_ascii=False), encoding="utf-8")
    return str(path)


def test_the_pinned_rule_is_the_one_the_new_rule_replaced():
    """The baseline keeps the defect on purpose: a source ordinal grounds "3"."""
    assert replay.ungrounded_pinned(_DERIVED, _NUMBERED) == ()
    assert grounding.ungrounded_numbers(_DERIVED, _NUMBERED) == ("3",)
    assert replay.ungrounded_pinned(_COPIED, _NUMBERED) == ()
    assert replay.ungrounded_pinned("Được nghỉ 15 ngày", _NUMBERED) == ("15",)


def test_only_answered_cited_turns_are_replayed_in_both_record_shapes():
    multi = _conversation("mt", _COPIED, "Tím chưa tìm thấy.")
    multi["turns"][1]["done"].update(verdict="abstained", citations=[])
    single = {"id": "st", "question": "q", "done": {
        "reply": _COPIED, "verdict": "answered", "citations": [{"chunk_id": 7}]}}
    turns = replay.answered_turns([multi, single])
    assert [t["key"] for t in turns] == [("mt", 0), ("st", 0)]
    assert turns[0]["chunk_ids"] == [7]


def test_a_wrong_answer_that_now_holds_does_not_block(tmp_path, capsys):
    run = _run(tmp_path, "run", [_conversation("c1", _COPIED, _DERIVED)],
               _scores(("c1", 0, True), ("c1", 1, False)))
    out = tmp_path / "report.json"
    code = replay.main(["--run", run, "--chunks-json", _chunks(tmp_path, {"7": _NUMBERED}),
                        "--out", str(out)])
    assert code == 0
    result = json.loads(out.read_text(encoding="utf-8"))["runs"][run]
    assert result["counts"]["pass_both"] == 1 and result["counts"][replay.PASS_TO_HOLD] == 1
    (flip,) = result["flips"]
    assert (flip["id"], flip["turn_index"], flip["tokens"]) == ("c1", 1, ["3"])
    assert flip["strict_correct"] is False
    assert "pass→hold c1#1" in capsys.readouterr().out


@pytest.mark.parametrize("scores", [_scores(("c1", 0, True)), None])
def test_a_correct_or_unscored_answer_that_now_holds_blocks(tmp_path, scores):
    run = _run(tmp_path, "run", [_conversation("c1", _DERIVED)], scores)
    assert replay.main(
        ["--run", run, "--chunks-json", _chunks(tmp_path, {"7": _NUMBERED})]) == 1


def test_a_hold_that_now_passes_always_blocks(monkeypatch):
    """The gate may only get stricter: a hold→pass fails whatever its strict flag."""
    monkeypatch.setattr(replay.grounding, "ungrounded_numbers", lambda text, source: ())
    turns = replay.answered_turns([_conversation("c1", "Được nghỉ 15 ngày")])
    result = replay.replay(turns, {7: _NUMBERED}, {("c1", 0): False})
    assert result["counts"][replay.HOLD_TO_PASS] == 1
    assert replay.blocking(result["flips"]) == result["flips"]


def test_a_missing_chunk_is_counted_not_passed(tmp_path):
    run = _run(tmp_path, "run", [_conversation("c1", _DERIVED, chunk=99)], _scores())
    out = tmp_path / "report.json"
    assert replay.main(["--run", run, "--chunks-json", _chunks(tmp_path, {"7": _NUMBERED}),
                        "--out", str(out)]) == 0
    counts = json.loads(out.read_text(encoding="utf-8"))["runs"][run]["counts"]
    assert counts["unreplayable"] == 1 and counts["pass_both"] == 0


def test_an_unreadable_run_or_cluster_fails_loud(tmp_path, monkeypatch):
    assert replay.main(["--run", str(tmp_path / "nope"), "--chunks-json", "x"]) == 2
    run = _run(tmp_path, "run", [_conversation("c1", _COPIED)], _scores())

    def boom(*args, **kwargs):
        raise OSError("kubectl not found")

    monkeypatch.setattr(replay.subprocess, "run", boom)
    assert replay.main(["--run", run]) == 2


def test_the_cluster_read_names_the_one_dev_context(monkeypatch):
    seen = {}

    def fake_run(command, **kwargs):
        seen["command"], seen["input"] = command, kwargs["input"]
        return replay.subprocess.CompletedProcess(command, 0, stdout='{"7": "abc"}', stderr="")

    monkeypatch.setattr(replay.subprocess, "run", fake_run)
    assert replay.fetch_chunks([7], kubeconfig="kc") == {7: "abc"}
    command = seen["command"]
    assert command[command.index("--context") + 1] == "eks-agentos-dev"
    assert command[-1] == "7" and seen["input"] == replay._POD_SCRIPT


def test_the_pod_script_only_reads():
    script = replay._POD_SCRIPT
    assert "SET TRANSACTION READ ONLY" in script and "conn.rollback()" in script
    assert "services." not in script and "commit" not in script
    for verb in ("INSERT", "UPDATE", "DELETE", "ALTER", "DROP"):
        assert verb not in script


def test_citation_markers_are_not_claims_as_in_verify_answer():
    """A reply that still carries ``[c:id]`` must replay like ``verify_answer`` reads
    it, or every turn would read "hold" under both rules and hide every flip."""
    turns = replay.answered_turns([_conversation("c1", "Sinh mổ nhiều hơn 3 ngày [c:7].")])
    result = replay.replay(turns, {7: _NUMBERED}, {("c1", 0): True})
    assert result["counts"][replay.PASS_TO_HOLD] == 1
    assert result["flips"][0]["tokens"] == ["3"]
