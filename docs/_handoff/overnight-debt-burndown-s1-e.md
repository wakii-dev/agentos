# overnight-debt-burndown — S1-e: pre-existing backend reds (TD-0193, TD-0203, TD-0551, registry count, config import cycle)

> Spec: `docs/specs/overnight-debt-burndown.html` (R-2, R-5) · Agent S1-e · 2026-10-20 · nothing committed, ledger and tracker not edited.
> PG: `127.0.0.1:5434` only, `-n 0 -p no:randomly`. `-n 4` was used once, only for the TD-0551 repro the brief asked for.

## Verdicts (for the orchestrator to write into the ledger)

| Item | Layer of the root cause | Kind | Fix | Red-when-reverted test |
|---|---|---|---|---|
| TD-0193 (a) `test_marketing_personas` ×4 | **Product**: `workers/bootstrap_marketing.py` `PUBLISH_POST_SPEC` shipped a report op with `format: "json"`. That format is in neither the `params_report` enum nor `report_delivery.CAPABILITIES`, so the default persona spec was invalid and would have been refused at run time. Nothing reads the `.json` file. | real bug | `format: "csv"`, `filename: publish_post_payload.csv`. The test's failure message used the v2 key `spec['worker_id']` (→ `KeyError`), now `skill_id`. | the 4 existing tests |
| TD-0193 (b) `test_dynamic_formula_excel_export` ×2 | **Test drift**: `ReportArtifact.public_dict()` gained `text` and `deliverables` on purpose (delivery lane). The tests pinned the old 5-key set. The lineage-leak invariant still holds. | test drift | `_PUBLIC_REPORT_KEYS` pins all 7 public keys literally, so a new field such as `column_lineage` still turns the test red | existing |
| TD-0193 (c) `test_extraction_validation_grounding` ×1 | **Product**: `ai/eval/extraction_validation.py:62` read `field["label"]`, but `label` is OPTIONAL in `params_extract`. A schema-valid spec crashed with `KeyError`. | real bug | `label = field.get("label") or field["name"]` | added `output["fields"]` assertion |
| TD-0193 (d) = TD-0182(2) `test_intake_extractor::test_mock_doisoat_chain_builds_end_to_end` | **Test drift**: the mock extractor declares an output only when the doc asks for one, by design ("Absence is meaningful", `intake_extractor_mock.py:200`). The builder adds an implicit report only for structured_data. The test doc had no report cue. | test drift | The test doc now asks for the report and asserts that `output` is non-empty | new `test_mock_doisoat_without_report_cue_declares_no_output` |
| TD-0203 `test_three_report_specs_are_schema_valid` | **Test drift**: the fixture used `format: "json"`. The builder already refuses it, fail-loud. | test drift | fixture uses `md` | new `test_intake_builder_report_formats.py` (json is refused; kept out of `test_intake_builder.py` for the size ratchet) |
| TD-0311 (part) `test_intake_builder::test_batch_resolution_converges_to_zero_unresolved` | **Test drift**: under spec intake-source-ref-lineage R-1 (approved), a `from_ref` that names a source resolves to that source's branch head. The picks therefore chain as A = T1→T4→T5 and B = T2→T3, which leaves ONE dead end (T3), not 3. The `DEAD_END_STEP` gate still refuses the flow. | test drift | expect 1 | existing |
| Skill-type count 14 vs 17 (TD-0311) | **Test/doc drift**: the code is right. `extractor` registers inline (`skill_types/__init__.py:393`). `dataset_sink` and `dataset_source` register deliberately next to their activities (`activities/__init__.py:54-60`, spec `period_dataset_retention/dataset-persist-activity`). | test drift | `test_skill_types_registry` pins the exact 17-id set. `test_platform_context` compares against `len(list_skill_types())`. **CLAUDE.md still says 14 (not my file, the orchestrator should fix it).** | existing |
| `test_platform_context::test_chat_tools_definitions_shape` | **Test drift**: `CHAT_TOOLS` carries the mutating `apply_requirement_change` on purpose. `chat_worker_tools._MUTATING_EXECUTORS` dispatches it, not `TOOL_EXECUTORS`. | test drift | expected set += that tool | new `test_every_chat_tool_has_a_dispatcher` |
| Config import cycle (`test_worker_graceful_shutdown.py` cannot be collected when run alone) | **Product, import structure**: `config_flags`, `config_flags_extra` and `config_tunables` did `from .config import settings` at the top, while `config.py` re-exports them through late imports. Importing any of the three FIRST (`worker.py`, `db_pool.py` and `knowledge/*` import `config_flags_extra` directly) re-entered a half-initialised module. All 3 modules failed (checked: a fresh interpreter per module). | real bug | `config_flag_overrides._LazySettings`: a leaf, attribute-forwarding `settings` handle that resolves at call time. The three modules import it. **`config.py` is untouched** (MR !7 safe). | new `test_config_import_order.py` (fresh interpreter per `config*` module) |
| TD-0551 harness leak | **Harness**: `conftest.py::pg_store` teardown dropped the clone but never unbound `services.api.app._store` / `_executor` / `AGENTOS_DB_URL`, which tests rebind by hand (`test_sessions_api_tenant.py:30`). **Reproduced** in the baseline full suite: all 8 `test_worker_sot_seed.py` setup errors are `FATAL: database "agentos_t_master_p…" does not exist`. Not reproduced by the session family alone at `-n 0` or `-n 4` (953 passed, the 3 reds there are pre-existing and unrelated). | harness | `_pg_snapshot_app_bindings` / `_pg_restore_app_bindings` restore every binding that still points at the clone before the drop | new `test_harness_pg_store_leak.py` (2 ordered tests, `xdist_group`; red before the fix, verified) |

## Files changed (S1-e only)
`services/api/config_flag_overrides.py`, `config_flags.py` (import + docstring), `config_flags_extra.py`, `config_tunables.py` · `services/runtime/ai/eval/extraction_validation.py` · `services/runtime/workers/bootstrap_marketing.py` · `services/tests/conftest.py` · tests: `test_marketing_personas.py`, `test_dynamic_formula_excel_export.py`, `test_extraction_validation_grounding.py`, `test_intake_extractor.py`, `test_intake_builder.py`, `test_platform_context.py`, `test_skill_types_registry.py` · new: `test_config_import_order.py`, `test_harness_pg_store_leak.py`, `test_intake_builder_report_formats.py`.
Sizes: `test_intake_builder.py` 1755 ≤ ceiling 1761. `conftest.py` 946 and `test_intake_extractor.py` 964 are AT their baseline ceilings (someone re-ratcheted the TSV to these numbers). `config_flags.py` 507/609.
`bash scripts/lint-guardrails.sh` → 1 BLOCK, and it is **not mine**: `services/runtime/ai/kb_answer_store.py` is 503 > 500 (+4 lines from another agent; 499 at HEAD). New ruff findings: none (`config_flags.py` 502-506 E402/F401 are pre-existing and identical at HEAD).

## Full PG suite: failing list before vs after
Method: 800 test files in 16 chunks at `-n 0`. Baseline = clean worktree `tmp/wt-s1e-base` at HEAD `5067643` (removed afterwards). After = the main tree, which **includes other S1 agents' in-flight edits**.
- Baseline: 13174 passed, 88 failed, 8 errors → **98 unique failing IDs**.
- After: 13313 passed, 74 failed → **76 unique failing IDs**.
- **Fixed (24):** the 16 targets above, plus 8 × `test_worker_sot_seed.py` (TD-0551), plus 2 × `test_run_corpus_gate.py` (not my change, most likely another agent's KB work).
- **Only in after (2), neither is from S1-e:**
  - `test_config_owner_split_4p.py::TestSizeGate::test_the_owner_keeps_headroom_for_package_4a` — `config_infra.py` is 413 > 400. That file is owned by another agent.
  - `test_temporal_governance_gate.py::test_temporal_governance_gate_escalate_approve_proceeds` — passes on rerun, so it is a load flake.
- **Still red in both (74):** TD-0302 worker seams (`_connect_memory` / `_finalize_worker_result`), runtime_proof frame_envelope, the session_remediation / vault_characterization trio, and others. All are outside the S1-e brief.

<details><summary>Baseline failing IDs (98)</summary>

```
   services.api.error_handlers:error_handlers.py:159 Unhandled API exception on /admin/users
   services.api.error_handlers:error_handlers.py:159 Unhandled API exception on /admin/users/{user_id}/roles
services/tests/runtime_proof/test_proof_ai_generated.py::test_proof_four_step_ai_generated_team_succeeds_on_real_engine
services/tests/runtime_proof/test_proof_lifecycle_e2e.py::test_proof_create_then_run_reaches_succeeded_with_output
services/tests/runtime_proof/test_proof_topo_sort_activate.py::test_proof_activate_topo_sort_fixes_out_of_order_on_legacy_linear_engine
services/tests/test_admin_users.py::test_create_user_accepts_tldless_internal_email
services/tests/test_admin_users.py::test_create_user_ok
services/tests/test_admin_users.py::test_list_users_shape_and_roles_intersection
services/tests/test_admin_users.py::test_set_roles_multi_add
services/tests/test_admin_users.py::test_set_roles_other_admin_can_be_changed
services/tests/test_admin_users.py::test_set_roles_reconcile_only_app_roles
services/tests/test_admin_users.py::test_set_roles_self_lockout_409
services/tests/test_authz_evaluator.py::test_capabilities_for_matches_enforced_decisions
services/tests/test_contract_dead_end.py::test_intake_build_refuses_a_dead_end_branch
services/tests/test_dataset_store_coverage.py::test_multi_day_fetch_without_per_row_business_date_fails
services/tests/test_dataset_store_coverage.py::test_recording_fetch_receipt_reports_parameters_actually_sent_to_replay
services/tests/test_delete_sample_file.py::TestDeleteSampleFileLegacyShape::test_legacy_shape_clears_on_delete
services/tests/test_diagnosis_goals_api.py::test_bottlenecks_ranked_for_finance
services/tests/test_diagnosis_goals_api.py::test_evidence_endpoint
services/tests/test_diagnosis_goals_api.py::test_scope_all_admin_only
services/tests/test_doc_parser.py::TestParseDocumentBytes::test_pdf_parity_and_max_pages
services/tests/test_dynamic_formula_excel_export.py::test_jsonsafe_omits_lineage_on_the_REAL_activity_path_with_spill_enabled
services/tests/test_dynamic_formula_excel_export.py::test_terminal_report_publishes_no_lineage_while_upstream_still_carries_it
services/tests/test_er2_operation_provenance.py::test_concat_join_and_reconcile_union_all_contributing_sources
services/tests/test_extraction_validation_grounding.py::test_field_states_demote_fabrication_without_hiding_it
services/tests/test_intake_builder.py::test_batch_resolution_converges_to_zero_unresolved
services/tests/test_intake_builder.py::test_three_report_specs_are_schema_valid
services/tests/test_intake_extractor.py::test_mock_doisoat_chain_builds_end_to_end
services/tests/test_intake_fetch_columns.py::test_contract_fetch_columns_unavailable_gives_clear_cta_issue
services/tests/test_intake_fetch_columns.py::test_contract_fetch_only_team_unblocks_preflight
services/tests/test_intake_fetch_columns.py::test_contract_no_fetch_preflight_fires_and_known_unchanged
services/tests/test_intake_fetch_columns.py::test_contract_no_fetch_unavailable_when_columns_resolve
services/tests/test_intake_fetch_columns.py::test_contract_unions_fetch_columns_and_skips_preflight
services/tests/test_intake_fetch_columns.py::test_contract_url_fetch_does_not_require_tabular_sample
services/tests/test_intake_sheet_pick_route.py::test_picking_SEVERAL_sheets_via_repeated_field
services/tests/test_intake_sheet_pick_route.py::test_picking_a_sheet_restores_that_sheets_row_sample_without_reupload
services/tests/test_intake_sheet_pick_route.py::test_picking_an_absent_sheet_is_a_400_naming_what_exists
services/tests/test_intake_sheet_pick_route.py::test_upload_carries_every_offered_sheets_rows_into_the_session
services/tests/test_intake_zip_upload.py::test_sample_columns_accepts_zip_of_one
services/tests/test_jwks_cache.py::test_jwk_set_fetched_once_across_many_verifications
services/tests/test_jwks_cache.py::test_kid_rotation_triggers_one_refresh_then_verifies
services/tests/test_marketing_personas.py::test_default_spec_registry_maps_capability_to_spec
services/tests/test_marketing_personas.py::test_default_spec_validates[publish.post-An \u0110\u0103ng B\xe0i-spec2]
services/tests/test_marketing_personas.py::test_every_template_spec_is_valid
services/tests/test_marketing_personas.py::test_template_compiles_with_every_spec_bound
services/tests/test_migration_ddl_guards.py::test_narrowed_guard_swallows_expected_but_reraises_unexpected
services/tests/test_platform_context.py::test_chat_tools_definitions_shape
services/tests/test_platform_context.py::test_exec_list_skill_types_shape
services/tests/test_provision_ain_realm.py::test_admin_sa_roles_match_contract
services/tests/test_provision_ain_realm.py::test_plan_surfaces_admin_client_and_roles
services/tests/test_rc6_recording_bind_trial.py::TestRC6TrialReplaysTaughtRecording::test_mode_b_trial_replays_taught_recording
services/tests/test_report_output_validation.py::test_classic_report_alias_stays_unsupported_while_v2_output_normalizes_it
services/tests/test_report_output_validation.py::test_contract_summary_blocks_unknown_format_even_when_definition_cannot_build
services/tests/test_retrieval_eval.py::TestSemanticRecall::test_real_provider_is_not_mock
services/tests/test_routes_intake.py::TestSampleColumns::test_sample_columns_cleans_up_temp_file
services/tests/test_routes_intake.py::TestSampleColumns::test_sample_columns_csv_returns_columns
services/tests/test_routes_intake.py::TestSampleColumns::test_sample_columns_persists_on_session
services/tests/test_routes_intake.py::TestSampleColumns::test_sample_columns_runs_before_intake_extract
services/tests/test_routes_intake.py::TestSampleColumns::test_sample_columns_traversal_basename_cannot_escape_tempdir
services/tests/test_routes_intake.py::TestSampleColumns::test_sample_columns_xlsx_returns_columns
services/tests/test_run_corpus_gate.py::TestCliExitCodes::test_all_domains_pass_exit_0
services/tests/test_run_corpus_gate.py::TestCorpusDiscovery::test_each_domain_runs_with_full_verdict_accuracy
services/tests/test_run_step_io_log.py::test_step_io_log_persisted_and_handoff_chain
services/tests/test_session_remediation_revoke_pg.py::test_a_legacy_row_with_an_unknown_workflow_scope_fails_closed
services/tests/test_session_remediations_migration_pg.py::test_the_schema_then_reconciliation_are_registered_once_in_dependency_order
services/tests/test_session_vault_characterization.py::test_class_attribute_set_is_exactly_the_documented_surface
services/tests/test_skill_types_registry.py::test_api_list_skill_types
services/tests/test_skill_types_registry.py::test_registry_has_13_types
services/tests/test_sot_closeout_a1.py::TestBuilderKinds::test_kinds_from_validator
services/tests/test_spec_workflow.py::TestCrossStepWiring::test_divergent_input_wired_to_sole_dependency_output
services/tests/test_sse_streams.py::test_run_events_envelope_shape
services/tests/test_temporal_ai_generated.py::test_ai_generated_and_noop_execute_on_temporal
services/tests/test_temporal_ai_generated.py::test_inprocess_executor_runs_ai_generated_and_noop
services/tests/test_time_utils_sot.py::test_product_code_has_one_utc_iso_implementation
services/tests/test_v2_setup_recording_contracts.py::test_v2_columns_and_params_exact_envelopes
services/tests/test_worker_memory_activation.py::TestDegradesOnError::test_connect_failure_degrades
services/tests/test_worker_memory_activation.py::TestDegradesOnError::test_missing_runs_table_degrades
services/tests/test_worker_memory_activation.py::TestKillSwitch::test_disabled_returns_no_memory
services/tests/test_worker_memory_activation.py::TestResolve::test_happy_path_attaches_working_store
services/tests/test_worker_memory_activation.py::TestResolve::test_passes_dsn_from_store_to_connect
services/tests/test_worker_memory_activation.py::TestResolve::test_run_without_tenant_returns_no_memory
services/tests/test_worker_memory_activation.py::TestResolve::test_unknown_run_returns_no_memory
services/tests/test_worker_result_failure.py::test_blocked_result_also_raises
services/tests/test_worker_result_failure.py::test_failed_result_default_type_when_no_error_code
services/tests/test_worker_result_failure.py::test_failed_result_raises_application_error
services/tests/test_worker_result_failure.py::test_invoke_of_raising_activity_then_finalize_raises
services/tests/test_worker_result_failure.py::test_non_retryable_exc_surfaces_as_non_retryable_type[<lambda>-PermissionError]
services/tests/test_worker_result_failure.py::test_non_retryable_exc_surfaces_as_non_retryable_type[<lambda>-ValueError]
services/tests/test_worker_result_failure.py::test_succeeded_empty_output_returns_empty_dict
services/tests/test_worker_result_failure.py::test_succeeded_result_returns_output
services/tests/test_worker_sot_seed.py::TestFallback::test_load_from_db_is_a_mirror_drops_ghosts
services/tests/test_worker_sot_seed.py::TestParity::test_human_approver_override_preserved
services/tests/test_worker_sot_seed.py::TestParity::test_load_from_db_matches_hardcode
services/tests/test_worker_sot_seed.py::TestParity::test_owner_role_and_risk_preserved
services/tests/test_worker_sot_seed.py::TestParity::test_parity_is_through_the_db_not_fallback
services/tests/test_worker_sot_seed.py::TestSeed::test_capability_catalog_covers_finance_caps
services/tests/test_worker_sot_seed.py::TestSeed::test_seed_is_idempotent
services/tests/test_worker_sot_seed.py::TestSeed::test_seed_populates_workers_and_capabilities
```
</details>

<details><summary>After failing IDs (76)</summary>

```
   services.api.error_handlers:error_handlers.py:159 Unhandled API exception on /admin/users
   services.api.error_handlers:error_handlers.py:159 Unhandled API exception on /admin/users/{user_id}/roles
services/tests/runtime_proof/test_proof_ai_generated.py::test_proof_four_step_ai_generated_team_succeeds_on_real_engine
services/tests/runtime_proof/test_proof_lifecycle_e2e.py::test_proof_create_then_run_reaches_succeeded_with_output
services/tests/runtime_proof/test_proof_topo_sort_activate.py::test_proof_activate_topo_sort_fixes_out_of_order_on_legacy_linear_engine
services/tests/test_admin_users.py::test_create_user_accepts_tldless_internal_email
services/tests/test_admin_users.py::test_create_user_ok
services/tests/test_admin_users.py::test_list_users_shape_and_roles_intersection
services/tests/test_admin_users.py::test_set_roles_multi_add
services/tests/test_admin_users.py::test_set_roles_other_admin_can_be_changed
services/tests/test_admin_users.py::test_set_roles_reconcile_only_app_roles
services/tests/test_admin_users.py::test_set_roles_self_lockout_409
services/tests/test_authz_evaluator.py::test_capabilities_for_matches_enforced_decisions
services/tests/test_config_owner_split_4p.py::TestSizeGate::test_the_owner_keeps_headroom_for_package_4a
services/tests/test_contract_dead_end.py::test_intake_build_refuses_a_dead_end_branch
services/tests/test_dataset_store_coverage.py::test_multi_day_fetch_without_per_row_business_date_fails
services/tests/test_dataset_store_coverage.py::test_recording_fetch_receipt_reports_parameters_actually_sent_to_replay
services/tests/test_delete_sample_file.py::TestDeleteSampleFileLegacyShape::test_legacy_shape_clears_on_delete
services/tests/test_diagnosis_goals_api.py::test_bottlenecks_ranked_for_finance
services/tests/test_diagnosis_goals_api.py::test_evidence_endpoint
services/tests/test_diagnosis_goals_api.py::test_scope_all_admin_only
services/tests/test_doc_parser.py::TestParseDocumentBytes::test_pdf_parity_and_max_pages
services/tests/test_er2_operation_provenance.py::test_concat_join_and_reconcile_union_all_contributing_sources
services/tests/test_intake_fetch_columns.py::test_contract_fetch_columns_unavailable_gives_clear_cta_issue
services/tests/test_intake_fetch_columns.py::test_contract_fetch_only_team_unblocks_preflight
services/tests/test_intake_fetch_columns.py::test_contract_no_fetch_preflight_fires_and_known_unchanged
services/tests/test_intake_fetch_columns.py::test_contract_no_fetch_unavailable_when_columns_resolve
services/tests/test_intake_fetch_columns.py::test_contract_unions_fetch_columns_and_skips_preflight
services/tests/test_intake_fetch_columns.py::test_contract_url_fetch_does_not_require_tabular_sample
services/tests/test_intake_sheet_pick_route.py::test_picking_SEVERAL_sheets_via_repeated_field
services/tests/test_intake_sheet_pick_route.py::test_picking_a_sheet_restores_that_sheets_row_sample_without_reupload
services/tests/test_intake_sheet_pick_route.py::test_picking_an_absent_sheet_is_a_400_naming_what_exists
services/tests/test_intake_sheet_pick_route.py::test_upload_carries_every_offered_sheets_rows_into_the_session
services/tests/test_intake_zip_upload.py::test_sample_columns_accepts_zip_of_one
services/tests/test_jwks_cache.py::test_jwk_set_fetched_once_across_many_verifications
services/tests/test_jwks_cache.py::test_kid_rotation_triggers_one_refresh_then_verifies
services/tests/test_migration_ddl_guards.py::test_narrowed_guard_swallows_expected_but_reraises_unexpected
services/tests/test_provision_ain_realm.py::test_admin_sa_roles_match_contract
services/tests/test_provision_ain_realm.py::test_plan_surfaces_admin_client_and_roles
services/tests/test_rc6_recording_bind_trial.py::TestRC6TrialReplaysTaughtRecording::test_mode_b_trial_replays_taught_recording
services/tests/test_report_output_validation.py::test_classic_report_alias_stays_unsupported_while_v2_output_normalizes_it
services/tests/test_report_output_validation.py::test_contract_summary_blocks_unknown_format_even_when_definition_cannot_build
services/tests/test_retrieval_eval.py::TestSemanticRecall::test_real_provider_is_not_mock
services/tests/test_routes_intake.py::TestSampleColumns::test_sample_columns_cleans_up_temp_file
services/tests/test_routes_intake.py::TestSampleColumns::test_sample_columns_csv_returns_columns
services/tests/test_routes_intake.py::TestSampleColumns::test_sample_columns_persists_on_session
services/tests/test_routes_intake.py::TestSampleColumns::test_sample_columns_runs_before_intake_extract
services/tests/test_routes_intake.py::TestSampleColumns::test_sample_columns_traversal_basename_cannot_escape_tempdir
services/tests/test_routes_intake.py::TestSampleColumns::test_sample_columns_xlsx_returns_columns
services/tests/test_run_step_io_log.py::test_step_io_log_persisted_and_handoff_chain
services/tests/test_session_remediation_revoke_pg.py::test_a_legacy_row_with_an_unknown_workflow_scope_fails_closed
services/tests/test_session_remediations_migration_pg.py::test_the_schema_then_reconciliation_are_registered_once_in_dependency_order
services/tests/test_session_vault_characterization.py::test_class_attribute_set_is_exactly_the_documented_surface
services/tests/test_sot_closeout_a1.py::TestBuilderKinds::test_kinds_from_validator
services/tests/test_spec_workflow.py::TestCrossStepWiring::test_divergent_input_wired_to_sole_dependency_output
services/tests/test_sse_streams.py::test_run_events_envelope_shape
services/tests/test_temporal_ai_generated.py::test_ai_generated_and_noop_execute_on_temporal
services/tests/test_temporal_ai_generated.py::test_inprocess_executor_runs_ai_generated_and_noop
services/tests/test_temporal_governance_gate.py::test_temporal_governance_gate_escalate_approve_proceeds
services/tests/test_time_utils_sot.py::test_product_code_has_one_utc_iso_implementation
services/tests/test_v2_setup_recording_contracts.py::test_v2_columns_and_params_exact_envelopes
services/tests/test_worker_memory_activation.py::TestDegradesOnError::test_connect_failure_degrades
services/tests/test_worker_memory_activation.py::TestDegradesOnError::test_missing_runs_table_degrades
services/tests/test_worker_memory_activation.py::TestKillSwitch::test_disabled_returns_no_memory
services/tests/test_worker_memory_activation.py::TestResolve::test_happy_path_attaches_working_store
services/tests/test_worker_memory_activation.py::TestResolve::test_passes_dsn_from_store_to_connect
services/tests/test_worker_memory_activation.py::TestResolve::test_run_without_tenant_returns_no_memory
services/tests/test_worker_memory_activation.py::TestResolve::test_unknown_run_returns_no_memory
services/tests/test_worker_result_failure.py::test_blocked_result_also_raises
services/tests/test_worker_result_failure.py::test_failed_result_default_type_when_no_error_code
services/tests/test_worker_result_failure.py::test_failed_result_raises_application_error
services/tests/test_worker_result_failure.py::test_invoke_of_raising_activity_then_finalize_raises
services/tests/test_worker_result_failure.py::test_non_retryable_exc_surfaces_as_non_retryable_type[<lambda>-PermissionError]
services/tests/test_worker_result_failure.py::test_non_retryable_exc_surfaces_as_non_retryable_type[<lambda>-ValueError]
services/tests/test_worker_result_failure.py::test_succeeded_empty_output_returns_empty_dict
services/tests/test_worker_result_failure.py::test_succeeded_result_returns_output
```
</details>
