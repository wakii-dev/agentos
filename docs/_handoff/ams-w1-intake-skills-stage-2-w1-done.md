# ams-w1-intake-skills — Stage 2 · agent `w1` (T-5) — PARTIAL, needs orchestrator decision

> Spec `docs/specs/ams-w1-intake-skills.html` (AD-8: W1 edited in the finished pack) · branch
> `feat/2275-ams-w1-intake-skills` · no commit.

## Files changed
| File | Change |
|---|---|
| `services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json` | `wf_ams_w1_01` 1.45.5 → **1.46.0**. These steps now point at library skills: `s02_detect` → `ams_use_case_detect@1.0.0`, `s07a_project_key` → `ams_use_case_route@1.0.0`, `s07d_fields` → `ams_ticket_fields_plan@1.0.0`, `s05a_ask_text` → `ams_requester_ask_text@1.0.0`. Their `params` key is removed: the new definitions have no parameters, and `apply_params` accepts only names in `spec.inputs`. `id`, `inputs`, `depends_on`, `title`, `source_ref` and `type` are unchanged. One `_comment` line added (#2275). Re-dumped with `json.dumps(indent=2, ensure_ascii=False)` (+ `\n`), which reproduces the shipped file byte-for-byte. Diff: comment +1 (plus the comma on the line before), 4 `skill_ref` swaps, version, and the removed params blocks (397 lines). |

Checked and needing no change: the pack has no list of library dependencies (no `required_libraries` or similar). Libraries are installed through `packs/sync/manifest.json` → `libraries`, and stage 1 already added `library-ams-intake` there. `pack_version` is per pack (0.1.0) and is not bumped per workflow, same as earlier #2135/#2219 edits.

Before editing, I re-checked the library params against the shipped steps: all 4 were deep-equal and byte-equal (`json.dumps(ensure_ascii=False)`).

## Verification
1. **Resolution equivalence** (`apply_params` on the library spec, then `validate_skill_spec` + `data_flow.usage_problems`, compared with `git show HEAD:` step params):
   ```
   s02_detect:       ref=ams_use_case_detect@1.0.0    has_params=False effective_params==old:True other_keys_unchanged:True valid:True usage_problems:[]
   s07a_project_key: ref=ams_use_case_route@1.0.0     has_params=False effective_params==old:True other_keys_unchanged:True valid:True usage_problems:[]
   s07d_fields:      ref=ams_ticket_fields_plan@1.0.0 has_params=False effective_params==old:True other_keys_unchanged:True valid:True usage_problems:[]
   s05a_ask_text:    ref=ams_requester_ask_text@1.0.0 has_params=False effective_params==old:True other_keys_unchanged:True valid:True usage_problems:[]
   top-level unchanged: True · other workflows unchanged: True · other W1-01 steps unchanged: True
   ```
   Full effective op compared old (`document_field_extract@1.0.0` / `column_derive@1.0.1` + params) against new: `kind`, `id` and `params` are identical. Only the op's human `description` text differs, and nothing executes it. `skill_type` and outputs are the same. On inputs, the old definitions also declared `fields` / `derivations` / `column_formats` as inputs; the new ones declare only `document` / `rows`.
2. **W1-related tests, local** (`--noconftest -o addopts='' -p no:cacheprovider -n 8`, 69 files: every test file naming `wf_ams_w1_01` / `ams-w1-ticket-coordination` + `test_library_ams_intake.py`). Baseline = a temporary worktree at HEAD **plus the stage-1 files copied in**, so the delta is this change only. That worktree has been removed.
   - new: 183 failed, 1414 passed, 57 errors · baseline: 40 failed, 1650 passed, 34 errors.
   - **146 failures are new.** All of them come from **tests that read the step's inline `params`**. There is no product failure among them:
     - `KeyError: 'params'` (≈140): the tests do `step["params"]["derivations"]` / `["fields"]` and run `derive_column.execute(step["params"], …)`. Five modules raise it **at import**, so their whole files error: `test_s1_w1_pack.py` (line 122 `EXTRACTION_FIELDS`), `test_s1c_data_support.py` (line 62), and the importers `test_s1c_data_pilot.py`, `test_s1c_data_flow.py`, `test_s1_w1_02_pic_evidence.py`. This hides 22 tests that already failed on baseline; that is why the baseline list has 22 entries that are absent from the new list.
     - Version pins `1.45.5` (4): `test_ams_2190_handoff_version_rsa_403.py:86`, `test_ams_2132_sr221_pack.py:291`, `test_2259_w1_pack.py:508`, `test_ams_2054_inc031_followups.py:310`.
     - Step-text grep (1): `test_ams_2054_inc031_followups.py:83` searches the **step JSON** for `monitor_only`, which now lives in the library spec.
   - Affected files (21): test_2259_w1_pack, test_ams_2054_inc031_followups, test_ams_2065_inc151_monitor_sso, test_ams_2077_sr223_routing, test_ams_2090_sr222_routing, test_ams_2126_sr231_pack, test_ams_2132_sr221_pack, test_ams_2190_handoff_version_rsa_403, test_ams_2218_inc151_monitor_chosen, test_ams_monitor_chosen_w2, test_ams_w1_access_per_system, test_ams_w1_assignee_pl, test_ams_w1_inc031_monitor_first, test_ams_w1_loop_dup_role, test_ams_w1_monitor_reassign, test_approval_reject_steps, test_s1_w1_02_pic_evidence, test_s1_w1_pack, test_s1c_data_flow, test_s1c_data_pilot, test_s1c_data_support.
   - `test_library_ams_intake.py`: 35 passed. `test_baked_params_equal_the_w1_01_step` now takes its "bound" branch (pin version + no inline override) and passes. No edit needed.
   - Needs EKS (PG): the `test_s1_w1_seed.py` install/publish tests and `test_s3_w4_pack.py::…publishes_only_once_bound` error with `--noconftest` both on baseline and with this change (they need the PG fixtures). Not run on EKS: ECR auth is still broken.
3. **Offline golden W1 (fake engine; `compile_workflows` resolves `skill_ref` through `pack_lint.resolve_usages` on the library on disk).** `test_s1_w1_pack.py` cannot import (see above), so I ran it from a scratch copy whose only change is that line 122 reads the field names from the library. New and baseline give the same result:
   - `test_golden_passes_offline[wf_ams_w1_01]` **PASS**, `[w1_02]` PASS, `[w1_04]` PASS. `test_broken_golden_exits_non_zero[*]` PASS. `test_a_write_before_approval_fails_the_gate` PASS.
   - `[wf_ams_w1_03]` FAILs in both runs (pre-existing).
   - Rest of that file: 3 new `KeyError: 'params'` (`test_w1_01_monitor_is_the_tickets_own_not_auto_picked`, `test_w1_01_ask_back_is_written_as_the_ticket_monitor_or_the_approver`, `test_inc21_boom_tickets_route_…`). The other 4 failures exist on baseline too.
4. **Pack validator offline.**
   - `scripts/pack_lint.py <W1 pack> --json`: 4 findings, all `handoff` on `s07c_action`, **identical to baseline**. No `skill_ref`, `data_flow` or `loader` finding, so the new binding is accepted.
   - `scripts/check_pack_versions.py --base HEAD <W1 pack>`: rc 0.

## Open: decision needed (outside my FILES TO WRITE)
Product behaviour does not change (proved by items 1 and 3). About 21 test files read the four steps' **inline params**, so they break. Proposed fix, one change at the generic tier (G4.3): add one test-support helper that returns a W1 step with its **effective params** (the library spec op params via `apply_params`, the same path `_golden_fake_engine` already uses through `resolve_usages`). Then point each file's local `_steps()` / `step["params"]` reads at it. On top of that: move the 4 version pins to `1.46.0`, and make the `monitor_only` text check read the resolved spec. Only `services/tests/*` changes; the pack and library stay as they are.

If the orchestrator would rather not touch 21 test files in this MR, the alternative is to revert the pack file with `git checkout -- services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json` and move T-5 to its own task.
