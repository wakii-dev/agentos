# ams-inc-15-1-aegis Draft 5 — Execution Prompt
> Plan: docs/specs/ams-inc-15-1-aegis.html Draft 5 (approved 2026-11-17, "approve spec ams-inc-15-1-aegis") · Stages: 2 (+final) · Deliverables: T-19, T-20 (T-21 = deploy/E2E after merge) · Issue #2218

## TASK
Monitor of INC-15.1 is chosen by the person running it (mandatory, from table `ams_monitors`) on every entry
path (manual run form, kb_chat, handoff); it signs every aegis lookup and replaces the ticket's old Monitor (W1-02 writes it).

## WORKING DIR
`tmp/wt-2213`, branch `fix/2213-ams-inc-15-1-aegis` (from `ci`; carries the uncommitted #2213 change = INC-15.1 1.5.4).

## CONTEXT
- Today a pack-table choice source `{table, value, label}` exists ONLY for approval `editable_inputs`
  (`services/api/_approval_table_options.py::table_choices`, reader `workforce_seed/pack_tables.read_table`, per tenant + table name).
- Workflow inputs only accept an MCP-tool source (`tools/mcp_options.py::parse_source`), checked at seed by
  `workforce_seed/pack_checks.check_option_sources`; loaded by `api/_run_form_options.py` (run form) and
  `intent/slot_options.py` (kb_chat); handoff inputs checked by `triggers/targets.check_declared_inputs`.
- Tests: PG harness only on EKS (`scripts/test-eks.sh`) — currently blocked (no `ecr:GetAuthorizationToken`); run
  pack/golden/unit tests offline with `.venv/bin/python -m pytest --noconftest -p no:cacheprovider -o addopts=''`.

## OWNER DECISIONS
- OQ-7: W1-01 → INC-15.1 passes the ticket's Monitor (Jira username) only when it is in `ams_monitors`; otherwise W1-01 routes to W1-02 (AMS picks) as for a ticket with no Monitor.
- OQ-8: W2 reads the SAME tenant table `ams_monitors` (installed by the W1 pack) — no copy.
- OQ-9: only INC-15.1 uses it now; the table source is generic.

## CONSTRAINTS
G0 (fix at the generic tier, one canonical path), G4 (read callers + one example first; no gold-plating), G5 (sizes, no raw env),
P1.2 (no use-case names in production code). No commit inside a stage. Do not touch files of the other stage.

## STAGES (DAG)
### Stage 1 (parallel)
| Agent | Deliverables | FILES TO WRITE | Template |
|---|---|---|---|
| A platform | T-19 | `services/runtime/tools/table_options.py` (new: table source parse + choices, moved from api), `services/api/_approval_table_options.py` (thin re-export), `services/runtime/workforce_seed/pack_checks.py`, `services/api/_run_form_options.py`, `services/runtime/intent/slot_options.py`, `services/runtime/intent/slots.py` (only if needed), `services/runtime/triggers/targets.py`, new tests `services/tests/test_input_table_source.py` | `_approval_table_options.table_choices`, `_run_form_options` MCP branch |
| B pack | T-20 | `services/runtime/workforce_seed/packs/ams-w2-order-payment-investigation.json`, `.../packs/ams-w1-ticket-coordination.json`, `services/tests/fixtures/workflow_golden/wf_ams_inc_15_1.jsonl`, W1 golden fixtures touched by s07c, `services/tests/test_s3_w2_inc151_requester_info.py`, `services/tests/test_ams_2065_inc151_monitor_sso.py`, `services/tests/test_s3_w2_pack.py`, new `services/tests/test_ams_2218_inc151_monitor_chosen.py` | INC-15.1 1.5.4 + W1-02 `s04b_monitor_email` |
- Exit gate: Stage-1 test files green offline; golden INC-15.1 + W1 + W2 suites green; ruff clean.
- Handoff: `docs/_handoff/ams-inc-15-1-aegis-draft5-stage-1-done.md`

### Final: orchestrator re-runs gates, pre-existing-red diff vs `origin/ci`, senior review, secret scan; commit only after B tests (P8.1).

## ERROR RECOVERY
Agent short ⇒ rerun the missing slice narrowly. EKS ECR blocked ⇒ record, run offline.
