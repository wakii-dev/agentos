"""Factory Stage 3 — W5 "Hỗ trợ dữ liệu khách hàng & tiêm chủng" goldens, scored OFFLINE.

The B-golden runner drives the shared fake engine (``_golden_fake_engine``), which EXECUTES
the finished pack: compiled MCP steps on the real mock contract (default / named fixture
modes), the real ``keyed_reconcile`` op for the "2 mã KH cùng một KH?" check, the real guard
evaluator, approvals by realm users and the terminal status. All data is synthetic (mock
codes, masked profiles, no phone number). The real run on kind is the stage gate, not this.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.ai.eval.workflow_golden_data import PII_PATTERNS, load_golden
from services.tests._golden_fake_engine import (
    compile_workflows, load_pack_file, realm_roles, run_golden,
)

GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
PACK_FILE = "ams-w5-customer-vaccination-data.json"
TENANT = "long_chau"  # the pack is a tenant pack; ticket_agent_comments (SR-15.1) needs it
WORKFLOWS = ("wf_ams_sr_01_1", "wf_ams_sr_01_2", "wf_ams_sr_04_1", "wf_ams_sr_04_2",
             "wf_ams_sr_11_1", "wf_ams_sr_14_1", "wf_ams_sr_15_1", "wf_ams_sr_16_1",
             "wf_ams_sr_18_1", "wf_ams_sr_18_2", "wf_ams_sr_19_1")


@pytest.fixture(scope="module")
def workflows():
    return compile_workflows(load_pack_file(PACK_FILE))  # one tenant (long_chau) pack


def _steps(wf_id: str) -> dict[str, dict]:
    pack = load_pack_file(PACK_FILE)
    wf = next(w for w in pack["workflows"] if w["id"] == wf_id)
    return {s["id"]: s for s in wf["definition"]["steps"]}


def test_every_workflow_has_a_golden_and_a_broken_set():
    pack = load_pack_file(PACK_FILE)
    assert sorted(w["id"] for w in pack["workflows"]) == sorted(WORKFLOWS)
    for wf in pack["workflows"]:
        assert wf["golden"] == f"services/tests/fixtures/workflow_golden/{wf['id']}.jsonl"
        assert (GOLDEN / f"{wf['id']}_broken.jsonl").is_file()


@pytest.mark.parametrize("wf_id", WORKFLOWS)
def test_golden_is_synthetic_pii_clean_and_scripted_by_realm_approvers(wf_id):
    roles = realm_roles()
    step_role = {sid: s.get("approver_role") for sid, s in _steps(wf_id).items()}
    for name in (wf_id, f"{wf_id}_broken"):
        golden = load_golden(GOLDEN / f"{name}.jsonl")
        assert golden.config["synthetic"] is True and golden.config["workflow_id"] == wf_id
        assert not any(p.search(golden.path.read_text("utf-8")) for p in PII_PATTERNS)
        for case in golden.cases:
            for appr in case["approvals"]:
                user = golden.config["users"][appr["as_user"]]
                assert step_role[appr["step_id"]] in roles[user], (case["id"], appr)
    assert len(load_golden(GOLDEN / f"{wf_id}.jsonl").cases) >= 3


@pytest.mark.parametrize("wf_id", WORKFLOWS)
def test_golden_passes_and_the_broken_set_exits_non_zero(wf_id, workflows, tmp_path, monkeypatch):
    if wf_id == "wf_ams_sr_18_1":  # #3005: every code of the ticket must be read on an image, so the golden supplies the OCR text
        from services.tests._w5_sr181_doubles import doubles
        doubles(monkeypatch)
    code, scores, _ = run_golden(GOLDEN / f"{wf_id}.jsonl", tmp_path / "ok", workflows,
                                 tenant=TENANT)
    assert code == 0, json.dumps(scores["cases"], ensure_ascii=False)[:2000]
    metrics = scores["metrics"]
    assert metrics["decision_strict"] == 1.0 and metrics["evidence_rate"] == 1.0
    assert metrics["unapproved_writes"] == 0 and metrics["pii_hits"] == 0
    code, scores, _ = run_golden(GOLDEN / f"{wf_id}_broken.jsonl", tmp_path / "bad", workflows,
                                 tenant=TENANT)
    assert code == 1 and scores["metrics"]["decision_strict"] == 0.0


# SR-01.1 (#2724, 2.2.0): read-only, one RSA search by LP / TCQG code; its matched / mismatch / not_found / ambiguous /
# read_failed / need_info cases are golden cases, ``wf_ams_sr_01_1.jsonl`` (pinned by test_ams_2724_sr011_pack.py). SR-01.2 (#2746) is hand-written (read, check, reply; no comparison step, no write): its verdicts
# are scored by ``wf_ams_sr_01_2.jsonl`` and pinned by test_ams_2746_sr012_pack.py.
# SR-15.1 (#2655): the Bước 6 choice «only when nothing was sent» is decided by s03_detect and scored by
# the golden wf_ams_sr_15_1.jsonl (system_sent vs not_sent cases); the pack shape is pinned by
# test_ams_2655_sr151_pack.py.
