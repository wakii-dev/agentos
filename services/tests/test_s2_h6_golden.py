"""Factory Stage 2 H6 "BHXH" — the WF-HR-08 / WF-HR-12 goldens, scored OFFLINE (R-8 format).

The B-golden runner drives the shared fake engine (``_golden_fake_engine``), which EXECUTES
the finished pack: the published library definitions, the compiled MCP steps on the real
mock contract (tenant-scoped refs rendered as the hub's ``X-AgentOS-Tenant`` would), the
real ``read_ref`` document reader (text layer first, OCR through the KB path for a scan),
the real ``extract`` op (redaction fail-closed → quote grounding → deterministic
confidence → ``review.route``), the real interval-continuity / reconcile / report ops, the
real guard evaluator and terminal status. Doubles, all synthetic: the object store (the
chứng từ bytes behind the mock refs are generated HERE — PDF with a text layer, a PNG
scan), the LLM gateway (a deterministic "reader" of the redacted prompt + a vision OCR
answer) and the HR template workbook. The real run on kind is the stage gate, not this file.
"""
from __future__ import annotations

import copy
import io
import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from services.runtime.ai.eval.workflow_golden_data import PII_PATTERNS, load_golden
from services.tests._golden_fake_engine import (
    PACKS, _interpret, compile_workflows, realm_roles, run_golden,
)
from services.tests.test_s2b_support import object_store, put  # noqa: F401 — fixture
from tools.mcp_mock.file_refs import FILES_DIR
from tools.mcp_mock.make_scan_samples import SCAN_SAMPLES

pymupdf = pytest.importorskip("pymupdf", reason="pymupdf is a pinned dependency")

GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
PACK_FILE = "hr-h6-social-insurance.json"
TENANTS = ("fptshop", "long_chau")
WORKFLOWS = ("wf_hr_08", "wf_hr_12")
TEMPLATE_INPUT, TEMPLATE_SHEET = "bhxh_template", "Danh sach"
TEMPLATE_HEADER = ["ma_nv", "ho_ten", "loai_che_do", "tu_ngay", "den_ngay"]

#: SYNTHETIC chứng từ (ASCII text layer; no real person, no real certificate).
DOCS = {
    "SSC-MOCK-0101": ("giay-nghi-om.pdf", [
        "GIAY CHUNG NHAN NGHI VIEC HUONG BHXH (mau tong hop, khong phai chung tu that)",
        "Ho ten: Nhan Vien Mau Mot Le Mot", "Ly do nghi: Om dau",
        "Nghi tu ngay 05/10/2026 den ngay 09/10/2026"]),
    "SSC-MOCK-0102": ("giay-nghi-om.pdf", [
        "GIAY CHUNG NHAN NGHI VIEC HUONG BHXH (mau tong hop, khong phai chung tu that)",
        "Ho ten: Nhan Vien Mau Mot Le Hai", "Ly do nghi: Om dau",
        "Nghi tu ngay 05/10/2026 den ngay 09/10/2026"]),
    "SSC-MOCK-0103": ("giay-nghi-om.pdf", [
        "GIAY CHUNG NHAN NGHI VIEC HUONG BHXH (mau tong hop, khong phai chung tu that)",
        "Ho ten: Nhan Vien Mau Mot Le Ba", "Ly do nghi: Om dau",
        "Nghi tu ngay 12/10/2026 den ngay 13/10/2026"]),
    "SSC-MOCK-0105": ("giay-nghi-om.pdf", [  # the end date is not on the document
        "GIAY CHUNG NHAN NGHI VIEC HUONG BHXH (mau tong hop, khong phai chung tu that)",
        "Ho ten: Nhan Vien Mau Mot Le Nam", "Ly do nghi: Om dau",
        "Nghi tu ngay 20/10/2026"]),
    "SSC-MOCK-0106": ("giay-nghi-duong-suc.pdf", [  # a leave type the code table lacks (S2c)
        "GIAY CHUNG NHAN NGHI VIEC HUONG BHXH (mau tong hop, khong phai chung tu that)",
        "Ho ten: Nhan Vien Mau Mot Le Sau", "Ly do nghi: Duong suc",
        "Nghi tu ngay 14/10/2026 den ngay 16/10/2026"]),
}
#: what the (doubled) vision tier reads off the SCANNED maternity certificate (SSC-MOCK-0104)
SCAN_REF_FILE = ("SSC-MOCK-0104", "giay-thai-san.png")
#: — the very lines printed on the mock's served image (``tools/mcp_mock/make_scan_samples``)
SCAN_OCR_TEXT = "\n".join(SCAN_SAMPLES["ssc/" + "/".join(SCAN_REF_FILE)])


def _pdf(lines: list[str]) -> bytes:
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 720), "\n".join(lines), fontsize=10)
    data = bytes(doc.tobytes())
    doc.close()
    return data


def _png() -> bytes:
    """The mock's own served scan (one file, so the golden and CI read the same page)."""
    return (FILES_DIR / "ssc" / SCAN_REF_FILE[0] / SCAN_REF_FILE[1]).read_bytes()


def _template() -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    wb.active.title = TEMPLATE_SHEET
    wb.active.append(TEMPLATE_HEADER)
    wb.create_sheet("Huong dan").append(["Mau tong hop cho kiem thu"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _ref(tenant: str, ticket: str, name: str) -> str:
    return f"minio://mock/tenants/{tenant}/mcp/ssc/{ticket}/{name}"


# ── the LLM gateway double: a deterministic reader of the REDACTED prompt ─────

_FIELD_PATTERNS = {
    "ho_ten": r"Ho ten: ([^\n]+)",
    "loai_nghi": r"Ly do nghi: ([^\n]+)",
    "tu_ngay": r"tu ngay (\d{2}/\d{2}/\d{4})",
    "den_ngay": r"den ngay (\d{2}/\d{2}/\d{4})",
}


def _iso(value: str) -> str:
    d, m, y = value.split("/")
    return f"{y}-{m}-{d}"


class Gateway:
    """``LLMService`` double: ``complete`` = the vision OCR page answer (KB OCR path),
    ``complete_with_tool`` = field extraction that quotes the prompt VERBATIM (a value it
    cannot quote stays null — the grounding/threshold decide, never this double)."""

    calls: list[dict] = []

    def __init__(self, *_a, **_k):
        pass

    def complete(self, **kwargs):
        Gateway.calls.append({"kind": "vision", "tier": kwargs.get("model_tier")})
        return SimpleNamespace(text=SCAN_OCR_TEXT, model="vision-double",
                               provider="openai_compat",
                               usage={"input_tokens": 300, "output_tokens": 60},
                               latency_ms=1.0, cost_usd=0.0)

    def complete_with_tool(self, *_a, user_prompt: str = "", tools=None, **_k):
        Gateway.calls.append({"kind": "extract"})
        names = list(tools[0]["input_schema"]["properties"]["data"]["properties"])
        data, evidence = {}, {}
        for name in names:
            found = re.search(_FIELD_PATTERNS[name], user_prompt)
            quote = found.group(1).strip() if found else None
            value = (_iso(quote) if quote and name in ("tu_ngay", "den_ngay") else quote)
            data[name] = value
            evidence[name] = {"source_span": {"quote": quote} if quote else None}
        return SimpleNamespace(tool_input={"data": data, "evidence": evidence})


class _PageStore:
    """The KB page-image write seam of ``pdf_ocr`` (the model gets the page as a data: URI, #1120)."""

    def __init__(self):
        self.objects: dict[str, bytes] = {}

    def put_object(self, *, Bucket, Key, Body, ContentType=""):
        self.objects[Key] = Body
        return {"ETag": "x"}

    def generate_presigned_url(self, operation, *, Params, ExpiresIn):
        return f"https://s3-sgn10.fptcloud.com/{Params['Bucket']}/{Params['Key']}?ttl={ExpiresIn}"


@pytest.fixture
def platform(object_store, monkeypatch):  # noqa: F811 — the object_store fixture
    """Chứng từ under every tenant's refs + self-hosted vision tier + gateway double."""
    from services.runtime.ai import llm_service
    from services.runtime.knowledge import pdf_ocr

    for tenant in TENANTS:
        for ticket, (name, lines) in DOCS.items():
            put(object_store, _ref(tenant, ticket, name), _pdf(lines))
        put(object_store, _ref(tenant, *SCAN_REF_FILE), _png())
    monkeypatch.setenv("LLM_PROVIDER_VISION", "openai_compat")
    monkeypatch.setenv("LLM_BASE_URL_VISION", "http://vision.test/v1")
    pages = _PageStore()
    monkeypatch.setattr(pdf_ocr, "_s3_client", lambda: pages)
    monkeypatch.setattr(llm_service, "LLMService", Gateway)
    Gateway.calls = []
    return SimpleNamespace(objects=object_store, pages=pages, gateway=Gateway)


def _real_model(vars_: dict, step: dict, spec: dict) -> dict:
    """A model-kind step (``extract``) runs the REAL interpreter on the pack's own inputs —
    the LLM itself is the gateway double above."""
    from services.runtime.executor import _resolve_value

    return _interpret(spec, _resolve_value(step["inputs"], vars_, fail_loud=True),
                      vars_["run_id"], step["id"], _EXTRA[0])


_EXTRA: list[dict] = [{}]


def _pack() -> dict:
    return json.loads((PACKS / PACK_FILE).read_text(encoding="utf-8"))


def _run(tmp_path: Path, golden: Path, tenant: str, pack: dict | None = None):
    _EXTRA[0] = {"tenant_id": tenant, "template_files": {TEMPLATE_INPUT: _template()}}
    workflows = compile_workflows(pack or _pack(), tenant)
    return run_golden(golden, tmp_path, workflows, tenant=tenant, model=_real_model,
                      extra=_EXTRA[0])


# ── the golden files ─────────────────────────────────────────────────────────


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


def _installs() -> list[tuple[str, str]]:
    """(workflow, tenant) for every tenant the workflow installs into — WF-HR-12 is Long
    Châu's only since spec hr-bhxh-worker-consolidation (R-3, ``workflow_tenants``)."""
    from services.runtime.workforce_seed.pack_v2 import workflow_scope

    return [(wf, t) for wf in WORKFLOWS for t in workflow_scope(_pack(), wf)]


def test_the_golden_runs_cover_every_install_and_no_other():
    """The parametrisation below is read from the pack; pin it so it cannot shrink."""
    assert _installs() == [("wf_hr_08", "fptshop"), ("wf_hr_08", "long_chau"),
                           ("wf_hr_12", "long_chau")]


@pytest.mark.parametrize(("workflow", "tenant"), _installs())
def test_the_golden_passes_every_r8_gate_where_it_installs(tmp_path, platform, workflow, tenant):
    code, scores, _ = _run(tmp_path, GOLDEN / f"{workflow}.jsonl", tenant)
    assert code == 0, [c for c in scores["cases"] if not c["strict"]]
    metrics = scores["metrics"]
    assert metrics["decision_strict"] == 1.0 and metrics["evidence_rate"] == 1.0
    assert metrics["unapproved_writes"] == 0 and metrics["pii_hits"] == 0


@pytest.mark.parametrize("workflow", WORKFLOWS)
def test_the_deliberately_broken_case_exits_non_zero(tmp_path, platform, workflow):
    code, scores, _ = _run(tmp_path, GOLDEN / f"{workflow}_broken.jsonl", "long_chau")
    assert code == 1 and scores["metrics"]["decision_strict"] == 0.0


# ── properties the goldens rest on (each red when its mechanism breaks) ──────


def _records(tmp_path: Path) -> dict[str, dict]:
    rows = [json.loads(line) for line in
            (tmp_path / "results.jsonl").read_text(encoding="utf-8").splitlines()]
    return {r["id"]: r for r in rows}


def test_the_scan_is_ocrd_on_the_vision_tier_and_the_text_layer_never_is(tmp_path, platform):
    code, _, _ = _run(tmp_path, GOLDEN / "wf_hr_08.jsonl", "long_chau")
    assert code == 0
    vision = [c for c in platform.gateway.calls if c["kind"] == "vision"]
    assert vision == [{"kind": "vision", "tier": "vision"}]  # ONLY the PNG scan, once
    [key] = platform.pages.objects  # page image under the tenant's workflow-OCR area
    assert key.startswith("tenants/long_chau/workflow-ocr/")
    scan = _records(tmp_path)["h08_maternity_scan_ocr_match"]["run"]["outputs"]
    sources = {a["source"] for a in scan["s02a_read_text"]["document"]["metadata"]["anchors"]}
    assert sources == {"ocr"}


def test_a_field_missing_on_the_document_routes_to_a_person_not_a_guess(tmp_path, platform):
    """den_ngay is not on SSC-MOCK-0105's chứng từ ⇒ confidence 0 < 0.95 ⇒ review.route =
    human: no Inside read, no comparison, no BHXH file; the run says why (degraded)."""
    _run(tmp_path, GOLDEN / "wf_hr_08.jsonl", "long_chau")
    run = _records(tmp_path)["h08_missing_end_date_to_person"]["run"]
    extraction = run["outputs"]["s02b_extractor"]["extraction"]
    assert extraction["review"] == {"min_confidence": 0.95, "required": [
        "ho_ten", "loai_nghi", "tu_ngay", "den_ngay"], "below": ["den_ngay"], "route": "human"}
    assert extraction["data"]["den_ngay"] is None
    status = {s["step_id"]: s["status"] for s in run["steps"]}
    assert {status[s] for s in ("s03a_list_leave_records", "s03b_continuity",
                                "s03d_compare", "s04_report", "s07_report")} == {"skipped"}
    assert run["status"] == "degraded" and "0.95" in run["error"]


def test_a_definition_that_lowers_nothing_still_needs_every_required_field(tmp_path, platform):
    """Drop den_ngay from required_fields (author error): the golden's person-route case
    then auto-routes and compares on a null date — the golden goes red."""
    pack = copy.deepcopy(_pack())
    step = next(s for s in pack["workflows"][0]["definition"]["steps"]
                if s["id"] == "s02b_extractor")
    step["params"]["required_fields"] = ["ho_ten", "loai_nghi", "tu_ngay"]
    code, scores, _ = _run(tmp_path, GOLDEN / "wf_hr_08.jsonl", "long_chau", pack)
    assert code == 1
    bad = {c["id"] for c in scores["cases"] if not c["strict"]}
    assert "h08_missing_end_date_to_person" in bad


def test_a_broken_leave_on_inside_is_flagged_and_gets_no_bhxh_file(tmp_path, platform):
    _run(tmp_path, GOLDEN / "wf_hr_08.jsonl", "long_chau")
    run = _records(tmp_path)["h08_broken_leave_on_inside"]["run"]
    [cont] = run["outputs"]["s03b_continuity"]["continuity"]
    assert cont["continuous"] is False and cont["gap_days"] == 1
    assert {s["step_id"]: s["status"] for s in run["steps"]}["s07_report"] == "skipped"


def test_the_bhxh_file_fills_the_hr_template_and_nobody_submits(tmp_path, platform):
    """R-11: the worker's last act is a downloadable file + the HR approval; the pack has
    no write tool, so nothing reaches the BHXH software (or SSC / Inside)."""
    _run(tmp_path, GOLDEN / "wf_hr_08.jsonl", "fptshop")
    run = _records(tmp_path)["h08_continuous_match_file"]
    report = run["run"]["outputs"]["s07_report"]["report"]
    assert sorted(report["columns"]) == sorted(TEMPLATE_HEADER) and report["row_count"] == 1
    assert report["frame"][0]["ma_nv"] == "NV-MOCK-0101"
    assert report["deliverables"][0]["channel"] == "download"
    assert [a["step_id"] for a in run["run"]["approvals"]] == ["s05_approval", "s08_approval"]
    final = run["mock"]["final"]  # the only write: the L2 message to the employee (S2c)
    assert {k: [w["tool"] for w in s["writes"]] for k, s in final.items() if s["writes"]} == {
        "long-chill": ["long-chill.send_employee_message"]}
