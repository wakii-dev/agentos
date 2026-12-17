"""TADS-69026 (chị Ngân, 2026-12-16): INC-06.1 — BU đổi mã đơn ở bình luận.

Ticket ghi mã A trên Description. BU báo đơn A đã xong, không cần hỗ trợ nữa, rồi bổ sung
mã B ở bình luận kèm ảnh cổng của đơn B. Máy vẫn lấy mã A nên kết luận sai đơn và báo
«ảnh trạng thái trên portal không khớp hãng của đơn».

Máy ĐỌC ĐƯỢC mã B (`latest_comment_code`) nhưng không dùng: `s03g_order_guard` chạy ở bước
24, TRƯỚC khi ảnh được OCR ở bước 28, nên không có gì để đối chiếu; cơ chế «mã mới thay mã
cũ» trước đây chỉ bật cho SR-22.1.

Exp của chị Ngân, làm đúng hai ý:
  1. đọc được mã đơn khớp với ảnh  → lấy mã mới, chạy tiếp
  2. không đối chiếu được          → comment nhờ BU cập nhật mã trên Description

Bước mới `s03o_order_pick` nằm giữa `s03i_req_classify` và `s03r_required`. Mọi nhánh mới
gác sau `use_case == 'INC-06.1'`: use case khác đi qua bước này mà giá trị không đổi.
KHÔNG đụng `s03g_order_guard` (chỗ chọn mã dùng chung) và KHÔNG đụng skill
`ams_ticket_required_check` (dùng chung W1/W2/W5/W6).
"""
import json
from pathlib import Path

from services.runtime.specs.expr_engine import evaluate

PACK = Path("services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json")
AUTH = Path("services/runtime/workforce_seed/packs/authoring/ams-w1-ticket-coordination.json")

OLD = "80006729301796176606344"   # mã trên Description (đơn đã xong)
NEW = "80006130321795590616525"   # mã BU bổ sung ở bình luận, cũng là mã trong ảnh


def _pack():
    return json.loads(PACK.read_text("utf-8"))


def _wf(d):
    return next(w for w in d["workflows"] if w.get("id") == "wf_ams_w1_01")


def _steps(d):
    return {s["id"]: s for s in _wf(d)["definition"]["steps"]}


def _table(d, name="ams_required_fields"):
    return next(t for t in d["tables"] if t["name"] == name)


def _pick(use_case, description, comments, image_texts, excluded_indexes="", order_code_in=None,
          carrier_ok_in="", carrier_all_in="1"):
    st = _steps(_pack())["s03o_order_pick"]
    col = {"use_case": use_case, "description": description, "comments": comments,
           "image_texts": [{"text": t} for t in image_texts],
           "excluded_indexes": excluded_indexes,
           "carrier_ok_in": carrier_ok_in, "carrier_all_in": carrier_all_in,
           "order_code_in": order_code_in if order_code_in is not None
           else (OLD if OLD in description else "")}
    for de in st["params"]["derivations"]:
        col[de["as"]] = evaluate(de["expr"], {"col": col})
    return col


DESC = f"Trang thai giao hang tren RSA khac nha van chuyen, nho kiem tra don sau:\n - {OLD} (Xanh SM)"
IMG_NEW = f"# trang thai van don tai nvc — ahamove\n| **ma don hang** | {NEW} |\n| **nvc** | ahamove |"
IMG_OLD = f"# trang thai van don tai nvc — xanh sm\n| **ma don hang** | {OLD} |\n| **nvc** | xanhsm |"
IMG_NO_CODE = "# trang thai van don tai nvc — ahamove\n| **nvc** | ahamove |\n| trang thai tai nvc | dang giao |"
BOT = "[~chiennd22] AMS đã tiếp nhận ticket TADS-69026. Để xử lý tiếp, nhờ anh/chị bổ sung/làm rõ: thiếu ảnh."


# ── Exp 1: mã mới khớp ảnh ⇒ lấy mã mới ─────────────────────────────────────
def test_tads_69026_comment_code_confirmed_by_image_replaces_description_code():
    c = _pick("INC-06.1", DESC,
              [{"body": BOT}, {"body": f"Bổ sung lại mã đơn {NEW}"}],
              [IMG_NEW], excluded_indexes="0")
    assert c["comment_code"] == NEW and c["image_codes"] == [NEW]
    assert c["code_is_new"] == 1 and c["code_replaced"] == NEW
    assert c["code_conflict"] == 0
    assert c["order_code"] == NEW and c["desc_sync_flag"] == "1"


def test_description_without_any_code_also_takes_the_confirmed_comment_code():
    c = _pick("INC-06.1", "Khong ghi ma don", [{"body": f"ma don {NEW}"}], [IMG_NEW])
    assert c["order_code"] == NEW and c["code_conflict"] == 0


# ── Exp 2: không đối chiếu được ⇒ xin cập nhật Description ──────────────────
def test_comment_code_not_in_image_asks_to_update_description():
    """Ảnh không mang mã B ⇒ máy KHÔNG tự đoán: bỏ trống order_code và hạ cờ để hỏi lại."""
    c = _pick("INC-06.1", DESC, [{"body": f"Bổ sung lại mã đơn {NEW}"}], [IMG_OLD])
    assert c["code_is_new"] == 1 and c["code_replaced"] == ""
    assert c["code_conflict"] == 1
    assert c["order_code"] == "" and c["desc_sync_flag"] == ""


def test_image_without_readable_code_also_asks_to_update_description():
    c = _pick("INC-06.1", DESC, [{"body": f"Bổ sung lại mã đơn {NEW}"}], [IMG_NO_CODE])
    assert c["code_conflict"] == 1 and c["desc_sync_flag"] == ""


# ── không đổi hành vi cũ ────────────────────────────────────────────────────
def test_comment_repeating_the_description_code_changes_nothing():
    c = _pick("INC-06.1", DESC, [{"body": f"ma don {OLD} nhe"}], [IMG_OLD])
    assert c["code_is_new"] == 0 and c["order_code"] == OLD and c["desc_sync_flag"] == "1"


def test_no_code_in_any_comment_changes_nothing():
    c = _pick("INC-06.1", DESC, [{"body": "nho team ho tro"}], [IMG_OLD])
    assert c["comment_code"] == "" and c["order_code"] == OLD and c["desc_sync_flag"] == "1"


def test_bot_comment_is_ignored():
    """Bình luận của AgentOS (excluded_indexes) không được coi là BU đổi mã."""
    c = _pick("INC-06.1", DESC, [{"body": f"AMS ghi nhan don {NEW}"}], [IMG_NEW],
              excluded_indexes="0")
    assert c["comment_code"] == "" and c["order_code"] == OLD and c["desc_sync_flag"] == "1"


def test_other_use_cases_untouched():
    """SR-22.1 có cơ chế riêng (sr221_order_code) — bước mới không được can thiệp."""
    c = _pick("SR-22.1", DESC, [{"body": f"ma moi {NEW}"}], [IMG_NEW])
    assert c["is_inc061"] == 0 and c["code_is_new"] == 0
    assert c["order_code"] == OLD and c["desc_sync_flag"] == "1"


# ── #3261b: mã đơn đã thay ⇒ không chấm ảnh cổng theo hãng của Description cũ ──────
def test_carrier_check_skipped_once_the_order_code_came_from_a_comment():
    """TADS-69026: Description ghi Xanh SM, đơn đang xử lý là Ahamove (mã mới từ bình luận).
    s03i vẫn tính carrier_ok_flag='' vì nó đọc hãng từ Description — nếu truyền thẳng thì
    ticket bị chặn bởi dòng image_carrier dù mã đơn đã nhận đúng."""
    c = _pick("INC-06.1", DESC,
              [{"body": f"Bổ sung lại mã đơn {NEW}"}], [IMG_NEW],
              carrier_ok_in="", carrier_all_in="")
    assert c["code_replaced"] == NEW
    assert c["carrier_ok_eff"] == "1" and c["carrier_all_eff"] == "1"


def test_carrier_check_kept_when_the_order_code_did_not_change():
    """Không thay mã ⇒ Description vẫn mô tả đúng đơn ⇒ giữ nguyên kết quả của s03i."""
    c = _pick("INC-06.1", DESC, [{"body": "nho team ho tro"}], [IMG_OLD],
              carrier_ok_in="", carrier_all_in="")
    assert c["code_replaced"] == ""
    assert c["carrier_ok_eff"] == "" and c["carrier_all_eff"] == ""


def test_carrier_check_kept_on_conflict():
    """Lệch mã mà không đối chiếu được ảnh ⇒ không thay mã ⇒ không bỏ qua kiểm hãng."""
    c = _pick("INC-06.1", DESC, [{"body": f"Bổ sung lại mã đơn {NEW}"}], [IMG_OLD],
              carrier_ok_in="", carrier_all_in="1")
    assert c["code_conflict"] == 1 and c["carrier_ok_eff"] == ""


# ── nối dây + bảng + phạm vi ────────────────────────────────────────────────
def test_step_runs_after_image_ocr_and_before_required_check():
    d = _pack()
    order = [s["id"] for s in _wf(d)["definition"]["steps"]]
    assert order.index("s03i_req_classify") < order.index("s03o_order_pick") < order.index("s03r_required")
    assert "s03o_order_pick" in _steps(d)["s03r_required"]["depends_on"]


def test_required_check_reads_the_picked_code():
    prov = _steps(_pack())["s03r_required"]["inputs"]["rows"][0]["provided"]
    assert prov["order_code"] == "${s03o_order_pick.rows_derived.0.order_code?}"
    assert prov["order_code_desc_sync"] == "${s03o_order_pick.rows_derived.0.desc_sync_flag || ''}"
    assert prov["image_carrier"] == "${s03o_order_pick.rows_derived.0.carrier_ok_eff || ''}"
    assert prov["image_carrier_all"] == "${s03o_order_pick.rows_derived.0.carrier_all_eff || ''}"


def test_order_code_desc_sync_row_exists():
    row = next(r for r in _table(_pack())["rows"]
               if r["use_case"] == "INC-06.1" and r["field"] == "order_code_desc_sync")
    assert "cập nhật lại mã đơn cần hỗ trợ trên Description" in row["ask"]
    assert row["source"] == "" and row["pattern"] == "" and row["image_row"] == ""


def test_shared_order_guard_untouched():
    """s03g_order_guard là chỗ chọn mã dùng chung (SR-22.1 / SR-23.3 / …) — không được sửa."""
    g = _steps(_pack())["s03g_order_guard"]
    assert g["depends_on"] == ["s03l_line_values"]
    expr = next(de["expr"] for de in g["params"]["derivations"] if de["as"] == "order_code")
    assert expr == "col['order_code_in'] if not col['ev'] else (col['cands'][0] if len(col['cands']) == 1 else '')"


def test_shared_required_check_skill_untouched():
    # #3259: W1-01 pins 1.7.0 (= 1.6.0 + column sources, used only by SR-06.1/07.1/08.1 rows);
    # 1.6.0 itself is unchanged (test_ams_3259 hashes it against ci)
    assert _steps(_pack())["s03r_required"]["skill_ref"]["version"] == "1.7.0"


def test_versions_pinned():
    d = _pack()
    auth = json.loads(AUTH.read_text("utf-8"))
    assert _wf(d)["version"] == auth["workflows"]["wf_ams_w1_01"]["version"] == "1.161.0"
    assert _table(d)["version"] == "1.59.0"
