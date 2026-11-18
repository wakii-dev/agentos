# ams-w1-02-single-card — Stage 1 done (2026-11-18)

Issue #2259 · branch `fix/2259-w1-02-single-card` · spec `docs/specs/ams-w1-02-single-card.html`

## Files changed (by area)
- Orchestration (handoff): `services/runtime/activities/handoff.py`, `handoff_single_card.py` (new), `handoff_compile.py`, `services/runtime/specs/schemas/operation_kinds.schema.json`
- Data: `services/runtime/migrations/approvals_surfaced_at.py` (new, wired in `_steps_core.py`), `services/runtime/store.py` (`list_approvals` order)
- Governance: `services/runtime/approval_auto_rules.py` (auto-approve checks the acting person's PAT)
- API: `services/api/_approval_actor_ready.py` (`actor_source`, reject gate), `routes_approvals.py`, `_approval_cross_tenant.py`
- Library: `packs/library-workflow.json` (`workflow_handoff@1.3.0`), `packs/trials/library-workflow.json`
- Packs: W1 (`wf_ams_w1_01` s07d/s07e/s07f; `wf_ams_w1_02` re-read chains, `actor_source`, `assign_only_run`), W2/W3/W4 conclusion hand-offs (+ authoring, fragments, drafts)
- UI: `services/ui-v2` approvals (`surfaced_at`, `reject_blocked`, yellow frame copy), `auditApi.ts` labels, i18n
- Docs: user guides VN/EN, ADR-0107, spec, this handoff

## Contracts
- `workflow_handoff` params: `single_card: bool`, `business_keys: [str] (minItems 1)`; skill 1.3.0.
- `approvals.surfaced_at TIMESTAMPTZ` (NULL ⇒ `created_at`); `GET /approvals` returns it.
- Approval step `actor_source` {input, item_input, read_tool, read_arg, read_field, resolve_tool, resolve_arg, resolve_field}.
- `actor_readiness.reject_blocked: bool`.
- Audit: `run.handoff.bumped`, `run.handoff.superseded`, `approval.auto_rule.skipped`.

## Verification
- pytest on EKS (`-k "ams or handoff or approval or golden or w1 or w2 or s1_ or s3_ or pack or 2259 or audit or auto_rule"`): branch 69 failed / 7104 passed; merge-base 69 failed / 6894 passed; failing lists identical (74 entries incl. errors, `LC_ALL=C comm`).
- ui-v2: `check:fe` OK; vitest 1 red = `auditEventCatalog` (6 labels missing on `ci` too).
- Deploy dev EKS: pods Running, `/api/healthz` 200, `/api/approvals` 401 unauth, `approvals.surfaced_at` present, library 1.3.0 in pod.
- Not done: E2E with a real Jira ticket (needs an owner-chosen test ticket).

## Versions
No new dependencies.
