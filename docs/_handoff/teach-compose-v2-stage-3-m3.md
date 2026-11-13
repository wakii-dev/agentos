# teach-compose-v2 — Stage 3 m3 (f15 REQUESTS + re-measure on kind)

> 2026-10-23 · agent m3 · worktree `tmp/wt-golden` (branch `feat/v3-teach-compose-golden`, HEAD 03184f94 + f15 + m3, **uncommitted**).
> Kind lock held 07:47:36 – 08:33:26 (one hold, released by trap). Script + raw outputs:
> `/private/tmp/claude-501/-Users-koi-Documents-workspaces-agentos/3b61444f-5af8-41ce-8387-4e0daf39a31a/scratchpad/tcv2m3/`
> (`kind.sh`, `kind.log`, `runs/`: `g-v2v2/run-{1,2,3}`, `h-v2v2/run-{1,2,3}`, `report-{golden,heldout}.txt`,
> `causes-{golden,heldout}.txt`, `pending-{golden,heldout}.txt`, `phrasings.json|err`, `api-metrics-*.txt`, `inv.csv`, `lane-*.json`).

## PART 1 — f15 REQUESTS executed

| Request | Change |
|---|---|
| R1 contract reason `sample_unbound` | `contracts/schemas/process-ir.schema.json` `ProcessIrPendingReason` += `sample_unbound` (+ description); `make contracts-gen` → py/ts/rs regenerated; `git add contracts` (staged only); `make contracts-check` **OK**. `process_ir/enums.py` `PendingReason.SAMPLE_UNBOUND`. `process_ir/derive.py::_ask_unbound` now uses it (was `SCHEMA_INVALID`, AD-F15-3 retired). No other new reason was introduced by f15 (`map_param_missing`, `source_from_upload` etc. are issue codes, not reasons). |
| R1 Portal copy | `services/ui-v2/src/components/teach/teachPendingModel.ts` `PENDING_REASON_COPY.sample_unbound` = "Chưa rõ nguồn này dùng file mẫu nào trong các file bạn đã tải lên." (the existing contract-parity test forces it) + a test that it is not the fallback. Guides: one sentence each in `docs/guide/user-guide.html#teach-pending-steps` (VN) and `docs/guide/agentops-user-guide.html#s3-pending-steps` (EN). |
| R2 lane security | `scripts/e2e/teach_recorded_v2.py::record_compose` records a new check "bản nháp không hỏi thông tin đăng nhập" — fails the case on any `questions.credential`. New `services/tests/test_teach_recorded_v2_lane.py` (2 tests, imports the lane module side-effect free). |
| tests updated | `test_process_ir_metrics.py::test_pending_reasons_match_d6`, `test_process_ir_schema.py::test_pending_reason_enum_matches_spec_d6` (+`sample_unbound`); `test_process_ir_derive.py` asserts `q["reason"] == "sample_unbound"`. |

**Tests (real numbers)**: PG 5434 private template `agentos_v2_m3_tmpl`, `-n 0`: `test_process_ir_*.py` + `test_teach_compose_*.py` + lane test ⇒ **421 passed, 0 failed** (44 s); template + worker DBs (`agentos_v2_m3_tmpl`, `agentos_flip_teach_m3`, `agentos_flip_v2_m3`) dropped. ui-v2 `npm run check:fe` exit 0; `npm run test` **140 files / 1230 tests passed**. `ruff` clean, `lint-guardrails.sh` BLOCK=0, `secret-scan.sh` new test file CLEAN.
**Red-when-reverted** (one revert at a time): derive reason → `test_process_ir_derive` 1 failed; enum member removed → `test_process_ir_metrics` 1 failed; lane credential check neutralised → lane test 1 failed; TS copy removed → `teachPendingModel.test.tsx` 2 failed. **4/4 RED**, all restored.

## PART 2 — measurement (kind, one hold)

### Deploy evidence
- `./scripts/deploy-fast.sh api worker ui-v2 bff` — **no `--helm`** (values unchanged since 03184f94; no secret.yaml symlink used). All rolled out, 0 restarts.
- **MD5 local = api = worker: OK for all 16 `process_ir/*.py` (incl. new `derive.py`) + `llm_openai_compat.py`.**
- Pod env api AND worker: `LLM_STRUCTURED_OUTPUT_{HEAVY,LIGHT,STANDARD,VISION}=json_schema` (helm state from m2 intact).
- Flags restored: `teach.compose_v2` fptshop OFF, long_chau OFF (read back after). Notify domain `example.test` already allowed (no change).
- Quotas (local Redis, test tenant `long_chau` / user `admin.platform` only): reset `uploads` before each of the 6 runs; `sessions` reset at 08:17:27 (71) and 08:26:10 (58); `chat_user:admin.platform` reset at 08:17:27 (32). No 429.

### Lanes (`scripts/e2e-local.sh --only …`)

| Flag | Lane | m2 | **m3** | Remaining failure |
|---|---|---|---|---|
| ON v2 `tmp/e2e-local/20261023-074851-20397` | teach_recorded | 9/13 | **12/14** | unmatched ✓, **credential ✓ (none asked)**, pending ✓ — ✗ shape: top `[map, merge, report, notify]`, BI source + clean + reconcile steps never extracted (G-S1) |
| | teach_recorded_generic | 9/13 | **11/14** | ✗ pending `stp_clean_ton_kho` (rule spec missing, G-R1), ✗ shape: aggregate/rename/reconcile not extracted (G-S1) |
| | mcp_onboarding | 5/7 | 5/7 | unchanged — T-2 proposal lacks the mcp read step (`gate_0_approval` only) |
| | device_recon | 2/4 | 2/4 | unchanged — lane not protocol-aware (`next()` StopIteration, rc1 R4) |
| OFF v1 | teach_recorded / generic | 55/55 ×2 | **55/55 ×2 PASS** | — |

### Rule IR validity (json_schema)
- api `/metrics` cumulative (lanes + golden + held-out, fresh pods): rule `valid 136 · repaired 22 · question 24` ⇒ **valid-or-repaired 158/182 = 86.8 %** (m2 91.3 %); structured output rule `ok 222 · truncated 6` (2.6 %, m2 4.5 %). Every other element 100 % valid. Consensus: source split 13/159, param split 15/159.
- Phrasings (worker pod, in-process): rule valid 126 · repaired 9 · question 9 ⇒ **135/144 = 93.8 %** (= m2); json_schema ok 162, 0 truncation.
- Dry run (api): `pass 195 · fail 41` (m2: `pass 6 · no_rows 102`) — **F1/H1 confirmed fixed on kind**.

### Rule phrasings (47 × 3)
**rate 0.7234 / 0.7234 / 0.7234 — mean 0.7234 (m2 0.0), gate FAIL** (threshold per spec). 34/47 pass deterministically. Fails (13): pending 6 (rp14, rp23, rp29, rp32, rp44, rp47), `rows differ` 3 (rp05, rp30, rp45), `columns differ` 2 (rp24 derived column name ≠ expected; rp25 derive not applied), `no step frame` 2 (rp16, rp26 = nothing extracted).

### Golden v2 / held-out v2 (protocol v2, composer v2, concurrency 1)
`teach_compose_report --golden <set> --mean run-1 run-2 run-3 --gate-composer v2 --invocations runs/inv.csv`

| set | draft-strict mean (runs) | executable-strict mean / min / stdev | lenient | rule coverage | R-16 | gate |
|---|---|---|---|---|---|---|
| cases_v2 (23) | **0.4203** (.4348/.4348/.3913) | **0.1159** / 0.0870 / 0.0251 | 0.8794 | 0.75 (57/76) | propose p50 1.76 s · p95 5.43 s · tokens/session mean 79.7 k (69/69 attributed) | **FAIL** |
| heldout_v2 (24) | **0.2917** (×3) | **0.1667** / 0.1667 / 0 | 0.8385 | 0.75 (69/92) | p50 1.53 s · p95 2.41 s · 83.2 k (70/72) | **FAIL** |
| m2 (before f15) | 0.2754 / 0.2917 | 0.0000 / 0.0000 | 0.7512 / 0.8132 | 0.646 / 0.745 | | FAIL |

Executable passes: golden tc03 (map), tc16 ×3, tc23 ×1 (flipped); held-out 4/24 each run. `questions.credential` = **0** in all 141 case-runs. Non-product: hv19 runs 2–3 `from-requirement 503 DEPENDENCY_UNAVAILABLE` (v1 analyzer, pre-existing since rc1).

## Failure groups (gate FAIL ⇒ ALL failures grouped; no product fix in this task)

Executable-strict failed checks (case-runs): **golden** edges 43 · roles 40 · pending_after_answers 35 · node_count 28 · questions_answered 19 · device_single 8 · map_items 7 · typed_params 6 · dry_run 4 · device_map 3. **held-out** edges 40 · node_count 30 · roles 28 · pending 27 · typed_params 13 · device_single 12 · questions_answered 11 · map_items_not_observable 10 · forbidden_role 3 · notify_extras 3 · completed 2.
Pending nodes after answers by question (`runs/pending-*.txt`, golden / held-out):

| # | Group (count g/h) | Example | Root (layer · file:line) | Why the design allows it |
|---|---|---|---|---|
| G-R1 | Rule IR answer schema-invalid after one repair ⇒ "Em chưa ghi nhận được rõ phần quy tắc…" (8 / 10) | tc11 derive "Tồn cuối = đầu + nhập − xuất", tc18/19 vague filters, hv07 "quá 3 ngày tính tới ngày chạy", hv23 weighted score | Context/Validation · `extract.py:155-178 _ask_once` (one repair) → `prompts.py:386` copy; residual AST misses as m2 (`derive/expr/if/arg`, nested `cmp`) + truncation 6 | the Rule IR expression grammar (arith/date-diff/conditional) is hard for the model in one shot; no deterministic decomposition of expressions; ambiguous cases (tc18/19/21) are SUPPOSED to ask, but the question is generic and the golden's scripted answer does not match it |
| G-R2 | Reconcile spec missing keys/compare cols ⇒ `spec_missing.reconcile` (6 / 0) + reconcile dry-run fail fallback (6 / 3) + `column_missing 'Số tiền'` (5 / 0) | tc01 "khớp theo ký hiệu + số hoá đơn, lệch > 1.000đ", tc12/17 "khớp theo mã số BHXH / email", tc05/tc13 compare col `Số tiền` absent | Context · reconcile spec extraction (step call, `extract.py:409`) → `assemble.py:83` / `compile_dag.py:61,313` / `compose.py:74` fallback | key/compare columns of TWO sources are named in the person's words, not in either header; no deterministic column grounding across both stream headers (cf. v1 `join_keys` heuristics); the dry-run fail detail is not surfaced (fallback copy names nothing) |
| G-R3 | Rule changes nothing / removes all rows (rule_no_effect 6 / 6, rule_needs_values 2 / 6) | tc01 "tải báo cáo BI" extracted as a clean STEP besides its source; hv16 `Lý do == 'Lỗi nhà sản xuất'` → 0 rows; hv15 dedupe by name no effect | Context · step extraction (`extract.py:409`; step kinds in `prompts.py`) + rule value grounding (`extract.py` rule_job candidates) | an acquisition sentence becomes a transform step (no dedup of a step whose evidence equals a source's evidence); literal values not snapped to the sample's candidate values |
| G-S1 | Under-/over-extraction of steps/sources ⇒ edges, roles, node_count (node_count over 9 / under 7 in the 8-per-set sample), device_single 8 / 12 | lane teach_recorded: steps 4–6 of an 8-step numbered text missing (BI source, clean both sides, reconcile); lane generic: aggregate/rename/reconcile missing; hv04 extra `report_output` (forbidden_role) | Context · `extract.py:405-410` — STEP is ONE call (k=1, no consensus) and its `inputs` enum is narrowed to the sources the source call returned (`prompts.py:165-168`); a source missed by the source call makes every step reading it inexpressible except as a dangling step id | recall of the source call caps the step call; nothing cross-checks the numbered/sentence structure of the instruction against extracted elements; output governance does not drop an unrequested report (`governance.py:216`) |
| G-A | Arity: N-way join / single-input reconcile (4 / 1) + `join cần 2 nguồn vào, nhận 3` (1) | tc11 "Ghép 3 bảng theo mã hàng", tc20, hv24 | Orchestration · `compile_dag.py:291` arity check; `assemble.py:88` | the compiler has no N-way join (chain of binary joins) and the step call cannot reference a source it did not get (G-S1) |
| G-P | Params: relative date missing (typed_params 6 / 13), map items not enumerated (map_items 7, map_items_not_observable 10) | tc04/07, hv01/05/11/24; tc04 "5 shops" ⇒ 1 item, tc08 12 months ⇒ 2 | Context · param call (`extract.py:403`, consensus split 15) + `derive.py` map completion takes `map_over.values` as given | counts ("5 cửa hàng", "12 tháng") are not expanded into items and the period phrase is only paired when the model already produced two date params (`period_pair_from_grammar`) |
| G-O | Output columns not in data (4 / 0) | tc08, tc23 output names columns of the merged map stream | Validation · `assemble.py:93` column check on map fan-in output | output column check reads a header the fan-in does not carry (map body header vs concat) — needs a look at `stream_columns` for `MAP_FAN_IN` |
| G-X | Unsupported source acquire `mcp` (3 / 0) | tc05 "sổ phụ" | Orchestration · `compile_dag.py:176` | no MCP acquire compile path in v2 (the mcp_onboarding lane fails for the same reason) |
| G-N | Notify extras (0 / 3) · tolerance business check (0 / 3) | hv18 extra recipient `bao.ve@…`; hv21 "dung sai 5 chưa được nêu" | Governance · `governance.py` recipients; `business_checks.py` tolerance | scorer expects them absent / the tolerance IS in the text — check evidence location of the number |

Order of impact (my read): G-S1 (structure) > G-R2 (reconcile) > G-R1 (rule IR) > G-P > rest. F6 (Rule IR answers) from f15 = G-R1.

## Decisions
- **AD-M3-1** `sample_unbound` is its own contract reason (supersedes AD-F15-3); Portal copy names the gap without the file list (the question text carries the files).
- **AD-M3-2** the lane fails on any credential question (security), independent of `unmatched`; checked by a unit test since lanes only run on kind.
- **AD-M3-3** measurement deployed without `--helm` (values unchanged); the Rule IR / dry-run counters are cumulative from the fresh pods (start scrape had none).

## Debt (orchestrator → ledger)
- P2 eval: pending-node dry-run fail detail is not in the run record (`compose.py:74` fallback copy) — group G-R2 needs the session IR, which `--cleanup` deletes; keep `process_ir.issues` in the record.
- P2 lanes: `device_recon` and `mcp_onboarding` not v2-aware (unchanged since rc1/m2).
- P3 `causes.py` prints 8 examples per check — counts in the table are exact, examples are samples.

## Requests
1. Orchestrator: spec sync (§Tasks R1/R2 of f15 done; AD-M3-1…3; Reviewer Log for the m3 numbers).
2. Next fix stage (B to prioritise): G-S1 (step call reads only extracted sources; no structure cross-check) and G-R2 (reconcile key/compare column grounding on both headers) — both Context tier.
3. `git add` of the PART-1 files beyond `contracts/` is left to the orchestrator (only `contracts/` was staged, as instructed).
