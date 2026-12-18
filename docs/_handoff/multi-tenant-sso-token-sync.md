# multi-tenant-sso-token-sync — Execution Prompt
> Plan: docs/specs/multi-tenant-sso-token-sync.html (approved 2026-12-09) · Stages: 3 · Deliverables: K-1..K-3, X-1, X-2, A-1, P-1

## TASK
Lưu đồng thời token FRT Identity của chuỗi còn lại (LC ↔ FSH) trong Keycloak khi đăng nhập SSO, và cho Aegis
`token-exchange-svc` đọc token đó khi công cụ chỉ phục vụ chuỗi kia.

## WORKING DIR
- agentos: `tmp/wt-2933`, nhánh `feat/2933-multi-tenant-sso-token-sync` (từ `ci`) — chỉ spec, handoff, con trỏ submodule.
- frt-keycloak: `tmp/wt-kc-1`, nhánh `feat/1-multi-tenant-token-sync` (từ `main`), issue `frt-keycloak#1`.
- aegis: `tmp/wt-aegis-545`, nhánh `feat/545-cross-tenant-fallback` (từ `main`), issue `aegis#545`.

## CONTEXT
- Keycloak 24.0.5, realm `ain-dev`; hai IdP `frt-identity` / `frt-identity-lc` cùng client, `storeToken = true`, chưa có post-broker flow.
- Hợp đồng đã đo (spec §Open Questions "Kết quả đo thật"): `GET {issuer}/api/user-authen/switch-tenant/{tenantId}` trả
  `TokenDTO` ở gốc JSON, `refresh_token` null, hết hạn cùng token gốc, JWT mới `client_id = sso-authentication`.
- `GET {tenantListBaseUrl}/api/CurrentUser/Tenant` trả `{message, data:[{id,name,description,image}]}`, có bản ghi lặp.
- Máy dev không có JDK/Maven: build + test Java phải chạy qua đường build có sẵn của repo (Dockerfile / `it/`).

## OWNER DECISIONS
OQ-1 hai chiều · OQ-2 nối cả luồng Embed, có cờ · OQ-3 cờ `lcSso.crossTenantFallback` cấp môi trường, mặc định tắt ·
OQ-4 công cụ hai chuỗi giữ ưu tiên `loginIdp` · OQ-5 chỉ đồng bộ lúc đăng nhập, token hết hạn ⇒ từ chối mã riêng (R-9) ·
OQ-6 thêm `sso-authentication` vào `lcSso.clientId` (CI + PROD) · OQ-7 giữ `CurrentUser/Tenant` · OQ-8 CI trước, PROD = P-1.

## CONSTRAINTS
G0 (fail-open ở đăng nhập, fail-closed ở Aegis, không silent-wrong) · G4 (đọc module + caller + ví dụ trước khi viết, không thêm
ngoài spec) · G9/P7 (không token, PII, host nội bộ trong repo hay log). Không commit, không push trong stage.

## STAGES (DAG)
### Stage 1: code + unit test (song song, hai repo khác nhau)
| Agent | Deliverables | FILES TO WRITE | Template / canonical path |
|---|---|---|---|
| kc | K-1 | `tmp/wt-kc-1/keycloak/exchanged-token-store/**` | `StoreExchangedTokenProvider`, `ExchangedTokenStore` |
| aegis | X-1 | `tmp/wt-aegis-545/platform/runtime/token-exchange-svc/**`, `tmp/wt-aegis-545/kong-routes/platform/environments.yaml`, `kong-routes/scripts/build.py` + test của nó | `legacy.ts`, `legacy.test.ts` |
- Exit gate: kc — test Maven của module xanh; aegis — `npm test` + `npm run typecheck` của `token-exchange-svc` xanh, test `kong-routes` xanh.
- Handoff: `docs/_handoff/multi-tenant-sso-token-sync-stage-1-done.md`

### Stage 2: K-2 (đóng gói + integration test), K-3 (script post-broker flow trên `ain-dev`), X-2 (deliver Aegis CI) — Reads stage 1
- Exit gate: `it/` xanh; `/broker/<idp>/token` trả 200 cho cả hai IdP với user hai chuỗi trên `ain-dev`.
- Cần xác nhận của B trước khi đổi Keycloak CI và Aegis CI (môi trường dùng chung).

### Final stage: A-1 E2E qua ingress CI (4 ca ở §Verification) → senior review (G8) → security scan (G9) → commit sau khi B test

## ORCHESTRATOR
Đọc lại spec mỗi stage · chạy stage bằng sub-agent · kiểm exit gate bằng lệnh · ghi handoff · mở stage kế.
## ERROR RECOVERY
Agent trả thiếu ⇒ chạy lại đúng phần thiếu · hạ tầng lỗi ⇒ khởi động lại, không mock · việc dài ⇒ chạy nền.
## FINAL EXIT
R/T 100% ✅ · E2E đạt §Verification · review 0 P0–P1 · scan CLEAN · commit
