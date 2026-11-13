# kb-doc-faq-lifecycle v2 — Stage S12: senior review + self-patch loop (T-27 part) done

> Spec `docs/specs/kb-doc-faq-lifecycle.html` v2 (R-25…R-53, D-16…D-25, T-13…T-27) · rules §8.2–§8.8 ·
> 2026-10-28. Worktree `tmp/wt-kb-lifecycle` (branch `feat/kb-doc-faq-lifecycle`). Scope reviewed = full
> diff vs merge-base `c8b66475` (v1 `08ff800c` already reviewed — focus v2 uncommitted work, 450 files).
> **Not committed; the real git index was not touched** (guardrails ran on a throwaway index copy).

## 0. How the review ran

- Reviewer = this agent (senior architect). Three read-only sub-reviewers in parallel, one slice each
  (backend runtime · API ↔ OpenAPI ↔ generated ↔ FE boundary · FE components), every finding then
  re-verified by reading the code before patching. Mechanical gates over the whole diff: size budgets,
  palette, raw fetch, raw env reads, bare `except`, `lint-guardrails.sh --staged` (throwaway index),
  `make contracts-check`-equivalent, ruff, secret-scan.
- Every patched finding has a test that is **red with the fix reverted** (mutation runs listed in §2).

## 1. Findings + actions

### Pass 5 — 2026-10-28 (S12 review, round 1)

| Sev | file:line | finding | action |
|---|---|---|---|
| **P1** | `services/api/routes_kb_admin.py` `upload_document` · `routes_kb_doc_link.py` `create_from_link` (OQ-S11-1) | `POST /kb/documents` (and `/link`) as `platform.admin` with no level in the department → 200, document created. R-4 / D-15: admin views + configures only. | New single gate `_kb_upload_rules.assert_upload_department` (re-exported `kbup.`) → `department_access.scope_roles` (canonical), called by BOTH doors **before** the object is stored / the link fetched: 403 `ADMIN_READ_ONLY`; nothing stored, no job, no workflow. |
| **P1** | same doors (OQ-S11-2) | A Cấp 1 of `hr` could upload into a `finance-accounting` category (then could not act on it). | Same gate ⇒ 403 `FORBIDDEN_DEPARTMENT`. FE: `kbDocLabels.uploadableCategories(categories, me)` — upload picker lists only categories whose `owner_department_slug` is a department in `GET /kb/me/permissions` (token claims, ADR-0097; unknown ⇒ empty, fail-closed); wired in `DocumentsTab`. `KbCategory` type gains the `owner_department_slug` / `owner_contact` the contract already returns. |
| **P1** | same doors (D-17) | Upload without a category still accepted → row with no department, nobody may ever act on it. | Same gate ⇒ 403 `DEPARTMENT_REQUIRED` (v1 test `test_upload_without_a_category_still_works` flipped to `…_is_refused`). |
| **P1** | `services/runtime/knowledge/chain_shape.py` `_check` (+ `routes_kb_approval.py` POST/PATCH stages) | R-27 "shape fixed" only compared `role` / `sod_mode` / `status`: a `kb.config` PATCH `{"ord": 5}` put Cấp 2 before Cấp 1; `granularity` / `can_edit` also changeable. | Shape = `role, sod_mode, status, ord, granularity, can_edit`; only fields the request EXPLICITLY sends are compared (`chain_shape.shape_changes(body)` via `model_fields_set`) so a label-only re-post still passes. |
| **P2** | `services/runtime/knowledge/faq_store.py` `list_faq` (queue read) vs `department_access.pending_counts` | Badge left out in-chain FAQ without department (R-25) but the queue (`pending_for_stage`) still listed them to every department → count lower than rows, and "work" nobody may do. `read_scope` docstring claimed the badge used the unknown-visible convention. | Queue read (`pending=True`) leaves unknown-department rows out, like the badge; read lists (OQ-15) unchanged; admin (all departments) still sees them. Docstrings of `list_faq` + `read_scope` corrected. |
| **P2** | `services/ui-v2/src/components/kb/DocumentUploadForm.tsx` | v1 two-step category: after ingest the form re-`PATCH`ed `category_id` (redundant since S11 F-3 writes it at creation; a stale second write path + spurious error copy). | Step 2 removed (`assignCategory`, `pendingCategory`, `categoryError`, `DocumentIngestOutcome.categoryError`). Test now asserts NO `patchDocument`. |
| **P2** | `FaqFilters.tsx` (v2) · `DocumentFilters.tsx` (v1) | Hand-rolled search debounce captured the filters of the keystroke; changing another filter within 300 ms was reverted by the timer (`eslint-disable exhaustive-deps`). | Shared `kbDebounce.useDebouncedCommit` (latest-commit ref, built on existing `useDebouncedValue`); both suppressions removed. |
| **P2** | `services/ui-v2/src/components/kb/useKbChat.ts:173` | Paused turn (no `message_id`) cleared only when the transcript COUNT grew — newest page has a fixed size, so on a full page the notice showed twice. | Clear when the last transcript message has a different id than at send time (+ same tier). |
| **P2** | `FaqTab.tsx` (500-row cap, `kbFaqFilters.FAQ_PAGE_LIMIT`) | Counts / groups silently incomplete above 500 FAQ (server-side filters = TD-2174). | Screen now says so (`faq-list-capped` note) — no silent-wrong; TD-2174 annotated. Guides updated. |
| **P2** | `chain_shape.py`, `doc_lifecycle_rules.py`, `_kb_upload_rules.py`, 3 new tests (untracked) | Tracked code imports untracked modules — a partial `git add` ships an `ImportError`. | **Orchestrator**: `git add -A` the untracked set at commit (listed by `git status --short`); not changed here (index untouched). |
| P3 | `services/runtime/knowledge/kb_chat_switch.py` `_store` | Two concurrent first writes on an unseeded tenant: loser's INSERT hit the PK ⇒ 500. | `INSERT … ON CONFLICT (tenant_id) DO NOTHING`; rowcount 0 ⇒ `StaleVersion` (409). |
| P3 | `services/runtime/ai/eval/kb_golden_switch.py:18` | `STATE_ON = "on"` duplicated `_kb_vocab.CHAT_SWITCH_ON`. | Imports the vocab constant. |
| P3 | `services/api/routes_kb_synonym_sets.py` | 422 / 404 envelopes without `message_vi` (FE `DictionaryErrorNote` fell back to a generic text). | `message_vi` on every refusal of the router. (`INVALID_CURSOR` of chat-switch log = existing TD-2172.) |
| P3 | `src/components/kb/DictionaryTestKit.tsx` | Test-only helper (imports `vitest`) under `src/components`. | Moved to `src/test/dictionaryTestKit.tsx`. |
| P3 | `src/pages/KbAdmin.tsx` | `useQuery as useWorklistQuery` + identity `select`. | Plain `useQuery`. |
| P3 | `src/lib/kbShorthandApi.ts`, `kbShorthandTypes.ts` (S9/S10 leftovers) | Unused `SHORTHAND_KINDS`, `shorthandKindLabel`, `KIND_LABELS`, `KbShorthandRow` (grep: no reference in `src` / `e2e`). | Removed. `kbLabels.ts` = 488 ≤ 500 — OK. |
| P3 | `src/lib/kbFeedbackApi.ts:6` | Comment pointed at deleted `kbSourceApi`. | Reworded. |
| P3 | `QualityTab` / `UnansweredTab` | FE infers "all departments" from `kb.config`; server decides from `platform.admin`. | **TD-2181** (needs a read-scope field in the API). |
| P3 | admin screens | "bạn" (v1 copy) mixed with "anh chị" (v2). | **TD-2182**. |

S11 handoff §8 proposals → ledger: **TD-2177** (pre-v2 synonym sets < 2 active members not reported by the
migration), **TD-2178** (chat-quality reds kb #3/#4, W2-C4 pre-existing; W2-C1 unproven on baseline),
**TD-2179** (`GET /kb/faq/{id}` lacks `review_state`), **TD-2180** (`host-reranker` down during golden).
TD-2176 item 1 marked done (category on the job + FE step-2 PATCH removed); TD-2174 annotated.

### Pass 6 — 2026-10-28 (S12 re-review of the patched diff)

Re-read every S12 hunk + the three sub-review areas against the patched tree, and ran the broad gate,
FE gate and e2e (§2, §3). New in this pass:

| Sev | file:line | finding | action |
|---|---|---|---|
| P1 (e2e) | `services/ui-v2/e2e/kb-admin-wave-4.spec.ts` W4-C3 | After the R-4 picker filter, the manual-pick fallback chose "Công tác phí" (not a category of `finance.lead`'s department) ⇒ `selectOption` timeout. Product behaviour correct; test assumption wrong. | Picks `KB_CATEGORY.finance` by id (`categoryIdBySlug`). Green ×2. |
| P2 (test) | `services/tests/test_kb_chat_switch.py` race test | Hand-built unseeded state had an empty notice ⇒ DB CHECK, not the race. | Uses the module's own `_unseeded()` shape; red with the ON CONFLICT fix reverted. |
| P3 (docs) | `contracts/openapi/agentos-core.yaml` `POST /kb/documents` · `/link` | Description still said "category echoed but NOT applied — PATCH later" (pre-F-3) and did not list the new 403s. | Re-worded; `make contracts-gen` (only the TS doc-comment changed). |
| P3 (lint) | `useKbChat.ts` `send` deps | `react-hooks/exhaustive-deps` warning after the id fix (`check:fe` red). | `lastMessageId` derived once and used as the dep. |

Final re-review: **0 actionable P0–P3** left in scope. Out-of-scope / product-follow-up items are ledgered
(TD-2177 … TD-2182). Verdict: **SẴN SÀNG** for the orchestrator's commit step (§9).

## 2. Tests (real numbers)

Backend — PG `:5434` only, `-n 0`, under the `/private/tmp/claude-501/pg5434-lock` mutex:

| run | files | result |
|---|---|---|
| upload doors (round 1) | 7 files (`test_kb_lifecycle_v2_documents`, `_doc_link`, `upload_bounded_read`, `_documents_admin`, `_routes`, `_ocr_wiring`, `_categories`) | **187 passed** |
| chain shape / queue | 6 files (`_lifecycle_v2_rules`, `_approval_chain_category`, `_approval_release_paging`, `_faq_routes`, `_faq_approval`, `_lifecycle_reads`) | **165 passed** |
| **broad gate** | 234 files (`test_kb*.py` + `test_etl_v2_*.py` + `test_upload_bounded_read.py`) | **6061 passed, 5 skipped, 2 failed** in 16 min: (1) `test_kb_chat_switch::test_a_lost_first_write_race…` — my new test (fixture bug, fixed, below); (2) `test_kb_settings_admin::…test_put_variant_is_audited…` = **TD-2164** (order-dependent, pre-existing; passes in isolation) |
| after the test fix | `test_kb_chat_switch` + `_channels` + `test_kb_settings_admin` | **76 passed** |

Red-when-reverted (mutation) runs: upload gate removed from both doors ⇒ 5 tests red (v2 documents ×3,
doc_link ×1, categories ×1); `ord`/`can_edit` checks removed + queue `pending` guard removed ⇒ 3 red;
ON CONFLICT removed ⇒ race test red; FE: picker filter removed ⇒ `DocumentsTab` R-4 test red; count-based
paused clearing ⇒ `KbChat.paused` new test red. All files restored and re-verified.

FE (`services/ui-v2`): `npx tsc --noEmit -p .` clean · `npm run check:fe` **exit 0** (lint + tokens + ts +
e2e ts) · `npx vitest run src` **187 files / 1753 passed** (+7 vs S11) · after the last hook-deps edit
`vitest src/pages src/components/kb` 68 files / 662 passed.

Static: `ruff check` (18 touched py) clean · `scripts/secret-scan.sh` on all 46 touched files **BLOCK=0
WARN=0** · `lint-guardrails.sh --staged` (throwaway index, all 450 files) **PASSED WITH 1 WARNING** (the
existing meter-and-re-raise `except Exception` at `etl_v2/engine.py:477`, not in the diff) · contracts:
regenerated output identical to the working copy before regen (equivalent of `make contracts-check`, whose
`git diff` form cannot pass on uncommitted work); after the yaml doc fix only `openapi.ts` doc-comments moved.

## 3. E2E on kind (through the ingress)

`./scripts/deploy-fast.sh api worker ui-v2` (kube `kind-agentos`, lock `/private/tmp/claude-501/kind-agentos-lock`
held then released) ⇒ exit 0; pods Running 0 restarts; `/api/healthz` 200; `POST /api/kb/documents`
without token 401; init `migrate-db` ⇒ `migrate: OK — schema up to date` (idempotent re-run).

| lane | run A | run B | run C | logs `tmp/e2e-local/…` |
|---|---|---|---|---|
| kb_lifecycle | **PASS 28/28** | **PASS 28/28** | — | `20261028-100523-72719`, `20261028-100715-77056` |
| kb_uat | — | **PASS 14/14** | — | `20261028-100715-77056` (S11 ×2 on the same lane code) |
| kb_admin | 29/32 (W4-C3 ✘ test assumption, fixed) | **30/32** | **30/32** | `…100715…`, `20261028-101535-80805`, `20261028-102015-82751` |
| kb | 13/15 | — | — | `…100715…` |

Remaining reds = the pre-existing chat-quality set of S11, identical: W2-C1, W2-C4 (kb_admin), #3, #4 (kb)
⇒ **TD-2178**. kb_lifecycle now has 28 tests: new "R-4 · Cấp 1 chỉ tải vào danh mục phòng mình" (picker
has the HR option and no finance option; API upload into finance ⇒ 403 `FORBIDDEN_DEPARTMENT`; no
document) and the D-15 test asserts admin upload ⇒ 403 `ADMIN_READ_ONLY`, no document "G" (FAQ-write 403
for admin stays covered by pytest — the admin's tenant has no Cấp 1 on kind to create one).

End state: `AGENTOS_DEV_AUTH=0` on api + worker ConfigMaps; `kb_chat_switch` = `on` for fptshop, frt,
long_chau, tool_calc_lane (read in the api pod); no `tenant-*` test rows. Not run here: golden (no answer
path change), `kb_reset.py --apply` (orchestrator).

## 4. Scope (T-13 … T-26)

| Task | Status | Evidence |
|---|---|---|
| T-13 schema + vocab v2 | ✅ | `kb_lifecycle_v2` idempotent (migrate-db init `migrate: OK — schema up to date` after S12 redeploy); `test_kb_lifecycle_v2_schema` green |
| T-14 rules + permissions + old doors removed | ✅ | + S12: upload doors now under `department_access` (R-4/D-15/D-17), chain shape incl. ord/granularity/can_edit (R-27); `test_kb_lifecycle_v2_documents` / `_rules` |
| T-15 kill switch backend | ✅ | + first-write race 409; `test_kb_chat_switch` (+1), channels test |
| T-16 dictionary v2 backend | ✅ | envelopes now carry `message_vi`; `test_kb_shorthand_v2` |
| T-17 read-tab department scope | ✅ | queue/badge consistency fixed; FE inference gap = TD-2181 (P3) |
| T-18 contracts + typed clients | ✅ | regen identical to working copy (contracts-check equivalent on throwaway index); boundary table §5 |
| T-19 Portal Văn bản | ✅ | + upload picker by department, step-2 PATCH removed; vitest + e2e R-4 |
| T-20 Portal FAQ | ✅ | + debounce fix, 500-cap note |
| T-21 Portal Từ điển | ✅ | leftovers removed |
| T-22 Portal kill switch | ✅ | + paused-turn de-dup by id |
| T-23 Portal read tabs + Cấu hình | ✅ | (TD-2181 P3 open) |
| T-24 Portal 9-tab shell | ✅ | worklist query simplified |
| T-25 E2E on kind | ✅ | §3 |
| T-26 golden | ✅ (S11) | not re-run: S12 touched no answer-path code (kill-switch first-write race only, admin write path) |

## 5. Boundary table (verified field-by-field by the boundary sub-review; S12 deltas re-checked)

| contract | BE | yaml | FE | status |
|---|---|---|---|---|
| `POST /kb/documents` / `/kb/documents/link` 403 `{error: ADMIN_READ_ONLY\|FORBIDDEN_DEPARTMENT\|DEPARTMENT_REQUIRED, department, detail, message_vi}` | `assert_upload_department` | 403 documented on KB doors (shared envelope) | `uploadErrorMessage` 403 ⇒ `faqErrorMessage` (reads `message_vi`) | OK |
| `GET /kb/categories` `owner_department_slug` | `_kb_categories_db` select | required, nullable | `KbCategory.owner_department_slug?` (new), `KbCategoryWithOwner` | OK |
| `GET /kb/me/permissions` `departments[{department, level}]` | `department_access.my_permissions` | KbMyPermissions | `KbMyPermissions` → `uploadableCategories` | OK |
| `POST/PATCH /kb/approval/stages` 409 `CHAIN_FIXED` | `chain_shape` | documented | `ApprovalStagesTab` | OK |
| synonym-sets 404/422 `message_vi` | `routes_kb_synonym_sets` | error envelope | `DictionaryErrorNote` | OK |
| all other v2 endpoints (chat-switch ×6, duplicate-check, synonym-sets ×7, gate-log origin, FAQ cancel/removal fields, warnings `faq_over_sla`, lifecycle settings, quality `excluded_departments`, feedback `answer_source`, unanswered, worklist quarantine, `processing_warning`, `QMS_UNREADABLE`, `SOURCE_SYNC_DISABLED`) | — | — | — | OK (sub-review table, 0 mismatch) |

## 6. Tech freshness

`git diff c8b66475 -- '**/package.json' '**/requirements*.txt' '**/pyproject.toml'` ⇒ empty: no new or bumped
dependency in v2/S12. S12 uses only existing APIs (FastAPI `HTTPException`, pydantic v2 `model_fields_set`,
psycopg `ON CONFLICT`, React `useRef`/`useEffect`, TanStack Query `useQuery`).

## 7. §8.2.5 questions

(a) symptom patch / special-case list? **No** — the upload refusal is the generic department gate applied to
the two doors that skipped it; the chain guard compares a field list, not a case. (b) untraceable code? **No** —
every S12 change maps to R-4/D-15/D-17/R-27/R-25/R-40/R-50 or a §6 rule. (c) unconfirmed symbols? **No** —
`Principal.kb_claims`, `department_access.scope_roles/owner_department`, `Stage.ord/granularity/can_edit`,
`kb_chat_switch` PK, `KbMessage.id` grep-confirmed. (d) off the canonical path? **No** — one gate
(`department_access`), one debounce module, typed clients only.

## 8. Files changed in S12

App: `services/api/_kb_upload_rules.py` (new gate `assert_upload_department`), `services/api/_kb_upload.py`
(re-export), `services/api/routes_kb_admin.py` (399/400), `services/api/routes_kb_doc_link.py`,
`services/api/routes_kb_approval.py`, `services/api/routes_kb_synonym_sets.py`,
`services/runtime/knowledge/chain_shape.py`, `services/runtime/knowledge/faq_store.py`,
`services/runtime/knowledge/read_scope.py` (doc), `services/runtime/knowledge/kb_chat_switch.py`,
`services/runtime/ai/eval/kb_golden_switch.py`, `contracts/openapi/agentos-core.yaml` +
`contracts/generated/ts/openapi.ts` (doc-comments).
FE: `src/lib/{kbDocLabels,kbDocTypes,kbDebounce,kbShorthandApi,kbShorthandTypes,kbFeedbackApi}.ts`,
`src/components/kb/{DocumentsTab,DocumentUploadForm,DocumentIngestOutcome,FaqFilters,DocumentFilters,FaqTab}.tsx`,
`src/components/kb/useKbChat.ts`, `src/pages/KbAdmin.tsx`, `src/test/dictionaryTestKit.tsx` (moved from
`src/components/kb/DictionaryTestKit.tsx`).
Tests: `services/tests/{_kb_doc_fixtures,test_kb_categories,test_kb_routes,test_kb_doc_link,test_kb_lifecycle_v2_documents,test_kb_lifecycle_v2_rules,test_kb_chat_switch}.py`;
vitest `kbDocLabels.test.ts`, `kbDebounce.test.ts`, `DocumentsTab.test.tsx`, `DocumentUploadForm.test.tsx`,
`FaqTab.test.tsx`, `KbChat.paused.test.tsx`, `DictionaryTab{,.wave4}.test.tsx` (import path); e2e
`kb-lifecycle.spec.ts`, `kb-admin-wave-4.spec.ts`.
Docs: `docs/specs/kb-doc-faq-lifecycle.html` (v2 Autonomous Decisions +3, Reviewer Log Pass 5–6),
`docs/techdebt/TECHDEBT.md` (TD-2177…2182; TD-2174/2176 updated), `docs/guide/user-guide.html` +
`agentops-user-guide.html` (upload category rule, 500-FAQ note), this handoff.
Untracked files the commit must include: see `git status --short` (`??`), incl. `chain_shape.py`,
`doc_lifecycle_rules.py`, `_kb_upload_rules.py`, `src/test/dictionaryTestKit.tsx`.

## 9. Open questions for B

None that block. (Product decisions taken under the approved spec are recorded in §Design "v2 Autonomous
Decisions": admin/cross-department upload refused, no-category upload refused, chain shape incl. order.)
Orchestrator: commit must include the untracked files (`git status --short` `??` set), and run
`kb_reset.py --apply` only if B still wants the local wipe (S11 §2).
