# ams-w1-intake-skills — stage 1 · fin (T-4 mechanism) — done

> Spec `docs/specs/ams-w1-intake-skills.html` (§Design "Khối bước dùng chung", AD-7) · branch
> `feat/2275-ams-w1-intake-skills` · not committed.

## Files

| File | Change |
|---|---|
| `scripts/_pack_from_template_blocks.py` | **new** (≈225 LOC): `load_block`, `insert_blocks`, `check_servers`, `BLOCK_DIR`, `BLOCKS_KEY` |
| `scripts/_pack_from_template_finish.py` | wiring only, still **500 LOC** (budget 500, no baseline row): `include_blocks` in `WF_KEYS`; not copied onto the workflow; `BLOCKS.insert_blocks(...)` per deployed workflow right after the overlay keys are applied (before the notice gate); `BLOCKS.check_servers(...)` right after the servers are cut. Docstring: one line for `include_blocks`, the `include_workflows` line shortened to keep the budget. |
| `services/tests/test_pack_include_blocks.py` | **new**, 20 tests |
| `services/runtime/workforce_seed/packs/authoring/blocks/.gitkeep` | **new** (empty dir; the real block `ams_ticket_intake.json` is stage 2) |

`_pack_from_template_include.py` was NOT edited (180 LOC). The block module imports its
`_NAME`, `_calls`, `_merge_by` so the fragment and block paths use the same checks.

## Block file schema — `packs/authoring/blocks/<name>.json`

```json
{"_comment": ["…"],
 "params": {"<p>": {"description": "text", "required": true, "default": "<any JSON, optional>"}},
 "requires_inputs": ["issue_key", "project_key"],
 "steps": [{"id": "ib_…", "depends_on": [], "skill_ref": {…}, "inputs": {…}, "params": {…}, "guard": "…"}],
 "exit_step": "ib_gate",
 "tables": [<full pack table entries, merged like a fragment's: an identical one is shared>],
 "external_tables": ["ams_use_case_routes", "…"],
 "mcp_servers": [<server entries, merged like a fragment's>]}
```

- Only `steps` and `exit_step` are required.
- Step ids: distinct, each starts with `ib_`. `depends_on` may only name block steps.
  Block steps with empty `depends_on` stay roots.
- `{{param}}` (spaces inside the braces are allowed) works in any string value of the steps, not in keys.
  A string that is ONLY the token takes the param value as-is (list, bool, object…). A token
  inside a longer string takes the value's text, which must be a string or a number.
- `tables` / `external_tables`: the brief named both, so both are supported.
  - `tables` copies full table definitions, the same way a fragment does.
  - `external_tables` lists names only: tables owned by another pack installed earlier (AD-2).
  - The stage-2 AMS block should use `external_tables` only (AD-2 says tables are not copied).
- `default` on a param is an addition to the brief. It gives `required: false` a meaning.
  Without a default, an optional token that is not given is caught as a leftover.

## Overlay key

`workflows.<wf_id>.include_blocks: [{"block": "<name>", "params": {…}, "before": "<host step id>"}]`

- `params` is optional when the block has no required params.
- Several entries are allowed. They are applied in order.
- The same block twice in one workflow is refused (the ids collide).
- `include_blocks` is never copied into the finished workflow.

## Order inside `finish`

1. The overlay keys of a workflow are applied, including `steps` (`omit`, merges).
2. `insert_blocks` runs:
   - It merges the block's `tables` / `mcp_servers` into the pack.
   - It inserts the block steps right before `before` (in the host step list).
   - It appends `exit_step` to `before.depends_on` (existing deps are kept, no duplicate).
3. `NOTICE.gate_personal_notices` runs, then the servers are cut (`_servers`, `_author_servers`).
4. `check_servers` runs.
5. Fragments are included, then `derive_dispatch`, `widen_contracts`, `check_markers` run.

So every existing check sees the block steps.

## FinishError list (each one has a test)

| Cause | Message fragment |
|---|---|
| unknown key in block / entry / param spec | `is not an authored value` |
| block name not `[a-z0-9][a-z0-9_-]*` | `a block name is a file stem` |
| missing file | `no block file blocks/<name>.json` |
| not JSON / not an object | `is not JSON` / `a block is a JSON object` |
| TODO_AUTHOR / TODO_NEW_SKILL left | `author marker(s) left` |
| param spec without description / bool required | `needs a description and required true/false` |
| bad `requires_inputs` / `external_tables` | `must be an array of distinct non-empty names` |
| step id without `ib_` or duplicate | `every id is distinct and starts with 'ib_'` |
| block `depends_on` outside the block | `depends_on [...] outside the block` |
| `exit_step` not a block step | `exit_step must be one of the block's steps` |
| param not declared by the block | `are not params of the block` |
| required param not given | `required param(s) [...] not given` |
| `{{…}}` left after substitution (unknown token, optional without default, non-text value inside text) | `token(s) [...] left after the params` |
| host lacks a `requires_inputs` | `the workflow does not declare input(s)` |
| block step id already a host step | `step id(s) [...] are already steps of the workflow` |
| `before` not a host step (incl. omitted by the overlay) | `before '…' is not a step of the workflow` |
| `${table.X}`: X not in the pack and not in `external_tables` | `binds table(s) [...] the pack does not declare (nor the block's external_tables)` |
| block `tables`/`mcp_servers` entry differs from the pack's | `differs from the one already in the pack` |
| step calls a server / tool the finished pack does not declare | `calls server '…' the pack does not declare` / `outside its allow_tools` |

## Tests

- New: `services/tests/test_pack_include_blocks.py`, 20 tests. They use a synthetic block in
  `tmp_path` with `BLOCK_DIR` monkeypatched, on the checked-in H6 draft + overlay
  (`wf_hr_08`, block before `s01b_get_ticket`).
  - Covered: insertion order, gate wiring, params (text and whole value), determinism
    (byte-identical `dump`), external table, server brought by the block versus missing, and
    14 parametrized refusals plus the id collision.
- Red when reverted: dropping the `deps.append(exit_step)` turns
  `test_block_steps_go_right_before_the_step_which_waits_for_the_gate` red (checked, then restored).
- Local runs used `--noconftest` because the conftest requires a PG DSN and these tests do not
  use a DB:
  - `../../.venv/bin/python -m pytest services/tests/test_pack_include_blocks.py -o addopts='' -p no:cacheprovider --noconftest -q` gives **20 passed**.
  - Existing finish/include tests (`test_s1d_finish`, `test_hr_bhxh_decrease_pack`,
    `test_s2_h6_pack`, `test_derive_replace_by_table`, `test_dwf_pack_from_template`) give
    9 failed + 1 error. The list is **identical on a clean HEAD worktree**, so they are
    pre-existing:
    - `ams-w1-ticket-coordination`: the shipped pack is not the draft + overlay
      (`test_the_finished_packs_merge_the_overlay_into_the_checked_in_drafts`).
      `KeyError: 's03_approval'` in `test_an_overlay_authors_how_a_generated_server_is_reached`.
    - `test_generator_code_names_no_use_case`, `test_fifteen_drafts_cover_every_template_row`.
    - The `test_s2_h6_pack` error (needs PG).
- EKS: `DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh services/tests/test_pack_include_blocks.py services/tests/test_s1d_finish.py -n 2` was tried and did **NOT run**. The image push failed at `ECR get-authorization-token` (the `agentos-dev` profile lacks `ecr:GetAuthorizationToken`, the script's OQ-1). This is an access gap, not a test result. The orchestrator must rerun it once access is fixed.
- `ruff check` on both scripts: clean.

## How `--check` was verified

- `pack_from_template.py --check` needs `--template ams=<xlsx> --template hr=<xlsx>`. The xlsx
  files are gitignored and absent on this machine (not in `tmp/` or the parent dir), and
  `test_the_shipped_finished_packs_are_a_fresh_finish` skips for the same reason.
- Offline equivalent: a scratch script ran `finish` of every overlay (14) over the checked-in
  drafts, then `derive_dispatch`, `widen_contracts` and `check_markers`. It printed a sha256 of
  each `dump`.
  - The output is **identical between clean HEAD and this branch**, and identical on a re-run.
  - So no finished pack changes, because no overlay uses `include_blocks` yet.
