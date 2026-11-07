# hr-16-work-assignment-decision — Stage 3 agent F (T-6, T-7, T-9)

Plan: `docs/specs/hr-16-work-assignment-decision.html`. Branch `feat/1930-hr-16-work-assignment-decision`. No commit. EKS gate skipped (user decision 2026-11-07: test end to end on the CI portal).
Owner decision 2026-11-07: worker `wk_hr_h9` and `wf_hr_16` run at delegation L0.

## Progress log (one line per finished file)
- [start] handoff created; context read (spec, stage 1/2 handoffs, hr-h6 / hr-h8 / ams-log-trace packs).
- T-9 done: docs/specs/hr-12b-bhxh-decrease-maternity.html §Design sentence fixed (union, writers.py _seed_servers); grep 'sẽ ghi đè' = 0.
- [resume] pack generator NOT usable: template workbook HR-Workflow-AI-v02 absent on this machine and generate() deletes foreign drafts; spec+orchestrator say hand-written pack (precedent ams-log-trace.json). Building packs/hr-h9-work-assignment-decision.json via a throwaway builder in tmp/, then validating with pack_checks.
- T-7: library-table.json 1.17.0 + table_group_summary@1.0.0 + trial case; test_s2b_library_defs.py pin 1.16.0->1.17.0 (necessary, pin outside F list).
- [wip] throwaway builder /tmp/hr16_steps_a.py (s01..s08c) written; part B (checks, warnings, fill) next; builder output -> packs/hr-h9-work-assignment-decision.json (hand-written pack, no authoring overlay: generator needs the absent HR template workbook and would delete foreign drafts).
- [wip] builder /tmp/hr16_build.py wrote packs/hr-h9-work-assignment-decision.json; validating with loader.published_definition
- manifest: hr-h9-work-assignment-decision appended to workers.
- services/tests/test_hr_work_assignment_pack.py: skeleton + probe written; wf_hr_16.jsonl draft (1 case) written.
- [BLOCKED] s14_fill: library-report.json template_report_fill@1.3.0 op hard-codes deliverable format 'xlsx' (+ sheet required), so a .docx fill cannot be expressed through the skill; wf_hr_16 otherwise runs s01..s13 on the fake engine. Needs an optional 'format' param on the 1.3.0 skill (agent D's file). Asked coordinator.
- stage-2 gap fixed by F (coordinator-approved): packs/library-report.json template_report_fill@1.3.0 got optional param 'format' (xlsx default | docx; op deliverable format=${format}; absent optional resolves to its declared default like skill_library.apply_params does); trials/library-report.json 1.3.0 case + refuse for non-string format. 1.0.0-1.2.0 untouched (asserted byte-equal). xlsx call without format still resolves to format xlsx + sheet.
- OPEN GAP (generic, not patched per-case): an empty source day (totalEmployee 0, data []) gives a column-less frame, so s03_scope fails loud ('jobTitleCode is not defined ... available columns: [pham_vi]'). Golden case hr16_empty_day_20261107 pins run.status=failed. A daily schedule would go red on quiet days; needs a generic empty-frame/skip rule (coordinator decision).
- goldens: wf_hr_16.jsonl (1 case: 4 shops KB1/KB2/KB3/missing-mapping, expectations = verified rows+warnings) and wf_hr_16_broken.jsonl written; empty-day case dropped from golden (fails evidence gate).
- goldens: wf_hr_16.jsonl (1 case: 4 shops KB1/KB2/KB3/missing-mapping; expectations = rows+warnings from the verified run) and wf_hr_16_broken.jsonl written; the empty-day case is covered by a test instead (golden evidence gate needs a conclusion).
- test_hr_work_assignment_pack.py: real tests written (probe removed).
- RAI draft: docs/_handoff/hr-16-work-assignment-decision-rai-draft.json (unsigned: signed_by/signed_at null, decision pending, items false, L0).

## Final summary (agent F)

### Files
- `packs/hr-h9-work-assignment-decision.json` (new, hand-written; built with a throwaway script, not committed), `packs/sync/manifest.json` (+workers)
- `packs/library-table.json` 1.17.0 (+`table_group_summary@1.0.0`), `packs/trials/library-table.json` (+case)
- `packs/library-report.json` + `packs/trials/library-report.json`: **stage-2 gap fixed by F** (optional `format` param xlsx|docx on `template_report_fill@1.3.0`; coordinator approved; 1.0.0-1.2.0 unchanged)
- `services/tests/fixtures/workflow_golden/wf_hr_16.jsonl`, `wf_hr_16_broken.jsonl`; `services/tests/test_hr_work_assignment_pack.py` (13 tests)
- `docs/_handoff/hr-16-work-assignment-decision-rai-draft.json` (DRAFT, unsigned, L0); spec hr-16 AD-8/AD-9 + T-6/T-7 status; `test_s2b_library_defs.py` pin 1.16.0 -> 1.17.0
- Not done: `intent_golden/factory.jsonl` labels for wf_hr_16 (not required by any local test; add before CI intent eval).

### Workflow wf_hr_16 steps
s01_list fetch -> s02s/s02j intake (mapping sheets) -> s02b bst table -> s03_scope -> s03a/s03b dates -> s04_job lookup -> s05_shop lookup -> s06_candidate -> s07a_rank sort -> s07b_pick group summary -> s08a/b lookups -> s08c_assign -> s09 row check -> s10a..f shop counts + warnings -> s11a..g unions -> s11_warnings -> s12_keep partition -> s13_order sort -> s14a_select -> s14_fill (docx, split_by shopCode). No approval step, no model step.

### Results (local, `--noconftest`)
- pack test + s2a/s2b library defs + report_split_by + report_delivery + transform_sort: **118 passed, 2 errors** (the 2 errors need the PG `pg_store` fixture).
- Golden (fake engine, real runner+scorer): strict 1.0, evidence 1.0, writes 0, pii 0; broken golden exits 1 (strict 0.0). ruff clean; `lint-guardrails.sh`: no BLOCK line.
- Also run: intent router/golden fixture 43 passed (2 PG errors), pack_sync_plan/dwf_pack_lint ok, `test_workforce_seed_pack.py` 18 errors = `pg_store` missing (not run, not counted as passed).
- `test_gov_rai_records.py`: 2 reds (`test_every_pilot_worker_has_one_signed_record`, `test_cli_default_reads_the_store`) reproduce on a clean HEAD worktree = pre-existing; my unsigned draft adds a third (`test_unevidenced_items_are_stated_conditions_not_passes`: status 'pending') until A signs.

### Open gaps
1. Empty source day (`totalEmployee 0`) stops loud at s03_scope (column-less frame); a daily schedule would go red on quiet days. Needs a generic empty-table rule. Pinned by `test_a_day_with_no_change_does_not_produce_files`.
2. The generator was not used (workbook absent, would delete foreign drafts); pack is hand-written per spec/AD-9.

### CI-portal E2E must check
Stored inputs (template .docx, mapping .xlsx) upload once and reuse; run with a date that has changes (e.g. 2026-06-01, 11 rows) with an HR account holding Inside rights; one .docx per shop named `QDPC_<shopCode>_<ddMMyyyy>.docx`, none for a shop missing from the mapping; "Cảnh báo theo shop" shown first on the result screen; open files in Word (cells filled, yellow dropped, layout intact); 403 shows the Inside message; schedule trigger identity (AD-4); `pg_store` tests and the RAI/pack_lint reds on EKS/CI.
