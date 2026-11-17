# platform-feedback 1c + 1d — Stage 1 (backend) done

> Brief: `docs/_handoff/platform-feedback-1c.md` · Spec: `docs/specs/platform-feedback.html`
> Deliverables: T-18, T-19, T-20, T-24 · Branch `feat/2168-feedback-lead-view` (worktree `tmp/wt-2168`) · nothing committed.

## Files changed (`git diff --stat` + new files)

```
 contracts/generated/python/openapi_models.py       |   2 +-
 contracts/generated/ts/openapi.ts                  | 136 ++++++++++++++++-
 contracts/openapi/agentos-core.yaml                | 108 +++++++++++++-
 docs/specs/platform-feedback.html                  |  41 ++++++   (orchestrator's 1c/1d text + §Tasks T-18/19/20/24 status)
 services/api/_v2_bootstrap.py                      |   4 +-
 services/api/authz_evaluator.py                    |  23 ++-
 services/api/permissions.py                        |  10 ++
 services/api/routes_feedback.py                    |  68 +++++++--
 services/api/routes_kb_unanswered.py               |  22 +--
 services/runtime/feedback/store.py                 | 161 +++++++--------------
 services/runtime/migrations/platform_feedback.py   |   8 +-
 services/runtime/report_delivery/cell_safety.py    |  18 ++-
 services/tests/test_feedback_api.py                |  10 +-
 services/tests/test_kb_unanswered_export.py        |   3 +-
 services/tests/test_platform_feedback_migration.py |  24 ++-
 services/tests/test_rbac_matrix.py                 |   4 +
 new: services/api/routes_feedback_export.py (69) · services/runtime/feedback/listing.py (169)
      services/runtime/feedback/export.py (163) · services/tests/test_feedback_lead_export.py (352, no PG)
      services/tests/test_feedback_domain_api.py (169, PG lane)
```

Sizes: `routes_feedback.py` 294/400 · `feedback/store.py` 403/500 (list/filter/cursor code moved to
`feedback/listing.py`; `store` re-exports every moved public name, so `fb_store.list_mine`,
`fb_store.SUMMARY_COLUMNS` … keep working) · `permissions.py` 425/500.

## What was built (one source each — ROOT invariants)

| Invariant | Where |
|---|---|
| Domain scope = ONE function | `authz_evaluator.principal_pairs(p)` (virtual_assignments ∪ assigned_pairs when tenant); `_parameterized_allow` calls it — no second scope code. Routes: `routes_feedback._domains(p)` (reporter, all ranks) / `_lead_domains(p)` (rank `lead`, only with `feedback.view_domain`). |
| `feedback.view_domain` default derived | `permissions._DOMAIN_LEAD_ROLES` = roles of `LEGACY_ROLE_MAP` with skill_type `lead` ∩ `VALID_ROLES` → `finance.tax_lead, hr.lead, legal.lead, ecommerce.lead, marketing.lead, ams.lead, kb.lead`. Not admin_floor, not open_to_all. |
| ONE read rule | `store._load`: own report OR (`tenant_id = viewer.tenant_id` AND `reporter_domains && lead_domains`). Used by `detail` + `attachment_row`. |
| Write doors ignore `lead_domains` | `add_reply` does `replace(viewer, lead_domains=frozenset())` before `_load` ⇒ lead reply on another's report = 404; `PATCH` stays `require_triage` (403). |
| ONE list filter | `listing.filters(status, category, tenant_id)` used by `list_triage`, `list_domain`, `export_rows`, `count_rows`. |
| ONE formula guard | `report_delivery/cell_safety.safe_text` (C0 strip + `neutralize_cell`); `routes_kb_unanswered._safe_text` is now that function (local `_FORMULA_TRIGGERS`/`_ILLEGAL` copy deleted); `renderers.py` already used `cell_safety`; feedback export uses `safe_text`. |
| Migration | `ALTER TABLE platform_feedback ADD COLUMN IF NOT EXISTS reporter_domains TEXT[] NOT NULL DEFAULT '{}'` in `platform_feedback.STATEMENTS` (no index, no backfill). |
| Audit | `feedback.viewed_by_domain_lead` (payload: feedback_id, action `detail`/`attachment`, lead_domains, attachment_id) when a non-triage viewer reads a report that is not theirs; `feedback.exported` (format, filters, row_count). |

## API contract added (tag `feedback`)

- `GET /feedback/domain` — operationId `list_feedback_domain`. Query: `status` (FeedbackStatus), `category`
  (FeedbackCategory), `cursor`, `limit` (1…200, default 50). 200 → existing `FeedbackPage` of `FeedbackSummary`.
  403 when caller lacks `feedback.view_domain`, is a service principal, or has no tenant. No lead domain ⇒ empty page
  (no query). Declared before `/{feedback_id}`.
- `GET /feedback/export` — operationId `export_feedback`. Query: `format` (`xlsx`|`csv`, default xlsx), `status`,
  `category`, `tenant_id`. 200 → binary (`application/vnd.openxmlformats-officedocument.spreadsheetml.sheet` |
  `text/csv; charset=utf-8` with BOM), `Content-Disposition: attachment; filename="feedback-YYYYMMDD.<fmt>"`,
  `Cache-Control: no-store`. 403 non-triage / service; 404 kill switch; 422 `FEEDBACK_INVALID` (bad format/filter);
  422 `FEEDBACK_EXPORT_TOO_LARGE` `{error, detail, total, max_rows}` when > 5000 rows (reads cap+1; `count(*)` only
  on that failure path to name the total). Columns: Mã · Tenant · Tạo lúc · Cập nhật lúc (Asia/Ho_Chi_Minh
  `YYYY-MM-DD HH:MM`) · Loại · Mức độ · Trạng thái · Mảng người báo · Người báo · Màn hình (`context->>'route'`) ·
  Mô tả (đã che) · Số tệp (active attachments) · Jira · Liên kết (`/feedback/{feedback_id}`). xlsx sheets
  "Báo cáo" + "Tổng hợp" (Tổng số; theo trạng thái / loại / mức độ / mảng (`(không có mảng)` for empty) / tenant /
  tuần ISO `YYYY-Www` — computed from the same rows).
- Router `routes_feedback_export` is registered in `_v2_bootstrap` BEFORE `routes_feedback` (else
  `/{feedback_id}` captures `/feedback/export`); same kill switch dependency.
- `get_feedback` / `create_feedback_reply` descriptions updated (lead read-only). No schema change.

## Exit gate (real output)

- `ruff check <17 changed/new py files>` → `All checks passed!`
- `bash scripts/lint-guardrails.sh --staged` (run with a temporary `GIT_INDEX_FILE` holding the change; real index
  untouched) → `PASSED WITH WARNINGS: 2 warning(s)` — both are the pre-existing `except Exception:` (re-raise) in
  `store.create` / `store.add_reply`; size budget PASS.
- `make contracts-gen` → `done — 3 languages generated from 1 contract set`; `make contracts-check` (temporary index
  with `contracts/` staged, since check.sh diffs worktree vs index) → `[contracts/check] OK — contracts and generated
  clients are in sync.` (toolchain symlinked from the main checkout for the run, removed afterwards).
- `PYTHONPATH=. .venv/bin/python -m pytest --noconftest -o addopts=''`:
  - `test_feedback_lead_export.py test_feedback_redaction_paths.py test_report_delivery.py test_artifact_streamer_encoding.py` → **97 passed**
  - `test_feedback_lead_export.py` alone → **22 passed** (new, no PG)
  - `test_feedback_api.py` → 14 passed (non-PG `TestGates`, +4 for `require_domain_lead`), 68 errors = `pg_store` fixture absent
  - `test_feedback_store.py` → 78 passed, 20 errors (PG) · `test_platform_feedback_migration.py` → 9 passed (+1 new), 17 errors (PG)
  - `test_authz_evaluator.py` → 9 passed, 9 failed — all 9 `SystemExit: AGENTOS_DB_URL must be set` (same 9/9 before my change, env)
  - `test_feedback_domain_api.py` → 12 errors (all PG)
- `DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh services/tests/test_feedback_api.py services/tests/test_feedback_store.py services/tests/test_platform_feedback_migration.py services/tests/test_authz_evaluator.py services/tests/test_rbac_matrix.py services/tests/test_feedback_domain_api.py services/tests/test_feedback_lead_export.py -o addopts='' -ra`
  → `✗ kube context eks-agentos-dev not found (KUBECONFIG=/Users/huyenduong/.kube/agentos-eks-dev.yaml)` — infra, not retried.

**Not run (need PG — EKS lane):** `test_feedback_domain_api.py` (12: reporter_domains frozen, lead list domain+tenant
filters, cursor/filters, non-lead/service 403, lead detail+file audited, outside domain/tenant 404, lead reply 404 /
patch 403, export csv/xlsx/cap/triage-only), the PG parts of `test_feedback_api.py` (incl. `/feedback/domain` +
`/feedback/export` in the anonymous-401 and kill-switch-404 parametrizations), `test_feedback_store.py`,
`test_platform_feedback_migration.py` (incl. new "DB created before 1c gains reporter_domains"), `test_rbac_matrix.py`
(new expected default), `test_authz_evaluator.py`, `test_kb_unanswered_export.py` (guard now shared), and
`test_fresh_db_migrate_pg.py` (migration twice). `Chưa kiểm: pytest PG + migration 2 lần — tạm miễn G13
(local-overrides), sẽ chạy ở chốt chặn trước commit/MR.`

## Red-on-revert evidence (`test_feedback_lead_export.py`, each mutation restored after)

| Fix reverted | Result |
|---|---|
| domain overlap `reporter_domains && …` removed from `list_domain` | 1 failed (`test_list_domain_filters_tenant_and_domain_overlap_in_sql`) |
| tenant filter removed from `list_domain` | 2 failed (`…filters_tenant_and_domain…`, `test_domain_route_lists_the_callers_lead_domains_in_their_tenant`) |
| `add_reply` no longer strips `lead_domains` | 1 failed (`test_a_lead_cannot_reply_to_a_report_of_their_domain`) |
| export cap check disabled | 1 failed (`test_export_over_the_cap_fails_loud_with_the_matched_count`) |
| formula guard bypassed in export `cell` | 2 failed (csv + xlsx tests) |
| empty-domains short-circuit removed | 1 failed (`test_list_domain_without_a_domain_never_queries`) |

Plus `test_parameterized_verdict_reads_principal_pairs` (red if `_parameterized_allow` stops calling
`principal_pairs`) and `test_export_router_is_registered_before_the_feedback_router` (static order check).

## Deviations / decisions

- **`reporter_domains` NOT added to serialized rows** (`FeedbackSummary`/`Feedback` unchanged,
  `additionalProperties: false`): AD-36 says "Không schema mới"; FE does not need it for R-21. The export carries it.
- Lead list query uses `listing.filters(... tenant_id=tenant)` + `reporter_domains && %s::text[]` (so the tenant
  predicate comes from the shared filter).
- Matched count on over-cap: one `count(*)` with the same filter, only on the failure path (R-22 asks for the
  count; AD-40's "no second query" is about the summary sheet, which is built from the read rows).
- Export cells keep raw codes (`bug`, `major`, `received`) — no second label vocabulary in the backend.
- `test_kb_unanswered_export.py` now imports `FORMULA_TRIGGERS` from `cell_safety` (the route no longer owns a copy).
- `_assert_defaults_valid` covers the derived tuple (⊆ VALID_ROLES by construction).

## Open risks / for stage 2 + final

- PG lane unverified (above) — must run on EKS before MR (T-22).
- FE: `services/ui-v2/src/lib/auditEventCatalog.ts` has labels for `feedback.created` / `status_changed` only; add
  `feedback.viewed_by_domain_lead` + `feedback.exported` (stage 2, with i18n).
- Portal link `/feedback/{feedback_id}` assumes FE resolves that path (today `/feedback` + modal) — stage 2 should
  route it or open the modal from the id.
- `kb.lead` (domain `kb`) gets `feedback.view_domain` by derivation; reports only carry `kb` when the reporter holds
  `kb.author`/`kb.lead` — consistent with R-19's list, flagging for B awareness.
- Not checked on CI: which real `*.lead` test accounts exist in realm `ain-dev` (spec §Verification note).
