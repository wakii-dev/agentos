# digital-worker-factory — Stage 0B + 0C + registry R1 done (2026-10-24)

Slices (detail in each handoff): 0b-defs · 0b-gen (+ gen-mapping) · 0b-lint · 0b-gate · 0b-golden · 0b-lib2 · 0c-run · 0c-wire · 0c-portal · capability-registry r1-done · r1-ui.

## Scope
| T | Status | Evidence |
|---|---|---|
| factory T-0c | ✅ (18 defs: 17 MCP + generic rule-table decision; 4 platform step types are built-ins; Cowork web defs deferred until recordings) | `test_dwf_library_defs.py` 45 |
| factory T-2 | ✅ 15 drafts, 68 workflows, 305 steps (AMS 220 + HR 85); mapped 88 / partial 51 / needs-new 123 | `pack_from_template --check` exit 0 |
| factory T-3 | ✅ | `test_dwf_pack_lint.py`; real packs lint 0 |
| factory T-4 | ✅ unit; real ingress run = E2E stage | `test_workflow_golden_*` 42 |
| factory T-5, T-6 | ✅ (ADR-0093 Proposed — B signs) | trigger exactly-once, handoff fail-loud/loop/idempotent |
| factory T-7 | ✅ | readiness at publish/activate/run/schedule/handoff; `agentos_factory_*`; audit requester+acting_as |
| enabler T-6 | ✅ | one readiness function with scope (`all`/`workflow`/`trigger:<id>`) |
| enabler T-7 | ✅ code; Playwright on kind = E2E stage | 11 routes + Portal "Kết nối", user guides |
| registry T-3, T-4, T-4b, T-5 | ✅ (`/capabilities/registry`, OQ-R1-1) | 112 + 87 tests; backfill 3→0; baseline recorded |
| factory T-8 (lane) | ⬜ E2E stage |

## Exit gate (orchestrator)
- Backend: `1399 passed, 8 skipped` (dwf/mcp/capability/credentials/golden/registry/rbac/seed suites). Pre-existing reds (clean HEAD): TD-1950 ×2, `test_spec_workflow::test_divergent_input_wired_to_sole_dependency_output`.
- FE: `check:fe` 0, vitest `1401 passed`. `make contracts-check` OK.

## Autonomous decisions (record in spec §Design)
- Notify-type writes (comment/attach/create issue/mail/employee message) = L2, non-destructive annotation; ONE effective-level function (destructive ≥L3, undeclared write L3, admin may only raise).
- Pack schedules/ticket polls act as the worker OWNER; each trigger is its own credential usage `trigger:<id>`; readiness scoped per entry point.
- HO-shared packs: `<id>.<tenant>` instances; persona names unique per tenant.
- Unattended gateway calls: tenant service token + per-usage PAT header + `X-AgentOS-Acting-As`.
- Registry at `/capabilities/registry` (legacy `/capabilities` kept).

## Ledger
TD-1956…TD-1967.
