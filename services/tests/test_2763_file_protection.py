"""Spec file-password-check (#2763) — is an attached xlsx saved with an open password?

* the op ``file_protection`` (R-1/R-2/R-3/R-6): a CFB with ``EncryptionInfo`` +
  ``EncryptedPackage`` ⇒ yes; an xlsx zip ⇒ no; a legacy CFB, a pdf, another zip, an empty /
  corrupt / oversized file ⇒ unknown + reason; a CFB whose directory chain loops ends, it
  never hangs; a ref outside the tenant fails loud; only size + result are logged; the path
  imports no spreadsheet reader;
* the ingest door (R-4): an encrypted OOXML file declared xlsx is stored; a zip bomb and a
  CFB without ``EncryptedPackage`` declared xlsx are still refused;
* the library skill ``file_password_check@1.0.0`` (R-5): its contract case passes and a
  golden of three files (password / plain / not xlsx) gives the three answers.

Every file is built here (a minimal CFB by hand, the xlsx with the stdlib zip): no real file,
synthetic and PII-free.
"""
from __future__ import annotations

import ast
import asyncio
import base64
import copy
import io
import json
import logging
import struct
import zipfile
from pathlib import Path

import pytest

from services.runtime import office_container as oc
from services.runtime.object_refs import RefError
from services.runtime.operations import file_protection as fp
from services.runtime.operations.base import OpContext
from services.runtime.specs.expr_engine import ExprEngine
from services.runtime.workforce_seed import load_pack
from services.tests.test_s2b_support import object_store, put  # noqa: F401

TENANT = "fptshop"
BASE = f"minio://mock/tenants/{TENANT}/mcp/jira-files/ingest/run-1"
SECRET = "BangLuongMatMOCK"  # a sheet name: must never appear in a result or a log
_END, _FREE, _FATSECT = 0xFFFFFFFE, 0xFFFFFFFF, 0xFFFFFFFD
_XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


# ── synthetic files ──────────────────────────────────────────────────────────


def _dir_entry(name: str, obj_type: int) -> bytes:
    raw = name.encode("utf-16-le") + b"\0\0" if name else b""
    return struct.pack("<64sHBBIII16sIQQIQ", raw.ljust(64, b"\0"), len(raw), obj_type, 1,
                       _FREE, _FREE, _FREE, b"\0" * 16, 0, 0, 0,
                       _END if obj_type == oc.CFB_ROOT else 0, 0)


def _cfb(streams: list[str], *, dir_next: int = _END) -> bytes:
    """A version-3 CFB: header · FAT (sector 0) · ONE directory sector (sector 1) holding
    the root entry + up to three streams. ``dir_next`` = the FAT entry of the directory
    sector (``1`` = a chain that points at itself)."""
    assert len(streams) <= 3
    entries = [_dir_entry("Root Entry", oc.CFB_ROOT)]
    entries += [_dir_entry(name, oc.CFB_STREAM) for name in streams]
    entries += [_dir_entry("", 0)] * (4 - len(entries))
    header = struct.pack("<8s16sHHHHH6s9I", oc.CFB_MAGIC, b"\0" * 16, 0x3E, 3, 0xFFFE, 9, 6,
                         b"\0" * 6, 0, 1, 1, 0, 4096, _END, 0, _END, 0)
    header += struct.pack("<109I", 0, *([_FREE] * 108))
    fat = struct.pack("<128I", _FATSECT, dir_next, *([_FREE] * 126))
    return header + fat + b"".join(entries)


ENCRYPTED = _cfb(["EncryptionInfo", "EncryptedPackage"])
LEGACY_XLS = _cfb(["Workbook", "\x05SummaryInformation"])


def _zip(members: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in members.items():
            archive.writestr(name, text)
    return buffer.getvalue()


PLAIN_XLSX = _zip({"[Content_Types].xml": "<Types/>", "xl/workbook.xml": "<workbook/>",
                   f"xl/worksheets/{SECRET}.xml": "<worksheet>CELL-MOCK-0001</worksheet>"})
PDF = b"%PDF-1.7\n1 0 obj << /Type /Catalog >> endobj\n%%EOF\n"


def _check(ref, **extra):
    ctx = OpContext(expr=ExprEngine(), extra={"tenant_id": TENANT, **extra})
    return asyncio.run(fp.execute({}, ref, ctx))


# ── office_container + classify ──────────────────────────────────────────────


@pytest.mark.parametrize(("body", "want"), [
    (ENCRYPTED, ("yes", "encrypted_ooxml", "")),
    (PLAIN_XLSX, ("no", "xlsx", "")),
    (LEGACY_XLS, ("unknown", "cfb", "not_encrypted_ooxml")),
    (_cfb(["EncryptedPackage"]), ("unknown", "cfb", "not_encrypted_ooxml")),
    (PDF, ("unknown", "other", "not_xlsx")),
    (b"", ("unknown", "empty", "empty")),
    (_zip({"a.txt": "x"}), ("unknown", "zip", "not_ooxml")),
    (_zip({"[Content_Types].xml": "<Types/>", "word/document.xml": "<d/>"}),
     ("unknown", "ooxml", "not_xlsx")),
    (b"PK\x03\x04" + b"\0" * 40, ("unknown", "zip", "corrupt")),
    (_cfb(["EncryptionInfo", "EncryptedPackage"], dir_next=1), ("unknown", "cfb", "corrupt")),
    (ENCRYPTED[:512], ("unknown", "cfb", "corrupt")),
    (oc.CFB_MAGIC + b"\0" * 100, ("unknown", "cfb", "corrupt")),
], ids=["encrypted", "plain_xlsx", "legacy_xls", "package_without_info", "pdf", "empty",
        "zip_not_ooxml", "docx", "zip_corrupt", "cfb_sector_loop", "cfb_truncated",
        "cfb_short_header"])
def test_classify(body, want):
    got = fp.classify(body)
    assert (got["protected"], got["format"], got["reason"]) == want


def test_a_looping_directory_chain_fails_loud_in_the_reader():
    with pytest.raises(oc.ContainerError, match="lặp"):
        oc.cfb_entries(_cfb(["EncryptionInfo"], dir_next=1))
    assert oc.is_encrypted_ooxml(_cfb(["EncryptionInfo", "EncryptedPackage"], dir_next=1)) \
        is False


def test_the_directory_entry_cap_is_enforced(monkeypatch):
    monkeypatch.setattr(oc, "MAX_DIR_ENTRIES", 2)
    with pytest.raises(oc.ContainerError, match="mục thư mục"):
        oc.cfb_entries(ENCRYPTED)


def test_cfb_entry_names_are_read():
    names = [name for name, _ in oc.cfb_entries(ENCRYPTED)]
    assert names == ["Root Entry", "EncryptionInfo", "EncryptedPackage"]


# ── the op ───────────────────────────────────────────────────────────────────


def test_op_reads_the_ref_and_counts(object_store, caplog):
    from prometheus_client import REGISTRY

    labels = {"format": "encrypted_ooxml", "result": "yes"}
    before = REGISTRY.get_sample_value("agentos_file_password_check_total", labels) or 0
    put(object_store, f"{BASE}/{SECRET}.xlsx", ENCRYPTED)
    put(object_store, f"{BASE}/thuong.xlsx", PLAIN_XLSX)
    caplog.set_level(logging.DEBUG)
    assert _check(f"{BASE}/{SECRET}.xlsx") == {"protected": "yes",
                                               "format": "encrypted_ooxml", "reason": ""}
    assert _check(f"{BASE}/thuong.xlsx")["protected"] == "no"
    after = REGISTRY.get_sample_value("agentos_file_password_check_total", labels)
    assert after == before + 1
    # R-3: only the size and the result reach the log — no key, no entry/member name
    assert f"bytes={len(ENCRYPTED)} protected=yes" in caplog.text
    for leak in (SECRET, "EncryptedPackage", "EncryptionInfo", "workbook.xml", "run-1"):
        assert leak not in caplog.text


def test_op_too_large_and_empty_are_unknown(object_store, monkeypatch):
    put(object_store, f"{BASE}/lon.xlsx", PLAIN_XLSX)
    put(object_store, f"{BASE}/rong.xlsx", b"")
    monkeypatch.setattr(fp, "MAX_REF_BYTES", 16)
    assert _check(f"{BASE}/lon.xlsx") == {"protected": "unknown", "format": "unread",
                                          "reason": "too_large"}
    monkeypatch.setattr(fp, "MAX_REF_BYTES", 1024)
    assert _check(f"{BASE}/rong.xlsx") == {"protected": "unknown", "format": "empty",
                                           "reason": "empty"}


def test_op_refuses_a_ref_outside_the_tenant_or_missing(object_store):
    other = f"minio://mock/tenants/long_chau/mcp/jira-files/ingest/run-1/{SECRET}.xlsx"
    put(object_store, other, ENCRYPTED)
    with pytest.raises(RefError, match="ngoài vùng dữ liệu"):
        _check(other)
    with pytest.raises(RefError):
        _check(f"{BASE}/khong-co.xlsx")
    with pytest.raises(fp.OperationError):
        _check([f"{BASE}/a.xlsx"])


def test_the_path_imports_no_spreadsheet_reader():
    root = Path(__file__).resolve().parents[1] / "runtime"
    for path in (root / "office_container.py", root / "operations" / "file_protection.py"):
        imported = set()
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                imported |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        assert not imported & {"pandas", "openpyxl", "xlrd", "olefile", "msoffcrypto"}, path


# ── the ingest door (R-4) ────────────────────────────────────────────────────


@pytest.fixture
def platform_store(monkeypatch):
    from services.api import config
    from services.infra import s3_client
    from services.tests._object_store_fixture import InMemoryS3

    objects: dict[str, bytes] = {}
    monkeypatch.setattr(s3_client, "get_s3_client", lambda: InMemoryS3(objects))
    monkeypatch.setattr(config, "get_s3_bucket", lambda: "platform-bucket")
    return objects


def _attachment_policy():
    from services.runtime.tools import mcp_client_hub
    from tools.mcp_mock import load_fixture

    decl = next(t for t in load_fixture("jira-files")["tools"]
                if t["name"] == "jira_get_attachment")
    return mcp_client_hub.McpToolPolicy(
        tenant_id=TENANT, server_key="jira-files", tool_name="jira_get_attachment",
        base_url="", token_strategy="user", timeout_s=30, input_schema={},
        output_schema=decl["output_schema"], effects="read", delegation_level="L0",
        tool_delegation_level="L0", idempotency="none", policy_revision="")


class _AuditConn:
    def __init__(self):
        self.rows = []

    def cursor(self):
        conn = self

        class _Cur:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def execute(self, sql, params):
                conn.rows.append(params)
        return _Cur()


def _ingest(body: bytes, conn=None):
    from services.runtime.tools import mcp_file_ingest

    answer = {"attachment_id": "1", "filename": f"{SECRET}.xlsx", "mime_type": _XLSX_TYPE,
              "base64": base64.b64encode(body).decode()}

    async def no_fetch(tool, arguments):
        raise AssertionError("inline content needs no second call")
    return asyncio.run(mcp_file_ingest.ingest_file_refs(
        conn or _AuditConn(), _attachment_policy(), answer, fetch=no_fetch, run_id="run-1"))


def test_ingest_stores_an_encrypted_xlsx_and_the_op_answers_yes(platform_store):
    conn = _AuditConn()
    ref = _ingest(ENCRYPTED, conn)["base64"]
    assert ref.startswith(f"minio://platform-bucket/tenants/{TENANT}/mcp/jira-files/ingest/")
    assert len(conn.rows) == 1 and len(platform_store) == 1
    assert _check(ref)["protected"] == "yes"


@pytest.mark.parametrize("body", [
    LEGACY_XLS,
    _cfb(["EncryptionInfo", "EncryptedPackage"], dir_next=1),
    _zip({"xl/sheet.xml": "0" * (2 * 1024 * 1024)}),
], ids=["cfb_without_encrypted_package", "cfb_corrupt", "zip_bomb"])
def test_ingest_still_refuses(platform_store, body):
    from services.runtime.tools.mcp_client_hub import McpCallError

    with pytest.raises(McpCallError) as exc:
        _ingest(body)
    assert exc.value.reason == "schema" and platform_store == {}


# ── the library skill (R-5) ──────────────────────────────────────────────────


def _entry() -> dict:
    return next(e for e in load_pack("library-table")["skills"]
                if (e["skill_id"], e["version"]) == ("file_password_check", "1.0.0"))


def test_file_password_check_is_one_generic_definition():
    from services.runtime.skill_types import op_family

    e = _entry()
    spec = e["spec"]
    assert (e["status"], e["credential"], e["delegation_level"]) == ("published", "none", "L0")
    assert spec["skill_type"] == "transform" and "file_protection" in op_family("transform")
    assert [(op["kind"], op["input_ref"]) for op in spec["operations"]] == [
        ("file_protection", "file")]
    assert [i["name"] for i in spec["inputs"]] == ["file"]
    assert [o["name"] for o in spec["outputs"]] == ["result"]


def test_contract_case_passes_and_is_a_gate():
    import tools.mcp_mock as mock
    from services.runtime.skills.contract_trial import ContractTrialError, trial
    from services.runtime.skills.contract_trial_cases import case_for, case_trial
    from services.runtime.skills.versioning import gate_signature

    e = _entry()
    assert trial(mock, e) == gate_signature(e["spec"])
    case = copy.deepcopy(case_for(e))
    case["expect"]["result"]["protected"] = "no"
    with pytest.raises(ContractTrialError):
        case_trial(e, case)


@pytest.mark.parametrize(("body", "want"), [
    (ENCRYPTED, {"protected": "yes", "format": "encrypted_ooxml", "reason": ""}),
    (PLAIN_XLSX, {"protected": "no", "format": "xlsx", "reason": ""}),
    (PDF, {"protected": "unknown", "format": "other", "reason": "not_xlsx"}),
], ids=["password", "plain", "not_xlsx"])
def test_golden_three_files_through_the_skill(body, want):
    from services.runtime.skills.contract_trial_cases import case_trial

    ref = "minio://mock/tenants/trial/mcp/jira-files/ingest/run/golden/tep.xlsx"
    case = {"skill_id": "file_password_check", "version": "1.0.0", "params": {},
            "objects": {ref: {"base64": base64.b64encode(body).decode()}},
            "inputs": {"file": ref}, "expect": {"result": want}}
    assert case_trial(_entry(), json.loads(json.dumps(case)))
