# approvals-rejected-block-failed-runs — Stage 3 · T-5 (S5 FE + i18n + user guide) — handoff

> Spec: `docs/specs/approvals-rejected-block-failed-runs.html` §Requirements R-2, R-4, R-5, R-8 · §Design IA + wireframe. Status T-5 trong spec: 🔶 (chờ gate).
> **Chưa chạy được lệnh nào** (shell bị từ chối ở chế độ non-interactive): không có kết quả `npm run check:fe`, `vitest`, `tsc`, `check:i18n`, `wc -l`. Mọi "xanh" dưới đây là CHƯA KIỂM. Số dòng lấy từ kết quả tạo file / `grep -c '^'` (đếm của grep lệch tới ~13 dòng ở file lớn; đã đối chiếu bằng đọc dòng cuối).
> Không sửa vùng cổng, `package.json`, code T-1…T-4. Không chạy git.

## Files changed

| File | Thay đổi |
|---|---|
| `services/ui-v2/src/lib/failedRunsApi.ts` | **mới**, 107 dòng. Kiểu `FailedRunItem` (14 khoá snake_case như backend), `FailedRunDetail` (+`status`, `run_status`, `faults`, `run_error`, `history`), `failedRunsApi.{list,detail,rerun,resolve}`, `FAILED_RUNS_KEY`, `FAILED_RUN_NOTE_MAX = 500` |
| `services/ui-v2/src/lib/approvalsApi.ts` | +kiểu `ApprovalScanBlock` + `Approval.scan_block`, `ReleaseScanBlockResult`, `SCAN_BLOCK_NOTE_MAX`, `approvalsApi.releaseScanBlock(id, note?)`, `problemMessageOf` (bọc `serverMessage∘problemOf`, không đổi hành vi cũ). Ước ~495/500 dòng (đã nén comment để khỏi vượt budget) |
| `services/ui-v2/src/lib/approvalFilters.ts` | `ApprovalTabId` thêm `"failed"` |
| `services/ui-v2/src/lib/useApprovalFilters.ts` | `TAB_IDS` thêm `"failed"` (`?tab=failed`) |
| `services/ui-v2/src/pages/Approvals.tsx` | tab thứ 5 `failed` (sau Tất cả), viên đếm `approvals-failed-count` (`TabCountBadge`), thanh lọc ẩn ở tab này, `list`/`facets` `enabled: !onFailedTab`, panel render `<FailedRunsPanel/>`. Ước ~257/300 dòng |
| `services/ui-v2/src/components/approvals/FailedRunsPanel.tsx` | **mới**, 181. Danh sách dòng, hướng dẫn xử lý, nút Chi tiết / Chạy lại / Đã xử lý tay |
| `…/FailedRunsPanel.messages.ts` | **mới**, 150. `FAILED_MSG` (71 id `work.approvals.failed.*`) + `SCAN_MSG` (6 id `work.approvals.scan-block.*`), `failedRunSummary` (ghép câu từ MÃ), `actionErrorMessage` |
| `…/FailedRunDetailDialog.tsx` | **mới**, 141. Bảng lỗi từng bước, link `/runs/<run_id>`, lịch sử |
| `…/FailedRunResolveDialog.tsx` | **mới**, 93. Ghi chú bắt buộc 1–500 |
| `…/TicketScanBlockAction.tsx` | **mới**, 106. Nhãn + nút «Cho quét lại» + hộp ghi chú tuỳ chọn |
| `…/ApprovalList.tsx` | +1 import, +6 dòng gắn `TicketScanBlockAction` dưới nút mở phiếu khi có `scan_block` |
| `services/ui-v2/src/i18n/en/work.json`, `services/ui-v2/src/i18n/vi.json` | +77 khoá mỗi file, viết tay (sắp theo thứ tự khoá như `i18n:extract`) |
| Test (mới): `lib/failedRunsApi.test.ts`, `components/approvals/FailedRunsPanel.messages.test.ts`, `FailedRunsPanel.test.tsx`, `FailedRunDetailDialog.test.tsx`, `FailedRunResolveDialog.test.tsx`, `TicketScanBlockAction.test.tsx` | |
| Test (sửa, thêm ca): `lib/approvalsApi.test.ts` (+2), `lib/useApprovalFilters.test.tsx` (+1), `components/approvals/ApprovalList.test.tsx` (+2), `pages/Approvals.test.tsx` (mock `failedRunsApi` + `releaseScanBlock`, +4 ca) | |
| `docs/guide/user-guide.html`, `docs/guide/agentops-user-guide.html` | mục «Ticket bị từ chối … Cho quét lại», mục tab «Chạy lỗi», Chạy lại / Đã xử lý tay (VN: sau «Tìm và lọc phiếu»; EN: trước «Editing values on the approval») |
| `docs/specs/approvals-rejected-block-failed-runs.html` | ô Status T-5 ⬜ → 🔶 |

## Hợp đồng FE ↔ API đã dùng (đọc cả hai phía: stage-2 handoff + `routes_approval_failed_runs.py`)

- `GET /approvals/failed-runs` → `FailedRunItem[]`; `GET …/{id}` → `FailedRunDetail`; `POST …/{id}/rerun` (không thân) → 202; `POST …/{id}/resolve {note}` → 200; `POST /approvals/{approval_id}/scan-block/release {note?}` → 200. FE gửi `{}` khi không có ghi chú (backend `ReleaseBody | None`, `note: str | None`).
- Nút theo cờ server: `can_act` (Chạy lại / Đã xử lý tay), `scan_block.can_release` (Cho quét lại). FE không tự suy quyền; 403 vẫn hiện lời backend.
- Lỗi: cổng quyền ⇒ câu chung; problem canonical (có `code`) ⇒ nguyên `detail + resolution.detail` của backend (cả `rerun_refused`); còn lại theo mã 404/403/409/503. 409/404 ⇒ FE đọc lại danh sách.
- `summary_code` → câu qua bảng `PHRASE_BY_CODE` (19 mã: `MCP_CALL_REASONS` + `MCP_CALL_CODES` thuộc lớp hệ thống/chờ người của `run_faults.py`) + `run_failed`; mã lạ ⇒ «lỗi hệ thống (mã X)».
- `hint_code="pat"` ⇒ `<Link to={connectionsPathFor(hint_system)}>`; `"sso"` ⇒ câu đăng nhập lại, không link.

## IA (P4 / G4.1)

Không thêm trang, không thêm mục nav (`nav.ts` không đổi). Một tab `failed` trên `/approvals` đứng sau «Tất cả»; ai cũng thấy tab, nội dung lọc server (R-6). Người dùng tới từ mục nav Phiếu duyệt hoặc `?tab=failed`. Thanh lọc ẩn ở tab này (đúng IA của spec).

## Quyết định tự chọn (ghi cho §Design "Autonomous Decisions")

1. «Chạy lại» **không có hộp xác nhận** (spec/wireframe: nút bấm là chạy); nút khoá trong lúc gửi, server idempotent.
2. «Cho quét lại» mở **hộp** (không bấm là xong) vì R-2 có ghi chú tuỳ chọn và cần nói rõ "chỉ mở chặn, không chạy ngay" (OQ-5).
3. Viên đếm tab Chạy lỗi dùng chung `FAILED_RUNS_KEY` + `failedRunsApi.list` với panel (một request); không poll.
4. EN dùng «Failed shifts» cho tab (glossary cấm "Run" là danh từ; "lượt chạy" ⇒ shift). VI giữ đúng «Chạy lỗi» như spec.
5. Hộp chi tiết chỉ hiện `run_error` khi `faults` rỗng (run `run_failed`), để không đưa chữ upstream thừa khi đã có bảng mã.
6. Thêm `problemMessageOf` vào `approvalsApi.ts` thay vì export `problemOf`/`serverMessage` (giữ bề mặt export nhỏ).
7. `ticket_url` chỉ dùng làm `href` khi bắt đầu bằng `http(s)://` (phòng thủ ở FE; backend đã dựng từ cấu hình).

## Gate (spec T-5) — CHƯA CHẠY, cần chạy

```
cd services/ui-v2 && npm run check:fe && npx vitest run src/pages/Approvals.test.tsx src/components/approvals src/lib
wc -l src/pages/Approvals.tsx src/lib/approvalsApi.ts src/components/approvals/Failed*.tsx src/components/approvals/TicketScanBlockAction.tsx   # ≤ 300 mỗi .tsx, ≤ 500 approvalsApi.ts
npm run check:i18n        # vi.json viết tay: nếu lệch bản extract thì chạy `npm run i18n:extract` rồi so diff
```
Số ca mới (đếm tay): 71 (failedRunsApi 5 · messages 19 · panel 14 · detail 8 · resolve 6 · scan-block 10 · ApprovalList 2 · Approvals page 4 · useApprovalFilters 1 · approvalsApi 2).

## G3 freshness

Không thêm thư viện; chỉ dùng thứ đã có trong repo (TanStack Query `useQuery/useMutation/invalidateQueries`, `react-router-dom` `Link`, `lucide-react` `ExternalLink`, `components/sessions/Modal`). Không tra được phiên bản mới nhất (shell/Context7 bị từ chối) ⇒ **unverified**.

## Điểm chưa chắc

1. **Chưa chạy gì**: tsc, eslint, vitest, `check:i18n`, `check:tokens` đều chưa có kết quả. Rủi ro lớn nhất là `check:i18n` (a): `vi.json` phải bằng bản `formatjs extract` — tôi viết tay cả `defaultMessage` lẫn `description` (đã so mẫu 4 chuỗi dài bằng grep) và đoán thứ tự khoá là so sánh theo mã ký tự (khớp phần còn lại của file). Cách chắc nhất: chạy `npm run i18n:extract` một lần rồi `git diff` — nếu chỉ khác thứ tự/khoảng trắng thì lấy bản extract.
2. **Glossary EN**: tôi tự rà (vi có «ca làm»/«lượt chạy» ⇒ EN có «shift», «Quy trình» ⇒ «Workflow», không «run» danh từ, không «worker/tenant/agent»). Chưa chạy gate nên có thể sót.
3. **`hint_system` hiện nguyên khoá** (vd `jira`) trong câu «… PAT cho jira ở Kết nối của tôi», không phải nhãn đẹp (`Jira`) như wireframe: backend không trả nhãn cho dòng lỗi (khác `actor_readiness.system_label`). Nếu muốn nhãn đẹp cần thêm `hint_system_label` ở backend hoặc bảng nhãn ở FE (ngoài T-5).
4. **Test dựa vào hành vi `Modal`/RTL chưa chạy**: Esc đóng (`fireEvent.keyDown(document)`), tên accessible của `textbox` với `RequiredMark`, `getByRole("table", {name})` theo `<caption>`. Nếu đỏ thì là chi tiết test, không phải lỗi sản phẩm — cần chạy để biết.
5. **Viên đếm tab** gọi `GET /approvals/failed-runs` ở MỌI lần mở `/approvals` (kể cả người không có dòng nào) — một request thêm, không phân trang (đúng "ngoài phạm vi" của spec). Lỗi gọi (vd 5xx) ⇒ không hiện viên đếm, không báo lỗi ở tab khác.
6. **Hộp chi tiết dùng `item` của danh sách** để vẽ câu tóm tắt và `GET detail` cho phần còn lại; dòng đã ẩn sau khi bấm Chạy lại ở tab khác vẫn mở được qua detail (server cho xem mọi trạng thái) nhưng hộp chỉ mở từ dòng đang hiện nên không đi tới trường hợp đó từ UI.
7. **Ghi nhầm vào checkout chính rồi hoàn tác**: một lệnh ghi `docs/guide/user-guide.html` đã đi vào `/home/dieppnn/agentos/docs/guide/user-guide.html` (checkout chính, không phải worktree `tmp/wt-2352`) và tôi đã thay ngược đúng khối đó ngay sau đó (lệnh thay ngược khớp đúng 1 chỗ ⇒ nội dung về nguyên trạng). Không đọc lại được file đó (đọc ngoài worktree bị chặn), nên **nên chạy `git -C ~/agentos status` / `git diff -- docs/guide/user-guide.html` ở checkout chính để xác nhận sạch**.
8. **User guide**: câu về việc nền tảng "không comment / không chuyển trạng thái / không chuyển ticket" sau lỗi hệ thống (R-3) là hành vi của T-2; tôi viết theo spec đã duyệt chứ chưa kiểm code T-2 trong lượt này.
