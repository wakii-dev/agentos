# kb-doc-faq-lifecycle — Stage 3 / agent G done (T-7: M1–M9 + thresholds + counter)

> Spec `docs/specs/kb-doc-faq-lifecycle.html` (not edited) · 2026-10-27 · no commit.
> **Exit gate: PASS for G's scope.** Own suites 36/36. Every test file that imports
> `knowledge/metrics.py` (16 files) is green; `test_kb_openapi_route_coverage` ×2 is red
> because of routes added on this branch, mine included (owner: T-8 / S3-H, see below).

## Files
| File | LOC | Change |
|---|---|---|
| `services/runtime/knowledge/faq_quality_metrics.py` | 273 | stub implemented, contract signatures kept (+ optional `departments` kwarg); `documents()`, `week_window()`, `ratio()`, `record_decision()` |
| `services/runtime/knowledge/faq_quality_sql.py` (NEW) | 195 | all SQL (parameterised, read-only); split out to keep the module under budget |
| `services/api/routes_kb_quality.py` | 131 | 3 GET routes on the existing stub router (already mounted via `routes_kb_faq_lifecycle`) |
| `services/runtime/knowledge/metrics.py` | 498 (+6) | `FAQ_DECISION_TOTAL` = `agentos_kb_faq_decision_total{level,decision,reason_code,origin_kind}`; nothing else touched |
| `services/tests/test_kb_faq_quality_metrics.py` (NEW) | 338 | 20 tests — dataset, every metric, exclusions, slicing, counter |
| `services/tests/test_kb_faq_quality_metrics_api.py` (NEW) | 210 | 16 tests — thresholds, API, department scoping |

## Formulas as implemented (SQL level, `faq_quality_sql._DECIDED`)
CTE `decided` = `kb_faq` of the tenant with `first_decided_at IS NOT NULL AND first_decision IS NOT NULL` and
`first_decided_at ∈ [since, until)`, joined `kb_document → kb_category.owner_department_slug`; filters `dept`,
`depts` (visible set; rows of a category with no owner stay visible), `source_kind`. Per row:
`is_ai = origin_kind IN ('AI','LEAD')`; `counts_for_ai` = `kb_cancel_reason` of the code (tenant row wins over shared, unknown ⇒ true);
`level1_approved` = a `kb_gate_log` row `subject_kind='faq', decision='stage_approved'` with `created_at <= first_decided_at`;
`edited` = `cancel_edited_before` on a cancel, else EXISTS a `kb_faq_revision` with `created_at <= first_decided_at` whose
(question, answer) differs from the oldest revision (the AI original; the release itself snapshots what it releases).
CTE `ai` = `decided` ∧ `is_ai` ∧ model/prompt filters (only AI rows are sliced by model/prompt). CTE `scope` = `ai` minus cancels with `counts_for_ai=false`.

| Metric | Numerator (over `scope`) | Denominator |
|---|---|---|
| M1 | cancelled | decided |
| M2 | `cancel_by_level=1` | `cancel_by_level=1` OR `level1_approved` |
| M3 | `cancel_by_level=2 ∧ cancel_stage=2` | that OR (published ∧ `level1_approved`) |
| M3a | M3 split by `edited` (original / edited) — numerator AND denominator split | |
| M4 | `cancel_by_level=2 ∧ cancel_stage=1` | that OR (published ∧ NOT `level1_approved`) — level 2 released at Mở (skip-ahead) |
| M5 | published ∧ NOT edited | decided |
| M6 | published ∧ edited | published |
| M7 | per code over **`ai`** (excluded codes included), share = n / all AI cancels | |
| M8 | per document: cancelled / decided over `scope` (`documents()`; `compute()` returns count + top 20) | |
| M9 | `decided` (all origins) published ∧ origin MANUAL_* / all published — overall and per document; NOT sliced by model/prompt | |

Also returned: `excluded.cancel_codes` {code: n}, `excluded.removed_before_decision` (AI rows with `removal_code` and no first decision, window on `created_at`), `flagged_manual_review` (KHAC: count + ids, counted in the metrics), `gate_overridden` {ai, all} (R-10b: counted apart, still inside the metrics). `value` = None when denominator 0.

## Thresholds (`check_thresholds(conn, tenant, *, period, today, departments=None)`)
Rows: active `kb_quality_threshold` of the period, tenant row wins over shared per (department, metric). NULL department = whole tenant (or the visible set).
- `week`: window `[today−7d, today)` at local midnight of `kb_lifecycle_setting.daily_job_timezone` (UTC if unset). Breach = value > max_ratio ∧ sample ≥ min_count; sample = decided (M1, M3 — §11.3 "≥50 FAQ đã có quyết định"), manual adds (M9), AI cancels (REASON_SHARE: one item per code above the share), own denominator (M2/M4/M5/M6).
- `document`: whole history up to end of `today`; M8 sample = decided per doc, M9 sample = manual adds per doc.
- Items: `{"kind": "breach", metric, period, department, max_ratio, min_count, numerator, denominator, value, sample, scope{since,until | document_id,title,display_code,department}, reason_code?}`; `{"kind": "not_configured", metric, period}` for a seeded (metric, period) with no active row (never invented); `{"kind": "not_supported", …}` (e.g. M2 per document, M3a, M7). **T-6 (agent F) must notify on `kind == "breach"` only.**

## API (kb.read; registered without `/api`)
| Route | Query | 200 |
|---|---|---|
| GET `/kb/quality/metrics` | since, until (ISO; default last 30 days), model_version, prompt_version, source_kind (TEXT/OCR), department (slug) | `compute()` dict (`filters, decided, cancelled, published, M1…M9, M3a, M7{total,reasons[]}, M8{documents,top[]}, excluded, flagged_manual_review, gate_overridden`) |
| GET `/kb/quality/metrics/documents` | same + limit (1–500, 50), offset, min_decided | `{total, items[{document_id,title,display_code,department,M8,M9}], limit, offset}` worst M8 first |
| GET `/kb/quality/breaches` | period=week\|document, today (date, default UTC today) | `{period, today, items[]}` |
Scope: platform.admin ⇒ all departments; others ⇒ `department_access.visible_departments` (+ no-owner categories); a department outside it ⇒ 403 `{error: FORBIDDEN_DEPARTMENT, department, message_vi}`. 422 on since ≥ until / bad pattern / bad period. No kb.read ⇒ 403 PERMISSION_DENIED.

## Counter call sites needed (files NOT mine — orchestrator / owners)
Use `faq_quality_metrics.record_decision(level=, decision=, reason_code=, origin_kind=)` after the write:
1. `knowledge/faq_approval.py::_advance` — after `journal(...)`: `level` = position of `target` in chain (1/2), `decision` = `published` | `stage_approved`, `origin_kind=row.get("origin_kind")`.
2. `knowledge/faq_delete.py::cancel_faq` — after `fa.journal(...)`: `level=level, decision="rejected", reason_code=code`.
3. `knowledge/faq_delete.py::remove_faq` — `level=2, decision="retracted", reason_code=REMOVAL_LEAD_SINGLE` (optional, D-11 names decisions).
4. `services/api/_kb_faq_db.py::create_manual` — `decision` = `published` | `submitted`, `origin_kind` MANUAL_*.

## For T-8 (H) / T-9 (I)
- Add the 3 routes to `contracts/` (`test_kb_openapi_route_coverage` lists them with `/kb/faq/{id}/cancel|remove` and `/kb/warnings*`).
- Dashboard: `M7.reasons[].counts_for_ai=false` = excluded codes; show `flagged_manual_review` and `gate_overridden` separately.

## Tests (:5434, mutex, `-n 0`)
- `test_kb_faq_quality_metrics.py` + `_api.py`: **36 passed**.
- Every test importing `knowledge.metrics` (16 files) + `test_kb_faq_governance.py` + `test_kb_openapi_route_coverage.py`: **367 passed, 1 skipped, 2 failed** — the 2 are route-coverage (branch-added routes not yet in contracts; on `origin/ci` none of these routes exist, so the red is this branch's, owned by T-8).
- `ruff check` 6 files: clean. `lint-guardrails.sh --staged` via a private `GIT_INDEX_FILE`: PASSED (3 WARN = pre-existing observe-and-reraise lines in `metrics.py`, not added). `secret-scan.sh --staged`: CLEAN.

## Autonomous decisions
1. Level of a release read from the journal (`stage_approved` before the decision ⇒ level 1 passed it on, level 2 decided at Chờ duyệt; none ⇒ level 2 decided at Mở). No new column.
2. "Edited before the first decision" for a release from revision snapshots up to `first_decided_at` (later UC9 edits ignored — tested).
3. M3a splits numerator and denominator by edited/original. Gate-overridden rows stay in the metrics and are counted apart.
4. Model/prompt slice AI rows only; M9 ignores them (manual adds have none).
5. Week = 7 local days before `today`; document period = whole history. Optional `departments` kwarg added to both contract functions (backwards compatible).
6. `record_decision` helper lives in `faq_quality_metrics` (metrics.py has 2 lines of budget left).
