"""Tests for ``services.runtime.ai.intake_from_example`` — SETUP-from-data engine.

Spec: ``docs/specs/portal_v2/portal-v2-setup-from-data.html`` (Track ENGINE, T-E1..T-E4;
Contract-1 §b). Verifies the engine that infers an IntakeSchema from an input→output EXAMPLE
and VERIFIES it on the expected data (show-me, no description).

Design of these tests (rules.md §0 / rules.md §3 generic proof):
  * The reused CONSTRAINED extractor (``extract_intake``) is monkeypatched to return a crafted,
    schema-valid intake per DOMAIN — its own faithful-extraction behaviour is covered by its own
    suite. This ISOLATES the NEW code: grounded-text building, the deterministic map→build→verify
    wiring, the per-column projection, the Contract-1 shape, and the opt-in flag gate.
  * verify-on-expected runs the REAL op-chain (``build_from_mapped`` → dry-run) on REAL sample
    frames and does a REAL golden diff — so ``verified`` is proven objective (R-4), not LLM-said.
  * TWO synthetic datasets of DIFFERENT domains (sales line-amount derive; regional-revenue
    group-sum) both flow through the SAME callable → generic proof (R-9), no per-case branch.

Deterministic, no DB / no live LLM.
"""
from __future__ import annotations

from pathlib import Path

import pytest

import services.runtime.ai.intake_from_example as engine
import services.runtime.ai.intake_from_columns as columns_engine
from services.runtime.ai.intake_from_example import (
    build_grounded_text,
    infer_intake_from_example,
    project_columns,
)
from services.runtime.ai.intake_schema import validate_intake

TENANT = "fptshop"


# ── Synthetic dataset 1: SALES — per-row line amount (derive mul) ─────────────────────────────

_SALES_INTAKE = {
    "goal": "Tính thành tiền từng dòng bán hàng.",
    "sources": [
        {"name": "Bán hàng", "kind": "file", "auth": "none", "role": "input",
         "description": "File giao dịch bán hàng."},
        {"name": "Kết quả", "kind": "file", "auth": "none", "role": "output",
         "description": "Bảng thành tiền theo dòng."},
    ],
    "sessions": [],
    "transforms": [
        {"op": "derive",
         "params": {"as": "ThanhTien", "kind": "mul", "left": "SoLuong", "right": "DonGia"},
         "from_ref": "Bán hàng",
         "description": "Thành tiền = Số lượng × Đơn giá."},
    ],
    "output": [{"name": "Kết quả", "format": "xlsx", "description": "Bảng thành tiền",
                "columns": ["MaSP", "SoLuong", "DonGia", "ThanhTien"]}],
    "schedule": {"mode": "manual"},
}

_SALES_INPUT = [{
    "name": "Bán hàng", "kind": "file",
    "columns": ["MaSP", "SoLuong", "DonGia"],
    "sample_rows": [
        {"MaSP": "A", "SoLuong": 2, "DonGia": 10},
        {"MaSP": "B", "SoLuong": 3, "DonGia": 5},
    ],
}]
_SALES_EXPECTED = {
    "name": "Kết quả",
    "columns": ["MaSP", "SoLuong", "DonGia", "ThanhTien"],
    "sample_rows": [
        {"MaSP": "A", "SoLuong": 2, "DonGia": 10, "ThanhTien": 20},
        {"MaSP": "B", "SoLuong": 3, "DonGia": 5, "ThanhTien": 15},
    ],
}


# ── Synthetic dataset 2: ORDER MGMT — keep completed orders (filter, different op family) ──────

_ORDERS_INTAKE = {
    "goal": "Lọc đơn đã hoàn thành.",
    "sources": [
        {"name": "Đơn hàng", "kind": "file", "auth": "none", "role": "input",
         "description": "Danh sách đơn hàng."},
        {"name": "Đơn hoàn thành", "kind": "file", "auth": "none", "role": "output",
         "description": "Các đơn đã hoàn thành."},
    ],
    "sessions": [],
    "transforms": [
        {"op": "filter",
         "params": {"mode": "keep", "match": "all",
                    "conditions": [{"column": "TrangThai", "op": "==", "value": "Done"}]},
         "from_ref": "Đơn hàng", "description": "Chỉ giữ đơn có trạng thái Done."},
    ],
    "output": [{"name": "Đơn hoàn thành", "format": "xlsx", "description": "Đơn hoàn thành",
                "columns": ["MaDon", "TrangThai", "GiaTri"]}],
    "schedule": {"mode": "manual"},
}

_ORDERS_INPUT = [{
    "name": "Đơn hàng", "kind": "file",
    "columns": ["MaDon", "TrangThai", "GiaTri"],
    "sample_rows": [
        {"MaDon": "D1", "TrangThai": "Done", "GiaTri": 100},
        {"MaDon": "D2", "TrangThai": "WIP", "GiaTri": 200},
        {"MaDon": "D3", "TrangThai": "Done", "GiaTri": 300},
    ],
}]
_ORDERS_EXPECTED = {
    "name": "Đơn hoàn thành",
    "columns": ["MaDon", "TrangThai", "GiaTri"],
    "sample_rows": [
        {"MaDon": "D1", "TrangThai": "Done", "GiaTri": 100},
        {"MaDon": "D3", "TrangThai": "Done", "GiaTri": 300},
    ],
}


# ── helpers ────────────────────────────────────────────────────────────────────────────────


def _patch(monkeypatch, intake: dict, *, enabled: bool = True) -> dict[str, int]:
    """Patch the flag ON/OFF and stub the reused extractor to return ``intake``. Returns a
    call-counter dict so a test can assert the extractor was (not) invoked."""
    calls = {"extract": 0}

    def _fake_extract(_text, *, tenant_id="", locale="vi", **_kw):
        calls["extract"] += 1
        return {"ok": True, "data": {"intake": intake},
                "security_events": [], "redaction_report": {"skipped": True}}

    monkeypatch.setattr(engine, "extract_intake", _fake_extract)
    monkeypatch.setattr(
        "services.api.config_flags.intake_from_example_enabled",
        lambda *, tenant_id=None: enabled,
    )
    return calls


# ── 1. Contract-1 shape + verify=match (SALES) — R-2/R-3/R-4 ─────────────────────────────────


def test_sales_contract_shape_and_verified_match(monkeypatch):
    _patch(monkeypatch, _SALES_INTAKE)
    res = infer_intake_from_example(
        _SALES_INPUT, _SALES_EXPECTED, [], tenant_id=TENANT,
    )
    assert res["ok"] is True
    data = res["data"]
    # Contract-1 §b keys present.
    for key in ("intake", "mapped", "columns", "readiness", "verify"):
        assert key in data, f"missing Contract-1 key: {key}"
    # R-2: the intake is schema-valid + the mapper produced a proposal.
    assert validate_intake(data["intake"]) == []
    assert isinstance(data["mapped"].get("mapped"), list) and data["mapped"]["mapped"]
    # R-3: understanding table — one entry per expected output column, no op-chain leak.
    cols = {c["output_col"]: c for c in data["columns"]}
    assert set(cols) == {"MaSP", "SoLuong", "DonGia", "ThanhTien"}
    tt = cols["ThanhTien"]
    assert tt.get("formula") == "=SoLuong * DonGia"
    assert {s["file"] for s in tt["sources"]} == {"Bán hàng"}
    # R-4: verify-on-expected ran and the derived column MATCHES the expected (golden, not LLM).
    assert data["verify"]["ran"] is True
    # Contract-1 §b: match_pct is a 0–1 FRACTION (1.0 == full match), not a 0–100 percent.
    assert data["verify"]["match_pct"] == 1.0
    assert tt["verified"] == "match"
    assert tt["sample_expected"] == 20
    assert tt["sample_actual"] == 20
    assert data["readiness"]["ok"] is True


# ── 2. Second domain (REVENUE group-sum) via the SAME callable — R-9 generic proof ───────────


def test_orders_filter_verified_match(monkeypatch):
    _patch(monkeypatch, _ORDERS_INTAKE)
    res = infer_intake_from_example(
        _ORDERS_INPUT, _ORDERS_EXPECTED, [], tenant_id=TENANT,
    )
    assert res["ok"] is True
    data = res["data"]
    assert validate_intake(data["intake"]) == []
    assert {c["output_col"] for c in data["columns"]} == {"MaDon", "TrangThai", "GiaTri"}
    # The filter reproduces exactly the expected completed-order rows → objective match.
    assert data["verify"]["ran"] is True
    assert data["verify"]["match_pct"] == 1.0
    assert all(c["verified"] == "match" for c in data["columns"])


# ── 3. R-4: golden CATCHES a wrong expected — verified=mismatch, not a false match ───────────


def test_mismatch_is_caught_by_golden(monkeypatch):
    _patch(monkeypatch, _SALES_INTAKE)
    bad_expected = {
        "name": "Kết quả",
        "columns": ["MaSP", "SoLuong", "DonGia", "ThanhTien"],
        "sample_rows": [
            {"MaSP": "A", "SoLuong": 2, "DonGia": 10, "ThanhTien": 999},  # wrong
            {"MaSP": "B", "SoLuong": 3, "DonGia": 5, "ThanhTien": 15},
        ],
    }
    res = infer_intake_from_example(_SALES_INPUT, bad_expected, [], tenant_id=TENANT)
    assert res["ok"] is True
    cols = {c["output_col"]: c for c in res["data"]["columns"]}
    # The derived column is flagged mismatch by the deterministic golden diff (R-4).
    assert cols["ThanhTien"]["verified"] == "mismatch"
    assert res["data"]["verify"]["mismatch_columns"] >= 1
    assert res["data"]["verify"]["match_pct"] < 1.0
    # A correctly-passed-through column still matches.
    assert cols["SoLuong"]["verified"] == "match"


# ── 4. No sample data → honest "unknown" (fail-loud, never a false match) — R-4/OQ-3 ─────────


def test_no_samples_yields_unknown(monkeypatch):
    _patch(monkeypatch, _SALES_INTAKE)
    input_no_rows = [{"name": "Bán hàng", "kind": "file",
                      "columns": ["MaSP", "SoLuong", "DonGia"], "sample_rows": []}]
    expected_no_rows = {"name": "Kết quả",
                        "columns": ["MaSP", "SoLuong", "DonGia", "ThanhTien"], "sample_rows": []}
    res = infer_intake_from_example(input_no_rows, expected_no_rows, [], tenant_id=TENANT)
    assert res["ok"] is True
    assert res["data"]["verify"]["ran"] is False
    assert all(c["verified"] == "unknown" for c in res["data"]["columns"])


# ── 5. Flag OFF → FEATURE_DISABLED + engine is INERT (R-8 zero-impact) ───────────────────────


def test_flag_off_is_inert(monkeypatch):
    calls = _patch(monkeypatch, _SALES_INTAKE, enabled=False)
    res = infer_intake_from_example(_SALES_INPUT, _SALES_EXPECTED, [], tenant_id=TENANT)
    assert res["ok"] is False
    assert res["error"] == "FEATURE_DISABLED"
    # The extractor (LLM path) was never invoked — nothing downstream touched.
    assert calls["extract"] == 0


# ── 6. Extractor failure is propagated (fail-loud) ───────────────────────────────────────────


def test_extract_failure_propagates(monkeypatch):
    monkeypatch.setattr(
        "services.api.config_flags.intake_from_example_enabled",
        lambda *, tenant_id=None: True,
    )
    monkeypatch.setattr(engine, "extract_intake", lambda *a, **k: {
        "ok": False, "error": "LLM_UNAVAILABLE", "message_vi": "x",
        "security_events": [], "redaction_report": {},
    })
    res = infer_intake_from_example(_SALES_INPUT, _SALES_EXPECTED, [], tenant_id=TENANT)
    assert res["ok"] is False
    assert res["error"] == "LLM_UNAVAILABLE"


# ── 7. Grounded text grounds on REAL columns + sample values (Context, R-2) ──────────────────


def test_grounded_text_uses_real_columns_and_samples():
    text = build_grounded_text(_SALES_INPUT, _SALES_EXPECTED, [])
    assert "Bán hàng" in text
    for col in ("MaSP", "SoLuong", "DonGia", "ThanhTien"):
        assert col in text
    # A real sample value is echoed for grounding.
    assert "20" in text or "15" in text


# ── 8. Projection is deterministic + friendly (no op-chain/skill/DAG leak) — R-3 ─────────────


def test_projection_no_opchain_leak():
    cols = project_columns(_SALES_INTAKE, _SALES_EXPECTED,
                           {"masp": [{"file": "Bán hàng", "col": "MaSP"}]})
    for entry in cols:
        assert set(entry) <= {"output_col", "sources", "description", "formula"}
        # No skill/node/edge/op vocabulary in a friendly understanding-table entry.
        blob = str(entry).lower()
        for banned in ("skill", "edge", "node", "operations", "graph", "dag"):
            assert banned not in blob


# ── 9. D↔E boundary (cách B): BFF slot-adapter → engine pure-data inputs ─────────────────────


def _sales_session() -> dict:
    """A persisted wizard session with two sampled slots (input + expected), the shape the
    ``/sample-columns`` route writes (files[].row_sample)."""
    return {"intake_spec": {"sample_columns": {
        "intake:Đơn hàng": {"__slot__": "intake:Đơn hàng",
            "files": [{"filename": "don.csv", "columns": ["MaDon", "TrangThai", "GiaTri"],
                       "row_sample": [{"MaDon": "D1", "TrangThai": "Done", "GiaTri": 100},
                                      {"MaDon": "D2", "TrangThai": "WIP", "GiaTri": 200},
                                      {"MaDon": "D3", "TrangThai": "Done", "GiaTri": 300}]}],
            "columns": ["MaDon", "TrangThai", "GiaTri"]},
        "intake:Đơn hoàn thành": {"__slot__": "intake:Đơn hoàn thành",
            "files": [{"filename": "done.csv", "columns": ["MaDon", "TrangThai", "GiaTri"],
                       "row_sample": [{"MaDon": "D1", "TrangThai": "Done", "GiaTri": 100},
                                      {"MaDon": "D3", "TrangThai": "Done", "GiaTri": 300}]}],
            "columns": ["MaDon", "TrangThai", "GiaTri"]},
    }}}


def test_build_engine_inputs_from_slots_shape():
    from services.api._v2_setup_derive import build_engine_inputs_from_slots

    inputs, expected = build_engine_inputs_from_slots(
        _sales_session(), ["intake:Đơn hàng"], "intake:Đơn hoàn thành",
    )
    assert len(inputs) == 1
    src = inputs[0]
    # intake:<source> prefix stripped → friendly name; columns + rows resolved from files[].
    assert src["name"] == "Đơn hàng" and src["kind"] == "file"
    assert src["columns"] == ["MaDon", "TrangThai", "GiaTri"]
    assert len(src["sample_rows"]) == 3
    assert expected["name"] == "Đơn hoàn thành"
    assert len(expected["sample_rows"]) == 2


def test_build_engine_inputs_missing_slots_are_safe():
    from services.api._v2_setup_derive import build_engine_inputs_from_slots

    # No sampled data at all → empty inputs + empty expected (engine reports honest unknown).
    inputs, expected = build_engine_inputs_from_slots({}, ["nope"], "also-nope")
    assert inputs == []
    assert expected == {"name": "Kết quả", "columns": [], "sample_rows": []}


def test_slots_through_adapter_and_engine_verified_match(monkeypatch):
    """E↔B seam (cách B): session slots → adapter → engine → Contract-1 with objective verify."""
    from services.api._v2_setup_derive import build_engine_inputs_from_slots

    _patch(monkeypatch, _ORDERS_INTAKE)
    inputs, expected = build_engine_inputs_from_slots(
        _sales_session(), ["intake:Đơn hàng"], "intake:Đơn hoàn thành",
    )
    res = infer_intake_from_example(inputs, expected, [], tenant_id=TENANT)
    assert res["ok"] is True
    assert res["data"]["verify"]["ran"] is True
    assert res["data"]["verify"]["match_pct"] == 1.0
    assert all(c["verified"] == "match" for c in res["data"]["columns"])


# ── 10a. T-E5 §c.1: edited-intake verify-only — override skips LLM, re-verifies edits ────────


def test_intake_override_skips_llm_and_reverifies(monkeypatch):
    """A user-edited intake passed as ``intake_override`` → engine BYPASSES ``extract_intake``
    (no LLM), validates fail-loud, and re-runs the deterministic map→build→verify tail.
    We edit the derive op (mul → concat) and prove verify reflects the EDIT, not the LLM."""
    calls = _patch(monkeypatch, _SALES_INTAKE)  # this stub MUST NOT be called on the override path

    # User edits ThanhTien to be a concat of MaSP & SoLuong instead of the priced amount.
    edited = {
        **_SALES_INTAKE,
        "transforms": [
            {"op": "derive",
             "params": {"as": "ThanhTien", "kind": "concat", "left": "MaSP", "right": "SoLuong"},
             "from_ref": "Bán hàng", "description": "Ghép mã và số lượng."},
        ],
    }
    expected_concat = {
        "name": "Kết quả",
        "columns": ["MaSP", "SoLuong", "DonGia", "ThanhTien"],
        "sample_rows": [
            {"MaSP": "A", "SoLuong": 2, "DonGia": 10, "ThanhTien": "A2"},
            {"MaSP": "B", "SoLuong": 3, "DonGia": 5, "ThanhTien": "B3"},
        ],
    }
    res = infer_intake_from_example(
        _SALES_INPUT, expected_concat, [], tenant_id=TENANT, intake_override=edited,
    )
    assert res["ok"] is True
    # The LLM extractor was NEVER called — the user's edited intake was used verbatim.
    assert calls["extract"] == 0
    data = res["data"]
    # Contract-1 §b shape unchanged.
    for key in ("intake", "mapped", "columns", "readiness", "verify"):
        assert key in data
    # The intake returned is exactly the user's edit (never overwritten by inference).
    assert data["intake"]["transforms"][0]["params"]["kind"] == "concat"
    # Verify reflects the EDIT: the concat reproduces the edited-expected → objective match.
    assert data["verify"]["ran"] is True
    cols = {c["output_col"]: c for c in data["columns"]}
    assert cols["ThanhTien"]["verified"] == "match"


# ── 10b. T-E5: invalid override → fail-loud INVALID_INTAKE_OUTPUT (no build) ─────────────────


def test_intake_override_invalid_is_fail_loud(monkeypatch):
    calls = _patch(monkeypatch, _SALES_INTAKE)
    # ``transforms`` must be a list of op dicts; a bare string violates the schema.
    bad_intake = {**_SALES_INTAKE, "transforms": ["not-an-op"]}
    res = infer_intake_from_example(
        _SALES_INPUT, _SALES_EXPECTED, [], tenant_id=TENANT, intake_override=bad_intake,
    )
    assert res["ok"] is False
    assert res["error"] == "INVALID_INTAKE_OUTPUT"
    assert res.get("validation_errors")  # a complete, non-empty list of violations (fail-loud)
    # No LLM was called on the override path.
    assert calls["extract"] == 0


# ── 10c. T-E5: override=None → original LLM-inference branch unchanged (regression) ──────────


def test_intake_override_none_is_regression_safe(monkeypatch):
    _patch(monkeypatch, _SALES_INTAKE)
    baseline = infer_intake_from_example(_SALES_INPUT, _SALES_EXPECTED, [], tenant_id=TENANT)
    explicit_none = infer_intake_from_example(
        _SALES_INPUT, _SALES_EXPECTED, [], tenant_id=TENANT, intake_override=None,
    )
    assert baseline == explicit_none
    assert explicit_none["ok"] is True
    assert explicit_none["data"]["verify"]["match_pct"] == 1.0


def test_no_usecase_hardcode_in_source():
    root = Path(__file__).resolve().parents[1] / "runtime" / "ai"
    for fname in ("intake_from_example.py", "_intake_from_example_verify.py"):
        src = (root / fname).read_text(encoding="utf-8").lower()
        assert "zalopay" not in src
        assert "alepay" not in src


def test_two_pass_describe_has_plain_contract_and_no_verify(monkeypatch):
    monkeypatch.setattr(
        "services.api.config_flags.intake_from_example_enabled", lambda **_kw: True,
    )
    monkeypatch.setattr("services.api.config.llm_mock_enabled", lambda _value: True)
    res = columns_engine.describe_columns_from_example(
        _SALES_INPUT, _SALES_EXPECTED, [], tenant_id=TENANT,
    )
    assert res["ok"] is True
    assert [c["output_col"] for c in res["data"]["columns"]] == _SALES_EXPECTED["columns"]
    assert all(set(c) == {"output_col", "sources", "description"}
               for c in res["data"]["columns"])


def test_user_output_config_overrides_llm_delivery_and_preserves_columns(monkeypatch):
    monkeypatch.setattr(
        "services.api.config_flags.intake_from_example_enabled", lambda **_kw: True,
    )
    prompts = []
    monkeypatch.setattr(columns_engine, "extract_intake", lambda text, **_kw: prompts.append(text) or {
        "ok": True, "data": {"intake": _SALES_INTAKE}, "security_events": [],
        "redaction_report": {}})
    confirmed = [
        {"output_col": col,
         "sources": ([{"file": "Bán hàng", "col": col}]
                     if col in _SALES_INPUT[0]["columns"] else
                     [{"file": "Bán hàng", "col": "SoLuong"},
                      {"file": "Bán hàng", "col": "DonGia"}]),
         "description": f"Mô tả đã chốt cho {col}"}
        for col in _SALES_EXPECTED["columns"]
    ]
    res = columns_engine.build_team_from_columns(
        _SALES_INPUT, _SALES_EXPECTED, [], confirmed, tenant_id=TENANT,
        output_config={"format": "Excel", "filename": "bao-cao.xls"},
    )
    assert res["ok"] is True
    output = res["data"]["intake"]["output"][0]
    assert output["format"] == "xlsx" and output["filename"] == "bao-cao.xlsx"
    assert output["name"] == "Kết quả" and output["description"] == "Bảng thành tiền" and output["columns"] == _SALES_EXPECTED["columns"]
    assert res["data"]["definition"]["steps"]
    assert res["data"]["verify"]["match_pct"] == 1.0
    assert [c["description"] for c in res["data"]["columns"]] == [
        c["description"] for c in confirmed
    ]
    assert "Hãy điền IntakeSchema đầy đủ" in prompts[0]
    assert "Không sinh công thức, IntakeSchema" not in prompts[0]


def test_two_pass_rejects_fields_outside_plain_column_contract(monkeypatch):
    monkeypatch.setattr("services.api.config_flags.intake_from_example_enabled",
                        lambda **_kw: True)
    confirmed = [{"output_col": col, "sources": [], "description": "Mô tả"}
                 for col in _SALES_EXPECTED["columns"]]
    confirmed[0]["formula"] = "=MaSP"  # type: ignore[index]
    res = columns_engine.build_team_from_columns(_SALES_INPUT, _SALES_EXPECTED, [], confirmed,
                                                 tenant_id=TENANT)
    assert res["ok"] is False
    assert res["error"] == "INVALID_INTAKE_OUTPUT"
    assert "unexpected fields: formula" in res["validation_errors"][0]


def test_excel_output_alias_reaches_runtime_as_xlsx(monkeypatch):
    monkeypatch.setattr(
        "services.api.config_flags.intake_from_example_enabled", lambda **_kw: True,
    )
    monkeypatch.setattr(columns_engine, "extract_intake", lambda *_a, **_kw: {
        "ok": True, "data": {"intake": {**_ORDERS_INTAKE,
        "output": [{**_ORDERS_INTAKE["output"][0], "format": "Excel"}]}}})
    confirmed = [{"output_col": col, "sources": [{"file": "Đơn hàng", "col": col}],
                  "description": f"Giữ {col} của đơn hoàn thành"}
        for col in _ORDERS_EXPECTED["columns"]
    ]
    res = columns_engine.build_team_from_columns(
        _ORDERS_INPUT, _ORDERS_EXPECTED, [], confirmed, tenant_id=TENANT,
    )
    assert res["ok"] is True
    assert res["data"]["intake"]["output"][0]["format"] == "xlsx"
    report = next(step for step in res["data"]["definition"]["steps"]
                  if step["id"] == "report_output")["config"]["skill_spec"]
    assert report["operations"][0]["params"]["deliverables"][0]["format"] == "xlsx"
    assert res["data"]["verify"]["match_pct"] == 1.0


# ── Grounding density (VIỆC 2): row-count signal + richer sample values ──────────────────────


def test_grounded_text_carries_row_count_and_richer_sample_values():
    """The grounded text must echo the sample ROW COUNT per input source and for the expected
    output (the cardinality signal), and up to _MAX_SAMPLE_VALUES distinct values per column —
    proving the raised cap (8) surfaces more evidence than the old bound of 3."""
    rows = [{"Ma": f"SP{i}", "So": i} for i in range(10)]
    inputs = [{"name": "Kho", "kind": "file", "columns": ["Ma", "So"], "sample_rows": rows}]
    expected = {
        "name": "Rpt", "columns": ["Ma", "So"],
        "sample_rows": [{"Ma": "SP0", "So": 0}, {"Ma": "SP1", "So": 1}, {"Ma": "SP2", "So": 2}],
    }
    text = build_grounded_text(inputs, expected, [])
    # Row-count signal on BOTH the input source and the expected output.
    assert "10 dòng mẫu" in text
    assert "3 dòng mẫu" in text
    # Up to 8 distinct values echoed (SP0..SP7) — beyond the old 3-value cap — but bounded at 8.
    assert "SP7" in text
    assert "SP8" not in text and "SP9" not in text


def test_describe_pass_grounding_inherits_row_count():
    """The 3.1 describe pass builds its grounded prompt via ``_describe_grounded_text`` (which
    reuses build_grounded_text), so it inherits the SAME row-count + richer-sample grounding as
    the 3.3 build pass — both passes, per VIỆC 2. Pure function, no LLM/redaction/DB."""
    rows = [{"Ma": f"SP{i}", "So": i} for i in range(6)]
    inputs = [{"name": "Kho", "kind": "file", "columns": ["Ma", "So"], "sample_rows": rows}]
    expected = {"name": "Rpt", "columns": ["Ma", "So"],
                "sample_rows": [{"Ma": "SP0", "So": 0}, {"Ma": "SP1", "So": 1}]}
    text = columns_engine._describe_grounded_text(inputs, expected, [])
    assert "6 dòng mẫu" in text  # input row-count signal
    assert "2 dòng mẫu" in text  # expected row-count signal
    # describe-pass instruction is still appended (plain-language, no schema).
    assert "Chỉ mô tả BẰNG LỜI" in text


# ── Persona display-name lock (intake-lane == classic): skill_specs carry "An ..." ───────────


def test_build_team_from_columns_assigns_persona_display_names(monkeypatch):
    """build_team_from_columns → build_from_mapped assigns UNIQUE personal display names
    (assign_team_display_names) + syncs node labels (apply_names_to_nodes), exactly like the
    classic /intake/confirm lane. Locks the invariant: no built skill shows its RAW skill_id
    (transform_0_derive, report_output…). Traced through the persist boundary
    (session_blobs_from_definition) — the shape the wizard/activate consume."""
    from services.api._intake_activate_bridge import session_blobs_from_definition

    monkeypatch.setattr(
        "services.api.config_flags.intake_from_example_enabled", lambda **_kw: True,
    )
    monkeypatch.setattr(columns_engine, "extract_intake", lambda *_a, **_kw: {
        "ok": True, "data": {"intake": _SALES_INTAKE}, "security_events": [],
        "redaction_report": {}})
    confirmed = [
        {"output_col": col,
         "sources": ([{"file": "Bán hàng", "col": col}]
                     if col in _SALES_INPUT[0]["columns"] else
                     [{"file": "Bán hàng", "col": "SoLuong"},
                      {"file": "Bán hàng", "col": "DonGia"}]),
         "description": f"Mô tả đã chốt cho {col}"}
        for col in _SALES_EXPECTED["columns"]
    ]
    res = columns_engine.build_team_from_columns(
        _SALES_INPUT, _SALES_EXPECTED, [], confirmed, tenant_id=TENANT,
    )
    assert res["ok"] is True
    steps = res["data"]["definition"]["steps"]
    assert steps
    for step in steps:
        spec = (step.get("config") or {}).get("skill_spec") or {}
        name = spec.get("name") or ""
        assert name.startswith("An "), f"raw/blank name on {spec.get('skill_id')!r}: {name!r}"
        assert name != spec.get("skill_id")
        # node label → step.title synced to the persona name (one name across surfaces).
        assert step.get("title") == name

    # Persist boundary: the skill_specs the wizard/activate read carry the persona names,
    # NOT the raw ids — directly the shape the reported session (display_name=raw id) lacked.
    blobs = session_blobs_from_definition(res["data"]["definition"], analysis_hash=None)
    persisted = blobs["skill_specs"]
    assert persisted
    names = [s.get("name") or "" for s in persisted]
    assert all(n.startswith("An ") for n in names), names
    assert len(names) == len(set(names))  # unique within the team (R-6)


# ── T-E8: clusters in the same verify run + persisted-intake apply-fix ───────────────────────
