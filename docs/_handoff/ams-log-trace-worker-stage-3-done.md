# ams-log-trace-worker — stage 3 done (v1 gọn)

## Files
| File | Change |
|---|---|
| `services/runtime/workforce_seed/packs/ams-log-trace.json` | catalog = 56 seed rows (`method`→`http_method`, `process_step` column now `integer`, table 1.1.0); window optional + clipped; source tagging; VN timeline; sorted reply; `_comment[4]` updated |
| `tools/mcp_mock/fixtures/ict-log-read.json` | every hit path = an instance of a seed template; new scenario `00000TEST00000004` (rsa-ecom); one deliberately unknown path in 0002 |
| `services/tests/test_ams_log_trace_pack.py` | R-4 validator, shadow coupling, mock↔catalog resolution, window/clip, VN timeline (35 tests) |
| `services/tests/test_ict_log_library_defs.py` | `test_the_synthetic_records` follows the new paths + O4 |
| `services/tests/fixtures/workflow_golden/wf_ams_log_trace.jsonl` (+ `_broken`) | NEW, 8 cases + 1 broken case |
| `services/tests/test_ams_log_trace_golden.py` | NEW, 10 tests: files load, phrases exist in the mock, every conclusion, shadow on every case, R-8 pass offline, broken file exits 1, `no_tools` evidence |
| `services/runtime/ai/eval/workflow_golden_data.py`, `workflow_golden_score.py` | evidence item may be `{"conclusion", "no_tools": true}` (see decision A) |
| `services/tests/_golden_fake_engine.py` | sets run var `chain` = tenant, the same as `_run_start_service` (`inputs["chain"] = tenant_id`) (decision B) |

## Pack changes (steps 19 → 24, all existing skills)
- `s01a_scope` (column_derive): `max_ret`, `win_to` = window_to or as_of, `win_from` = window_from if ≥ floor, else floor, where floor = the later of (win_to − max_window_days, min(as_of − max retention, win_to)). `clipped` flag. Text outputs `win_from_text` / `win_to_text`. `bad_window` now fires only when from > to.
- `s01b_scope`: `search` is split on `clipped` (the second reason says the window was cut). The two rules stay mutually exclusive (tested).
- `s02_*` from/to read `s01b_scope.decisions.0.win_{from,to}_text`.
- NEW `s02t_<source>` ×4 (column_derive): adds `svc_path` = `/<source>` + path and `log_source`. NEW `s02c_catalog` (column_derive): `svc_template` = `/<service>` + template. `s04_identify` matches `svc_path` ↔ `svc_template`. **Why:** the seed has the same method+template in rsa_order and rsa_ecom (e.g. `POST /api/v1/order`), so a method+path-only match was `ambiguous` for every shared endpoint.
- NEW `s04c_timeline` (column_derive, `column_formats ts = %Y-%m-%dT%H:%M:%S.%fZ`): `ts_vn` = ts + 7h. The result table now uses `s04c_timeline` (`Giờ (Việt Nam)`, `Nguồn` = log_source).
- `s07_reply`: lines are sorted by ts and show VN time (UTC is the fallback when `ts_vn` is empty). The reply includes the effective window. **Bug fixed:** the stage-2 expression iterated the frame ENVELOPE dict (`col['actions']`), so the lines were never rendered; it now reads `map_value('records', …)`. The degrade reason of `s04_identify` contained a raw `${…}` that is never rendered; it is now plain text.

## Gaps closed (from S2-B)
- **#6 VN time + sort:** done (reply + timeline table). The result table keeps the source order because no sort op exists; only the reply is sorted.
- **#2 R-15 window:** optional, derived from as_of minus retention, clipped instead of stopped.
- **#10 R-4 validator:** test-enforced. Catalog rows carry `source_ref`. `reviewed_by` is empty in all 56 rows, so the test requires every tenant to run in `shadow`.

## Still gaps
- Unchanged from stage 2: #1 run clock (`as_of` is an input), #3 retention per env, #4 round 2, #5 time-window match, #7 anomaly rules, #8 model summary, #9 reuse of stored logs, #11, #12 RAI (A must sign; not created).
- `process_step` comes out of the left merge as float (`1.0`): an int column with nulls. The golden `== 2` passes, but `keyed_reconcile` with an int `expected_events.process_step` has not been checked.
- `claim_contradicted` / `no_log_coverage` are not golden cases. The run form has no table input to send `expected_events`, and no tenant lacks registry rows. Both are pinned only through the rule tests.
- `searched_sources` reads 4 on a `missing_anchor` conclusion (scope is computed before the anchor check). This is cosmetic and pre-existing.
- Not checked: whether the real aegis `ts` has millis + `Z`. If it does not, `ts_vn` is empty and the reply falls back to UTC.

## Decisions taken (orchestrator/B to confirm)
- **A. `no_tools` evidence (eval harness, generic):** missing_anchor and log_expired stop before any tool by design. Under "evidence = tools called" (≥ 1) they could never reach evidence_rate 1.0. The new form is fail-closed: it is backed only when the case's run called NO tool. Validated as tools XOR no_tools. Red on revert: without it, 6 golden tests + 2 `test_workflow_golden_run` param cases fail.
- **B. Fake engine `chain`:** the real engine stamps `chain` = tenant. The fake engine did not, so `${chain}` (s01a) failed offline.

## Verification (local, 2026-11-05)
- json.tool on pack + fixture: OK. Golden jsonl: 9 + 2 lines parse.
- `ruff check` on 6 touched py: All checks passed.
- Exit-gate pytest (pack, ict-log defs, mock catalog, path_template_lookup, golden), `--noconftest`: **336 passed**. Plus workflow_golden_run / pack_sync_plan / dwf_pack_lint / display_labels: 359 passed.
- Offline golden: `wf_ams_log_trace` PASSED (decision_strict 1.0, evidence 1.0, 0 writes, 0 PII). `_broken` exit 1 (decision_strict 0.0).
- Regression check over the 46 test files that use the fake engine / scorer: 38 failed + 24 errors (`pg_conn` fixture). The failing list is identical with my 3 shared-file edits reverted (except my new tests), so stage 3 adds no new failure. The failures are in other packs (`s1_w1`, `s2_h6`, `s3_h7`, `s3_w6`, …): handoff refusals and similar.
- `pack_lint.py ams-log-trace.json`: 1 finding, `[rai]` only.
- `wf_readiness.py --workflow wf_ams_log_trace`: 6 missing · 18 unknown · 40 ok. Missing = verified_against ×4 (mock), e2e_lane, rai. `golden` no longer missing.
- `secret-scan.sh` on 10 touched files: CLEAN 0/0/0.
- Not checked: pytest PG, EKS deploy, E2E lane, real golden through the ingress. These are waived for now under G13 (local-overrides) and will run at the pre-commit/MR gate.
