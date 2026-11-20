# cross-tenant-staff — stage 1 done (implementation, 2026-11-14)

> Spec `docs/specs/cross-tenant-staff.html` (approved 2026-11-14) · ADR-0106 (now Accepted) · Issue #2056 · Branch `feat/2056-cho-chung-ams-lead` (worktree `tmp/wt-2056`). Nothing committed or pushed.
> **Process deviation:** the sub-agent tool fails in this non-interactive session ("tool permission approval is not supported in non-interactive mode"), so the G2 DAG ran **by hand, in stage order** (T-1 + T-2 → T-3/T-4/T-5/T-11 → T-6 → T-7/T-8). The G8 senior review was a **self-review** (spec Reviewer Log, Pass 1). An independent reviewer still has to run.

## Per task

| Task | Status | Evidence / gap |
|---|---|---|
| T-1 data + core + permission | ✅ | 10 pure tests green locally (`--noconftest`); 11 `*_pg` tests wait for EKS. `people.cross_tenant.manage` is registered; `test_rbac_matrix.py` pin updated. |
| T-2 reproduce before fixing | ✅ | `test_cross_tenant_staff_regressions.py` on unfixed code: **5 red / 2 green** (the 2 green are guards). After the fix: 7/7 green. Reverting `membership.py` turns 3 of the (b) cases red again; reverting `routes_sessions_resume.py` + `_mcp_credentials_view.py` turns both (a) cases red again. Failure / Root / Why table is in spec §Design. |
| T-3 PAT + session path | ✅ | `test_cross_tenant_staff_identity.py`: 5 pure tests green; 6 `*_pg` wait for EKS (through the real hub, only the wire stubbed). |
| T-4 resume + revoke + wrong-tenant login | ✅ | T-2(a) green, red when reverted; `test_cross_tenant_staff_resume.py` 3/3. |
| T-5 automatic runs carry roles | ✅ | T-2(b) green, red when reverted. `auto_subject` lives in its own module (AD-13). `test_tb_perm_membership` waits for EKS. |
| T-11 backfill | ✅ | 4 pure tests green; 3 `*_pg` wait for EKS. Command: `python -m services.runtime.workers.cross_tenant_staff_backfill [--apply]`. |
| T-6 API + contract + 422 on `tenants` | 🔄 | Routes and tests are done (`test_routes_people_cross_tenant.py`: 18 pure tests green, 1 `*_pg`). The OpenAPI YAML is edited. ❌ **`contracts/generated/*` is not regenerated:** this machine has no codegen toolchain (`scripts/contracts/install.sh` needs cargo/rustup), so pre-commit step G is red for that reason only. Run `bash scripts/contracts/install.sh && make contracts-gen`. |
| T-7 UI `/department-staff` + hide the tick box + guides | ✅ | `npm run check:fe` green. Full `vitest`: 2787/2789. The 2 failures also fail on baseline `cd3672ab` (checked in a temporary worktree): `auditEventCatalog.test.ts` (6 unrelated event types: approval.auto_rule.*, mcp.file.outbound, pack.catalog.reseed, workflow.prior_table_reused) and `Approvals.test.tsx` R-13. Both user guides are updated. |
| T-8 docs sync | 🔄 | `cross-tenant-person-pat` changelog notes that D-2/R-8/R-3 are superseded; ADR-0106 is Accepted; `check-status-sync.sh` green. ❌ GitLab issues #2056 / #1953 are not updated (external write, not done here). |
| T-9 deploy + backfill + E2E-1..7 | ❌ | Not run in this session. |
| T-10 review / scan / RAI / commit | 🔄 | Self-review done, findings patched. `secret-scan.sh` on all 60 changed files: CLEAN. ❌ Still open: independent sub-agent review, the L3 Responsible-AI checklist (approver A), and the commit (B). |

## Files changed

New Python: `services/runtime/migrations/cross_tenant_staff.py` · `services/runtime/workers/cross_tenant_staff.py` · `services/runtime/workers/auto_subject.py` · `services/runtime/workers/cross_tenant_staff_backfill.py` · `services/runtime/tools/mcp_person_pat_home.py` · `services/api/_people_permissions.py` · `services/api/_people_directory.py` · `services/api/_people_notify.py` · `services/api/routes_people_cross_tenant.py`.

Edited Python: `migrations/__init__.py` (net 0 lines) · `workers/membership.py` · `tools/mcp_person_pat.py` (500 LOC) · `tools/mcp_person_session.py` · `tools/mcp_item_actor_sso.py` · `tools/mcp_person_pat_reason.py` · `tools/mcp_credentials_group.py` · `activities/mcp_call.py` · `approval_assignee.py` · `metrics/ops_metrics.py` · `api/permissions.py` · `api/error_registry.py` · `api/_app_bootstrap.py` (net 0) · `api/routes_sessions_resume.py` · `api/_mcp_credentials_view.py` · `api/_mcp_credentials_group.py` · `api/routes_mcp_credentials.py`.

Tests: new `test_cross_tenant_staff{,_regressions,_identity,_resume,_backfill}.py`, `test_routes_people_cross_tenant.py`, `_directory_seam.py`. Edited: `conftest.py` (net 0 lines, imports the seam), `test_cross_tenant_person_pat.py`, `test_rbac_matrix.py`, `test_approval_assigned_sub.py`.

UI (`services/ui-v2/src`): new `pages/DepartmentStaff.tsx` (+ `.test.tsx`), `components/people/{StaffRow,RevokeGrantDialog}.tsx`, `lib/peopleApi.ts`. Edited: `lib/nav.ts`, `lib/nav.test.ts`, `App.tsx`, `components/connections/CredentialRegisterForm.tsx`, `connections.test.tsx`, `lib/mcpCredentialsApi.ts`, `lib/auditEventCatalogExtra.ts`, `i18n/en/{admin,shell,work}.json`, `i18n/vi.json` (generated).

Contract and docs: `contracts/openapi/agentos-core.yaml` · `docs/specs/cross-tenant-staff.html` (Changelog, T-2 table, AD-12..AD-20, OQ-12, Tasks, Reviewer Log) · `docs/specs/cross-tenant-person-pat.html` · `docs/roadmap/decisions/0106-cross-tenant-staff.md` · `docs/guide/user-guide.html` · `docs/guide/agentops-user-guide.html` · `docs/_handoff/cross-tenant-staff.md`.

Local only (gitignored): `services/ui-v2/node_modules` is a hardlink copy of the main checkout's, made so the FE gates could run. The lockfiles are identical.

## Contracts (shape)

- `GET /people/department-staff` → `{home_tenant, tenants_selectable[], dept_keys[], items[{username, name, email, roles_in_scope[], grants[{id, target_tenant, status, source, granted_by, granted_at, revoked_by, revoked_at}]}]}`. Returns 503 `KEYCLOAK_UNAVAILABLE` when the directory does not answer.
- `POST /people/cross-tenant-grants {person_sub, target_tenant}` → 201 `{grant, notification:{outcome, error}}`. A repeat returns 200 with `notification: null`. 403 `PEOPLE_SCOPE_FORBIDDEN`, 422 `CROSS_TENANT_GRANT_INVALID`.
- `DELETE /people/cross-tenant-grants/{id} {note?}` → 200 `{grant, woken_runs[], notification}`. 404 `CROSS_TENANT_GRANT_NOT_FOUND`.
- `POST /mcp/credentials` with a non-empty `tenants` → 422, and the body is never echoed. `GET /mcp/credentials` no longer returns `tenants_selectable`.
- Core module `workers/cross_tenant_staff`: `access`, `grant` → `(Grant, created)`, `revoke` → `(Grant, revoked_clones)`, `target_tenants`, `list_for_lead`, `dept_keys`, `in_scope`, `home_identity`, `refused_message`, `revoked_message`, `denied_message`, `record_use`, `count`.
- Audit events: `people.cross_tenant.granted` and `.revoked` (written in both tenants), `.used` (run tenant), `.notified` (home tenant). Metric `agentos_cross_tenant_staff_use_total{kind,outcome}`.
- Versions: no new library. `lucide-react` 0.544.0 exports `UserCog` (checked).

## Tests to run on EKS

```bash
bash scripts/test-eks.sh services/tests/test_cross_tenant_staff.py services/tests/test_cross_tenant_staff_identity.py \
  services/tests/test_cross_tenant_staff_backfill.py services/tests/test_cross_tenant_staff_regressions.py \
  services/tests/test_cross_tenant_staff_resume.py services/tests/test_routes_people_cross_tenant.py \
  services/tests/test_cross_tenant_person_pat.py services/tests/test_approval_assigned_sub.py \
  services/tests/test_rbac_matrix.py services/tests/test_fresh_db_migrate_pg.py services/tests/test_mcp_person_pat.py \
  services/tests/test_mcp_item_actor_pat.py services/tests/test_mcp_item_actor_sso.py services/tests/test_mcp_person_session.py \
  services/tests/test_tb_perm_membership.py services/tests/test_dwf_trigger_ticket_poll.py services/tests/test_dwf_wire_owner.py \
  services/tests/test_dwf_gate_runs.py services/tests/test_error_registry_definitions.py -o addopts=''
# then the whole suite, and compare the LIST of red tests with baseline cd3672ab
```

## Open risks

1. **Directory calls on every automatic door.** Each firing (schedule, ticket poll, handoff, arming) and each park of a person wait now calls Keycloak about three times. When the worker or API pod has no admin client, those doors fail loud. This is the intended R-10 behaviour, but deploying without the Keycloak admin secret in the worker would stop every firing. Check this first in T-9.
2. **Test seam.** `services/tests/_directory_seam.py` makes the directory answer "no such user" by default in every test (AD-12). Existing door tests keep the old behaviour; only the tests of this spec exercise the directory.
3. **RLS is declarative only (TD-0437).** If any connection runs under a non-owner role with `app.tenant` set, the cross-tenant read of the grant table returns nothing. The result is a refusal (fail-closed), not a silent wrong answer. E2E-2 and E2E-3 will show whether this happens.
4. **`wake_revoked_waits` wakes every wait of that person in the target tenant,** as §Design specifies, including portal-session waits. Those steps will simply park again.
5. **The `platform.admin` list is O(n) directory calls** (one `get_user` per person holding an app role).
6. **OQ-12:** "last used" on the lead's screen (OQ-4, "keep the proposal") is not built, because it is not in R-2 or the approved API shape. B should decide.
7. **OQ-11 is not answered:** migration rows of people outside every lead's department are visible only to `platform.admin`. The backfill report lists the people it skipped, not the people who are out of scope.
8. **Still to do in GitLab:** `register_group` now has no caller; ADR-0106 asks for a `kind::tech-debt` issue to remove it. Not opened here.
9. **Before merge (L3 delegation):** approver A's sign-off and the Responsible-AI checklist (`docs/governance/responsible-ai-checklist.md`).

## Follow-up 2026-11-14 — B's answers to OQ-11 / OQ-12

- **OQ-11 (accepted).** The `cross_tenant_staff_backfill` report gains `admin_only`: the people it converts who hold no `<dept>.*` role of any lead department. The CLI also prints one plain line naming them. Tests: `test_plan_lists_people_only_an_admin_will_see`, `test_main_prints_the_admin_only_list` (both pure, both green).
- **OQ-12 (built).** `CrossTenantGrant.last_used_at` is added to the API, the OpenAPI schema, the `peopleApi.ts` type, a new "Lần dùng gần nhất" column, i18n and both user guides. It is read with one query from `audit_events` (`people.cross_tenant.used`, keyed by `grant_id`, filtered to the target tenants). No new event is emitted: `record_use` already writes exactly one per use, ids only (AD-21). On POST/DELETE responses the field is `null`.
- Files touched in this follow-up: `workers/cross_tenant_staff.py`, `workers/cross_tenant_staff_backfill.py`, `api/routes_people_cross_tenant.py`, `contracts/openapi/agentos-core.yaml`, `ui-v2/src/{lib/peopleApi.ts, components/people/StaffRow.tsx, pages/DepartmentStaff.tsx, pages/DepartmentStaff.test.tsx, i18n/en/admin.json, i18n/vi.json}`, both user guides, the spec (Changelog, R-2, R-13, API, AD-21, OQ-11/OQ-12, Tasks), ADR-0106, and the tests `test_cross_tenant_staff.py`, `test_cross_tenant_staff_identity.py`, `test_cross_tenant_staff_backfill.py`, `test_routes_people_cross_tenant.py`.
- New PG tests for EKS: `test_cross_tenant_staff.py::test_last_used_is_the_newest_use_of_that_grant_pg`. `test_cross_tenant_staff_identity.py::test_home_pat_under_a_grant_serves_the_run_tenant_pg` now also asserts `last_used_at` and that the event payload holds ids only.
- Still open: `make contracts-gen` (the generated clients now also lack `last_used_at`).

## T-9 (partial) — real-E2E lane `cross_tenant_staff`, 2026-11-14

- **Lane:** `scripts/e2e/cross_tenant_staff_e2e.py` (driver) + `scripts/e2e/cross_tenant_staff_inpod.py` (run-step code paths inside `deploy/agentos-worker`, the `external_e2e_inpod.py` shape). Registered in `scripts/e2e-local.sh` as `cross_tenant_staff`, full run only, because it sends real FPT Chat messages and runs the backfill `--apply`. Template: `factory_e2e.py` / `external_e2e.py`. Reuses `device_e2e_lib` (ingress client, CI-realm `Session`, `sql`) and `external_e2e_lib` (`kexec`, `_result`).
- **Command:** `bash scripts/e2e-local.sh --only cross_tenant_staff`. Log: `tmp/e2e-local/<ts>/cross_tenant_staff.log`, ending with a `| check | status | detail |` table.
- **Personas** (the ams.* accounts of OQ-8 do not exist on the CI realm, so the hr department stands in): lead `hr.lead` (fptshop, `hr.lead`), grantee `hr.approver`, non-lead `hr.operator`, other department `finance.approver`. For E2E-5, the first of `finance.approver` / `builder.finance` / `hr.operator` with no grant row for long_chau is used.
- **Covered:** E2E-1 (capability = nav gate, list scope, grant 201 then 200 on repeat, DB row, `granted` audit in both tenants, notification recorded, operator 403 on GET/POST/DELETE). E2E-4 without Jira/SSO (DELETE, DB row, `revoked` audit in both tenants, notification recorded, `item_actor_identity` in long_chau refuses with "đã bị gỡ quyền", second DELETE is idempotent). E2E-5 (`resolve_assignee` plus `park_if_person_wait` for a missing PAT and for an expired session: final R-7 sentence, nothing parked, no `human_tasks` row). E2E-7 (dry-run lists every live `source='migration'` row; `--apply` run twice, the second creates 0; a lead's list shows the row with `source` and `last_used_at`).
- **Not verifiable here:** whether the FPT Chat message actually arrives in the chat app. `*.fptchat` is PASS only when the send path answered `sent`; otherwise it is SKIP with the outcome.
- **Cleanup:** the lane revokes its own grant (the rows stay as soft-deleted history). The migration grant is only read.
- **Run 2026-11-14 03:58 UTC: FAIL at pre-flight.** The output was `[PRE.route] FAIL GET /api/people/department-staff → 404: cross-tenant-staff is not deployed (api image agentos-api:dev-a34ead917f14)`, with 0/1 checks passed. The CI `deploy-eks` job (merge `a34ead91`, #2067) rolled api/worker/ui-v2 over this branch's `dev-97d5af22987f` at 03:44, five minutes after this branch was deployed. The table `cross_tenant_staff_grants` and the migration row are still in the DB. To re-run: `FAST_NO_BUILD=1 ./scripts/deploy-fast.sh api worker`, then run the lane command above. This temporarily takes #2065–#2067 off the shared env until the next `ci` deploy.
- `ruff check` on both new files: clean.

## #2070 — home tenant from the chain group (2026-11-14)

Branch `fix/2070-cross-tenant-staff` (worktree `tmp/wt-2070`). Nothing committed or pushed.

- **Failure:** "Nhân sự của phòng", grant/revoke and the R-13 backfill read the home tenant from the Keycloak attribute `chain`. **Root:** `_people_directory._person` and `dataset_read_access._current_identity` (the backfill's `home_identity`) read `attributes.chain`; login reads only `/chains/<t>` groups (`auth_claims._derive_chain`). **Why not caught:** the test fakes carried the attribute, never the group. SSO users carry only the group, so they were missing from the list and skipped as `no_home_tenant`.
- **Fix (AD-22):** one rule, `auth_claims.tenant_of_group_path` + `single_tenant` (exactly one `/chains/<t>`, sub-groups count as `t`; 0 or ≥ 2 ⇒ none). `_admin_users_chain.tenant_of_path` / `chain_of_groups` delegate to it (the second parser is gone). New `_admin_users_chain.home_members(client, home)` reads the `/chains` subtree (`/groups/{id}/children`) and one paged `/groups/{id}/members` per chain group, through the existing `KeycloakAdminClient.get_group_by_path` / `list_members`. `department_people` = `home_members` ∩ `read_app_roles_bulk`; `person_in_scope` and `_current_identity` call `get_user_groups` for that one person. Missing `/chains/<home>` ⇒ 503 `KEYCLOAK_UNAVAILABLE`.
- **Wider effect (same rule, intended):** `_current_identity` also feeds `approval_assignee`, `scheduled_actor_has_raw_dataset_access`, `auto_subject` and `mcp_person_pat_home.park_refusal`. All of them now see the login tenant. A person with only the attribute gets home `""` there: refused as approver or raw-dataset actor, and treated as "no home" by `auto_subject` / `park_refusal` (the existing behaviour for "no chain").
- **Timing (dev EKS, `department_people` called in the api pod as admin; not through the ingress):** long_chau 12.0 s → 6.4 s (people listed 22 → 44, `khaidd3` now present); fptshop 11.9 s → 6.2 s (27 → 36, `ngannn10` and `vietnhb2` now present). The 81 `get_user` calls are gone. What remains is 32 sequential users-in-role calls in `read_app_roles_bulk` (≈ 4.6 s, ≈ 140 ms each). Making those concurrent would also touch `routes_admin_users.list_users`, so it was not done here.
- **Tests:** new `test_group_decides_home_not_the_chain_attribute`, `test_department_people_calls_are_bounded`, `test_missing_home_group_is_503_not_an_empty_department`, `test_person_in_scope_reads_the_group` (`test_routes_people_cross_tenant.py`); `test_plan_takes_the_home_from_the_chain_group_not_the_attribute` (`test_cross_tenant_staff_backfill.py`); `test_tenant_is_the_one_chain_group_not_the_attribute` (`test_directory_identity_client_roles.py`, plus the existing client-role test now proves the group beats a conflicting attribute). A shared fake `ChainDirectory` is in `_directory_seam.py`. With the four source files stashed, all 7 of these are red; with the fix, the pure set is 52 passed locally (`--noconftest`). The PG tests and `test_admin_users_chain_groups.py` (it imports the app, which needs PG) have to run on EKS:

```bash
bash scripts/test-eks.sh services/tests/test_routes_people_cross_tenant.py services/tests/test_cross_tenant_staff_backfill.py \
  services/tests/test_directory_identity_client_roles.py services/tests/test_admin_users_chain_groups.py services/tests/test_admin_users.py \
  services/tests/test_auth_chain_roles.py services/tests/test_cross_tenant_staff.py services/tests/test_cross_tenant_staff_identity.py \
  services/tests/test_cross_tenant_staff_regressions.py services/tests/test_approval_assigned_sub.py services/tests/test_approval_auto_rules.py \
  services/tests/test_dataset_read_access.py services/tests/test_kb_authorization_claims.py -o addopts=''
```
- **403 wording (B chose option 3, T-5b kept):** `errors.permission_denied` (the one RBAC-gate 403 for every permission) now says the account has no role carrying the permission and points to "Quản trị hệ thống › Quyền theo vai trò" (`/admin/rbac`; EN "System administration › Role permissions"). Still no role names, no `roles` field, code/shape/contract unchanged. "Nhân sự của phòng" shows `detail` + `resolution` (`peopleApi.peopleErrorMessage` → `adminErrorMessage`); no FE change. New test `test_rbac_deny_envelope.py::test_detail_says_permission_comes_from_roles_and_where_to_map_it` (keeps the no-leak check).
