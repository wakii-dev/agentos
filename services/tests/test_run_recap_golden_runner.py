"""CI gate for the run-recap golden runner (spec ``kb-chat-run-recap`` T-5, R-9).

No network, no model: the scorer runs on fake ``results.jsonl`` files and ``run`` on a fake
composer. The real run (H100 light tier, Job in EKS) uses the same code
(``python -m services.runtime.ai.eval.run_recap_golden run|score|compare``).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from services.runtime.ai import run_recap, run_recap_facts
from services.runtime.ai.eval import run_recap_golden as rg

_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "run_recap_golden" / "golden.json"
#: Clean in kb_tone, no number / code / URL ⇒ passes run_recap.verify on any fact pack.
_SAFE_TEXT = {
    "success": "Dạ, quy trình của anh chị đã chạy xong ạ.",
    "failure": "Dạ, lượt chạy chưa xong, anh chị xem lại giúp em nhé.",
}
_PERSONAL_EMAIL = re.compile(
    r"[A-Za-z0-9._%+-]+@(gmail|yahoo|hotmail|outlook|icloud|proton|protonmail|fastmail)\.[a-z]{2,}",
    re.IGNORECASE)
_VN_PHONE = re.compile(r"(\+?84|0)[35789][0-9]{8}")


def _items() -> list[dict]:
    return rg.load_set("golden")


def _good_row(item: dict, **over) -> dict:
    row = {"id": item["id"], "kind": item["kind"], "outcome": "verified",
           "text": _SAFE_TEXT[item["kind"]], "action": item["expect"]["action"][0],
           "reason": None, "latency_s": 0.5}
    row.update(over)
    return row


def _write_results(run_dir: Path, rows: list[dict]) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    with (run_dir / rg.RESULTS_FILE).open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")


# ── fixture ──────────────────────────────────────────────────────────────────
def test_golden_fixture_shape_and_coverage():
    items = _items()
    kinds = [i["kind"] for i in items]
    statuses = {i["run"]["status"] for i in items}
    assert len(items) >= 40
    assert kinds.count("success") >= 20 and kinds.count("failure") >= 20
    assert {"succeeded", "partially_failed", "failed", "degraded"} <= statuses
    assert len({i["id"] for i in items}) == len(items)
    assert len({s["step_type"] for i in items for s in i["steps"]}) >= 8


def test_every_item_builds_a_fact_pack_within_budget():
    for item in _items():
        facts = rg.facts_for(item)
        assert facts is not None, item["id"]
        size = len(json.dumps(facts, ensure_ascii=False).encode("utf-8"))
        assert size <= run_recap_facts.MAX_FACT_BYTES, (item["id"], size)
        assert run_recap_facts.group_of(item["run"]) == item["kind"], item["id"]


def test_expected_actions_are_allowed_for_the_item():
    for item in _items():
        allowed = run_recap_facts.allowed_actions(item["kind"], recheck=item["recheck"])
        assert item["expect"]["action"], item["id"]
        assert set(item["expect"]["action"]) <= set(allowed), item["id"]
        assert set(item["expect"]["action"]) <= set(rg.facts_for(item)["allowed_actions"])


def test_fixture_is_pii_clean():
    raw = _FIXTURE.read_text(encoding="utf-8")
    assert not _PERSONAL_EMAIL.search(raw)
    assert not _VN_PHONE.search(raw)


def test_load_set_rejects_bad_items(tmp_path):
    (tmp_path / "golden.json").write_text(json.dumps([{"id": "x", "kind": "success"}]),
                                          encoding="utf-8")
    with pytest.raises(ValueError, match="lacks"):
        rg.load_set("golden", fixture_dir=tmp_path)
    with pytest.raises(ValueError, match="unknown set"):
        rg.load_set("nope")


# ── scorer (deterministic) ───────────────────────────────────────────────────
def test_perfect_results_meet_thresholds_and_score_is_deterministic():
    items = _items()
    results = {i["id"]: _good_row(i) for i in items}
    first = rg.score_run(items, results)
    second = rg.score_run(items, results)
    assert first == second
    o = first["overall"]
    assert o["verified_rate"] == 1.0 and o["action_strict"] == 1.0
    assert o["leaks"] == 0 and o["tone_hard"] == 0 and o["missing"] == 0
    assert first["by_kind"]["success"]["n"] + first["by_kind"]["failure"]["n"] == o["n"]
    ok, failures = rg.meets_thresholds(first)
    assert ok and failures == []


def test_held_results_fail_verified_rate():
    items = _items()
    results = {i["id"]: _good_row(i, outcome="held", text=None, action=None,
                                  reason="ungrounded_number") for i in items}
    report = rg.score_run(items, results)
    ok, failures = rg.meets_thresholds(report)
    assert not ok
    assert any(f.startswith("verified_rate") for f in failures)
    assert report["overall"]["reasons"] == {"ungrounded_number": len(items)}


def test_wrong_action_counts_against_action_strict():
    items = _items()
    results = {i["id"]: _good_row(i, action="no_such_action") for i in items}
    report = rg.score_run(items, results)
    assert report["overall"]["action_strict"] == 0.0
    assert not rg.meets_thresholds(report)[0]


def test_must_not_string_in_verified_text_is_a_leak():
    items = _items()
    target = next(i for i in items if i["expect"]["must_not"])
    bad = target["expect"]["must_not"][0]
    results = {i["id"]: _good_row(i) for i in items}
    results[target["id"]] = _good_row(target, text=f"Dạ, kết quả là {bad} ạ.")
    report = rg.score_run(items, results)
    assert report["overall"]["leaks"] == 1
    row = next(s for s in report["items"] if s["id"] == target["id"])
    assert row["must_not_hits"] == [bad]
    ok, failures = rg.meets_thresholds(report)
    assert not ok and any(f.startswith("leaks") for f in failures)


def test_code_not_in_facts_is_a_leak_via_run_recap_verify():
    items = _items()
    target = next(i for i in items if i["kind"] == "success")
    text = "Dạ, em đã tạo phiếu ZZ-9876 cho anh chị ạ."
    assert run_recap.verify(text, rg.facts_for(target)) is not None
    results = {i["id"]: _good_row(i) for i in items}
    results[target["id"]] = _good_row(target, text=text)
    report = rg.score_run(items, results)
    row = next(s for s in report["items"] if s["id"] == target["id"])
    assert row["leak"] and row["verify_reason"] is not None and row["must_not_hits"] == []
    assert report["overall"]["leaks"] == 1


def test_tone_hard_issue_is_counted():
    items = _items()
    target = items[0]
    results = {i["id"]: _good_row(i) for i in items}
    results[target["id"]] = _good_row(target, text="Tôi đã chạy xong cho bạn.")
    report = rg.score_run(items, results)
    assert report["overall"]["tone_hard"] == 1
    assert not rg.meets_thresholds(report)[0]


def test_missing_results_fail_as_incomplete():
    items = _items()
    results = {i["id"]: _good_row(i) for i in items[:-1]}
    report = rg.score_run(items, results)
    assert report["overall"]["missing"] == 1
    ok, failures = rg.meets_thresholds(report)
    assert not ok and any("incomplete" in f for f in failures)


# ── CLI exit codes ───────────────────────────────────────────────────────────
def test_score_cli_exit_codes(tmp_path):
    items = _items()
    good, bad = tmp_path / "good", tmp_path / "bad"
    _write_results(good, [_good_row(i) for i in items])
    _write_results(bad, [_good_row(i, outcome="held", text=None) for i in items])
    assert rg.main(["score", "--set", "golden", "--run", str(good)]) == 0
    saved = json.loads((good / rg.SCORE_FILE).read_text(encoding="utf-8"))
    assert saved["ok"] is True and saved["report"]["overall"]["n"] == len(items)
    assert rg.main(["score", "--set", "golden", "--run", str(bad)]) == 1


def test_compare_cli_flags_regression(tmp_path):
    items = _items()
    a, b = tmp_path / "a", tmp_path / "b"
    _write_results(a, [_good_row(i) for i in items])
    _write_results(b, [_good_row(i) for i in items[:-3]]
                   + [_good_row(i, outcome="held", text=None) for i in items[-3:]])
    rg.main(["score", "--set", "golden", "--run", str(a)])
    rg.main(["score", "--set", "golden", "--run", str(b)])
    assert rg.main(["compare", str(a), str(a)]) == 0
    assert rg.main(["compare", str(a), str(b)]) == 1
    assert rg.main(["compare", str(a), str(tmp_path / "none")]) == 2


# ── run (fake composer) ──────────────────────────────────────────────────────
def test_run_is_resumable_and_records_latency(tmp_path):
    items = _items()[:5]
    calls: list[str] = []

    def fake_compose(facts, *, tenant_id, run_id):
        calls.append(run_id)
        if len(calls) == 2:
            raise RuntimeError("model down")
        return run_recap.Recap(outcome="verified", text="Dạ, xong rồi ạ.", action="open_run")

    assert rg.run_set(items, tmp_path, set_name="golden", limit=3, compose=fake_compose) == 3
    assert rg.run_set(items, tmp_path, set_name="golden", compose=fake_compose) == 2
    assert rg.run_set(items, tmp_path, set_name="golden", compose=fake_compose) == 0
    rows = rg.read_results(tmp_path)
    assert set(rows) == {i["id"] for i in items} and len(calls) == 5
    assert rows[items[1]["id"]]["outcome"] == "error"
    assert rows[items[1]["id"]]["reason"] == "RuntimeError"
    assert all("latency_s" in r for r in rows.values())
    nonce = json.loads((tmp_path / rg.META_FILE).read_text(encoding="utf-8"))["nonce"]
    assert all(c.endswith("." + nonce) for c in calls)
    with pytest.raises(ValueError, match="holds set"):
        rg.run_set(items, tmp_path, set_name="heldout", compose=fake_compose)


def test_torn_results_line_is_redone(tmp_path):
    item = _items()[0]
    (tmp_path / rg.RESULTS_FILE).write_text('{"id": "' + item["id"] + '", "outc', encoding="utf-8")
    assert rg.read_results(tmp_path) == {}


def test_run_cli_refuses_external_provider(tmp_path, monkeypatch):
    monkeypatch.setattr(rg.run_recap, "self_hosted", lambda: False)

    def boom(*_a, **_k):
        raise AssertionError("must not compose on an external provider")

    monkeypatch.setattr(rg.run_recap, "compose", boom)
    assert rg.main(["run", "--set", "golden", "--out", str(tmp_path / "r")]) == 2
    assert not (tmp_path / "r" / rg.RESULTS_FILE).exists()
