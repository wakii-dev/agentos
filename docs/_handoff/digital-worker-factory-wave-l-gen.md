# digital-worker-factory — Wave L slice WL-gen (generator / lint / schema / shared tests) — 2026-10-25

> Owner KhoiPD@fpt.com · worktree `tmp/wt-factory-lib`, branch `feat/digital-worker-factory-lib` @ `5e5d95cb` · **not committed** · no kind.
> Harness: **Context** (generator: platform rows, aliases, short-return part) · **Validation** (lint `sensitive_attribute`, new contract cases) · **Governance** (OQ decisions recorded; survey provider = AgentOS).

## Integration requests closed
| Request | Fix (generic tier) | Where |
|---|---|---|
| config IR-1 (`action:thực hiện` with no tool) | reviewed binding flag `no_step: true` (4 rows: SR-05.1#3/#7, SR-01.1#5, SR-01.2#5 — tools `{}` + note) ⇒ **no step**, chain skips it, report section "Không sinh bước" with the reviewer's note; a `no_step` row with a tool fails loud | `dwf-tool-bindings.json`, `dwf_catalog.reviewed`, `_pack_from_template_steps.platform_steps`, config `platform_rows` |
| hr IR-2 (dataset / candidate pool) | row type in `activity_types` (`dataset_source/sink`) or a row type on a platform channel (`channel_types: candidate-pool → fetch ⇒ dataset_source`), with no MCP tool and no definition ⇒ platform activity step `dataset_read` / `dataset_store` (`activity_graph.ACTIVITY_BY_SKILL_TYPE`), config keys `TODO_AUTHOR` | same + config `activity_config` |
| hr IR-1 (aliases) | **new patch versions 1.0.1** declaring ONLY the alias phrases: `document_ocr_fields`, `row_duplicate_flag`, `table_report_file`, `template_columns_select`, `column_derive`; 1.0.0 unchanged and still answers its own phrase ⇒ finished W1/H4/H6 byte-identical (a published workflow version is immutable — moving them to 1.0.1 would break the CI re-seed). Packs `library-text` 1.3.0, `-reconcile` 1.3.0, `-report` 1.1.0, `-table` 1.4.0; contract cases copied | packs + `packs/trials/*` |
| hr IR-5 (sensitive attributes) | lint `sensitive_attribute`: a `criteria_evidence_score` usage may not name gender, age, birth year, ethnicity, religion, marital status, pregnancy, health, region of origin, photo in `evidence_columns` / `criteria` (columns, values, ids, reasons); whole-word match, diacritics folded (`nam_sinh` hits, `so_nam_kinh_nghiem` / `tieng_anh` / `dao_tao` do not); list in DATA `scripts/_pack_lint_sensitive.json` | `scripts/_pack_lint_sensitive.{py,json}`, `pack_lint.py` |
| IR-4 / config IR-2 / orders IR-1 (directory pin) | `test_the_library_directory_includes_t0c_stage1_and_wave_l`: ⊇, 18 Wave L packs listed explicitly (config 7, orders 5, hr 6) | `test_dwf_s1_library_defs.py` |
| X1 P2 contract | OpenAPI `HoSharedTenant` query param on the 7 owner credential ops; `McpCredentialRegisterRequest.tenant`; `McpMyCredentials.tenant_id/tenants` (required); `McpWorkflowReadiness.tenant_id` (GET only); `McpWorkerReadiness.tenant_id/instances[{worker_id, tenant_id}]` (required) — field-by-field from `routes_mcp_credentials.py`. `make contracts-gen` ok | `contracts/openapi/agentos-core.yaml`, `contracts/generated/{python/openapi_models.py,ts/openapi.ts}` |
| IR-3 regenerate | done (`--finish`), mapping report regenerated | `packs/drafts/*`, `stage-0b-gen-mapping.md` |

## OQ decisions (spec §Design "Autonomous Decisions" + "Quyết định của owner"; OQ table rows added)
- **OQ-WLhr-1 — B (khoipd) 2026-10-25**: FRT has no survey system → future AgentOS sub-system. Contract + `library-survey-tool` kept; `dwf_catalog.PROVIDERS["survey-tool"] = "AgentOS (planned sub-system)"` (display name updated, enabler owner column reads it); `tmp/mcp/build_mcp_requirements.py` (local) skips AgentOS-provided servers and lists their tools on "Không làm đợt này" — **not re-run** (it reads `tmp/wt-dwf`; current outputs never listed survey-tool). HR-06#8 stays "cần skill mới", report reason "chờ sub-system khảo sát của AgentOS" (config `platform_rows.pending_channels`). Closed in the HR handoff.
- **OQ-WLhr-2**: HR-05 = `kb_chat` answer — config `surface_systems` ⇒ no step; a workflow left with no step is not generated (H7 loses `wf_hr_05`; 68 → 67 workflows).
- **OQ-WLhr-3**: `short_return_flag@1.0.0` (`library-hr` 1.1.0): rows with stay ≤ `max_days` (definition param, **default 5**, usage/admin may change) AND returned ⇒ `matched`; generator config `short_return` puts it right after `rule_partition`'s `unmatched` (HR-13#2.3).

## Per-worker drafts (regenerated)
| Worker | Rows | Steps | Mapped | Cần skill mới | Reason left |
|---|---|---|---|---|---|
| W2 | 52 | 81 | 80 | 0 | — |
| W4 | 37 | 49 | 38 | 9 | `fetch:tra web/app fptshop` ×6, `fetch:tra facebook` ×2, `action:thực hiện` INC-02.1#3 — external web, no MCP (Cowork browser, OQ-8/OQ-9) |
| W5 | 38 | 54 | 45 | 0 | (2 rows no step: duplicate evidence) |
| W6 | 31 | 41 | 35 | 0 | (2 rows no step) |
| H1 | 14 | 15 | 11 | 0 | (2 platform dataset steps) |
| H2 | 5 | 5 | 3 | 0 | (1 platform dataset_read) |
| H5 | 23 | 26 | 18 | 1 | HR-06#8 survey — chờ sub-system khảo sát của AgentOS |
| H7 | 11 | 11 | 9 | 0 | (HR-05 → kb_chat, no step) |
| H8 | 9 | 12 | 10 | 0 | (1 platform dataset_store) |
Totals: 430 steps · mapped 365 · new 13 (W4 9, H3 3 — not in scope, H5 1) · platform 4 · no step 5. W5/W6 mapped −1/−2 vs in-memory before: with the duplicate evidence row gone, G-a drops the attachment part that had no producer (same rule as W6/W7 finished packs).

## Seed order (CI, T-14)
Recorded in the factory spec §Design "Thứ tự nạp thư viện lên CI" (no manifest existed; it lived only in handoffs): S1e libs (rules 1.3.0, reconcile/table/text/report new versions) → WL-config 7 + jira-confluence 1.3.0 → WL-orders rsa/promotion 1.1.0 + 5 new → WL-hr 5 new + inside/long-chill 1.1.0 + hr 1.1.0 → finished worker packs. Each: `seed --owner-sub` → `maintainer_cli trial` → `seed --maintainer-sub`.

## Files
Generator: `scripts/_pack_from_template_{build (500 = budget),steps (148),flow,parts,report}.py`, `_config.json`. Lint: `scripts/pack_lint.py`, **new** `scripts/_pack_lint_sensitive.{py,json}`. Catalog: `docs/specs/_tools/{dwf_catalog.py (reviewed(), PROVIDERS, survey entry), gen-dwf-inventory.py (owner column), dwf-tool-bindings.json (4 × no_step + _doc)}`. Library: `packs/library-{text,reconcile,report,table,hr}.json`, `packs/trials/library-{text,reconcile,report,table,hr}.json`. Contracts: openapi + generated. Data: drafts + mapping report. Docs: spec, HR handoff (OQ closed). Tests: **new** `test_wl_gen.py` (32); edited `test_s1d_gen.py`, `test_dwf_s1_library_defs.py`, `test_dwf_pack_from_template.py` (row coverage counts no-step rows from the report), `test_wl_hr_library_defs.py` (DECLARED_NEW = survey only; library-hr 1.1.0; provider), `test_s1_w6_pack.py`, `test_s2a_library_defs.py`, `test_s2b_library_defs.py`, `test_dwf_debt_generator.py` (68 → 67). Outside the worktree (local, gitignored): `tmp/mcp/build_mcp_requirements.py`.

## test_s1d_gen red — cause
`test_g_a_a_new_upstream_part_keeps_the_attachment` assumed DSMS `get_region` has no definition; WL-config shipped `mcp_dsms_get_region` ⇒ **caused by Wave L, not pre-existing** (green on 5e5d95cb, where no DSMS pack exists). Fixed: the test removes that read from its library copy (the rule's subject is a NEW part) and also pins the mapped case (no attachment). Same class: `test_s1_w6_pack` (held workflows no longer have TODO steps — now asserted held by `deploy:false`), `test_s2a`/`test_s2b` version pins, `test_dwf_debt_generator` workflow count.

## Gates (real output, PG :5434, mutex, `-n 0`)
- `test_wl_* test_dwf_* test_x1_* test_mcp_mock*` (42 files): `1 failed, 951 passed` → the 1 (`test_dwf_debt_generator` 68≠67) fixed; `test_s1* test_s2*` (55 files): `3 failed, 638 passed, 1 skipped` → the 3 fixed; rerun of the 4 fixed files + `test_wl_gen.py`: **`75 passed`**. `test_endpoint_auth` + `test_kb_openapi_route_coverage`: `47 passed`.
- `pack_from_template.py --template ams=… --template hr=… --check` → **rc 0** (finished W1/W3/W6/W7/H4/H6 unchanged).
- `pack_lint.py --json`: 37 library packs **ok**, 6 finished packs **ok** (0 findings).
- `make contracts-gen` ok; `scripts/contracts/check.sh` with the regenerated files in a temporary index (real index untouched) → `OK — contracts and generated clients are in sync` (passes once committed together).
- ruff clean; `legacy_name_gate` rc 0; `secret-scan.sh` (changed files) `BLOCK=0 WARN=0 INFO=4 CLEAN`. R-3 grep test green.

## Red-on-revert (`test_wl_gen.py`, scratch probe, file restored from copy)
platform_rows off → 4 failed · lint wiring off → 1 · short_return config off → 1 · `max_days` default off → 2 · library-table 1.0.1 off → 2 · pending_channels off → 1. Restored: 32 passed, `--check` rc 0.

## Open / new debt (orchestrator to ledger)
- **P2** `dataset_store` needs a server-owned `fetch_receipt` envelope; the generated HR sink steps (HR-01#6, HR-13#5) follow a skill, not a dataset fetch — the author must bind `rows` and the activity may refuse; a "store a derived table" path may be needed.
- **P2** spec inventory tables (`gen-dwf-inventory.py`, hr IR-6) not regenerated (writes the spec/enabler HTML) — run with both templates.
- **P3** `rule_partition` usage in HR-13 still has no `rows` binding to its ref reader (pre-existing materialise rule).
- **P3** `tmp/mcp/build_mcp_requirements.py` reads `tmp/wt-dwf`; re-run after merge to refresh the xlsx/html.
- **P3** `_pack_from_template_build.py` is exactly at the 500-LOC budget — next change must split.

## Versions
No dependency added; Context7 not used (no library API) — `unverified`.
