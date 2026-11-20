# platform-feedback 1c + 1d — senior review pass 1 (G8)

> Spec: `docs/specs/platform-feedback.html` (§Reviewer Log Pass 12) · Brief: `docs/_handoff/platform-feedback-1c.md`
> Worktree `tmp/wt-2168`, branch `feat/2168-feedback-lead-view`, uncommitted. Reviewed: `git diff` + untracked files.

**Verdict: APPROVED at code + unit-test level** — 0 P0, 0 P1, 1 P2 (fixed), 5 P3 (1 fixed, 4 listed).
Not mergeable until T-22 (PG lane on EKS + E2E through `ci-agentos.frt.vn`) runs — see "Not verified".

## Scope

| Task | Status | Evidence |
|---|---|---|
| T-18 `principal_pairs` + derived `feedback.view_domain` | ✅ code + unit (PG lane ❌ not run) | `authz_evaluator.py:67-79,118`; `permissions.py:139-140,355-356`; `test_feedback_lead_export.py:95-123` |
| T-19 migration, `store.create` domains, `Viewer.lead_domains`, `_load`, `list_domain`, audit | ✅ code + unit (PG lane ❌) | `migrations/platform_feedback.py:57-61`; `store.py:168-196,215-226,271-280,308-309`; `listing.py:117-128` |
| T-20 `GET /feedback/domain` + `require_viewer` + contract | ✅ code + unit (PG lane ❌) | `routes_feedback.py:102-136,205-220`; yaml `/feedback/domain` |
| T-21 FE tab "Của mảng", read-only modal, i18n, HDSD | ✅ code + vitest (E2E ❌) | `MyFeedback.tsx`, `FeedbackList.tsx`, `FeedbackDetailModal.tsx` |
| T-24 export route, shared formula guard, "Tổng hợp", audit, contract | ✅ code + unit (PG lane ❌) | `routes_feedback_export.py`, `feedback/export.py`, `cell_safety.py:31-34` |
| T-25 FE "Xuất Excel" + `exportFile` | ✅ code + vitest (E2E ❌) | `FeedbackExport.tsx`, `feedbackApi.ts:71-86`, `fileDownload.ts` |

## Security / authz (checked by reading code)

- Cross-tenant: `_load` non-triage adds `tenant_id = %s` with `viewer.tenant_id`, and refuses a viewer with no tenant (`store.py:220-225`); `list_domain` uses `filters(tenant_id=tenant)` and returns empty without tenant (`listing.py:121-127`). Red-on-revert covered by `test_load_lets_a_lead_read…` (SQL text) and `test_list_domain_filters_tenant…`.
- Other domain / empty domains: `reporter_domains && lead_domains` — `'{}' && x` is false in PG, so an empty-domain report is triage-only (OQ-13). Real-PG proof is in `test_feedback_domain_api.py` (not run).
- Writes: `add_reply` strips `lead_domains` before both `_load` calls (`store.py:308-309`, the in-transaction `_load` reuses the stripped viewer); `PATCH` stays `require_triage` (`routes_feedback.py:242-246`).
- Service principals: refused in `require_viewer`, `require_domain_lead`, `require_triage` (`_is_triager`).
- One scope source: `routes_feedback._domains` → `principal_pairs` for submit (all ranks) and read (`rank == "lead"`, gated on `feedback.view_domain`). `_parameterized_allow` now calls the same function.
- `require_viewer` widening: only adds `lead_domains` for callers with `feedback.view_domain`; triage path unchanged; reporter path SQL is equivalent when `lead_domains` is empty.
- Route order: `/domain` declared at `routes_feedback.py:203` before `/{feedback_id}` (:235); export router included first in `_v2_bootstrap.py:62-63` (static test). Both routers carry `_feature_gate`.

## Boundary table

| Contract | Yaml | Route | FE | Match |
|---|---|---|---|---|
| `list_feedback_domain` query | `status` (FeedbackStatus), `category` (FeedbackCategory), `cursor`, `limit` | same names, `limit` 1…200 | `listDomain({status, category, cursor, limit})` | ✅ (FE test compares names with generated `openapi.ts`) |
| `list_feedback_domain` 200 | `FeedbackPage` | `_page(...)` `{items,next_cursor,has_more}` of `serialize_summary` | `FeedbackPage` | ✅ |
| `export_feedback` query | `format` enum xlsx/csv default xlsx, `status`, `category`, `tenant_id` | same; bad format → 422 `FEEDBACK_INVALID` | `exportFile({format,status,category,tenant_id})`, `FEEDBACK_EXPORT_FORMATS` | ✅ |
| `export_feedback` 200 | binary xlsx / text/csv | `MEDIA_TYPES`, `Content-Disposition`, `no-store` | `call<Blob>` → `saveExportFile` | ✅ (filename rebuilt client-side, same `feedback-YYYYMMDD.<fmt>` rule) |
| 422 too large | `KbUnprocessable` + description `total`,`max_rows` | `{"detail":{"error","detail","total","max_rows"}}` | `formatApiError` reads `detail.detail` | ✅ (vitest) |
| `FeedbackSummary` | unchanged (`reporter_domains` not exposed) | `SUMMARY_COLUMNS` unchanged | `reporter_sub` column | ✅ |
| DB ↔ query | `reporter_domains TEXT[] NOT NULL DEFAULT '{}'` | `%s::text[]` params | — | ✅ (PG not run) |

## Findings

| # | Sev | Where | Finding | Fix |
|---|---|---|---|---|
| 1 | P2 | `FeedbackDetailModal.tsx` (`canReply`), `MyFeedback.tsx` | `canReply` = "is reporter" only: an AI-team member opening `/feedback/{id}` — the very link written in every export row — lost the reply form they had before 1c (backend `add_reply` still allows triage as `team`, `store.py:312-313`) and saw the wrong copy "người cùng mảng — chỉ xem". | **Fixed**: `viewerCanTriage` prop (`= caps.resolved && can("feedback.triage")`), `canReply = isReporter \|\| viewerCanTriage`; timeline label still uses `isReporter`. New vitest "team AI … vẫn trả lời được"; red when reverted (verified: 1 failed / 21 passed). |
| 2 | P3 | `routes_feedback.py:183-188` | `_domains(p)` (DB read of `user_domain_assignments`) evaluated on the event loop inside the async `create_feedback`. | **Fixed**: `domains = await asyncio.to_thread(_domains, p)`. |
| 3 | P3 | `routes_feedback_export.py:57` | Unfiltered export audit row gets `tenant_id=""` (head-office per `store.audit`). Acceptable; could use the actor's tenant. | Listed. |
| 4 | P3 | `routes_feedback_export.py:52` | 422 sentence says "tenant" while FE glossary uses "pháp nhân" (backend copy, shown verbatim). | Listed. |
| 5 | P3 | `MyFeedback.tsx` tablist | Tabs have roles/aria-selected/aria-controls but no Arrow-key roving focus (WAI-ARIA tabs pattern); Tab key works. | Listed. |
| 6 | P3 | `routes_feedback.py:110-114` | `_lead_domains` re-runs `authorize(feedback.view_domain)` after `require_domain_lead` already did (one extra evaluation per list call). | Listed. |

G4 must-answer: no special-case ifs; every changed file traces to T-18…T-25 (incl. `auditEventCatalogExtra.ts` for the two new audit events, `kbFaqApi.ts` for the shared download helper); no unconfirmed symbols (grep-checked `virtual_assignments`, `assigned_pairs`, `neutralize_cell`, `useCapabilitySet().username`); no second path (one scope fn, one read rule, one filter, one formula guard, one download helper). Sizes: `routes_feedback.py` 296/400, `routes_feedback_export.py` 69, `store.py` 403/500, `listing.py` 169, `export.py` 163, `permissions.py` 425/500, `MyFeedback.tsx` 126/300, `FeedbackDetailModal.tsx` ~110/300.

## Test results (verbatim, after fixes)

- `ruff check` (changed .py, excl. contracts) → `All checks passed!`
- `pytest --noconftest -o addopts='' -q services/tests/test_feedback_lead_export.py services/tests/test_report_delivery.py services/tests/test_artifact_streamer_encoding.py` → `56 passed, 1 warning in 7.21s`
- `pytest --noconftest … test_feedback_api.py test_feedback_domain_api.py test_platform_feedback_migration.py` → `23 passed, 1 warning, 97 errors in 0.70s` — all 97 errors are `fixture 'pg_store' not found` (80) / `fixture 'pg_conn' not found` (17), i.e. NOT RUN.
- `test_rbac_matrix.py`, `test_kb_unanswered_export.py`, `test_authz_evaluator.py` — import `services.api.app` → `SystemExit: AGENTOS_DB_URL must be set` — NOT RUN.
- contracts (temp index) → `[contracts/check] OK — contracts and generated clients are in sync.`
- `npm run check:fe` → exit 0 (`[fe-tokens] OK`, `[fe-i18n] … failures=0 OK`, tsc + e2e tsc + eslint clean)
- `npx vitest run src/pages/MyFeedback.test.tsx src/lib/feedbackApi.test.ts src/components/feedback src/components/kb/UnansweredTab.test.tsx` → `Test Files 11 passed (11) · Tests 220 passed (220)`

## Not verified

- `Chưa kiểm: pytest PG (test_feedback_domain_api, PG parts of test_feedback_api / test_feedback_store / test_platform_feedback_migration, test_rbac_matrix, test_authz_evaluator, test_kb_unanswered_export) + test_fresh_db_migrate_pg (migration twice) — tạm miễn G13 (local-overrides); máy dev không có kube context eks-agentos-dev; sẽ chạy ở chốt chặn trước MR (T-22).`
- `Chưa kiểm: E2E qua ingress ci-agentos.frt.vn với tài khoản *.lead, tài khoản mảng khác, team AI (tải xlsx qua BFF, 422 quá trần) — T-22.`
- `scripts/lint-guardrails.sh` not run on the diff (`--staged` needs a staged index; real index untouched by instruction).
- Security scan (G9) not run — required before commit.
