# ams-inc-11-1-aegis — Stage 4a done (generated docs + lane row + guide + readiness)

> Spec: `docs/specs/ams-inc-11-1-aegis.html` · Issue #2091 · nhánh `feat/ams-inc-11-1-aegis`. Không commit, không push, không deploy.
> Không đụng: pack/overlay/draft/golden/test của Stage 2–3, spec, engine, `infra/`, bất kỳ file `.py`.

## Files changed (Stage 4a)

| File | Việc |
|---|---|
| `docs/integrations/mcp-requirements.html` + `.xlsx` | sinh lại (`build_mcp_requirements.py`): 63 → **64 hệ thống**, 178 → **179 tool**, 148 → **149 đọc** (thêm `vac-order-read`; hợp đồng đầu ra `lc-payment-read` và các workflow dùng). html 90 dòng đổi, xlsx +575 byte. |
| `docs/integrations/mcp-tool-contracts.html` | sinh lại (`build_mcp_tool_contracts.py`): +106 dòng ròng (14.860 → 14.966), `git diff --stat` **1106 +, 984 −**. |
| `scripts/e2e/fixtures/pack_goldens.json` | + hàng `wf_ams_inc_11_1` (golden `services/tests/fixtures/workflow_golden/wf_ams_inc_11_1.jsonl`, tenant `long_chau`, ref "spec ams-inc-11-1-aegis R-8 (#2091) …"). |
| `docs/guide/digital-worker-team-test-guide.html` | hàng `wf_ams_inc_11_1` (1 dòng) viết lại cho 2.0.0. |
| `docs/_handoff/ams-inc-11-1-aegis-stage-4-done.md` | file này. |

## 1. Tài liệu sinh

Trình sinh là tất định và không có cờ sinh từng phần: chạy lại **toàn bộ**. Diff của `mcp-tool-contracts.html` phần lớn là khối đổi chỗ (thêm hệ thống `vac-order-read` chèn một khối mới, các khối sau dịch xuống; `diff` ghi xoá + thêm), phần còn lại là khối `lc-payment-read` có thêm trường đầu ra (hợp đồng đầu ra, đọc từ fixture) và cột workflow dùng. Chưa tách từng nguyên nhân trong ~2.000 dòng đổi. Bản commit trên `origin/ci` còn khớp bộ sinh (test xanh ở ci), nên mọi thay đổi do nhánh này (vac-order-read, lc-payment-read, binding/pack INC-11.1), không phải trôi sẵn.
`test_mcp_tool_contracts_doc::test_build_is_deterministic_and_committed_file_is_current` **xanh** (đỏ ở cuối Stage 3).

## 2. Hàng lane `pack_goldens`

Hàng mới cuối danh sách (sau `wf_ams_sr_22_3`). `plan_row` (offline) cho: instance `wf_ams_inc_11_1.long_chau`; mock `jira-requester-read`, `vac-order-read`, `lc-payment-read`; `company_sso_servers = [lc-payment-read, vac-order-read]`; cần cài `ams-w2-order-payment-investigation 2.0.0` + `ams-w1-ticket-coordination 1.15.0` (đích bàn giao `wf_ams_w1_02`). `test_every_listed_golden_plans[wf_ams_inc_11_1]` xanh (tham số hoá theo mọi hàng).
**Chưa chạy lane trên EKS** (máy này không có kubeconfig). Như INC-08.1 (#1596): lane chạy bằng tài khoản mật khẩu không có `identity_provider`, nên hàng có server `company_sso` sẽ **SKIP có lý do** tới khi có persona SSO; danh tính Monitor thật chỉ kiểm được ở T-5/T-8 trên CI.

## 3. Hướng dẫn test

Hàng INC-11.1: đầu vào (3 ô ticket, `order_code`, `ticket_code` — chat hỏi khi ticket không ghi —, `payment_code` nâng cao tuỳ chọn, `pl` tuỳ chọn), điều kiện chạy (ảnh/clip đính kèm + Monitor, chỉ đọc), không ghi Jira, chuyển WF-W1-02 chỉ khi có PL và đủ số; ca đúng `VAC-MOCK-1101` / `TK-MOCK-1101` / `PC-MOCK-1109` / `PL1.1` (vượt 200.000 đ); ca lỗi: ticket chỉ pdf+xlsx / không Monitor / thiếu mã phiếu, `VAC-MOCK-1103` không nhập mã (nêu `PC-MOCK-1131`, `PC-MOCK-1132`), để trống PL; kèm dòng năm kết luận. HTML kiểm cân thẻ (không lệch).

## 4. `wf_readiness --workflow wf_ams_inc_11_1`

```
wf_ams_inc_11_1 (pack ams-w2-order-payment-investigation): 2 missing · 14 unknown · 24 ok · exit 1
  [missing] tool/mcp_team @s01a_get_vaccine_order_by_ticket vac-order-read.getVaccineOrderByTicket verified_against: verified_against=null — chưa đối chiếu với hệ thống thật → … ghi verified_against: YYYY-MM-DD trong tools/mcp_mock/fixtures/vac-order-read.json
  [missing] tool/mcp_team @s02a_get_payment_history lc-payment-read.getPaymentHistory verified_against: verified_against=null — … tools/mcp_mock/fixtures/lc-payment-read.json
  [unknown] tool/mcp_team @s00a_jira_get_issue jira-requester-read.jira_get_issue verified_against: fixture không có field verified_against
  [unknown] mcp_endpoints[jira-requester-read|vac-order-read|lc-payment-read, ci] ×3 và mcp_servers[long_chau, <3 server>] ×3: không có export/DB registry (--endpoints/--db)
  [unknown] table/data_owner @s03b_conclusion ams_w2_conclusions: không có provenance, owner chưa ghi
  [unknown] env/devops AGENTOS_MCP_AEGIS_BASE_URL ×3 và mcp_credentials[long_chau, <3 server>] ×3: không có registry
```
- Khoảng trống `e2e_lane` của INC-11.1 **đã hết** (có hàng lane). Còn lại: 2 `missing` = `verified_against` chờ lượt gọi thật (T-A / T-8 — cần aegis + cặp mã thật, ghi ngày vào hai fixture); 14 `unknown` là thiếu registry/export (aegis/endpoint) và provenance + owner của bảng `ams_w2_conclusions` (khai trong overlay: việc của chủ dữ liệu, cùng gap với INC-08.1). INC-08.1 cùng lệnh: 0 missing · 10 unknown (exit 2) để so.

## Cổng thoát

```
python -m pytest --noconftest -q -p no:cacheprovider -o addopts='' services/tests/test_mcp_tool_contracts_doc.py services/tests/test_pack_golden_lane.py \
    services/tests/test_mcp_requirements_doc.py services/tests/test_ams_2077_sr223_pack.py services/tests/test_env_importer.py services/tests/test_s3i_gen_platform.py services/tests/test_wf_readiness.py
→ 3 failed, 115 passed, 19 errors (nhánh này)   ·   3 failed, 115 passed, 19 errors (origin/ci sạch, git archive)
```
Danh sách đỏ **giống hệt từng tên**: `test_mcp_requirements_doc::test_no_deferred_tool_is_asked_for`, `test_pack_golden_lane::test_inc08_plan_derives_instance_handoff_target_and_company_sso_servers` (đòi `pack_version 1.2.0`), `test_s3i_gen_platform::test_the_dispatcher_targets_every_published_route_workflow` + 19 error cần PG (`test_env_importer`, `test_wf_readiness::…same_gaps`). Đỏ đã bỏ so với cuối Stage 3: `test_mcp_tool_contracts_doc::test_build_is_deterministic…`. `ruff check scripts/e2e docs/integrations/_tools`: 1 lỗi F401 có sẵn (`comprehensive_reconciliation_e2e.py`, y hệt trên origin/ci); không file `.py` nào bị đổi.

## Còn lại cho giai đoạn sau

Rà code G8 độc lập, quét bí mật toàn diff (G9) trước commit, chạy chốt chặn `scripts/test-eks.sh` (PG), sửa tên bước trong spec §Design (xem Stage 2, mục 1), T-5 (credential Jira chủ worker, cài `install-all.sh`, lane trên dev EKS sau khi #2092 merge), T-A/T-8 (`verified_against`, 3 lượt chạy thật), OQ mở.
