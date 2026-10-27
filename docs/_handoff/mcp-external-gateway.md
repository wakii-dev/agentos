# mcp-external-gateway — Execution Prompt
> Plan: docs/specs/mcp-external-gateway.html (B approved 2026-10-25) · Stages: 4 · Deliverables: T-1..T-14

## TASK
Build the external MCP gateway zone. Vendor SaaS (Meta, TikTok, Zalo, …) is reached only through `agentos-mcp-external-gateway` (ns `agentos-external`). It is data-driven: vendors, pages and OAs are plugged in by config + credentials.

## WORKING DIR
`/Users/koi/Documents/workspaces/agentos/tmp/wt-ext-gw`, branch `feat/mcp-external-gateway`, cut from `feat/digital-worker-factory-lib` @ 66fd8b11. It merges back into the factory integration branch at the end.

## CONTEXT
- The internal gateway is agentgateway 1.6.0 (`infra/helm/agentos-mcp-gateway`).
- Credentials go through `skill_owner_secret` / `mcp_credentials`; the hub is `services/runtime/tools/mcp_client_hub.py`.
- Tests: PG :5434 with `-n 0` under the mutex `/private/tmp/claude-501/pg5434-lock`. Never use :5433.
- Kind: context `kind-agentos` only, lock `/private/tmp/claude-501/kind-agentos-lock` (mkdir).

## OWNER DECISIONS
- Enablement is mass and data-driven. There are no scope questions: the "Yêu cầu chuẩn bị cho Ban công nghệ" checklist is the only input list.
- The legal basis for customer messaging is enforced as a harness control (L3 approval + data-class guard + audit), not as a blocker.
- Ban công nghệ holds every vendor account and app.

## CONSTRAINTS
- Rules §0, §3, §4, §5, §6, §9 and §13 apply.
- Never call a real vendor endpoint with real credentials; use vendor sandboxes or mocks only.
- Never open `.env*` or any credential file.
- Do not commit inside a stage.
- A parallel factory agent works in `tmp/wt-factory-lib`. Never edit files there.

## STAGES (DAG)

### Stage A (parallel)
| Agent | T-x | Files |
|---|---|---|
| EA-facts | T-1 vendor fact check (docs only, official vendor docs via web) | `docs/integrations/external-vendors/*.md`, spec §Design vendor table rows |
| EA-spike | T-2 egress proxy + NetworkPolicy spike on kind | `infra/kind/*` spike files, `docs/_handoff/mcp-external-gateway-spike.md` |
| EA-data | T-4 migrations + `vendor_profiles` (+ admin API/UI if in T-4) | migrations, `services/runtime/external/*` (data layer), tests `test_ext_t4_*` |
| EA-adapter | T-5 generic `vendor-rest` adapter + 6 profiles + 7 mocks | adapter service dir (per spec), `tools/mcp_mock/fixtures/<vendor>.json` (new files only), tests `test_ext_t5_*` |

- **Spec edits:** only the agent named for a section edits it; everyone else writes into their handoff.
- **Exit gate:** each agent's tests are green, ruff clean, secret-scan clean.

### Stage B
T-3 chart (uses the T-2 result) · T-6 egress guard · T-7 provenance · T-8 vendor OAuth + Portal · T-9 zone in catalog/lint/generator + the `http_gateway` refusal.

### Stage C
T-10 hub wiring · T-11 rate limit + alerts.

### Stage D
T-12 E2E on kind + security tests → T-13 senior review + scan → T-14 docs sync → commit.

## ORCHESTRATOR
- Re-read the spec before each stage.
- Verify every exit gate by running the command.
- On a FAIL, follow §13.3.
- Write the stage handoff `docs/_handoff/mcp-external-gateway-stage-<X>-done.md`.

## FINAL EXIT
T-1..T-14 all ✅ · E2E + security tests green on kind · review 0 P0–P1 · scan CLEAN · commit.
