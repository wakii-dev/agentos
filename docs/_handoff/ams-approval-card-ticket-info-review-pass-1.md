# ams-approval-card-ticket-info — senior review pass 1 (#2310)

Scope: full uncommitted diff vs `origin/ci` in `tmp/wt-2310`. No commit made. EKS pytest/E2E not runnable here.

## Scope per task

| T | Deliverable | Code | Wired | Tested locally |
|---|---|---|---|---|
| T-1 | `approval_ticket.py` core, 2 counters, 2 config getters | ✅ | ✅ | ✅ (35 + 18 tests) |
| T-2 | `server_serving_read` in `mcp_options`, reused by `_approval_actor_ready` | ✅ | ✅ | ✅ |
| T-3 | UI `ticketViewOf`/`ticketLineOf`/`ticketSetLine`, `fmtConversationTime`, list line | ✅ | ✅ | ✅ vitest |
| T-4 | `_approval_filters` `issue_keys` search + `ISSUE_KEY_RE` | ✅ | ✅ | ⚠️ needs EKS (file imports `services.api.app`) |
| T-5 | `approval_ticket_read.build_reader` (owner credential only) | ✅ | ✅ via `_reader_for` | ✅ |
| T-6 | wiring: `approval_payload(step_id)`, `handle_approval`, `settle_in_process`, workflow.py 1 line | ✅ | ✅ | ✅ (engines test); real PG/Temporal ⚠️ EKS |
| T-7..T-9 | pack edits (W1, W2, W6, access_grant etc.) + version bumps | ✅ | ✅ | ✅ pack tests |
| T-10 | pack-wide title scan | ✅ | n/a | ✅ 20 passed |
| T-11 | user guides | ✅ | n/a | n/a |
| T-13 | post-deploy metric read | not in this diff (by design) | | |

## Boundary shape

| Boundary | Result |
|---|---|
| (a) `enrich_card` ticket_view ↔ `ticketViewOf` (issue_key, title, priority, reporter, status, monitor, description, captured_at, issue_keys) | match (snake_case both sides, all strings/ISO; `issue_keys` list) |
| (b) pack `${…}` refs ↔ `jira_get_issue` output (`summary`, `priority`, `reporter_name`, `reporter`, `status`, `monitor_name`, `description`) | all keys exist in `tools/mcp_mock/fixtures/jira.json` output_schema |
| (c) `approval_payload` (async, awaited in activity), `handle_approval` (async), `settle_in_process` (async, awaited); `evaluate_and_maybe_auto_approve` stays sync and is not touched | OK |
| (d) metric labels `source`, `reason`, `workflow` only; no ticket content | OK |
| (e) `_approval_filters` reads `issue_key`, `title`, `issue_keys` (list only) | OK |
| (f) Temporal: workflow.py diff = the one call line, file stays 2218 lines; I/O only in the activity; reads capped at 8 s inside a 30 s activity | OK |

## Findings

| Sev | Where | Finding | Fix |
|---|---|---|---|
| P1 | `approval_ticket.py` `_enrich` | On the Temporal path (the real engine) `approval_payload` passes only `step_id`, never `step`, so `default_title(step)` got `{}` and R-4 (default card title) never applied. Tests only exercised it with an explicit `step=`. | When no `step` is given, look the step up in the definition by `step_id`. New test `test_temporal_path_gets_default_title_from_definition_by_step_id`. |
| P2 | `approval_ticket.py` `_enrich` | R-4 was skipped for AMS runs with no ticket key (early return before the title). R-4 is not conditioned on a ticket. | Title applied before the no-ticket early return (HR/other domains still untouched). Test `test_invalid_or_missing_key…` updated to the R-4 behaviour. |
| P2 | `approval_ticket.py` `_clean_declared` | A resolved `issue_keys` list was stored unvalidated (non-strings, unbounded). | Keep only trimmed strings ≤100 chars, max 200 (same bound as the UI); non-list ⇒ `[]`. Test `test_declared_issue_keys_are_sanitised`. |
| P3 | `test_ams_w1_02_ticket_view.py::test_no_write_step_consumes_ticket_view` | Fails locally, and fails the same way on `origin/ci` (s05t/s05a/s05c carry `ticket_view` there too). Pre-existing, not caused by #2310. Not fixed. | none |
| P3 | `approval_amendments.py` 500/500, `mcp_options.py` 499/500 | At budget; no room left. | none |
| P3 | `ruff check services/runtime` | 3 F401 in unrelated files (`intake_from_columns`, `spec_workflow`, `_apply_guard`), pre-existing. | none |

No per-case patch found; no unconfirmed symbol (all grep-confirmed: `definition_for_activity`, `call_read`, `owner_usage`, `WorkflowDefinition.domain`, `WorkflowStep.title`). Security: warnings log only run/step ids and reason; `principal_token=None` so no PAT; React renders description as text (`whitespace-pre-wrap`, no `dangerouslySetInnerHTML`); `build_approval_fact_pack` does not read `ticket_view`/`description`, and enrichment runs after the narrative in `handle_approval`.

## Tests rerun (this machine)

- pytest `--noconftest`: test_approval_ticket 35 ✅, _description 18 ✅, _engines 6 ✅, _read 18 ✅, test_mcp_options_read_server 4 ✅, test_ams_approval_title_rules 20 ✅, test_ams_w1_02_card_title 6 ✅, test_ams_w1_02_conclusion_approval 40 ✅, test_approval_payload_manager 8 ✅. test_ams_w1_02_ticket_view 3 ✅ / 1 pre-existing ❌ (P3).
- Not runnable locally (import `services.api.app` / need PG): test_approval_filters, test_notification_feed, and the other modified pack/test files not listed above.
- `ruff check` on the changed new files: clean.
- UI: `npm run check:fe` ✅; `vitest run src/components/approvals src/lib/approvalTicketView src/lib/format` 11 files, 169 tests ✅.
- `scripts/lint-guardrails.sh` could not run (CRLF in bash on this machine).

## Residual risks needing EKS

- Real `call_read` through the hub with the owner credential (only mocked here); share of `key_only` per workflow (T-13).
- Temporal activity end to end: title now comes from the definition lookup (extra pinned-definition read per card).
- `test_approval_filters`, `test_notification_feed`, and PG-backed pack-loader tests (version bumps, `PackValidationError`).
- Ratchet/guardrail hook and `check-status-sync` on the real commit.
