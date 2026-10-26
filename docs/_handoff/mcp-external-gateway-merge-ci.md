# mcp-external-gateway — merge `origin/ci` into `feat/mcp-external-gateway`

> Date 2026-10-26 · branch `feat/mcp-external-gateway` @ `98d09ffe` (T-1…T-11) + `origin/ci` @ `96c8aa28`
> (56 commits: factory Stage 3/3i/S4/S5, `aegis` transport, notify fail-loud, ADR-0095) ·
> merge-base `66fd8b11` · not pushed · no kind in this step.

## Rule applied
Keep BOTH sides' semantics. ADR-0095: FRT internal MCP goes through aegis, `agentos-mcp-gateway`
stays, the external zone is NOT affected. So a server row now carries `zone`
(internal/external, ours) AND `transport` (NULL/aegis, ci); the hub decides zone first, then
transport.

## Per-file resolution (18 conflicts + 2 semantic follow-ups)

| File | Resolution |
|---|---|
| `services/runtime/tools/mcp_schema_ddl.py` | Both `ALTER TABLE mcp_servers ADD COLUMN IF NOT EXISTS` blocks: `zone` (ours) then `transport` (ci). |
| `services/runtime/tools/mcp_credentials_ddl.py` | Both: vendor OAuth columns + `chk_mcp_credentials_vendor_shape` (ours) then `mcp_usage_strategies` table + RLS (ci, AD-S5-1). |
| `services/runtime/tools/mcp_policy.py` | `McpToolPolicy` has `zone` AND `transport`; the SELECT reads both; the constructor sets both. |
| `services/runtime/tools/mcp_client_hub.py` | `tool_url` stays in `mcp_hub_legacy` (ci's split, re-exported). `_resolve_token`: external zone → vendor identity first, then the USAGE strategy (ci's `with_usage_strategy`). `_dial`: external zone → `dial_external`, else ci's aegis / gateway / legacy path. After the output schema check: ci's `ingest_file_refs` (AD-S5-2), then ours' provenance wrap for the external zone. 455 LOC (≤ 500). |
| `services/runtime/tools/mcp_catalog_sync.py` | `apply_refresh(…, zone="internal", server_key=None)`: our zone rules (`ensure_server`, zone_mismatch skip) + ci's per-aegis-server unprefixed parse. `refresh_catalog(zone)`: internal = gateway list + each aegis server (ci, R-4); external = the external gateway only, never aegis servers (ADR-0095). Ours' move of `_ensure_server` into `mcp_catalog_zone` kept. |
| `services/runtime/tools/mcp_catalog_zone.py` (no textual conflict) | `disable_missing(…, zone, server_key=None)` now also carries ci's aegis sweep scope (gateway list skips aegis servers; an aegis list is scoped to its server) — the logic ci had put inline in `apply_refresh`. |
| `services/runtime/workforce_seed/writers.py` | Seed INSERT writes `transport` (ci) AND `zone` (ours); ci's `transport` ON CONFLICT rule and `_aegis_base_url` kept; ours' `_zone` / `_check_zone` kept. |
| `services/runtime/workforce_seed/pack_tools.py` | Both helpers: `contract_zone` (ours) + `human_only_servers` (ci); `__all__` has both. |
| `services/api/_mcp_credentials_view.py` | ci's per-usage server set (`server_key = ANY(keys)`) + ours' `zone` column. |
| `services/api/config_integrations.py` | Both getters: `get_mcp_external_gateway_url` (ours) + `get_mcp_aegis_base_url`, `get_mcp_ca_bundle` (ci). |
| `services/runtime/data_classes.py` | Union: `internal_only`, `marketing_public` (ours) + the HR/W6 classes (ci). |
| `services/runtime/keycloak_client.py` | ci's `directory_errors` / `find_enabled_user` (notify fail-loud) + ours' `_by_chain` keyed by `(chain, scope)` (its users already use the tuple key). |
| `docs/specs/_tools/dwf_catalog.py` | ci's `fptshop-web` / `facebook` servers, `ZONE = {"facebook": "external"}`, `PLANNED`; ours' `zone_of` / `gate_level`; ci's `NOTICE_LEVEL` + `gated_writes(personal=)` now judges levels via `gate_level` (external write floored at L3). |
| `scripts/pack_lint.py` | Docstring lists both checks; runs ci's `check_approvals(…, data_classes)` AND ours' `check_zone`. |
| `scripts/_pack_lint_workflow.py` | `check_approvals`: ours' `gate_level` for L3/L4 + ci's personal-data L2 notice rule. |
| `services/tests/test_mcp_mock_catalog.py` | Ours' zone-aware tests (T-9 said "take mine"), `_internal_keys()` now built on ci's `contract_server_keys()` (the aegis-shaped `lc-inside-service` stays outside); ci's `test_only_the_aegis_shaped_mock_is_outside_the_contract` kept. |
| `tools/mcp_mock/fixtures/facebook.json` (semantic) | ci's catalog says facebook is external, its contract said nothing ⇒ our `pack_lint` zone check failed `ams-w4-channel-integration-check` (2 findings, "one zone per server") and the seed would have written zone internal. Added `"zone": "external"`. Red-when-reverted: re-ran pack_lint without the line → the 2 findings come back. |
| `services/tests/test_s3_w{2,4}_pack.py` (semantic) | Fixtures also set `AGENTOS_MCP_EXTERNAL_GATEWAY_URL` — see the 2 reds below. |
| `contracts/generated/python/schemas.py` (regen) | `make contracts-gen`: ci's new schemas add a `Scope` enum, so the vendor-profile scope model is generated as `Scope1`; no code imports it by name. |
| `docs/project/tracker.md` | Row 0a = ci's (ours was unchanged from base), ci's 0a.1 / 0a.2 / 0c / 0d kept, our 0b inserted before 0c (the union script would have duplicated 0a, so the union was done by row id). "Cập nhật lần cuối" 2026-10-26; one Nhật ký row. `tracker.html` regenerated (`gen-tracker-html.py`). |
| `docs/techdebt/TECHDEBT.md` | Union by id. Our TD-2040 collided with ci's TD-2040 (factory senior review) ⇒ renumbered **TD-2059** (the highest id in the merged tree is TD-2058 — checked with `git grep`; the brief's "up to TD-2063" was not found on `origin/ci` @ `96c8aa28`). References updated in `mcp-external-gateway-T-10-done.md` and the spec's T-10 row. |

## Gates (merge tree)
| Gate | Result |
|---|---|
| `make contracts-gen` + `make contracts-check` | OK — "contracts and generated clients are in sync" (after staging the `Scope1` regen) |
| ruff (line-length 100) on every `.py` of the merge diff | clean on all files this merge resolved/edited; the only findings are ci-side files identical to `origin/ci` (`docs/project/_tools/factory_onboarding/*`, 58 pre-existing) |
| `legacy_name_gate.py --staged` (whole merge diff) | rc 0 |
| `secret-scan.sh --staged` | CLEAN — BLOCK 0 · WARN 0 · INFO 19 (whitelisted fixtures) |
| `lint-guardrails.sh --staged` | rc 0 (size budgets incl. `mcp_client_hub.py` 455 LOC) |
| `pack_from_template.py --template ams=…v02 --template hr=…v02 --check` | rc 0 (no drift) |
| `pack_lint.py packs/*.json --gateway-values infra/helm/agentos-mcp-gateway/values-local.yaml` | 56/56 OK, 0 findings |
| Migrations twice on a fresh DB (:5434 `agentos_mergecheck`, `services.runtime.migrate`) | pass 1 rc 0, pass 2 rc 0; `mcp_servers.zone` + `.transport`, the 5 vendor OAuth columns and `mcp_usage_strategies` present; DB dropped after |
| pytest :5434, `-n 0`, mutex — `test_ext_* test_mcp_* test_dwf_* test_wl_* test_s1* test_s2* test_s3* test_x1_* test_directory_unavailable.py test_mcp_mock_scan_samples.py` (172 files) | run 1: 2920 passed, **2 failed**, 9 skipped · final: **2922 passed, 0 failed, 9 skipped** (7 min 28 s) |
| vendor-rest adapter suite (connector venv: mcp 2.3.0, httpx2 2.16.0, pytest 9.1.1) | 12 passed |
| FE `npm run check:fe` + `npm run test` | rc 0 · vitest 168 files / 1454 tests passed |

### The 2 reds of run 1 — caused by the merge, fixed
`test_s3_w2_pack::test_w2_w3_w4_install_side_by_side_in_the_same_tenants`,
`test_s3_w4_pack::test_installs_as_tested_and_publishes_only_once_bound`: seeding
`ams-w4-channel-integration-check` was REFUSED — "server 'facebook' is not registered … and no MCP
gateway is configured (AGENTOS_MCP_EXTERNAL_GATEWAY_URL)". Root: facebook is now external-zone
(ci's catalog + the contract line above), so a new row correctly takes the EXTERNAL gateway URL and
fails loud without it (ours, R-8); the two ci fixtures set only the internal gateway URL. Fix: both
fixtures also set `AGENTOS_MCP_EXTERNAL_GATEWAY_URL` (a deployment that seeds an external server
has both gateways). Not pre-existing: ci had no external-zone server in a pack before this merge.

## Integration request (next kind step)
- `infra/helm/agentos-api/values-local.yaml` sets `AGENTOS_MCP_GATEWAY_URL` but not
  `AGENTOS_MCP_EXTERNAL_GATEWAY_URL` (only the worker has it). If the api seeds
  `ams-w4-channel-integration-check` (facebook), the seed now refuses (fail loud) until the api
  also gets the external URL — decide with AD-ORCH-1 (external calls stay in the worker; the api
  would only write it as the row's `base_url`). Not changed here (no kind in this step).

## Notes for the next step
- `facebook` keeps ci's catalog strategy text `client_credentials (…)`; the external zone's runtime path
  is the vendor connection (`skill_owner_secret` row on refresh, T-8). Align the catalog text when the
  facebook profile is built (still PLANNED).
- A row with `zone='external'` and `transport='aegis'` is dialled on the external gateway (zone wins);
  no such row exists.
