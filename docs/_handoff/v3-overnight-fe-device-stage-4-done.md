# v3-overnight-fe-device — Stage 4 (TO-4: E2E + review + đồng bộ + MR) DONE

> Spec: `docs/specs/v3-overnight-fe-device.html` §Tasks **TO-4**. Orchestrator prompt: `docs/_handoff/v3-overnight-fe-device.md`. Vào từ: `…-stage-3A-done.md`.

## 0. Một dòng

Nhánh đã rebase lên `origin/ci`, deploy kind, E2E qua ingress xanh trên cả 6 lane (sau khi dọn 91 run kẹt — TD-0596), senior review Pass 1 không còn P0–P1; **R-4 ❌ tách làm sau** (OQ-R4); chờ số test PG, scan, commit, MR.

## 1. Đã làm

- **Rebase** lên `origin/ci`: 5 commit, không conflict; backup `backup/v3-overnight-pre-rebase`.
- **Deploy** api / worker / ui-v2 / bff; ui-v2 deploy lại sau bản vá review.
- **E2E qua ingress kind** (log `tmp/e2e-local/<dir>`):

| Lane | Kết quả | Log dir |
|---|---|---|
| device2 (extension) | 17/17 | `20261020-094459-75599` (lượt quick đầu) |
| parity | 20/20 (lượt đầu) · 20/20 (sau deploy lại ui-v2) | `20261020-094459-75599`, `20261020-102100-47407` |
| teach (model thật, sau deploy lại ui-v2) | 19/19 | `20261020-102100-47407` |
| golden2 · device1 · teach_byot — lượt đầu | 31/50 · 27/33 · 5/13 (run kẹt `running`, xem §2) | `20261020-094459-75599` |
| golden2 · device1 · teach_byot — sau dọn 91 run kẹt | 50/50 · 48/48 · 24/25 (o3e chập chờn) | `20261020-101741-45225` |
| teach_byot chạy lại ×2 | 25/25 · 25/25 | `20261020-102031-47047`, `20261020-102037-47159` |

> Ánh xạ lane ↔ thư mục đã đối chiếu từ log `tmp/stage4/e2e-*.log` (orchestrator, 2026-10-20).

- o3e (teach_byot) chập chờn 1/3 lượt → TD-0597; 2 lượt chạy lại đều 25/25.

## 2. Root cause run kẹt (TD-0596)

- **Triệu chứng:** lần chạy đầu golden2 **31/50**, teach_byot **5/13**, device1 **27/33** (token 300s hết hạn khi chờ).
- **Gốc:** run có bước `placement=device` mà máy không về được **retry `edge_dispatch` không giới hạn** (attempt tới 147); **91 run `Running`** từ 2026-10-16…20 chiếm slot activity ⇒ run mới kẹt `running`.
- **Xử lý:** terminate 91 run cũ trên cụm `agentos` (B đồng ý 2026-10-20). **Sau:** golden2 50/50 · device1 48/48 · teach_byot 25/25.
- **Chưa định vị** nơi đặt retry (`_retry_policy_for` mặc định 3 lần; có thể từ `worker_retry` của step hoặc lỗi không non-retryable) — ghi sổ TD-0596 (P1, Open).

## 3. Senior review Pass 1 (model mạnh nhất, diff `origin/ci...HEAD`)

0 P0–P1 còn lại. Đã vá, mỗi bản có test đỏ-khi-gỡ:
- **[P1]** `teachReducer` chốt bước biểu mẫu ở `HYDRATE` đầu ⇒ nay chỉ `STEP_CHANGED`/`ACTIVATED` chốt (`stepPinned`) (R-5).
- **[P1]** chuyển nhân viên số "Riêng tôi" ⇒ refetch 404 thành màn lỗi ⇒ nay đặt hồ sơ từ response `_written` (R-3).
- **[P2]** TD-0581 `Modal` giành focus — sửa tận gốc, bỏ workaround ở consumer.
- **[P3]** chỉ máy `active` mới có "Cấp quyền thư mục".
- FE vitest **556/556**, tsc 0.

## 4. Test PG

nhánh 13.002 passed · 130 đỏ **trùng khít** 130 đỏ của baseline `origin/ci` (0 net-new, 0 fixed) — container `agentos-test-pg` :5434, 6 chunk `-n 4`, danh sách `tmp/stage4/pg-{branch,baseline}/failed.txt`

## 5. Scope R-1..R-7

Trạng thái R-1..R-3, R-5..R-7 lấy từ spec/handoff các stage trước; **chưa kiểm lại từng R trong lượt này** ngoài những gì ghi ở trên.

| R | Nội dung | TT |
|---|---|---|
| R-1 | Đồng bộ tài liệu với code thật | ✅ Stage 0 (`e80fd7a`); Stage 4 đồng bộ tiếp (tracker/spec/handoff) |
| R-2 | Màn "Thiết bị": liên kết + cấp thư mục + thu hồi | ✅ `pages/Devices.tsx`, route `/devices` (thiếu route đọc grants — TD-0589) |
| R-3 | Vòng đời nhân viên số trên `/workforce` (tạo/chuyển/lưu trữ) | ✅ `WorkerCreateDialog.tsx`, `WorkerLifecycle.tsx`; P1 review đã vá |
| R-4 | Chọn kỹ năng khi tạo quy trình qua chat | ❌ — DAG không có task (T-27 picker); B quyết tách làm sau (OQ-R4) |
| R-5 | Wizard về MỘT SoT (INV-1) + xoá `WizardEntry.tsx` | ✅ trừ `TeachActivatePanel.tsx` còn `useState` (TD-0583) |
| R-6 | G-5: ground bước kiểm tra + `contract_validate` vào vòng chat | ✅ (TO-3A); đo model thật: teach 19/19 |
| R-7 | Đồng bộ tài liệu cùng commit | 🟡 tài liệu đã sửa; còn số PG, scan, commit, MR |

## 6. Ledger TD-0588…TD-0597

| ID | Sev | Tóm tắt |
|---|---|---|
| TD-0588 | P2 | user-guide (VN + EN) chưa có mục Thiết bị và vòng đời nhân viên số |
| TD-0589 | P2 | không có route đọc thư mục đang cấp cho máy (hộp cấp quyền mở ra rỗng) |
| TD-0590 | P3 | `amount_diff` coi cặp `_left/_right` tiền là bằng chứng reconcile đã so |
| TD-0591 | P3 | `rules[]` liệt `CHECK_MISSING` cho cả luật không phải ngưỡng |
| TD-0592 | P3 | câu nối "các điểm trên" mà điểm chặn không hiện cho người dùng |
| TD-0593 | P3 | nút Tạo/Vòng đời hiện cho cả người không có `workers.write` |
| TD-0594 | P3 | không invalidate cache org-chart sau tạo/chuyển/lưu trữ |
| TD-0595 | P3 | `WizardFlow.recordings`/`teaching` (DẠY LẠI) không tới được — code chết |
| TD-0596 | **P1** | retry `edge_dispatch` không giới hạn (§2) |
| TD-0597 | P3 | o3e chập chờn 1/3 (model trả `held`) |

Chi tiết: `docs/techdebt/TECHDEBT.md`.

## 7. Việc còn lại

1. Điền số PG (`nhánh 13.002 passed · 130 đỏ **trùng khít** 130 đỏ của baseline `origin/ci` (0 net-new, 0 fixed) — container `agentos-test-pg` :5434, 6 chunk `-n 4`, danh sách `tmp/stage4/pg-{branch,baseline}/failed.txt``) → scan (`secret-scan.sh`) → commit → push + MR vào `ci` (orchestrator, B3/B4). **Merge MR = B.**
2. **RAI checklist** do A làm trước mọi deploy ngoài kind (ADR-0071).
3. **R-4**: spec/lát riêng cho picker kỹ năng qua chat (T-27 FE).
4. **TD-0596** (P1): định vị retry `edge_dispatch`, lỗi non-retryable / `schedule_to_close` có hạn + pre-flight `e2e-local.sh`.
