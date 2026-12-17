"""#2333 (spec ams-use-case-contract R-2 / K3, B approve 2026-11-19): required ticket data has ONE
source for every use case — table ``ams_required_fields`` (pack W1) — and W1-01 checks it
for every routed use case through the shared skill ``ams_ticket_required_check``.

Root (reproduced on FADS-52329, INC-08.1, no image): W1-01 ``run_8c2291fbb0bb4411``
``s03_evaluator`` verdict ``valid=1`` — its "missing data" rules were written per use-case code
(INC-01.1 / 05.1 / 16.x, SR-06..10, the INC-03.1 image), so a use case outside the list was never
asked; the use case ``run_bd7fee0d57a64271`` stopped degraded without tagging the reporter.

Fix: W1-01 1.49.0 ``s03r_required`` (the skill the intake block ``ib_required`` already runs)
reads the table BY NAME on the routed use case; ``s03_evaluator`` keeps ONE presence check
``missing_fields``; the old rules are table rows (ask = the old reason, so the ask-back text — and
``posted_before`` on a comment already on a ticket — is unchanged); ``s03b_ask_reasons`` builds
the ask-back text from the missing rows. Red when reverted: every test below (no ``s03r_required``
step / per-use-case checks back). Offline, no DB: the steps run on the real interpreter.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

from services.tests._pack_step_params import effective_steps

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services" / "runtime" / "workforce_seed" / "packs"
W1 = PACKS / "ams-w1-ticket-coordination.json"
W2 = PACKS / "ams-w2-order-payment-investigation.json"
TABLE = "ams_required_fields"
IMG = [{"id": "1", "filename": "loi.png", "mime_type": "image/png"}]
ORDER_SO = "99000000000000000000901"  # synthetic 23-digit code (also 20–25 digits)
ASK_STEPS = ("s04_approval", "s05_jira_add_comment")


def _load(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))


def _w1_tables() -> dict[str, list[dict]]:
    return {t["name"]: t["rows"] for t in _load(W1)["tables"]}


def _rows() -> list[dict]:
    return _w1_tables()[TABLE]


def _wf() -> dict:
    return next(w for w in _load(W1)["workflows"] if w["id"] == "wf_ams_w1_01")


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in effective_steps(_wf()["definition"]["steps"])}


def _routes() -> dict[str, str]:
    return {r["use_case"]: r["workflow_id"] for r in _w1_tables()["ams_use_case_routes"]
            if r["workflow_id"]}


def _library():
    if str(ROOT / "scripts") not in sys.path:
        sys.path.insert(0, str(ROOT / "scripts"))
    from _pack_lint_context import build_context

    return build_context().library


@pytest.fixture(scope="module")
def lib():
    return _library()


def _derive(step: dict, vars_: dict) -> dict:
    """A ``derive_column`` step on its inputs resolved like the executor does (tables bound
    BY NAME as install binds them, ``data_flow.bind_tables``)."""
    from services.runtime.executor import _resolve_value
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine
    from services.runtime.workforce_seed.data_flow import bind_tables

    tables = _w1_tables()
    inputs = bind_tables(step["inputs"], {
        TABLE: _rows(),
        "ams_line_evidence": tables["ams_line_evidence"],
        "ams_data_export_template_words": tables["ams_data_export_template_words"],
    })
    row = _resolve_value(inputs["rows"][0], vars_)
    if step.get("id") in ("s03r_required", "s03x_export_check"):  # #2613: the PINNED version
        from services.runtime.skills.contract_trial import bind_usage
        from services.runtime.specs.interpreter import Interpreter

        ref = step["skill_ref"]
        entry = next(e for e in _load(PACKS / "library-ams-intake.json")["skills"]
                     if (e["skill_id"], e["version"]) == (ref["skill_id"], ref["version"]))
        out = asyncio.run(Interpreter().run_skill_spec(bind_usage(entry, {}),
                                                       {"rows": pd.DataFrame([row])}))
        return out.outputs["rows_derived"].to_dict("records")[0]
    out = asyncio.run(derive_column.execute(step["params"], pd.DataFrame([row]),
                                            OpContext(expr=ExprEngine())))
    return out.iloc[0].to_dict()


def _verdict(lib, vars_: dict) -> dict:
    from services.runtime.executor import _resolve_value
    from services.runtime.skills.contract_trial import bind_usage
    from services.runtime.specs.interpreter import Interpreter

    step = _steps()["s03_evaluator"]
    facts = _resolve_value(step["inputs"]["facts"][0], vars_)
    ref = step["skill_ref"]
    spec = bind_usage(lib[(ref["skill_id"], ref["version"])], step["params"])
    out = asyncio.run(Interpreter().run_skill_spec(
        spec, {"facts": pd.DataFrame([facts])}, extra={"run_id": "t", "step_id": "t"}))
    return out.outputs["verdict"]


def _run(lib, use_case: str, *, extracted: dict | None = None, text: str = "",
         attachments: list | None = None, comments: list | None = None,
         access_username: str = "", monitor: str = "66096", project: str = "TADS",
         agent_comment_times: list | None = None) -> dict:
    """W1-01 from s03r_required to s05a_ask_text for one ticket (upstream steps as data)."""
    steps = _steps()
    route = _routes().get(use_case, "")
    vars_ = {
        "ticket": {"key": f"{project}-1"},
        "s03r_required_agent_comments": {"rows": agent_comment_times or []},
        "s01a_jira_get_issue": {"summary": "Ticket mẫu", "description": text,
                                "comments": comments or [], "attachments": attachments or [],
                                "monitor_email": "mon@example.com", "reporter_name": "nvmau02",
                                "issuetype": "Incident"},
        "s02_detect": {"extraction": {"data": dict(extracted or {})}},
        "s07a_project_key": {"rows_derived": [{"use_case": use_case, "route_note": "",
                                               "access_username": access_username, "project_key": project}]},
        "s07b_route": {"rows_mapped": [{"workflow_id": route, "needs_confirmation": 0}]},
        "s08j_access_login_state": {"rows_derived": [{"any_ready": 1}]},
    }
    if agent_comment_times:
        from services.tests._ams_required_check import required_check
        history = required_check([dict(summary="", description="", comments=comments or [], required=[],
                                       provided={}, attachments=[], use_case="", agent_comment_times=agent_comment_times)])
        vars_["s03l_comment_history"] = {"rows_derived": history}
    vars_["s03l_line_values"] = {"rows_derived": [_derive(steps["s03l_line_values"], vars_)]}
    vars_["s03g_order_guard"] = {"rows_derived": [_derive(steps["s03g_order_guard"], vars_)]}
    # TADS-68600: INC-06.1 ảnh được phân loại ở s03i_* (OCR). Unit test không có ảnh thật ⇒ không
    # OCR (items []) ⇒ s03i_req_classify rơi về fallback ĐẾM ảnh (hành vi như cổng cũ). Ca phân loại
    # RSA/NVC bằng OCR được phủ ở test_ams_2960_inc061_image_type.py.
    vars_["s03i_req_image_source"] = {"rows_derived": [_derive(steps["s03i_req_image_source"], vars_)]}
    vars_["s03i_req_image_ocr"] = {"items": []}
    vars_["s03i_req_classify"] = {"rows_derived": [_derive(steps["s03i_req_classify"], vars_)]}
    # #3259: the export pre-check + verdict feed provided.export_rule / export_template (no model)
    vars_["s03x_export_check"] = {"rows_derived": [_derive(steps["s03x_export_check"], vars_)]}
    vars_["s03x_export_model"] = {"skipped": True}
    vars_["s03x_export_verdict"] = {"rows_derived": [_derive(steps["s03x_export_verdict"], vars_)]}
    vars_["s03r_required"] = {"rows_derived": [_derive(steps["s03r_required"], vars_)]}
    vars_["s03r_required_values"] = {"rows_derived": [_derive(steps["s03r_required_values"], vars_)]}
    vars_["s03_evaluator"] = {"verdict": _verdict(lib, vars_)}
    vars_["s03b_ask_reasons"] = {"rows_derived": [_derive(steps["s03b_ask_reasons"], vars_)]}
    vars_["s05a_ask_text"] = {"rows_derived": [_derive(steps["s05a_ask_text"], vars_)]}
    # the Monitor gate already passed (an AMS Monitor on the ticket — #2332 runs it first)
    vars_["s07d_fields"] = {"rows_derived": [{"applies": 1, "monitor": monitor,
                                              "assign_pending": False}]}
    return vars_


def _guard(step_id: str, vars_: dict) -> bool | None:
    from services.runtime.specs.guard import eval_guard_tristate

    return eval_guard_tristate(_steps()[step_id]["guard"], vars_)


#: The 13 presence rules W1-01 1.48.0 hard-coded in s03_evaluator: (use case, extracted
#: field, old reason). Each is now a table row whose ``ask`` is the old reason verbatim.
OLD_RULES = [
    ("INC-01.1", "order_code", "thiếu mã đơn hàng"),
    ("INC-05.1", "order_code", "thiếu mã đơn hàng"),
    ("INC-16.1", "order_code", "thiếu mã đơn hàng"),
    ("INC-01.1", "payment_method", "thiếu hình thức thanh toán"),
    ("INC-16.2", "return_order_code", "thiếu mã đơn trả hàng"),
    # #2613 (spec ams-sr-data-export R-3): the «xuất data» set is purpose · period · rule · template
    # (the template row is an attachment, given below); approval / requester mail rows are gone
    *[(uc, f, r) for uc in ("SR-06.1", "SR-07.1", "SR-08.1") for f, r in (
        ("export_purpose", "thiếu mục đích xuất dữ liệu"),
        ("export_period", "thiếu thời gian cần xuất"),
        # #3259: the rule ask carries an example of writing it per column
        ("export_rule", "thiếu rule lấy data (ghi theo từng cột, vd «Mã sản phẩm: chỉ lấy sku bán trong "
                        "chương trình»)"))],
    # #2757 (a02764599, sheet v02): the four old SR-09.1 rows are gone, replaced by five text rows
    # (system · inside_code · email · job_title · purpose) pinned in test_ams_2757_sr091_w1.py
]


def _all_extracted(use_case: str) -> dict:
    return {f: "giá trị mẫu" for uc, f, _ in OLD_RULES if uc == use_case}


#: #2613: a use case whose row needs a template file (``source = template_attachment``) gets one.
TEMPLATE = {"SR-06.1", "SR-07.1", "SR-08.1"}
XLSX = [{"id": "2", "filename": "mau.xlsx",
         "mime_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}]


@pytest.mark.parametrize(("use_case", "field", "reason"), OLD_RULES)
def test_every_old_presence_rule_gives_the_same_verdict_from_the_table(lib, use_case, field,
                                                                      reason):
    """One field missing ⇒ blocked, the ask-back text is exactly the old reason; filled ⇒ the
    use case goes on (s07c) — as the per-use-case rule did."""
    missing = {k: v for k, v in _all_extracted(use_case).items() if k != field}
    files = XLSX if use_case in TEMPLATE else None
    got = _run(lib, use_case, extracted=missing, attachments=files)
    verdict = got["s03_evaluator"]["verdict"]
    assert (verdict["blocked"], verdict["by_check"]["missing_fields"]) == (1, 1)
    assert got["s03b_ask_reasons"]["rows_derived"][0]["ask_text"] == reason
    assert [_guard(s, got) for s in ASK_STEPS] == [True, True]
    assert _guard("s07c_action", got) is False
    full = _run(lib, use_case, extracted=_all_extracted(use_case), attachments=files)
    assert full["s03_evaluator"]["verdict"]["blocked"] == 0
    assert _guard("s07c_action", full) is True and _guard("s05_jira_add_comment", full) is False


def test_the_old_inc_03_1_image_rule_and_sr_10_1_account_rule_are_rows(lib):
    old_img = "thiếu ảnh chụp giao dịch thanh toán (chuyển khoản/QR/ví) của đơn"
    no_img = _run(lib, "INC-03.1", text=f"Mã đơn {ORDER_SO}")
    assert no_img["s03b_ask_reasons"]["rows_derived"][0]["ask_text"] == old_img
    assert _run(lib, "INC-03.1", text=f"Mã đơn {ORDER_SO}",
                attachments=IMG)["s03_evaluator"]["verdict"]["blocked"] == 0
    old_user = ("thiếu tài khoản cần cấp quyền — ghi rõ username Jira (mã nhân viên) của người "
                "được cấp, ví dụ «User: 12345»")
    no_user = _run(lib, "SR-10.1")
    asks = no_user["s03b_ask_reasons"]["rows_derived"][0]["ask_text"].split("; ")
    assert asks[-1] == old_user and no_user["s03_evaluator"]["verdict"]["by_check"][
        "missing_fields"] == 1
    # the SR-10.1 verification rules stay in the evaluator, in their old order, before the field
    assert asks[0].startswith("thiếu xác nhận đồng ý cấp quyền")
    with_user = _run(lib, "SR-10.1", access_username="90002")
    assert with_user["s03_evaluator"]["verdict"]["by_check"]["missing_fields"] == 0


def test_inc_08_1_without_an_image_asks_the_reporter_once_and_waits(lib):
    """FADS-52329: INC-08.1 + Monitor + order code, no image ⇒ s03r says the image is missing,
    s03 blocked, s04 + s05 comment [~reporter] (ticket keeps its status: no transition step on
    this branch), s07c does NOT run."""
    got = _run(lib, "INC-08.1", text=f"Đơn {ORDER_SO} không hoàn tất")
    req = got["s03r_required"]["rows_derived"][0]
    assert (req["has_rules"], req["complete"], req["missing_text"]) == (1, 0,
                                                                     "ảnh/clip lỗi đính kèm")
    assert got["s03_evaluator"]["verdict"]["blocked"] == 1
    ask = got["s05a_ask_text"]["rows_derived"][0]
    assert ask["body"] == ("[~nvmau02] AMS đã tiếp nhận ticket TADS-1. Để xử lý tiếp, nhờ anh/chị "
                           "bổ sung/làm rõ: thiếu ảnh/clip lỗi đính kèm.")
    assert ask["posted_before"] == 0
    assert [_guard(s, got) for s in ASK_STEPS] == [True, True]
    assert _guard("s07c_action", got) is False
    writes = [s["id"] for s in _wf()["definition"]["steps"]
              if "jira_update_issue" in str((s.get("skill_ref") or {}).get("skill_id"))]
    assert writes == []  # W1-01 never transitions the ticket: it keeps its status


def test_inc_08_1_with_the_image_and_the_order_code_goes_to_the_use_case(lib):
    got = _run(lib, "INC-08.1", text=f"Đơn {ORDER_SO} không hoàn tất", attachments=IMG)
    assert got["s03r_required"]["rows_derived"][0]["complete"] == 1
    assert got["s03_evaluator"]["verdict"]["blocked"] == 0
    assert _guard("s07c_action", got) is True
    assert [_guard(s, got) for s in ASK_STEPS] == [False, False]
    no_code = _run(lib, "INC-08.1", text="Đơn DH-MAU-1 không hoàn tất", attachments=IMG)
    assert no_code["s03r_required"]["rows_derived"][0]["missing_text"] == \
        "mã đơn hàng (số đơn 20–25 chữ số)"


#: #2683: a Long Châu order code (23 digits) for INC-06.1.
ORDER_LC = "99001000000000000000608"


def test_inc_06_1_without_the_carrier_portal_image_asks_the_reporter(lib):
    """#2683 (AMS 03/12/2026, sheet INC-06.1 Bước 2.1): order code but no image ⇒ ask for the images,
    s07c does NOT run. TADS-68538 (09/12): ONE image (RSA only) is not enough either — 2 images."""
    ask = ("[~nvmau02] AMS đã tiếp nhận ticket TADS-1. Để xử lý tiếp, nhờ anh/chị bổ sung/làm rõ: "
           "thiếu ảnh — nhờ đính kèm đủ 2 ảnh: trạng thái đơn trên RSA và trạng thái trên portal nhà vận chuyển.")
    for attachments in ([], IMG, [*IMG, {"id": "9", "filename": "TADS-1-run_0123456789abcdef.png",
                                         "mime_type": "image/png"}]):  # AgentOS's own image does not count
        got = _run(lib, "INC-06.1", text=f"Đơn {ORDER_LC} lệch trạng thái giao hàng với nhà vận chuyển",
                   attachments=attachments)
        req = got["s03r_required"]["rows_derived"][0]
        assert (req["has_rules"], req["complete"], req["missing_text"]) == (
            1, 0, "ảnh trạng thái đơn trên RSA và ảnh trạng thái trên portal nhà vận chuyển (đủ 2 ảnh)"), attachments
        assert got["s03_evaluator"]["verdict"]["blocked"] == 1
        assert got["s05a_ask_text"]["rows_derived"][0]["body"] == ask, attachments
        assert _guard("s07c_action", got) is False


def test_inc_06_1_with_the_two_images_and_the_order_code_goes_to_the_use_case(lib):
    two = [*IMG, {"id": "2", "filename": "nvc.jpg", "mime_type": "image/jpeg"}]
    got = _run(lib, "INC-06.1", text=f"Đơn {ORDER_LC} lệch trạng thái giao hàng", attachments=two)
    assert got["s03r_required"]["rows_derived"][0]["complete"] == 1
    assert got["s03_evaluator"]["verdict"]["blocked"] == 0
    assert _guard("s07c_action", got) is True
    no_code = _run(lib, "INC-06.1", text="Đơn giao hàng bị lệch trạng thái", attachments=two)
    assert no_code["s03r_required"]["rows_derived"][0]["missing_text"] == "mã đơn hàng (23 chữ số)"
    one_elsewhere = _run(lib, "INC-24.1", text=f"Đơn {ORDER_LC}", attachments=IMG)  # an empty pattern stays 1 image
    assert one_elsewhere["s03r_required"]["rows_derived"][0]["missing_text"] != \
        "ảnh trạng thái đơn trên RSA và ảnh trạng thái trên portal nhà vận chuyển (đủ 2 ảnh)"


def test_inc_06_1_images_pasted_into_comments_do_not_count(lib):
    """TADS-68559 (09/12) counted images pasted as LINKS (``!https://…!``, no attachment).
    #3100 (owner 2026-12-11, anh Khôi duyệt; #3101): a pasted link is not an image any step can
    read (signed URL, expires in 1 h) ⇒ it never counts; the ticket stays incomplete and W1-01
    does not hand off. Only attached images count (the 2-image minimum of INC-06.1 stays)."""
    def pasted(n):
        return {"body": f"!https://s3.example.com/room/{n}.png?X-Amz-Expires=3600&x-id=GetObject!",
                "created": "2026-12-09T09:56:53.997+0000"}
    text = f"Đơn {ORDER_LC} lệch trạng thái giao hàng"
    two = _run(lib, "INC-06.1", text=text, comments=[pasted("a"), pasted("b")])
    assert two["s03r_required"]["rows_derived"][0]["complete"] == 0
    assert _guard("s07c_action", two) is not True
    mixed = _run(lib, "INC-06.1", text=text, attachments=IMG, comments=[pasted("a")])  # 1 attached + 1 pasted
    assert mixed["s03r_required"]["rows_derived"][0]["complete"] == 0
    one = _run(lib, "INC-24.1", text=text, comments=[pasted("a")])  # an empty pattern still needs a FILE
    assert "ảnh" in one["s03r_required"]["rows_derived"][0]["missing_text"]


def _rows_by_use_case() -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for r in _rows():
        out.setdefault(r["use_case"], []).append(r)
    return out


@pytest.mark.parametrize("use_case", sorted(_rows_by_use_case()))
def test_the_next_scan_after_w1_01_s_own_comment_neither_comments_again_nor_hands_off(lib,
                                                                                     use_case):
    """T-0 (#2331): W1-01's comment changes ``updated`` ⇒ the poller spawns a new W1-01 on the
    same ticket. That run must find its own question (``posted_before`` ⇒ no second comment)
    and must NOT read its own question as the answer (no row pattern matches the ask text) ⇒
    still blocked ⇒ no hand-off to the use case."""
    first = _run(lib, use_case)
    assert first["s03_evaluator"]["verdict"]["blocked"] == 1
    body = first["s05a_ask_text"]["rows_derived"][0]["body"]
    again = _run(lib, use_case, comments=[{"author": "AMS Bot Mẫu", "body": body}])
    assert again["s03r_required"]["rows_derived"][0]["missing_text"] == \
        first["s03r_required"]["rows_derived"][0]["missing_text"]
    assert again["s05a_ask_text"]["rows_derived"][0]["posted_before"] == 1
    assert [_guard(s, again) for s in ASK_STEPS] == [False, False]
    assert _guard("s07c_action", again) is False


def test_the_evaluator_has_no_per_use_case_presence_rule_and_one_table_source():
    steps = _steps()
    checks = steps["s03_evaluator"]["params"]["checks"]
    assert checks[0]["id"] == "missing_fields"  # s03b_ask_reasons drops reasons[0] when it fired
    assert not [c["id"] for c in checks
                for cond in c["conditions"] if cond["column"] in ("use_case", "image_count")]
    assert [c["id"] for c in checks if c["id"].startswith("missing_")] == \
        ["missing_fields", "missing_access_confirmation"]  # the TBP confirmation stays (T-7)
    assert steps["s03l_line_values"]["inputs"]["rows"][0]["required"] == f"${{table.{TABLE}}}"
    assert steps["s03r_required"]["inputs"]["rows"][0]["required"] == "${s03l_line_values.rows_derived.0.required?}"
    assert steps["s03r_required"]["skill_ref"] == {"skill_id": "ams_ticket_required_check",
                                                   "version": "1.5.0"}  # #3100 link ≠ image; #2403 ledger filter; #2613 template_attachment; TADS-68538 image count
    # one owner: pack W1 (a table name belongs to one pack and W1 installs first); W2 reads it
    assert TABLE in _w1_tables() and TABLE not in {t["name"] for t in _load(W2)["tables"]}
    assert "s03r_required_values" in steps["s03_evaluator"]["depends_on"]
    assert steps["s03r_required_values"]["depends_on"] == ["s03r_required"]
    assert _wf()["version"] == "1.161.2"  # #2618: W1-01 1.100.4 (s07a ghim route@1.2.2 — nhận nhóm use case từ mã trước, +input route_keys; ghép ci: W1-01 1.99.2 của #2641); #2579: W1-01 1.91.0 (INC-12.2 route 1.18.0, fields 1.34.0); #2536: W1-01 1.87.0 (INC-24.1 route 1.17.0, keywords 1.28.0, fields 1.32.0, ams_required_fields 1.5.0, allowed target); #2321: W1-01 1.82.0 (INC-02.1 published: five FADS keyword rows, keywords 1.25.0, allowed target); 2559: W1-01 1.81.0 (route readiness); #2502: W1-01 1.70.2 (ams_use_case_fields 1.29.0, SR-22.1 monitor_ams_required); #2524: W1-01 1.70.1 (ams_required_fields 1.1.12); #2521: W1-01 1.69.0 (phiếu chat ghi use case + PL theo cấu hình); #2517: W1-01 1.68.0 / W1-02 1.50.0 (on_no_handback); #2515: W1-01 1.67.0 (ams_use_case_routes 1.14.0 concludes → pl_classify_only); #2171: W1-01 1.63.2 (INC-14.1 rows); #2488: W1-01 1.63.1 (bỏ dòng «mã user thao tác» SR-22.2); #2465: W1-01 1.63.0 (SR-04.2 confirm); #2469: W1-01 1.62.1 (ams_use_case_fields 1.26.0, SR-24.01 monitor_ams_required); #2389: W1-01 1.62.0 (INC-02.2 allowed target); #2450: W1-01 1.61.0 (Oshin không chặn Re-Open); #2389: W1-01 1.60.1 (INC-02.2 fields row, ghép ci); #2420 (s08d image shrink); #2413 R-11; #2411-#2413; #2367 (code in name); #2414: W1-01 1.57.2; #2375: W1-01 1.57.0; #2345: W1-01 1.53.0 (s03v_requester_version); #2357: W1-01 1.52.0 (fields_plan@1.2.0); #2201 K5: 1.50.0 (s06_chat_confirm)
    table = next(t for t in _load(W1)["tables"] if t["name"] == TABLE)
    assert table["version"] == "1.37.0" and "ask" in [c["name"] for c in table["columns"]]  # #2171: 1.1.9 = + INC-14.1 order_code, shop; #2488: 1.1.8 = − SR-22.2 user


def test_every_done_and_testing_use_case_of_the_sheet_has_rows():
    """The Done + Testing use cases whose sheet input column names a deterministic field."""
    have = set(_rows_by_use_case())
    assert {"INC-08.1", "INC-03.1", "INC-03.2", "INC-07.1", "INC-11.1", "INC-14.1", "INC-15.1",
            "INC-15.2", "INC-19.1", "INC-21.1", "SR-10.1", "SR-13.1", "SR-22.2", "SR-23.1",
            "SR-23.2", "SR-23.3"} <= have
    routes = _routes()
    assert not sorted(have - set(routes)), "a row for a use case with no route is never read"


# ── D-B: «ảnh/clip lỗi» (INC-08.1 / INC-11.1 / INC-21.1) — source media_attachment ─────────

def _w2_media_regex() -> str:
    """The W2 use case's own media check (s00b_media_check of INC-08.1) — the one list."""
    wf = next(w for w in _load(W2)["workflows"] if w["id"] == "wf_ams_inc_08_1")
    step = next(s for s in wf["definition"]["steps"] if s["id"] == "s00b_media_check")
    return next(d["expr"] for d in step["params"]["derivations"] if d["as"] == "has_media")


@pytest.mark.parametrize(("attachments", "complete"), [
    ([{"id": "1", "filename": "loi.mp4", "mime_type": "video/mp4"}], 1),   # clip only
    ([{"id": "1", "filename": "loi.MOV"}], 1),
    ([{"id": "1", "filename": "loi.png", "mime_type": "image/png"}], 1),
    ([{"id": "1", "filename": "ghi-chu.txt", "mime_type": "text/plain"}], 0),  # text only
    ([], 0),
])
def test_inc_08_1_takes_a_clip_as_the_error_media(lib, attachments, complete):
    got = _run(lib, "INC-08.1", text=f"Đơn {ORDER_SO} không hoàn tất", attachments=attachments)
    req = got["s03r_required"]["rows_derived"][0]
    assert req["complete"] == complete, req["missing_text"]
    assert got["s03_evaluator"]["verdict"]["blocked"] == 1 - complete
    assert _guard("s07c_action", got) is bool(complete)


@pytest.mark.parametrize(("text", "attachments", "comments", "missing"), [
    (f"Đơn {ORDER_SO} trả hàng lỗi", [{"id": "1", "filename": "loi.png"}], [], []),
    (f"Đơn {ORDER_SO} trả hàng lỗi", [], [], ["ảnh/clip lỗi đính kèm"]),
    ("Trả hàng lỗi", [{"id": "1", "filename": "loi.png"}], [], ["mã đơn hàng (số đơn 20–25 chữ số)"]),
    ("Trả hàng lỗi", [{"id": "1", "filename": "loi.png"}], [{"author_name": "nvmau02", "body": f"đơn {ORDER_SO}"}], []),
], ids=["đủ", "thiếu ảnh", "thiếu mã", "mã trong bình luận"])
def test_inc_09_1_needs_the_order_code_and_the_error_media(lib, text, attachments, comments, missing):
    """#3039 (sheet AMS INC-09.1): W1-01 asks for both in ONE comment and does not hand the ticket over."""
    got = _run(lib, "INC-09.1", text=text, attachments=attachments, comments=comments)
    req = got["s03r_required"]["rows_derived"][0]
    assert req["complete"] == (0 if missing else 1), req["missing_text"]
    assert [m for m in missing if m not in req["missing_text"]] == []
    assert _guard("s07c_action", got) is not bool(missing)


def test_inc_09_1_counts_an_agentos_evidence_image_as_media_a_known_gap(lib):
    """KNOWN GAP, pinned as it is (#3039 review P3): W1-01 counts the image AgentOS itself attached
    (``*-evidence-run_*.png``) so the ticket is complete, while the use case does not count it
    (``s00b_media_check``) and answers A7. The expectation flips when the tech debt «two definitions of
    "has an image"» is fixed."""
    evidence = [{"id": "1", "filename": "boltech-evidence-run_0123456789abcdef.png", "mime_type": "image/png"}]
    for attachments, complete in (([], 0), (evidence, 1)):  # the evidence image alone flips the verdict
        got = _run(lib, "INC-09.1", text=f"Đơn {ORDER_SO} trả hàng lỗi", attachments=attachments)
        req = got["s03r_required"]["rows_derived"][0]
        assert req["complete"] == complete, req["missing_text"]


def test_media_rows_follow_the_use_case_workflows_own_media_check():
    rows = _rows()
    media = {r["use_case"] for r in rows if r["source"] == "media_attachment"}
    image = {r["use_case"] for r in rows if r["source"] == "image_attachment"}
    assert media == {"INC-02.3", "INC-08.1", "INC-09.1", "INC-11.1", "INC-21.1", "INC-21.2"}  # mp4 / mov (INC-02.3: #2425; INC-21.2: #3068, as INC-21.1)
    assert {"INC-03.1", "INC-03.2", "INC-07.1", "INC-14.1"} <= image  # sheet: image only
    skill = next(e for e in _load(PACKS / "library-ams-intake.json")["skills"]
                 if e["skill_id"] == "ams_ticket_required_check")
    assert skill["version"] == "1.2.0"
    expr = next(d["expr"] for d in skill["spec"]["operations"][-1]["params"]["derivations"]
                if d["as"] == "has_media")
    w2 = _w2_media_regex()
    pattern = w2[w2.index("'(?i)"):w2.index("$')") + 3]
    assert pattern in expr and "mp4" in pattern  # ONE extension list, verbatim


OLD_NAME = "ams_ticket_required_fields"


def test_no_pack_declares_or_reads_the_old_w2_table_name():
    """#2333 (option iii): the table moved to W1 as ``ams_required_fields`` — a table name belongs
    to ONE pack per tenant (``pack_tables._install``) and W1 installs before W2. The old W2 name
    stays installed on existing tenants (no uninstall), so nothing may read it any more."""
    from services.runtime.workforce_seed.data_flow import table_refs

    for path in sorted(PACKS.rglob("*.json")):
        doc = json.loads(path.read_text("utf-8"))
        assert OLD_NAME not in {t.get("name") for t in doc.get("tables") or []
                                if isinstance(t, dict)}, path
        assert f"${{table.{OLD_NAME}}}" not in json.dumps(
            {k: v for k, v in doc.items() if k != "_comment"}, ensure_ascii=False), path
    readers = {w["id"] for p in (W1, W2) for w in _load(p)["workflows"]
               if TABLE in table_refs(w["definition"]["steps"])}
    assert readers == {"wf_ams_w1_01", "wf_ams_inc_15_1", "wf_ams_sr_22_1", "wf_ams_sr_22_2",
                       "wf_ams_sr_23_1", "wf_ams_sr_23_2", "wf_ams_sr_23_3", "wf_ams_inc_21_1",
                       "wf_ams_sr_13_1", "wf_ams_inc_14_1", "wf_ams_sr_02_1_vac", "wf_ams_sr_02_2_vac",
                       "wf_ams_inc_24_1", "wf_ams_sr_20_1", "wf_ams_inc_26_1"}  # #2681: + INC-26.01 1.0.0 s00r_required (steps of SR-13.1); #2756: + SR-20.1 1.1.0 s00r_required; #2536: + INC-24.1 1.0.0 s00r_required; #2171: + INC-14.1 2.1.0 s00r_required; #2086: + SR-02.1 VAC; #2087: + SR-02.2 VAC


# ── review P1: ONE evaluation — W1-01 s03r verdict == the use case's own Bước 4.1 verdict ──────

SR_WF = {"SR-23.1": "wf_ams_sr_23_1", "SR-22.1": "wf_ams_sr_22_1", "SR-23.2": "wf_ams_sr_23_2",
         "SR-22.2": "wf_ams_sr_22_2", "SR-23.3": "wf_ams_sr_23_3"}
_USER, _GOAL = "Mã user thao tác: NV-MOCK-011.", "Mong muốn: xác nhận lại giúp."
#: what W1-01 s02_detect hands over: #2524 SR-23.2 also asks for the order code (#2538: or a 20–25 digit code in the text)
_EXTRACTED = {"SR-23.2": {"order_code": "ICT-MOCK-0201"}}
_FIELDS = {
    "SR-23.1": ["58000000000000000000123", "Hành động: hủy đơn sau khi tạo đơn.",
                _USER, "Mong muốn: xác nhận ai chốt đơn."],
    "SR-22.1": ["80000000000000000000123", "Khách hủy đơn sau khi tạo đơn.", _USER, _GOAL],
    "SR-23.2": ["Mã KM: KM230045.", "Áp lúc 10:02 ngày 04/11/2026.", _USER, _GOAL],
    "SR-22.2": ["Mã KM: KM230045.", "Áp lúc 10:02 ngày 04/11/2026.", _USER, _GOAL],
    "SR-23.3": ["Số đơn hàng: 57000000000000000000201",
                "Thời gian tạo, hoàn tất đơn hàng: 04/11/2026 10:00; 10:25",
                "Số HĐĐT 0000201.", _USER, _GOAL],
}


def _tickets(uc: str) -> list[tuple[str, str, list]]:
    """(id, description, comments): complete · «Mã KM:» / «Số HĐĐT» wording · the user answered
    in a comment · a field missing (goal)."""
    f = _FIELDS[uc]
    if uc in {"SR-23.1", "SR-23.3"}:
        return [("complete", "\n".join(f), []),
                ("user_in_a_comment", "\n".join(x for x in f if x != _USER),
                 [{"author": "nv.mau02", "body": _USER}]),
                ("goal_missing", "\n".join(f[:-1]), [])]
    no_user = [x for x in f if x != _USER]
    return [("complete", " ".join(f), []),
            ("user_in_a_comment", " ".join(no_user), [{"author": "nv.mau02", "body": _USER}]),
            ("goal_missing", " ".join(x for x in f if x != _GOAL), [])]


def _sr_facts(uc: str, description: str, comments: list, **chat) -> dict:
    """The use case's own Bước 4.1 facts, as the workflow runs it (s00p → s00r → s00b)."""
    from services.tests.test_ams_2121_sr23_gapfix import _derive, _table

    row = {"summary": "Ticket mẫu", "description": description, "comments": comments,
           "order_code": "ICT-MOCK-0201", "goal": None, "expected": None, "exp_no": None,
           "exp_date": None, "monitor_email": "mon@example.com", "ticket_error": "",
           "required": _table(TABLE)["rows"]} | chat
    if uc in {"SR-23.1", "SR-23.3"}:
        row["order_code"] = None  # direct run obtains the number from the Jira snapshot
    return _derive(SR_WF[uc], "s00b_ticket_facts", [row])[0]


def _sr_verdict(uc: str, description: str, comments: list) -> tuple[int, int]:
    got = _sr_facts(uc, description, comments)
    missing = got["present"].count(0) if uc == "SR-23.1" else len(got["missing"])
    return int(got["complete"]), missing


@pytest.mark.parametrize("uc", sorted(SR_WF))
def test_w1_01_and_the_use_case_give_the_same_verdict_on_the_same_ticket(lib, uc):
    """Review P1 (repro «Mã KM: KM230045»: W1-01 missing, SR complete; a comment answer: W1-01
    complete, SR asks again). Both now run ams_ticket_required_check on summary + description +
    comments with the table's patterns ⇒ the same verdict. Red on the code before the fix."""
    for case, description, comments in _tickets(uc):
        run = _run(lib, uc, text=description, comments=comments, extracted=_EXTRACTED.get(uc))
        w1 = run["s03r_required"]["rows_derived"][0]
        if uc in {"SR-23.1", "SR-22.1"}:
            present = run["s03r_required_values"]["rows_derived"][0]["present"]
            w1 = {"complete": int(0 not in present), "missing_list": [v for v in present if v == 0]}
        sr_complete, sr_missing = _sr_verdict(uc, description, comments)
        assert (int(w1["complete"]), len(list(w1["missing_list"]))) == \
            (sr_complete, sr_missing), (uc, case)
        assert w1["complete"] == (0 if case == "goal_missing" else 1), (uc, case)


def test_sr231_so_comes_from_ticket_text_when_provided_disagrees():
    """Whole-value captures follow the text. Contextual Vaccine captures accept supplied values."""
    from services.tests._ams_required_check import required_check

    step = _steps()["s03r_required_values"]

    def capture(use_case, description, provided):
        row = required_check([{"use_case": use_case, "required": _rows(), "summary": "",
                               "description": description, "attachments": [], "comments": [],
                               "provided": {"order_code": provided}, "agent_comment_times": []}])[0]
        return _derive(step, {"s03r_required": {"rows_derived": [row]}})

    order = "58000000000000000000123"
    got = capture("SR-23.1", f"Số đơn: {order}", "OTHERCODE99")
    assert got["values"]["order_code"] == order
    assert got["present"] == [1, 0, 0, 0]
    blank = capture("SR-23.1", "Số đơn:", "OTHERCODE99")
    assert blank["values"] == {"order_code": ""} and blank["present"] == [0, 0, 0, 0]

    for prefix in ("Mã đơn hàng: Vac-Text-01\n", ""):
        control = capture("INC-11.1", prefix + "Mã phiếu khám: TK-Mau-123", "Vac-Provided-02")
        assert control["values"] == {"order_code": "Vac-Provided-02", "ticket_code": "TK-Mau-123"}
        assert control["present"] == [1, 0, 1]


_TIME = "Áp lúc 10:02 ngày 04/11/2026."
_PROMO_BASE = [_TIME, _USER, _GOAL]
#: (id, use case, description, comments, chat inputs, complete, fact, value) — delta review
_ONE_TEXT = [
    ("km_code_in_description", "SR-23.2", " ".join(["Mã KM: KM230045.", *_PROMO_BASE]), [], {},
     1, "asked_codes", ["KM230045"]),
    ("km_code_only_in_a_comment", "SR-23.2", " ".join(_PROMO_BASE),
     [{"author": "nv.mau02", "body": "Mã KM: KM230045"}], {}, 1, "asked_codes", ["KM230045"]),
    ("km_code_only_in_a_comment_lc", "SR-22.2", " ".join(_PROMO_BASE),
     [{"author": "nv.mau02", "body": "Mã KM: KM230045"}], {}, 1, "asked_codes", ["KM230045"]),
    ("invoice_number_only_in_a_comment", "SR-23.3",
     "\n".join(_FIELDS["SR-23.3"][:2] + [_USER, _GOAL]),
     [{"author": "nv.mau02", "body": "Số HĐĐT 0000201"}], {}, 1, "asked_no", "0000201"),
    ("program_word_and_a_year_is_not_a_code", "SR-23.2",
     " ".join(["Lỗi chương trình 2024 khuyến mãi tết.", *_PROMO_BASE]), [], {},
     0, "asked_codes", []),
    ("invalid_chat_code_is_not_a_code", "SR-23.2", " ".join(_PROMO_BASE), [],
     {"expected": "abc"}, 0, "asked_codes", []),
    ("valid_chat_code_counts", "SR-23.2", " ".join(_PROMO_BASE), [],
     {"expected": "km2300"}, 1, "asked_codes", ["KM2300"]),
]


@pytest.mark.parametrize(("case", "uc", "description", "comments", "chat", "complete", "fact",
                          "value"), _ONE_TEXT, ids=[c[0] for c in _ONE_TEXT])
def test_one_ticket_text_feeds_the_verdict_and_the_facts(lib, case, uc, description, comments,
                                                        chat, complete, fact, value):
    """Delta review (silent wrong on the previous tree: an answer only in a comment gave
    complete=1 but asked_codes=[] ⇒ conclusion without the requester's code). The SR facts
    (asked_codes / asked_no) read THE text the gate evaluated; chat inputs count only after
    their validity filter; W1-01 (no chat inputs on an AUTO run) gives the same verdict."""
    sr = _sr_facts(uc, description, comments, **chat)
    assert (int(sr["complete"]), sr[fact]) == (complete, value), case
    if case.endswith("_code_counts"):
        return  # a chat input exists only on the use case's own (MANUAL) run
    w1 = _run(lib, uc, text=description, comments=comments, extracted=_EXTRACTED.get(uc))["s03r_required"]["rows_derived"][0]
    assert int(w1["complete"]) == complete, case

LINK_023 = ("||*Tên/mã sản phẩm*|https://fptshop.com.vn/may-tinh-xach-tay/"
            "macbook-pro-14-2023-m3-pro-11-cpu-14-gpu-36gb-512gb|\n||*Mô tả*|lệch padding|")


def test_inc_02_3_asks_the_reporter_once_for_the_error_media_and_the_product(lib):
    """#2425 (sheet INC-02.3 inputs: «Tên/mã sản phẩm; ảnh chụp lỗi UI»): the data gate of W1-01 asks, not the use case.
    The product test is the one s00c uses: a fptshop.com.vn link or a 6-12 digit SKU; a bare name is not enough."""
    ok = _run(lib, "INC-02.3", text=LINK_023, attachments=IMG)
    assert ok["s03r_required"]["rows_derived"][0]["complete"] == 1
    assert ok["s03_evaluator"]["verdict"]["blocked"] == 0 and _guard("s07c_action", ok) is True
    assert _run(lib, "INC-02.3", text="||*Tên/mã sản phẩm*|00930909|", attachments=IMG)[
        "s03r_required"]["rows_derived"][0]["complete"] == 1

    def missing(**kw):
        got = _run(lib, "INC-02.3", **kw)
        assert got["s03_evaluator"]["verdict"]["blocked"] == 1 and _guard("s07c_action", got) is False
        assert [_guard(s, got) for s in ASK_STEPS] == [True, True]
        return got["s03r_required"]["rows_derived"][0]["missing_text"]

    assert missing(text=LINK_023) == "ảnh/clip lỗi đính kèm"
    assert missing(text="||*Tên/mã sản phẩm*|iPhone 18 Pro 256GB|", attachments=IMG) == \
        "link trang web bị lỗi hoặc mã SKU"
    # review of !750 (P1): the gate must say what s00c can resolve — the VALUE OF THE «Tên/mã sản phẩm» ROW. A phone
    # number, an order number or a ticket code elsewhere in the text is not a product reference
    row_missing = "link trang web bị lỗi hoặc mã SKU"
    for text in ("Đơn 31438240921793592086099 lệch padding",                                  # 23 digits
                 "SĐT khách 0901234567, trang sản phẩm lệch padding",                       # phone, 10 digits
                 "Đơn 31438240921 lệch padding",                                            # order, 11 digits
                 "Ticket liên quan FADS-52313, mã 00930909 lệch padding",                   # SKU outside the row
                 "||*Mô tả*|xem fptshop.com.vn/may-tinh-xach-tay/macbook-pro-14|",          # link outside the row
                 "||*Tên/mã sản phẩm*|fptshop.com.vn/may-tinh-xach-tay/macbook-pro-14|",    # no scheme: s00c refuses it
                 "||*Tên/mã sản phẩm*|https://example.com/may-tinh-xach-tay/macbook|",      # foreign host
                 "||*Tên/mã sản phẩm*|0901234567 lỗi padding|"):                            # more than the SKU
        assert missing(text=text, attachments=IMG) == row_missing, text
    # the label's Jira markup variants (h3, _, +, *) still count, as in the chat derive of the use case
    for text in ("|h3. +_*Tên/mã sản phẩm*_+|00930909|", "||_Tên/mã sản phẩm_|00930909|",
                 "||*Tên/mã  sản phẩm* |  00930909  |", "||*TÊN/MÃ SẢN PHẨM*|00930909|"):
        assert _run(lib, "INC-02.3", text=text, attachments=IMG)["s03r_required"]["rows_derived"][0][
            "complete"] == 1, text
