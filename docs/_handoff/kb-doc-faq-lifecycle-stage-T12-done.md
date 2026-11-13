# kb-doc-faq-lifecycle — T-12 done: KB authorization from the identity provider (ADR-0097)

> Spec `docs/specs/kb-doc-faq-lifecycle.html` D-5 (rev.), D-15, R-4, T-12, OQ-8 · ADR-0097 ·
> 2026-10-27 · no commit, spec NOT edited, shared git index untouched (gates on a private
> `GIT_INDEX_FILE`), `services/ui-v2/**` untouched (S4c-FE owns it). Reads: stage 1, 2-B,
> 2-E, 3-D/F/G/H, 3W, 4a, 4c-BE handoffs.

## Claim contract (implemented in `services/runtime/knowledge/kb_claims.py`)
1. **groups** `kb/<department>/<author|lead>` (leading `/` optional) ⇒ that level in that
   department. `<department>` = `kb_category.owner_department_slug` (`DEPARTMENT_SLUG_PATTERN`).
   A malformed `kb/*` entry grants nothing (WARNING log).
2. **only without a valid `kb/*` group**: roles `kb.author` / `kb.lead` (legacy
   `hr.operator`→author, `hr.lead`→lead via `LEGACY_ROLE_EQUIVALENTS`) × every department of
   the SSO `departments` claim (`Principal.departments`).
3. else `none`. Categories without owner department: role alone (role levels = level roles
   ∪ group levels). `platform.admin` without a level there ⇒ `ADMIN_READ_ONLY`.
- `auth_claims._derive_kb_level_roles` adds `kb.author`/`kb.lead` to the principal's roles
  from valid `kb/*` groups (groups-only IdP passes the RBAC permission gate). Department
  enforcement stays in `department_access`.
- Doc for integrators + Keycloak/IAM mapper examples: `docs/integrations/kb-authorization-claims.md`.

## Resolver functions (`department_access` — the ONE gate)
- Claims travel through the EXISTING `roles` parameters as `kb_claims.KbClaims` (a tuple of
  the role strings + `.groups` + `.departments`): every role-only consumer
  (`approval_chain.held_roles`, `faq_approval`, …) is unchanged. Routes pass
  `roles=p.kb_claims` (new `Principal.kb_claims` property; 26 call sites in 9 api files).
- `scope_roles` / `scope_roles_for_row` / `visible_departments` / `pending_*` /
  `filter_visible` / `load_faq` / `claim` keep names + semantics. A department decision with a
  plain role list raises `TypeError` (fail-loud: a door that forgot the claims is a bug).
- NEW: `token_claims`, `authority`, `department_level`, `claim_departments` (replace
  `member_role` / `member_departments`, which are removed), `my_permissions`,
  `level_holders` (→ `kb_directory.level_holders`), `PERMISSIONS_NOTICE`.
- Level semantics: in a department the token's level roles (and their legacy equivalents)
  are REPLACED by the level(s) the claims give there; other roles pass through.

## Offline lookups (no token) — `services/runtime/knowledge/kb_directory.py`
`level_holders(tenant, department, level)`: Keycloak admin API via the ONE admin client
(`keycloak_client.get_keycloak_admin_client`, retry+jitter+metrics): members of
`/kb/<dept>/<level>` + direct holders of the level role (realm + API-audience client role,
legacy too) whose `departments` user attribute lists the dept and who have no `kb/*` group;
only enabled users in `/chains/<tenant>`. Faults ⇒ `DirectoryUnavailableError`.
New client method `KeycloakAdminClient.list_members(path, operation)` (404 ⇒ [], full page ⇒
fail loud). `kb_notify`: `lead` recipients via `department_access.level_holders`
(injectable `holders=` on `resolve_recipients` / `deliver_pending`); directory fault ⇒ row
`failed`, reason `directory_unavailable`, counted + ERROR log.

## origin LEAD — uploader level AT UPLOAD time
Migration (`kb_doc_faq_lifecycle.py`, idempotent, in `_NEW_COLUMNS` + probe):
`kb_document.uploader_levels JSONB`, `kb_ingest_job.created_by_levels JSONB`
(`kb_ingest_job` added to `_KB_TABLES`). Shape = `kb_claims.level_snapshot`:
`{"source", "departments": {dept: "kb.author"|"kb.lead"}, "role_level"}`.
Writers: `_kb_jobs_db.create_ingest_job(..., uploader=<Principal>)` (upload, link ingest,
re-upload job) → `doc_lifecycle` copies job → document when the uploader is first set;
`doc_lifecycle_actions.reupload_apply` writes the actor's snapshot. Reader:
`faq_provenance.document_provenance` (`snapshot_level(levels, owner dept or None)` == final
stage role ⇒ LEAD). Legacy rows / connector ingests without a snapshot ⇒ AI.

## Removed
- Routes `GET/POST /kb/admin/department-members`, `PATCH /kb/admin/department-members/{id}`
  (+ `MemberBody`/`MemberPatch`, `_no_self_grant`), helpers `list_members`/`get_member`/
  `upsert_member`/`update_member`/`_kb_role`/`_MEMBER_COLS` in `_kb_lifecycle_admin_db.py`;
  contract paths + schemas `KbDepartmentMember*` (4) removed from `agentos-core.yaml`.
- `scripts/seed_db.py`: HR membership seed removed; `seed_kb_departments` now only names
  owner departments (`human-resources`, `payroll-benefits` → `hr`; `finance-accounting` →
  `finance-accounting`), returns `{"categories": n}`.
- `kb_department_member` table: KEPT (no drop), documented DEPRECATED in the migration;
  nothing reads/writes it (`test_kb_lifecycle_admin::test_the_membership_table_is_deprecated_and_unused`).

## New endpoint `GET /kb/me/permissions` (kb.read) — `routes_kb_faq_lifecycle.py`
`{"source": "groups"|"roles_departments"|"none", "departments": [{"department", "level":
"author"|"lead"}], "admin_read_only": bool, "notice": "<VN>"}`; contract
`KbMyPermissions` + `KbDepartmentLevel`, operationId `kb_my_permissions`, tag
`kb-lifecycle`. TS type `components['schemas']['KbMyPermissions']` (`SchemaKbMyPermissions`).

## Realm / provisioning
- NEW `infra/keycloak/provision-kb-groups.py` (model: `provision-mcp-external-scope.py`):
  plan by default, `--apply` writes + re-plans; never removes. Creates `/kb/<dept>/<level>`
  for `--group` / `--assign`, reconciles the full-path `groups` mapper
  (`_chain_groups.CHAIN_GROUPS_MAPPER`) on `agentos-web` + `rai-cowork`, joins users.
  Remote (ain-dev, NOT run): `KC_URL=… python3 infra/keycloak/provision-kb-groups.py
  [--apply] --assign hr.operator=kb/hr/author --assign hr.lead=kb/hr/lead
  [--assign <user>=kb/finance-accounting/lead] < creds`. Kind: no `--assign` ⇒ preset
  `hr.operator→kb/hr/author`, `hr.lead→kb/hr/lead`, `finance.lead→kb/finance-accounting/lead`.
- `infra/helm/bootstrap/install-all.sh` step 7b2 runs it `--apply` on kind (after 7b seed users).
- Realm files: the template already carries the full-path `groups` mapper on
  `agentos-web`/`agentos-bff`/`rai-cowork` and the `departments` attribute mapper; the KB group
  tree is NOT put in the template (it is also the PROD artifact) nor in `realm-export.json`
  (`seed-local-users.py` resolves groups by top-level name and is at 499 LOC) — the
  provisioner is the one source (same pattern as the MCP external scope).
  `realm-export.json` / template untouched by T-12.

## Tests
- NEW `services/tests/_kb_identity.py` (fake IdP: `grant`, `claims`, `principal`, autouse
  `fake_idp`), NEW `test_kb_authorization_claims.py` (group shape, precedence groups >
  roles×departments > none, malformed group, principal role derivation, TypeError on plain
  roles, level replacement, snapshot, directory: tenant/enabled/precedence/legacy client role,
  fail-loud).
- Rewritten to claims: `test_kb_faq_governance` (+ fallback test), `test_kb_doc_lifecycle`
  (+ upload-door snapshot test), `_api`, `test_kb_doc_actions_matrix`,
  `test_kb_faq_actions_matrix`, `test_kb_warnings`, `test_kb_notify` (fake directory + outage
  test), `test_kb_faq_quality_metrics_api` (+ SSO departments test), `test_kb_faq_provenance`
  (+ upload-time snapshot, other-department lead), `test_kb_lifecycle_admin` (routes gone,
  table unused, `/kb/me/permissions`, seed), `test_kb_doc_faq_lifecycle_schema`.
- Also adapted: `test_kb_lifecycle_reads` (approve with claims), `test_kb_lifecycle_job`
  (job notifications use the fake directory).

## Exit gate (`:5434`, mutex, `-n 0`, 4 chunks = all 220 `test_kb_*.py` + `test_rbac_matrix.py` + `test_etl_v2_*.py`)
| chunk | result |
|---|---|
| a0 | 1783 passed, 1 skipped, **1 failed** `test_kb_answer_cascade::test_faq_hit_answers_verbatim_without_llm` — FLAKY, not T-12: the FAQ opener without "Tím" is picked at random (`kb_persona.faq_opener`); the file passes alone (31/31) and the SAME chunk re-run on this branch = **1784 passed, 1 skipped, 0 failed**; base `tmp/wt-base-check` (6a9d13aa) chunk = 1321 passed |
| a1 | 1034 passed, 4 skipped, 1 failed `test_kb_lifecycle_job::test_running_the_job_twice…` → fixed (fake directory; the real one is unconfigured in tests ⇒ `directory_unavailable`, the fail-loud path) |
| a2 | 1451 passed, 1 failed `test_kb_lifecycle_reads::test_history…` → fixed (claims) |
| a3 | 1551 passed |
| re-run of the two fixed files + cascade | 53 passed |
- `grep -rn kb_department_member services --include=*.py` ⇒ only `migrations/kb_doc_faq_lifecycle.py` (DDL + deprecation note) and `tests/test_kb_lifecycle_admin.py` (asserts unused / not seeded).
- `make contracts-gen` → `make contracts-check` on a private index: **OK — in sync**.
- `ruff check` on every touched file: clean. `lint-guardrails.sh --staged` (private index):
  PASSED WITH 2 WARNINGS (pre-existing `except Exception` in `scripts/seed_db.py`).
  `secret-scan.sh --staged`: CLEAN.
- Sizes: `keycloak_client.py` 499, `routes_kb_admin.py` 399, `routes_kb_approval.py` 400 (unchanged),
  `auth.py` 457, `department_access.py` 315 — all within budget.
- NOT done here: E2E on kind (needs deploy + `provision-kb-groups.py --apply` via install-all
  7b2 or by hand), CI realm provisioning (orchestrator).

## TECHDEBT proposals (not written to the ledger — orchestrator decides)
1. P3 — drop `kb_department_member` (table, CHECKs, indexes, RLS, `_NEW_TABLES` entry,
   `DEPARTMENT_MEMBER_ROLES`) in a later migration once no environment needs rollback.
2. P2 — `kb_directory` lists DIRECT role holders only (Keycloak `/roles/{r}/users`); a level
   via composite role / role-mapped group is not notified. Grant by group, or extend with
   `/groups/{id}/role-mappings` expansion.
3. P2 — `kb_directory` does N+2 admin calls per candidate (user + groups); fine for a
   department's leads, add caching if a department grows large.
5. P3 — `test_kb_answer_cascade::test_faq_hit_answers_verbatim_without_llm` is flaky (random
   opener may omit the persona name); pin the opener or relax to `FAQ_OPENERS` membership.
4. P3 — `seed-local-users.py` resolves groups by top-level name only; a path-aware lookup
   would let `realm-export.json` carry `/kb/...` memberships directly.
