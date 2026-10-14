# Handoff — Bọc endpoint BFF `/v2/*` (compose-only) · playbook cho agent sau

> **Mục đích:** agent tiếp theo cần **thêm endpoint `/v2`** đọc file này là làm được ngay,
> không phải điều tra lại. Đây là lớp **BFF compose-only** của Portal v2: UI-V2
> (`services/ui-v2`) CHỈ gọi `/v2/*` (spec R-2), `/v2` chỉ **bọc lại** handler engine đã có.
> Cập nhật: 2026-09-14 · Owner: D (tầng BFF).
>
> Đọc kèm: `portal-v2-bff-facade.html` (hợp đồng tầng D) · `HANDOFF-E-needs-D.md` (danh sách
> A/B/C) · `.kiro/steering/{harness-first,architecture-conformance,deploy,security-precommit,
> review-quality,techdebt}.md`.

---

## 1. Nguyên tắc bất biến (đọc trước khi viết 1 dòng)

1. **Compose-only.** Mỗi route `/v2` chỉ: (a) gọi lại **handler engine ĐÃ CÓ**, (b) reshape
   output. TUYỆT ĐỐI KHÔNG: sửa `services/runtime/*`, thêm logic nghiệp vụ, thêm dependency,
   parse artifact, tính toán số liệu, query DB trực tiếp.
2. **Auth mirror ĐÚNG engine.** `require_permission(...)` của route `/v2` phải khớp CHÍNH XÁC
   permission của handler engine nó gọi. ĐỪNG tin câu blanket trong ticket — **mở file engine
   đọc `Depends(require_permission("..."))` thật**. (Bài học: transfer-ownership = `sessions.admin`
   chứ KHÔNG phải `sessions.manage`.)
3. **Không lộ `/v1` ra client (spec R-4).** Mọi URL tự-tham-chiếu trong response
   (`ws_url`, `poll_url`, `download_url`, `browser_ws_url`) phải đổi prefix `/v1…`→`/v2…` bằng
   helper trong `_v2_shapes.py`. Verify: grep 0 `/v1/` trong response body E2E.
4. **Route đăng ký KHÔNG prefix `/api/`** (ingress strip `/api(/|$)` — `deploy.md §4`). FE gọi
   `/api/v2/...`.
5. **Mỗi file route < 400 LOC**, `app.py` < 500 LOC. Tách file mới nếu chạm trần; mount qua
   `_v2_bootstrap.include_tail_routers` (KHÔNG include thẳng trong `app.py`).
6. **Plan-first cho scope mới.** Nếu là mở rộng scope (không nằm trong handoff đã duyệt) → cập
   nhật spec + hỏi B (KhoiPD) trước khi code. Bọc thêm endpoint theo handoff đã duyệt thì cứ làm.

---

## 2. Bản đồ file (nơi mọi thứ sống)

| File | Vai trò |
|------|---------|
| `services/api/_v2_bootstrap.py` | Include TẤT CẢ router `/v2` vào app (giữ `app.py` gọn). **Thêm router mới ở đây.** |
| `services/api/_v2_shapes.py` | Helper reshape thuần (pure, unit-testable). `_to_v2_agents_path` (đổi `/v1/agents/`→`/v2/setup/agents/`), `run_brief`, `session_item`, `session_start`, `recording_*`. **Thêm reshape mới ở đây.** |
| `routes_v2_workflows.py` | workflows list/detail/run |
| `routes_v2_runs.py` | runs list (`run_brief`), run detail, **`/v2/runs/stream` (SSE)**, D-wrap trust (reconciliation/questions/answers) |
| `routes_v2_sessions.py` | sessions list/get/**start**/capture/revoke |
| `routes_v2_sessions_actions.py` | session actions: browser-ticket, **WS browser**, probe, bind-agent, inherit-from, transfer-ownership, PATCH rename, session-remediations, portal-catalog |
| `routes_v2_setup.py` | wizard: drafts, uploads, recording lifecycle (start/stop/discard), schedule |
| `routes_v2_setup_build.py` | wizard build: intake/propose/trial/validate/activate + **teams from-requirement/stream/refine (entry)** |
| `routes_v2_recording.py` | "Dạy Portal": stream-ticket, **WS stream**, recording detail, test-run/status/file |

**Test reshape:** `services/tests/test_v2_recording_shapes.py` (mẫu unit test pure cho helper `_v2_shapes`).

---

## 3. Công thức thêm 1 endpoint `/v2`

### 3.1 HTTP thường (GET/POST/PATCH…)
```python
@router.post("/sessions/{session_id}/probe")
async def v2_session_probe(
    session_id: str,
    p: Principal = Depends(require_permission("sessions.manage")),  # ← mirror ĐÚNG engine
) -> dict:
    from .routes_sessions_probe import probe_session   # lazy import (tránh cycle)
    return await probe_session(session_id, p)           # forward verbatim
```
- **Query/Form/Body param:** vì gọi handler engine TRỰC TIẾP, FastAPI **KHÔNG** resolve
  `Query(...)`/`Form(...)` default của handler engine → route `/v2` phải **khai lại đầy đủ**
  mọi param cần và truyền TƯỜNG MINH (bài học bug FieldInfo). Ưu tiên khai đúng kiểu (Literal/enum)
  giống engine để OpenAPI `/v2` khớp + validate ở biên (vd `status: QuestionStatus | None`).
- **Body model / request:** import model từ engine module; handler nào tự đọc `request.json()`
  (vd `apply_session_remediation`, `create_from_requirement`) thì khai `request: Request` và forward.
- **Response model:** nếu engine trả Pydantic model → dùng CHÍNH model đó làm `response_model` +
  return annotation (đừng khai `dict` → FastAPI response-validation 500). (Bài học D-wrap Pass 8.)

### 3.2 SSE (EventSourceResponse)
```python
@router.get("/runs/stream")
async def v2_runs_stream(request: Request, p: Principal = Depends(current_principal)):
    from .routes_streams import sse_runs_stream
    return await sse_runs_stream(request, p)   # trả EventSourceResponse nguyên trạng
```
- Cần `request: Request` (Last-Event-ID + disconnect). KHÔNG reshape từng event (event không mang URL).
- **Route tĩnh phải đăng ký TRƯỚC route param cùng cấp** (vd `/runs/stream` trước `/runs/{run_id}`).
  App có `_sort_routes_static_first` nên an toàn, nhưng vẫn nên đặt đúng thứ tự.

### 3.3 WebSocket (proxy — OQ-5 Option A "delegation")
```python
@router.websocket("/sessions/{session_id}/browser")
async def v2_session_browser_ws(ws: WebSocket, session_id: str,
                                token: str | None = Query(None),
                                ticket: str | None = Query(None)) -> None:
    from .routes_sessions_ws import browser_ws
    await browser_ws(session_id, ws, token, ticket)   # gọi lại coroutine engine y nguyên
```
- Thân hàm CHỈ `await` coroutine engine — tái dùng auth (ticket/token), owner-proxy, frame pump.
  KHÔNG tự viết pump 2 chiều (không phải compose-only). FE lấy `ws_url` = đường `/v2` từ response
  của endpoint mint (reshape trong `_v2_shapes`), nối kèm `?ticket=`.
- Mẫu chuẩn: `routes_v2_recording.py` (record WS) + `routes_v2_sessions_actions.py` (browser WS).

### 3.4 Reshape chống lộ `/v1` (thêm vào `_v2_shapes.py`)
- URL dạng `/v1/agents/...` → dùng sẵn `_to_v2_agents_path`.
- URL khác (vd `browser_ws_url = .../sessions/{id}/browser`) → viết helper riêng, chỉ đổi
  **path segment**, GIỮ query (`?token`/`?key`/`?invocation_id`) byte-for-byte. Mẫu:
  `_v2_shapes.session_start`, `recording_test_run_start`, `recording_test_run_status`,
  `recording_detail` (reshape cả URL nhúng trong field lồng như `test_result.downloads[]`).

### 3.5 Mount router mới
Trong `_v2_bootstrap.py`: thêm vào `from . import (...)` và thêm `app.include_router(<mod>.router)`.

---

## 4. Verify (BẮT BUỘC — deploy.md §11, E2E qua kind, KHÔNG uvicorn/pytest đơn lẻ)

1. `./scripts/deploy-fast.sh api` (agent KHÔNG build được — harbor 401; nhờ user rebuild).
2. Static (chạy được ở agent): `ruff check <files>`, `get_diagnostics`, import router in kiểm route
   đăng ký + LOC < 400.
3. E2E qua ingress (`https://agentops.test/api/...`, script Python + `ssl` no-verify — bash/WSL hỏng,
   dùng `.venv\Scripts\python.exe`):
   - Thiếu token → **401**; path bịa → **404**.
   - Authed (login `POST /api/auth/login`, user `finance.lead`/`demo`): route trả 200/đúng shape.
   - **Auth mirror:** thử user thiếu quyền cao → **403** đúng (vd `transfer-ownership` với `finance.lead`).
   - **0 `/v1/` leak:** `'/v1/' in json.dumps(body)` phải False.
   - SSE: mở được `200 text/event-stream`. WS: no-auth→close 4001, có ticket→OPEN + nhận frame.
4. **Senior review loop** (`review-quality.md §5`): sub-agent đọc 2 phía (v2 route ↔ engine handler),
   check auth-mirror + /v1-leak completeness + boundary-shape; patch tới sạch.
5. Nợ ngoài scope → ghi `docs/techdebt/TECHDEBT.md` (đừng fix lệch scope, trừ P0).

---

## 5. Tài khoản test local (realm `ho-agentops`, password `demo`) — xem `infra/keycloak/README.md §(a)`
- `finance.lead` (fptshop): operator/read — mặc định cho E2E.
- `finance.approver` (fptshop): `runs.resolve_unverified` — cho ER-3 answers 202.
- `admin.platform` (long_chau): `platform.admin` — admin / cross-tenant.
- Login ROPC qua `POST /api/auth/login` (DEV_AUTH=0). KHÔNG bật `AGENTOPS_DEV_AUTH=1` (P0 security).
- Nếu account 401 dù có trong `realm-export.json`: cluster drift (import bản cũ) — recreate user qua
  KC admin API (`admin`/`admin`) hoặc re-import realm. Chi tiết + gotcha (firstName/lastName bắt buộc,
  `chain` attribute) ở README §(a).

---

## 6. Gotchas đã gặp (đừng vấp lại)
- **FastAPI direct-call KHÔNG resolve default** của `Query/Form` → phải khai lại + truyền tường minh.
- **Response model:** engine trả Pydantic → dùng đúng model, đừng `dict` (500 response-validation).
- **Secret-scan false-positive:** timestamp image-tag `local-YYYYMMDDHHMMSS` khớp regex VN-phone
  (`0[35789]\d{8}`). Trong docs viết `local-YYYYMMDD-HHMMSS` (thêm `-`) để cắt chuỗi 10 số. Bash/WSL
  hỏng ở agent → chạy scanner bằng `"C:\Program Files\Git\bin\bash.exe" -lc "... bash scripts/secret-scan.sh <files>"`.
  Scanner đọc **staged diff** → sửa working tree xong phải `git add` lại mới thấy.
- **LLM backend local down** (`Connection refused`) → `from-requirement`/analyze trả `503 LLM_UNAVAILABLE`.
  Đây là lỗi môi trường, KHÔNG phải bug wrapper (log có route `/v2/...` = đã tới engine).
- **Git:** agent KHÔNG commit/push. Chỉ đề xuất `git add <file>` từng cái (đừng `git add .` — tránh
  gộp file tầng-E FE / values-local / script cá nhân).

---

## 7. Trạng thái hiện tại (2026-09-14)
- **Tầng D DONE:** compose slice (workflows/runs/sessions/setup) + D-wrap trust (ER-1/2/3
  reconciliation/questions/answers) + "Dạy Portal" record (`routes_v2_recording`).
- **A/B/C DONE** (E2E pass + senior review APPROVED): A runs history+stream · B session actions
  (9 route + WS) · C wizard entry (from-requirement/stream/refine). D-wrap status/kind filter đã siết Literal.
- **Chưa làm / để ý khi mở rộng:** `GET /v2/…/recordings` (list), record update/detect/versions/
  rollback/diff (parity đầy đủ nếu FE cần); verify full `from-requirement` cần LLM backend chạy.
- **Ledger mở:** `TD-0173` (P3, `test_rbac_matrix` thiếu `uploads.create` — pre-existing).
