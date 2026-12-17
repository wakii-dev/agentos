"""#3263 (TADS-68998): W1-01 1.158.0–1.159.0 hỏng UNRESOLVED_REFERENCE với mọi ticket không phải INC-06.1.

`s03o_order_pick` (không có guard) đọc BẮT BUỘC `${s03i_req_classify.rows_derived.0.image_texts}`,
mà `s03i_req_classify` có guard `use_case == 'INC-06.1'` nên không chạy với use case khác
⇒ tham chiếu không giải được. Hồi quy từ !1615 (#3256).

Gốc lỗi là lớp chung: bước KHÔNG guard đọc output bắt buộc của bước CÓ guard. Test (a) chặn cả lớp
trên mọi bước của W1-01; test (b)/(c) khoá hành vi của `s03o_order_pick` khi `image_texts` vắng.
"""
import json
import re
from pathlib import Path

from services.runtime.specs.expr_engine import evaluate

PACK = Path("services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json")
AUTH = Path("services/runtime/workforce_seed/packs/authoring/ams-w1-ticket-coordination.json")

CODE_A = "80006729301796176606344"   # mã trên Description
CODE_B = "80006130321795590616525"   # mã BU bổ sung ở bình luận (và trong ảnh)

_REF = re.compile(r"\$\{([^}]*)\}")


def _pack():
    return json.loads(PACK.read_text("utf-8"))


def _wf(d):
    return next(w for w in d["workflows"] if w.get("id") == "wf_ams_w1_01")


def _steps(d):
    return {s["id"]: s for s in _wf(d)["definition"]["steps"]}


def _pick(use_case, image_texts):
    """Chạy các derivation của s03o_order_pick; image_texts=None mô phỏng tham chiếu tuỳ chọn không giải được."""
    st = _steps(_pack())["s03o_order_pick"]
    description = f"Kiem tra don sau:\n - {CODE_A}"
    col = {"use_case": use_case, "description": description,
           "comments": [{"body": f"Bổ sung lại mã đơn {CODE_B}"}],
           "image_texts": image_texts,
           "excluded_indexes": "",
           "carrier_ok_in": "", "carrier_all_in": "1",
           "order_code_in": CODE_A}
    for de in st["params"]["derivations"]:
        col[de["as"]] = evaluate(de["expr"], {"col": col})
    return col


# ── lớp lỗi: bước không guard đọc bắt buộc output của bước có guard ───────────
def test_no_unguarded_step_requires_a_guarded_step_output():
    steps = _steps(_pack())
    guarded = {sid for sid, s in steps.items() if s.get("guard")}
    bad = []
    for sid, s in steps.items():
        if s.get("guard"):
            continue
        for ref in _REF.findall(json.dumps(s.get("inputs", {}), ensure_ascii=False)):
            head, _, path = ref.strip().partition(".")
            if head in guarded and not (path.rstrip().endswith("?") or "||" in ref):
                bad.append((sid, head, "${" + ref + "}"))
    assert not bad, f"bước không guard đọc bắt buộc output của bước có guard: {bad}"


# ── s03o_order_pick khi s03i_req_classify bị bỏ qua ───────────────────────────
def test_non_inc061_ticket_keeps_order_code_when_image_step_is_skipped():
    c = _pick("SR-08.1", None)
    assert c["image_codes"] == []
    assert c["order_code"] == CODE_A
    assert c["desc_sync_flag"] == "1"
    assert c["code_conflict"] == 0


def test_inc061_still_resolves():
    """Hành vi #3256 giữ nguyên: INC-06.1 có ảnh mang mã B ⇒ lấy mã B."""
    c = _pick("INC-06.1", [{"text": f"| **ma don hang** | {CODE_B} |"}])
    assert c["image_codes"] == [CODE_B]
    assert c["order_code"] == CODE_B
    assert c["desc_sync_flag"] == "1" and c["code_conflict"] == 0


def test_version():
    auth = json.loads(AUTH.read_text("utf-8"))
    assert _wf(_pack())["version"] == "1.163.1"
    assert auth["workflows"]["wf_ams_w1_01"]["version"] == "1.163.1"
