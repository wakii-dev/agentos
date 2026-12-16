"""Repo-mode tests of agentos-workflow-design: the live catalog (R-7, R-12), questions on the
page (R-10, R-11) and the overall status (R-13). Split out of test_process_design.py.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import _spec_catalog  # noqa: E402
import _spec_questions  # noqa: E402
import _spec_view  # noqa: E402
import draft_pack  # noqa: E402
from _common import READINESS, REPO, _wf, run  # noqa: E402

# ── live catalog (R-7, R-12) ─────────────────────────────────────────────────


def _catalog(tenant="fptshop", env="ci", jira=True, blocked=False) -> dict:
    systems = [
        {
            "server_key": "jira",
            "tenant_status": "connected" if jira else "not_in_tenant",
            "reachable": jira,
            "your_credential": "ok",
            "endpoint_status": "none",
        }
    ]
    skill = {
        "library_id": "mcp_x_read",
        "usable": not blocked,
        "blockers": [
            {"code": "tool_missing", "owner": "mcp_team", "message": "Hệ thống chưa có công cụ."}
        ]
        if blocked
        else [],
    }
    return {
        "tenant_id": tenant,
        "environment": env,
        "systems": systems,
        "categories": [{"category": "ingest", "label": "Thu thập", "skills": [skill]}],
    }


def _gap(subject, layer="tool", status="unknown"):
    return {
        "layer": layer,
        "status": status,
        "owner": "mcp_team",
        "step": "s1",
        "subject": subject,
        "evidence": "e",
        "fix_hint": "f",
    }


@pytest.mark.parametrize(
    "subject",
    [
        "jira.jira_get_issue verified_against",
        "mcp_endpoints[jira,ci]",
        "mcp_servers[fptshop,jira]",
        "mcp_credentials[fptshop,jira]",
    ],
)
def test_the_catalog_closes_a_tool_gap_only_on_certain_evidence(subject):
    assert _spec_catalog.resolves(_gap(subject), _catalog(), "ci")
    assert not _spec_catalog.resolves(_gap(subject), _catalog(jira=False), "ci")


def test_tenant_facts_need_the_same_tenant_and_other_layers_are_never_touched():
    other = _catalog(tenant="long_chau")
    assert _spec_catalog.resolves(_gap("jira.jira_get_issue verified_against"), other, "ci")
    assert not _spec_catalog.resolves(_gap("mcp_servers[fptshop,jira]"), other, "ci")
    assert not _spec_catalog.resolves(_gap("mcp_credentials[fptshop,jira]"), other, "ci")
    assert not _spec_catalog.resolves(_gap("mcp_endpoints[jira,uat]"), _catalog(), "ci")
    assert not _spec_catalog.resolves(_gap("ams_confirmers", layer="table"), _catalog(), "ci")
    rep, resolved, note = _spec_catalog.apply(
        {"gaps": [_gap("mcp_servers[fptshop,jira]")]}, other, tenants=["fptshop"], environment="ci"
    )
    assert resolved == [] and "long_chau" in note


def test_a_skill_the_catalog_says_is_blocked_becomes_an_order_for_its_owner():
    gaps = _spec_catalog.blocker_gaps(["mcp_x_read"], _catalog(blocked=True), ["fptshop"])
    assert [(g["owner"], g["subject"]) for g in gaps] == [("mcp_team", "mcp_x_read: tool_missing")]
    assert _spec_catalog.blocker_gaps(["mcp_x_read"], _catalog(blocked=True), ["long_chau"]) == []


# ── questions on the page (R-10, R-11) ───────────────────────────────────────


def test_questions_have_stable_ids_and_answers_close_them(repo, brief):
    unknown = [_gap("mcp_endpoints[jira,ci]")]
    brief["questions"] = [
        {
            "id": "Q-1",
            "text": "Đính kèm ticket là link hay tệp?",
            "options": ["Link", "Tệp"],
            "default": "Link",
        }
    ]
    brief.update(base="keep", trigger={"kind": "handoff"})
    qs = _spec_questions.collect(
        brief, unknown=unknown, related=["docs/specs/x.html"], shipped_triggers=["chat"]
    )
    ids = [q["id"] for q in qs]
    assert ids == ["Q-1", "AUTO-SPEC", "AUTO-TRIGGER", _spec_questions.gap_id(unknown[0])]
    assert ids == [
        q["id"]
        for q in _spec_questions.collect(
            brief, unknown=unknown, related=["docs/specs/x.html"], shipped_triggers=["chat"]
        )
    ]
    assert _spec_questions.open_count(qs) == 4
    brief["answers"] = {"Q-1": "Tệp", "AUTO-SPEC": "Mở rộng docs/specs/x.html"}
    qs = _spec_questions.collect(
        brief, unknown=unknown, related=["docs/specs/x.html"], shipped_triggers=["chat"]
    )
    assert _spec_questions.open_count(qs) == 2
    html = _spec_questions.section(qs)
    assert "<b>Tệp</b>" in html and 'data-qid="Q-1"' not in html  # decided, not asked


def test_a_keep_redesign_keeps_the_shipped_trigger_and_asks_instead_of_a_gap(repo, brief):
    brief.update(base="keep", inputs=[], trigger={"kind": "handoff"})
    brief["steps"] = [s for s in brief["steps"] if s["kind"] == "need"]
    wf = _wf(draft_pack.build_pack(repo, brief), "wf_ams_sr_22_3")
    assert wf["triggers"] == repo.workflows["wf_ams_sr_22_3"]["triggers"]
    assert not any("Trigger" in g["text"] for g in wf.get("declared_gaps") or [])


def _round(tmp_path, brief_path, name="spec-r1.html", extra=()):
    out = tmp_path / name
    res = run(
        "gen_spec.py",
        "--repo",
        str(REPO),
        "--brief",
        str(brief_path),
        "--readiness",
        str(READINESS),
        "--out-spec",
        str(out),
        *extra,
    )
    assert res.returncode == 0, res.stderr
    return out, json.loads(res.stdout.strip().splitlines()[-1])


def test_the_clarify_loop_answers_on_the_page_then_apply_then_next_round(tmp_path, brief):
    brief["questions"] = [{"id": "Q-1", "text": "Link hay tệp?", "options": ["Link", "Tệp"]}]
    path = tmp_path / "brief.json"
    path.write_text(json.dumps(brief, ensure_ascii=False), encoding="utf-8")
    spec, info = _round(tmp_path, path)
    html = spec.read_text(encoding="utf-8")
    assert info["phase"] == "clarify" and info["open_questions"] >= 1
    assert 'id="answers"' in html and "AGENTOS-ANSWERS" in html and ".summary" in html
    asked = [q["id"] for q in _spec_questions.page_questions(html)]
    assert "Q-1" in asked
    pasted = tmp_path / "pasted.txt"
    answers = {qid: "Đã có, chạy được trên CI" for qid in asked if qid.startswith("GAP-")}
    answers.update({"Q-1": "Tệp", "AUTO-SPEC": "Dùng spec riêng"})
    pasted.write_text(
        "cảm ơn, đây:\n- Q-1: Tệp\nAGENTOS-ANSWERS "
        + json.dumps({"slug": brief["slug"], "round": 1, "answers": answers}, ensure_ascii=False),
        encoding="utf-8",
    )
    res = run(
        "apply_answers.py", "--brief", str(path), "--spec", str(spec), "--answers", str(pasted)
    )
    assert res.returncode == 0, res.stderr
    assert json.loads(path.read_text(encoding="utf-8"))["answers"]["Q-1"] == "Tệp"
    spec2, info2 = _round(tmp_path, path, "spec-r2.html", ("--round", "2"))
    assert info2["open_questions"] == 0 and info2["phase"] == "ready_for_approval"
    assert info["status"] == "clarify" and info2["status"] != "clarify"
    html2 = spec2.read_text(encoding="utf-8")
    assert "approve spec " + brief["slug"] in html2 and "<b>Tệp</b>" in html2


def test_apply_answers_refuses_another_slug_and_unasked_questions(tmp_path, brief):
    path = tmp_path / "brief.json"
    path.write_text(json.dumps(brief, ensure_ascii=False), encoding="utf-8")
    spec, _ = _round(tmp_path, path)
    for doc in (
        {"slug": "other", "answers": {}},
        {"slug": brief["slug"], "answers": {"Q-99": "x"}},
    ):
        pasted = tmp_path / "p.txt"
        pasted.write_text("AGENTOS-ANSWERS " + json.dumps(doc), encoding="utf-8")
        res = run(
            "apply_answers.py", "--brief", str(path), "--spec", str(spec), "--answers", str(pasted)
        )
        assert res.returncode == 4
    (tmp_path / "none.txt").write_text("không có khối", encoding="utf-8")
    assert (
        run(
            "apply_answers.py",
            "--brief",
            str(path),
            "--spec",
            str(spec),
            "--answers",
            str(tmp_path / "none.txt"),
        ).returncode
        == 4
    )


def test_question_text_cannot_break_out_of_the_page(tmp_path, brief):
    brief["questions"] = [{"id": "Q-1", "text": "</script><script>alert(1)</script>"}]
    path = tmp_path / "brief.json"
    path.write_text(json.dumps(brief), encoding="utf-8")
    spec, _ = _round(tmp_path, path)
    html = spec.read_text(encoding="utf-8")
    assert "<script>alert(1)" not in html
    assert _spec_questions.page_questions(html)[0]["text"].startswith("</script>")


# ── overall status (R-13) ────────────────────────────────────────────────────


def _miss(owner):
    return {"owner": owner, "status": "missing"}


@pytest.mark.parametrize(
    ("questions", "gaps", "status", "chips"),
    [
        (2, [_miss("mcp_team"), _miss("data_owner")], "clarify", ["wait_capability", "wait_data"]),
        (0, [_miss("agentos"), _miss("business")], "wait_capability", ["wait_decision"]),
        (0, [_miss("admin"), _miss("user")], "wait_data", []),
        (0, [_miss("builder")], "wait_decision", []),
        (0, [], "ready", []),
    ],
)
def test_the_status_is_the_first_that_holds_and_the_rest_are_chips(questions, gaps, status, chips):
    states = _spec_view.verdict(questions, gaps)
    assert states[0][0] == status and [c for c, _, _ in states[1:]] == chips
    html = _spec_view.status_html(states, "x")
    assert f'data-status="{status}"' in html
    assert ("approve spec x" in html) is (status == "ready")


def test_the_status_counts_only_new_missing_gaps_and_open_questions():
    states = _spec_view.verdict(0, [_miss("mcp_team"), _miss("mcp_team"), _miss("agentos")])
    assert states == [("wait_capability", "Đợi thêm skill/tool", 3)]
