# hr-12c-bhxh-increase-new-contract — Stage 1 slice S1-B done (`template_report_fill@1.2.0`)

> Spec `docs/specs/hr-12c-bhxh-increase-new-contract.html` (OQ-5) · GitLab #1784 · branch
> `feat/1784-hr-12c-bhxh-increase-new-contract` · worktree `tmp/wt-1784` · no commit.

## Files changed

| File | Change |
|---|---|
| `services/runtime/workforce_seed/packs/library-report.json` | + entry `template_report_fill@1.2.0`; + one `_comment` line. Diff vs `origin/ci`: 135 lines added, 0 removed. |
| `services/runtime/workforce_seed/packs/trials/library-report.json` | + contract case for `template_report_fill@1.2.0` (main approved 2026-11-03). Diff vs `origin/ci`: 88 lines added, 0 removed. |
| `services/tests/test_s2a_library_defs.py` | + 3 tests (5 cases); generator assertion and PG `newer` map moved from 1.1.0 to 1.2.0 for the marker key. 402 → 488 LOC (tests budget 800). |
| `docs/specs/hr-12c-bhxh-increase-new-contract.html` | §Design "Vị trí, file sẽ sửa": the trials file and the library_key decision recorded (main condition 4). |

## The 1.2.0 contract

- = 1.1.0 + one OPTIONAL parameter `column_map`.
- `parameters`: `template_input`*, `sheet`*, `filename`*, `mode`, `column_map` (* = required).
- `spec.inputs`: the 1.1.0 inputs unchanged, in the same order, plus
  `{name: column_map, type: array, source: const, required: false}`.
- Op `fill_template` (kind `report`, `input_ref: rows`): params = 1.1.0's plus
  `"column_map": "${column_map}"`. The report op applies it before rendering
  (`operations/report.py` → `_report_projection.apply_column_map`), so `{as, row_number: k}`
  numbers the delivered rows k…k+n-1. `{as, value}` and `{as, from}` work the same way. The
  schema (`operation_kinds.schema.json` `column_map`) validates the bound params.
- If `column_map` is absent, `apply_params` puts the name in `absent` (required false, source
  const, no default). `_omit` then drops the key because the whole value is that token, so
  the bound op params equal 1.1.0's (tested).
- Added acceptance criterion `row_number_counts_delivered_rows`.
- `infer_bump(1.1.0, 1.2.0) == "minor"`, so `seed_library_entries` accepts it as the newest version.
- 12d usage: `"column_map": [{"as": "so_qd", "row_number": 1}]` with `mode: marker`.

## library_key decision

1.2.0 keeps `provenance.library_key = "report:điền mẫu theo ô"`, the same as 1.1.0. This
follows the minor-bump precedent `row_rule_check@1.2.0`, where the test asserts provenance
equals 1.1.0's. A separate key is needed only when an older phrase must keep resolving to an
older version. That was the 1.1.0 case: WF-HR-08's `report:lập báo cáo theo` stays on 1.0.0.

Effect: the generator `_pick` now returns 1.2.0 for "điền mẫu theo ô". No draft or fragment is
generated from that key. 12a and 12b pin `template_report_fill@1.1.0` by hand in their
fragments, and the published packs are unchanged.

The test `test_template_report_fill_1_2_0_without_column_map_is_the_1_1_0_fill` proves that,
without `column_map`, 1.2.0 delivers the same sheet as 1.1.0 for modes absent, fill and marker,
on the same template and rows. Only after that proof were the generator assertion and the
PG-test `newer` map moved to 1.2.0 (main condition 2).

## Trial case (`trials/library-report.json`)

Without this case, `contract_trial.trial()` falls back to `rule_trial`, which fails for a
report definition, so the maintainer CLI could not publish 1.2.0.

The case uses marker template `{{so_qd}} {{ma_nv}} {{ghi_chu}}`, 2 synthetic rows and
`column_map [{as: so_qd, row_number: 1}]`. It expects row_count 2 and columns
`[ma_nv, ghi_chu, so_qd]`.

Refuse cases: the 2 from 1.1.0 (`mode: replace`; empty `template_input`) plus `row_number: "1"`,
which is refused at `operations/0/params/column_map`.

## Earlier versions unchanged

`TEMPLATE_FILL_HASHES` holds the `definition_hash` of each WHOLE pack entry (spec plus
parameters), computed from `git show origin/ci:…/library-report.json`:

- 1.0.0 `5378719599f441a09c5b786318d16a670764cab3460de2c6c8013397434022f4`
- 1.1.0 `9374b827c26d6d4799424231a03c24dbeb95ff36a9dad50ab758c4ce9eb95d16`

The test asserts these hashes and that neither entry mentions `column_map`.

## Tests

New tests in `test_s2a_library_defs.py`:

- `test_template_report_fill_1_2_0_adds_column_map_and_keeps_earlier_versions`: bump is minor,
  provenance and op params are exact, the hashes of 1.0.0 and 1.1.0 match, the case trial
  passes, and a non-int `row_number` is refused.
- `test_template_report_fill_1_2_0_without_column_map_is_the_1_1_0_fill[None|fill|marker]`:
  same bound params and the same delivered sheet as 1.1.0, through the real interpreter.
- `test_column_map_row_number_numbers_the_marker_rows_in_order`: 3 rows give `so_qd` 1, 2, 3
  in row order with the other columns intact; `row_number: 5` gives 5, 6, 7.

Exit gate (offline, `--noconftest`):

```
services/tests/test_s2a_library_defs.py            29 passed, 1 error (PG test, pre-existing)
exit-gate 4 files: 6 failed, 112 passed, 1 skipped, 1 error
```

The brief listed 3 baseline failures. The working tree has 6, and the same 6 already fail
before my edits. The 3 extra ones come from other agents' in-progress edits in the same
worktree (h6 pack / fragments / 12c):

- `test_hr_bhxh_decrease_pack::test_the_h6_pack_carries_the_fragment_long_chau_only`:
  `pack_version '1.1.0' == '1.2.0'`; the h6 pack has not been regenerated yet.
- `test_hr_bhxh_decrease_pack::test_one_read_tool_and_nothing_is_submitted`: lc-inside-hr
  `allow_tools`, from the getFirstContractEmployees edit.
- `test_s1d_finish::test_the_shipped_h6_includes_fragments_the_draft_does_not_have`: the new
  12c fragment.

Proof of no net-new failure: I made a scratch copy of the worktree with only my 3 files reset
to `origin/ci`. Then I ran 12 related test files (s2a, hr_bhxh_*, s1d_finish, wl_gen,
pack_from_template, pack_lint*, pack_sync_plan, usage_token) on both trees. The FAILED/ERROR
lists are identical (21 failed, 7 errors each). Passed: 277 on the copy, 282 on the working tree.

Not checked: the PG lifecycle test (`test_s2a_definitions_are_trialled_and_published_in_both_tenants`,
which now expects template_report_fill current = 1.2.0) needs the EKS test Job. ruff is not
installed in the venv, so the lint check was not run.
