# cowork-recording-reliability — Execution Prompt
> Plan: docs/specs/cowork-recording-reliability.html (B duyệt 2026-10-20) · Stages: 3 · Deliverables: T-1…T-6

## TASK            "Bắt đầu ghi" luôn ghi trên TAB MỚI (điền địa chỉ ⇒ mở thẳng; trống ⇒ tab trống, tự gõ); Chrome chưa chạy ⇒ app mở; cầu nối tự lành; phiên bị cắt nói lý do; lane E2E ghi tự động.
## WORKING DIR     /Users/koi/Documents/workspaces/agentos, nhánh feat/v3-device-real-machine-2 (cắt từ origin/ci sau MR !4)
## CONTEXT         Gốc lỗi G-1…G-4 ở spec §Context. Vá 5 lần cùng vùng ⇒ đổi cách tiếp cận (rules §13.3.6). Cowork 0.1.16 đang cài.
## QUYẾT ĐỊNH B    OQ-1 giữ ô Trang bắt đầu (tab mới cả hai trường hợp). OQ-2/3 theo đề nghị.
## CONSTRAINTS     rules §0, §6, §13; không commit trong stage; không build release trong stage (orchestrator build 1 lần); tests đỏ-khi-gỡ.

## HỢP ĐỒNG (host ⇄ extension ⇄ UI) — mọi lát theo đúng
| Thông điệp | Chiều | Body |
|---|---|---|
| `record.start` | host → ext | `{"new_tab": true, "start_url"?: "https://…"}` (start_url chỉ http/https, đã validate ở host) |
| `record.done` (ack bắt đầu) | ext → host | thành công `{"status":"started","tab_id":<int>,"url":"<url hoặc about:blank>"}` · thất bại `{"status":"failed","reason":"<code>"}` |
| `record.event` | ext → host | `{"seq":<int>,"action":"<navigate|click|fill|…>"}` (đã có) |
| `record.done` (kết quả stop) | ext → host | như hiện tại; thất bại `reason` ∈ `canceled_by_user` · `tab_closed` · `attach_failed:<msg>` · `busy` · `no_steps` · `not_recording` |
| Tauri event `record_progress` | host → UI | `{"steps":<int>,"last_action":"<action>"}` mỗi `record.event` |
| `record_start` IPC lỗi | host → UI | `invalid_request:record_failed:<reason>`; cầu chưa nối sau 15 s ⇒ `invalid_request:record_failed:extension_not_connected` |

## STAGES (DAG)
### Stage 1 (song song, không trùng file)
| Agent | Task | FILES TO WRITE |
|---|---|---|
| S1-EXT | T-1 | apps/cowork-extension/src/** + apps/cowork-extension/tests/*.test.ts (KHÔNG tests/e2e) |
| S1-RS | T-2 | apps/cowork/src-tauri/** |
| S1-UI | T-3 | apps/cowork/src/** |
- Exit gate: `cd apps/cowork-extension && npx vitest run && npm run typecheck && npm run build` · `cd apps/cowork/src-tauri && cargo fmt --check && cargo clippy --all-targets -- -D warnings && cargo test` · `cd apps/cowork && npm run typecheck && npx vitest run`
- Handoff: docs/_handoff/cowork-recording-reliability-stage-1-done.md
### Stage 2: T-4 lane E2E ghi (apps/cowork-extension/tests/e2e/**, scripts/e2e/device_browser_e2e.sh) — Reads stage-1
### Stage 3: T-5 build Cowork 1 lần + lane xanh → thử nhanh Chrome thật → T-6 KB-2/KB-3 với B → review → scan → commit (B duyệt)
