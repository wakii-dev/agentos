# pack-table-owner-tenant — stage 1 done (#3213)

Spec: `docs/specs/pack-table-owner-tenant.html` (T-1…T-5 ✅, T-6 open: review, MR, dev check).

## Files changed
- `contracts/schemas/worker-pack.schema.json` — `tables[].owner_tenant` (string, minLength 1) + `make contracts-gen` (`contracts/generated/{python,rust,ts}/schemas.*`).
- `services/runtime/migrations/pack_tables.py` — `ADD COLUMN IF NOT EXISTS owner_tenant TEXT` (nullable).
- `services/runtime/workforce_seed/pack_tables_owner.py` (new) — `owner_problems` (AD-6), `locked_latest` (FOR UPDATE, tenant order), `next_shared_version` (max+1 patch), `insert_version`, `copy_to_tenants`, `flag_bound`, `sync_owned_copies` (AD-4, first merge R-5, single-tenant override reads owner from DB, missing owner ⇒ `PackTableError`).
- `services/runtime/workforce_seed/pack_tables.py` — `table_problems` adds `owner_problems`; `_install` stores `owner_tenant`; a non-owner tenant that already holds the table skips it (the sync writes the copy); a tenant with no row yet gets the pack rows so its workflows bind, then the sync aligns it.
- `services/runtime/workforce_seed/pack_tables_admin.py` — `PackTableNotOwner`; `list_tables` / `has_editable_tables` / `table_view` / `save_version` hide or refuse tables owned by another tenant (platform admin too); `save_version` AD-3 copy in one transaction, audit + proposals per tenant, response adds `copied_to`.
- `services/runtime/workforce_seed/loader.py` — `_sync_owned` after all ho_shared instances; notes land in each instance's `table_merge` (read by `pack_sync_db.merge_items`).
- `services/api/routes_admin_pack_tables.py` — `PackTableNotOwner` ⇒ 409 `RESOURCE_CONFLICT` naming the owner tenant (GET + POST).
- W7 pack (+ authoring): `ams_title_policy_ict` 1.0.1 owner `fptshop`, `ams_title_policy_lc` 1.0.1 owner `long_chau`, pack_version kept 1.10.0 (bumping needs a new RAI signature; test_gov_rai_records), `_comment` note #3213.
- `docs/guide/user-guide.html`, `docs/guide/agentops-user-guide.html` — one paragraph each.
- `services/tests/test_pack_table_owner_tenant.py` (new, 14 tests).

## Contract shape
- Pack: `tables[i].owner_tenant?: string` ∈ `deployment.tenants`, ho_shared only.
- DB: `pack_tables.owner_tenant TEXT NULL`.
- API: `POST /admin/pack-tables/{name}/versions` → `{…view, flagged, copied_to: [tenant]}`; non-owner ⇒ 409 problem.

## Tests (EKS Job)
- owner + merge3 + check_pack_versions: 42 passed, 1 skipped (no origin/ci in image).
- `-k pack` suite: see report.
- `make contracts-check` relies on `git diff` of generated files: clean only once staged/committed with the schema.

## Decisions
- New module `pack_tables_owner.py` (pack_tables.py would pass 500 LOC).
- Version stamping: a pre-owner owner row is re-written at max+1 so `owner_tenant` is stored on the newest version of every holder.
- 409 (not 403): the caller has the right role; the table is edited elsewhere.
