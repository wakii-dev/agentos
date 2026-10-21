# mcp-enablement — S3 done (kind, on top of SSO, H100, transport `gateway`)

> Spec `docs/specs/mcp-enablement.html` · reads `-s3-code.md` · Owner KhoiPD@fpt.com · 2026-10-21
> Worktree `tmp/wt-mcp`, branch `feat/v3-mcp-enablement`. **Not pushed, no MR.** Kind context `kind-agentos` only.

## 1. Pre-commit hygiene

- MCP ADR renumbered **0072 → 0073** (`0073-action-owns-tool-call-op-kind.md`; 0072 is B's CASANOS ADR). Every reference was updated: code comments, schema, pack, tests, handoffs and the contract doc.
- MCP ledger rows **TD-0628/0629 → TD-0639/0640** (SSO keeps TD-0628…0638). New rows **TD-0641…0658** come from the S2-A/B/C, S2-integration and S3-code handoffs. TD-0650 covers the case where a user with only `mcp.admin` sees no admin entry in the sidebar.
- Spec OQ-R8-2 is fixed: HR-lead approval (step 2) now comes before the PPX submit (step 3) and before every write (R-5). The change is logged in the Changelog. **OQ-R8-1 stays open for B.**

## 2. Commits (first-parent, oldest → newest)

| SHA | What |
|---|---|
| 37e4362 | feat(runtime): tool_call op, one gate, gateway wire (+ tracker, TECHDEBT) |
| 9f72e21 | feat(api): MCP admin routes, chat MCP dispatch, contracts regenerated |
| 1274fc0 | feat(ui-v2): MCP admin page, MCP and recorded-submit steps + guides |
| 9248271 | feat(cowork): recorded `read_text` read-back (extension + host) |
| 6c6bff8 | feat(connectors): agentos-mcps template, SDK, conformance checker |
| 9b3eadf | feat(infra): gateway chart (vendored tgz), lanes mcp_onboarding / mcp_admin, CI runbook |
| 920aa37 | docs(mcp): spec, ADR-0073, contract, S0–S3 handoffs |
| 797c3b6 | **merge feat/v3-sso-login** |
| 3e84507 | feat(infra): kind `AGENTOS_MCP_TRANSPORT=gateway` (api + worker values-local) |
| 345d5a5 · 4732803 · 6f8cea5 · b9981a2 · f3e196c · 1a6bc49 · 0d8ea21 · 5c16d28 | S3 fixes (§5) |
| fbca3a7 | docs: spec changelog root causes, ledger TD-0659…0663 |
| d18f59b | **merge fix/v3-local-llm-h100** (tip `e0e055e`, incl. 604a43e heavy tier) |
| (this commit) | docs: spec §Tasks, tracker S3 line, this handoff |

Note: `origin/ci` now contains SSO (`aa9f6bb`, the same `7aee403`), so the SSO merge brings in nothing new relative to ci.

## 3. Conflict resolutions

- **SSO merge.**
  - `agentos-core.yaml`: SSO's base→tip patch was applied onto the MCP version. The two rejected end-of-section hunks (the `auth`/`admin-sso` tags and the SSO schemas) were inserted by hand. A flattened YAML check confirms the result is the union of both sides. `make contracts-gen` was re-run and `contracts-check` passes.
  - `Makefile`, `e2e-local.sh` (lanes, `need_playwright`), both guides (VN: SSO subsection, then the MCP section): union.
  - `TECHDEBT.md`: SSO rows 0628–0638, then MCP rows 0639+.
  - `tracker.md`: union, then `tracker.html` regenerated. `playwright.config.ts`, `api.ts` and `nav.ts` merged automatically.
- **H100 merge.** Only `tracker.md` conflicted (union). The values-local files merged cleanly: the gateway transport is kept, all tiers point at H100, and both egress rules (gateway :4000 and 10.206.137.95/32:8090) render.

## 4. Gates

- contracts-check OK; ruff clean apart from the pre-existing F401 (TD-0656); guardrails exit 0.
- ui-v2: `check:fe` OK; vitest 73 files, 667 passed.
- bff: check 203 passed; build OK.
- PG regression batch (5434, `-n 0`, 214 modules): **3035 passed, 10 failed, all pre-existing**:
  - TD-0639 ×2, TD-0640 ×1, TD-0655 ×6;
  - rc6 trial, red on clean `origin/ci` `aa9f6bb` → TD-0659.
- After the fixes, these were re-run green: 76 modules (1206 passed; only TD-0639 red), the mcp/wire/mock/checker tests (83 passed), and the template tests (14 passed, scratch venv).

## 5. S3 fixes (§13.3: root cause, generic fix, test red when reverted)

| # | Symptom on kind | Root cause → fix |
|---|---|---|
| 1 | PPX step published `rec_pending_*` | `_provisional_recording_binding._recording_op` only matched fetch ops → it now uses `device_step.is_device_recording_op` |
| 2 | Portal-started run: MCP read `reason=auth` | `POST /runs` never vaulted the requester token (only chat did) → `_run_dispatch_service.vault_requester_token`, bound to the owning worker |
| 3 | **"HR lead duyệt" auto-approved by `system`; write ran un-approved** | The engine auto-skips a guardless approval → the build gives an approval that gates a write the always-true guard (`mcp_gate.govern_mcp_writes`), and the gate refuses a guardless one |
| 4 | Removing a step wiped MCP labels and kept the removed approval card | `reconcile_membership_projection` replaced `config_draft` → merge card config under node config, and filter `remove_skill` targets |
| 5 | Admin refresh 503 | api NetworkPolicy had no egress to the gateway → template rule (release label, :4000) + helm render test |
| 6 | Checker through the gateway: prefixed names failed, other targets were judged too | `_gateway_scope` |
| 7 | Golden 2 b14 red on the gateway transport | Idempotency key dropped → carried in `params._meta["io.agentos/idempotency-key"]` (contract 7a); the mock honours it |
| 8 | UI spec locator never matched | Panel is an `<article>`, cards are titled by persona → match on the `full_name` param; also asserts the form-submit guide |

## 6. Lanes on kind (`--context kind-agentos`)

All lanes ran on the gateway transport. Before H100 is the second full `make e2e-local` run (FPT Cloud). After H100 is a re-run of the model lanes plus the clean re-runs.

| Lane | Result | Time |
|---|---|---|
| golden2 (gateway) | PASS 49/49 (H100: 49/49) | 40s / 52s |
| teach_byot | PASS 25/25 | 6s |
| device1 | PASS 48/48 when run alone. FAIL 29/35 inside the full run: a stale job from an infra-stalled attempt (TD-0575) is leased first → TD-0663 | 138s |
| device2 | PASS 60/60 | 13s |
| device_recon | PASS 25/25 | 24s |
| parity | PASS 20/20 | 16s |
| sso / `make e2e-sso` | PASS 10/10 | 31s |
| teach (real model) | H100: FAIL 13/14 (activation disabled, TD-0623 flake), then PASS 19/19 on re-run | 88s / 31s |
| kb | PASS 15/15 (both models) | 31s / 27s |
| intent_chat | GATE PASS, false_run 0: strict 0.986 → **0.971** on H100 | 386s / 382s |
| mcp_admin / `make e2e-mcp-admin` | PASS 6/6 | 19s |
| mcp_onboarding / `make e2e-mcp-onboarding` | **28/29**: G-1 `notify_0` missing (pre-existing noop, TD-0662). Playwright 5/5. In the full run, a 429 from intent_chat's quota in the lane before | 34–59s |

## 7. Model switch (FPT Cloud → H100), reported separately

- **intent:** strict 0.986 → 0.971.
  - New miss on H100: `cr-002` (kb → clarify).
  - `cr-059` (status → `ssc.ticket_create` plan) misses on both models. It is MCP-related noise from offering every tool (TD-0641), and it was not run.
- **KB golden** (same 20 conversations, seed 7, 30 turns; `kb_golden_report --compare run2-s3 → H100`):

  | Metric | Before | H100 |
  |---|---|---|
  | strict (overall) | 0.767 | 0.767 (unchanged) |
  | strict (excl QA sheet) | 0.65 | 0.65 (unchanged) |
  | leaks | 0 | 0 |
  | **citation on answered (overall)** | 1.0 | **0.933** |
  | **citation on answered (excl QA sheet)** | 1.0 | **0.80** |
  | tone | 0.935 | 0.95 |
  | p95 latency | 5.9s | 4.3s |

  The citation drop breaks the 100% citation rule (§7.5) and comes from the model switch.
- Run dir: `/private/tmp/claude-501/-Users-koi-Documents-workspaces-agentos/3b61444f-5af8-41ce-8387-4e0daf39a31a/scratchpad/kb-golden-h100/compare.html`.
- Host resolution: a process-local shim redirects `agentos.test` to 127.0.0.1, with the Host header kept. `/etc/hosts` was not edited.

## 8. Conformance (R-10 acceptance)

- The `example-hr` server was built and run in `--mock` mode on kind (temporary Deployment). It was registered with the gateway through a temporary overlay that merged the full rules and targets lists.
- Checker at the gateway URL with `--no-auth-check` (a peer behind a proxy): **example-hr 19 PASS · 1 WARN · 0 FAIL**, exit 0.
- `--call example-hr_get_employee` with a passthrough token: PASS (20 pass).
- `inside` (mock) through the gateway: 31 PASS · 5 WARN · 0 FAIL.
- `--strict` fails only on WARNs that are expected through a proxy, or on mock debt (TD-0645).
- The gateway was restored to the committed values and the fixture was deleted.

## 9. Kind state left behind

- api/worker run this branch (helm values-local: gateway transport, H100); ui-v2/bff run the branch images; gateway is on the committed values; mocks are rebuilt.
- The leave pack is re-seeded (1.1.0).
- Gitignored `secret.yaml` symlinks were added in this worktree. Without them, `deploy-fast --helm` rendered placeholder secrets and the worker crash-looped (TD-0661).
- Two leftover device1 runs were cancelled through the API.

## 10. Debt added this stage

- TD-0659: rc6 trial red, pre-existing.
- TD-0660: gateway chart has no config checksum.
- TD-0661: `deploy-fast --helm` writes placeholder secrets in a worktree.
- TD-0662 (**P1**): a taught notify step compiles to a noop.
- TD-0663: the device1 lane does not sweep its own runs.
- Open for B: **OQ-R8-1**.
