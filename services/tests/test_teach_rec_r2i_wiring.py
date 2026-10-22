"""Golden round 2 · R2-I — the cross-wiring between the analysis gate (R2-Y) and the
composer (R2-X) (spec ``teach-recorded-workflow-e2e`` R-2 / R-9, D-2). Synthetic, generic
texts (warehouse / HR words); pure tests — no network, no model.

Red when removed (each verified by reverting the named piece):
* ``_analysis_grounding.written_headers`` stamp in ``ground_analysis`` → the header lines a
  person pasted never reach placement, so a rule sketched after the reconcile stays there;
* the file-name condition for ``,`` / ``;`` cells → a prose step "Bước 1: tải, lọc" becomes
  a header;
* ``team_compose`` ``sketched`` from ``grounding.ops.sketched`` → an analysis whose ops were
  all dropped gets the invented default transform + detect;
* ``_compose_sources`` regate on REAL sample headers only → a rule on a column the person
  wrote (not in any pasted header) is asked at compose time.
"""
from __future__ import annotations

from services.runtime.ai._analysis_grounding import ground_analysis, written_headers
from services.runtime.ai.team_compose import compose_team_from_analysis

OUT = {"name": "Báo cáo kết quả", "type": "file", "role": "output", "format": "xlsx",
       "description": "File kết quả"}


def _upload(name: str) -> dict:
    return {"name": name, "type": "file", "role": "input", "access_method": "upload",
            "description": f"File {name}"}


def _analysis(sources: list[dict], ops: list[dict]) -> dict:
    return {"domain_detected": "ops", "confidence": 0.9, "summary": "Quy trình kiểm tra",
            "data_sources": [*sources, OUT], "business_rules": [], "decision_points": [],
            "human_gates": [], "detailed_operations": ops}


def _compose(analysis: dict) -> dict:
    result = compose_team_from_analysis(analysis, name="Thử")
    assert result["ok"], result
    return result["data"]


def _types(data: dict) -> dict[str, str]:
    return {n["id"]: n["type"] for n in data["current_graph"]["nodes"]}


# ── Context: header lines the person pasted ────────────────────────────────


def test_written_headers_reads_pasted_header_lines_verbatim():
    text = ("Cuối tuần em tải tồn kho và sổ kho rồi đối chiếu.\n"
            "File mẫu (dòng tiêu đề):\n"
            "- ton_kho_thuc_te.xlsx: Mã hàng | Số lượng tồn | Trạng thái hàng\n"
            "* so_kho.csv: Mã hàng; Tồn sổ sách\n"
            "2) bang_luong.xlsx: Mã NV, Họ tên, Lương cơ bản\n"
            "Bước 1: tải file, lọc dòng, gộp lại\n"
            "Ghi chú: em làm việc này mỗi tuần")
    assert written_headers(text) == [
        {"file": "ton_kho_thuc_te.xlsx", "columns": ["Mã hàng", "Số lượng tồn", "Trạng thái hàng"]},
        {"file": "so_kho.csv", "columns": ["Mã hàng", "Tồn sổ sách"]},
        {"file": "bang_luong.xlsx", "columns": ["Mã NV", "Họ tên", "Lương cơ bản"]}]


def test_ground_analysis_stamps_the_written_headers():
    text = "Em lọc tồn kho.\n- ton_kho.xlsx: Mã hàng | Số lượng tồn"
    grounded, _ = ground_analysis(_analysis([_upload("Tồn kho")], []), text)
    # review-patch PA: ``instructed`` = the file is also named on an instruction line
    # (here only the pasted header line carries it — ``_sample_sources``).
    assert grounded["grounding"]["headers"] == [
        {"file": "ton_kho.xlsx", "columns": ["Mã hàng", "Số lượng tồn"], "instructed": False}]
    plain, _ = ground_analysis(_analysis([_upload("Tồn kho")], []), "Em lọc tồn kho.")
    assert "headers" not in plain["grounding"]


TEXT = ("Mỗi tuần em tải tồn kho thực tế và sổ kho kế toán, bỏ hàng có Trạng thái hàng là "
        "ngừng bán, rồi đối chiếu hai bên theo Mã hàng và xuất file chênh lệch.\n"
        "File mẫu đính kèm (dòng tiêu đề):\n"
        "- ton_kho_thuc_te.xlsx: Mã hàng | Số lượng tồn | Trạng thái hàng\n"
        "- so_kho_ke_toan.xlsx: Mã hàng | Tồn sổ sách")


def test_a_pasted_header_places_a_rule_before_the_reconcile():
    """The model sketched the cleaning AFTER the reconcile, with no usable ``applies_to``;
    the column it names is in exactly one pasted header ⇒ it runs on that stream."""
    raw = _analysis([_upload("Tồn kho thực tế"), _upload("Sổ kho kế toán")], [
        {"kind": "reconcile", "quote": "đối chiếu hai bên theo Mã hàng",
         "description": "đối chiếu theo Mã hàng"},
        {"kind": "transform", "quote": "bỏ hàng có Trạng thái hàng là ngừng bán",
         "description": "bỏ hàng ngừng bán",
         "rule": {"type": "filter", "keep": True, "columns": ["Trạng thái hàng"], "operator": "ne",
                  "values": ["ngừng bán"]}}])
    analysis, _ = ground_analysis(raw, TEXT)
    assert analysis["detailed_operations"][1]["grounded"] is True
    data = _compose(analysis)
    types = _types(data)
    reconcile = next(i for i, t in types.items() if t == "reconcile")
    feeds = {e["source"] for e in data["current_graph"]["edges"] if e["target"] == reconcile}
    assert any(types[f] == "transform" for f in feeds)
    after = {e["target"] for e in data["current_graph"]["edges"] if e["source"] == reconcile}
    assert not any(types.get(a) == "transform" for a in after)
    assert not data["rule_questions"]


def test_a_rule_on_a_written_column_outside_the_pasted_header_is_still_built():
    """Compose-time regate reads REAL sample headers only: a column the person wrote in
    the text (here not in the pasted header line) was grounded at analysis time and is
    not re-asked because a written header line lacks it."""
    text = ("Em tải tồn kho, bỏ hàng có Trạng thái hàng là ngừng bán rồi xuất file.\n"
            "- ton_kho.xlsx: Mã hàng | Số lượng tồn")
    raw = _analysis([_upload("Tồn kho")], [
        {"kind": "transform", "quote": "bỏ hàng có Trạng thái hàng là ngừng bán",
         "description": "bỏ hàng ngừng bán",
         "rule": {"type": "filter", "keep": True, "columns": ["Trạng thái hàng"], "operator": "ne",
                  "values": ["ngừng bán"]}}])
    analysis, _ = ground_analysis(raw, text)
    data = _compose(analysis)
    assert "transform" in _types(data).values()
    assert not data["rule_questions"]


# ── Validation: every sketched op dropped ⇒ nothing invented ───────────────


def test_all_ops_dropped_composes_an_empty_chain_not_the_default():
    raw = _analysis([_upload("Tồn kho")], [
        {"kind": "transform", "description": "chuẩn hoá dữ liệu"},
        {"kind": "detect", "quote": "kiểm tra bất thường", "description": "tìm bất thường"}])
    analysis, _ = ground_analysis(raw, "Em tải file tồn kho rồi xuất báo cáo.")
    assert analysis["detailed_operations"] == []
    assert analysis["grounding"]["ops"]["sketched"] == 2
    types = set(_types(_compose(analysis)).values())
    assert not types & {"transform", "detect"}
