# kb-doc-faq-lifecycle v2 — Stage S6 · Agent A · T-13 done (schema + vocab v2)

> Spec `docs/specs/kb-doc-faq-lifecycle.html` v2 (R-25, R-36, R-40, R-42, R-53 · D-17, D-18, D-19, D-22) ·
> ADR-0098 §5 · ADR-0097. Branch `feat/kb-doc-faq-lifecycle`, worktree `tmp/wt-kb-lifecycle`. **Not committed.**

## Location (rules §13.1)
Harness: **Governance** (kill switch, required department) + **Validation** (CHECK vocab) + **Context** (dictionary clean-up).
Template followed: `migrations/kb_doc_faq_lifecycle.py` (lock-free `schema_complete`, `_check`/`_in`, RLS shape,
`kb_job_run` one-shot marker) and `kb_harness_hardening` (replacement of a CHECK by definition probe).

## Files changed
| File | Change |
|---|---|
| `services/runtime/migrations/kb_lifecycle_v2.py` | **new** (390 LOC) — the v2 migration |
| `services/runtime/migrations/__init__.py` | import + call `_apply_kb_lifecycle_v2_postgres(conn)` right after `kb_doc_faq_lifecycle` (LAST). File is at the 500-LOC budget: two neighbouring comment lines folded inline (net 500) |
| `services/runtime/migrations/_kb_vocab.py` | vocab v2 (below); `HR_LEAD` comment fixed (R-53) |
| `services/runtime/migrations/kb_doc_faq_lifecycle.py` | `kb_department_member` removed from `_NEW_TABLES` **and its DDL no longer runs** (no DROP: an existing DB keeps the table, rules §5.3); `DEPARTMENT_MEMBER_ROLES` + unused `KB_LEVEL_ROLES` import removed. Spec §"Vị trí sửa" lists this file for T-13 |
| `services/tests/test_kb_lifecycle_v2_schema.py` | **new** — 22 test cases (12 parametrized CHECK refusals) |
| `services/tests/test_kb_doc_faq_lifecycle_schema.py` | settings assertion pinned to the v1 keys (v2 keys pinned in the new test); test category gets `owner_department_slug='hr'` (required now) |
| `services/tests/test_kb_v2_port_schema.py` | test categories get `owner_department_slug='hr'` |

## Names created (S7 agents depend on these)

### Tables (both RLS own-tenant, policy `<table>_tenant` on `app.tenant`)
`kb_chat_switch` — `tenant_id TEXT PK`, `state TEXT NOT NULL DEFAULT 'on'`, `message TEXT NOT NULL`, `contact TEXT NOT NULL DEFAULT ''`,
`reason TEXT`, `changed_by TEXT NOT NULL DEFAULT 'seed'`, `changed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`, `row_version BIGINT NOT NULL DEFAULT 1`.
CHECKs: `kb_chat_switch_state_chk` (on/off) · `kb_chat_switch_message_chk` (non-blank) · `kb_chat_switch_off_reason_chk`
(`state='off'` ⇒ non-blank `reason`) · `kb_chat_switch_reason_len_chk` (≤ 500) · `kb_chat_switch_row_version_chk` (≥ 1).

`kb_chat_switch_log` (append-only by convention; writer only INSERTs) — `id BIGSERIAL PK`, `tenant_id TEXT NOT NULL`, `action TEXT NOT NULL`,
`actor TEXT NOT NULL`, `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`, `reason TEXT`, `note TEXT`.
CHECKs: `kb_chat_switch_log_action_chk` (off/on/message) · `kb_chat_switch_log_actor_chk` (non-blank) ·
`kb_chat_switch_log_off_reason_chk` (`action='off'` ⇒ reason) · `kb_chat_switch_log_len_chk` (reason/note ≤ 500).
Index `idx_kb_chat_switch_log_recent (tenant_id, id DESC)` — for cursor pagination of `GET /kb/chat-switch/log`.

Seed: one row per `tenants.slug` with `state='on'`, `message = kb_lifecycle_v2.DEFAULT_PAUSE_MESSAGE`, `contact=''`
(`ON CONFLICT DO NOTHING` — a tenant's state is never reset). The probe counts tenants without a row, so a tenant created
later is seeded at the next boot; **T-15 still seeds at tenant creation** (spec D-18).

### CHECK changes
| Constraint | Now | How |
|---|---|---|
| `kb_faq_removal_code_chk` | `GO_LE` instead of `HR_GO_LE` | stored rows rewritten (`kb_faq.removal_code`, `kb_gate_log.reason_code`), CHECK re-created from its ONE writer's DDL (`kb_doc_faq_lifecycle._faq_ddl`) — `FINAL_CHECKS` writer unchanged |
| `kb_message_outcome_chk` | admits `paused` | re-created from its ONE writer's DDL (`kb_quality_wave2._message_ddl`) when the live definition lacks `paused` |
| `kb_category_owner_department_chk` | `owner_department_slug IS NOT NULL AND ~ '^[a-z0-9]+(-[a-z0-9]+)*$'`, **NOT VALID** | DROP + ADD in `kb_lifecycle_v2` (replaces wave3's permissive form); golden category `eval-faq-golden` → `owner_department_slug='eval'` |

### `kb_lifecycle_setting` keys (shared rows, `tenant_id NULL`; constants in `kb_lifecycle_v2`)
| department_slug | key | value |
|---|---|---|
| NULL | `faq_review_sla_business_days` (`SETTING_FAQ_REVIEW_SLA`) | `2` |
| NULL | `role_label_author` (`SETTING_ROLE_LABEL_AUTHOR`) | `"Nhân viên soạn"` |
| NULL | `role_label_lead` (`SETTING_ROLE_LABEL_LEAD`) | `"Trưởng bộ phận"` |
| `hr` | `role_label_author` | `"NV"` |
| `hr` | `role_label_lead` | `"HR Lead"` |
Resolution for readers: department row → `department_slug IS NULL` row.

### `_kb_vocab` (import from here, never re-spell)
`REMOVAL_LEAD_SINGLE = "GO_LE"` · `TURN_PAUSED = "paused"` (in `HARDENING_TURN_OUTCOMES`) ·
`CANCEL_BY_CODES = {1: "AUTHOR", 2: "LEAD"}` · `CANCEL_LEVEL_CODES = {1: "CAP_1", 2: "CAP_2"}` ·
`CHAT_SWITCH_ON="on"`, `CHAT_SWITCH_OFF="off"`, `CHAT_SWITCH_STATES`, `CHAT_SWITCH_LOG_MESSAGE="message"`, `CHAT_SWITCH_LOG_ACTIONS=("off","on","message")` ·
`EVAL_DEPARTMENT="eval"` · `EVAL_CATEGORY_SLUG="eval-faq-golden"` (== `kb_faq_golden_run.EVAL_PREFIX`, pinned by test).

### `kb_lifecycle_v2` public constants
`MIGRATION_JOB="migration.kb_lifecycle_v2"` · `LEGACY_REMOVAL_LEAD_SINGLE="HR_GO_LE"` (the ONLY runtime spelling) ·
`DEFAULT_PAUSE_MESSAGE` · `HR_DEPARTMENT="hr"` · `SEED_V2_SETTINGS` · `SYNONYM_SET_MAX=10` · `OVERRIDE_NOTE` ·
`AUDIT_SHORTHAND_REVIEW="kb.shorthand.review"` (same value as `kb_shorthand_store.AUDIT_REVIEW`).

### Dictionary clean-up (ADR-0098 §5) + printed counts
One-shot per DB (marker `kb_job_run.job='migration.kb_lifecycle_v2'`, `detail` JSON): tenant `kb_shorthand` rows with
`status='active'` whose `term` equals an ACTIVE shared row → `status='rejected'`, `note` += `OVERRIDE_NOTE`, one
`audit_events` row each (`actor=migration.kb_lifecycle_v2`, `event_type=kb.shorthand.review`). `detail` keys:
`settings`, `switch_rows`, `eval_category_assigned`, `faq_go_le`, `gate_log_go_le`, `outcome_chk`,
`shorthand_overrides_retired`, `categories_without_department` (excl. golden), `synonym_sets_over_max`.
Operator check: `SELECT detail FROM kb_job_run WHERE job='migration.kb_lifecycle_v2';`

## Tests (PG :5434, mutex, `-n 0`)
```
test_kb_lifecycle_v2_schema.py + test_kb_doc_faq_lifecycle_schema.py + test_kb_v2_port_schema.py
+ test_kb_turn_outcome.py + test_kb_lifecycle_admin.py + test_kb_faq_approval.py + test_kb_faq_governance.py
→ 4 failed, 191 passed in 39.58s   (the 4 = "Downstream reds" rows 1–4 below; all migration-schema tests green)
```
`ruff check` (changed .py): All checks passed. `lint-guardrails.sh --staged` (run on a throwaway index holding all 7 changed files): ALL CLEAN.
New/intent-to-add: `git add -N` done for the 2 new files.

### Wider sweep (all `services/tests/test_kb*.py` + 2 ETL files, 211 files)
`70 failed, 5683 passed, 5 skipped, 20 errors in 738.87s`. Same failing files on a **clean HEAD (`08ff800c`) worktree:
`352 passed`** ⇒ every red below is caused by this stage's spec-mandated changes (nothing pre-existing).
Re-run of just those 14 files on this branch: `57 failed, 275 passed, 20 errors`, grouped by cause (`--tb=line`):

| Cause | Tests | Files (count) |
|---|---|---|
| **R-25 / D-17** required `kb_category_owner_department_chk` — test fixtures / routes / ETL create a category without `owner_department_slug` (CheckViolation; via `/kb/categories` it surfaces as a 500 until T-14 adds the 422 `DEPARTMENT_REQUIRED`) | ~71 | `test_etl_v2_succession` (17), `test_kb_contact_routing` (12), `test_kb_reset` (11 errors), `test_etl_v2_idmap` (9), `test_kb_message_dims` (9 errors), `test_kb_unanswered_export` (5), `test_kb_conversation` (4), `test_kb_documents_admin` (3), `test_kb_config_permission` (2), `test_kb_response_projection` (1) |
| R-36 `GO_LE` rename | 2 | `test_kb_faq_approval`, `test_kb_faq_governance` |
| R-53 `kb_department_member` no longer created | 1 | `test_kb_lifecycle_admin` (demo-seed test) |
| new v2 setting keys listed by the admin route | 1 | `test_kb_lifecycle_admin` (setting override test) |

**⚠ For the orchestrator (P1, needs a decision before S7 closes):** the ETL v2→v3 path (`test_etl_v2_*`) imports v2
`kb_category` rows with a NULL department, which the new CHECK now refuses — on a DB that is ETL'd this is a production
path, not only a test fixture. Options: (a) ETL maps a department (e.g. from the v2 category owner) or skips/flags
categories without one (degrade-to-resolvable); (b) ETL is retired for KB (D-21 notes ETL v2→v3 closing). Not decided here.
Every other red is a test fixture that must pass `owner_department_slug` (owners: S7-B for categories/approval/admin/
documents/config, S7-E for unanswered/feedback reads, S7-C for conversation/message-dims, reset → orchestrator).

## Autonomous decisions
1. **Removal-code / outcome CHECK ownership kept** with their single writers (`FINAL_CHECKS` + `test_each_widened_check_has_exactly_one_writer` unchanged); v2 converges an old DB by DROP + re-running the writer's own DDL statement, never spelling the CHECK itself.
2. **`kb_department_member` no longer created** (not just un-probed): gap analysis R1/C9 says "Không còn". Existing DBs keep the table (no DROP).
3. **Default pause notice**: the requirement doc §10.4 wording was not available in the repo/workspace; seeded a neutral text (`DEFAULT_PAUSE_MESSAGE`) the admin edits on the Kill switch tab. → orchestrator/B: replace if HR's exact wording is wanted.
4. **Dictionary clean-up scope**: only ACTIVE tenant rows overriding an ACTIVE shared row (ADR-0098 §5 "đang ghi đè … đang dùng"). Tenant `proposed` rows on a shared term are left; T-16's store must refuse approving them (409 `SHARED_ENTRY_READONLY`).
5. **Kill-switch column names** not fixed by the spec (log "người, lúc"): `actor`, `created_at`; `reason` for off, `note` for on/message. Reason/note capped at 500 (the doc §6.3 cap reused from `kb_doc_faq_lifecycle.NOTE_MAX_CHARS`); the notice itself has no length cap (spec gives none). `state='off'` requires a reason at DB level (fail-loud last net for R-40 422).
6. `kb_gate_log.reason_code` has no CHECK — only its rows are rewritten.
7. Category CHECK replacement lives here (one replacement writer, like `kb_harness_hardening`); `kb_category_owner_department_chk` is not a `FINAL_CHECKS` vocab row.

## Downstream reds (files outside my list — NOT edited, for S7 owners)
| # | File:line | Why | Fix |
|---|---|---|---|
| 1 | `services/tests/test_kb_faq_approval.py:507` | asserts `removal_code == "HR_GO_LE"` | `"GO_LE"` (T-14 / S7-B) |
| 2 | `services/tests/test_kb_faq_governance.py:384` | expects `"HR_GO_LE"` | `"GO_LE"` (S7-B) |
| 3 | `services/tests/test_kb_lifecycle_admin.py:257` (`test_a_setting_override_is_what_the_daily_job_reads`) | exact key set of `GET /kb/admin/lifecycle-settings` now has the 3 v2 keys | add the v2 keys (S7-B) |
| 4 | `services/tests/test_kb_lifecycle_admin.py:305` | `SELECT count(*) FROM kb_department_member` — table no longer created on a fresh DB | assert `to_regclass('public.kb_department_member') IS NULL` instead (S7-B) |
| 5 | docstrings/text still saying `HR_GO_LE`: `services/runtime/knowledge/faq_delete.py:20`, `services/api/routes_kb_faq_lifecycle.py:58,91`, `contracts/openapi/agentos-core.yaml:5358,12675`, `services/ui-v2/src/lib/kbFaqTypes.ts:64`, `kbFaqLabels.ts:117`, `kbFaqApi.ts:164`, `components/kb/FaqRemoveDialog.tsx:3,63`, tests `kbLabels.test.ts:200`, `kbFaqApi.test.ts:85-89`, `FaqTab.test.tsx:86`, `e2e/kb-lifecycle.spec.ts:280-290` | R-36 grep rule | S7-B (python text) · S8-F (contracts + lib) · S9/S10 (components, e2e) |
| 6 | Any code/test creating a `kb_category` without `owner_department_slug` now hits the CHECK (see sweep above). `ai/eval/kb_faq_golden_run.py:132` POSTs the golden category — must send `owner_department_slug: "eval"` (S7-C/T-15); the category route must 422 `DEPARTMENT_REQUIRED` before the DB CHECK (S7-B/T-14) | R-25 / D-17 |  |
| 7 | `migrations/_schema_assert.py` `REQUIRED_TABLES` does not list `kb_chat_switch*` | optional canary | orchestrator decides |
| 8 | Contracts: `kb_message.outcome` enum / removal-code enum need `paused` / `GO_LE` | S8-F (T-18) |  |
