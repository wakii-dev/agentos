"""Review #3320 (P1 and P2 findings) of the skill, each as a test against the fake API.

Run from pytest's tmp dir, not the repo: what a chain team's machine looks like.
"""

from __future__ import annotations

import html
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
sys.path.insert(0, str(SCRIPTS))
import _spec_questions  # noqa: E402
import check_runs  # noqa: E402
from _repo import BriefError, validate_brief  # noqa: E402
from _spec_common import redact  # noqa: E402

OWNER = "boss.user"  # the account the fake API names in a refusal


def run(cwd: Path, script: str, *args: str, env: dict | None = None):
    return subprocess.run(
        [sys.executable, "-I", str(SCRIPTS / script), *args],
        cwd=cwd,
        env={**os.environ, "AGENTOS_API_SCRIPT": str(FAKE), **(env or {})},
        capture_output=True,
        text=True,
        timeout=120,
    )


def ok(res) -> dict:
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout.strip().splitlines()[-1])


def collect(cwd: Path, *extra: str, env: dict | None = None):
    return run(
        cwd, "collect.py", "--work", "w", "--wf-id", "wf_target", "--q",
        "kiểm tra hoá đơn điện tử", *extra, env=env,
    )  # fmt: skip


BRIEF = {
    "slug": "review-3320",
    "request": "Thêm bước trưởng vùng duyệt; liên hệ lead@fpt.com hoặc 0912345678.",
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
APPROVAL = {
    "id": "s03_lead",
    "title": "Trưởng vùng duyệt",
    "kind": "approval",
    "approver_role": "region_lead",
    "after": "s02_facts",
}


def _scripts(w: Path, brief: dict, env: dict | None = None) -> tuple[dict, str]:
    """draft → check → plan; ``(gen_plan's answer, the page)``."""
    (w / "brief.json").write_text(json.dumps(brief, ensure_ascii=False), encoding="utf-8")
    files = ("--brief", str(w / "brief.json"))
    ok(run(w.parent, "draft_pack.py", "--api", str(w), *files, "--out", str(w / "pack.json")))
    draft = ("--draft", str(w / "pack.json"))
    ok(run(w.parent, "check_api.py", "--work", str(w), *files, *draft, env=env))
    info = ok(run(w.parent, "gen_plan.py", "--work", str(w), *files, *draft))
    return info, Path(info["plan"]).read_text(encoding="utf-8")


def _next(page: str) -> str:
    m = re.search(r'<textarea id="next-text" readonly rows="16">(.*?)</textarea>', page, re.S)
    return html.unescape(m.group(1)) if m else ""


@pytest.fixture
def work(tmp_path):
    ok(collect(tmp_path))
    return tmp_path / "w"


# ---- P1-1, P1-2: a dry run that was not accepted is not always an order to AgentOS


def test_a_missing_right_is_work_of_the_chains_admin_and_names_no_account(work):
    info, page = _scripts(work, BRIEF, env={"FAKE_EDIT_ERROR": "403"})
    gap = json.loads((work / "check.json").read_text(encoding="utf-8"))["gaps"][0]
    assert (gap["owner"], gap["layer"]) == ("admin", "governance")
    assert "workflow.publish" in gap["evidence"]
    dry = json.loads((work / "dryrun.json").read_text(encoding="utf-8"))
    assert (dry["status"], dry["reason"], dry["http_status"]) == ("refused", "permission", 403)
    assert (info["status"], info["platform_orders"], info["chain_tasks"]) == ("wait_data", 0, 1)
    assert info["next"] != "team"  # no message to the AgentOS team
    for text in (page, (work / "check.json").read_text(), (work / "dryrun.json").read_text()):
        assert OWNER not in text
    assert "việc phía chuỗi" in page


@pytest.mark.parametrize(("code", "reason"), [("3", "sign_in"), ("2", "gate")])
def test_a_sign_in_or_gate_failure_is_work_of_the_person_running(work, code, reason):
    info, page = _scripts(work, BRIEF, env={"FAKE_EDIT_EXIT": code})
    gap = json.loads((work / "check.json").read_text(encoding="utf-8"))["gaps"][0]
    assert (gap["owner"], gap["layer"]) == ("user", "env")
    dry = json.loads((work / "dryrun.json").read_text(encoding="utf-8"))
    assert dry["reason"] == reason and info["platform_orders"] == 0
    assert OWNER not in page


def test_a_draft_the_server_refuses_is_still_an_order_with_its_reason(work):
    brief = {
        **BRIEF,
        "steps": [{"id": "s02_facts", "title": "Lạ", "kind": "skill", "skill_id": "column_derive"}],
    }
    (work / "brief.json").write_text(json.dumps(brief, ensure_ascii=False), encoding="utf-8")
    files = ("--brief", str(work / "brief.json"), "--draft", str(work / "pack.json"))
    ok(run(work.parent, "draft_pack.py", "--api", str(work), *files[:2], "--out", files[3]))
    env = {"FAKE_EDIT_ERROR": "422"}
    ok(run(work.parent, "check_api.py", "--work", str(work), *files, env=env))
    gap = json.loads((work / "check.json").read_text(encoding="utf-8"))["gaps"][0]
    assert gap["owner"] == "agentos" and "HTTP 422" in gap["evidence"]


# ---- P2-7: the dry run never relies on the server's default (publish: true)


def test_the_edit_dry_run_sends_publish_false(work):
    _, page = _scripts(work, BRIEF)
    sent = json.loads((work.parent / ".fake-agentos-edits.json").read_text())
    assert sent and all(b["dry_run"] is True and b["publish"] is False for b in sent)
    assert "dry_run=true, publish=false" in _next(page)


# ---- P1-3, P2-8, P2-10: what cannot be read is said, and does not stop the collection


@pytest.mark.parametrize("status", ["409", "403"])
def test_an_unreadable_model_does_not_stop_the_collection(tmp_path, status):
    info = ok(collect(tmp_path, env={"FAKE_UNREAD": f"wf_model:{status}"}))
    assert info["target_exists"] is True and info["models"] == []
    assert list(info["unread"]) == ["wf_model"]
    meta = json.loads((tmp_path / "w" / "collect.json").read_text(encoding="utf-8"))
    assert meta["unread"]["wf_model"]["http_status"] == int(status)
    assert OWNER not in json.dumps(meta, ensure_ascii=False)
    assert not (tmp_path / "w" / "sources" / "wf_model.json").exists()


def test_an_unreadable_target_is_named_when_the_draft_is_built(tmp_path):
    info = ok(collect(tmp_path, env={"FAKE_UNREAD": "wf_target:409"}))
    assert info["target_exists"] is False and "wf_target" in info["unread"]
    w = tmp_path / "w"
    (w / "brief.json").write_text(json.dumps(BRIEF, ensure_ascii=False), encoding="utf-8")
    res = run(
        tmp_path, "draft_pack.py", "--api", str(w), "--brief", str(w / "brief.json"),
        "--out", str(w / "pack.json"),
    )  # fmt: skip
    assert res.returncode == 4 and "cannot be read" in res.stderr and "chưa xuất bản" in res.stderr


def test_a_server_fault_still_stops_the_collection(tmp_path):
    res = collect(tmp_path, env={"FAKE_UNREAD": "wf_model:500"})
    assert res.returncode == 4 and not (tmp_path / "w" / "collect.json").exists()


def test_a_listed_id_without_tenant_suffix_is_read_under_that_id(tmp_path):
    info = ok(collect(tmp_path, env={"FAKE_DOTTED": "1"}))
    assert "shop.invoice.v1" in info["models"]
    assert (tmp_path / "w" / "sources" / "shop.invoice.v1.json").is_file()
    w = tmp_path / "w"  # and a step of it can be copied (the id carries dots)
    brief = {
        **BRIEF,
        "steps": [
            {
                "id": "s03_again",
                "title": "Đọc lại",
                "kind": "skill",
                "copy_from": "shop.invoice.v1.s01_read",
                "after": "s02_facts",
                "depends_on": ["s02_facts"],
            }
        ],
    }
    info, _ = _scripts(w, brief)
    steps = json.loads((w / "pack.json").read_text(encoding="utf-8"))["workflows"]
    assert "s03_again" in [s["id"] for s in steps[-1]["definition"]["steps"]]


def test_an_unreadable_sub_process_says_why_on_the_page():
    import _spec_flow
    from _repo import Repo

    repo = Repo(root=Path("."), tables_known=False, unread={"wf_mail_send": "chưa xuất bản"})
    repo.skills["workflow_handoff"] = {"skill_id": "workflow_handoff"}
    step = {
        "id": "s05_mail",
        "title": "Gửi mail",
        "kind": "kept",
        "skill_ref": {"skill_id": "workflow_handoff"},
        "params": {"target_workflow": "wf_mail_send"},
    }
    page = _spec_flow.flows_html([{**step, "_def": step}], repo)
    assert "không đọc được (chưa xuất bản)" in page and "pack của repo" not in page


# ---- P2-13: the account that checks or runs is the one that collected


def test_another_account_is_refused_before_the_dry_run(work):
    (work / "brief.json").write_text(json.dumps(BRIEF, ensure_ascii=False), encoding="utf-8")
    files = ("--brief", str(work / "brief.json"), "--draft", str(work / "pack.json"))
    ok(run(work.parent, "draft_pack.py", "--api", str(work), *files[:2], "--out", files[3]))
    res = run(
        work.parent, "check_api.py", "--work", str(work), *files, env={"FAKE_ACCOUNT": "factory.admin"}
    )  # fmt: skip
    assert res.returncode == 4 and "another account" in res.stderr
    assert not (work.parent / ".fake-agentos-edits.json").exists()  # nothing was sent
    meta = json.loads((work / "collect.json").read_text(encoding="utf-8"))
    assert "tnt.operator" not in json.dumps(meta) and len(meta["account"]["id"]) == 12


# ---- P1-4: every conclusion has a step that produces it; a rejection can be tested


def test_a_conclusion_whose_place_is_not_in_the_draft_is_asked(work):
    brief = {**BRIEF, "outcomes": [{**BRIEF["outcomes"][0], "expect": "s09_gone.conclusion"}]}
    info, page = _scripts(work, brief)
    assert info["status"] == "clarify" and 'data-qid="AUTO-OUTCOME-ok"' in page


def test_a_new_approval_asks_what_a_rejection_gives_until_an_outcome_says(work):
    info, page = _scripts(work, {**BRIEF, "steps": [*BRIEF["steps"], APPROVAL]})
    assert 'data-qid="AUTO-REJECT-s03_lead"' in page and info["status"] == "clarify"
    rejected = {"code": "rejected", "text": "Trưởng vùng từ chối", "ends": "rejected"}
    brief = {
        **BRIEF,
        "steps": [*BRIEF["steps"], APPROVAL],
        "outcomes": [*BRIEF["outcomes"], rejected],
    }
    info, page = _scripts(work, brief)
    assert "AUTO-REJECT-" not in page and "AUTO-OUTCOME-" not in page
    assert 'data-qid="AUTO-TEST-rejected"' in page  # only its inputs are asked
    assert "bị người duyệt từ chối" in page


def test_ends_rejected_without_an_approval_step_is_asked():
    outcome = {"code": "rejected", "text": "Từ chối", "ends": "rejected"}
    assert "không có bước duyệt" in _spec_questions.unproduced(outcome, [{"id": "s01"}])
    assert _spec_questions.unproduced(outcome, [{"id": "s02", "type": "approval"}]) is None


def test_the_schema_takes_ends_rejected_and_nothing_else():
    base = {k: v for k, v in BRIEF.items()}
    ends = {"code": "no", "text": "Từ chối", "ends": "rejected"}
    validate_brief({**base, "outcomes": [ends]}, partial=True)
    with pytest.raises(BriefError):
        validate_brief({**base, "outcomes": [{**ends, "ends": "failed"}]}, partial=True)


def test_a_rejected_run_passes_the_case_of_a_rejection_and_only_that_case():
    case = {"outcome": "rejected", "inputs": {"k": "v"}, "expect": None, "ends": "rejected"}
    assert check_runs.missing(case) == []
    done = {"run_id": "r1", "status": "succeeded", "outcome": "rejected", "steps": []}
    row = check_runs.verdict(case, done)
    assert row["outcome_ok"] is True and row["conclusion"] == "rejected" and not row["error"]
    completed = check_runs.verdict(case, {**done, "outcome": "completed"})
    assert completed["outcome_ok"] is False and "mong đợi người duyệt từ chối" in completed["error"]
    waiting = check_runs.verdict(case, {**done, "status": "awaiting_approval", "outcome": None})
    assert waiting["outcome_ok"] is False and "từ chối phiếu trên Portal" in waiting["error"]
    other = {"outcome": "ok", "inputs": {}, "expect": "s02_facts.conclusion", "ends": None}
    refused = check_runs.verdict(other, done)  # an ordinary case is not passed by a rejection
    assert refused["outcome_ok"] is False


# ---- P1-5: a role nobody in the tenant uses is asked, never silently accepted


def test_an_approver_role_no_collected_workflow_uses_is_asked(work):
    info, page = _scripts(work, {**BRIEF, "steps": [*BRIEF["steps"], APPROVAL]})
    assert 'data-qid="AUTO-ROLE-s03_lead"' in page and "region_lead" in page
    known = _spec_questions.collect(
        {**BRIEF, "steps": [APPROVAL]},
        unknown=[],
        related=None,
        shipped_triggers=None,
        known_roles={"region_lead"},
    )
    assert not [q for q in known if q["id"].startswith("AUTO-ROLE-")]


# ---- P2-11, P2-12: what leaves the machine carries no local path and no personal data


def test_the_order_message_names_the_file_and_masks_personal_data(work):
    need = {
        "id": "s04_portal",
        "title": "Tra cổng thuế",
        "kind": "need",
        "after": "s02_facts",
        "need": {"kind": "capability", "owner": "agentos", "text": "Chưa có skill tra cổng thuế"},
    }
    info, page = _scripts(work, {**BRIEF, "steps": [*BRIEF["steps"], need]})
    assert info["next"] == "team"
    text = _next(page)
    assert "file plan.html gửi kèm" in text and str(work.parent) not in text
    assert "lead@fpt.com" not in page and "0912345678" not in page
    assert "[email]" in text and "[số đã che]" in text


def test_redact_keeps_ticket_and_process_codes():
    text = redact("VADS-6827, SR-17.1, bản 1.59.0, mã 123456, a.b@fpt.com, +84912345678")
    assert text == "VADS-6827, SR-17.1, bản 1.59.0, mã 123456, [email], [số đã che]"
