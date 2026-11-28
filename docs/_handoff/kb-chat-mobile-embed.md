# kb-chat-mobile-embed — Execution Prompt
> Plan: docs/specs/kb-chat-mobile-embed.html (approved 2026-11-28, B: "approve") · Stages: 2 · Deliverables: T-1..T-8 · Issue #2544

## TASK            Endpoint đổi token SSO (FRT Identity) → token Keycloak cho trang chat nhúng + FE dùng nó (spec §5).
## WORKING DIR     tmp/wt-kb-embed-sso, nhánh feat/2544-kb-chat-mobile-embed (từ origin/ci)
## CONTEXT         Trang /embed-kb-chat.html đã chạy với token Keycloak (2026-11-27). Keycloak CI 24.0.5 đang TẮT
                   TOKEN_EXCHANGE + ADMIN_FINE_GRAINED_AUTHZ (serverinfo 2026-11-28) — server do DevOps quản lý, ngoài EKS
                   ⇒ T-1 phần server là yêu cầu DevOps; E2E đổi token thật (T-7 a,b,d,e) chờ DevOps.
## OWNER DECISIONS OQ-1 client_id app 2 bổ sung sau · OQ-2 DevOps nhận preview · OQ-3 tự liên kết (§5.3a) · OQ-4 không kiểm aud ·
                   OQ-5 B chấp nhận lệch ADR-0052 · OQ-6 20/phút/người, 600/phút route · OQ-7 B chấp nhận ngoại lệ ADR-0068 ·
                   phạm vi: mọi app nội bộ qua WebView, allowlist client_id (R-8).
## CONSTRAINTS     G0/G4/G5 (size budget, env chỉ trong config_*.py, metric cho call ngoài), P3.3 (route không prefix /api),
                   P4 (t(), token, typed), P7 (không host nội bộ/secret vào repo). Không commit trong stage.

## STAGES (DAG)
### Stage 1 (song song, không trùng file)
| Agent | T | FILES TO WRITE |
| be | T-2,T-3,T-3a,T-4 | services/api/{config_integrations.py,embed_sso.py*,embed_sso_link.py*,routes_embed_session.py*,auth_keycloak.py,app.py}, services/runtime/keycloak_client.py, services/tests/test_embed_*.py*, contracts/ nếu gate đòi |
| fe | T-5 | services/ui-v2/src/embed/{embedSession.ts*,embedSession.test.ts*,main.tsx,EmbedApp.tsx}, src/i18n/en/embed.json, src/i18n/vi.json |
| infra | T-1 (IaC), T-6 | infra/keycloak/provision-embed-client.py*, infra/keycloak/README.md, infra/helm/agentos-api/** |
| docs | spec HTML (G1.2) | docs/specs/kb-chat-mobile-embed.html* (từ _template.html), xoá .md sau khi chuyển |
- Exit gate: be `scripts/test-eks.sh services/tests -k embed` + test auth/login cũ xanh, ruff, lint-guardrails --staged;
  fe `npm run check:fe && npm run test`; infra `helm template` render đúng env; docs file mở được, đủ section G1.2.
- Handoff: docs/_handoff/kb-chat-mobile-embed-stage-1-done.md

### Stage 2: deploy CI (api, ui-v2) → E2E phần làm được (c, 401/403/503) → senior review → scan → chờ user test rồi commit.
