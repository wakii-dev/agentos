# Handoff — Tầng E (UI-V2) cần tầng D (BFF `/v2`) mở rộng

> **Bối cảnh:** UI-V2 (`services/ui-v2`) CHỈ gọi `/v2/*` (spec R-2). Để 2 tab
> **Lịch sử** + **Phiên** giống hệt v1, và để mở khóa **Tạo mới** (OQ-7) +
> **Record đầy đủ** (T-11), cần bọc thêm các endpoint `/v2` dưới đây.
> **Tất cả compose-only**: gọi handler engine ĐÃ CÓ + reshape/rewrite URL `/v1→/v2`,
> KHÔNG sửa `services/runtime/*`, đăng ký KHÔNG prefix `/api/`, auth mirror engine.
>
> Owner: D (tầng BFF) làm; báo lại M để port FE. Ngày: 2026-09-14.

> **🔒 Chốt kiến trúc UI — B (KhoiPD), 2026-09-15:** Portal UI v2 là một **app FE độc lập
> hoàn toàn**, **chạy song song** UI v1, và **gọi hoàn toàn qua BFF** (`/v2/*`). Đây là lý do
> mọi thiếu hụt data của UI-V2 phải bọc thêm ở BFF `/v2` (như bảng dưới), tuyệt đối không gọi
> `/v1`/engine trực tiếp và không import code v1.

---

## A. Lịch sử thao tác (Runs) — để giống v1

| # | Endpoint `/v2` cần thêm | Bọc engine (đã có) | Ghi chú reshape |
|---|-------------------------|--------------------|-----------------|
| A1 | **Mở rộng `GET /v2/runs`** (đang có) | `routes_runs.list_runs` (KHÔNG đổi) | Thêm field vào `_v2_shapes.run_brief`: `initiator` (người chạy), `duration_ms` (thời lượng), `workflow_created_by` (người tạo), `created_at`. Các field này ĐÃ có trong row `list_runs` (v1 Run dùng) — chỉ cần đưa vào projection. |
| A2 | **`GET /v2/runs/stream`** (SSE) | `routes_runs` stream handler (`/runs/stream`) | Cập nhật real-time (LiveDot v1). Đây là **SSE đầu tiên trong `/v2`** — proxy nguyên event stream (không reshape từng event, hoặc reshape tối thiểu). |

> Export CSV: KHÔNG cần endpoint — v1 tự build CSV client-side từ rows đã tải.
> Filter tab/workflow/range/search: v1 làm **client-side** trên trang hiện tại → không cần endpoint.

---

## B. Phiên đăng nhập portal (Sessions) — để giống v1

Đang có `/v2/sessions`: list · get · start · capture · revoke. Cần thêm:

| # | Endpoint `/v2` cần thêm | Bọc engine (đã có) | Ghi chú |
|---|-------------------------|--------------------|---------|
| B1 | **`POST /v2/sessions/{id}/browser-ticket`** | `/sessions/{id}/browser-ticket` | Mint vé ngắn hạn cho WS chụp browser (bearer ở header, FE gắn `?ticket=`). |
| B2 | **WS `/v2/sessions/{id}/browser`** | WS `/sessions/{id}/browser` | Live-capture browser (phần **nặng** — proxy WebSocket). `start` trả `browser_ws_url` → reshape sang path `/v2` (giống `_v2_shapes.recording_start`). |
| B3 | **`POST /v2/sessions/{id}/probe`** | `/sessions/{id}/probe` | Kiểm tra liveness. Giữ envelope `{ok,data}` (ProbeOutcome typed). |
| B4 | **`POST /v2/sessions/{id}/bind-agent`** | `/sessions/{id}/bind-agent` | Gán phiên cho agent fetch. |
| B5 | **`POST /v2/sessions/{id}/inherit-from`** | `/sessions/{id}/inherit-from` | Đăng nhập lại (kế thừa binding phiên cũ). |
| B6 | **`POST /v2/sessions/{id}/transfer-ownership`** | `/sessions/{id}/transfer-ownership` | Chuyển chủ sở hữu. |
| B7 | **`PATCH /v2/sessions/{id}`** | `PATCH /sessions/{id}` (rename) | Đổi tên phiên. |
| B8 | **`GET /v2/session-remediations/{id}`** + **`POST /v2/session-remediations/{id}/apply`** | `/session-remediations/{id}` + `.../apply` | Vòng sửa lỗi phiên (RemediationPanel). |
| B9 | **`GET /v2/portal-catalog`** | `/portal-catalog` | Danh sách "systems" cho NewSessionSheet (chọn cổng). |

> Auth mọi route B: `require_permission("sessions.manage")` (mirror engine).
> `_v2_shapes.session_item` đã ẩn internal — dùng lại cho các read trả session.

---

## C. Tạo quy trình — tạo MỚI (OQ-7 / TD-0176)

Đang có `/v2/setup/*`: drafts list/get/patch/delete · uploads · intake · propose ·
trial · validate · activate · schedule. Thiếu **entry tạo mới**:

| # | Endpoint `/v2` cần thêm | Bọc engine (đã có) | Ghi chú |
|---|-------------------------|--------------------|---------|
| C1 | **`POST /v2/setup/teams/from-requirement`** | `routes_teams.from_requirement` | Multipart (`file`?/`description`?/`name`). Mint session + analyze. Trả `session_id` + analysis (hoặc `status:"analyzing"`). |
| C2 | **`GET /v2/setup/teams/{id}/stream`** (SSE) | `routes_teams` `/{id}/stream` | Tiến độ analyze (SSE). |
| C3 | **`POST /v2/setup/teams/{id}/refine`** | `routes_teams` `/{id}/refine` | Chat tinh chỉnh phân tích. |

---

## D. Record đầy đủ — "dạy portal" (T-11 / OQ-1) — ✅ ĐÃ DONE

**Verified 2026-09-14:** đã có `services/api/routes_v2_recording.py` với: stream-ticket ·
**WS stream** · GET recording detail · test-run · test-run/status · test-run/file.
→ Phần này KHÔNG cần làm thêm. (Optional còn thiếu: `GET .../recordings` list — review
flow thường không cần; các thao tác update/detect/versions/rollback/diff nếu muốn parity đầy đủ.)

---

## Ghi chú kỹ thuật chung

1. **Rewrite `/v1→/v2`**: mọi URL tự-tham-chiếu trong response (ws_url, poll_url,
   download_url, browser_ws_url) PHẢI đổi prefix sang `/v2` để UI không thấy `/v1`
   (spec R-4). Pattern đã có trong `_v2_shapes.py` (`_to_v2_agents_path`).
2. **SSE (A2, C2)** + **WS (B2, D2)**: đây là stream đầu tiên trong `/v2` — chọn cách
   proxy nhất quán (pass-through). Cân nhắc `proxy_read_timeout` (nginx v2 đang 300s;
   record/replay có thể cần 600s như ingress v1).
3. **Auth**: mỗi route mirror đúng permission của engine endpoint (default-DENY).
4. **File LOC < 400**: gom vào `routes_v2_runs.py` / `routes_v2_sessions.py` /
   `routes_v2_setup*.py`, tách file mới (vd `routes_v2_recording.py`) nếu vượt trần.

## Trạng thái D (A+B+C) — code DONE 2026-09-14, E2E chờ rebuild

**Implement (compose-only, 0 sửa `services/runtime/*`, ruff/diagnostics sạch):**
- **A1** `_v2_shapes.run_brief` +`initiator`/`duration_ms`/`workflow_created_by`/`created_at`. **A2** `GET /v2/runs/stream` (SSE delegate → `routes_streams.sse_runs_stream`) trong `routes_v2_runs.py` (đăng ký trước `/runs/{run_id}` + app static-first sort).
- **B1–B9** file mới `routes_v2_sessions_actions.py` (167 LOC): browser-ticket · **WS browser** (delegate `routes_sessions_ws.browser_ws`) · probe · bind-agent · inherit-from · transfer-ownership · PATCH rename · session-remediations get+apply · portal-catalog. `browser_ws_url` reshape `/sessions/{id}/browser`→`/v2/sessions/{id}/browser` trong `v2_session_start` (`_v2_shapes.session_start`).
- **C1–C3** trong `routes_v2_setup_build.py`: `POST /v2/setup/teams/from-requirement` (multipart) · `GET .../stream` (SSE) · `POST .../refine`.
- Mount qua `_v2_bootstrap`. Tất cả route đăng ký KHÔNG prefix `/api/`.

**Auth mirror (verify từng route với engine):** `sessions.manage` (browser-ticket/probe/bind-agent/inherit-from/rename/remediations); **`sessions.admin`** cho transfer-ownership (engine gate cao hơn — KHÔNG phải `sessions.manage` như câu blanket §B); `current_principal` cho portal-catalog + runs/stream + teams entry.

**E2E qua kind PASS (2026-09-14, image `local-20260914-165844`, principal `finance.lead`):** 13/13 route mới trong OpenAPI; thiếu token→401, path bịa→404; `/v2/runs` có đủ 4 field mới; `/v2/portal-catalog`→200 (n=8); `probe(nonexistent)`→404 (chạm engine, KHÔNG 401/403 → auth mirror đúng); `transfer-ownership` as finance.lead→**403** (thiếu `sessions.admin` → mirror `sessions.admin` đúng); `/v2/runs/stream`→200 `text/event-stream` (SSE delegation OK); **0 `/v1` leak** trong body. `POST /v2/setup/teams/from-requirement`→503 `LLM_UNAVAILABLE` (LLM backend local down — **lỗi môi trường, KHÔNG phải bug wrapper**; log cho thấy request tới đúng engine qua route `/v2/...`, auth pass + multipart parse OK tới bước analyze). WS `/v2/sessions/{id}/browser` = cùng pattern delegation đã proven ở record WS.

**Senior review (review-quality §5): APPROVED**, 0 finding [P0]–[P3]. 1 quan sát ngoài-scope (D-wrap cũ) đã ghi ledger **TD-0175** (P3, benign): status filter khai `list[str]` thay vì Literal.

**Tồn tại (môi trường, không chặn code):** verify full session-create + analyze cần LLM backend local chạy; smoke WS browser đầy đủ + SSE heartbeat cần cửa sổ dài hơn — cấu trúc giống record WS đã proven.

## (Tham chiếu) Còn lại cần D: A + B + C (D-record đã done)
Khi D xong A/B/C → báo M. M sẽ: (Lịch sử+Phiên) port UI v1 sang `services/ui-v2`
trỏ `/v2` (A+B); (Tạo mới) nối `WizardEntry` → C1/C2/C3.
**Record (D) đã xong** — M có thể nối T-11 (FE record) ngay, độc lập A/B/C.
