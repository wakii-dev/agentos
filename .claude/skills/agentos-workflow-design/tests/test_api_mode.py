"""The skill from ANY folder, through the API only (spec agentos-process-design-skill R-14…R-16).

The scripts run with their working folder in pytest's tmp dir (not the repo), against a fake
``agentos_api.py`` (``AGENTOS_API_SCRIPT``) that behaves like the real API where it matters.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parent.parent
SCRIPTS = SKILL / "scripts"
FAKE = SKILL / "tests" / "fixtures" / "fake_agentos_api.py"


def run(cwd: Path, script: str, *args: str, stdin: str | None = None):
    env = {**os.environ, "AGENTOS_API_SCRIPT": str(FAKE)}
    return subprocess.run(
        [sys.executable, "-I", str(SCRIPTS / script), *args],
        cwd=cwd,
        env=env,
        input=stdin,
        capture_output=True,
        text=True,
        timeout=120,
    )


def ok(res) -> dict:
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout.strip().splitlines()[-1])


BRIEF = {
    "slug": "test-change",
    "request": "Thêm bước tra cổng thuế trước khi kết luận.",
    "wf_id": "wf_target",
    "base": "keep",
    "outcomes": [
        {
            "code": "ok",
            "text": "Đã xuất hoá đơn",
            "test_inputs": {"issue_key": "OK:ok"},
            "expect": "s02_facts.conclusion",
        }
    ],
    "steps": [
        {
            "id": "s02_facts",
            "title": "Dữ kiện (sửa)",
            "kind": "skill",
            "copy_from": "wf_target.s02_facts",
        }
    ],
}


@pytest.fixture
def work(tmp_path):
    assert not (tmp_path / "services").exists()  # not a repo checkout
    res = run(
        tmp_path,
        "collect.py",
        "--work",
        "w",
        "--wf-id",
        "wf_target",
        "--q",
        "kiểm tra hoá đơn điện tử",
        "--models",
        "3",
    )
    info = ok(res)
    assert info["target_exists"] is True and info["tenant"] == "tnt"
    assert info["models"] == ["wf_model"]  # ranked by words, target left out, 0-score dropped
    w = tmp_path / "w"
    assert {p.name for p in (w / "sources").iterdir()} == {"wf_target.json", "wf_model.json"}
    return w


def _round(w: Path, brief: dict, *extra: str) -> dict:
    (w / "brief.json").write_text(json.dumps(brief, ensure_ascii=False), encoding="utf-8")
    cwd = w.parent
    ok(
        run(
            cwd,
            "draft_pack.py",
            "--api",
            str(w),
            "--brief",
            str(w / "brief.json"),
            "--out",
            str(w / "pack.json"),
        )
    )
    ok(
        run(
            cwd,
            "check_api.py",
            "--work",
            str(w),
            "--brief",
            str(w / "brief.json"),
            "--draft",
            str(w / "pack.json"),
        )
    )
    return ok(
        run(
            cwd,
            "gen_plan.py",
            "--work",
            str(w),
            "--brief",
            str(w / "brief.json"),
            "--draft",
            str(w / "pack.json"),
            *extra,
        )
    )


def _next_text(page: str) -> str:
    import html

    m = re.search(r'<textarea id="next-text" readonly rows="16">(.*?)</textarea>', page, re.S)
    return html.unescape(m.group(1)) if m else ""


def test_ready_plan_ends_with_a_prompt_for_the_agent(work):
    info = _round(work, BRIEF)
    assert (info["status"], info["next"]) == ("ready", "prompt")
    page = Path(info["plan"]).read_text(encoding="utf-8")
    assert "{{" not in page and 'data-status="ready"' in page
    text = _next_text(page)
    assert "source-edits" in text and "wf_target.tnt" in text and "dry_run=true" in text
    assert "s02_facts" in text  # the dry run's diff is named
    assert "publish=false" in text and "check_runs.py" in text  # draft first, then test runs
    assert "/publish --query version_id=" in text
    check = json.loads((work / "check.json").read_text(encoding="utf-8"))
    assert check["mode"] == "api" and check["gaps"] == []


def test_a_missing_tool_ends_with_a_message_to_the_platform_team(work):
    brief = json.loads(json.dumps(BRIEF))
    brief["steps"].append(
        {
            "id": "s03_tax",
            "title": "Tra cổng thuế",
            "kind": "need",
            "after": "s02_facts",
            "need": {
                "kind": "capability",
                "owner": "mcp_team",
                "text": "Chưa có tool aegis đọc cổng thuế.",
            },
        }
    )
    brief["steps"].append(
        {
            "id": "s04_data",
            "title": "Bảng mã lỗi",
            "kind": "need",
            "need": {"kind": "data", "owner": "data_owner", "text": "Chưa có bảng mã lỗi hoá đơn."},
        }
    )
    info = _round(work, brief)
    assert (info["status"], info["next"]) == ("wait_capability", "team")
    assert info["platform_orders"] == 1 and info["chain_tasks"] == 1
    text = _next_text(Path(info["plan"]).read_text(encoding="utf-8"))
    assert text.startswith("Gửi Team aegis (MCP):") and "cổng thuế" in text
    sent, _, chain = text.partition("(Không gửi")
    assert "bảng mã lỗi" not in sent and "bảng mã lỗi" in chain  # chain work is not sent


def test_open_questions_end_with_the_answers_block_then_the_loop_closes(work):
    brief = {
        **BRIEF,
        "questions": [{"id": "Q-1", "text": "Link hay tệp?", "options": ["Link", "Tệp"]}],
    }
    info = _round(work, brief)
    assert (info["status"], info["next"]) == ("clarify", "answers")
    pasted = "- Q-1: Tệp\nAGENTOS-ANSWERS " + json.dumps(
        {"slug": "test-change", "round": 1, "answers": {"Q-1": "Tệp"}}
    )
    ok(
        run(
            work.parent,
            "apply_answers.py",
            "--brief",
            str(work / "brief.json"),
            "--spec",
            info["plan"],
            "--answers",
            "-",
            stdin=pasted,
        )
    )
    again = json.loads((work / "brief.json").read_text(encoding="utf-8"))
    info2 = _round(work, again)
    assert info2["next"] == "prompt" and "Q-1: Tệp" in _next_text(
        Path(info2["plan"]).read_text(encoding="utf-8")
    )


def test_the_server_refusing_the_draft_is_an_order_with_its_reason(work):
    brief = json.loads(json.dumps(BRIEF))
    brief["steps"].append(
        {"id": "s05_x", "title": "X", "kind": "skill", "copy_from": "wf_target.s01_read"}
    )
    (work / "brief.json").write_text(json.dumps(brief), encoding="utf-8")
    ok(
        run(
            work.parent,
            "draft_pack.py",
            "--api",
            str(work),
            "--brief",
            str(work / "brief.json"),
            "--out",
            str(work / "pack.json"),
        )
    )
    pack = json.loads((work / "pack.json").read_text(encoding="utf-8"))
    wf = next(w for w in pack["workflows"] if w["id"] == "wf_target")
    next(s for s in wf["definition"]["steps"] if s["id"] == "s05_x")["skill_ref"] = {
        "skill_id": "not_in_library",
        "version": "1.0.0",
    }
    (work / "pack.json").write_text(json.dumps(pack), encoding="utf-8")
    info = ok(
        run(
            work.parent,
            "check_api.py",
            "--work",
            str(work),
            "--brief",
            str(work / "brief.json"),
            "--draft",
            str(work / "pack.json"),
        )
    )
    assert info["dry_run"] == "refused"
    gap = json.loads((work / "check.json").read_text(encoding="utf-8"))["gaps"][0]
    assert gap["owner"] == "agentos" and "not in the tenant library" in gap["evidence"]


def test_a_workflow_not_on_ci_becomes_a_create_order(tmp_path):
    info = ok(run(tmp_path, "collect.py", "--work", "w", "--wf-id", "wf_new", "--q", "hoá đơn"))
    assert info["target_exists"] is False


def test_the_draft_keeps_the_frozen_keys_of_the_running_source(work):
    (work / "brief.json").write_text(json.dumps(BRIEF), encoding="utf-8")
    ok(
        run(
            work.parent,
            "draft_pack.py",
            "--api",
            str(work),
            "--brief",
            str(work / "brief.json"),
            "--out",
            str(work / "pack.json"),
        )
    )
    pack = json.loads((work / "pack.json").read_text(encoding="utf-8"))
    d = next(w for w in pack["workflows"] if w["id"] == "wf_target")["definition"]
    assert d["workflow_id"] == "wf_target.tnt" and d["_pack_ref"]["pack_id"] == "pack-x"


def test_no_agentos_api_script_is_a_clear_error(tmp_path):
    env = {k: v for k, v in os.environ.items() if k != "AGENTOS_API_SCRIPT"}
    res = subprocess.run(
        [sys.executable, "-I", str(SCRIPTS / "collect.py"), "--work", "w"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    if (SKILL.parent / "agentos-api").is_dir():
        pytest.skip("agentos-api is installed next to the skill here (the repo layout)")
    assert res.returncode == 4 and "agentos-api skill is not installed" in res.stderr


def _flow_data(page: str) -> list[dict]:
    m = re.search(r'<script type="application/json" id="flow-data">(.*?)</script>', page, re.S)
    return json.loads(m.group(1))


def test_the_plan_draws_the_flow_as_a_node_graph_from_the_dependencies(work):
    brief = json.loads(json.dumps(BRIEF))
    brief["steps"].append(
        {
            "id": "s03_tax",
            "title": "Tra cổng thuế",
            "kind": "need",
            "after": "s02_facts",
            "depends_on": ["s02_facts"],
            "need": {
                "kind": "capability",
                "owner": "mcp_team",
                "text": "Chưa có tool đọc cổng thuế.",
            },
        }
    )
    page = Path(_round(work, brief)["plan"]).read_text(encoding="utf-8")
    main = _flow_data(page)[0]
    by_title = {n["title"]: n for n in main["nodes"]}
    assert by_title["Tra cổng thuế"]["status"] == "need"
    assert by_title["Tra cổng thuế"]["owner"] == "mcp_team"
    assert by_title["Dữ kiện (sửa)"]["status"] == "new"
    ids = {n["title"]: n["id"] for n in main["nodes"]}
    edges = {(e["from"], e["to"]) for e in main["edges"]}
    assert (ids["Dữ kiện (sửa)"], ids["Tra cổng thuế"]) in edges  # from depends_on
    assert '<div class="team platform"><h3>Team aegis' in page  # who does what, by team


def test_flow_data_cannot_close_its_script_or_read_as_a_slot(work):
    brief = {**BRIEF, "request": "</script><b>x</b> {{NEXT}}"}
    brief["steps"] = [{**BRIEF["steps"][0], "title": "</script>{{TITLE}}"}]
    page = Path(_round(work, brief)["plan"]).read_text(encoding="utf-8")
    assert _flow_data(page)[0]["nodes"][1]["title"] == "</script>{{TITLE}}"
    assert page.count("</script>") == page.count("<script")


def test_a_step_to_order_points_to_where_it_goes_in():
    sys.path.insert(0, str(SCRIPTS))
    from _plan_graph import graph

    steps = [
        {"id": "a", "title": "A", "kind": "kept", "depends_on": [], "_def": {"skill_ref": {}}},
        {
            "id": "x",
            "title": "X",
            "kind": "need",
            "depends_on": ["a"],
            "need": {"owner": "mcp_team", "text": "t"},
        },
        {"id": "b", "title": "B", "kind": "kept", "depends_on": ["a"], "_def": {"skill_ref": {}}},
    ]
    g = graph(steps, None)
    planned = [e for e in g["edges"] if e.get("planned")]
    assert [(e["from"], e["to"]) for e in planned] == [("n1", "n2")]
    assert g["nodes"][1]["kicker"] == "Cần đặt hàng"


def test_only_arrows_that_say_something_about_order_are_drawn():
    sys.path.insert(0, str(SCRIPTS))
    from _plan_graph import graph

    def step(i, deps, skill):
        return {
            "id": i,
            "title": i,
            "kind": "kept",
            "depends_on": deps,
            "_def": {"skill_ref": {"skill_id": skill}},
        }

    # a → b → c and c also reads a: a → c says nothing more about order
    steps = [step("a", [], "x1"), step("b", ["a"], "workflow_handoff"), step("c", ["a", "b"], "x2")]
    g = graph(steps, None)
    assert {(e["from"], e["to"]) for e in g["edges"]} == {("n0", "n1"), ("n1", "n2")}


def test_a_sub_process_folds_branches_that_start_together():
    sys.path.insert(0, str(SCRIPTS))
    from _plan_graph import _merge_parallel

    def node(i, role):
        return {
            "id": i,
            "role": role,
            "status": "kept",
            "title": i,
            "kicker": "k",
            "steps": [{"id": i, "title": i, "guard": ""}],
        }

    nodes = [
        node("a", "system"),
        node("b", "ops"),
        node("c", "system"),
        node("x", "need"),
        node("d", "ops"),
    ]
    edges = {
        (s, t): {"from": s, "to": t, "guard": ""}
        for s, t in [("a", "b"), ("a", "c"), ("a", "x"), ("b", "d"), ("c", "d")]
    }
    out, merged = _merge_parallel(nodes, edges)
    assert [n["id"] for n in out] == ["a", "b", "x", "d"]  # b and c fold; x (to order) stays
    assert out[1]["title"] == "2 nhánh chạy cùng lúc" and len(out[1]["steps"]) == 2
    assert set(merged) == {("a", "b"), ("a", "x"), ("b", "d")}


def test_an_edit_says_what_changes_against_the_running_version(work):
    brief = json.loads(json.dumps(BRIEF))
    brief["steps"].append(
        {
            "id": "s03_tax",
            "title": "Tra cổng thuế",
            "kind": "need",
            "after": "s02_facts",
            "need": {"kind": "capability", "owner": "mcp_team", "text": "Chưa có tool."},
        }
    )
    page = Path(_round(work, brief)["plan"]).read_text(encoding="utf-8")
    changes = page[page.index('id="h-changes"') : page.index('id="flow"')]
    assert "<b>Sửa quy trình đang chạy</b>" in changes and "1.2.0" in changes
    assert "Giữ nguyên 1 bước" in changes  # s01_read
    sua = changes[changes.index(">Sửa<") : changes.index("</li>", changes.index(">Sửa<"))]
    assert "«Dữ kiện (sửa)»" in sua
    assert "Chèn nhưng còn phải đặt hàng</span> «Tra cổng thuế»" in changes
    assert ">Thêm<" not in changes and ">Bỏ<" not in changes


def test_scripts_print_vietnamese_through_an_ansi_pipe(tmp_path):
    # A Windows pipe uses the ANSI code page; forced here with PYTHONIOENCODING so the
    # check runs on any OS. Without _stdio the Vietnamese help text raises UnicodeEncodeError.
    import os
    import subprocess
    import sys
    from pathlib import Path
    scripts = Path(__file__).resolve().parent.parent / "scripts"
    for name in ("gen_plan.py", "apply_answers.py", "collect.py", "check_api.py",
                 "check_runs.py", "compare_runs.py", "draft_pack.py", "gen_spec.py",
                 "similar.py"):
        assert "import _stdio" in (scripts / name).read_text(encoding="utf-8"), name
    probe = tmp_path / "probe.py"
    probe.write_text(f"import sys; sys.path.insert(0, {str(scripts)!r}); import _stdio; "
                     "print('Hồ sơ khám sức khỏe')", encoding="utf-8")
    done = subprocess.run([sys.executable, str(probe)], capture_output=True,
                          env={**os.environ, "PYTHONIOENCODING": "cp1252"})
    assert done.returncode == 0, done.stderr
    assert done.stdout.decode("utf-8").strip() == "Hồ sơ khám sức khỏe"
