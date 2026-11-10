# ams-dsms-aegis — stage 2 done (T-4…T-7; nối vào pack W6, golden, tài liệu)

> Spec `docs/specs/ams-dsms-aegis.html` · issue #1935 · cùng nhánh/worktree với stage 1. Không commit, không push.

## Files changed

| File | Change |
|---|---|
| `docs/specs/_tools/dwf-tool-bindings.json` | `SR-05.1#4/#5/#6`, `SR-17.1#1` sang 7 tool mới; `after` kiểm tất định (`SR-17.1#1` → `region_check`, `SR-05.1#6` → `result`). |
| `packs/drafts/ams-w6-access-config-admin.json` | chỉ `definition.steps` của `wf_ams_sr_05_1`, `wf_ams_sr_17_1` và cụm server `dsms*` (sinh bằng generator thật, AD-7). |
| `packs/authoring/ams-w6-access-config-admin.json` | overlay: version 1.2.0, `tenants: [long_chau]`, input `shop_value`, guard, tham số, 2 bước `column_derive`, 3 server aegis (token `user`, base_url mock). |
| `packs/ams-w6-access-config-admin.json` | pack hoàn chỉnh: chỉ 2 workflow + `mcp_servers` + `deployment.workflow_tenants` đổi; các workflow khác (kể cả `wf_ams_sr_10_1` lệch sẵn) như trên đĩa (AD-9). |
| `services/tests/fixtures/workflow_golden/wf_ams_sr_{05,17}_1{,_broken}.jsonl` | viết lại: SR-05.1 9 ca + 1 broken (sau AD-14 và review lượt 2), SR-17.1 7 ca + 1 broken. |
| `scripts/e2e/fixtures/pack_goldens.json` | +2 hàng (`long_chau`). |
| `services/tests/test_s3_w6_pack.py`, `test_s3_w6_golden.py`, `test_s1_w6_pack.py`, `test_s1d_gen.py`, `test_wl_config_library_defs.py` | cập nhật theo tên tool, tenant, hình dạng bước; không nới lỏng kiểm tra. |
| `docs/integrations/mcp-tool-contracts.html`, `mcp-requirements.{html,xlsx}` | sinh lại bằng builder; diff so với `origin/ci`: `mcp-tool-contracts.html` +890/−344, `mcp-requirements.html` +77/−34, `.xlsx` nhị phân. Builder sinh lại cả trang nên có cả phần drift có sẵn của `origin/ci`, chưa tách riêng; test `test_mcp_tool_contracts_doc.py` (HTML hiện hành) đạt. |

## Sửa sau review lượt 1 (spec AD-13)
- Golden `wf_ams_sr_05_1*` / `wf_ams_sr_17_1*`: `mock_servers` của 3 server DSMS = pod riêng `mcp-mock-<server>` như `base_url` pack (jira-confluence giữ host chung vì pack không khai `base_url`).
- `shop_code` SR-05.1: `pattern ^(8[0-9]{4}|58[0-9]{3})$`. SR-17.1: verdict `province_unknown`; fixture `dsms-shop-read` thêm shop 89906 chưa có tỉnh; golden `sr17_shop_without_province` (SR-17.1 nay 7 ca).
- Test mới `services/tests/test_dsms_aegis_w6_guards.py` (21 ca: host golden ⊂ base_url pack, pattern nhận/từ chối, verdict `province_unknown`).
- Đo lại: nhóm W6/DSMS/mock (`test_dsms_aegis_*`, `test_s3_w6_*`, `test_s1_w6_pack`, `test_s1d_gen`, `test_wl_config_library_defs`, `test_mcp_mock_catalog`): 454 đạt (gồm `test_mcp_tool_contracts_doc`), 15 đỏ + 3 lỗi — đều `wf_ams_sr_10_1` và fixture PG có sẵn. 5 test đỏ ở `test_dwf_*`/`test_mcp_requirements_doc` giống hệt trên baseline `origin/ci` `a08170f9`.
- Quyết định của B 2026-11-08 (spec AD-14): OQ-11 giữ `s04c`, ghi nghi ngờ PUT thay cả bản ghi, kiểm chứng bằng đọc–ghi–đọc trên shop thử trước khi mở `dsms-shop-write` cho shop thật (CHƯA kiểm chứng). OQ-12: `shop_value` là đầu vào bắt buộc, thiếu thì lỗi; bỏ trạng thái `no_value` và ca golden `sr05_no_shop_value_reads_only`. Reviewer lượt 2 chưa chạy.

## Workflow shape

`wf_ams_sr_17_1` 1.2.0: `s01a_find_dsms_shop` → `s01b_get_dsms_shop` (guard đúng 1 dòng, code = shop_code) → `s01c_get_dsms_master_data` (Region) → `s01d_region_check` (verdict: shop_not_found > region_not_found > province_unknown > region_contains_province | region_mismatch; báo cả kết quả theo mã tỉnh mới) → `s02a_jira_add_comment` → `s02b_handoff` (W1-04).

`wf_ams_sr_05_1` 1.2.0: `s01a/b` Jira → `s02_approval` → `s04a_find_dsms_shop` → `s04b_get_dsms_shop` → `s04c_update_dsms_shop` (đúng 1 dòng khớp mã + `shop_value` khớp mã và đủ 20 trường) | `s05_create_dsms_shop` (`total == 0` + cùng điều kiện giá trị) → `s06a_find_dsms_warehouse` → `s06b_create_dsms_warehouse` (`total == 0` + cùng điều kiện giá trị) → `s06c_result` (shop_state/wh_state/reply) → `s08a_jira_add_comment` → `s08b_handoff`.

## Exit gate (2026-11-08)

- Golden offline (`_golden_fake_engine`): SR-05.1 9/9, SR-17.1 7/7, decision_strict 1,0, evidence 1,0, 0 ghi trước duyệt; hai bộ `_broken` mã 1.
- `pack_lint.py` pack W6: 0 phát hiện. `finalize_w6` khẳng định tập thay đổi = hai workflow.
- Nhóm test liên quan (dwf_, mcp_mock, mcp_catalog, wl_, s1/s3 W6, ict_, golden_, pack_*) trên worktree sạch `origin/ci` và nhánh này: danh sách đỏ GIỐNG HỆT (36 lỗi + 248 lỗi thiếu PG ở cả hai); nhánh này +47 test đạt.
- ruff, `lint-guardrails.sh --staged`, `secret-scan.sh`: sạch.

## Chưa kiểm (nói thẳng)

- `scripts/test-eks.sh` (test PG: cài đặt/publish 2 workflow, bind credential): máy không có profile AWS `agentos-dev`/kubeconfig.
- Lane `pack_goldens` qua ingress EKS và mọi E2E thật: cần deploy lên cluster dùng chung, không làm khi B vắng.
- Lệnh ghi thật vào DSMS, `verified_against`, token chạy không người: chờ aegis !106 (OQ-1…OQ-4).
- `scripts/pack_from_template.py --check` với workbook thật (máy không có hai workbook).

## Mở khóa trên CI (T-9, việc của B/D sau khi aegis deliver)

1. aegis !106 merge + `kong-routes:deliver-ci`.
2. `aegis-tool-grant`: cấp ba server cho use case; kiểm client v3 (`agentos-bff`, `agentos-runtime-long_chau`) có trong use case.
3. Điền `base_url` = URL aegis CI cho ba server trong sheet "Môi trường" của `mcp-requirements.xlsx`, `scripts/import_mcp_endpoints.py` (dry-run rồi ghi).
4. `scripts/wf_readiness.py --workflow wf_ams_sr_05_1 --db`; gọi thử `tools/list` rồi `findDsmsShop` thật, ghi `verified_against`.
5. Lần ghi đầu tiên trên shop thử (OQ-3): kiểm DSMS áp quyền của nhân viên, `PUT` thay hay gộp.

## Sửa sau review lượt 2 (spec AD-14, Reviewer Log Pass 2)
- P1-2: guard `s04c`/`s05`/`s06b` kiểm đủ 20 trường `shop_value` (tool aegis thật chỉ khai `value: object`); thiếu ⇒ không ghi, comment Jira nói rõ. P2-1: kho không tạo khi `shop_value` lệch mã/thiếu trường. Golden thêm 2 ca (SR-05.1 nay 9 ca). Test: `test_dsms_aegis_w6_guards.py` 21 ca, `test_declared_degrade_branches` ghim nguyên chuỗi guard.
- CÒN MỞ: P1-1 (PUT gửi 20/30 trường, chưa thử trên DSMS; `dsms-shop-write` chỉ ở mock tới khi thử trên shop thử), OQ-12 chờ B xác nhận "dừng + báo" thay "run lỗi cứng", OQ-13 (phiếu duyệt), OQ-14 (library `dsms` cũ, cần test PG trên EKS). Reviewer lượt 3 chưa chạy.
