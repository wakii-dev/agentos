# cowork-sheet-row-enrich O1c (chạy ngầm) — Execution Prompt
> Plan: `docs/specs/cowork-sheet-row-enrich.html` Rev 7 (B duyệt 2026-10-25) · Stages: 2 · Deliverables: R-17, R-18, R-19 (T-30…T-34)

## TASK
Job đọc trang (`navigate ${url}` + `capture_page`) chạy ngầm:
- cửa sổ job thu nhỏ (R-17);
- trang gửi cho app Cowork theo mảnh qua kênh native, không qua Chrome Downloads (R-18);
- an toàn khi lệch phiên bản app/extension (R-19).

## WORKING DIR
Worktree `../wt-bg`, nhánh `feat/datnm11/cowork-background-page-read` (tách từ `ci` 0871291c, đã có O1 + O1b).

## CONTEXT
- **Khảo sát (Reviewer Log "Discovery Rev 7"):** hiện `capture_page` dựng Blob, bấm `<a download>`, chờ Chrome Downloads, rồi gửi `replay.done.download{id,path,bytes}`.
- **Host đang làm:** `accept_downloaded`, rồi `resolve_write` (move vào `download_dir`), `read_granted`, `put_bytes`, `result_ref`.
- **Khung native:** tối đa 1 MiB cả hai chiều (`native.rs:58-61`). Khung quá lớn làm đứt kênh (`bridge.rs:446-467`).
- **Server không đổi.**
- **Test:**
  - Extension: `cd apps/cowork-extension && npx vitest run` (Node 20: `~/.nvm/versions/node/v20.20.2/bin`).
  - Host: `cd apps/cowork/src-tauri && cargo test` (`~/.cargo/bin`). Có thể dùng `CARGO_TARGET_DIR=../../../agentos/apps/cowork/src-tauri/target` để tái dùng cache, nhưng KHÔNG chạy song song 2 cargo cùng target.

## QUYẾT ĐỊNH B
- A + B2.
- OQ-21: giữ dải vàng, tức giữ `chrome.debugger` (ADR-0059 A7 không đổi).
- Bước `download` (tải file thật) giữ nguyên đường cũ.

## HỢP ĐỒNG CHUNG H12 (cả hai phía tuân theo; đổi gì phải báo orchestrator)
1. **Năng lực.** Host mới thêm `"capture": "native"` vào body `replay.start`; giá trị duy nhất hợp lệ là `"native"`.
   - Extension: thấy cờ thì gửi theo mảnh; không thấy thì dùng đường tải file cũ.
   - Giá trị khác ở `capture` ⇒ extension từ chối như mọi khoá lạ hiện nay.
2. **Loại tin nhắn mới (extension → host): `replay.chunk`.**
   - Thêm vào **cuối** `EXTENSION_MESSAGE_TYPES` ở CẢ `apps/cowork-extension/src/native.ts` VÀ `apps/cowork/src-tauri/src/native.rs`. Thứ tự hai bên phải giống nhau (`tests/native_bridge.rs::the_two_sides_agree_on_the_envelope`).
   - `id` của envelope = id của `replay.start` của job đó.
   - Body: `{"index": int ≥ 0, "total": int ≥ 1, "data": "<base64 chuẩn, có padding>"}`.
3. **Byte trang.** `bytes` = UTF-8 của (`<!--cowork:captured-url {href với "-" theo sau "-" viết %2D} -->\n` + `document.documentElement.outerHTML`), sau khi gọi `String.prototype.toWellFormed()`.
   - Dòng đầu giữ y hệt O1. Trang không phải http(s) thì không có dòng đầu.
   - Mảnh = các đoạn liên tiếp, mỗi đoạn ≤ **716 800 byte** (700 KiB) TRƯỚC base64, nên khung JSON < 1 MiB.
   - `total` = ceil(len / 716 800). Trang rỗng vẫn có 1 mảnh `data:""`.
   - Trần **12 MiB** (12 582 912 byte), như `MAX_CAPTURE_BYTES` hiện tại. Vượt trần ⇒ extension không gửi mảnh nào, báo lỗi bước `step_<seq>_capture_too_large` như cũ.
4. **Kết thúc.** `replay.done` thành công mang `"capture": {"filename": <step.filename hoặc mặc định cũ>, "bytes": int, "sha256": "<64 hex thường>", "chunks": int}` thay cho `download`.
   - Trong `replay.done` chỉ được có MỘT trong `download` | `capture` | `result`; có hai ⇒ lỗi.
   - Mọi mảnh được gửi TRƯỚC `replay.done`, đúng thứ tự `index` 0..total-1.
5. **Host ghép.** Bộ ghép theo request id đang chờ.
   - Mảnh phải đúng thứ tự (index = số đã nhận). Lỗi ⇒ job thất bại `capture_chunk_invalid` trong các trường hợp:
     - mảnh trùng / sai thứ tự / `total` đổi;
     - base64 hỏng;
     - cộng dồn > 12 MiB;
     - mảnh cho request không chờ (bỏ qua + log).
   - Khi có `replay.done.capture`: kiểm `chunks == total == số mảnh nhận`, `bytes == độ dài`, sha256 khớp. Lệch ⇒ `capture_mismatch`. `capture` mà không có mảnh nào ⇒ `capture_mismatch`.
   - **Không bao giờ để kênh đứt** vì mảnh lỗi: lỗi là của job, không phải của bridge.
   - Đạt ⇒ ghi `download_dir/<safe_file_name(filename)>` qua `resolve_write` (kiểm quyền ghi như cũ), rồi dùng lại đúng đuôi `read_granted → put_bytes → result_ref`.
   - URL ký sẵn vẫn không bao giờ vào extension.
6. **Tương thích.** Host mới vẫn nhận `replay.done.download` (extension cũ). Extension mới không thấy cờ thì đi đường tải file (host cũ).
7. **Cửa sổ (R-17).** `attachJobWindow` tạo cửa sổ `state: "minimized"`.
   - Bị từ chối ⇒ tạo `focused:false` rồi `windows.update(id, {state:"minimized"})`.
   - Đóng khi job kết thúc như cũ. Đường ghi (`openRecordingTab`) KHÔNG đổi.

## CONSTRAINTS
- rules §6: size budget `.ts` 500 / `.rs` theo `scripts/.code-health-size-baseline.tsv`; không `os.getenv`.
- rules §13: đọc module, nơi gọi và test cũ trước khi viết; không thêm gì ngoài H12.
- Mỗi luật mới có test đỏ khi gỡ bản sửa. Test cũ của đường tải file vẫn xanh, không sửa assertion trừ test khẳng định "cửa sổ không focus" (`replay-window.test.ts:76`), đổi thành "thu nhỏ".
- Không commit, không deploy, không chạy app thật.

## STAGES (DAG)
### Stage 1 (song song — file không trùng)
| Agent | Deliverables | FILES TO WRITE |
|---|---|---|
| EXT | H12 §1–4, §6–7 phía extension (T-31) | `apps/cowork-extension/src/**`, `apps/cowork-extension/tests/**` |
| HOST | H12 §1–2, §4–6 phía host (T-32) | `apps/cowork/src-tauri/src/**`, `apps/cowork/src-tauri/tests/**` |

- Exit gate: `npx vitest run` + `npx tsc --noEmit` (extension) xanh; `cargo test` + `cargo clippy -- -D warnings` (src-tauri) xanh; `tests/native_bridge.rs` xanh với `native.ts` của EXT.
- Handoff: `docs/_handoff/cowork-sheet-row-enrich-o1c-stage-1-{ext,host}.md`.

### Song song với Stage 1: T-30 (orchestrator) — đo cửa sổ thu nhỏ trên TikTok/FB (cần tắt VPN)
### Stage 2: T-33 E2E extension (`e2e/browser-e2e.mjs`) + lane `sheet_row_enrich` · T-34 B test app thật · senior review · version · tracker/user guide · commit sau khi B test
