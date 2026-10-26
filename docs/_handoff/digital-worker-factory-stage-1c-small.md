# digital-worker-factory — Stage 1c slice S1c-small (conditions · jira labels · golden levels/instances · one fake engine · drafts test) — 2026-10-25

> Worktree `tmp/wt-factory-s1`, branch `feat/digital-worker-factory-s1`. Nothing committed. No kind.
> Harness: **Validation** (one condition reading + lint; scorer uses the platform level rule) · **Tool** (jira contract) · **Governance** (L3+ = approval).

## Files
| File | Change |
|---|---|
| `services/runtime/operations/_conditions.py` | `in_items` (list/tuple of scalars ≡ `,`/`;` text), `condition_problem`, `match_problem`, `is_any_match`, `is_scalar_value`, `TEXT_OPS`/`ORDERING_OPS`/`MATCH_*`; `compose_one`: `in` via `in_items`, list/object on a single-value op → un-buildable (`None`) |
| `services/runtime/operations/_conditions_vectorised.py` | same helpers (no second reading); `_Skip` mirrors `compose_one` |
| `scripts/_pack_lint_checks.py` | `check_conditions` (doc-level walk; `${param}` placeholders skipped) |
| `scripts/pack_lint.py` ⚠ not owned, minimal | `check_conditions` added to `_DOCUMENT_CHECKS` + docstring (coexists with the other slice's `data_flow`/`tables` edits) |
| `docs/specs/_tools/dwf_catalog.py` · `docs/specs/mcp-enabler.html` ⚠ (one generated cell kept in sync) | `jira_create_issue` args `labels[]?` |
| `connectors/.../jira-confluence/catalog.json` = `tools/mcp_mock/fixtures/jira-confluence.json` (byte-equal) | top-level `labels` (array ≤50, `^[^\s]{1,255}$`) |
| `connectors/.../jira-confluence/jira_handlers.py` (+ `tests/test_tools.py`) | `labels` ∪ `fields.labels` → Jira `fields.labels` (order kept, no repeat) |
| `services/runtime/ai/eval/workflow_golden_data.py` | `write_needs_approval` (= `mcp_policy.effective_level` → `requires_approval`, decl from `pack_tools.contract_tools`); `writes_before_approval` counts only gated (L3+) writes; `target_workflow_id(config, tenant)` via `pack_v2.instance_id`; `golden_config.pack_id` documented |
| `services/runtime/ai/eval/workflow_golden_run.py` | `--tenant`; resolves the run target BEFORE side effects (fail-loud, exit 2); `POST /runs` + `run.json` use it |
| new `services/tests/_golden_fake_engine.py` (446) | ONE engine: `compile_workflows`, `compiled_definition`, `GoldenMocks`, `GoldenEngine`, `run_golden`, `run_and_score`, + W6/W7 PG helpers moved verbatim |
| deleted `services/tests/test_s1_{w1,w3,w6w7}_fakes.py` | merged |
| `test_s1_w1_pack.py` · `test_s1_w3_golden.py` · `test_s1_w6_pack.py` · `test_s1_w7_pack.py` | imports; worker test DATA moved in (W1 `MODEL`/`_model`/`BINDINGS`; W3 `WIRING`/`MASTERDATA`/`facts_*`); W6/W7 run with `--tenant` |
| `test_dwf_pack_from_template.py` | `test_drafts_are_not_discovered_by_the_loader` rewritten |
| new `test_s1c_conditions_in.py` (27: `27 passed in 3.29s`) · `test_s1c_golden_levels.py` (16: `16 passed in 2.70s`) | |

## Contracts
- `in` condition `value`: `["a","b"]` ≡ `"a, b"` ≡ `"a;b"`; nested list/object ⇒ un-buildable + lint finding `conditions`.
- Lint `conditions` findings: no column · unknown op · `in` shape/empty · text op without value · list/object on single-value op · ordering vs null · non-bool `ci` · `match` ∉ all/any/and/or/bất kỳ · empty `conditions`.
- `jira_create_issue` input: `+labels?: string[]`; output unchanged.
- Golden view `writes` = all writes (unchanged); `writes_before_approval` = writes with effective level ≥ L3 before the first human approval.
- Runner `--tenant T`: ho_shared canonical id → `<id>.T`; instance id kept (T must agree); packless golden unchanged; missing/foreign tenant, unknown id/pack → exit 2.

## Shared engine — behaviour vs the three old fakes (all goldens unchanged and green)
Strict guards for effectful steps (`eval_guard_strict`, as the durable engine); approval = barrier (`eval_guard_tristate` cleanly false ⇒ approved by system); approver role + not-initiator for every worker; terminal status from `run_terminal.terminal_run_status`; real `MockState`/`run_call` for W1 too (fixture modes now validated); NaN → `null` in interpreter outputs. W1 rogue-write test now writes `jira_update_issue` (L3) — an L2 comment is no longer an unapproved write by the new rule.

## Tests (PG :5434, mutex, `-n 0`)
- Regression (24 files: conditions ×6, lint, mock catalog/contract, golden run/run_env/score, from_template, s1b_gen, library defs ×2, seed CLI, workforce_seed_pack, all S1 worker tests, new) → `4 failed, 822 passed in 77.87s`. The 4 are NOT this slice (concurrent S1c work in the tree): `test_s1_w1_pack::test_the_only_lint_findings…` + `test_s1_w3_pack::test_lint_reports_no_finding` (new `data_flow` lint findings), `test_dwf_s1_library_defs::test_the_library_directory_is_t0c_plus_stage1` (new `library-reconcile`), `test_dwf_pack_from_template::test_checked_in_drafts_match_a_fresh_run` (generator drift on `ams-w4` + gen-mapping — same drift with my `dwf_catalog` edit reverted).
- Exit gate: W3 INC-13.1 golden **green** (`test_the_golden_passes_every_r8_gate[wf_ams_inc_13_1]`, `test_inc13_templated_ticket_is_not_an_unapproved_write`); W6/W7 goldens run as `wf_ams_sr_09_1.long_chau`, `wf_ams_sr_06_1.fptshop`, `wf_ams_sr_0{7,8}_1.long_chau`; one fake engine.
- jira-confluence server (scratch mcp venv, TD-0042): `44 passed in 6.22s`.
- ruff clean; `secret-scan.sh` on all changed files: `BLOCK=0 WARN=0 INFO=0 CLEAN`.

## Red-on-revert (reverted, run, restored → 88 passed / 44 passed / 1 passed)
| Revert | Result |
|---|---|
| `in_items` list branch removed | 8 failed (incl. W3 `test_inc16_2_in_condition_written_as_a_json_list_passes_the_golden`) |
| `condition_problem` → `None` | 12 failed |
| `writes_before_approval` back to all writes | 3 failed (INC-13.1 golden ×2, level test) |
| runner target = config id (no instance) | 4 failed (W6/W7 goldens → 404) |
| handler ignores top-level `labels` | 1 failed |
| loader discovery also reads `drafts/` (rglob, simulated) | 1 failed |

## Integration requests
- **I-1 library** `library-jira-confluence.json` `mcp_jira_confluence_jira_create_issue`: expose `labels` so INC-13.1 can set "Label: Payment". Needs an OPTIONAL usage parameter — today `apply_params` leaves an unfilled `${labels}` as text, which the schema then rejects; so either a library-level optional-param rule (drop the key when unfilled) or a required `labels` param. Owner: library/T-0c.
- **I-2** W3/W1 goldens hard-code `<id>.fptshop` / `<id>.long_chau`; with `pack_id` + `--tenant` they can name the canonical id (one golden, any tenant). Owner: pack authors.

## Open questions / new debt
- P3: `test_s1_w7_pack` picks the run tenant from the chain (ict → fptshop, vaccine/pharmacy → long_chau); per-workflow tenant scope is still lost in the pack (W6W7 G-3).
- P3: the engine still feeds `source: skill` inputs through test `bindings` (W3 P-1 / W1 G-1) until the data-flow slice lands; then `bindings` should shrink to nothing.

## Versions
No new dependency. Context7 not used (no new library API) — `unverified`.
