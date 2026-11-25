# ams-sr-05-1-go-live — stage 1 done (offline)

Spec: `docs/specs/ams-sr-05-1-go-live.html` bản 2 (owner 75981 duyệt 2026-11-23) · Issue #2421 · nhánh `feat/2421-sr-05-1-go-live` (trên `origin/ci` 229cb1ca, chưa commit).

## Đã làm

- **R-2 danh tính:** chiến lược mới `approver_sso` (ghi bằng SSO người duyệt), ADR-0111 (Proposed).
  - Code: `services/runtime/tools/mcp_approver_sso.py` (mới); `mcp_client_hub.py` (nhánh `approver_sso`, nhánh `user` tách ra `mcp_requester_identity.requester_identity`); `mcp_person_pat.gates_approver_step`; `mcp_credential_gate.acting_identity`; `approval_preview._ACTOR_BY_STRATEGY`; `mcp_schema_ddl.TOKEN_STRATEGIES`.
  - Pack: `definition.mcp_server_strategies` của SR-05.1 = `dsms-shop-read: item_actor_sso`, `dsms-shop-write: approver_sso`. Mọi bước đọc DSMS là `for_each` một mục `[{code, monitor_email}]` (`s01c_lookup`), `actor_from ${item.monitor_email}`; ticket đọc bằng `jira-requester-read` (có email Monitor).
- **R-4:** đọc lại shop + kho, ảnh `table_evidence_image`, bàn giao **W1-02** (`single_card`, `item_key ${issue_key}:conclusion`, `item_version ${s01a_jira_get_issue.updated?}`, `workflow_handoff` 1.6.0); `s08a_jira_add_comment` không chạy.
- **R-5 / R-6:** `s01f_shop_value` dựng giá trị shop (cho sẵn `shop_value`, hoặc shop mẫu + `shop_fields`), loại cửa hàng = `shop_type` (ô sửa trên phiếu, danh sách `getDsmsMasterData` ShopType) ⇒ shop mẫu 8xxxx ⇒ trống (không ghi).
- Pack: workflow 1.2.1 → 1.3.0. Sinh lại bước bằng generator thật (`dwf-tool-bindings.json` SR-05.1#1, #7), overlay sửa tay, ghép SR-05.1 + `mcp_servers` (jira-confluence bỏ `jira_get_issue`) từ pack thành phẩm. Các workflow W6 khác lệch hợp đồng W1-01 sẵn trên `ci`, không ghép (AD-7).
- Mock: `dsms-shop-read.getDsmsShop` đọc lại shop 89903 vừa tạo.

## Hợp đồng chạm

- SR-05.1 → W1-02: `issue_key, project_key, issue_type, monitor, reply_result, reply_cause, ticket_note, evidence_ref, evidence_filename` (W1-02 1.42.0 khai đủ).
- W1-01 → SR-05.1: `shop_value` giờ tùy chọn + `handoff_carried`; `reference_shop_code`, `shop_fields` W1-01 chưa chuyển (R-11, issue chờ owner cho đăng).

## Kiểm (local `.venv`, Windows, không PG)

- `test_mcp_approver_sso.py` 20 đạt; golden SR-05.1 14 ca + broken đạt (`test_s3_w6_golden.py`); `test_dsms_aegis_w6_guards.py`, `test_s3_w6_pack.py` đạt trừ đỏ có sẵn.
- `check_pack_versions --base origin/ci` rc=0; ruff sạch; `secret-scan.sh` CLEAN.
- `pack_lint`: chỉ còn `[rai]` (RAI ký 1.1.0, pack 1.2.0) — đỏ cả trên `ci`, cần A ký.
- So danh sách đỏ với baseline `ci` cùng sha: xem mục cuối.

## Chưa làm (chặn bởi môi trường chung / người khác)

T-1 (line-lc, security), T-2/T-3 (gọi thật, shop thử), T-8 golden duyệt chậm, T-9 RAI, T-10 EKS, T-11 E2E, T-13 AMS xác nhận thẻ, T-14 issue.

## Cập nhật 2026-11-25 (nhánh trên `ci` ce643a52)

- Bỏ `payload.title` của `s02_approval`: tiêu đề phiếu do nền tảng viết theo #2461 (`ams-workflow-name-prefix` R-9).
- Khi ghép SR-05.1 từ pack thành phẩm, giữ các input chuyển giao W1-01 của pack đang ship (`voucher_code` …); bản thành phẩm sinh lại thiếu chúng và W1-01 sẽ bị từ chối lúc chạy.
- Lint W1 (`ams-w1-ticket-coordination.json`): `ci` có 1 lỗi (W1-01 không truyền `shop_value` bắt buộc, #2452); nhánh: 0 lỗi vì `shop_value` thành tùy chọn. `test_s1_w1_pack.py::test_the_only_lint_finding_is_the_rai_checklist` đỏ trên `ci`, xanh trên nhánh.
- So đỏ cùng sha ce643a52 (W6 pack/golden/guards, W1 lint, `test_s1d_handoff_contract.py`, `test_handoff_only_inputs.py`): danh sách đỏ của nhánh ⊂ của `ci`; 0 đỏ mới.
- #2452 (assignee 110199, `status::doing`) chạm cùng chỗ: cần báo để không sửa trùng.

## Cập nhật 2026-11-25 (lượt 2: owner "làm 1 2 3, đăng issue, đăng comment, tự suy mã kết nối")

- GitLab: mở #2463 (W1-01 trích dữ liệu bắt buộc + chuyển cho SR-05.1; milestone `ams-sr-05-1-go-live`); comment #2452 (note 1014057).
- 18 trường sửa được trên phiếu `s02_approval` (11 chung + 7 riêng), gợi ý `${s01f_shop_value.rows_derived.0.sug_<input>}`.
- AD-8: bước mới `s04c_update_value` gộp bản ghi đang có (`s04b`) với giá trị đã duyệt; bước ghi đổi tên `s04d_update_dsms_shop`.
- AD-9: mã kết nối tự suy ở `s01c_lookup.connector` (8xxxx ⇒ `L`+4 số cuối, 58xxx ⇒ `VX`+3 số cuối); `connector_code` tuỳ chọn.
- AD-10: sửa review Pass 2 (trạng thái true/false, lọc khoá `shop_value`, cắt khoảng trắng, `shopType` list thật, bỏ trường null, `reply_cause` theo ảnh).
- AD-11: `approval_step_policy._decide` ⇒ `(None, "human_required")` khi phiếu chặn bước ghi `approver_sso` (`approval_auto_rules.gated_strategy_servers`).
- T-8 xong offline: test chuỗi resume duyệt chậm trong `test_mcp_approver_sso.py` (23 test).
- Review Pass 3: DUYỆT (P3 đã sửa). Test local 179 đạt; đỏ còn lại ⊂ đỏ của `ci` ce643a52.
- Còn chờ: T-1, T-2 (mã ShopType thật, `dsms-check.mjs` sau khi tài khoản kích hoạt), T-3 (shop thử, kiểm PUT), T-4 (B ký ADR-0111), T-9 (A ký RAI), T-10/T-11 (owner cho chạy EKS/E2E), T-13 (AMS xác nhận thẻ), OQ-10 (TK TM FPT), OQ-11 (đọc lại kho).
