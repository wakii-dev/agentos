# teach-compose-v2 — fix fx1 (review Pass 2: R2-4, R2-3)

> Agent fx1 · worktree `tmp/wt-golden` (branch `feat/v3-teach-compose-golden`) · 2026-10-23 · no commit, no kind.

## Files changed

| File | Why |
|---|---|
| `services/runtime/ai/process_ir/compile_dag.py` (424 → 486 LOC) | R2-4: approval placed at `before_step` + proof + pending |
| `services/tests/test_process_ir_compile.py` (+5 tests) | R2-4 tests (red when reverted) |
| `services/runtime/ai/eval/teach_compose_outcome.py` (**new**, 338 LOC) | R2-3: R-16 numbers + rule-phrasing runner |
| `services/runtime/ai/eval/teach_compose_run.py` | records `timings.propose_call_s` + `window{started_at,ended_at}` per case |
| `services/runtime/ai/eval/teach_compose_report.py`, `teach_compose_report_mean.py` | print R-16 beside strict; `--invocations`; v2/v1 p50 latency ratio |
| `services/tests/test_teach_compose_outcome.py` (**new**, 10 tests) | R2-3 tests |
| `services/tests/test_teach_compose_score_v2.py` (+2 asserts) | runner stores the R-16 inputs |

## R2-4 — `Approval.before_step` (fix at the compiler, generic)

- `_Compiler.governance`: each approval resolves its `before_step` element to its **entry node(s)** (`_entries`: nodes tagged with that `ir_element` not fed by another node of the same element — a step/output/pending = its node, a mapped source = its `map` head). `_gate_before` re-routes every edge into the entries through the gate (`p→X` ⇒ `p→gate→X`; a root target ⇒ the gate becomes the root). Two approvals on one step chain in IR order. Cards/nodes still come from the one factory `_mcp_compose.compose_tail` (its chain edges are discarded; wiring is per target).
- **Proof, fail loud** (`_prove_gates`): `mcp_policy.assert_approval_ancestor` (the canonical ancestor proof `mcp_gate` uses) at the action floor `L3` for every entry, plus a dominance check (no root reaches an entry once its gate is removed) ⇒ `ValueError` on a wiring defect.
- **Unknown target / question on the approval** ⇒ a pending node (D-6) with the asked reason, else `schema_invalid`; `expected_kind="approval"`, wired after the reports, and the notify follows the pending approvals (so it is held behind them until answered). It reaches `rule_questions` ⇒ activation waits (`open_rule_questions`).
- Notify still follows the reports. **AD-FX1-1**: a notify on a branch no placed approval precedes is not given an extra gate here — its extra recipients remain governed where they already are (`db_notify_extra_levels` at activate/publish + `notify_send.extras_approved`, R-15). Inventing a second gate would contradict "approve before X".
- Tests (`test_process_ir_compile.py`): gate between `stp_rec` and all its feeds (runnable via `build_workflow_definition`), gate before a mapped source's `map` head, two approvals chained, unknown/asked approval ⇒ pending + question, proof fires when wiring is broken. **Red when reverted**: HEAD `compile_dag.py` swapped in ⇒ 5 failed / 65 passed; restored ⇒ 70 passed.

## R2-3 — R-16 tooling

- **Latency**: `propose_latency` p50/p95 of `timings.propose_call_s` (turn-1 propose call only; older runs fall back to `propose_s − analyze_s`, labelled). `latency_ratio` v2/v1 ≤ 2 printed by `--mean` per (set, protocol).
- **Tokens/session**: `ai_invocations` has no session key on the `teach_ir.*` rows, so the join is the case's wall-clock `window`. Rows inside two windows ⇒ those cases `ambiguous` (never split) — **run with `--concurrency 1`**. Input = an export (CSV with header or JSONL), `--invocations`.
- **Rule compile coverage**: last draft; compiled = `stp_*` node whose spec runs a rule op (`teach_rule_check.RULE_KINDS`), pending = pending `stp_*` with `expected_kind=transform` (conservative). `None` for v1 drafts.
- **Rule phrasings**: `teach_compose_outcome phrasings` — each phrasing is taught as `render_description(phrasing + its sample header)`, extracted by the real `extract_process_ir` → `prepare_ir`, compiled + dry-run by `compose_from_ir` at the fixture `run_date` (10:00 default zone), last step frame vs expected (aggregate: row order + measure column name free, per the fixture convention). `--repeat 3` ⇒ mean; exit 1 under 0.9.
- **AD-FX1-2**: one new eval module (not split) — the four numbers share the record readers.

## Findings the runner surfaced (REQUESTS — not my files)

With the exact hand-written Rule IR (perfect extractor double), **45/47** phrasings pass the real compile + dry run; the 2 failures are pipeline gaps (pinned in `test_teach_compose_outcome._PIPELINE_GAPS`; fixing either turns that test red on purpose):
1. **P1 — rp33 `select_columns`** (`compile_rules.py`): lowered to transform rule `{"type": "select"}`, which the skill-spec contract rejects in `_run_contract_trial` (`'select' is not one of ['drop_rows','keep_rows','rename','cast','derive','fill','dedupe','normalize']`). The existing compile test passes only because it runs ops via `op_base` without the contract. Every taught "keep only columns …" becomes pending. Owner T-6 (compile_rules) or the schema owner.
2. **P2 — rp38 `strip_leading_zeros`** (`business_checks.py:216-222`): compile accepts the executor alias, but the D-8 check compares the raw name to `TRANSFORM_NORMALIZERS` (canonical values only) ⇒ `normalizer_unknown`. Resolve the alias the same way `compile_rules` does (one table, `_NORMALIZE_OP_ALIASES`).
3. (optional) **P3** `extract.py` meta carries no session id ⇒ tokens join by window only. Adding the session id to the `teach_ir.*` invocation metadata would allow a concurrency-independent join.

## Gates (real numbers)

- PG 5434, private template `agentos_v2_fx1_tmpl`, `-n 0`: `test_process_ir_*.py test_teach_compose_*.py test_mcp_gate*.py test_teach_rec_fin_question_gate.py` ⇒ **379 passed, 8 skipped** (skips = pre-existing `test_mcp_gateway_kind.py` "needs live tokens" and similar). Template + worker DBs dropped afterwards.
- `ruff check` clean on every touched file. Budgets: compile_dag 486/500, outcome 338/500, run 379/500, tests 498 and 178/800.

## T-13 — exact commands for the R-16 numbers

```bash
# 0. new eval module + compiler must be in the images
./scripts/deploy-fast.sh api worker

# 1. golden, mean-of-3, ONE case at a time (window join needs no overlap)
python -m services.runtime.ai.eval.teach_compose_run --protocol v2 --composer v2 --repeat 3 \
  --concurrency 1 --golden services/tests/fixtures/teach_compose_golden/cases_v2.json \
  --out data/teach-compose-golden/runs/<ts>-v2
#    same with the v1 composer (flag as T-13 already switches it) → --composer v1 --out …/<ts>-v1

# 2. export ai_invocations of the run window (inside the PG pod; no DSN leaves it)
kubectl --context kind-agentos exec -n agentos-infra postgres-postgresql-0 -- \
  psql -U <db-user> -d agentos -c "\copy (select created_at, feature, input_tokens, output_tokens \
  from ai_invocations where created_at >= '<run start UTC>') to stdout csv header" > data/teach-compose-golden/runs/<ts>-inv.csv

# 3. report: strict + R-16 (latency p50/p95, v2/v1 ratio ≤ 2, coverage ≥ 0.9, tokens/session)
python -m services.runtime.ai.eval.teach_compose_report --mean data/teach-compose-golden/runs/<ts>-v2 \
  data/teach-compose-golden/runs/<ts>-v1 --invocations data/teach-compose-golden/runs/<ts>-inv.csv \
  --out data/teach-compose-golden/runs/<ts>-report.md

# 4. rule phrasings through the real gateway/model (mean-of-3, exit 1 < 0.9); fixture via stdin
#    (services/tests is not in the image)
kubectl --context kind-agentos exec -i -n agentos deploy/agentos-worker -- \
  python -m services.runtime.ai.eval.teach_compose_outcome phrasings --phrasings - --repeat 3 \
  < services/tests/fixtures/teach_compose_golden/rule_phrasings_v2.json > data/teach-compose-golden/runs/<ts>-phrasings.json
```

Unverified (no kind used by fx1): the worker deployment name/`python` entry inside the image, and the `psql` user of the PG pod — check before running. Expect rp33/rp38 to fail until REQUESTS 1–2 land (ceiling 45/47 = 0.957).

---

## fix-fx2 — REQUESTS 1–2 landed (agent fx2 · 2026-10-23 · no commit, no kind)

### Files changed

| File | Why |
|---|---|
| `services/runtime/specs/schemas/operation_kinds.schema.json` | P1 rp33: `select` added to `transformRule.type` enum + its `then` shape (`columns[]` ≥1, item = fieldName or `{field, as?}`, additionalProperties false) — mirrors `operations/transform.py::_select` |
| `services/runtime/ai/process_ir/enums.py` (150 → 165) | P2 rp38: the ONE alias table `KEY_NORMALIZER_AS_TRANSFORM` + `transform_normalizer(name)` (moved from compile_rules) |
| `services/runtime/ai/process_ir/compile_rules.py` (492) | uses `transform_normalizer` (private `_KEY_NORMALIZER_AS_TRANSFORM` removed) |
| `services/runtime/ai/process_ir/business_checks.py` (248) | D-8 `_rule_normalizer_issues` resolves through `transform_normalizer` — no second list |
| `services/tests/test_process_ir_compile.py` (515) | new parametrized `test_compiled_rule_ops_pass_the_skill_spec_contract` (47 cases: every compiled phrasing validates via `validator._structural_errors`) |
| `services/tests/test_process_ir_validate.py` | normalizer-unknown test now uses a truly unknown name (`remove_accents`); new `test_rule_normalizer_executor_alias_resolves_through_the_one_table` |
| `services/tests/test_teach_compose_outcome.py` | `_PIPELINE_GAPS` removed; perfect extractor ⇒ **47/47**, mean 1.0, gate pass |

### Contracts
- `contracts/` does not copy the operation catalog (skill-spec.schema.json references it loosely) ⇒ no regeneration needed; `make contracts-check` ⇒ **OK, in sync**.
- `spec_fidelity._VALID_RULE_TYPES` (overlay sanitizer for legacy sketch rules) still lacks `select` — it only filters what a sketch overlay may ADD, not the compiled path; left as-is (see debt).

### Gates (real numbers)
- Red-when-reverted: HEAD schema ⇒ `contract[rp33]` 1 failed / 46 passed; HEAD business_checks ⇒ outcome 47/47 test + alias test 2 failed. Restored ⇒ green.
- Offline phrasings (perfect extractor, real compile + dry run): **47/47**.
- PG 5434, private template `agentos_v2_fx2_tmpl`, `-n 0`: `test_process_ir_*.py test_teach_compose_*.py` ⇒ **398 passed**. Wider schema consumers (`test_contract_validator`, `test_dag_validator`, `test_invariants_validator`, `test_skill_spec_schema_sot`, `test_skill_spec_validator`, `test_sot_closeout_a1*`, `test_spec_generator`, `test_transform_run_date_select`, `test_work_chain`) ⇒ green on their own. DBs dropped afterwards.
- `ruff check` clean on touched files.

### Debt (orchestrator → ledger)
- **P2 test isolation (pre-existing, proven on HEAD sources)**: running `test_dag_validator.py` before `test_process_ir_clarify.py` in one process ⇒ 3 clarify tests fail (`assert [] == [{'element_id': 'stp_clean', …}]` at `test_process_ir_clarify.py:327`); each file alone passes; same 3 fail with my 4 source files reverted to HEAD.
- **P3** `spec_fidelity._VALID_RULE_TYPES` is a hand mirror of the schema enum — derive it from `operation_kinds.schema.json` (like `specs/kinds.py`) so it cannot drift again.
