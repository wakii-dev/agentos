# ams-inc-15-1-monitor-sso — done (offline) · #2065

Spec `docs/specs/ams-inc-15-1-monitor-sso.html` (B duyệt 2026-11-14, OQ-1..OQ-4 theo đề xuất,
ADR-0103 Accepted). Nguồn: E2E TADS-66968 — lượt tự động INC-15.1 1.3.3 lỗi ở bước tra cứu aegis
đầu tiên vì `token_strategy: user` cần phiên của người chạy.

## Đã làm (chỉ dữ liệu pack + test, không đổi runtime)

| File | Thay đổi |
|---|---|
| `packs/ams-w1-ticket-coordination.json` | `ams_use_case_fields` 1.3.0 → 1.4.0: dòng `TADS · INC-15.1` `monitor_only` (R-1, như INC-03.1) |
| `docs/specs/_tools/dwf-tool-bindings.json` | `INC-15.1#0.after` → bước generator `s00b_ticket_facts` |
| `packs/drafts/ams-w2-…json` | bước INC-15.1 sinh lại (`s00` → `s00a` + `s00b`), `definition.mcp_server_strategies` 4 server lc-* = `item_actor_sso` |
| `packs/authoring/ams-w2-…json` | INC-15.1 1.4.0: `s00b` (monitor_email, has_monitor, lookup một mục); `s01a`/`s03a`/`s03b` = `for_each` một mục `actor_from`; `s02a` lặp `run_serial_items` mang Monitor; tham chiếu `items.0.*`; `s01b`/`s04a`/`s04b` guard `has_monitor`, `s01b` degrade "chưa có Monitor"; `s04e_handoff` + `monitor` (AD-8) |
| `packs/ams-w2-…json` | sinh lại (finish_w2, byte-identical khi chạy lại) |
| golden `wf_ams_inc_15_1{,_broken}.jsonl` | Monitor giả lập trên ticket; case mới `h_no_monitor` |
| tests | `test_ams_2065_inc151_monitor_sso.py` (mới, 6), `test_s3_w2_pack.py`, `test_s1_w1_pack.py`, `test_ams_2054_inc031_followups.py` |
| `docs/integrations/mcp-tool-contracts.html` | sinh lại |
| `docs/roadmap/decisions/0103-item-actor-sso.md` | Status Accepted (OQ-4) |

## Bằng chứng

- Golden INC-15.1 14/14, decision_strict 1.0, rc 0; broken rc 1. `pack_lint` W2 0 finding.
- Test offline: danh sách đỏ của nhánh = baseline `origin/ci` (không đỏ mới).
- Catalog CI: 4 tool lc-* `effects = read`, `delegation_level = L0` (hub chỉ cho `item_actor_sso` với read/L0).
- Senior review Pass 1: 0 P0/P1; P2 test W1 hành vi (đã thêm), P2 bàn giao thiếu Monitor (đã sửa, AD-8),
  P3 câu chữ spec/_comment (đã sửa).

## Chưa kiểm / việc sau merge (T-7)

- Test PG (EKS Job) chưa chạy: ECR `GetAuthorizationToken` bị từ chối (profile hiện tại).
- **Bắt buộc trước E2E:** usage đổi tên `s00_jira_get_issue` → `s00a_jira_get_issue` ⇒ factory.admin gắn
  lại credential Jira ("Jira AMS") cho `s00a_jira_get_issue × jira`, rồi publish 1.4.0.
- E2E: ticket TADS mới [AI TEST] → W1-01 mở phiếu W1-02 (AMS chọn Monitor) → lượt quét sau bàn giao
  INC-15.1 → tra cứu bằng phiên Monitor (Monitor đăng nhập AgentOS nếu chưa có phiên) → W1-02 ghi
  PL + Assignee và comment kèm ảnh.

## #2066 — W1-01 giữ bảng cũ (E2E TADS-66971)

- Lượt quét W1-01 1.31.0: `s07d_fields.applies = 0` cho TADS · INC-15.1 ⇒ bàn giao thẳng INC-15.1, lượt
  `degraded` "chưa có Monitor" (INC-15.1 1.4.0 chạy đúng nhánh R-3).
- Gốc: dòng bảng gắn vào bản workflow lúc cài (`pack_tables.pinned_versions`) ⇒ phải bump workflow.
- Sửa: `wf_ams_w1_01` 1.31.1; cổng `scripts/check_pack_versions.py::stale_table_reads` (+ test) — đỏ trên
  diff của #2065, xanh sau sửa.
- Sau deploy: kiểm W1-01 1.31.1 published, tạo ticket TADS mới, chờ phiếu W1-02.

## #2068 — assignee CuongVD14 không tồn tại trên Jira (E2E TADS-66975)

- E2E TADS-66975 chạy trọn: INC-15.1 bằng phiên Monitor khaidd3, W1-02 đính **2 ảnh** (576107/576108) +
  **comment** (1567687); chỉ `s06c_jira_update_issue` vỡ 400 vì assignee `CuongVD14` không có trên Jira.
- Sửa: `ams_w2_conclusions` 1.6.0 — để trống assignee INC-15.1 not_refunded (W1-02 set PL2.2, AMS tự gán).
  INC-15.1 1.4.2.
- Lỗi tiềm ẩn do blanking lộ ra: `s04d_ticket_text.conclusion_sentence` nối chuỗi với `handoff_assignee`
  None ⇒ cả câu "Kết luận …" rỗng, note mất dòng kết luận. Sửa null-safe bằng `cell_text()`.
- Cổng `check_pack_versions.stale_table_reads` tinh chỉnh (#2068): bảng dùng chung đổi mà ít nhất một
  reader bump ⇒ các reader khác chỉ CẢNH BÁO (dòng của chúng không đổi); không reader nào bump ⇒ CHẶN
  (đúng bug #2066). 4 reader còn lại của ams_w2_conclusions (INC-03.1/07.1/08.1/21.1) là cảnh báo.
- Golden 14/14 rc 0, broken rc 1; pack_lint 0; gate rc 0.
