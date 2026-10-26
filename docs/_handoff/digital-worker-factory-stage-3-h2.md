# digital-worker-factory — Stage 3 H2 "Sàng lọc ứng viên" (WF-HR-04, HIGH RISK) — 2026-10-25

> Owner KhoiPD@fpt.com · worktree `tmp/wt-factory-lib`, branch `feat/digital-worker-factory-lib` · **not committed** · no kind.
> Harness: **Validation** (deterministic scorer + disparity check on every run, fail loud) · **Governance** (HR approval on
> every shortlist, no auto-reject, follow-up declared as library DATA + lint gate, RAI signed, no waiver) · **Security**
> (minimal fields, sensitive-attribute lint, personal-data LLM guard) · **Context** (generator rule reads the library).
> Orchestrator decision (a), 2026-10-25: H2 owns the generator files, `_pack_from_template_finish.py`, `pack_lint.py`,
> `library-hr.json`, `_golden_fake_engine.py` for this stage.

## Result
| Workflow | Steps | Status requested | Why not published | Missing |
|---|---|---|---|---|
| `wf_hr_04` | s01 dataset_read (pool) · s02 OCR CV ảnh (optional, guarded) · **s03a** scorer · **s03b** outcome · **s03c** group lookup · **s03d** disparity (4/5) · s04 shortlist file (guard: no adverse impact, else degrade) · s05 HR approval | `tested` | candidate pool `hr_candidate_pool` does not exist (H1 `wf_hr_01` held); DPIA does not cover CV data; candidate notice text missing (RAI conditions) | real criteria per JD, group definition, notice text (OQ-H2-1..4); OCR result → scoring table (gap, ledgered) |

Gates (real output):
- in-process regenerate (H2 stem only) → **my drift: none · other drafts drifting: none**; mapping report regenerated.
- `pack_lint.py packs/hr-h2-candidate-screening.json packs/library-hr.json` → **OK 0 findings** each (signed RAI clears L3);
  `pack_lint` over every `packs/*.json` → 0 findings anywhere, **0 `follow_up` findings**.
- goldens on the fake engine: `wf_hr_04` passes in **fptshop and long_chau** (decision_strict 1.0, evidence 1.0,
  unapproved writes 0, pii 0); `wf_hr_04_broken` **exits 1**.
- PG :5434 (mutex): seed installs `wf_hr_04.<tenant>` as `tested` in both tenants; publish **refused `llm_data_class`** on an
  external tier → `self_hosted_llm` → **published** in both tenants (no MCP ⇒ no credential to bind; the personal-data
  guard is the gate).
- ruff clean · `legacy_name_gate` rc 0 · `secret-scan.sh` (all my files) `BLOCK=0 WARN=0 INFO=3 CLEAN`.

## Generic mechanisms (generic tier, no skill id in code — R-3 grep green)
1. **Follow-up declaration (library DATA).** `criteria_evidence_score@1.0.1` (`library-hr` **1.2.0**; 1.0.0 and every other
   entry byte-identical) declares `spec.provenance.follow_up`:
   `{id: disparity_check, reason, steps: [{definition, suffix, title, inputs: {"<in>": "${@self|@prev.<out>}"}, author_inputs}]}`
   = `column_derive` (outcome) → `table_lookup` (group; `reference` authored) → `group_pass_rate` (disparity).
   Shape validated fail-loud on library load (`_pack_from_template_library.follow_up_problem`).
2. **Generator** (`_pack_from_template_parts._follow_ups`): after ANY part whose definition declares a follow-up, its parts in
   order; `fill` binds `@self` (declaring step) / `@prev`, writes `TODO_AUTHOR` for `author_inputs`, sets the title. Proven on
   a synthetic declaration on an unrelated definition (`rule_check_summary`).
3. **Lint `follow_up`** (`scripts/_pack_lint_follow_up.py`, wired in `pack_lint.py`): a usage of a declaring skill (newest
   declaring version applies to EVERY version — 1.0.0 cannot slip past) needs each declared step, exactly wired, unguarded.
4. **Golden dataset double** (`services/tests/_golden_fake_datasets.py`, wired in `_golden_fake_engine.py`): `dataset_read` /
   `dataset_store` activities on a pseudo mock server **`agentos-dataset`** — rows from the golden case
   `mock.records["agentos-dataset"] = [{dataset_id, rows, period?, tenant?}]`; calls counted
   (`agentos-dataset.dataset_read|dataset_store`) so conclusions cite it as evidence; unknown dataset / other tenant ⇒ error.
5. **Overlay `config`** (`_pack_from_template_finish.STEP_KEYS` += `config`, merged by key) — for H1/H8 dataset_sink markers.
6. `_pack_from_template_build.py` was at its 500-LOC budget: library loading split into **new**
   `_pack_from_template_library.py` (re-exported; build now 423).

## Contracts / shapes
- `criteria_evidence_score@1.0.1(candidates; candidate_key, evidence_columns, criteria)` → `scores` (every candidate, evidence
  columns + `criteria_met`, `criteria_reasons`, `criteria_met_count`), `duplicate_candidates` — same ops as 1.0.0.
- `s03b column_derive(rows=${s03a.scores}; derivations=[{as: dat_moi_tieu_chi, expr: criteria_met_count >= 3}])` → `rows_derived`.
- `s03c table_lookup(rows=${s03b.rows_derived}, reference=${s01.frame}; left_on/right_on=[ma_ho_so])` → `rows_mapped` (left join).
- `s03d group_pass_rate(results=${s03c.rows_mapped}; group_column=nhom_do_luong, outcome_column=dat_moi_tieu_chi)` →
  `pass_rates` (group, candidates, passed, pass_rate, impact_ratio, four_fifths_ok), `adverse_impact` (`duoi_nguong_4_5`).
  A candidate without a declared group forms a `null` group (counted, can be flagged).
- `s04_report` guard `not s03d_disparity.adverse_impact.0.check_id` (empty frame envelope ⇒ True; a flagged row ⇒ False ⇒
  skipped + `degrade_when_skipped`), rows = `${s03a_evaluator.scores}`, file `candidate-shortlist-proposal.xlsx`.
- `s01 dataset_read` config `{dataset_ref: {mode: catalog, dataset_id: hr_candidate_pool}, period: mtd}` → `frame` + receipt.
- Evidence columns `[ma_ho_so, so_nam_kinh_nghiem, bang_cap, ky_nang]`; group column never an evidence column.

## Golden (`services/tests/fixtures/workflow_golden/wf_hr_04{,_broken}.jsonl`, synthetic HS-MOCK-*)
`h04_balanced_shortlist_for_hr` (6 candidates incl. one meeting nothing — still listed; `nam_sinh` in the pool, absent from
scores; rates 0.667/0.667 ⇒ file, approved) · `h04_disparity_flagged_degrades_to_hr` (nhom_b impact 0.25 ⇒ no file, run
**degraded** with the 4/5 reason, HR still approves) · `h04_hr_rejects_the_shortlist` · `h04_unknown_pool_fails_loud`.
Broken: the disparity case expected to pass silently ⇒ exit 1. **Lint case** (test): a criterion on `gioi_tinh` / `nam_sinh`
or evidence column `que_quan` ⇒ `sensitive_attribute` refused. Pinned values from an observed run, verified by hand and by
independent property tests.

## Tests (PG :5434, mutex, `-n 0`)
- `test_s3_h2_follow_up.py` (14) + `test_s3_h2_pack.py` (8) + `test_s3_h2_golden.py` (10) + `test_s3_h2_finish_config.py` (2)
  → **`34 passed in 12.60s`**.
- Regression (75 files: `test_wl_*`, `test_dwf_*`, `test_s1d_*`, `test_s2*`, `test_*pack_lint*`, `test_contract_trial*`,
  `test_workflow_golden*`, `test_s1_*`) → `4 failed, 1193 passed`. Fixed (pins of files I own):
  `test_wl_hr_library_defs` ×3 (library-hr 1.2.0, group_pass_rate now used, 1.0.1 published rows) → **39 passed**;
  `test_dwf_pack_from_template::test_generator_code_names_no_use_case` (file count 9 → 10) → **69 passed**.
  **Not mine:** `test_dwf_gate_identity::test_gateway_policy_admits_the_service_identity_on_owner_targets_only` — green on a
  clean detached worktree at HEAD (`7 passed`, worktree removed); red in the tree from OTHER Stage 3 finished packs declaring
  `inside` owner-secret tools (attach_contract, get_headcount, fetch_report, get_dependents, import_dependents) the gateway
  values do not name. H2 has no MCP server.

## Red-on-revert (real files mutated, run, restored → 34 passed)
| Revert | Result |
|---|---|
| `STEP_KEYS` without `config` | 2 failed |
| generator `_follow_ups` call off | 2 failed (draft structure + reproducibility) |
| lint `check_follow_ups` wiring off | 3 failed |
| engine dataset branch off | 5 failed (goldens both tenants + properties) |
| (in-test) report guard removed | golden exit 1, only the disparity case red |

## Autonomous decisions
- Declaration lives in `spec.provenance` (schema open there; `WorkerPackSkillDefinition` is closed and owned by contracts).
- Outcome measured = "meets every criterion" (the suggestion the shortlist presents); threshold stays in `group_pass_rate`.
- A flagged run withholds the shortlist FILE (not the approval): fail-safe, HR decides with the rates.
- Requested `tested` (not published): high risk + source dataset absent + DPIA/notice gaps.
- Criteria = the library contract case's (≥ 2 năm, bằng Dược, kỹ năng bán hàng) as a marked SYNTHETIC stand-in.
- s02 OCR guarded on an optional run input; its output does not reach the scorer (gap 3, ledgered).
- Owner `khoipd`, approver `hr.approver` (realm role; stand-in for the TA approver).

## Open questions (B / HR)
- **OQ-H2-1** Real criteria per JD (HR) — criteria are pack params (versioned, linted); per-JD sets = one usage version each?
- **OQ-H2-2** Candidate pool schema (H1 `wf_hr_01`): evidence column names + PII policy of `hr_candidate_pool`.
- **OQ-H2-3** Monitoring group(s): which attribute, voluntary self-declaration channel, legal basis (HR + Legal).
- **OQ-H2-4** Candidate notice text + channel (EU AI Act Art. 26(7)/50) — DATA GAP; TA approver role name.
- **OQ-7** DPIA amendment for candidate CV data.

## New debt (orchestrator to ledger)
- **P2** List-of-objects → table step (for_each / OCR extractions into a scoring table) — H2 gap 3 = HR-14's (orchestrator owns).
- **P2** `min_group_size` suppression for `group_pass_rate` (small groups noisy) — orchestrator owns.
- **P2** Real-ingress goldens: no `agentos-dataset` control on kind (`/__reset` / `/__records` would 404) — the dataset rows
  must be seeded into `domain.period_dataset_records` by a golden seeding step before the kind lane can run H2/H1/H8 goldens.
- **P3** `s03c` reference brings every pool column into `rows_mapped` (run outputs); a key+group select would minimise further.
- **P3** Art. 26(6) log retention (≥ 6 months) vs the 30-day sensitive default for run outputs — RAI condition.
- **P3** Guard on an empty-frame envelope relies on `.0` missing ⇒ None (works; a typed "is empty" guard function would be clearer).

## Integration notes
- H1/H8: overlays may now set step `config` (merged by key; TODO left ⇒ refused). Told the orchestrator.
- `test_s1d_finish.py` `PILOTS` pin red for every new overlay (reported earlier; the file now shows as modified in the tree).
- CI seeding (T-14): `library-hr` 1.2.0: `seed --owner-sub` → `maintainer_cli trial` (contract case copied for 1.0.1) →
  `seed --maintainer-sub`, then `hr-h2-candidate-screening`.

## Files
| File | Change |
|---|---|
| `scripts/_pack_from_template_library.py` | **new** (split from build + follow-up declaration) |
| `scripts/_pack_from_template_build.py` | imports the library module (500 → 423) |
| `scripts/_pack_from_template_parts.py` | follow-up rule (`_follow_ups`, `suffix`, `fill`) |
| `scripts/_pack_from_template_finish.py` | `config` step key |
| `scripts/_pack_lint_follow_up.py` | **new** lint check · `scripts/pack_lint.py` wiring + doc |
| `services/runtime/workforce_seed/packs/library-hr.json` (1.2.0), `trials/library-hr.json` | `criteria_evidence_score@1.0.1` + case |
| `services/runtime/workforce_seed/packs/authoring/hr-h2-candidate-screening.json` | **new** overlay |
| `packs/hr-h2-candidate-screening.json`, `packs/drafts/hr-h2-candidate-screening.json`, `docs/_handoff/digital-worker-factory-stage-0b-gen-mapping.md` | generated (H2 only, in-process) |
| `services/tests/_golden_fake_datasets.py` **new**, `services/tests/_golden_fake_engine.py` | dataset double |
| `services/tests/fixtures/workflow_golden/wf_hr_04{,_broken}.jsonl` | **new** |
| `services/tests/test_s3_h2_{follow_up,pack,golden,finish_config}.py` | **new** |
| `services/tests/test_wl_hr_library_defs.py`, `test_dwf_pack_from_template.py` | pins updated |
| `docs/governance/rai/hr-h2-candidate-screening.json` | **new** RAI record, khoipd 2026-10-25, no waiver |

## Versions
No dependency added (pandas, psycopg, jsonschema as pinned); Context7 not used (no library API) — `unverified`.
