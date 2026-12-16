"""One plan page per design, updated in place (spec agentos-process-design-skill R-26)."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_api_mode import BRIEF, _next_text, _round, ok, run, work  # noqa: E402, F401
from test_api_runs import _edit_draft, _runs  # noqa: E402

ASKING = {
    **BRIEF,
    "questions": [{"id": "Q-1", "text": "Link hay tệp?", "options": ["Link", "Tệp"]}],
}


def _gen(w: Path, *extra: str):
    args = ["--work", str(w), "--brief", str(w / "brief.json"), "--draft", str(w / "pack.json")]
    return run(w.parent, "gen_plan.py", *args, *extra)


def _answer(w: Path, round_no: int, answers: dict):
    doc = {"slug": BRIEF["slug"], "round": round_no, "answers": answers}
    args = ["--brief", str(w / "brief.json"), "--spec", str(w / "plan.html"), "--answers", "-"]
    return run(w.parent, "apply_answers.py", *args, stdin="AGENTOS-ANSWERS " + json.dumps(doc))


def test_every_step_updates_the_same_file_and_its_log(work):  # noqa: F811
    first = _round(work, ASKING)
    ok(_answer(work, 1, {"Q-1": "Tệp"}))
    again = json.loads((work / "brief.json").read_text(encoding="utf-8"))
    second = _round(work, again, "--note", "Đã áp câu trả lời </script><b>")
    assert first["plan"] == second["plan"] == str(work / "plan.html")
    assert (first["round"], second["round"]) == (1, 2)
    assert [p.name for p in work.glob("plan*")] == ["plan.html"]  # no second file, no leftover
    page = (work / "plan.html").read_text(encoding="utf-8")
    assert "Cập nhật lần 2 · " in page and "Tạo kế hoạch" in page and "Cần làm rõ thêm" in page
    assert "Đã áp câu trả lời &lt;/script&gt;&lt;b&gt;" in page
    assert "câu trả lời </script>" not in page
    assert ok(_gen(work))["round"] == 3  # the log is still readable after that note


def test_a_file_that_is_not_this_plan_is_left_alone(work):  # noqa: F811
    _round(work, BRIEF)
    plan = work / "plan.html"
    mine = plan.read_text(encoding="utf-8")
    for other in ("<html>ghi chú</html>", mine.replace('"slug": "test-change"', '"slug": "x"')):
        plan.write_text(other, encoding="utf-8")
        res = _gen(work)
        assert res.returncode == 4 and "not overwritten" in res.stderr
        assert plan.read_text(encoding="utf-8") == other


def test_a_failed_update_keeps_the_last_page(work):  # noqa: F811
    _round(work, BRIEF)
    before = (work / "plan.html").read_text(encoding="utf-8")
    (work / "check.json").write_text("{", encoding="utf-8")
    assert _gen(work).returncode == 4
    assert (work / "plan.html").read_text(encoding="utf-8") == before


def test_answers_from_an_older_update_count_with_a_warning(work):  # noqa: F811
    _round(work, ASKING)
    assert "warning" not in ok(_answer(work, 1, {"Q-1": "Tệp"}))
    _round(work, json.loads((work / "brief.json").read_text(encoding="utf-8")))
    got = ok(_answer(work, 1, {"Q-1": "Link"}))  # pasted again: the page asks nothing now
    assert got["applied"] == ["Q-1"] and "update 2" in got["warning"]
    res = _answer(work, 2, {"Q-9": "x"})
    assert res.returncode == 4 and "did not ask" in res.stderr


def test_the_page_says_when_the_draft_is_live_and_a_new_change_starts_over(work):  # noqa: F811
    vid = _edit_draft(work.parent)
    (work / "brief.json").write_text(json.dumps(BRIEF), encoding="utf-8")
    assert _runs(work, "--version-id", vid, "--yes").returncode == 0
    info = _round(work, BRIEF)
    assert info["next"] == "publish"
    text = _next_text((work / "plan.html").read_text(encoding="utf-8"))
    assert f"{work}/published.json" in text and "gen_plan.py" in text
    live = {"id": "wf_target.tnt", "status": "published", "version": "9.9.0"}
    (work / "published.json").write_text(
        json.dumps({**live, "version_id": "wfv_live", "draft_version_id": vid}), encoding="utf-8"
    )
    info = ok(_gen(work, "--note", "Đã publish"))
    page = (work / "plan.html").read_text(encoding="utf-8")
    assert (info["status"], info["next"]) == ("published", "done")
    assert "bản 9.9.0" in page and "Đã chạy thật" in page and _next_text(page) == ""
    assert 'aria-current="step"' not in page and len(re.findall('<li class="done">', page)) == 5
    # a question the brief still has cannot turn a live version back into an unclear plan
    (work / "brief.json").write_text(json.dumps(ASKING), encoding="utf-8")
    info = ok(_gen(work))
    assert (info["next"], info["open_questions"]) == ("done", 0)
    assert 'data-qid="Q-1"' not in (work / "plan.html").read_text(encoding="utf-8")
    # the draft is rewritten: a new change, which the published draft's runs say nothing about
    info = _round(work, BRIEF)
    assert (info["status"], info["next"]) == ("ready", "prompt")
