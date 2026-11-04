# approver-executor-split — Stage 1 done (2026-11-05)

## Scope
| T | Status | Note |
|---|---|---|
| T-1 owner identity via aegis | code ✅ · pytest ⏳ (no EKS access on this machine) | `mcp_gateway_identity._needs_platform_bearer(policy)`: `policy.transport == "aegis"` (existing `mcp_servers.transport`, `mcp_policy.py:127-129`) or legacy global `gateway` ⇒ `service_bearer(tenant)` + `X-AgentOS-Acting-As`; binding still resolved first. Test `test_owner_identity_aegis_bearer.py` (4). |
| T-2 approval options owner credential | code ✅ · pytest ⏳ | `mcp_options.owner_usage(...)` picks a usage gated by the approval (`mcp_gate._gating_approvals`), same credential_system, source server first; `load_options/call_read(usage=)`. No match ⇒ `choices_unavailable` reason. Test `test_approval_options_owner_credential.py` (7). Limit: hub resolves bindings by exact server_key (W6 OK: read-backs on jira/confluence after the approval). |
| T-3 audit + card | code ✅ · FE ✅ · pytest ⏳ | `tool.call.succeeded/failed` + `approval_id`, `approved_by` (new `tools/mcp_approval_audit.py`, via `mcp_person_pat.approver_of`; system:auto ⇒ on_behalf_of). `PlannedActionsPanel` shows approver + executor; audit page shows approved_by/acting_as first; guides vi/en. Extra files (labels live there): `auditPayload.ts`, `auditPayloadLabels.ts`, `en/work.json`. |
| T-4 AMS roles | code ✅ · pytest ⏳ (84 pass locally w/o DB; 9 need DB) | `VALID_ROLES` + legacy map + realm files (+ golden user `ams.approver`) + domain pack `builtin/ams.json` (26 grants; table in spec D-5) + role labels. `verify_domain_pack ams --code-only` OK. |
| T-12 admin binds own credential | code ✅ · pytest ⏳ | `mcp_credentials.may_bind_credential`: owner's own OR (admin AND cred.owner == actor). Resolve `_STATE_SQL` accepts c_owner ∈ {owner, bound_by}. Audit `mcp.credential.bound` + `bound_by`, `credential_owner`. 5 tests. |

## Gates run
- `ruff` clean on all touched py (agents).
- FE: `npm run i18n:extract` (6232 ids) · `npm run check:fe` OK · `npx vitest run` 2594 pass / 2 fail — both red on clean `ci` 5b54c1e0 (#1839), branch adds no net-new failure.
- Backend pytest: NOT RUN — machine lacks `~/.kube/agentos-eks-dev.yaml` / AWS profile `agentos-dev`. Pending owner.

## Review notes (for G8)
- T-12: refusal audit `mcp_credential_gate.acting_identity` (:228) still names workflow owner as acting_as for skill_owner_secret; runtime does not re-check `bound_by` is still admin.
- T-3: egress guard events (`mcp_egress_guard.py:460`) still record raw `decided_by` (may be `system:auto`).
- T-4: `workflow.publish_wide`/`skill.publish_wide` not granted to ams.*; `skill_type.propose/list` not to operator.

## Pending gate command (run when EKS access exists)
`DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh services -n 8 -ra` + compare failing list to a `ci` baseline run.

## Stage 2 — T-5 impact (D-6), measured 2026-11-05 on ci-agentos (GET /bff/api/approvals?status=pending, admin factory.admin.fpt, read-only)
- 31 pending: `platform.admin` 25 (W1/W2-style s02/s04 approvals, 2026-10-28…11-03), `finance.approver` 4 (s03), `hr.approver` 2 (s09).
- After R-8: the 25 `platform.admin` ones become admin-only (before: anyone with `approvals.decide`, e.g. finance.approver). Pending rows keep their pinned approver_role; new runs of AMS packs get `ams.approver` (T-6). The 6 finance/hr rows are unaffected for holders of those roles.
- Impact SQL (for DB access): see T-5 report — `approvals` pending with non-empty approver_role joined to O-4 `worker_members`.
