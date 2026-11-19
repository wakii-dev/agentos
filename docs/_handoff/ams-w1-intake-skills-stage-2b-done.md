# ams-w1-intake-skills — Stage 2b (T-5 completion): tests read EFFECTIVE step params — done, 2 items for the orchestrator

> Spec `docs/specs/ams-w1-intake-skills.html` · branch `feat/2275-ams-w1-intake-skills` · no commit.
> Only `services/tests/*` touched. No change to any pack/library JSON, `scripts/` or `services/runtime/`.

## Helper (one fix at the test-support tier)

New `services/tests/_pack_step_params.py`. `_golden_fake_engine.py` is already at 801 LOC, so the helper did not go there.

```python
effective_step(step: dict) -> dict          # step with params = the bound op's params after apply_params
effective_steps(steps: list[dict]) -> list[dict]
resolved_spec(step: dict) -> dict           # the bound library spec after apply_params(step.params)
```

How it works:
- **Which steps change.** Only a step that has `skill_ref` and no `params` key. It gets `params` = the single parametrised op's params of `apply_params(entry.spec, None)`.
- **Where the definition comes from.** The library on disk, through pack_lint's `library_index(default_library_paths())` (cached). This is the same lookup and `apply_params` that `resolve_usages` / the fake engine use.
- **Other steps.** A step with inline `params` comes back unchanged (same object, so mutating callers still work).
- **Fails loud.** An unknown ref raises `KeyError`. A definition with ≠1 parametrised op raises `ValueError`.
- **Checked.** For all 4 W1-01 steps, the effective step equals the HEAD step (params and every key except `skill_ref`).
- **Scan of every pack.** I ran the helper on every `skill_ref`-without-`params` step in all packs (W1-01 ×4, the W2 `ib_*` steps, the `wf_hr_16` unions). None of them raises.

## Files changed (this stage)

| File | Change |
|---|---|
| `_pack_step_params.py` | **new** (helper above) |
| `test_2259_w1_pack.py` | `_w1_01_steps` → `effective_steps`; pin `1.45.5` → `1.46.0` (l.509) |
| `test_ams_2054_inc031_followups.py` | `_raw_steps` + `_steps` → `effective_step`. Line 83 check: a bound step (no inline params) is checked on `resolved_spec(step)`; W1-02 `s00_run_inputs` (inline params) is still checked on the step JSON as before. Pin → `1.46.0` (l.316) |
| `test_ams_2065_inc151_monitor_sso.py`, `test_ams_2077_sr223_routing.py`, `test_ams_2090_sr222_routing.py`, `test_ams_w1_access_per_system.py`, `test_ams_w1_assignee_pl.py`, `test_ams_w1_inc031_monitor_first.py`, `test_ams_w1_loop_dup_role.py`, `test_ams_w1_monitor_reassign.py` | the file's local `_steps` / `_step` → `effective_steps` (one line each + import) |
| `test_ams_2132_sr221_pack.py`, `test_ams_2190_handoff_version_rsa_403.py` | pin `1.45.5` → `1.46.0` (l.291 / l.86) |
| `test_s1_w1_pack.py` | `EXTRACTION_FIELDS` (import time), the `s07d_fields` read in `test_w1_01_monitor_is_the_tickets_own…`, the `steps` dict in `test_w1_01_ask_back…`, and `_w1_01_route` → `effective_step(s)` |
| `test_s1c_data_support.py` | `_extracted()` → `effective_step` (import time) |

No other test changes were needed:
- `test_ams_2126`, `test_ams_2218`, `test_ams_monitor_chosen_w2` and `test_approval_reject_steps` import `_steps` / `_route` from the files above, so they were fixed with them.
- `test_s1_w1_02_pic_evidence`, `test_s1c_data_flow` and `test_s1c_data_pilot` failed only because `test_s1_w1_pack` / `test_s1c_data_support` raised at import.

Also:
- No assertion was loosened, and nothing is skip/xfail.
- `ruff check` on every changed test file: clean.

## Verification

- **Command:** `--noconftest -o addopts='' -p no:cacheprovider -n 8`, 128 files. The list is every `services/tests/test_*.py` naming wf_ams_w1_01 / ams-w1-ticket-coordination / wf_ams_inc_15_1 / ams-w2-order-payment-investigation / library-ams-intake / include_blocks / pack_lint, plus test_s1d_finish, test_pack_include_blocks, test_library_*, test_pack_sync_plan and test_ams_2275_intake_block.
- **Baseline:** a clean worktree at HEAD, removed afterwards. Files that do not exist at HEAD are absent from the baseline run.

| | failed | passed | errors |
|---|---|---|---|
| Branch (final) | 57 | 3504 | 61 |
| Clean HEAD baseline | 55 | 3420 | 61 |

- **Fixed:** 0 baseline failures disappear. All ~146 `KeyError: 'params'` / version-pin / `monitor_only` reds from stage-2-w1 are gone.
- **Errors:** the error list is identical on both sides.
- Lists: `<scratchpad>/stage2b_branch_final.txt`, `<scratchpad>/stage2b_base.txt` (+ `.log`).

### New failures (branch, not baseline): 2. Neither comes from the W1 params move. Both NOT fixed, per the brief.

1. **`test_dwf_pack_lint.py::test_lint_code_names_no_use_case`**
   - Root cause: `scripts/_pack_lint_workflow.py:223`. The docstring the orchestrator patch added to `check_data_flow` contains `spec ams-w1-intake-skills`, and the R-3 grep `\bams\b` matches it.
   - Fix (outside my files, `scripts/`): reword that comment without the use-case token, e.g. `(spec AD-2)` or "the intake-skills spec AD-2".
2. **`test_s1_w1_pack.py::test_w1_02_fields_only_card_title_and_inputs_read_before_the_ticket`**
   - Failing assertion (`test_s1_w1_pack.py:688`): `users == ["wf_ams_w1_01"]`, but now `["wf_ams_w1_01", "wf_ams_inc_15_1"]`.
   - Root cause: the W2 intake block step `wf_ams_inc_15_1.ib_fields_handoff` (stage 2 `w2`, T-4) now also hands `fields_only` to W1-02.
   - This is a **product behaviour change** (#1945 R-16 "only W1-01's early hand-off asks W1-02 for fields only" no longer holds), not a moved value. **STOPPED, not edited.**
   - Decision needed: confirm the spec allows a second fields-only caller (R-7/R-9). If it does, update the R-16 assertion and its docstring to the new rule (W1-01 + the intake block), with an issue reference.

### Needs EKS (PG): error on both sides with `--noconftest`, same 61 IDs

`test_s1c_data_pilot` ×17 · `test_dwf_s1b_handoff` ×9 · `test_s1c_route_handoff` ×6 · `test_s1_w1_seed` ×4 · `test_s1c_route_seed` ×4 · `test_pack_catalog_reseed` ×2 · `test_s3_w2_pack` ×2 · one each in `test_dwf_s1_library_defs`, `test_s1_w3_pack`, `test_s1_w6_pack`, `test_s1_w7_pack`, `test_s1c_route_tenancy`, `test_s2_h4_pack`, `test_s2_h6_pack`, `test_s2c_tenant_scope`, `test_s3_h1_pack`, `test_s3_h2_pack`, `test_s3_h7_pack`, `test_s3_h8_pack`, `test_s3_w4_pack`, `test_s3_w5_pack`, `test_s3_w6_pack`, `test_wf_readiness`, `test_wl_orders_library_defs`. Not run on EKS.

### Pre-existing reds (same failure on HEAD)

There are 55 baseline failures in this set (e.g. `test_s1_w1_pack` ×4 incl. `golden[wf_ams_w1_03]`, `test_s1d_finish` ×4, `test_s3_w2_pack::…draft_plus_the_overlay`, `test_ams_2126::test_the_conclusion_row_and_the_pl`, `test_ams_2132::test_a_fragment…`, `test_ams_2065::test_every_aegis_lookup…`). Branch adds none besides the 2 above.
