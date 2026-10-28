# access-request-chat-self-service — Stage 3–4 done (T-8, T-6c, T-17…T-22) + kind manual test — 2026-10-28

> Reads: `-stage-2-done.md`, `-review-pass-1.md`, `-review-pass-2.md`. Final review: `-review-final.md`.

## State on kind (verified 2026-10-28)
- SR-10.1 `wf_ams_sr_10_1.fptshop` **1.9.4 published**; W1 1.3.1; 41 W2–W7 workflows patch-bumped (handoff_only + widened `request_reason`).
- Owner credential bindings (ADR-0099) for owner `finance.lead`: jira s01,s02a,s02b,s02e,s04e,s04g; confluence s02f,s02g_confluence_list_spaces,s04h (mock PAT `mcpc_4ee07f7a47ba4b8a` registered for the test); doc-library s02h,s04d.
- Tenant config fptshop: `intent.derive_hosts.jira=reqs.frt.vn`, `.confluence=confluence.frt.vn`, `.atlassian=reqs.frt.vn, confluence.frt.vn` (set via `intent_admin_settings.set_setting`).
- api NetworkPolicy patched by hand to add egress to pods `mcp-transport=aegis:8000` (already in `infra/helm/agentos-api/values-local.yaml`; the cluster ran an older helm release).
- 9router (host :20128) Codex account had expired ⇒ guard fail-closed ⇒ "Em đang bận xíu"; owner re-logged in.
- End-to-end: `run_0cdc256a758745fc` — chat ⇒ form (username + reason) ⇒ confirm ⇒ reads as owner ⇒ 4 suggested groups ⇒ AMS amended `jira_group`=`DX all team` ⇒ `jira-admin.jira_add_user_to_group` with the approver's PAT ⇒ read-back sees the group ⇒ succeeded. (Mock only — real Jira untouched; real user `quangnmp` = Jira username **75627**.)

## Delivered in Stage 3–4
T-8 (SR-10.1 1.9.x overlay), T-8b (golden 31 cases), T-6c (transcript poll + labels), T-17 (admin setting for derive hosts), T-18 (Temporal for_each parent row), T-19 (notify `on_failure: report`), T-20 (vault for option loads, `check_result_refs`, guards on `.items`, owner-credential reads), T-21 (reason required + reference, G1 email refusal, G2 login links, G3 space check in-run, G6 description-only reaches AMS, red asterisk), T-22 (typed values on the approval picker). Ledger TD-2220…TD-2242; TD-2219 Done.

## For CI (after merge + deploy)
1. Verify api egress to aegis (TD-2220). 2. W6 owner (AMS team) registers Jira + Confluence PAT and binds the read usages above; AMS approvers register their own PATs. 3. Set `intent.derive_hosts.{jira,confluence,atlassian}` per tenant via `PUT /admin/intent-settings`. 4. Publish SR-10.1 1.9.4 (CI has 1.7.0). 5. Real test: DatNM11 requests for **75627**, chị Thanh approves. Blockers: Keycloak roles (finance.operator / finance.approver), chị Thanh's new PAT, aegis UC-AO-001 client, ADR-0099 sign-off.
