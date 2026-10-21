# mcp-enablement — Execution Prompt
> Plan: docs/specs/mcp-enablement.html (B approved via chat 2026-10-21, "MCP OK") · ADR-0061 Accepted (agentgateway)

## WORKING DIR
- Worktree `/Users/koi/Documents/workspaces/agentos/tmp/wt-mcp`, branch `feat/v3-mcp-enablement` cut from `origin/ci` `e396bc6`.
- A separate tree from SSO, which lives in the main checkout on `feat/v3-sso-login`.
- `.venv` and `services/ui-v2/node_modules` are symlinks to the main checkout and are excluded from git.
- **Only edit inside tmp/wt-mcp.**

## B DECISIONS
- OQ-1: SSO first.
- OQ-2: agentgateway now, no thin hub.
- OQ-3: PPX goes through the extension.
- OQ-4: monorepo `agentos-mcps` (R-10).
- OQ-5: `action` gets op-kind `tool_call`, recorded in an ADR.
- OQ-6: read tools are L0.
- Admin UI for everything configurable (R-12).

## KNOWN OVERLAP WITH SSO (resolve at merge)
`contracts/openapi/agentos-core.yaml` + `contracts/generated/**`, `services/ui-v2/src/lib/api.ts`, `lib/nav.ts`.

## STAGES
- **S0** (read-only spike): agentgateway — version, OpenAPI→MCP depth, JWT validation + passthrough of the user's token to the upstream (BYOT), RBAC per tool, helm/k8s deploy, OTel. Python `mcp` SDK version + starlette conflict (TD-0042). Output: `mcp-enablement-s0-spike.md` + spec §Design technology verification.
- **S1** (in parallel):
  - A: R-1 op-family (`fetch` source `mcp`, `action` `tool_call` + ADR) + R-5 approval gate at activate.
  - B (after S0): R-2 single catalog + R-3 transport through the gateway + R-11 gateway chart on kind.
- **S2:** R-4 Teach proposes MCP steps · R-12 admin UI "Kết nối hệ thống" · R-9/R-10 contract doc + `agentos-mcps` skeleton · R-7 chat → tool.
- **S3:** R-8 recording for action steps · E2E `mcp_onboarding` on kind · review · scan · MR.

## RULES
- Postgres tests on 5434 only, `-n 0`. **5433 = live v2, FORBIDDEN.**
- Always `--context kind-agentos`.
- Never `git stash`.
- The orchestrator commits.
