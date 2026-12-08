# ams-sr-09-1 — Stage 1 lane A (tool) done
Issue #2757, branch feat/2757-ams-sr-09-1 (base 9aeaa03b). Nothing committed or pushed. Workflow, W1/W6 packs and `connectors/aegis` pointer untouched. Contract version: **aegis origin/main 7973fe15** (`kong-routes/apis/lc-iam-service/tools.yaml`, `api.yaml`, `openapi.yaml`).

## Files changed (mine only)
- NEW `services/runtime/workforce_seed/packs/library-lc-iam.json` — pack `library-lc-iam` **1.0.0** (new file, so no bump to compare), 4 skills. `library-iam.json` and `fixtures/iam.json` (old mock `iam`) untouched.
- NEW `tools/mcp_mock/fixtures/iam-catalog.json`, `tools/mcp_mock/fixtures/iam-user-access.json` (CRLF, aegis wire: no annotations/outputSchema).
- `infra/eks/mcp-mocks.yaml` — Deployment + Service `mcp-mock-iam-catalog`, `mcp-mock-iam-user-access` (copy of vac-person-lookup, own pod, `mcp-transport: aegis`); header list updated. YAML parses: 123 docs, no duplicate (kind, name).
- `docs/specs/_tools/dwf_server_notes.py`, `docs/specs/_tools/dwf_catalog_lc_reads.py` — one entry per server (iam-catalog dataClass internal; iam-user-access pii). `dwf_catalog.py` not touched (it already imports `LC_AEGIS_READS`).
- NEW `services/tests/test_lc_iam_library_defs.py` — 23 tests.
- `services/tests/test_mcp_mock_catalog.py`, `services/tests/test_mcp_conformance_checker.py` — the two server keys added to the existing lists (one line each).

## Skills (all `published`, version 1.0.0, credential required, L0, `library_key` `mcp:<server>.<tool>`)
| skill_id | server | tool | inputs (all required) → aegis argument | outputs |
|---|---|---|---|---|
| `mcp_iam_catalog_list_iam_tenants` | iam-catalog | listIamTenants | — | `items` array |
| `mcp_iam_catalog_list_iam_applications` | iam-catalog | listIamApplications | — | `items` array |
| `mcp_iam_catalog_list_iam_roles` | iam-catalog | listIamRoles | `application_tenant_id` → `applicationTenantId` | `items` array |
| `mcp_iam_user_access_find_iam_user_access` | iam-user-access | findIamUserAccess | `tenant_id`→`tenantId`, `application_id`→`applicationId`, `search_text`→`searchText`, `page_index` (integer)→`pageIndex` | `total` integer, `users` array |

Server keys: `iam-catalog`, `iam-user-access` (wire `/mcp/<key>`, own pod each). Item keys = aegis `response.select`: tenants `{tenantId,name,description}`; applications `{applicationTenantId,applicationId,application,description,deleted,tenantId,tenant}`; roles `{roleId,name,description,isDefault}`; users `{name,employeeCode,title,roles[],permissions[],functions[]}`. List tools answer a bare array, which the hub reads as `{items:[…]}`; the user answer is `{total, users}` with every field optional. `email`/`accountName` appear nowhere (a test pins this).

## Fixture cases (stage 2 golden)
`findIamUserAccess` is keyed by `fixture_by_argument: searchText` (the mock supports ONE key argument; tenantId/applicationId/pageIndex are ignored by the mock). Default (any other searchText) = not found.
| searchText | answer |
|---|---|
| `90001` | total 1, NV Mau 01, employeeCode 90001, roles `["Mock Editor"]` — found WITH the role |
| `90002` | total 1, NV Mau 02, 90002, roles `["Mock Viewer"]` — found WITHOUT `Mock Editor` |
| `90003` | `{total: 0, users: []}` — not found |
| `90004` | total 2: 90004 (`Mock Viewer`) and 90041 (`Mock Editor`) — consumer must keep only the row whose employeeCode equals the code searched |
| `90005` | `$tool_error` `call failed, status: 500, …` |
| `90006` | total 1, NV Mau 06, 90006, roles / permissions / functions `[]` — found, NO role (thêm ở stage 2: ca 2.3 / 2.4 / 5.1 / 6.1) |
`listIamApplications` (no argument, one answer): att-0001 **Mock Billing** (app-0001, ten-0001 Mock Tenant LC); att-0002 **Mock Portal** (app-0002, ten-0001) and att-0003 **Mock Portal** (app-0003, ten-0002 Mock Tenant FSH) = the ambiguous pair; att-0004 Mock Retired App with `deleted: true`.
`listIamRoles` keyed by `applicationTenantId`: `att-0001` → Mock Viewer (isDefault), Mock Editor, Mock Admin (default for any other id); `att-0002` → Mock Portal User; `att-0003` → Mock Portal User, Mock Portal Manager. `listIamTenants`: ten-0001, ten-0002. All data synthetic (codes 9000x, names "NV Mau nn", no digit run over 5).

## Verification run (offline, `--noconftest -o addopts=''`)
- `test_lc_iam_library_defs.py` 23 passed; with `test_mcp_mock_catalog.py`, `test_mcp_conformance_checker.py`, `test_vac_person_lookup_library_defs.py`: **665 passed**.
- Wider sweep of 88 test files matching `library_defs|pack_lint|mcp_mock|mcp_conformance|mcp_wire|check_pack|dwf_|mcp_aegis|workforce_seed`: 2062 passed, 14 skipped, 286 errors, 18 failed. The errors are the PG-only tests (cannot run here). Failures, each checked:
  - 16 in `test_pack_lint_user_text.py` / `test_pack_lint_display_labels.py` / `test_mcp_mock_scan_samples.py`: red identically on a clean worktree of origin/ci (1c731fde; removed). They are red before my change, I did not look into the cause.
  - `test_dwf_s1b_gen.py::test_pilot_split_rows_are_platform_steps_in_order`: red on a clean worktree at 9aeaa03b (removed).
  - `test_check_pack_versions.py::…never_reuse_a_published_version…_f1`: green on clean 9aeaa03b, red in this worktree because of `ams-w1-ticket-coordination.json` (wf_ams_w1_01 v1.95.7), which is NOT my file (see Risks).
- `scripts/check_pack_versions.py --base origin/ci` rc 0 (also `--base 9aeaa03b` rc 0).
- `scripts/secret-scan.sh` on my 6 non-test files: CLEAN (BLOCK=0 WARN=0).
- `git status` lists, besides my files, many other modified files (see Risks).

## Unverified
- `pageIndex` base (0 or 1): the skill passes it through; the description says "0 hay 1"; the mock ignores it. Stated in the fixture `_comment`, pack `_comment`, notes.
- Not called on CI: both fixtures keep `verified_against: null`. Tenant fsh, Kong AI CI route and AgentOS catalogue presence of the servers are not checked (spec T-4).
- Whether `listIamApplications` `description`/`tenant` can be null in practice: declared nullable; synthetic data fills them (tenant 2 description is null).

## Risks
- **Shared worktree.** `git status` in `tmp/wt-2757` also shows modified `ams-w1-ticket-coordination.json` (+ authoring copy), ~35 `services/tests/test_ams_*` / `test_s1_w1_pack.py` files, untracked `services/tests/test_ams_2757_sr091_w1.py` and `tmp_b/`. These are not mine (another lane is editing the same checkout). The F1 red above comes from that lane's unbumped W1 edit. Whoever integrates must bump `wf_ams_w1_01` there; `git diff --stat` for my lane is the 5 modified + 4 new files listed above.
- Stage 2 must use `searchText` values exactly as in the table; keying is on searchText only, so a golden cannot vary the application for the same code.
- origin/ci has moved (1c731fde) since the base 9aeaa03b; a rebase may conflict in `infra/eks/mcp-mocks.yaml` (tail of the vac-person-lookup block) and the two list lines in the catalog tests.
- The new pack is auto-discovered by the `PACK_DIR` glob; I found no list of library packs that needs the new id. Stage 2 still has to pin the skills in the workflow and the server rows in W6 `mcp_servers`.
