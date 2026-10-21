# kb-v2-port — S3 · T-18 done (eval gates, R-24)

> Branch `feat/v3-kb-v2-port` (worktree `tmp/wt-kb`). Not committed, not deployed. Owner: KhoiPD@fpt.com.
> Harness component: **Validation** (release gates, golden runner and scorer, lanes).

## Method
v2 `a51e47ba` eval files were copied verbatim and renamed with `scripts/codemod/apply_naming_map.py`. Then the v3 edits below were applied.
`git log` shows that v3's copies had only the init codemod, except `kb_golden_run`. That file had two v3-only changes, and both were re-applied: the `agentos.test` TLS host (2bee369) and the TD-0305 `MODEL_TIERS` cost (8819e24).
Codemod over-reach was reverted: "independent agent/skill/worker" → "author", `ho-agentos-infra` → `agentos-infra`, and `ci-worker-v2.frt.vn` → `kb.example.com`. The T-20 legacy-name gate is green.

## Files
**Ported new (v2-only):** `ai/eval/{thresholds.yaml, kb_eval_auth, kb_eval_db, kb_feedback_lane, kb_tool_calc, kb_golden_followup, kb_golden_quota, kb_golden_tiers, kb_golden_synth_guard, kb_golden_synth_parse, kb_golden_synth_split}.py`.
**v2 delta:** `kb_golden_{build,dialog,dialog_rules,probes,report,run,score,sheets,synth,synth_pack}.py` and `kb_release_check{,_steps}.py`.
**New (v3):** `ai/eval/kb_release_check_parity.py` (127 LOC).
**Tests, ported:** `test_kb_{eval_db_guard,feedback_lane_seeding,feedback_regression_fixture,golden_build,golden_infra_rate,golden_quota,golden_run_password,release_gate,retrieval_bench,t18_metrics}.py`, plus the v2 versions of `test_kb_{golden,golden_dialog,golden_synth,release_check}.py` with the v3 tests re-added.
**Tests, new:** `test_kb_release_check_parity.py` (12), `test_kb_tool_calc.py` (8), and `test_kb_golden_tiers.py` (4). The last holds the `tier_shares` / `_cache_tier_card` tests from v2's `test_kb_guard_sampling`; that file is owned by T-1, so they live here instead.
**Outside the list (one-line v2 delta):** `test_sot_guard.py` and `test_config_sot_p5_clean.py` add the `kb_golden_run.py` env allowlist entry that v2 already has. Its R-11 reason: `KB_CHECK_PASSWORD` is read once in `main()`.

## v3 decisions (each test goes red when its change is reverted; checked by mutation)
1. **OQ-9:** `excl_qa_sheet` verdict floor changed from 0.98 to **0.9656**, which is min(v2 0.9770, 0.9756) − 0.01. 0.98 remains the target (debt below).
2. **R-8:** new gate `golden_single_turn_excl_qa.fabricated_number_max: 0`, the number-grounding check. v2 measured 0 on that cohort. Overall `fabricated_number` (v2: 163 / 159) and `tool_grounded_rate` are reported as informational only.
3. **v2 parity (spec §Verification, ADR-0057 ±1 point):** new `parity:` block in `thresholds.yaml`. It holds the v2 wave-4 corpus-A numbers per seed (11 / 23, `--limit 200`), with the golden pinned by sha256 to the sanitised `conversations.jsonl` (`03c49dd0…`). The gate reads `golden-single_turn/run.json`:
   - golden matches → one PASS/FAIL row per metric, with floor = v2 − 0.01;
   - golden matches but a different seed or limit → NOT_CHECKABLE (exit 1);
   - another corpus (e.g. `baseline_v1`) → informational only.

   Multiturn parity reads the new report section `golden_single_turn_multiturn` (`by_kind.multiturn`), which is how v2 reported its number.
4. **100 % citation on answered turns:** `citation_present_on_answered_min: 1.0` is kept on both golden lanes.
5. `kb_golden_run.DEFAULT_BASE` is now `https://agentos.test:8443/api` (v2: `agentops.test`).
6. One golden default, `kb_golden_probes.GOLDEN_DIR = services/tests/fixtures/kb_golden/`, used by the runner, the scorer and `GOLDEN_SETS`.
7. `MODEL_TIERS` / `model_turns` moved to `kb_golden_tiers` to keep the runner at 500 LOC.
8. `kb_tool_calc._connection` now goes through `kb_eval_db.assert_throwaway_dsn` (R-39): the lane seeds rows, so it refuses the live database.

## Gate table (`thresholds.yaml`: 23 fixed gates + 4 parity rows; `kb_release_check --run` exits 1 on any FAIL or NOT_CHECKABLE)
| Report | Gate |
|---|---|
| golden_single_turn | strict ≥ 0.92 · leaks ≤ 0 · citation_on_answered ≥ 1.0 · infra_status_rate ≤ 0.05 |
| golden_single_turn_excl_qa | strict ≥ **0.9656** (OQ-9) · leaks ≤ 0 · **fabricated_number ≤ 0** (R-8) |
| golden_single_turn_paraphrase | strict ≥ 0.80 |
| golden_single_turn_dialog / golden_multiturn_dialog | multiple_openers ≤ 0 · artefact_labels ≤ 0 · body_voice_hard_excl_third_person ≤ 0 |
| golden_multiturn | strict ≥ 0.88 · leaks ≤ 0 · citation ≥ 1.0 · infra ≤ 0.05 |
| feedback_regression | case_pass_rate ≥ 0.90 · regressed_cases ≤ 0 |
| tool_calc | calc_accuracy ≥ 1.0 · fabricated_number ≤ 0 |
| kb_smoke | leaks ≤ 0 |
| **parity** (corpus A, s11 / s23) | strict ≥ 0.95 / 0.9599 · excl_qa ≥ 0.967 / 0.9656 · multiturn ≥ 0.9246 / 0.9288 · paraphrase ≥ 0.865 / 0.9275 |

Lenient accuracy, `answered_from_qa_sheet`, latency and errors stay informational (strict and lenient are reported separately, never merged).

## Gate (checked)
- PG **5434**, `-n 0`. The 13 target tests (`test_kb_display` ×6, `test_kb_number_grounding` ×6, `test_kb_faq_derived::test_tau_…`) **pass**.
- All 41 test files that import `ai.eval` / `kb_golden` / `kb_release`, plus the 3 target files: **1107 passed, 4 skipped, 3 failed**. Two of the failures were the SoT allowlist, now fixed: those two files give 72 / 72 passed. The third is the pre-existing environment-gated `test_retrieval_eval::test_real_provider_is_not_mock` (stage-2 handoff).
- Red when reverted: the parity hook, the R-8 gate, the OQ-9 floor, the tool_calc DSN guard, `DEFAULT_BASE`, the TD-0305 cost, the `agentos.test` TLS host and the golden default each turn ≥ 1 test red.
- `ruff check` is clean. `lint-guardrails.sh --staged` and `secret-scan.sh --staged` were run on my 41 files through a temporary `GIT_INDEX_FILE`, so the real index was untouched: **ALL CLEAN**, BLOCK=0.
- Nothing was run against a live endpoint.

## S4 run commands (T-21; kind ingress, warm second run counted)
Until A signs off OQ-4, the golden is `tmp/kb-golden-sanitised/` (not in git). The tracked default `services/tests/fixtures/kb_golden/` is still empty.
```bash
export KB_CHECK_PASSWORD=demo  G=tmp/kb-golden-sanitised  EV=tmp/kb-release-s4-A-s11   # repeat with s23 / SEED=23
B=https://agentos.test:8443/api  SEED=11  U="--user-for fptshop=finance.approver"
# 1. health · auth · kb-smoke · guard R-7 (card #2) → $EV/kb-smoke-scores.json, guard-*.json
.venv/bin/python -m services.runtime.ai.eval.kb_release_check --base-url $B --user finance.approver \
  --guard-base-url <card-2 guard /v1> --guard-model google/gemma-4-E4B-it --skip golden --out $EV
# 2. golden corpus A: cold run (discard), then the official warm run
for d in $EV-cold $EV/golden-single_turn; do .venv/bin/python -m services.runtime.ai.eval.kb_golden_run \
  --golden $G/conversations.jsonl --out $d --base-url $B --limit 200 --sample-seed $SEED \
  --concurrency 3 --max-cost-usd 5 $U; done
.venv/bin/python -m services.runtime.ai.eval.kb_golden_score --golden $G/conversations.jsonl --run $EV/golden-single_turn --dialog-gate
# 3. multiturn file (fixed floor 0.88; parity uses by_kind.multiturn of step 2)
.venv/bin/python -m services.runtime.ai.eval.kb_golden_run --golden $G/conversations.multiturn.jsonl \
  --out $EV/golden-multiturn --base-url $B --limit 60 --sample-seed $SEED --concurrency 3 --max-cost-usd 5 $U
.venv/bin/python -m services.runtime.ai.eval.kb_golden_score --golden $G/conversations.multiturn.jsonl --run $EV/golden-multiturn --dialog-gate
# 4. deterministic lanes on a THROWAWAY migrated PG (5434 test DB; the live app DB is refused)
.venv/bin/python -m services.runtime.ai.eval.kb_tool_calc --out $EV --dsn "<throwaway 5434 DSN>"
.venv/bin/python -m services.runtime.ai.eval.kb_feedback_lane --out $EV --dsn "<throwaway 5434 DSN>" \
  --baseline services/tests/fixtures/kb_feedback_regression/baselines/feedback-regression-seed$SEED.json
# 5. ONE verdict (exit ≠ 0 on any miss) + compare with v2
.venv/bin/python -m services.runtime.ai.eval.kb_release_check --run $EV
.venv/bin/python -m services.runtime.ai.eval.kb_golden_report --compare \
  /Users/koi/Documents/workspaces/frt-aix-bo/data/knowledge-base/golden/runs/20261021-w4-A-s200-seed$SEED-r2 $EV/golden-single_turn
# baseline_v1: same steps 2–3 with --golden $G/baseline_v1/conversations.jsonl into its own EV (parity reports informational)
```

## Debt (for the ledger; the orchestrator owns TECHDEBT.md)
- **P2:** raise `excl_qa_sheet` back to the 0.98 target once the H100 runs hold it on both seeds (OQ-9).
- **P2:** `kb_golden_build --out` still defaults to v2's `data/knowledge-base/golden`, and v3 has no `data/`. Point it at `tmp/` when the golden is rebuilt.
- **P3:** `kb_golden_run.py`, `kb_golden_score.py` and `kb_release_check_steps.py` are each at the 500-LOC budget, so the next change must split them.
- **P3:** step mode (`kb_release_check` without `--run`) has no `--sample-seed`. Parity is therefore checked through the evidence-dir flow above, not by the one-command mode.
- **OQ-4 dependency:** the parity sha pins the sanitised corpus A. If the sanitiser is re-run with different rules, update `parity.baselines[0].golden_sha256` (the parity rows then fall to informational, and the sha mismatch is visible).
