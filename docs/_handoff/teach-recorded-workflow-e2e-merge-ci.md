# teach-recorded-workflow-e2e — merge `origin/ci` (b69feb8) into the branch (896a3c3)

> Agent: teach_m2 (M2) · 2026-10-22 · worktree `tmp/wt-teach` · merge base `4e55923`
> ci side brings 36 commits: KB v2→v3 port (`feat/v3-kb-v2-port`), MCP enablement close-out, login single client (TD-0801).
> State: every conflict resolved and **staged**; merge NOT committed (orchestrator commits).

## 1. Conflicts and how they were resolved

| File | Ours (teach-recorded) | Theirs (ci) | Resolution |
|---|---|---|---|
| `contracts/openapi/agentos-core.yaml` | tags `admin-notify`/`teach`/`recordings`, 15 paths, 53 schemas, `/runs` + `EdgeJobView` edits | tags `kb-*` (9), 58 KB paths, 96 schemas, KB responses | Both sides were **pure insertions** vs base (histogram diff), so applied both insertion sets onto base (ours before theirs at the same anchor). Union verified: paths 80+123−65 = **138**, schemas 202+298−149 = **351**, params 12, responses 15, tags 21; every path/schema equals its source side; no duplicate keys. Then `make contracts-gen` → `git add contracts` → `make contracts-check` **OK**. |
| `contracts/generated/{python,ts}/*` | — | — | Regenerated from the merged YAML (not hand-merged). Rust/JSON-Schema outputs unchanged. |
| `Makefile` | `teach_recorded*` lanes in the quick-exclusion note + `E2E_LOCAL_ARGS` arg forwarding (`make e2e-local -- --only …`) | `kb_admin` lane | Both: comment lists `kb_admin` + `teach_recorded*`; arg forwarding kept. `make -n e2e-local-quick` → `bash scripts/e2e-local.sh --quick`. |
| `scripts/e2e-local.sh` | lanes `teach_recorded`, `teach_recorded_generic` | lane `kb_admin`, `lane_sso` also provisions the BFF client | `LANES_ALL` has all 15 lanes; `need_playwright` covers `kb_admin` + both teach lanes; `--quick` note lists both exclusions. `LANES_QUICK` unchanged (both sides agree). `bash -n` OK. |
| `services/api/routes_admin_flags.py` | include `routes_admin_notify_policy` | include `routes_admin_kb_settings` | Both included (141 LOC ≤ 400). |
| `services/ui-v2/src/pages/admin/AdminSettings.tsx` | `NotifyRecipientDomainsPanel` | `KbSettingsPanel` | Both panels (flags → notify domains → SSO → KB); doc comment + `desc` mention both. 23 LOC. |
| `docs/techdebt/TECHDEBT.md` | TD-0900…TD-0973 | TD-0700…TD-0732, TD-0800…TD-0803 | All rows, ID order (07xx, 08xx, then 09xx). **No ID collision → no renumbering**; no reference updates needed. (The one out-of-order pair TD-0333→TD-0328 already exists on ci.) |
| `docs/project/tracker.md` | 12 Nhật ký rows (teach S0…golden vòng 6) | 10 KB/TD-0801 rows | All rows, newest first (stable by date, ours before theirs within a day). The shared “MCP R-13 — B chốt TD-0674/0675/0676” row kept once, **ci’s newer text** (adds device1 48/48 · MR !14). Header already `Cập nhật lần cuối: **2026-10-22**`. |
| `docs/project/tracker.html` | — | — | Regenerated: `python3 docs/project/_tools/gen-tracker-html.py`. |
| `docs/guide/user-guide.html` | TOC links `#teach-test-replay`, `#teach-activate-recorded` | TOC group “Kho văn bản & hỏi đáp” | ci TOC + our two links inserted after `#teach-device-steps`. Body sections auto-merged (admin settings section has notify-domains, SSO and KB panels). EN guide auto-merged. |

## 2. Semantic (auto-merged) hotspots checked

- **Semantic break found + fixed:** ci made `TenantMeta.parent_slug` required (`lib/adminApi.ts`, kb-v2-port R-19); our `components/admin/NotifyRecipientDomains.test.tsx` fixture lacked it → `tsc` red. Added `parent_slug: null` to the fixture (test-only, staged).
- `services/runtime/ai/llm_service.py`: both sides added `temperature` — ours on `complete_with_tools`, theirs on `complete_stream`; different methods, no duplicate parameter (AST parse OK, `test_llm_service*` green).
- `services/runtime/worker.py` (ours: run-summary hook; theirs: `KB_DERIVE_WORKFLOWS`) and `worker_activities.py` (ours: `task_id`; theirs: memory-bound slots + `bind_store`) — independent hunks; `test_worker_*` green.
- `services/bff/src/proxy.ts` (ours: `X-AgentOS-Door`; theirs: login-guard paths blocked) — independent; `npm run check` green.
- `infra/helm/agentos-{api,worker}/values-local.yaml` — ours FPT Chat stub keys/egress, theirs KB rerank/embedding block; both present.
- Migrations: ours registers via `_steps_platform._apply_teach_recorded_workflow_postgres`; theirs adds 13 KB steps in `migrations/__init__.py` + `_schema_assert.py` split — independent. `_v2_bootstrap.py`, `app.py`, `_status_vocab.py`, `chat_card_schema.py`, `routes_teach*.py` changed only on our side.
- `services/ui-v2/playwright.config.ts` — both projects (`teach-recorded`, `kb-admin`) present; `check:e2e` green.

## 3. Gates (real output)

| Gate | Result |
|---|---|
| PG `-n 0` (port 5434, worker `teach_m2`): `test_teach_rec*.py`, `test_teach_recorded_migrations.py`, `test_guard_surfaces.py`, `test_migration_*.py`, `test_s26a_migrations_pg.py`, `test_tenant_registry.py`, `test_etl_v2_migration.py`, `test_chat_cards_schema.py`, `test_run_status_contract.py`, `test_workforce_contract.py`, `test_kb_openapi_route_coverage.py`, `test_kb_response_projection.py`, `test_kb_settings_*.py`, `test_sso_providers.py`, `test_routes_mcp_servers.py`, `test_de_*.py`, `test_workforce_workers_api.py`, `test_workflow_owner_assign.py`, `test_llm_service*.py`, `test_llm_stream_cost.py`, `test_worker_*.py`, `test_activity_run_steps_per_node.py`, `test_device_write_approvals_api.py`, `test_kb_v2_port_ingest_wiring.py`, `test_kb_ingest_interrupted.py`, `test_skill_types_registry.py`, `test_error_contract_slice5.py`, `test_error_contract_inventory.py` | **1354 passed** (197.8 s) |
| PG `-n 0`: `test_kb*.py` (174 files) + `test_admin*.py` + `test_chat_card*.py` + `test_intent*.py` | **4838 passed, 5 skipped** (527 s) |
| Migrate twice on a fresh private DB (`teach_m2_migrate`, dropped after): `migrations.apply` + phase4b + phase4c + `apply` | pass 1 OK, pass 2 OK; 145 public tables both passes; 5 teach tables + 34 `kb_*` present |
| `make contracts-check` | OK — in sync |
| `services/ui-v2`: `npm run check:fe` / `npm run test` | lint + tokens (0 violations) + tsc + e2e tsc OK / **132 files, 1157 tests passed** |
| `services/bff`: `npm run check` | tsc + eslint OK, **13 files, 231 tests passed** |
| `scripts/lint-guardrails.sh` (whole repo) | PASSED WITH WARNINGS (324 warnings, 0 BLOCK) |
| `scripts/error_contract_inventory.py --check-baseline docs/reports/error-contract-inventory.json` | passed |
| `ruff check services scripts` | 17 errors — **pre-existing**: identical count (17, 15 fixable) on a clean detached worktree of `origin/ci` b69feb8 (created + removed); files: `config_flags.py`, `intake_from_columns.py`, `spec_workflow.py`, `fact_normalize.py`, `_apply_guard.py`, `run_skill_spec_exec.py`, two scripts — none touched by this merge. |
| `cargo test` | not run: ci side changed no Rust, no JSON Schema, and `contracts/generated/rust/schemas.rs` is unchanged after regeneration. |

## 4. Renumbering
None (ci ids 0700–0732, 0800–0803; ours 0900–0973).

## 5. Debt / requests
- Pre-existing ruff 17 errors on `ci` (above) — orchestrator may ledger if not already tracked.
- No kind deploy or lanes run (shared cluster; not in this task).
