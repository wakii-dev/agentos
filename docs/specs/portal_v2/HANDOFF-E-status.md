# Handoff — Portal v2 UI-V2 (tầng E) — trạng thái + bàn giao fix/sửa

> Cho agent tiếp nhận: fix bug + sửa theo yêu cầu user trong lúc user test E2E.
> Spec gốc: `docs/specs/portal_v2/portal-v2-ui-app.html` (đọc trước — invariant + task).
> Ngày: 2026-09-14. App: `services/ui-v2` (độc lập, host `agentops-v2.test`).

> **🔒 Chốt kiến trúc UI — B (KhoiPD), 2026-09-15:** Portal UI v2 là một **app FE độc lập
> hoàn toàn**, **chạy song song** UI v1, và **gọi hoàn toàn qua BFF** (`/v2/*`). Không nhồi
> vào v1, không import code v1, không gọi engine trực tiếp — khớp §2 INVARIANT bên dưới.

## 1. Đã làm (DONE — build-verified local: eslint ✓ tsc ✓ vite build ✓)

**App độc lập** `services/ui-v2` (React 19 + Vite 7 + Tailwind v4 + TanStack Query v5), build/image/chart riêng, chạy song song v1. Chỉ gọi BFF `/v2/*` (+ `/auth/login`).

Tab & tính năng:
- **Chạy quy trình** (`/workflows`): danh sách · chi tiết + Chạy ngay · **Kết quả chạy + trust surface** (đối soát/provenance/"cần xác nhận"→answers, fail-loud).
- **Lịch sử** (`/runs`): port logic v1 — tab mine/team/pending/errors · lọc quy trình/thời gian/tìm kiếm · cột người-chạy/thời-lượng/người-tạo · CSV · phân trang · live-poll.
- **Phiên** (`/sessions`): list + đổi tên/chuyển chủ/thu hồi/probe/đăng-nhập-lại + tạo phiên mới + **chụp browser WS** + remediation.
- **Tạo quy trình** (`/teams`): entry tell-me-first → **tạo mới thật** (from-requirement) · resume draft · build-step runner (propose/trial/validate/activate) · **Dạy portal** (RecordingStudio WS + RecordingReview test-run).

**Tầng D (BFF) A/B/C** đã wrap (agent khác) + E2E PASS trên cluster: `/v2/runs`(+field)/stream · `routes_v2_sessions_actions` B1–B9 · `routes_v2_setup_build` from-requirement/stream/refine · `routes_v2_recording` (record).

## 2. INVARIANT phải giữ khi fix/sửa (đọc kỹ)
- **Chỉ gọi `/v2/*`** qua `@/lib/api`. Ngoại lệ DUY NHẤT: `POST /auth/login`. CẤM `/v1/*`, CẤM import từ `services/ui`.
- **Không đụng v1** (`services/ui`) và **không đụng engine** (`services/runtime/*`). Thiếu data/endpoint → bọc thêm ở BFF `/v2` (compose-only), KHÔNG sửa engine.
- **Style**: chỉ semantic token (frontend.md) — cấm raw Tailwind palette. Primitive ở `@/components/ui`.
- **Nav nội bộ**: `useNavigate` (router), không `window.location`.
- **Data**: typed `@/lib/api` + TanStack Query; cấm raw `fetch` trong component.
- Trước khi tuyên bố xong: `npm run check:fe` (lint+tsc) + `npm run build` trong `services/ui-v2` phải PASS.

## 3. Bản đồ file (nơi sửa)
```
services/ui-v2/src/
  lib/            api.ts (mọi call /v2) · types.ts (boundary shape) · http.ts ·
                  runtimeConfig.ts · authToken.ts · labels.ts · format.ts · useBrowserStream.ts
  components/     ui.tsx (primitive) · AppShell.tsx · ErrorBoundary.tsx
    trust/        TrustReconciliation.tsx · TrustQuestions.tsx
    sessions/     useSessionsPage.ts (adapter) · SessionCard · NewSessionPanel ·
                  LiveBrowserCapture · SessionDialogs · RemediationPanel · Modal · sessionsModel.ts
    wizard/       WizardEntry · WizardRunner · RecordingStudio · RecordingReview
  pages/          Login · Workflows · WorkflowDetail · RunResult · Runs · Sessions · TeamCreate
  App.tsx (router + RequireAuth) · main.tsx · styles.css (token + dark-mode)
infra/docker/ui-v2.Dockerfile · ui-v2-nginx.conf
infra/helm/agentops-ui-v2/
```

## 4. Điểm cần lưu ý / rủi ro khi E2E (nơi bug dễ xuất hiện)
- **Boundary shape**: một số method (`runWorkflow`, `getDraft`, wizard steps) forward raw engine → đọc phòng thủ. Nếu field khác kỳ vọng → sửa `types.ts` + chỗ đọc (KHÔNG sửa engine). Đã gặp: `list_drafts` trả `{ok,data}` ≠ `{items}` (đã fix normalize ở `api.listDrafts`) — nếu list khác cũng lệch shape, normalize tương tự.
- **Trust surface** (`TrustReconciliation`): render `summary_json`/`coverage_json` dạng generic (schema chưa cố định) — nếu shape thật khác, chỉnh cho khớp.
- **Live-update**: Runs dùng **polling** (refetchInterval), chưa dùng SSE `/v2/runs/stream`. Nếu cần realtime thật → nối SSE (cần thêm cơ chế bearer-qua-header cho EventSource).
- **WS** (chụp phiên `/v2/sessions/{id}/browser`, record `/v2/.../stream`): cần browser-worker chạy; URL qua `buildWsUrl`/`resolveBrowserWsUrl` — nếu BFF trả URL tuyệt đối `ws(s)://` thì đã có nhánh giữ nguyên.
- **from-requirement**: cần LLM backend local chạy (nếu 503 `LLM_UNAVAILABLE` là môi trường, không phải bug FE).
- **Auth**: `sessions.admin` mới transfer-ownership được (finance.lead sẽ 403 — đúng RBAC).

## 5. User đang làm (song song)
- Test E2E trên `agentops-v2.test` (đã rebuild api + ui-v2).
- Ghi bug/yêu cầu sửa → agent tiếp nhận fix theo §2 invariant, verify §2, rồi báo user rebuild `ui-v2` (hoặc `api` nếu chạm BFF).

## 6. Redeploy sau khi fix
- FE đổi: `docker build -t agentops-ui-v2:dev -f infra/docker/ui-v2.Dockerfile . ; kind load docker-image agentops-ui-v2:dev --name ho-agentops ; kubectl rollout restart deployment/agentops-ui-v2 -n ho-agentops`
- BFF đổi (nếu bọc thêm `/v2`): rebuild `api` tương tự.

## 7. Còn treo
- **T-10**: E2E qua kind (user đang chạy).
- Phiên start/capture + record live-view: verify trọn cần browser-worker + LLM.
- Senior review boundary-trace E2E: sau khi có luồng chạy thật.
