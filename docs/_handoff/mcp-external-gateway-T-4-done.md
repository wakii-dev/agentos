# mcp-external-gateway — T-4 done (EA-data, Stage A)

> Owner KhoiPD@fpt.com · 2026-10-25 · branch `feat/mcp-external-gateway` · not committed · no kind used

## Harness location (§13.1)
- Components:
  - **Tool**: a vendor is DATA (`vendor_profiles`), read by the one generic adapter.
  - **Validation**: JSON Schema + semantic rules, fail-loud, nothing half-written.
  - **Security**: no secret in a profile, URL guard R-12, one app per environment (R-11), egress allow-list (R-2), vault scope `mcp-ext` (R-5).
  - **Governance**: append-only version history, soft retire/restore.
- Templates followed: `mcp_endpoints_ddl.py` ↔ `migrations/mcp_endpoints.py` (DDL/migration split); `mcp_endpoints.py` (store shape, `EndpointRefused`-style errors); `test_env_registry.py` (tests).
- Canonical paths reused:
  - `mcp_credentials_url.assert_safe_mcp_base_url` (every URL);
  - `secret_patterns.secret_pattern_name` (secret-shaped values);
  - `data_classes` (egress classes);
  - the migration registry `migrations/__init__.py`;
  - `contracts/schemas` + `make contracts-gen`.
- Admin API / Portal form for `vendor_profiles` are **T-8** (spec row T-8: "Portal 'Kết nối hệ thống' thêm form vendor_profiles"). T-4 ships the Python store only.

## Files
New:
- `services/runtime/tools/vendor_profiles_ddl.py`
- `services/runtime/tools/vendor_profiles.py` (405 LOC)
- `services/runtime/migrations/vendor_profiles.py`
- `contracts/schemas/vendor-profile.schema.json`
- tests: `services/tests/test_ext_t4_ddl.py`, `test_ext_t4_vendor_profiles.py`, `test_ext_t4_endpoint_zone.py`

Edited:
- `services/runtime/tools/mcp_schema_ddl.py` — `ZONES` + `mcp_servers.zone`
- `services/runtime/tools/mcp_endpoints_ddl.py` — `zone`, `allowed_hosts` + 3 named CHECKs
- `services/runtime/tools/mcp_endpoints.py` (488 LOC, budget 500) — zone rules, `normalize_host`, render `egress_allow_list`
- `services/runtime/tools/mcp_credentials_ddl.py` — vendor OAuth columns + CHECK
- `services/runtime/data_classes.py` — egress tier
- `services/runtime/migrations/__init__.py` (495 LOC) — import + call after `mcp_endpoints`
- `contracts/generated/{python/schemas.py, ts/schemas.ts, rust/schemas.rs}` — regenerated; additions only (Rust: types re-sorted, no type removed — checked with `comm`)
- spec: T-4 row + AD-T4-1

## Table / column shapes
**`vendor_profiles`** (platform-level, no tenant, no RLS — a vendor's API is the same for every chain; the per-tenant parts are `mcp_credentials` (RLS) and `mcp_servers`):

| Column | Type / rule |
|---|---|
| `server_key` | TEXT PK, CHECK `^[a-z0-9][a-z0-9-]{0,62}$` |
| `kind` | `vendor_rest` \| `vendor_mcp` |
| `profile` | JSONB object; CHECK `profile->>'server_key' = server_key AND profile->>'kind' = kind` |
| `profile_hash` | sha256 of canonical JSON |
| `version` | INT ≥1, +1 on every change/retire/restore |
| `status` | `active` \| `retired`; CHECK `(status='retired') = (retired_at IS NOT NULL)` |
| `source` | `admin` \| `seed` |
| `updated_by`, `created_at`, `updated_at`, `retired_at`, `retired_by` | |

A trigger refuses `DELETE` (soft-delete only).

**`vendor_profile_versions`** (append-only; trigger refuses UPDATE/DELETE): `server_key` FK, `version`, `action` ∈ create/update/retire/restore, `status`, `profile`, `profile_hash`, `actor`, `reason`, `created_at`; PK `(server_key, version)`.

**`mcp_servers.zone`**: TEXT NOT NULL DEFAULT `'internal'`, CHECK `chk_mcp_servers_zone` ∈ (`internal`, `external`). Vocabulary: `mcp_schema_ddl.ZONES`.

**`mcp_endpoints`**: `zone` (same CHECK, `chk_mcp_endpoints_zone`), `allowed_hosts` JSONB array (default `[]`). CHECKs:
- `chk_mcp_endpoints_hosts_array`
- `chk_mcp_endpoints_external_no_cross_env` — external ⇒ `cross_env_of IS NULL`
- `chk_mcp_endpoints_external_hosts` — external ⇒ ≥1 host; internal ⇒ `[]`

**`mcp_credentials`** new columns:
- `credential_kind` ∈ `pat` (default) | `vendor_oauth`
- `account_kind` ∈ page, ig_account, waba_phone, oa, shop, ad_account (NULL for pat)
- `account_ref` TEXT NOT NULL DEFAULT `''`
- `refresh_vault_ref` TEXT
- `scopes` JSONB array default `[]`
- `refresh_expires_at`, `last_refreshed_at` TIMESTAMPTZ

CHECK `chk_mcp_credentials_vendor_shape`:
- a pat has no vendor fields;
- a vendor_oauth row needs `account_kind` and `account_ref ~ ^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$` (an opaque vendor id, no PII).

Partial index `idx_mcp_credentials_refresh` (active vendor_oauth by `expires_at`) for the T-8 refresh job. Existing PAT rows are unchanged (tested).

**`data_classes`** additions:
- classes `internal_only` and `marketing_public` (both category `business`);
- tiers `INTERNAL_ONLY` / `EXTERNAL_PUBLIC`, `EGRESS_TIERS`;
- `EXTERNAL_PUBLIC_CLASSES = {"marketing_public"}` — the only publishable class. Every other class is internal_only, unknown ones included (fail-closed);
- `egress_tier_of_class(name)`, `internal_only_classes(classes)`.

## Python API (for EA-adapter, T-3/T-6/T-8/T-9/T-10)
`services.runtime.tools.vendor_profiles`:
- `validate_profile(doc) -> dict` raises `VendorProfileRefused(code, msg, path=)`. Codes: `schema`, `app_ref_mismatch`, `oauth_required`, `kind_shape`, `invalid_path`, `write_needs_idempotency`, `egress_class_forbidden`, `egress_classes_required`, `insecure_scheme`, `internal_host`, `blocked_host`, `looks_like_secret`.
- `upsert_profile(conn, doc, *, actor, reason="", source="admin", commit=True) -> {"row","before","changed"}`. The same document again is a no-op; editing a retired profile ⇒ `retired`.
- `retire_profile(conn, sk, *, actor, reason)` (the reason is required) · `restore_profile(conn, sk, *, actor, reason="")`.
- `get_profile`, `list_profiles(conn, status=None)`, `active_profiles(conn)`, `list_versions(conn, sk)`.
- `seed_profiles(conn, directory, *, actor="seed")`: all-or-nothing; the file stem must equal `server_key`.
- `profile_host_gaps(conn, env) -> [{"server_key","path","host"}]` lists every URL in the profile whose host is missing from that environment's `mcp_endpoints.allowed_hosts` (the render step should fail on a non-empty list).
- Constants:
  - `VAULT_SCOPE="mcp-ext"`
  - `VAULT_KINDS=("vendor_access","vendor_refresh")`
  - `VAULT_CALLER_KIND="mcp_external"`
  - `app_vault_ref(sk, env)` = `vault:mcp-ext/<sk>/app/<env>`
  - `profile_hash`, `SCHEMA_PATH`

`services.runtime.tools.mcp_endpoints` (additions):
- `EDITABLE` and `MATERIAL` gain `zone` and `allowed_hosts`.
- `normalize_host(h)` is the ONE allow-list host rule: an exact lowercase Internet FQDN. It refuses an IP, a port, a path, `*`, `.svc.cluster.local`, `.local`, `.internal`, `.localhost`, and the metadata names.
- `upsert_endpoint` rules:
  - one zone per server across environments; a new row inherits it (`zone_mismatch`);
  - an external row needs ≥1 host (`external_needs_hosts`) and may not borrow another environment (`external_no_cross_env`);
  - its URL host must be in `allowed_hosts` or in `*.agentos-external.svc.cluster.local` (`host_not_allowed`);
  - an internal row with hosts ⇒ `hosts_need_external_zone`.
- `ActiveEndpoint` gains `.zone` and `.allowed_hosts` (tuple). `resolve_active` re-checks the host (`host_not_allowed`).
- `render_gateway_values(conn, env)` adds `"egress_allow_list"`: the sorted union of resolved external rows' hosts for that environment. Each target dict also gains `zone` and `allowed_hosts`.
- `EXTERNAL_ZONE_SERVICE_SUFFIX`, `MAX_ALLOWED_HOSTS=20`.

## Tests
- **T-4 suites, PG :5434 `-n 0`:** 63 passed (`test_ext_t4_ddl` 8, `test_ext_t4_vendor_profiles` 35 (mostly parametrized refusals), `test_ext_t4_endpoint_zone` 20). Each runs `apply_postgres` twice for all four migrations.
- **Red when the fix is reverted:** 8/8 mutations went red. They covered: the egress tier, `_zone_check`, the app_ref rule, the idempotency rule, the credential CHECK, the no-cross-env CHECK, the append-only trigger, and `egress_allow_list`. The trigger mutation went red through a migration error rather than an assertion.
- **Regression:** `test_mcp_*` + `test_gov2_retention` + `test_fresh_db_migrate_pg`: 714 passed, 8 skipped. `test_env_*` + `test_mcp_requirements_doc`: green.
- **Pre-existing red** (not caused by T-4, proved against the HEAD `data_classes.py`): `test_gov2_llm_guard.py::test_every_class_the_shipped_packs_declare_is_classified`. The Stage-3 packs (66fd8b11) declare 8 unclassified classes: group_membership, headcount_aggregate, hr_ticket_metadata, labor_contract, org_unit, purchase_order, shop_master_data, supplier_account. **Orchestrator: please ledger it** (TECHDEBT.md is not in my file list).
- ruff (line 100) clean · `scripts/secret-scan.sh` on every file: CLEAN · `legacy_name_gate.py`: my files clean. Its only hit is EA-adapter's `test_ext_t5_vendor_data.py:154`.

## Versions verified
- jsonschema 4.26.0 (`pip index versions`: latest; Context7 `/python-jsonschema/jsonschema`, `Draft202012Validator.check_schema` + `iter_errors` current API)
- psycopg 3.3.6 (installed; `psycopg.types.json.Jsonb`, as the repo uses)
- contracts toolchain: borrowed from the main checkout via temporary symlinks (`scripts/contracts/node_modules`, removed after). The worktree's `scripts/contracts/.venv` symlink was removed by mistake and recreated, pointing at the main checkout's `scripts/contracts/.venv`.

## Integration requests
1. **EA-adapter / T-5 — seed profiles vs schema.** Measured with `validate_profile` on `services/runtime/workforce_seed/vendor_profiles/**`:
   - (a) every file carries `"status": "active"`. Remove it: status is the DB column, one source.
   - (b) `synthetic/acme-social.json` lacks `auth.app_ref_by_env` and `auth.oauth`. Add them, pointing at the in-zone mock (`http://…agentos-external.svc.cluster.local` is allowed).
   - With (a) removed, the other 6 profiles validate.
   - `seed_profiles` expects a flat dir with `<server_key>.json`. The `synthetic/` subdir is not globbed: seed it with a second call, or flatten it.
2. **T-8:**
   - Admin route + Portal form over `upsert_profile` / `retire_profile` / `restore_profile` / `list_versions`, with permission `mcp.admin`, plus `store.audit`.
   - `routes_mcp_endpoints.EndpointBody` must add `zone` and `allowed_hosts`: the store accepts them, the route does not pass them yet.
   - Vendor OAuth writes `credential_kind='vendor_oauth'` + `account_kind` / `account_ref` / `refresh_vault_ref` / `scopes`.
3. **T-3 / render (`scripts/import_mcp_endpoints.py --render-gateway`)**: use `render_gateway_values()["egress_allow_list"]` for the proxy route hostnames and fail when `profile_host_gaps(conn, env)` is non-empty.
4. **T-9**: catalog sync sets `mcp_servers.zone='external'`; the Portal must not write `zone` on `mcp_servers`.
5. **T-10**: the vault keys are `op_ref(VAULT_SCOPE, server_key)` with kinds `VAULT_KINDS`, loaded only with `caller_kind=VAULT_CALLER_KIND`.
6. **T-6**: the egress policy uses `data_classes.egress_tier_of_class` / `internal_only_classes`. `validate_profile` already refuses a profile whose `egress_classes` break the policy table.
7. **Spec exit-gate name**: the spec says `test_mcp_external_ddl.py`; the orchestrator brief says `test_ext_t4_*`. I used the brief's names.
