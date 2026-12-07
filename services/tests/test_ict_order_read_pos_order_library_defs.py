"""spec ams-inc-18-1-aegis nháp 13 T-20 (#2307) — the POS order status read of INC-18.1 step 4.3,
offline:

* ``library-ict-sales`` ships ``mcp_ict_order_read_get_pos_order_status@1.0.0``
  (aegis ``ict-order-read``, ``getPosOrderStatus``; API ict-be-rsa-v2-service
  ``GET /api/v1/ict/pos/orders/{orderCode}/status``): read L0, the runner's own token,
  ``order_code`` → ``orderCode`` (path) ONLY — no ``shop_code`` / ``created_after`` (AD-36),
  no ``on_tool_error`` (the business read);
* the fixture (``ict-order-read.json``) is the R-5 allowlist (no PII column, no DocEntry number),
  every field optional and nullable, ``pos_docs[]`` / ``pos_docs_total`` / ``pos_status_conflict``
  on top of the nháp-≤12 shape; mã không có lẫn mã sai định dạng ⇒ 200 ``found=false``
  (``target``/``pos`` null, mảng rỗng, ``pos_docs_total`` 0); ``sync_rows`` không giới hạn;
* the definition passes the contract trial on the mock; no mock answer carries a run of 9+ digits;
  every order code matches the service's ``^[A-Za-z0-9]{20,32}$`` except the bad-format record.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import jsonschema
import pytest

from services.runtime.skills.contract_trial import ContractTrialError, trial
from services.runtime.workforce_seed import load_pack

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tools" / "mcp_mock" / "fixtures"
MANIFEST = ROOT / "services" / "runtime" / "workforce_seed" / "packs" / "sync" / "manifest.json"
PACK_ID, SERVER, TOOL = "library-ict-sales", "ict-order-read", "getPosOrderStatus"
SKILL = "mcp_ict_order_read_get_pos_order_status"
TOP = ["found", "target", "sync_rows", "sync_completed_at", "pos", "doc_entry_present",
       "pos_docs", "pos_docs_total", "pos_status_conflict"]
ROW = ["order_status", "order_status_name", "doc_type", "doc_type_name", "order_channel",
       "created_at"]
POS = ["doc_status", "status_label", "doc_type", "doc_date", "created_at", "updated_at",
       "shop_code", "source"]
#: R-5: columns that must never cross the boundary (name fragments, casefolded).
CUT = ("phone", "request", "response", "cardname", "cardcode", "lictradnum", "address", "imei",
       "employee", "docentry", "host", "database")
CODE_RE = re.compile(r"^[A-Za-z0-9]{20,32}$")
LONG = re.compile(r"(?<![0-9])[0-9]{9,}(?![0-9])")
P = "ICTMOCKPOSORDER18"
BAD = "ICT-MOCK-POS-BAD-0001"


@pytest.fixture(scope="module")
def mock():
    import tools.mcp_mock as pkg

    return pkg


def _doc() -> dict:
    return json.loads((FIXTURES / f"{SERVER}.json").read_text(encoding="utf-8"))


def _tool() -> dict:
    return next(t for t in _doc()["tools"] if t["name"] == TOOL)


def _entry() -> dict:
    return next(e for e in load_pack(PACK_ID)["skills"]
                if e["skill_id"] == SKILL and e["version"] == "1.0.0")


def test_the_pack_ships_the_read_and_is_synced():
    pack = load_pack(PACK_ID)
    assert pack["deployment"]["kind"] == "ho_shared"
    assert _entry()["status"] == "published"
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    assert PACK_ID in manifest["libraries"]


def test_the_definition_is_one_aegis_read_with_the_platform_labels():
    e = _entry()
    assert (e["status"], e["mcp_server"], e["tools"], e["credential"], e["delegation_level"]) == (
        "published", SERVER, [TOOL], "required", "L0")
    spec = e["spec"]
    assert spec["skill_id"] == SKILL and spec["skill_type"] == "fetch"
    assert spec["provenance"]["library_key"] == f"mcp:{SERVER}.{TOOL}"
    assert [(i["name"], i["required"]) for i in spec["inputs"]] == [("order_code", True)]
    assert [(p["name"], p["required"]) for p in e["parameters"]] == [
        (i["name"], i["required"]) for i in spec["inputs"]]
    (op,) = spec["operations"]
    assert (op["kind"], op["params"]["server"], op["params"]["tool"]) == ("fetch", SERVER, TOOL)
    assert op["params"]["arguments"] == {"orderCode": "${order_code}"}
    # the business read of step 4.3: a failure is the workflow's lookup_error branch
    assert "on_tool_error" not in op["params"]
    assert [o["name"] for o in spec["outputs"]] == TOP


def test_the_fixture_is_one_aegis_read_and_the_r5_allowlist():
    doc, t = _doc(), _tool()
    assert doc["server_key"] == SERVER and t["name"] == TOOL
    assert doc["wire"] == {"mcp_path": f"/mcp/{SERVER}", "annotations": False,
                           "output_schema": False, "structured_content": False}
    assert (t["effects"], t["delegation_level"], t["idempotency"]) == ("read", "L0", "none")
    assert t["input_schema"]["required"] == ["orderCode"]
    assert list(t["input_schema"]["properties"]) == ["orderCode"]
    out = t["output_schema"]
    assert list(out["properties"]) == TOP and out["required"] == []
    row = out["properties"]["sync_rows"]["items"]
    pos = out["properties"]["pos"]
    assert list(row["properties"]) == ROW and row["additionalProperties"] is False
    assert list(pos["properties"]) == POS and pos["additionalProperties"] is False
    assert "maxItems" not in out["properties"]["sync_rows"]  # nháp 13: không giới hạn
    assert list(out["properties"]["pos_docs"]["items"]["properties"]) == POS
    names = [n.casefold() for n in [*out["properties"], *row["properties"], *pos["properties"]]]
    assert [n for n in names if any(c in n for c in CUT)] == []
    assert "doc_entry_present" in names  # the flag only, never the number
    # nháp 13 (a): found=false ⇒ target / pos null, mảng rỗng, pos_docs_total 0
    jsonschema.validate({"pos": None}, out)
    jsonschema.validate({"pos": {}}, out)
    jsonschema.validate({"found": False, "target": None, "sync_rows": [],
                         "sync_completed_at": None, "pos": None, "doc_entry_present": False,
                         "pos_docs": [], "pos_docs_total": 0, "pos_status_conflict": False}, out)


def _ask(mock, code: str) -> dict:
    out = mock.resolve_output(SERVER, TOOL, {"orderCode": code})
    jsonschema.validate(out, _tool()["output_schema"])
    return out


def _status(out: dict) -> str | None:
    return (out.get("pos") or {}).get("doc_status")


def test_the_mock_answers_the_golden_cases(mock):
    ok = _ask(mock, P + "0001")
    assert (ok["found"], ok["target"], _status(ok), ok["pos"]["source"]) == (True, "hni", "F", "ordr")
    assert ok["sync_completed_at"] == ok["sync_rows"][0]["created_at"]
    assert ok["doc_entry_present"] is True
    # found false: the API answers pos null (nháp 13), mảng rỗng, pos_docs_total 0
    assert _ask(mock, P + "0002") == {"found": False, "target": None, "sync_rows": [],
                                      "sync_completed_at": None, "pos": None, "pos_docs": [],
                                      "pos_docs_total": 0, "pos_status_conflict": False,
                                      "doc_entry_present": False}
    two = _ask(mock, P + "0003")  # deposit 6 then completion 4, newest first
    assert [r["order_status"] for r in two["sync_rows"]] == [4, 6] and _status(two) == "F"
    assert two["sync_completed_at"] == two["sync_rows"][0]["created_at"]
    only6 = _ask(mock, P + "0004")
    assert [r["order_status"] for r in only6["sync_rows"]] == [6]
    assert only6["sync_completed_at"] is None
    by_code = {s: _status(_ask(mock, P + s)) for s in
               ("0005", "0006", "0007", "0008", "0009", "0010", "0011", "0012")}
    assert by_code == {"0005": "T", "0006": "W", "0007": "C", "0008": "D", "0009": "N",
                       "0010": "O", "0011": "S", "0012": "A"}
    archive = _ask(mock, P + "0013")
    assert (_status(archive), archive["pos"]["source"]) == ("F", "archive")
    odd = _ask(mock, P + "0014")
    assert (_status(odd), odd["pos"]["status_label"]) == ("X", None)
    gone = _ask(mock, P + "0015")
    assert (gone["pos"]["source"], gone["doc_entry_present"]) == ("none", True)
    no_entry = _ask(mock, P + "0016")
    assert (no_entry["pos"]["source"], no_entry["doc_entry_present"]) == ("none", False)
    # any other code: the default (= -0001)
    assert _ask(mock, "ICTMOCKPOSORDER189999") == ok


def test_the_new_fields_and_the_special_cases(mock):
    conflict = _ask(mock, P + "0023")
    assert conflict["pos_status_conflict"] is True and conflict["pos_docs_total"] == 2
    assert {d["doc_status"] for d in conflict["pos_docs"]} == {"F", "O"}
    many = _ask(mock, P + "0024")
    assert many["pos_docs_total"] == 7 and len(many["pos_docs"]) == 7
    assert len(many["sync_rows"]) == 7 and many["pos_status_conflict"] is False


def test_the_labels_follow_the_pos_status_table():
    labels = {"N": "Chờ xử lý", "O": "Mở", "F": "Hoàn tất", "D": "Hoàn tất thu cọc", "S": "Lưu",
              "T": "Đã trả hàng", "W": "Đang trả hàng", "C": "Hủy", "A": "Đã duyệt"}
    for answer in _tool()["fixture_overrides"].values():
        if not isinstance(answer, dict):
            continue
        for pos in ([answer.get("pos")] + (answer.get("pos_docs") or [])):
            if pos and pos["doc_status"] is not None:
                assert pos["status_label"] == labels.get(pos["doc_status"]), pos


def test_the_tool_errors_and_the_found_false_codes(mock):
    # nháp 13 (a): mã sai định dạng lẫn mã không có ⇒ 200 found=false, không còn 422
    for code in (BAD, "ICTMOCKPOSBAD18REJECTED0001", "ICTMOCKPOSORDER18NOTHINGREAD"):
        out = _ask(mock, code)
        assert (out["found"], out["pos"], out["pos_docs_total"]) == (False, None, 0), code
    timeout = mock.resolve_output(SERVER, TOOL, {"orderCode": P + "0017"})
    assert "status: 504" in timeout["$tool_error"]
    fixtures = _tool()["fixtures"]
    for mode, status in (("__timeout__", 504), ("__unreachable__", 502), ("__unconfigured__", 503)):
        assert f"status: {status}" in fixtures[mode]["$tool_error"], mode


def test_the_codes_are_synthetic_and_valid():
    codes = list(_tool()["fixture_overrides"])
    assert [c for c in codes if not CODE_RE.match(c)] == [BAD]
    assert all(c.startswith(P) or c == "ICTMOCKPOSBAD18REJECTED0001" for c in codes if c != BAD)
    assert LONG.findall(json.dumps(_tool(), ensure_ascii=False)) == []


def test_definition_contract_on_the_mock(mock):
    assert trial(mock, _entry())


def test_an_output_outside_the_allowlist_fails_the_trial(mock):
    broken = copy.deepcopy(_entry())
    broken["spec"]["outputs"].append({"name": "doc_entry", "type": "integer"})
    with pytest.raises(ContractTrialError, match="doc_entry"):
        trial(mock, broken)
