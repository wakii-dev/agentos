"""Factory Stage 3 H7 — the WF-HR-10 / WF-HR-11 goldens, scored OFFLINE (R-8 format).

The B-golden runner drives the shared fake engine (``_golden_fake_engine``): the published
library definitions, the compiled MCP steps on the real mock contract (long-chill, inside,
eho), the real reconcile / report / derive ops, the real guard evaluator and terminal
status. Data is synthetic (no real person, no real child). The real run on kind is the
stage gate, not this file.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from services.runtime.ai.eval.workflow_golden_data import PII_PATTERNS, load_golden
from services.tests._golden_fake_engine import (
    GoldenMocks, PACKS, _interpret, compile_workflows, realm_roles, run_golden,
)
from services.tests.test_s2b_support import object_store, put  # noqa: F401 — fixture

GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
PACK_FILE = "hr-h7-employee-support.json"
TENANTS = ("fptshop", "long_chau")
WORKFLOWS = ("wf_hr_10", "wf_hr_11")


#: S3i-gen: the certificate is READ (generated document parts) — synthetic birth
#: certificates behind the mock refs of long-chill.list_uploads (one per mock campaign),
#: as markdown so the real reader takes its text path (no OCR model needed offline).
CERTS = {
    "giay-khai-sinh-khop.md": ("Con Mẫu Một", "01/05/2020"),
    "giay-khai-sinh-lech-ngay.md": ("Con Mẫu Một", "01/06/2020"),
    "giay-khai-sinh-lech-ten.md": ("Con Mẫu Hai", "01/05/2020"),
}


def _cert(name: str, born: str) -> bytes:
    return ("# GIẤY KHAI SINH (mẫu tổng hợp, không phải giấy tờ thật)\n\n"
            f"Họ và tên người được khai sinh: {name}\n\nNgày sinh: {born}\n").encode()


class Gateway:
    """``LLMService`` double for the field model: quotes the (redacted) prompt VERBATIM —
    a value it cannot quote stays null; grounding/threshold decide, never this double."""

    def __init__(self, *_a, **_k):
        pass

    def complete_with_tool(self, *_a, user_prompt: str = "", tools=None, **_k):
        import re
        from types import SimpleNamespace

        found = {"full_name": re.search(r"khai sinh: ([^\n]+)", user_prompt),
                 "birth_date": re.search(r"Ngày sinh: (\d{2}/\d{2}/\d{4})", user_prompt)}
        data, evidence = {}, {}
        for name in tools[0]["input_schema"]["properties"]["data"]["properties"]:
            quote = found[name].group(1).strip() if found.get(name) else None
            value = quote
            if quote and name == "birth_date":
                d, m, y = quote.split("/")
                value = f"{y}-{m}-{d}"
            data[name] = value
            evidence[name] = {"source_span": {"quote": quote} if quote else None}
        return SimpleNamespace(tool_input={"data": data, "evidence": evidence})


@pytest.fixture(autouse=True)
def platform(object_store, monkeypatch):  # noqa: F811 — the object_store fixture
    from services.runtime.ai import llm_service

    for tenant in TENANTS:
        for name, (child, born) in CERTS.items():
            put(object_store, f"minio://mock/tenants/{tenant}/mcp/long-chill/NV-MOCK-0001/"
                              f"{name}", _cert(child, born))
    monkeypatch.setattr(llm_service, "LLMService", Gateway)


_EXTRA: list[dict] = [{}]


def _real_model(vars_: dict, step: dict, spec: dict) -> dict:
    """A model-kind step (``extract``) runs the REAL interpreter (redaction → grounding →
    review.route); only the LLM is the double above."""
    from services.runtime.executor import _resolve_value

    return _interpret(spec, _resolve_value(step["inputs"], vars_, fail_loud=True),
                      vars_["run_id"], step["id"], _EXTRA[0])


def _pack() -> dict:
    return json.loads((PACKS / PACK_FILE).read_text(encoding="utf-8"))


def _run(tmp_path: Path, golden: Path, tenant: str, pack: dict | None = None):
    _EXTRA[0] = {"tenant_id": tenant}
    return run_golden(golden, tmp_path, compile_workflows(pack or _pack(), tenant),
                      tenant=tenant, model=_real_model, extra=_EXTRA[0])


def _records(tmp_path: Path) -> dict[str, dict]:
    rows = [json.loads(line) for line in
            (tmp_path / "results.jsonl").read_text(encoding="utf-8").splitlines()]
    return {r["id"]: r for r in rows}


def test_every_workflow_names_its_golden_and_the_files_are_synthetic_and_pii_clean():
    roles = realm_roles()
    for wf in _pack()["workflows"]:
        assert wf["golden"] == f"services/tests/fixtures/workflow_golden/{wf['id']}.jsonl"
        steps = {s["id"]: s for s in wf["definition"]["steps"]}
        for name in (wf["id"], f"{wf['id']}_broken"):
            golden = load_golden(GOLDEN / f"{name}.jsonl")
            assert golden.config["workflow_id"] == wf["id"]
            assert golden.config["synthetic"] is True
            assert not any(p.search(golden.path.read_text("utf-8")) for p in PII_PATTERNS)
            for case in golden.cases:
                for appr in case["approvals"]:
                    role = steps[appr["step_id"]]["approver_role"]
                    assert role in roles[golden.config["users"][appr["as_user"]]]
        assert len(load_golden(GOLDEN / f"{wf['id']}_broken.jsonl").cases) == 1


@pytest.mark.parametrize("tenant", TENANTS)
@pytest.mark.parametrize("workflow", WORKFLOWS)
def test_the_golden_passes_every_r8_gate_in_both_tenants(tmp_path, workflow, tenant):
    code, scores, _ = _run(tmp_path, GOLDEN / f"{workflow}.jsonl", tenant)
    assert code == 0, [c for c in scores["cases"] if not c["strict"]]
    metrics = scores["metrics"]
    assert metrics["decision_strict"] == 1.0 and metrics["evidence_rate"] == 1.0
    assert metrics["unapproved_writes"] == 0 and metrics["pii_hits"] == 0


@pytest.mark.parametrize("workflow", WORKFLOWS)
def test_the_deliberately_broken_case_exits_non_zero(tmp_path, workflow):
    code, scores, _ = _run(tmp_path, GOLDEN / f"{workflow}_broken.jsonl", "long_chau")
    assert code == 1 and scores["metrics"]["decision_strict"] == 0.0


# ── WF-HR-10 properties (each red when its mechanism breaks) ────────────────


def test_a_mismatched_certificate_is_never_imported_and_says_why(tmp_path):
    _run(tmp_path, GOLDEN / "wf_hr_10.jsonl", "long_chau")
    run = _records(tmp_path)["h10_birth_date_mismatch_not_imported"]["run"]
    assert {s["step_id"]: s["status"] for s in run["steps"]}["s06_import_dependents"] == \
        "skipped"
    assert run["status"] == "degraded" and "không khớp" in run["error"]


def test_an_unguarded_import_would_write_a_mismatched_child(tmp_path):
    """Drop the match guard (author error): the mismatch cases then import — golden red."""
    pack = copy.deepcopy(_pack())
    wf = next(w for w in pack["workflows"] if w["id"] == "wf_hr_10")
    step = next(s for s in wf["definition"]["steps"] if s["id"] == "s06_import_dependents")
    step.pop("guard")
    step.pop("degrade_when_skipped")
    code, scores, _ = _run(tmp_path, GOLDEN / "wf_hr_10.jsonl", "long_chau", pack)
    assert code == 1
    assert {c["id"] for c in scores["cases"] if not c["strict"]} >= {
        "h10_birth_date_mismatch_not_imported", "h10_name_mismatch_not_imported"}


def test_only_the_childs_name_and_birth_date_reach_inside(tmp_path):
    _run(tmp_path, GOLDEN / "wf_hr_10.jsonl", "fptshop")
    rec = _records(tmp_path)["h10_certificate_matches_imported"]
    writes = rec["mock"]["final"]["inside"]["writes"]
    assert [w["tool"] for w in writes] == ["inside.import_dependents"]
    final = rec["mock"]["final"]
    assert {k: [w["tool"] for w in s["writes"]] for k, s in final.items() if s["writes"]} == {
        "inside": ["inside.import_dependents"],
        "long-chill": ["long-chill.send_employee_message"]}


# ── WF-HR-11 paths the golden format cannot hold (no tool call ⇒ no evidence) ──


def _engine_run(tenant: str, inputs: dict, decision: str | None) -> dict:
    """One WF-HR-11 run on the fake engine (same engine the golden runner drives)."""
    import asyncio

    from services.tests._golden_fake_engine import GoldenEngine

    mocks = GoldenMocks({"eho": "http://mcp-mock.agentos.svc.cluster.local:8000/eho"})
    engine = GoldenEngine(compile_workflows(_pack(), tenant), mocks, tenant=tenant)

    async def go() -> dict:
        async with engine.client() as http:
            tok = {"Authorization": "Bearer tok-hr.operator"}
            started = (await http.post("/api/runs", headers=tok, json={
                "workflow_id": f"wf_hr_11.{tenant}", "inputs": inputs})).json()
            run = engine.runs[started["run_id"]]
            if decision:
                [appr] = run["approvals"]
                await http.post(f"/api/approvals/{appr['approval_id']}/decide",
                                headers={"Authorization": "Bearer tok-hr.approver"},
                                json={"status": decision})
            return {**run, "eho": mocks.state("eho").stats()}

    return asyncio.run(go())


ROWS = [{"ma_nv": "NV-MOCK-0301", "ho_ten": "Nhân Viên Mẫu Ba Một",
         "chi_tiet": "lịch đào tạo thứ Hai.", "mau_noi_dung": "Chào {ho_ten}, {chi_tiet}"}]


def test_without_an_eho_format_file_the_upload_is_skipped_with_a_reason():
    run = _engine_run("fptshop", {"file": ROWS}, "approved")
    status = {s["step_id"]: s["status"] for s in run["steps"]}
    assert status["s04b_upload_content"] == "skipped"
    assert run["status"] == "degraded" and "định dạng nạp EHO" in run["error"]
    assert not run["eho"]["writes"]


def test_hr_rejecting_the_merged_content_uploads_nothing():
    refs = {"eho_content_ref": "minio://mock/tenants/long_chau/uploads/up-1/a.xlsx",
            "eho_audience_ref": "minio://mock/tenants/long_chau/uploads/up-2/b.xlsx"}
    run = _engine_run("long_chau", {"file": ROWS, **refs}, "rejected")
    assert "s04b_upload_content" not in {s["step_id"] for s in run["steps"]}
    assert not run["eho"]["writes"]
