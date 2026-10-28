# kb-doc-faq-lifecycle v2 — Stage S6b · KB/ETL suite back to green after T-13

> Spec `docs/specs/kb-doc-faq-lifecycle.html` v2 (R-25, D-17, D-21) · reads `kb-doc-faq-lifecycle-v2-stage-6-A-done.md`.
> Branch `feat/kb-doc-faq-lifecycle`, worktree `tmp/wt-kb-lifecycle`. **Not committed.** New files are `git add -N`.

## Result (PG :5434, mutex, `-n 0`)
`services/tests/test_kb*.py` + `services/tests/test_etl_v2_*.py` (212 files incl. the new `test_etl_v2_required.py`):

| Run | Result |
|---|---|
| S6-A (start) | 70 failed, 5683 passed, 5 skipped, 20 errors |
| S6b sweep 1 | 9 failed, 5865 passed, 5 skipped (8 more category cases outside S6-A's list, now fixed) |
| **S6b sweep 2 (final)** | **1 failed, 5873 passed, 5 skipped, 0 errors** (831 s) |

The one red is **pre-existing and order-dependent, not caused by this branch**:
`test_kb_settings_admin.py::TestFaqVariantSettings::test_put_variant_is_audited_and_read_by_the_generator`
(`opts.system_prompt == faq_gen_prompts.SYSTEM_PROMPT_B` fails at `:288`). It passes on its own. A bisect narrowed the polluter to
the 11 files `test_kb_golden_relational … test_kb_ingest_interrupted` (positions 107–117 of the sorted `test_kb*` list; none of them is
touched here). Run in that same order, the clean **`08ff800c` worktree fails the same way (`1 failed, 155 passed`)**; so does the
branch (`1 failed, 155 passed`). → for the orchestrator to ledger (probably shared FAQ-generator settings or a prompt cache
leaking from a golden/guard test). The bisect was capped at 11 files on the orchestrator's instruction, so the single polluting file is not named.
The baseline worktree was in the scratchpad and has been removed.

`ruff check` (every changed .py): All checks passed. `lint-guardrails.sh --staged` on a throwaway index holding the 20 changed
files: PASSED WITH WARNINGS. The 1 warning is the existing `except Exception:` at `etl_v2/engine.py:477` (metric + re-raise), not new.

## Files changed
| File | Change |
|---|---|
| `services/runtime/etl_v2/required.py` | **new** (113 LOC). Holds the generic "v3 requires a value v2 lacks" rule: `mark_required`, `affected_entities`, `excluded_at_source` |
| `services/runtime/etl_v2/spec.py` | `EntitySpec.required: Mapping[dst column, reason]`. `__post_init__` checks that each required column is written |
| `services/runtime/etl_v2/idmap.py` | `ResolveStats.excluded`, `IdMaps.excluded()`. `resolve_rows` marks rows missing a required value first. `assign_pk` is skipped when a batch has no live row left |
| `services/runtime/etl_v2/ref_resolve.py` | `_settle_hard`: a hard ref to a v2 row that a requirement skips ⇒ the row is skipped and counted under the referring column (checked before "dangling") |
| `services/runtime/etl_v2/engine.py` | `EntityResult.excluded_by_requirement` + assignment. `__all__` folded to stay ≤ 500 LOC (496) |
| `services/runtime/etl_v2/report.py` | JSON `skipped_v3_requirement` per entity. Markdown section "Warnings — rows skipped: v3 requires a value v2 does not hold" |
| `services/runtime/etl_v2/plan_knowledge_v2.py` | `kb_category` declares `required={"owner_department_slug": …}` |
| `services/runtime/etl_v2/source_sample_kb.py` | both synthetic v2 categories carry `owner_department_slug='hr'` |
| `services/tests/test_etl_v2_required.py` | **new**, 6 cases (below) |
| `services/tests/test_etl_v2_succession.py`, `test_etl_v2_idmap.py` | v2/v3 category fixture rows carry a department |
| `services/tests/_kb_doc_fixtures.py` | `DEPARTMENT='hr'`, new `own_department()`, `category()` (contract below) |
| `services/tests/test_kb_contact_routing.py` | `_own_category(department='hr')` default. Shared-row desk UPDATE also sets the department (`_SHARED_CONTACT`). The rename test passes a department |
| `services/tests/test_kb_unanswered_export.py`, `test_kb_message_dims.py` | inline category INSERT carries `'hr'` |
| `services/tests/test_kb_reset.py` | golden category INSERT carries `EVAL_DEPARTMENT` (D-17) |
| `services/tests/test_kb_conversation.py` | `_declare_general_contact` passes `owner_department_slug='hr'` |
| `services/tests/test_kb_categories.py` | capitalised-slug test pre-owns the slug (`own_department`) |
| `services/tests/test_kb_config_permission.py` | 2 tests: the category is pre-owned. "Same owner repost" now reposts `hr` (an unowned row cannot exist any more) |
| `services/tests/test_kb_faq_approval.py:507`, `test_kb_faq_governance.py:384` | `HR_GO_LE` → `GO_LE` (R-36) |
| `services/tests/test_kb_lifecycle_admin.py` | v2 setting keys (from `kb_lifecycle_v2.SEED_V2_SETTINGS`). The demo-seed test asserts that `kb_department_member` is absent (`to_regclass IS NULL`, R-53) |

No other file touched. Nothing under `services/api/routes_*`, `department_access.py` or migrations was edited.

## Fixture contract (how tests now create categories)
- **HTTP:** `_kb_doc_fixtures.category(client, slug=…, label=…, user=…, **extra)`. If `owner_department_slug` is not in `extra`, it first
  calls `own_department(slug, <user's chain>)`, standing in for the `kb.config` holder. That upserts the tenant row's owner (the shared row's owner if it has one,
  else `DEPARTMENT='hr'`) and never overwrites an existing owner. It then POSTs as `user`; the route keeps that owner because an omitted
  owner keeps the slug's current one, so no `kb.config` is needed. An explicit `owner_department_slug` is POSTed as given.
- **DB door / raw SQL:** pass `owner_department_slug` (`'hr'`, or `EVAL_DEPARTMENT` for the golden category).
- **Shared seed rows:** they have NULL departments (the CHECK is NOT VALID), but any UPDATE re-checks the row. A test that writes a shared row must
  set the department in the same statement.

## ETL behaviour (B: no KB data migration — KB wiped and re-uploaded)
- `kb_category.owner_department_slug` is carried from v2 when present and non-blank.
- NULL, blank, or a v2 table without the column ⇒ the category is **skipped and counted** (`"owner_department_slug (required)"`). Every row
  whose reference names it, transitively, is also skipped and counted under the referring column. That covers documents (`category_id`), their chunks,
  sections and FAQs (`document_id`/…), unanswered and messages (`category_id`), etc. No department is invented, no raw CHECK violation is raised,
  and the verdict stays PASS.
- One marker (`ref_resolve.DANGLING`) means the writer, the reconciliation and the verifier skip the same rows, so a skipped row is not a mismatch.
- Exclusion is computed **statelessly on the source**, batched per target entity. An incremental pass and check-mode maps therefore agree with the
  full write pass.
- Report: JSON `entities[].skipped_v3_requirement`, plus a Markdown warning section.
- Tests (`test_etl_v2_required.py`): plan declares the rule and its subtree · NULL and blank (parametrised): category + document (1) +
  chunks (2) + FAQ + unanswered + message skipped, reconcile OK, report warning, re-run no-op · source table without the column ⇒
  both categories skipped · dry run gives the same counts and writes nothing · department carried when present (`finance`).
  **Red-when-reverted, verified:** removing `required=` from the plan turns 5 of the 6 red (the 6th, carry-when-present, does not depend on the rule).

## For T-14 / orchestrator (not done here)
1. **422 `DEPARTMENT_REQUIRED` (T-14).** A POST without a department and without a pre-owned slug still gives a 500 (CHECK). These tests call
   `POST /kb/categories` and only pass because the slug is pre-owned. Revisit when T-14 moves category writes to `kb.config` and adds the 422:
   `test_kb_categories.py::TestCatalog::test_a_capitalised_slug_is_normalised_not_refused`, every caller of `_kb_doc_fixtures.category`
   (test_kb_categories, test_kb_documents_admin ×3, test_kb_response_projection), and
   `test_kb_config_permission.py::TestCategoryOwnerDepartment::{test_kb_admin_cannot_repoint_an_existing_category,
   test_kb_admin_keeps_label_and_contact_writes_and_same_owner_reposts}`. Once kb.admin loses category writes, the `category()` fixture
   needs a `kb.config` user in `fptshop`, and no seed user in that tenant has `kb.config` today.
2. **Shared seed categories have no department (P1, product path).** The ten `tenant_id IS NULL` rows have NULL `owner_department_slug`. Because the
   CHECK is NOT VALID, **any UPDATE of them** (setting a contact, re-ordering, archiving) is a 500 unless it also sets a department.
   `kb_reset` / the v2 migration count them (`categories_without_department`); a seed or migration decision is needed (S7-B/T-14 or the orchestrator).
3. `test_kb_lifecycle_admin.py::test_a_setting_override_is_what_the_daily_job_reads` unions the v2 keys into the expected `keys` because
   `_kb_lifecycle_admin_db.SETTING_KEYS` does not list them yet (validation is T-14's). When T-14 adds them, put the assertion back to
   `== set(settings["keys"])` (comment in the test says so).
4. Ledger (orchestrator): the pre-existing order-dependent red in `test_kb_settings_admin` (above). Also: ETL `--retire-missing` does not
   retire a row that an earlier pass migrated and that is later skipped by a requirement. This is an edge case with no KB migration planned (P3).
