# kb-doc-faq-lifecycle v2 — Stage S11 (T-25, T-26) done: E2E on kind + KB golden

> Spec `docs/specs/kb-doc-faq-lifecycle.html` v2 §Verification · T-25, T-26 · R-25…R-53 · 2026-10-28.
> Worktree `tmp/wt-kb-lifecycle` (branch `feat/kb-doc-faq-lifecycle`). **Not committed, git index not
> touched, spec / tracker / guides not edited** (orchestrator, S12). Kind lock held for the whole stage.

## 1. Deploy + top-down check (kind `kind-agentos`, ingress `https://agentos.test:8443`)
- `./scripts/deploy-fast.sh api worker ui-v2 bff` (no `--helm`: no chart/values change in the worktree),
  then `api worker` (fix F-3), `api worker` (F-4), `api worker ui-v2` (F-5). All exit 0.
- Pods `agentos-{api,bff,ui-v2,worker,worker-browser}` Running, 0 restarts. `/api/healthz` 200,
  `/bff/healthz` 200, `/` 200. New routes reachable without token ⇒ 401 (not 404):
  `/api/kb/chat-switch/notice`, `/api/kb/chat-switch`, `/bff/api/kb/chat-switch/notice`,
  `/api/kb/shorthand/synonym-sets`.
- Migration: init container `migrate-db` logged `kb_lifecycle_v2: applied: {settings: 5, switch_rows: 4,
  eval_category_assigned: 1, seed_categories_owned: 7, faq_go_le: 8, gate_log_go_le: 8, outcome_chk: 1,
  shorthand_overrides_retired: 0, categories_without_department: 0, synonym_sets_over_max: 0}` then
  `migrate: OK`; `python -B -m services.runtime.migrate` run again by hand 3× (after each redeploy) ⇒
  `migrate: OK — schema up to date`, exit 0 (idempotent). `kb_ingest_job.category_id` present after F-4.
- Logs: api tracebacks in the last runs are only (a) `DatasetGateError` from `kb_table_planner`
  (`AGENTOS_AI_SYNTHETIC_ONLY` on kind — pre-existing env, not KB lifecycle) and (b) the F-5 500 before
  its fix; worker: only device-replay `download_grant_missing` (other lanes). `kb rerank degraded`
  warnings: `host-reranker` unreachable on this machine (RRF order kept) — env condition for the golden.
- End state: `AGENTOS_DEV_AUTH=0` on api + worker ConfigMaps, no direct-env override, no debug env;
  kill switch `on` for every tenant (checked via `/kb/chat-switch/notice` as admin.platform +
  finance.lead after the last write).

## 2. Data state (B's decision OQ-4 / OQ-11)
- `eval-faq-golden` = long_chau category 17, `owner_department_slug = eval` ✅ (migration did it).
- Connectors off ✅: `kb_source` has 0 rows (no tenant has a connector); R-35 route/worker refusal is
  covered by pytest (S7-B), not re-run here.
- **KB NOT wiped.** `scripts/kb_reset.py` dry run (in the api pod) would delete 450 documents / 3 973
  FAQ (fptshop 286 docs, long_chau 164 docs; 439 MinIO objects), keeping golden 207 docs / 3 167 FAQ —
  full output `tmp/s11/kb_reset-dryrun.txt`. I did **not** run `--apply`: (1) it is an irreversible
  hard delete and the go-ahead reached me through the orchestrator brief, not from B in this session;
  (2) the T-26 golden must be measured on the same corpus as T-10 (fptshop/long_chau legacy docs) —
  wiping first would make the compare meaningless, and the `kb` / W2-C* chat tests use that corpus.
  **Orchestrator / B: run `kb_reset.py --apply --actor <who>` after S11 if the local wipe is still
  wanted** (the e2e lanes create their own synthetic docs and do not need the old corpus, except the
  pre-existing chat tests in §5).

## 3. App fixes (rules §13.3) — real bugs found on kind
| # | Failure (all reproduced) | Root (layer, file) | Fix | Red-when-reverted test |
|---|---|---|---|---|
| F-3 **P0** | Every Portal/QMS upload created a document with `category_id NULL` ⇒ no department ⇒ `allowed_actions=[]` for everyone; the FE's follow-up `PATCH /kb/documents/{id} {category_id}` got **403 DEPARTMENT_REQUIRED**. 7 lane failures in run 1 (UC1, UAT-10.2, W2-A1, kb #6, UAT-Z, W2-Z, + cascade) — one group. | Boundary upload → ingest (Context): `_kb_upload.ingest_payload` validated `category_id` but never carried it; the row was categorised by a 2-step PATCH (v1 design) which v2 D-17 (no empty-department branch) makes impossible. Unit tests hid it: the `ingest()` fixture writes `category_id` by SQL. | Same template as the uploader / file hash: upload door records it on the job (`_kb_upload_rules.record_job_category`, called from `validate_lifecycle_upload` ⇒ file + QMS link doors), `doc_lifecycle.classify_after_ingest` sets `category_id = COALESCE(category_id, job.category_id)` on the row it classifies; new column `kb_ingest_job.category_id BIGINT` (`kb_lifecycle_v2._FILE_HASH_DDL`). Stale docstring in `routes_kb_admin.upload_document` corrected. | `test_kb_lifecycle_v2_documents.py::test_the_category_chosen_at_upload_lands_on_the_new_row` — RED with the classify change reverted (`assert None == 11`), green with it. |
| F-4 **P0** | After F-3 deploy: every upload 500 `UndefinedColumn kb_ingest_job.category_id`. | Migration fast path: `kb_lifecycle_v2.schema_complete` probed `file_sha256` only, so a DB already at v2 skipped the new DDL (pytest builds a fresh DB, so green). | Probe also requires `kb_ingest_job.category_id`. | `test_kb_lifecycle_v2_schema.py::test_a_db_already_at_v2_gains_the_upload_category_column` (drop column ⇒ probe false ⇒ apply re-adds). |
| F-5 **P1** | "Gợi ý đồng nghĩa từ kho" ⇒ HTTP 500 for the whole scan (W2-D5, run 4). | Validation/Tool: `kb_synonym_sets.suggest_set` sent an `added_to` suggestion into a live pre-v2 set that has only 1 active member (fptshop groups 2033, 2035: 1 active + proposals) ⇒ `write_set` raised `SET_SIZE`, uncaught ⇒ batch 500. | Such a set is skipped with reason **`set_invalid`** (nothing written); enum added to `contracts/openapi/agentos-core.yaml` (+ `make contracts-gen`, 3 languages ok), FE type `kbShorthandTypes.ts` + label `kbShorthandApi.ts` ("Bộ đang có chưa đủ 2 từ đang dùng — sửa bộ trước"). | `test_kb_shorthand_v2.py::TestSuggestions::test_a_live_set_below_two_active_members_is_skipped_not_a_crash` — RED without the guard (`DictionaryRuleError`), green with it. |

Data repair for F-3: the 6 synthetic e2e rows created by the bug in this session (ids 652–657, titles
`KBLC…/KBUAT…/E2E KBW4…/W2E2E…/E2E E2EKB…`, created 2026-10-28 07:56–08:04 +07) got the category their
upload form chose (hr ⇒ 1, finance.lead ⇒ 3) by one guarded `UPDATE` (only `category_id IS NULL AND
lifecycle_status IS NOT NULL` in that window) — what the fixed path writes. Business data untouched.

Tests after the fixes (:5434, mutex, `-n 0`): 17 affected files **820 passed**; `test_kb_lifecycle_v2_schema`
+ `_documents` 42 passed; `test_kb_shorthand_v2` + `_group` 67 passed. FE `npm run check:fe` exit 0,
`npx vitest run src` 187 files / 1746 passed. `ruff check` (8 py files) clean; `secret-scan.sh` on the 19
touched files BLOCK=0 WARN=0 INFO=0. Sizes ≤ budget (`routes_kb_admin.py` 398/400).

**Test-side fixes (product behaviour correct, S10 assumptions wrong):**
- Lane cleanup `kbUat.archiveLaneDocs` + W2-Z used v1 `PATCH {status:"archived"}` ⇒ 409
  `USE_LIFECYCLE_ROUTE` on lifecycle docs (confirms S10 concern #3). New `kbUat.retireLaneDoc` /
  `laneDocLive`: lifecycle doc ⇒ `POST …/remove {reason,row_version}`, "live" = lifecycle not terminal.
- FAQ `review_state` lives on the LIST item only (S5 note): UAT-10.5/10.6 + W2-A2/A3 now read it via
  `kbLifecycle.getFaq` (merges list).
- `kbLifecycle.uploadDoc`: `getByLabel("Văn bản thay thế")` matched the QMS radio's description too ⇒
  `getByRole("combobox", …)`.
- `kb.spec` #6: `filter({has})` used a locator rooted at `faq-table` (never matches inside the group);
  upload category now the uploader's department (hr.operator ⇒ HR; finance category ⇒ no Sửa button, R-4).
- `kb-lifecycle.spec` R-4/D-15: v2 hides the upload form for Quản trị ⇒ asserts the form is absent, G is
  created through the same multipart route (see OQ-S11-1).

## 4. Playwright through the ingress (`bash scripts/e2e-local.sh --only …`, logs `tmp/e2e-local/<ts>/`)
New file `services/ui-v2/e2e/kb-lifecycle-v2.spec.ts` (381 LOC, project `kb-lifecycle` testMatch
`/kb-lifecycle(-v2)?\.spec\.ts/`). Final two consecutive runs on the final code:

| Lane | Run A | Run B | Logs |
|---|---|---|---|
| kb_lifecycle | **PASS 27/27** | **PASS 27/27** | `20261028-090821-46312`, `20261028-090945-46870` |
| kb_uat | **PASS 14/14** (OCR row skipped "Không kiểm được") | **PASS 14/14** | `20261028-085118-39520`, `20261028-085923-42489` |
| kb_admin (wave-4 + wave-2) | 30/32 — W2-C1, W2-C4 ✘ | 30/32 — same 2 ✘ | same two dirs |
| kb | 13/15 — #3, #4 ✘ | 13/15 — same 2 ✘ | same two dirs |

The 4 remaining reds are chat-quality tests on the legacy corpus, identical in both runs (§5).

### §6 acceptance criteria → passing test (kb_lifecycle runs A+B)
| # | Criterion | Test(s) | |
|---|---|---|---|
| 1 | List has no OCR approve/reject; "Đọc nội dung" opens "Nội dung đã trích"; approve only there | v2 `§6 #1 #2 #13` (no `Duyệt/Từ chối (OCR)` button on any doc row, hr.lead + admin); UC3/UC4 + UAT-10.12/13 drive the content-tab approve/reject | ✅ list part · ⚠ content-tab part **Không kiểm được on kind** (OCR probe `no`: worker cannot hand page images to the model, as in T-10) |
| 2 | Status column without "Xử lý một phần / AI không sinh FAQ / Lỗi xử lý" | v2 `§6 #1 #2 #13` (every `doc-status-*` cell, 2 roles) | ✅ |
| 3 | "Đang tra cứu" and "n FAQ" on 2 lines | UC1 (`doc-status-<id>` has "● Đang tra cứu" and exact "1 FAQ" as separate elements) | ✅ |
| 4 | FAQ tab still approves on the list | UC1 (Cấp 1 + Cấp 2 approve from `faq-row` buttons), UAT-10.5/10.6, W2-A2/A3 | ✅ |
| 5 | Cấp 1/Cấp 2: no kill-switch button, Cấu hình not editable | v2 `§6 #5` (hr.operator + hr.lead: all 7 sub-tabs show the read-only note, every field in the locked fieldset not editable, every write button disabled, no Tắt/Bật button; API `POST /kb/chat-switch/off` ⇒ 403); W4-C0 | ✅ |
| 6 | Turn-off blocked without reason / tick; red band on every tab + employee notice; back on ⇒ gone | v2 `§6 #6 #7` (dialog errors "Nhập lý do tắt." / "Tick xác nhận trước khi tắt.", API 422 ×2; band on all 9 tabs; chat shows the notice + paused answer; band gone on 9 tabs; next question answered, no "Chatbot tạm dừng") | ✅ |
| 7 | One log row per off / on / message edit | v2 `§6 #6 #7` (log count +3 exactly; table rows Bật lại · Sửa thông báo · Tắt) | ✅ |
| 8 | Synonym set < 2 words or with a word of a live set ⇒ blocked | v2 `§6 #8 #9 #10` (FE "(đang có 1 từ khác nhau)", API 422 `SYNONYM_SET_SIZE`; UI `data-error-code="SYNONYM_TERM_TAKEN"`) | ✅ |
| 9 | Abbreviation with a live meaning cannot get a 2nd one | same test (`TERM_EXISTS` on screen, meaning unchanged) | ✅ |
| 10 | Import Giữ keeps; Ghi đè changes / merges; shared entries untouched | same test (Giữ ⇒ row "Bỏ qua", meaning unchanged; Ghi đè ⇒ "Ghi đè mục đang có", meaning changed, set gains the word; shared row "Bỏ qua … dùng chung", its meaning unchanged) | ✅ |
| 11 | "Tìm từ mới" word without meaning cannot be approved | v2 `§6 #11` (refused question with an unknown word ⇒ miner ⇒ proposed, empty meaning; Duyệt ⇒ `EXPANSION_REQUIRED` on screen, stays proposed) | ✅ |
| 12 | Dashboard AI: department filter only for Quản trị | v2 `§6 #12` (hr.lead: no "Phòng ban", API `?department=finance-accounting` ⇒ 403 FORBIDDEN_DEPARTMENT; admin: field present) | ✅ |
| 13 | No Nguồn đồng bộ / Khôi phục / Yêu cầu chỉnh sửa / Ngừng hiệu lực / Không khai hiệu lực anywhere | v2 `§6 #1 #2 #13` (text + titles + aria-labels of `main` on 9 tabs + 7 config sub-tabs, hr.lead and admin) | ✅ |

Also covered: 2-level approve Cấp 1 → Cấp 2 in one department (UC1, UAT chain, W2 chain); Cấp 1/2 cannot act
on another department (R-4 test: API 403 `FORBIDDEN_DEPARTMENT`, no buttons); QMS unreadable link ⇒ 422
`QMS_UNREADABLE`, nothing stored (W2-D1); duplicate upload (v2 `R-31`: same file ⇒ "Trùng với văn bản đã có
— chưa tải lên", no new document); read-only config inputs (#5).

## 5. Remaining reds — pre-existing, not caused by the branch (not fixed, §10)
| Test | Symptom | Evidence |
|---|---|---|
| kb #3 (needs_scope), kb #4 (out_of_scope label) | verdict `insufficient`/answered instead of `needs_scope` / `out_of_scope` | Failed identically on 2026-10-23 before this branch existed: `tmp/wt-kb-restore/tmp/e2e-local/20261023-025642-77868/kb.log` (+ 025405, 025035). |
| W2-C4 (follow-up keeps topic) | no 👍 within 240 s | Failed on 2026-10-23: `tmp/wt-kb-restore/tmp/e2e-local/20261023-025035-76302/kb_admin.log`. |
| W2-C1 (no cell coordinates) | citation snippet of legacy doc 54 "Chính sách SM - Truong ca" (long_chau, `lifecycle_status NULL`, served under the pre-lifecycle rule) contains "Cột 3:" | Passed on 10-23, but the branch does not touch the code involved: answer cascade only wrapped by the switch gate (`kb_answer.py`/`kb_answer_stages.py` diff), `CitationList.tsx`, `kbCellCoords.ts` unchanged, `kb_shorthand_store.active_rows` (query-time dictionary) byte-identical to HEAD. **Not proven on a clean-baseline deploy** (would need redeploying HEAD over v2 schema). |

## 6. Kill switch vs golden (T-26 manual check)
long_chau switch turned OFF as admin.platform (`POST /kb/chat-switch/off`, reason given), then
`kb_golden_run` with the T-10 arguments ⇒ **exit=2**, nothing run:
`ERROR: the KB chatbot of tenant 'long_chau' is paused (kill switch state=off): every turn would return the
pause notice. Turn it back on (Quản trị KB → Cấu hình → Kill switch) before a golden run.`
Switch turned back ON (`POST …/on`), state `on` verified for long_chau + fptshop before the real run.

## 7. KB golden (T-26) — same args as T-10
`--golden tmp/wt-kb/tmp/kb-golden-sanitised/baseline_v1/conversations.jsonl --limit 200 --sample-seed 23
--concurrency 3 --max-cost-usd 2 --user-for fptshop=finance.approver` (real model via ingress, no paid API).
Runs: `tmp/kb-golden-runs/s11-lifecycle-v2-20261028/` and `…-r2/` (each: `scores.json`, `report.html`,
`compare.html` = `kb_golden_report --compare s5-lifecycle-20261027-1654 <run>`).

| metric | ci base c8b66475 | T-10 (S5) | S11 run 1 | S11 run 2 |
|---|---|---|---|---|
| strict verdict, overall (266 turns) | 0.8835 | 0.8797 | 0.8722 | **0.8872** |
| lenient, overall | 0.8835 | 0.8835 | 0.8722 | 0.8872 |
| strict, excl_qa_sheet (87) | 0.7126 | 0.7126 | 0.7126 | 0.7126 |
| lenient, excl_qa_sheet | 0.7126 | 0.7126 | 0.7126 | 0.7126 |
| **strict, turns not via intent (215)** | 0.9721 | 0.9721 | 0.9581 (−1.4) | **0.9767 (+0.5)** |
| key-fact recall overall | 0.75 | 0.7857 | 0.7679 | 0.7679 |
| turns via tier `intent` | — | 51 | 51 | 51 |
| leaks | 0 | 0 | 0 | 0 |
| paused turns (switch on) | — | — | **0** | **0** |
| citations to a non-serving lifecycle doc | — | 0 | **0** (162 citations → 4 legacy `ready` docs + 69 published FAQ of legacy docs) | — |

Run 1's −1.4 pt = 3 turns (all T2 multi-turn follow-ups "Thế … thì tính sao bạn?" answered → abstained).
Root by re-measure, not by code: the 3 conversations re-run 3× on the same build ⇒ those turns answered
7/9 (`tmp/kb-golden-runs/s11-3reg-rep{1,2,3}/`), and the full run 2 scores 0.9767. Mean of the two runs on
the non-intent subset = 0.9674 (−0.5 vs T-10, inside ±1). The spec bar (≤1 pt drop, 0 non-serving
citations, 0 paused with the switch on) is met on run 2 and on the mean; run 1 alone misses it by
model variance. Note: `host-reranker` was unreachable during both runs (RRF order kept) — same env for
both S11 runs; unknown for T-10.

## 8. Open questions / proposals for the orchestrator (not done here)
- **OQ-S11-1 (B):** FE hides the upload form for Quản trị (D-15, comment says "server vẫn chặn") but
  `POST /kb/documents` as admin.platform returns 200 and creates a lifecycle doc. Should the server
  refuse (403 `ADMIN_READ_ONLY`), or is admin upload allowed? Test documents current behaviour.
- **OQ-S11-2 (B):** a Cấp 1 of hr may upload into `finance-accounting` (any active category) — the doc
  then belongs to finance and the uploader cannot act on it. Restrict the upload category picker /
  server to the uploader's departments?
- Run `kb_reset.py --apply` (see §2) if the local wipe is still wanted.
- TECHDEBT proposals: P2 pre-v2 synonym groups with < 2 active members (fptshop 2033, 2035) — migration
  should report them like `synonym_sets_over_max`; P2 kb #3/#4/W2-C4/W2-C1 chat-quality reds (above);
  P3 `FAQ detail` (`GET /kb/faq/{id}`) has no `review_state` (only list items) — easy to misuse in tests /
  future screens; P3 `host-reranker` down on this machine during golden.
- Leftovers (synthetic, not serving): long_chau `KBLC…-G` docs (admin test, one per run) and one
  `KBLCPROBE…` doc created while checking OQ-S11-1; earlier lane docs in fptshop are removed by the lane
  cleanups (now on `/remove`). All are wiped by `kb_reset`.

## 9. Files changed in S11
App: `services/api/_kb_upload_rules.py`, `services/api/routes_kb_admin.py` (docstring),
`services/runtime/knowledge/doc_lifecycle.py`, `services/runtime/migrations/kb_lifecycle_v2.py`,
`services/runtime/ai/kb_synonym_sets.py`, `contracts/openapi/agentos-core.yaml` + `contracts/generated/*`
(regen), `services/ui-v2/src/lib/kbShorthandTypes.ts`, `services/ui-v2/src/lib/kbShorthandApi.ts`.
Tests: `services/tests/test_kb_lifecycle_v2_documents.py`, `test_kb_lifecycle_v2_schema.py`,
`test_kb_shorthand_v2.py`; e2e `kb-lifecycle-v2.spec.ts` (new), `kb-lifecycle.spec.ts`,
`kb-uat.spec.ts`, `kb-quality-wave-2.spec.ts`, `kb.spec.ts`, `helpers/kbUat.ts`,
`helpers/kbLifecycle.ts`, `playwright.config.ts`. Evidence logs: `tmp/s11/`, `tmp/e2e-local/`,
`tmp/kb-golden-runs/` (gitignored).
