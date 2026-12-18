# ams-export-rule-template-detect — stage 1 done (#3259)

Spec: `docs/specs/ams-export-rule-template-detect.html` (R-1..R-5, AD-1..AD-6). Branch `fix/3259-export-rule-template-detect` rebuilt on origin/ci 2355aab16 (catch-up 2026-12-16, no commit; owner: «kiểm soát được các tác động đến uc khác»).

## Files changed
| File | Change |
|---|---|
| `packs/library-ams-intake.json` | pack 1.21.0 → 1.22.0; + `ams_ticket_required_check@1.7.0` (= 1.6.0 + sources `column_rule` / `column_template`, outputs `column_missing`, `model_items`, `has_column_list`, `has_column_rule`, `has_sheet`); + extractor `ams_export_spec_classify@1.0.0` (L0, fields has_rule / rule_evidence / has_template / template_evidence, yes\|unclear). 1.2.0–1.6.0 untouched. |
| `packs/trials/library-ams-intake.json` | contract cases for the two new versions |
| `packs/ams-w1-ticket-coordination.json` | W1-01 1.159.1 → 1.160.0: s03l/s03r/s05l pin 1.7.0; new steps `s03x_export_check` (1.7.0), `s03x_export_model` (for_each over model_items, on_item_error continue), `s03x_export_verdict` (column_derive: quote ⊂ ticket_raw, folded) feeding `s03r_required.provided.export_rule/export_template`; s03r_required_values parse reads ticket_raw (description + human comments) and credits a typed list for column_template; s03b `reask_after_reply` also on when the use case has column rows. Tables: `ams_required_fields` 1.59.0 (= ci 1.58.0 + 6 rows of SR-06.1/07.1/08.1: source, label, ask), `ams_data_export_template_words` 1.1.0 (+ `column-rule-word`). pack_version 0.1.1 unchanged. |
| `packs/authoring/ams-w1-ticket-coordination.json` | version 1.160.0, template_words table, s03r_required_values kept equal to finished |
| `packs/ams-w7-data-export.json`, `authoring/blocks/ams_data_export.json`, `authoring/fragments/wf_ams_sr_0{6,7,8}_1.json` | ib_template `template_text` = description + reporter's comments (a pure bullet comment gets the lead line) before the shared parser; SR-06.1 5.1.0, SR-07.1/08.1 4.1.0; pack_version 1.11.0 unchanged |
| `services/tests/test_ams_3259_export_rule_template.py` | new, 31 tests |
| existing tests | see "Expectation changes" |
| spec §Tasks | T-1..T-4 evidence |

## Contract
- `ams_ticket_required_check@1.7.0` input row adds optional `template_words` (table rows); source values `column_rule` / `column_template`.
- `s03x_export_verdict.rows_derived.0`: `export_rule`, `export_template` (quote or ''; rule falls back to s02_detect), `rule_ok`, `template_ok`, `model_note`.

## Expectation changes in existing tests (all spec-driven)
- Version pins: W1-01 1.159.1→1.160.0, ams_required_fields 1.58.0→1.59.0 (many files, mechanical), W7 SR-06.1/07.1/08.1, library pack 1.22.0, test_ams_3254 skill pin 1.7.0, `test_library_ams_intake` (1.7.0 current, 1.6.0 KEPT, new skill id).
- `test_ams_2613_w1_routing`: sources column_rule/column_template; new labels/asks; image no longer a template (OQ-1); golden ask text.
- `test_ams_3008_template_text`: template_words 1.1.0 + kind; new label.
- `test_ams_2333_required_data`: harness runs the s03x steps; rule ask wording.
- `test_ams_3230_reask_after_reply`: the s03b flag expression pin includes the column-row clause (AD-4).

## Verified
- `python3 scripts/check_pack_versions.py --base origin/ci services/runtime/workforce_seed/packs/*.json` → exit 0.
- Red when reverted (local): table sources → 13 red; quote check → 1 red; re-ask flag → 1 red.
## Impact on other use cases (owner requirement)
- `ams_required_fields`: 126 rows; only the 6 SR-06.1/07.1/08.1 export_rule / export_template rows differ (source, ask, label).
- Library: no existing skill version changed (1.2.0–1.6.0 + ams_requester_ask_text identical to ci); added only `ams_ticket_required_check@1.7.0` and `ams_export_spec_classify@1.0.0`, referenced only by W1-01 (s03l, s03x_export_check, s03x_export_model, s03r_required, s05l).
- W1-01: steps added s03x_export_check / _model / _verdict; changed s03b_ask_reasons, s03l/s05l_comment_history (pin), s03r_required, s03r_required_values. Other W1 workflows unchanged. s03b clause is data-driven and on for exactly SR-06.1/07.1/08.1 of 48 use cases (test).
- W7: only ib_template of SR-06.1/07.1/08.1; mail_result and tables unchanged. No workflow golden changed.
- EKS results: see the final report.
