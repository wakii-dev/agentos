# hr-12-bhxh-decrease-resigned — Stage 2B done (T-12, R-13) — not committed

> Spec: `docs/specs/hr-12-bhxh-decrease-resigned.html` R-13, T-12 (B decisions 2026-10-30).
> Harness component: **Validation** (row rule check) + **Tool/registry** (library definitions).
> The hr-h6 pack, `drafts/` and `authoring/` were NOT touched (T-5′ still waits for B's workbook).

## Files changed

| File | Change |
|---|---|
| `services/runtime/operations/_detect_partition.py` | `EMITS` + `"rows"`; `partition(..., reason_column=None)`; `_check_reason_column` (fail-loud); `REASON_SEPARATOR = "; "`. Existing emits untouched. |
| `services/runtime/operations/detect.py` | passes `reason_column` to `partition`; `reason_column` without `emit` ⇒ `OperationError`. |
| `services/runtime/specs/schemas/operation_kinds.schema.json` | **outside the given file list, required**: detect `emit` enum + `"rows"`, new `reason_column` (`fieldName`); report `template.mode` enum + `"marker"`. The schema has `additionalProperties: false`, so without this no definition can use either param. The `marker` enum value was a T-1 gap: `capabilities.py` already accepted `marker`, the skill-spec schema still refused it. |
| `services/runtime/workforce_seed/packs/library-rules.json` | + `row_rule_check@1.2.0`; `pack_version` 1.5.0 → 1.6.0; + `_comment` line. 1.0.0 and 1.1.0 unchanged. |
| `services/runtime/workforce_seed/packs/library-report.json` | + `template_report_fill@1.1.0`; `pack_version` 1.1.0 → 1.2.0; + `_comment` line. 1.0.0 unchanged. |
| `services/runtime/workforce_seed/packs/trials/library-rules.json` | + contract case `row_rule_check@1.2.0`. |
| `services/runtime/workforce_seed/packs/trials/library-report.json` | + contract case `template_report_fill@1.1.0` (real marker run). |
| `services/tests/test_detect_reason_column.py` | **new**, 13 op tests. |
| `services/tests/test_s2a_library_defs.py` | `S2A_DEFS["library-inside"]` + `mcp_inside_list_resigned_employees` (stage 1B), so key/shape and mock-contract tests now cover it; 5 new T-12 tests; the PG test's `newer` map now includes `row_rule_check: 1.2.0` and `template_report_fill: 1.1.0`. |
| `docs/specs/hr-12-bhxh-decrease-resigned.html` | T-12 status cell only → 🔄. |

`docs/integrations/mcp-requirements.{html,xlsx}`: regenerated, **byte-identical** (md5 unchanged), so no change.

## Param contracts

**Op `detect` (partition form)**: `emit: "rows"` returns every input row with the same count and order (`reset_index`). With `reason_column: "<name>"`, that column holds the reasons of every check the row violates, in check order, joined with `"; "`. A clean row gets `""`. A violated check with no `reason` contributes its `id`, so a violated row is never blank.
- The column already exists in the input ⇒ `OperationError` ("already exists … never overwritten"). There was no overwrite convention for detect to follow. The spec forbids silent-wrong, so this fails loud.
- `reason_column` with `valid`/`exceptions`/`summary`, or with no `emit` ⇒ `OperationError`.
- Without `reason_column`, every existing path runs the same code as before. A test pins the old call against the new keyword-absent call.

**Library `row_rule_check@1.2.0`** = 1.1.0 plus:
- optional parameter/input `reason_column` (string, const);
- output `checked` (table), produced by op `checked` (`emit: rows`, same `checks`/`check_form`/`checks_table`, `reason_column: ${reason_column}`).

`exceptions` stays the first output and its op is byte-identical to 1.1.0. Parameter absent ⇒ `apply_params` drops the slot, so `checked` = the input unchanged and `exceptions` == 1.1.0 (tested). `infer_bump(1.1.0 → 1.2.0) = minor`. Library keys are the same as 1.1.0. For WF-HR-12 v2 the pack wires `${s07.checked}` with `reason_column: "ghi_chu"` (or the AJ marker name).

**Library `template_report_fill@1.1.0`** = 1.0.0 plus optional parameter/input `mode` → `deliverables[0].template.mode`. Allowed values are `fill | marker`; the schema enum also contains `update_by_key`, but this definition never passes `key`/`set`, so a usage with that value is refused at bind. Absent ⇒ the slot is dropped, which gives the 1.0.0 deliverable (tested: same op params). `infer_bump = minor`. It answers its **own** key `report:điền mẫu theo ô`; this is the `table_report_file@1.0.1` precedent, with the same skill_id and its own `provenance.library_key`. ⇒ **B's WF-HR-12 s08 workbook row must start with "Điền mẫu theo ô …"** (e.g. "Điền mẫu theo ô đánh dấu D02-LT"); `phrase_key` = `<type>:<first 4 words>`.

## Generator impact (checked: per-key `_pick` on the current library vs the HEAD library)

```
CHANGED evaluator:kiểm tra lỗi thông   row_rule_check 1.1.0 -> 1.2.0
CHANGED evaluator:kiểm tra trường bắt  row_rule_check 1.1.0 -> 1.2.0
CHANGED report:điền mẫu theo ô         None -> template_report_fill 1.1.0
(148 keys; report:lập báo cáo theo stays template_report_fill 1.0.0 ⇒ wf_hr_08 does not move)
```

**For B to know**: no checked-in pack or draft changed, and every finished pack stays pinned to `row_rule_check@1.1.0`. On the **next regeneration**, however, every `row_rule_check` usage (H1, H4, H5, H6) moves to 1.2.0. There are two reasons:
- R-13 asked for a new version under the same id/keys.
- Config-named uses (`logic_rows.sentinel`, `report_fold.finding_filter`) take the **newest version by skill_id** (`_pack_from_template_parts._definition`), whatever the key. A separate key would not prevent this.

The move keeps the same wiring: `exceptions` is still the first table output, and its content is identical. The regenerated steps get an extra unused `checked` output, and `test_s2_h4_pack.py:102` (pins `row_rule_check@1.1.0` on H4) would need its pin updated. This is the same thing that happened on 1.0.0 → 1.1.0.

## Commands + output

Python is `PYTHONPATH=$PWD uv run --no-project --python 3.12 --with-requirements services/requirements.txt --with pytest python …`. The scratch venv lacks temporalio, and plain `uv run` fails on the repo's partial `pyproject.toml`.

- Contract trials (all versions): row_rule_check 1.0.0/1.1.0/1.2.0, template_report_fill 1.0.0/1.1.0 → all signatures returned, refuse cases refused, `infer_bump` minor for both new versions.
- `pytest --noconftest services/tests/test_detect_reason_column.py services/tests/test_s2a_library_defs.py` → **38 passed, 1 error** (the error is the PG fixture `pg_store`).
- Wider sweep, `pytest --noconftest` over 31 related files (operation schema/kinds, library defs s1/s2a/s2b/wl_hr/dwf, rule-table tests, h1/h4/h6 packs, generator, `test_s1d_finish`, `test_template_marker`, `test_report_delivery`, `test_mcp_requirements_doc`, `test_workforce_seed_pack`, `test_process_ir_compile`, `test_spec_generator`, `test_work_chain`, …) → **686 passed, 7 skipped, 1 failed, 50 errors**.
  - 50 errors = missing fixtures under `--noconftest` (`pg_store` ×45, `self_hosted_llm` ×5).
  - The 1 failure `test_s1d_finish.py::test_an_omitted_last_step_is_dropped_and_nothing_else_moves` (AMS W1 pack: "cannot omit s04_jira_add_comment") is **pre-existing**: it was reproduced red on a clean `HEAD` worktree. It is not in TECHDEBT.md; it should go into the ledger (not done here, file outside the list).
  - `test_sot_closeout_a1.py` was excluded: importing `services.api.app` needs `AGENTOS_DB_URL`.
- `uvx ruff check` on the 4 changed .py → All checks passed.
- `bash scripts/secret-scan.sh <9 changed files>` → BLOCK=0 WARN=0 INFO=0 CLEAN.
- `python3 docs/integrations/_tools/build_mcp_requirements.py` → `{"systems": 39, "tools": 107, …}`, output md5 unchanged.

## NOT run (needs Postgres / kind)

- PG install → maintainer trial → publish: `test_s2a_library_defs.py::test_s2a_definitions_are_trialled_and_published_in_both_tenants` (it now also expects `row_rule_check` current 1.2.0, `template_report_fill` current 1.1.0, and `mcp_inside_list_resigned_employees` installed in both tenants), `test_dwf_library_defs.py` PG tests, `test_s1e_rule_table.py` PG tests, the `test_s2_h4/h6/s3_h1_pack.py` install tests, `test_wl_hr_library_defs.py` PG, and `test_workforce_seed_pack.py` PG.
- E2E on kind (deploy-fast + a run through ingress): not applicable until the hr-h6 pack is regenerated (T-5′).

## Open for B

1. Accept that regenerated packs move `row_rule_check` to 1.2.0 (behaviour-identical `exceptions`; pin in `test_s2_h4_pack.py` to update), or ask for a separate skill_id (a new definition, not a version).
2. The workbook phrase for s08 must start "Điền mẫu theo ô" to pick `template_report_fill@1.1.0`. B may also pick another phrase: change `provenance.library_key` of 1.1.0 and the test.
3. Ledger the pre-existing `test_s1d_finish` red.
