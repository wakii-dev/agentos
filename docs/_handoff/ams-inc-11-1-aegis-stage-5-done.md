# ams-inc-11-1-aegis — Stage 5 done (rebase onto origin/ci + G8 review fixes)

> Spec: `docs/specs/ams-inc-11-1-aegis.html` (không đụng; bản làm việc của coordinator vẫn là thay đổi chưa commit) · Issue #2091 · nhánh `feat/ams-inc-11-1-aegis`. Không push, không deploy, không kubectl.

## 0. Rebase

- `origin/ci` = `c38b1331` (22 commit mới: SR-23.2 #2084, governance #2094, HR-07a…). Nhánh nay: `git log --oneline origin/ci..HEAD` = **đúng 4 commit spec** (`6b159b5f`, `6affab01`, `7b108ea6`, `22107912`); công việc Stage 1–5 là thay đổi chưa commit (`git status`: file sửa + file mới, chưa stage; spec là một trong số file sửa).
- **Lệch cách làm (có lý do):** không tạo commit `wip` mà dùng `git stash push -u` → `git rebase origin/ci` → `git stash pop`. Hook `pre-commit` **chặn** commit wip vì 3 file vượt ngân sách (`dwf_catalog.py` 501/500, `test_mcp_catalog_aegis.py` 828/800, `test_s3_w2_pack.py` 801/800) — lỗi thật từ Stage 1–3, không bỏ qua bằng `--no-verify`; đã sửa (xem dưới) và chạy lại đúng các cổng của hook (`lint-guardrails --staged` ALL CLEAN, `secret-scan --staged` CLEAN, `check-status-sync` OK, ruff sạch, `check_pack_versions`). Kết quả cây làm việc tương đương.
- Xung đột khi pop: 3 tài liệu sinh, pack W1, pack W2, 3 test. Xử lý: tài liệu sinh + pack W2 + pack W1 → lấy bản `origin/ci` rồi **sinh lại / áp lại**, không gộp tay:
  - W2: `finish()` từ draft + overlay (auto-merge sạch với phần SR-23.2 của ci) qua cùng script Stage 2; bỏ đúng phần trôi `shop_value` có sẵn (10 workflow; SR-02.1 đã được ci đồng bộ nên không còn trong danh sách).
  - W1: bản ci + đúng một dòng `TADS · INC-11.1 monitor_only`, `ams_use_case_fields` **1.6.0 → 1.7.0**, `wf_ams_w1_01` **1.33.2 → 1.33.3**.
  - Tài liệu: `build_mcp_requirements.py` + `build_mcp_tool_contracts.py` (nay 64 hệ thống / 180 tool / 76 workflow).
  - Test: ghim phiên bản `1.33.3` / bảng `1.7.0` (P1-1), tập "own files" thêm `SR232` + `wf_ams_inc_11_1`.
- Sửa ngân sách: `dwf_catalog.py` gộp 2 dòng comment thành 1 (500); `test_s3_w2_pack.py` bỏ hằng `INC11` (800); test wire của vac-order-read chuyển từ `test_mcp_catalog_aegis.py` sang `test_vac_sales_library_defs.py` (file trước về đúng bản ci, 800).

## 1–6. Sửa theo review

| # | Việc | Làm |
|---|---|---|
| P1-1 | ghim phiên bản | `test_s1_w1_pack.py` (bảng fields 1.7.0), `test_ams_2054_inc031_followups.py` (1.33.3). |
| P2-2 | `payment_code` nhập tay phải là mã của đơn | overlay `s01b_order_facts`: cột `typed_ok` (mã nhập ∈ `orderPayments`), `payment_code` chỉ nhận mã nhập khi `typed_ok`; mã lạ ⇒ `pick 0` + `pick_reason` = "Mã thanh toán ${payment_code} không thuộc đơn ${order_code} tại thời điểm chạy lượt — AMS kiểm lại mã rồi chạy lại." (một lý do, 0 gọi lc-payment-read). Golden `typed_code_of_another_order_degrades`; `typed_code_of_a_paid_order_exceeds` giữ (mã của chính đơn 1102, đã trả, AMS chọn). Test đỏ khi gỡ kiểm tra (`_typed_code_unchecked`). |
| P2-3 | W1 | `services/tests/test_ams_w1_inc111_monitor_first.py` (mới, 5 test): TADS · INC-11.1 không Monitor ⇒ W1-02 trước (`monitor_only`, không PL/Assignee), có Monitor ⇒ thẳng `wf_ams_inc_11_1`; **bỏ dòng ⇒ như trước nhánh**: `applies 0`, không đường vòng. **Khác với giả định của brief:** project khác TADS **không** "như trước". `applies` của `s07d_fields` là "use case có dòng trong bảng" (bất kỳ project), nên INC-11.1 ở FADS/VADS không Monitor nay cũng đi W1-02 trước, kèm `fields_note` "chưa có cấu hình PL/Epic cho project FADS — không ghi PL, Epic" (không ghi PL/Epic, `monitor_only` false) — **y hệt INC-03.1 ở project đó** (test so từng khoá với INC-03.1); có Monitor ⇒ thẳng như trước. Đã ghim hành vi hiện tại; muốn giữ y như cũ cho project khác phải đổi `s07d_fields` (ngoài phạm vi: dùng chung ~mọi use case) — **cần coordinator quyết**. |
| P3-4 | mã thanh toán cổng không biết ({}) | `s02b_payment_facts`: cột `found` (có bất kỳ trường nào trong câu trả lời), `ready = found`; `s03a_detect.degrade_when_skipped` (case `found == 0`, `unless found != 0`) = "Không tìm thấy mã thanh toán ${payment_code} trên cổng thanh toán tại thời điểm chạy lượt — chưa kết luận. AMS kiểm lại mã thanh toán của đợt rồi chạy lại." Golden `code_unknown_to_the_payment_gateway_degrades` (VAC-MOCK-1111 / PC-MOCK-1111 trả `{}`; 1 lần gọi payment, `s03a/b/c` skipped, một lý do, không `amount_unknown`). |
| P3-2 | thiếu `payment` | golden `payment_amount_absent_names_the_rsa_amount` (VAC-MOCK-1110: không `payment`, không `depositedAmount`): `amount_unknown` nêu "thiếu số tiền của đợt phía RSA", ghim `deposited_text` / `amount_rsa_text` = "chưa có"; ca 1106 ghim `remaining_rsa_text` = "chưa có". |
| P3-1 | câu cũ trong `vac-order-read.json` | `_comment` sửa (mã PC-MOCK-11xx đã có ở `lc-payment-read.json`; mô tả các đơn 1107–1111). |

Hệ quả dữ liệu mock (vì mã nhập phải thuộc đơn): `vac-order-read.json` thêm 5 đơn (VAC-MOCK-1107…1111, bản sao 1101 với mã mở riêng; 1110 vắng `payment` + `depositedAmount`); `lc-payment-read.json` thêm PC-MOCK-1110 và PC-MOCK-1111 (`{}`) — các bản ghi cũ giữ nguyên. Golden nay **24 ca** (21 + 3: mã của đơn khác, mã cổng không biết, thiếu số tiền RSA); các ca exceeds/mismatch/amount_unknown dùng đơn riêng (1109/1107/1108) thay vì nhập mã. `test_vac_sales_library_defs.py` thêm kiểm 1107–1111.
Bump: `wf_ams_inc_11_1` giữ **2.0.0** (mới so với ci 1.1.5). Version gate: `check_pack_versions --base origin/ci` rc 0 cho W2, W1, `library-vac-sales`.

## Cổng thoát

```
pack_lint W2 → OK (0 finding)
pack_lint W1 → 1 finding, y hệt origin/ci: [handoff] s07c_action → wf_ams_sr_05_1 thiếu input bắt buộc ['shop_value']
check_pack_versions --base origin/ci  W2 W1  → rc 0
canon_check:  W2 16 workflow, 15 bằng origin/ci, khác: ['wf_ams_inc_11_1'] (+ _comment, mcp_servers)
              W1 4 workflow, 3 bằng origin/ci, khác: ['wf_ams_w1_01'] (+ tables)
```
pytest `--noconftest` trên: test_s3_w2_pack, test_s3_w2_golden, test_s3_w2_inc11, test_s3_w2_inc08_media, test_s1_w1_pack, test_ams_2054_inc031_followups, test_s3_w2_inc031_pack, test_vac_sales_library_defs, test_mcp_mock_catalog, test_mcp_catalog_aegis, test_mcp_conformance_checker, test_mcp_tool_contracts_doc, test_pack_golden_lane (+ test_ams_w1_inc111_monitor_first, test_ams_2065…, test_ams_w1_inc031_monitor_first):
`6 failed, 852 passed, 1 skipped, 17 errors` (nhánh này) · `6 failed, 789 passed, 1 skipped, 17 errors` (worktree sạch tại `origin/ci`, đã gỡ sau khi chạy) — danh sách FAILED/ERROR **giống hệt từng tên** (diff rỗng):
`test_ams_2065…only_in_inc_15_1`, `test_pack_golden_lane::test_inc08_plan…`, `test_s1_w1_pack::{test_golden_passes_offline[wf_ams_w1_03], test_the_only_lint_finding_is_the_rai_checklist, test_the_pack_keeps_the_generator_structure}`, `test_s3_w2_pack::test_the_finished_pack_is_the_draft_plus_the_overlay` + 17 error cần PG. `test_mcp_tool_contracts_doc` xanh. ruff sạch trên mọi `.py` đổi.

## Còn lại

- **Quyết định cần coordinator:** hành vi INC-11.1 ở project khác TADS (đường vòng Monitor-first, y như INC-03.1) — chấp nhận hay đổi `s07d_fields`.
- Rà code G8 lần sau, quét bí mật toàn diff trước commit thật (đã chạy `secret-scan --staged` trên bản này: CLEAN), `scripts/test-eks.sh` (PG), T-5/#2092/T-A/T-8, sửa tên bước trong spec §Design (Stage 2, mục 1).
- Một lệch nhỏ cần nhớ khi commit thật: hook `pre-commit` ở `commit` sẽ chạy lại `check_pack_versions` so với HEAD — đã xanh so với `origin/ci`.
