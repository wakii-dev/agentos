# kb-chat-mobile-embed (iframe, #2849) — Execution Prompt
> Plan: docs/specs/kb-chat-mobile-embed.html (approved 2026-12-08, B: "approve spec kb-chat-mobile-embed") · Stages: 2 · Deliverables: T-9..T-14 · Issue #2849

## TASK            Cho /embed-kb-chat.html chạy trong iframe của web nội bộ (spec §3b, §3c, R-8..R-12).
## WORKING DIR     tmp/wt-2849, nhánh feat/2849-kb-chat-mobile-embed (từ origin/ci)
## CONTEXT         Trang nhúng chạy trong WebView (kênh KbChatHost, hostBridge.ts). Đo 2026-12-08 trên CI: nginx trả
                   CSP frame-ancestors 'none', Istio agentos-public-route trả X-Frame-Options SAMEORIGIN cho mọi route.
                   FE test: npx vitest run src/embed; pytest không cần PG: --noconftest -o addopts=''.
## OWNER DECISIONS OQ-8: mọi web host (https:), web host có FRT Identity, link → postMessage, G1. OQ-9 (prod) mở, không chặn.
## CONSTRAINTS     G4/G5 (budget .ts 500, .tsx 300, test 800), P4 (t(), không window.location), P7 (không host nội bộ mới
                   vào repo ngoài ci-agentos.frt.vn đã có). Không commit trong stage. Không pytest cần PG trên máy.

## STAGES (DAG)
### Stage 1 (song song, không trùng file)
| Agent | T | FILES TO WRITE |
| fe | T-9 | services/ui-v2/src/embed/{iframeHost.ts*,iframeHost.test.ts*,hostBridge.ts,hostBridge.test.ts,main.tsx} |
| infra | T-10, T-11 | infra/docker/{ui-entrypoint.sh,ui-v2-nginx.conf}, infra/helm/agentos-ui-v2/{templates/deployment.yaml,values.yaml,values-dev-eks.yaml}, services/tests/test_ui_entrypoint_embed_csp.py*, infra/helm/agentos-public-route/{templates/_helpers.tpl,templates/virtualservice.yaml,values.yaml}, services/tests/test_public_route_render.py |
| docs | T-12 | docs/guide/kb-chat-mobile-app-integration.md |
- Exit gate: fe `npm run check:fe && npx vitest run src/embed`; infra pytest 2 file trên xanh + `helm template` 2 chart;
  docs khớp §3b.
- Handoff: docs/_handoff/kb-chat-mobile-embed-iframe-stage-1-done.md

### Stage 2: deploy CI (T-13: deploy-fast.sh --helm ui-v2 + helm public-route) → curl header → E2E iframe (T-14)
→ senior review → scan → chờ user test rồi commit.

## ORCHESTRATOR    re-read spec mỗi stage · verify exit gate bằng lệnh · FAIL ⇒ G4.3 · cập nhật spec §Tasks + issue.
## FINAL EXIT      T-9..T-14 ✅ · E2E f–i qua · review 0 P0–P1 · scan CLEAN · commit sau khi user xác nhận.
