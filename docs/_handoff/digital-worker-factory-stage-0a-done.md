# digital-worker-factory — Stage 0A done (2026-10-24)

Branch `feat/digital-worker-factory` (worktree `tmp/wt-factory`). Slices: lib · schema · mock · port · cred — detail in `digital-worker-factory-stage-0a-<slice>.md`.

## Scope
| T | Status | Evidence |
|---|---|---|
| factory T-0a, T-0b | ✅ | `skill_id@version` refs, `skill_refs` on publish, library review 409, deprecate → upgrade proposals (`test_dwf_lib_*`) |
| factory T-1 | ✅ | pack v2 loader (multi-workflow, intent, library packs, HO-shared install into every tenant `<id>.<tenant>`) + `worker-pack.schema.json` (+ `ticket` trigger) |
| registry T-1, T-2 | ✅ | `set_published` sole writer + pre-publish hooks (refusal ⇒ stays `tested`, audit `workflow.publish_refused`), `curated`/`card` origins |
| enabler T-1, T-2 | ✅ | generic fixture mock, 34 servers, `--probe-writes` 34/34, bound-tool ⇒ fixture test |
| enabler T-3, T-8 | ✅ | `jira-confluence` server, 13 tools, 43 tests, conformance `--strict`, catalog-level consistency test |
| enabler T-4, T-5 (R-12) | ✅ | `skill_owner_secret` bindings per skill usage, vault refs, SSRF 12 forms, PAT not in logs |

## Exit gate (orchestrator, re-run)
- 0A suites: `578 passed in 51.11s` (PG :5434). Regression around touched callers: `463 passed, 2 failed` — both failures pre-existing on clean `origin/ci` (TD-1950).
- `make contracts-check`: OK. Grep runtime targets for AI Context Engine in `infra/ services/`: none.

## Carried into 0B/0C (from slice handoffs)
- B-gate: register `mcp_credential` pre-publish hook (`missing_credentials`), map `PublishRefused` → 409 on activation/unarchive; readiness at start_run/schedule/handoff; unattended runs (schedule/ticket) have no caller JWT on the gateway path (OQ-A) → service identity + `acting_as`; `mcp_catalog_sync.derived_level` forces writes to L3 → honour server-declared level, never below L3 for destructive tools; failure audit carries requester/acting_as.
- B-lib2 (loader): persona names unique per tenant instead of suffixing (OQ-1b); `_seed_servers` runs `assert_safe_mcp_base_url` + seeds `credential_headers`; pack v2 declares `server_key` only.
- B-lint: reject raw `activity: mcp_call` steps in v2 (R-19).
- C-portal: `routes_mcp_servers` `token_strategy` literal add `skill_owner_secret`; expiry job + 7-day reminder wired to `notify_send`.
- Ledger: TD-1950…TD-1955.
