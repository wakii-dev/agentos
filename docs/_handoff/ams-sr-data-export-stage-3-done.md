# ams-sr-data-export — stage 3 done (T-5 ∥ T-6) + T-4 follow-ups + T-7

## T-5 (W1)
- ams_use_case_keywords 1.27.0 → 1.28.0 (3 UC × 4 rows with project FADS/VADS/TADS; bare «export» 0.25 → «export data»).
- ams_required_fields 1.4.0 → 1.5.0 (4 rows/UC: export_purpose, export_period, export_rule, export_template[template_attachment]).
- ams_use_case_fields 1.31.0 → 1.32.0 (SR-04.2 convention: monitor_only true, monitor_ams_required false, assignee "";
  PL Data/Data/GORIC, Epic FADS-2445/VADS-597/TADS-6550).
- W1-01 1.86.0 → 1.87.0: pins ams_use_case_detect@1.1.0, ams_ticket_required_check@1.3.0; s03_evaluator drops
  missing_export_approval / missing_requester_email. Hand-off contracts re-derived: unchanged.
- export_rule NOT handed by W1-01 (would widen 48 targets) ⇒ orchestrator chose option b (W7 extracts it, below).
- Tests: test_ams_2613_w1_routing.py (new) + W1-01 pin updates.

## T-6 (goldens)
- wf_ams_sr_0{6,7,8}_1.jsonl: 18 Phase-1 cases each + _broken twins; pack_goldens.json 3 rows; test_ams_2613_golden.py (new).
- Found: offline fake engine records a guard-false approval as approved/system ⇒ fixed at W7 level (T-4c).

## T-4 follow-ups
- T-4c: mail_deferred only when outcome == 'card' AND card approved by a person (not system / system:policy); rejected branch
  likewise. 14 tests, red when reverted. EKS 123 passed (20261201-114337-3009392).
- T-4d: W7 step ib_rule_extract = ams_use_case_detect@1.1.0 on the ticket text when no export_rule was handed over.
- Orchestrator: test_s1_w7_pack fixture installs library-ams-intake + self-hosted text tiers (data-class publish gate) — 6 passed.

## T-7
- Generated docs: mcp-requirements.html/.xlsx, mcp-tool-contracts.html. library-table 1.30.0 → 1.31.0 (+3 pin tests).
- Spec §Tasks statuses, Changelog "Phase 1 implemented", AD-15..AD-22.
