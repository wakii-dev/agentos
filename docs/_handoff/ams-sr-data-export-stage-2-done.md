# ams-sr-data-export — stage 2 done (T-4: W7 Phase 1)

- W7 pack 1.0.0 → 1.1.0; wf_ams_sr_06_1/07_1/08_1 1.1.7 → 2.0.0, built from overlay + block
  authoring/blocks/ams_data_export.json + fragments authoring/fragments/wf_ams_sr_0{6,7,8}_1.json via _dwf_finish_support._finished().
- Servers: jira, jira-files, jira-requester-read (read), ict-employee-title, lc-employee-title. No jira-write / jira-files-write /
  data-warehouse / mail (R-17, R-23). Tenants: SR-06.1 fptshop; SR-07.1, SR-08.1 long_chau (R-2).
- Flow: ib_start (Monitor) → ib_ticket → ib_facts → (ib_sheet_fetch header ∥ ib_image_fetch OCR ∥ ICT title ∥ LC title) → ib_titles
  → ib_decide → ib_w104 (hand-off W1-04: issue_key, keep_status true, greeting, result, cause, requester_action, reply_body;
  item_key ${issue_key}:conclusion) | ib_mail → ib_card (approver_from ${monitor}, ams.approver) → s09_mail_send_slot (guard False).
- ib_decide.outcome: card | monitor-missing | ticket-unread | chain-config-missing | template-unreadable | title-unknown |
  title-missing | title-read-failed | confirm-missing. Review codes on s09: monitor_missing, ticket_unread, chain_config_missing,
  template_unreadable, title_unknown, title_read_failed, mail_deferred.
- Mail columns (ib_mail): mail_subject, mail_body, mail_attachments [{ref, filename}], attachment_names; confirm line once.
- Tables W7 1.0.0: ams_data_export_chains, ams_bod_members (test BOD NV-MOCK-2691, 2692), ams_title_rank, ams_pii_column_aliases,
  ams_data_export_words. Image limits via fragment inputs image_max_bytes/image_max_px defaulting ${tenant.*} + tenant_params.
- Autonomous (Kiro, accepted by orchestrator): extra review codes ticket_unread / title_read_failed (a read error is never "no
  title"); reject words void a confirm; title lookups capped at 10 people; mail names the ticket key (link = Phase 2 mail config);
  old inputs export_purpose/period/attachment_id/requester_email kept as non-required (other packs' finished output unchanged).
- Needs T-5: W1-01 must hand export_rule to W7.
- Debt to log: _pack_from_template_blocks.check_servers KeyError on ${tenant.*} inside a block.
- Tests: test_s1_w7_pack.py (rewritten), test_ams_2613_w7_flow.py (new); collateral updated: test_s1d_platform, test_ams_2420_image_shrink,
  test_ams_approval_title_rules (45→42), test_s1c_route_handoff.
- Gate: EKS 154 passed / 8 failed (all in test_s1c_route_handoff: 5 s08m_confirm_data W1-01 + 3 sr_24_1 lint) — baseline check below.
  pack_lint: RAI only (T-9). check_pack_versions: 0. grep jira-write: 0.
- Baseline origin/ci a60233ff, same file: 8 failed / 1 passed. Branch: 8 failed / 154 passed. Same 8 tests; the only id that
  differs is the parametrised target wf_ams_sr_06_1 → wf_ams_sr_07_1 (SR-06.1 no longer installs in long_chau, R-2), both failing
  on the pre-existing W1-01 ${s08m_confirm_data...confirmed} reference. Branch adds no net-new failure.
