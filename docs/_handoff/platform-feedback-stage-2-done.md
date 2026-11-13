# platform-feedback — Stage 2 (C: FE client + UI + /feedback + i18n) handoff

Spec `docs/specs/platform-feedback.html` (APPROVED) · GitLab #1809 · T-7…T-10 · **chưa commit** · 0 dep mới.
API dùng theo `platform-feedback-stage-1-a.md` "API thật" (FeedbackDetail lồng, lỗi `{"detail":{"error","detail"}}`), module capture theo `stage-1-b.md` (`startRecording` async + `recording.done`). Không sửa module của 1-B, `lib/http.ts`, `lib/nav.ts`, backend, contracts.

## Files
| File | Trạng thái | LOC |
|---|---|---|
| `services/ui-v2/src/lib/feedbackTypes.ts` | new — bản sao tay schema `Feedback*` + hằng enum | 106 |
| `services/ui-v2/src/lib/feedbackApi.ts` | new — `feedbackApi.{settings,submit,listMine,get,reply,attachmentUrl}` + `buildCreateForm`, `buildReplyForm`, `feedbackErrorCode` | 82 |
| `services/ui-v2/src/lib/feedbackApi.test.ts` | new — enum/trường ⇄ `contracts/generated/ts/openapi.ts`, field multipart, đường gọi | 136 |
| `src/components/feedback/feedbackMessages.ts` | new — loại/mức độ/8 trạng thái/người thực hiện/lỗi capture + câu kiểm tệp | — |
| `src/components/feedback/FeedbackButton.tsx` | new — nút nổi, bản nháp, chụp/quay, thanh đang quay | 188 |
| `src/components/feedback/FeedbackPanel.tsx` | new — Modal lg, form, thành công | 191 |
| `src/components/feedback/FeedbackAttachments.tsx` | new | 124 |
| `src/components/feedback/FeedbackTimeline.tsx` | new | 90 |
| sub-component thêm (cho phép trong `components/feedback/`): `FeedbackContextPreview.tsx` (60), `FeedbackDetailModal.tsx` (80), `FeedbackReplyForm.tsx` (92), `FeedbackStatusBadge.tsx` (30), `feedbackFiles.ts` (kiểm tệp client), `useFeedbackSettings.ts` (query dùng chung + `FEEDBACK_KEYS`) | new | — |
| `src/components/feedback/{FeedbackButton,FeedbackPanel}.test.tsx`, `feedbackFiles.test.ts` | new | 199 / 199 / — |
| `src/pages/MyFeedback.tsx` / `.test.tsx` | new | 96 / — |
| `src/components/ErrorBoundary.tsx` | + `fallback?: ReactNode` (không truyền ⇒ như cũ) | 48 |
| `src/components/AppShell.tsx` | sau `</main>`: `<ErrorBoundary fallback={null}><FeedbackButton /></ErrorBoundary>` | 136 |
| `src/App.tsx` | `/feedback`, `/feedback/:feedbackId` bọc `RequireAuth`, trước `*` | 139 |
| `src/i18n/en/feedback.json` | new — 105 id | — |
| `src/i18n/vi.json` | chỉ qua `npm run i18n:extract` (+105 id `feedback.*`) | — |
| `scripts/fe-i18n-rules.json` | `areas.feedback = ["feedback"]` | — |

Mọi `*.tsx` mới ≤ 300 (lớn nhất 199).

## Nhãn cuối cùng (cho D — khớp `vi.json` / `en/feedback.json`)
| Chỗ | VI | EN |
|---|---|---|
| Nút nổi (chữ) | Báo lỗi | Report a problem |
| Nút nổi (aria-label) | Báo lỗi & góp ý cho team AI | Report a problem or send feedback to the AI team |
| Tiêu đề panel | Báo lỗi & góp ý | Report a problem |
| Loại | Lỗi hệ thống · Không biết cách dùng · Góp ý | System error · Not sure how to use it · Suggestion |
| Mức độ | Chặn công việc · Nghiêm trọng · Nhỏ | Blocks my work · Serious · Minor |
| Mô tả | Mô tả (bắt buộc, tối đa 4000 ký tự) | Description |
| Nút đính kèm | Chụp màn hình · Quay màn hình (tối đa 60 giây) · Tải ảnh lên · Đính kèm tệp | Take a screenshot · Record screen (up to 60 seconds) · Upload an image · Attach files |
| Đang quay | Đang quay {s}/60 giây · Dừng quay | Recording {s}/60 seconds · Stop recording |
| Xem trước ngữ cảnh | Thông tin gửi kèm (đã che dữ liệu nhạy cảm): Trang, Địa chỉ, Thời điểm, **Trình duyệt**, Kích thước cửa sổ, Ngôn ngữ, Phiên bản giao diện, Lỗi gần đây trên trang (n) | Information sent with the report (sensitive data masked): Page, Address, Time, **Browser**, Window size, Language, Interface version, Recent errors on the page (n) |
| Cảnh báo | Ảnh chụp và video có thể chứa dữ liệu trên màn hình của bạn (tên khách hàng, số điện thoại…). Hãy kiểm tra trước khi gửi. Thông tin gửi kèm đã được che token, email và số điện thoại. | Screenshots and videos may show data on your screen … already masked. |
| Nút gửi | Gửi đến team AI | Send to the AI team |
| Thành công | Đã ghi nhận – FB-xxxx (mã là link tới `/feedback/:id`) | Received – FB-xxxx |
| Link | Báo cáo của tôi | My reports |
| Trang `/feedback` | Báo cáo của tôi · cột Mã / Loại / Trạng thái / Cập nhật · Xem thêm | My reports · Code / Type / Status / Updated · Show more |
| 8 trạng thái | Đã nhận · Đang xem xét · Cần thêm thông tin · Đang xử lý · Đã xử lý · Không phải lỗi · Trùng báo cáo khác · Đã đóng | Received · Under review · Needs more information · In progress · Resolved · Not a bug · Duplicate · Closed |
| Dòng thời gian | Dòng thời gian · Bạn / Team AI / Hệ thống · Đã gửi báo cáo · Đổi trạng thái: A → B · Trả lời | Timeline · You / AI team / System · Sent the report · Status changed: A → B · Reply |
| Trả lời | Trả lời team AI · Gửi trả lời · "Team AI cần thêm thông tin — hãy trả lời bên dưới." (khi need_info) · đã đóng: "Báo cáo đã đóng — không trả lời thêm được…" | Reply to the AI team · Send reply |
| Giới hạn tệp (client) | Tối đa 5 tệp mỗi lần gửi. · Tổng dung lượng tệp tối đa 50.0 MB mỗi lần gửi. · Tệp {name} không thuộc loại được gửi (ảnh PNG/JPEG/GIF/WEBP, video WEBM/MP4, tệp TXT/LOG/JSON). | At most 5 files per report. · Files can total at most 50.0 MB per report. · File {name} is not an allowed type (…) |
| Lỗi chụp | không hỗ trợ / bị từ chối ⇒ gợi ý "Tải ảnh lên" | — |

## Hành vi chính
- Nút: `fixed bottom-5 right-5 z-40`; chỉ render khi `GET /feedback/settings` thành công (404/403/lỗi mạng ⇒ `null`; `noAuthRedirect` để widget không tự đẩy về /login). Không có QueryClient (test AppShell trần) ⇒ `null`. `installDiagnostics()` khi mount.
- Bản nháp (loại, mức độ, mô tả, tệp) giữ ở `FeedbackButton`; đóng/mở lại vẫn còn. Chụp: `captureScreenshot()` gọi đồng bộ trong handler, panel unmount lúc chụp, mở lại khi có kết quả. Quay: `startRecording({maxSeconds: settings.max_recording_seconds, onTick})` gọi đồng bộ; panel ẩn, thanh nổi "Đang quay n/60 giây" + "Dừng quay" (`role="timer"`); kết quả qua `recording.done` (cả khi hết 60 s / "Dừng chia sẻ"); tệp `screenshot-<ts>.png` / `recording-<ts>.webm|mp4`.
- Kiểm client trước khi thêm tệp (`feedbackFiles.checkFiles`): ≤ `max_files`, loại ∈ `allowed_types` (MIME gốc hoặc đuôi), tổng ≤ `max_total_bytes`; vượt ⇒ không thêm + ErrorNote. `accept` = `allowed_types.join(",")`.
- Ngữ cảnh: `collectContext(pathname)` lúc mở panel; cùng đối tượng đó được xem trước và gửi (`context=JSON.stringify(...)`). Mô tả gửi `trim()`; không che thêm ở client (server Redactor lo, AD-8).
- Lỗi API hiển thị qua `formatApiError` (đọc `detail.detail`), không `e.message`.
- `/feedback`: `useInfiniteQuery` cursor; `:feedbackId` ⇒ `FeedbackDetailModal` (Modal lg), đóng ⇒ `navigate("/feedback")`. Tệp tải qua `<a href="/bff/api/feedback/{id}/attachments/{attId}" download>`. Trả lời ⇒ invalidate `["feedback","detail",id]` + `["feedback","mine"]`. Status `closed` ⇒ ẩn form.

## Exit gate (lệnh nguyên văn, cwd `services/ui-v2`)
| Lệnh | Exit |
|---|---|
| `npm run check:fe` | **0** (eslint 0 warning, `[fe-tokens] OK`, `[fe-i18n] … ids=6210 en=6210 literals=0 failures=0 OK`, tsc, tsc e2e) |
| `npm run test` | **1** — `Test Files 2 failed \| 269 passed (271)`, `Tests 2 failed \| 2508 passed (2510)`; 2 đỏ phân tích bên dưới |
| `npm run build` | **0** (`[fe-bundle-i18n] … failures=0 OK`) |
| `(cd ../.. && .venv/bin/python scripts/error_contract_inventory.py --check-baseline docs/reports/error-contract-inventory.json)` | **0** — `Error-contract baseline guard passed: no new raw UI render risks.` |
| `node scripts/lint-copy-jargon.mjs <mọi file C>` (từ repo root; script nhận path) | **0** — `OK — 0 chuỗi hiển thị chứa jargon` (22 file) |
| `grep -niE '\bagents?\b\|trợ lý' src/i18n/en/feedback.json` | 1 (không khớp) |
| `wc -l src/components/feedback/*.tsx src/pages/MyFeedback.tsx` | tất cả ≤ 199 |
| `npx vitest run` các file feedback + AppShell/App/pageWidth/NoPermission tests | **0** — 15 file, 165 test pass |

Test mới của C: 62 (feedbackApi 17 · feedbackFiles 14 · FeedbackButton 12 · FeedbackPanel 10 · MyFeedback 9). Module 1-B vẫn 73/73.

### 2 test đỏ trong `npm run test`
1. `src/pages/Approvals.test.tsx › tiêu đề phiếu không tự đặt tên (R-13) › có summary …` — **có sẵn, không liên quan**: chạy riêng 3 lần đều đỏ (`api.getRun` được gọi với `"run_7"`); `Approvals.tsx` chỉ import approvals/devices/ui/i18n, không import file nào C sửa; `git diff HEAD` của `Approvals.tsx`/`.test.tsx`/`components/approvals`/`approvalsApi.ts` rỗng.
2. `src/lib/auditEventCatalog.test.ts › MỌI loại sự kiện BE ghi đều có nhãn riêng` — thiếu 8 nhãn: 5 **có sẵn** (`approval.auto_rule.{disabled,enabled,needs_attention}` trong `routes_approval_auto.py`, `http.client.connect`, `pack.catalog.reseed` trong `pack_tools.py` — các file BE này không đổi so với HEAD) + **3 mới do Stage 1-A**: `feedback.created`, `feedback.status_changed`, `feedback.replied` (`services/runtime/feedback/store.py:226/338/382/428`). Sửa cần `src/lib/auditEventCatalog.ts` (+ `en/admin.json` + extract) — **ngoài danh sách file của C, chưa sửa**. **INTEGRATION REQUEST IR-C1** (orchestrator hoặc C khi được cho phép): thêm vào `M` + bảng meta của `auditEventCatalog.ts` theo mẫu `issue.*`:
   - `admin.audit.event.feedback-created` "Nhận báo lỗi & góp ý mới" / "New problem report received" (ok)
   - `admin.audit.event.feedback-status-changed` "Đổi trạng thái báo lỗi & góp ý" / "Problem report status changed" (ok)
   - `admin.audit.event.feedback-replied` "Trả lời báo lỗi & góp ý" / "Problem report replied" (ok)
   rồi `npm run i18n:extract`. (Nếu test cũng đòi nhãn nhóm theo tiền tố `feedback.` thì thêm vào `EVENT_FAMILY_LABELS`.)

## Lệch / quyết định tự chủ
1. Thêm 6 file phụ trong `components/feedback/` (liệt kê ở bảng) để mỗi `.tsx` ≤ 300 và tách logic thuần (`feedbackFiles.ts`) / query dùng chung (`useFeedbackSettings.ts`).
2. Mặc định bản nháp: loại `bug`, mức độ `minor`.
3. Giới hạn ký tự trả lời = 4000 hằng ở FE (settings không có `max_reply`; khớp `MAX_REPLY` server).
4. Nút nổi vẫn hiện trong lúc chụp ảnh (chỉ panel ẩn); trong lúc quay được thay bằng thanh "Đang quay … · Dừng quay".
5. `FeedbackButton` trả `null` khi không có `QueryClientContext` (các test AppShell cũ render không có provider) — tránh lỗi render + log thừa; trong app thật luôn có provider (`main.tsx`).
6. Hai lớp `overflow-*` mới mang `scrollbar-ui` (luật `scrollbarUtility.test.ts`).

## Chưa kiểm
- Chụp/quay thật (jsdom chỉ mock) — cần chạy tay Chrome desktop ở Final (headless = `unverified`).
- Gọi API thật qua BFF/ingress (tải tệp 302 → MinIO) — E2E của orchestrator.
- Không chụp ảnh UI (không có trình duyệt trong stage).
