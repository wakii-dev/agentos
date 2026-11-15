# ams-log-trace-sr-23-1 — Stage 4 (rebased on ci after !503 + !504) — MR opened

> Issue #2083 · branch `feat/2083-ams-log-trace-oms-employee` (squashed onto origin/ci c38b1331; the pre-rebase
> history is kept on local branch `backup/2083-pre-rebase` = ea070919) · reads stages 1–3.

- Rebase: one squash of stages 1–3 onto ci (the per-commit rebase conflicted on the generated contracts page and the
  spec at every commit). Conflicts resolved: spec rows renumbered after !504's (changelog Bản 2.20, task T-26);
  `library-ict-sales` = !503's 1.5.0 + the soft read `mcp_ict_order_read_get_order_check_snapshot@1.1.0` APPENDED as
  **1.6.0** (pins: test_ict_sales_library_defs, test_ict_sr021_library_defs, test_ict_sr021_einvoice_promotion_defs,
  test_ams_2084_sr232_pack — SR-23.2's entry is checked at index 11 instead of "last"); mock overrides re-added on top of
  !503's fixture; contracts page regenerated.
- !504 shape: a degraded child = status `degraded`, kept in `items` with `tool_error`; the pack reads
  `${s01p_order_snapshot.items.0.tool_error?}` — pinned by `test_the_pack_reads_the_degraded_item_of_the_real_for_each_shape`
  (real `step_for_each.collect` + the step's own bindings).
- Reverse check vs !504's gate: `test_a_password_requester_starts_the_run_only_with_the_soft_read[1.1.0|1.0.0]` — the
  real `assert_requester_identity` on the compiled pack: 1.1.0 ⇒ the run starts; 1.0.0 (no on_tool_error) ⇒
  `CredentialNotReady` sso_required.
- Acceptance (on #2083, coordinator runs it after merge): real ci-agentos run with factory.admin.fpt.
- EKS related suite (`-k "log_trace or ict_sales or ict_sr021 or mcp_tool_contracts or pack or w2 or golden or mcp or
  library or report_png or soft_read or for_each or requester or sr232" -n 8`): branch @b0223538 run
  `20261115-041222-3764060` = 58 failed / 5885 passed; clean ci c38b1331 run `20261115-041302-3765420` = 58 failed /
  5856 passed; **red lists identical** (pre-existing on ci).
- Independent review of the rebase delta: OK, 2 stale spec lines fixed in 50771458 (docs only).
