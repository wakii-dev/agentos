# ams-sr-22-1-aegis — Stage 1 done (#2132)

Spec: `docs/specs/ams-sr-22-1-aegis.html` (B duyệt 2026-11-16, phương án a). Nền: `origin/ci` `02dc96fb` (đã có SR-22.2 #2090 và dòng voucher; rebase từ `10bf13bb` ở review F-1).

## Đã làm

| Việc | Chỗ | Version |
|---|---|---|
| Workflow mới `wf_ams_sr_22_1` (12 bước, long_chau): ticket → cổng «đủ thông tin» (dòng SR-22.1 = mẫu SR-23.1) → `getOrderHistory` bằng SSO của Monitor → user theo bước, giờ tạo / thu tiền / hoàn tất / chốt, sửa lần cuối, hẹn giao → đối chiếu mã user requester viết → `missing_info` / `order_not_found` / `info_incomplete` / `order_read` → ảnh → W1-02 | `packs/authoring/fragments/wf_ams_sr_22_1.json` | 1.0.0 |
| Bảng W2: `ams_ticket_required_fields` + 3 dòng SR-22.1; `ams_w2_conclusions` + SR-22.1 TADS `order_read` → PL1.1; `tenant_params.long_chau.sr021_log_retention_days` = 7 | overlay W2 | 1.5.0 / 1.17.0 |
| Pack W2 sinh lại bằng hàm của `--finish` (`_dwf_finish_support`); 10 workflow lệch generator sẵn trên ci giữ nguyên chữ (như #2126) | `packs/ams-w2-order-payment-investigation.json` | — |
| W1: route SR-22.1; dòng từ khoá TADS «log thao tác» SR-22.3 → SR-22.1; + «lịch sử thao tác», «user thao tác» (không thêm «kiểm tra đơn hàng», AD-8); fields TADS · SR-22.1 `monitor_only`; `allowed_targets` s07c; dòng route ở draft | pack W1 (sửa tại chỗ, tiền lệ #2084/#2085/#2126), draft W1 | routes 1.8.0, keywords 1.9.0, fields 1.12.0, W1-01 1.38.0 (sau rebase lên `02dc96fb`, review F-1) |
| Mock: đơn …2101 (đủ bước, 2 lần thu, sửa cuối, hẹn giao), …2102 (đang mở, bước 11 + 99, chưa thu), …2103 (đơn cũ, hết hạn lưu log) | `tools/mcp_mock/fixtures/lc-rsa-order-read.json` | chỉ thêm |
| Golden 15 ca + `_broken`; lane `pack_goldens`; docs MCP sinh lại (80 workflow) | fixtures, scripts, docs/integrations | — |
| Test mới `test_ams_2132_sr221_pack.py` (26); sửa 14 file test cũ (ghim version, tập use case / workflow, ca hoà TADS log + HĐĐT) | `services/tests` | — |

## Đo (offline, `--noconftest`, chạy theo nhóm)

- Test mới 26 pass. Nhóm A 106 pass, nhóm B 149 pass, nhóm C 234 pass; đỏ còn lại đều đỏ trên `origin/ci` sạch (worktree `tmp/wt-base-2132`): `test_s1_w1_pack` ×2 (generator structure, lint), `test_s3_w2_pack::finished_pack_is_the_draft_plus_the_overlay`, `test_ams_2102::test_only_log_trace_references_a_soft_read_definition`, `test_mcp_requirements_doc::test_no_deferred_tool_is_asked_for`, `test_s3i_gen_platform::test_the_dispatcher_targets_every_published_route_workflow`; ERROR = cần PG.
- Golden `wf_ams_sr_22_1` rc 0 (decision_strict 1.0, 0 write, 0 PII); `_broken` rc 1.
- Đỏ khi gỡ: trả dòng «log thao tác» về SR-22.3 ⇒ 3 test đỏ; bỏ dòng kết luận SR-22.1 ⇒ 2 test đỏ.
- `PYTHONIOENCODING=utf-8 python scripts/check_pack_versions.py --base origin/ci services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json services/runtime/workforce_seed/packs/ams-w2-order-payment-investigation.json`: `base=02dc96f`, exit 0. Chỉ có cảnh báo #2068 về bảng dùng chung. Bản ghi «exit 0» trước đó không kiểm gì: lệnh chạy không truyền path, nên script chỉ đọc pack đã stage, mà lúc đó chưa có gì stage (review F-3). Trên Windows phải dùng path dạng `/`; path `\` làm `git show` trả rỗng, pack bị coi là mới và lần kiểm lại không kiểm gì.

## Senior review (G8), 2026-11-16

Pass 2–3 ghi trong spec §Reviewer Log. Kết quả: F-1 P0 (trùng version với ci) và F-2 P1 (mã đơn bị đọc thành mã user) đã sửa; F-3…F-5, N-2 và N-3 đã sửa; N-1 P2 giữ lại và theo dõi ở #2133. Còn 0 P0–P1. Đo sau sửa: `test_ams_2132` 30 pass; 2126 92, 2121 80, 2090 10, 2085 29, 2054 39, 2077 17; golden W2 SR-22.x/23.x 13 pass. Đỏ còn lại giống hệt `origin/ci` sạch.

## Chưa làm / giới hạn

- T-0 (shape thật của `getOrderHistory`), pytest Job EKS (`scripts/test-eks.sh`), E2E CI: máy dev không có `~/.kube/agentos-eks-dev.yaml`.
- Senior review xong (xem trên). MR vào `ci` kèm `Closes #2132`.
- Ca kiểu TADS-66053 (ai sửa giờ hẹn giao): hệ thống chỉ có «sửa đơn lần cuối» (AD-5), workflow nói rõ không biết trường nào được sửa.
