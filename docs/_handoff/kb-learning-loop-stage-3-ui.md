# kb-learning-loop — stage 3 · UI (R-1..R-6 screens) — done

> Spec `docs/specs/kb-learning-loop.html` (approved 2026-10-29) · Owner KhoiPD@fpt.com · No commit.
> Reads: `-stage-1-reconcile.md`, `-stage-1-rerank.md`, `-stage-2-diag.md`, `-stage-3-replay.md`.
> Harness: 6 Observability (diagnosis, health), 3 Validation (regression cases), 5 Governance (HITL apply).

## IA placement (recorded in spec §Design "UI · vị trí trong IA")

No new nav item, no new tab in the 9-tab strip (R-48 of kb-doc-faq-lifecycle pins 9).

| Screen | Where | URL |
|---|---|---|
| Backlog + group column/filter, group × day table, "Chẩn đoán" drawer, "Đánh dấu ca kiểm" | tab Câu chưa trả lời được → Danh sách câu | `/kb-admin?tab=unanswered&view=list` |
| Content gaps (R-5) | same tab → Lỗ hổng nội dung (same list, `group=content_gap` fixed) | `…&view=gaps` |
| Regression cases / runs / report / Chạy ngay (R-3) | same tab → Ca kiểm hồi quy | `…&view=regression` |
| Conflict re-evaluation plan + apply (R-4) | tab Nhật ký cổng, card above "Mâu thuẫn cần xử lý" | `?tab=gate` |
| Component health (R-6) | tab Dashboard AI, first card | `?tab=ai-dashboard` |
| `kb.regression.max_cases_per_night` label | `/admin/settings` → Kho văn bản | — |

## Files

| File | Change |
|---|---|
| `src/lib/kbLearningTypes.ts` | NEW — hand types of the 4 route families (pattern: ui-v2 does not import `contracts/generated`) |
| `src/lib/kbLearningApi.ts` | NEW — typed client (all via `lib/http.call`) |
| `src/lib/kbLearningLabels.ts` | NEW — VN labels for closed vocabularies; group labels come from the API vocab; `learningErrorCode` reads `{detail:{error}}` and flat `{error}` (503 run-now) |
| `src/lib/kbUnansweredTypes.ts` | row `diagnosis_group/version`, filter `group` |
| `src/lib/kbFaqApi.ts` | export forwards `group` (backend accepts it) |
| `src/components/kb/UnansweredTab.tsx` | now the 3-section shell (`?view=`) |
| `src/components/kb/UnansweredList.tsx` | NEW — old tab body + R-1/R-2/R-3/R-5 |
| `src/components/kb/UnansweredTable.tsx` | NEW — table split out (group column, 2 actions) |
| `src/components/kb/UnansweredGroupSummary.tsx` | NEW — group × day CSS bars |
| `src/components/kb/UnansweredDiagnosisDialog.tsx` | NEW — drawer (shared `sessions/Modal`, focus trap) |
| `src/components/kb/UnansweredFilters.tsx` | optional group select; `SELECT_CLS` exported |
| `src/components/kb/RegressionCaseDialog.tsx` · `RegressionCasesSection.tsx` · `RegressionPanel.tsx` · `RegressionRunReport.tsx` | NEW |
| `src/components/kb/ConflictReconcilePanel.tsx` | NEW; mounted in `GateLogTab.tsx` |
| `src/components/kb/ComponentHealthCard.tsx` | NEW; mounted in `QualityTab.tsx` |
| `src/components/admin/KbSettingsPanel.tsx` | COPY label for the new setting |
| tests | NEW `kbLearningApi.test.ts` (6), `kbLearningLabels.test.ts` (11, enums vs generated openapi.ts), `UnansweredLearning.test.tsx` (6), `RegressionPanel.test.tsx` (5), `ConflictReconcilePanel.test.tsx` (5), `ComponentHealthCard.test.tsx` (2); `UnansweredTab.test.tsx` (router + groups route), `AdminKbSettings.test.tsx` (+1) |
| `e2e/kb-learning-loop.spec.ts` + `playwright.config.ts` | read-only smoke in lane `kb-admin` (regex extended). NOT run. |
| `docs/guide/user-guide.html` · `docs/guide/agentops-user-guide.html` | sections Dashboard AI, Câu chưa trả lời được, Nhật ký cổng, admin settings KB |

## Boundary (FE ↔ API, checked against routes + generated openapi.ts)

- `GET /kb/unanswered?group=` · `/kb/unanswered/groups?days=` · `/kb/unanswered/{id}/diagnosis` · `GET /kb/unanswered/export?group=`
- `POST /kb/regression/cases {unanswered_id, expected_kind, expected_document_id|null}`; `PATCH …/{id}` same body; `DELETE …/{id}`; `GET …/cases?status=&cursor=`; `GET/POST /kb/regression/runs`; `GET /kb/regression/runs/{id}`
- `GET /kb/conflicts/reconcile` · `POST …/plan` · `POST …/{plan_id}/apply` (409 STALE / 404 ⇒ message + refetch)
- `GET /kb/quality/health[?refresh=true]`
- `expected_document_id` is sent only with `answer_from_document` (backend 422 otherwise); null otherwise so PATCH clears it.

## Exit gate (run in services/ui-v2, `npm ci` first)

- `npm run check:fe` — lint (eslint src --max-warnings=0) OK · check:tokens `violations=0` · tsc OK · tsc e2e OK.
- `npm run test` — **200 files, 1857 tests passed**.
- raw palette grep on every changed/new file — 0 hits. `.tsx` max: `GateLogTab.tsx` 175 (all ≤ 300).

## Gaps / for the orchestrator

1. **API gap (R-5):** `/kb/unanswered` has no `?department=`; an administrator's "Phòng ban" filter only narrows the category select (department users are scoped server-side, which is the document-owner case). Proposed: add `department` to `_kb_unanswered_db.filters` (+ export). P2 — ledger it (TECHDEBT not mine).
2. **R-5 "dòng Q&A sai"** — no such group in `kb_unanswered_groups.fixture.json`; only `content_gap` is shown. Needs a rule/group (backend) if B still wants it.
3. Playwright smoke not run (kind run by orchestrator). The run-now / apply write flows are covered by unit tests only.
4. R-6 LLM-tier health: not in the API (stage-1 rerank handoff) ⇒ the card shows rerank + embedding only.
