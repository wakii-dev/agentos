# kb-v2-port — S4 · Playwright lane failures on kind: §13.3 analysis + generic fixes (2026-10-22)

> Evidence: `tmp/e2e-local/20261021-233034-63913/{kb,kb_admin}.log` (kb 4/15 red, kb_admin 7/33 red).
> `services/ui-v2/test-results/**` (snapshots and traces) was **already overwritten** by a later lane, so there is no page snapshot for any failure. The analysis uses the logs, the code, v2 @ `a51e47ba`, and read-only probes through the ingress.
> **Not deployed. No lanes run. No kubectl writes. Not committed.** I did not touch etl_v2, migrations, TECHDEBT, the tracker or the spec.
> ⚠️ When checked at 00:10 on 2026-10-22, kind was serving **another branch's api**. `openapi.json` has no `/kb/approval/*`, `/kb/worklist/*` or `/kb/unanswered/export`, and the response bodies still carry `tenant_id`. **Redeploy this branch (`api worker ui-v2 bff`) before the re-run.**

## Groups (11 failures)

| # | Count · tests | Cause | Layer · file:line | Fix | Test (red when reverted) | Expected after re-run |
|---|---|---|---|---|---|---|
| A | **6** · W2-C1, C2, C3, C5, C4, W2-A6 | **Spec ported from v2 does not match the v3 DOM.** The spec's own bubble filter used the v2 persona role "trợ lý tra quy định". The v3 codemod (`0da0859`) renamed it to "nhân viên số tra quy định" (`src/lib/kbLabels.ts:26`), so `lastBubble` never matched and every test waited 4 minutes. | spec harness · `e2e/kb-quality-wave-2.spec.ts:22-27` (old) | The wave-2 spec now uses the shared `helpers/kb.ts::lastTimBubble/transcript/composer`. The role text lives in one place, `e2e/helpers/kbDom.ts::TIM_ROLE`. | `src/test/kbE2eDomContract.test.tsx` "answer bubbles…" ✔ (red with the v2 label) | The tests reach their real assertions. Their outcomes are then data- and model-dependent (see C and D). |
| B1 | 1 · kb 6 (tab click) | **Spec does not match the v3 DOM.** The R-27 badge joins the tab's accessible name ("FAQ 50 việc cần xử lý"), so `getByRole("tab",{name:"FAQ",exact:true})` misses it whenever work is pending. wave-4 already had a private workaround. | spec harness · `e2e/helpers/kb.ts::openAdminTab/openTab` | One id-based opener, `#kb-tab-<id>` via `kbDom.KB_ADMIN_TAB_ID`. wave-4 drops its private copy, and `openTab` (wave-2) uses it too. | contract test "every admin tab label maps…" ✔. It also asserts that the exact-name tab is absent when a badge exists. | green |
| B2 | (same test, next steps) kb 6 | **Spec stale vs v2 behaviour** (v2 TD-0467, open in v2). Four mismatches: (1) the search label is now "Tìm theo mã, câu hỏi hoặc đáp án"; (2) since kb-quality-wave-2 R-19, an auto-generated FAQ is **"Chờ duyệt"** at chain step 1, not "Đang xuất bản" (`migrations/kb_quality_wave2.py:74-81` SEED_STAGES, step 1 = `hr.operator`, can_edit); (3) the row actions come from the server per role × step (R-25), and finance.lead gets `[]` (measured in W4-F1); (4) the edit button's name is "Sửa FAQ #id", which `{name:"Sửa",exact:true}` never matched. | spec · `e2e/kb.spec.ts` test 6 | The scenario now runs as the **step-1 actor `hr.operator`** (`loginAs`), with the label and button taken from `kbDom`. It asserts "Chờ duyệt" + "tự sinh", and after the edit "sửa tay" + still "Chờ duyệt". The assertions are stricter than before: the edit never self-publishes. | contract tests FAQ_SEARCH_LABEL / FAQ_PENDING_LABEL / FAQ_EDIT_BUTTON ✔ | green, provided the `hr.*` users exist |
| B3 | 1 · kb 2 (+ silent in 4, 9, 10) | **Spec stale.** The citation button's accessible name is "Xem văn bản gốc: …" (`CitationList.tsx:147`, the same in v2), not "Mở văn bản gốc". The `toHaveCount(0)` checks in tests 4, 9 and 10 were therefore **vacuous**: they always passed. | spec · `e2e/kb.spec.ts:57,108,120,130` | `kbDom.CITATION_OPEN_ORIGINAL = /^Xem văn bản gốc/` | contract test ✔ | Test 2 goes on to the follow-up turn. Tests 4, 9 and 10 now really prove "no citation". |
| C | 1 · kb 4 | **Real v3 ≠ v2 behaviour, root cause not proven.** The answer for "Thủ đô nước Pháp…" came out at `T_gate` ("Không đủ căn cứ" + REFUSAL_NO_EVIDENCE, "Áp dụng cho: FPTShop · Toàn công ty") instead of `T0_out_of_scope`. v2 short-circuits this question (TD-0337 / TD-0467). The code path is identical to v2 (`kb_answer.py:259-263`, `kb_answer_router.py:193-246`, `TAU_SHORT_CIRCUIT=0.88` + margin 0.02), so the difference has to be **data**. The router reads `kb_intent_example` for `fptshop`, which is seeded only by `intent_seed.bootstrap` inside `activities/kb_derive.py:113` after an ingest. The ETL was mid-migration at the time. | Context (T0 router data) | **Not fixed** (no proof yet, rules §13.3.1). Also, the spec's first assertion was itself stale (v2 R-15 shows "Ngoài phạm vi kho văn bản"); it now asserts that label and that "Không đủ căn cứ" is absent. **No assertion was loosened.** | contract test OUT_OF_SCOPE_LABEL ✔ | **Probably still red.** Collect: `kubectl --context kind-agentos -n agentos logs deploy/agentos-api \| grep "intent="` for that turn, and (read-only) `SELECT intent, origin, count(*), count(embedding), count(embedding_folded) FROM kb_intent_example WHERE tenant_id='fptshop' GROUP BY 1,2;` |
| D | 1 · kb 3 | **Data dependency (v2 behaviour, ADR-0068).** BU scopes have `parent_id` = the tenant root (`migrations/kb_entity_layer.py:233-251`). When retrieval returns any chunk from the root scope "FPTShop · Toàn công ty", `kb_scope.resolve_from_candidates` (`kb_scope.py:438-452`, `kb_scope_tree.containing_scope_id`) answers **at the ancestor** instead of asking back. The real/ETL'd HR corpus labelled at the root makes this the expected v2 outcome. Test 4's bubble shows the root scope being applied to an unscoped question. | data / spec premise | **Not changed.** The spec's premise ("only the two sibling synthetic documents match") no longer holds on a real corpus. | — | Still red. **Needs B:** either a canonical lane fixture (seeded sibling docs carrying a term unique to the lane) or accept ADR-0068 and rewrite the scenario. Ledger candidate P2. |
| E | 1 · W2-U2 | **Probably data + diagnosability.** The export is the whole filtered set, with a 5 000-row cap and a 422 `BACKLOG_EXPORT_TOO_LARGE` beyond it (`routes_kb_unanswered.py:76,344-352`). The ETL imports v2's `kb_unanswered` (`etl_v2/plan_knowledge_v2.py:82-85`), and every lane adds rows. The FE then shows an ErrorNote and no download ever fires. I ruled out the FE path: a Chromium blob download with an immediate `revokeObjectURL` (`kbFaqApi.ts:314-323`) **does** fire `download` (local probe). | spec harness | The spec narrows "Từ ngày" to today (Asia/Ho_Chi_Minh), so the file size no longer depends on the corpus. It still asserts both formats download. The spec now races the download against the ErrorNote and fails **immediately with the server's message** instead of waiting 120 s. | — (spec-only) | green. If it is still red, the message names the cause. |

**Product code changed: none.** Every group was either spec-harness, data, or unproven. The one contract vitest pins all 7 DOM facts; all 7 go red with the v2 values (mutation-checked).

## Model or environment quality (report only — TD-0707 / TD-0709, B deferred tuning)
- W2-C4's first turn: `kb_unanswered` #9537, 2026-10-21T16:49:42Z, "Chế độ xăng xe khi nhân viên đi luân chuyển shop thế nào?", `evidence_below_threshold`, `T1_gate`, **top_score 0.0295**. The spec says v2's fptshop corpus covers this topic. A top score of 0.03 points at the rerank scale/threshold of the kind reranker (host TEI `bge-reranker-base`), compared with v2's bge-reranker-v2-m3 calibration. This could also be ETL incompleteness. C4 accepts a refusal, so it does not fail on this; it is a quality gap, to go to the golden compare (T-18), not to the lane.

## Data / users needed on kind before the re-run (canonical seeders)
1. **Deploy this branch:** `./scripts/deploy-fast.sh api worker ui-v2 bff` (`--helm api worker` if values changed). Migrations seed the shared approval chain (`kb_quality_wave2.SEED_STAGES`).
2. **Realm users** `hr.operator`, `hr.lead`, `hr.approver` (kb 6, W2-A*, W2-C4, W2-U*): `scripts/kb-v2-port-s4.sh --only realm` (= `infra/keycloak/seed-local-users.py --apply`; its verify asserts 10 users).
3. **ETL complete, not mid-run** (W2-C1 long_chau spreadsheet corpus; W2-C4 fptshop "xăng xe"/MTXT docs; root-scope docs): `scripts/kb-v2-port-s4.sh --only etl`, then `verify_kb_migration.py` must exit 0.
4. **Synthetic `QĐ-ICT-01` (scope ICT, 1 ngày) / `QĐ-DM-01` (scope Điện máy, 2 ngày)** for kb 2, 3, 5 and 8. They were present at run time (test 2 matched `QĐ-ICT-01`), but **no seeder exists in either repo**: they are ambient data. Ledger candidate P2 (lane fixture seeder).
5. **Intent seed for fptshop** (kb 4): `intent_seed.bootstrap` runs on every ingest's derive activity, and any upload (kb 6, W4-F1) re-asserts it. Check with the SQL in group C.

## Files changed (all spec-harness / tests; no product file)
- `services/ui-v2/e2e/helpers/kbDom.ts` **new**: the DOM facts as plain constants, with no Playwright import.
- `services/ui-v2/e2e/helpers/kb.ts`: `timBubbles` uses `TIM_ROLE`; `openAdminTab`/`openTab` are id-based; re-exports `kbDom`.
- `services/ui-v2/e2e/kb.spec.ts`: tests 2/4/9/10 citation name, test 4 tier label, test 6 under the chain (as `hr.operator`).
- `services/ui-v2/e2e/kb-quality-wave-2.spec.ts`: shared chat locators; W2-U2 window to today + fail-fast on the ErrorNote.
- `services/ui-v2/e2e/kb-admin-wave-4.spec.ts`: private tab map replaced by `openAdminTab`.
- `services/ui-v2/src/test/kbE2eDomContract.test.tsx` **new**: 7 contract tests.

## Gates (run)
- `npm run check:fe`: exit 0 (eslint 0, tokens OK, tsc, `check:e2e`).
- `npm run test`: **103 files / 979 tests passed** (+7).
- `playwright test --project=kb --project=kb-admin --list`: 45 tests across 4 files (parse OK).
- No Python touched, so no pytest run.

## Deploy targets needed
- For these changes: **none** (Playwright specs run from the host, and vitest is local).
- For the re-run: redeploy this branch (step 1 above), because kind was on another branch's api at the time of the check.

## Ledger candidates (orchestrator owns TECHDEBT)
- P2: kb 3 premise vs ADR-0068 containment (B decision: lane fixture or rewrite the scenario).
- P2: the synthetic `QĐ-ICT-01`/`QĐ-DM-01` lane documents have no seeder.
- P2: kb 4 router `out_of_scope` not firing on kind; gather evidence with the group C commands.
- P3: rerank top_score scale on TEI `bge-reranker-base` (W2-C4 evidence); goes to the golden compare.
