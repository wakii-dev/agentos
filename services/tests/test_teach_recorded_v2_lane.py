"""``scripts/e2e/teach_recorded_v2.record_compose`` — a v2 draft that asks for credentials
fails the lane case (spec teach-compose-v2 f15 D-F15-5; rules §4 security). The runner never
answers such a question and files it under ``questions.credential``; red when the lane stops
reading that key."""
from __future__ import annotations

import sys
from pathlib import Path

_E2E = Path(__file__).resolve().parents[2] / "scripts" / "e2e"
if str(_E2E) not in sys.path:
    sys.path.insert(0, str(_E2E))

import device_e2e_lib as L  # noqa: E402
import teach_recorded_v2 as LANE  # noqa: E402


def _rec(credential: list[str]) -> dict:
    return {"session_id": "ts_x", "uploads": [{"file": "a.csv", "columns": 3}], "rounds": [],
            "questions": {"asked": [], "unmatched": [], "credential": credential},
            "final": {"session": {"current_graph": {"nodes": []}}}}


def _failed(rec: dict) -> list[str]:
    report = L.Report()
    LANE.record_compose(report, rec, LANE.V2_PROTOCOL)
    return [r.name for r in report.failed]


def test_a_credential_question_fails_the_case():
    failed = _failed(_rec(["Tên đăng nhập và mật khẩu của hệ thống chấm công là gì?"]))
    assert any("đăng nhập" in name for name in failed)


def test_a_clean_draft_passes_every_compose_check():
    assert _failed(_rec([])) == []


# ── v3 (rf1): the lane drives the lesson; it passes only on an exam PASS ─────────────

def test_a_v3_stamp_is_a_known_protocol(monkeypatch):
    monkeypatch.setattr(L, "sql", lambda _q: "v3\n")
    assert LANE.protocol_of({"tenant": "fptshop"}, "ts_x") == LANE.V3_PROTOCOL
    monkeypatch.setattr(L, "sql", lambda _q: "v9\n")
    try:
        LANE.protocol_of({"tenant": "fptshop"}, "ts_x")
    except RuntimeError as exc:
        assert "v9" in str(exc)
    else:  # an unknown stamp still fails loud
        raise AssertionError("unknown compose_version accepted")


def test_a_variant_without_a_lesson_script_fails_loud():
    try:
        LANE.lesson_case({"name": "einvoice", "prefix": "p-", "description": "x"})
    except RuntimeError as exc:
        assert "v3_lesson" in str(exc)
    else:
        raise AssertionError("a lesson without a script was driven")


def _lesson_failed(outcome: str) -> list[str]:
    report = L.Report()
    LANE.record_lesson(report, {"session_id": "ts_x", "uploads": [{"file": "a.csv",
                                                                   "columns": 200}],
                                "outcome": outcome, "exams": []}, LANE.V3_PROTOCOL)
    return [r.name for r in report.failed]


def test_the_v3_lane_passes_only_on_an_exam_pass():
    assert _lesson_failed("pass") == []
    assert any("thi cuối" in name for name in _lesson_failed("fail"))


def test_v3_grades_streams_like_v2():
    assert LANE.stream_steps_ok(LANE.V3_PROTOCOL, [["filter", "filter"]], ["filter"])
    assert not LANE.stream_steps_ok(LANE.V3_PROTOCOL, [], ["filter"])
