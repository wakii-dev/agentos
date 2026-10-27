# mcp-aegis-jira-confluence — Stage 4 backend fixes (early review P1/P2 + 3b follow-ups)

> Spec `docs/specs/mcp-aegis-jira-confluence.html` · review `docs/_handoff/mcp-aegis-jira-confluence-review-early.md`
> 2026-10-27 · branch `docs/mcp-aegis-jira-confluence` · not committed · kind context `kind-agentos`.
> FE half of stage 4: `docs/_handoff/mcp-aegis-jira-confluence-stage-4-fe-done.md` (not touched here).

## §13.1 position

- Harness:
  - **Validation** (#3): a dead bearer is caught before the network, from the JWT `exp` only (no signature work).
  - **Governance** (#5): a stale session or a PAT the system no longer accepts becomes the existing resolvable `awaiting_login` wait for THAT person. "No permission" stays final. The approver comes from the activity's own step. The approver's bearer is kept only when the approval gates an `approver_pat` step.
  - **Security** (#4): rotating a PAT is owner-only. Newest-binding session picks never return a machine credential.
  - **Tool** (#2): a contract-declared presence field tells "absent" apart from "found but empty".
- Canonical paths reused:
  - `mcp_client_hub._resolve_token` → `mcp_person_pat.person_identity` (the one person-PAT identity).
  - `refused_by_system` (the one refusal reading).
  - `session_resume.park_and_raise_awaiting_login` + `routes_sessions_resume.resume_shifts_awaiting_login` (the BYOT O-5 post-login path, keyed on the authenticated caller).
  - `mcp_user_token.store_user_token` / `store_approver_token` (the slots).
  - `mcp_wire.contract_view` (the one normaliser of hub + golden).
  - The cross-pack `--finish` (`_dwf_finish_support`).
- New module: `services/runtime/tools/mcp_person_session.py` (bearer liveness, session wait source, refill). No new endpoint, flag, page or setting. `GET /auth/me` gains a side effect: it is the sign-in moment, because the BFF calls it with the fresh token on every login.

## Per finding

| # | Fix (generic rule) | Files | Red when removed (mutation run, each restored) |
|---|---|---|---|
| **P1-1** stale bearer | **Before the call**, `mcp_person_session.bearer_expired` reads the unverified `exp` with a 30 s skew. An absent or expired bearer on a person-PAT call raises `PersonSessionExpired(person, approval_id)`. This replaced the final "Không còn phiên đăng nhập… chạy lại". **Wire codes**: gateway 401 → `code=unauthenticated`, gateway 403 → `forbidden` (`mcp_wire.rpc`). aegis upstream 401 → `upstream_unauthorized`, upstream 403 → `upstream_forbidden` (`mcp_aegis_result`, SDK vocabulary). **`refused_by_system`** reads them: gateway 401 is a session wait (the approver's slot when the step is `approver_pat`). Upstream 401 is a PAT wait (`PersonPatMissing`: the system no longer accepts the PAT, so register/rotate it). Every other 401/403 is the final "không có quyền…" (unchanged copy). **Park**: `park_if_person_wait` (renamed from `park_if_pat_missing`) parks either wait on `awaiting_login`. The inbox task goes to that person, source `mcp-session` (runner) / `mcp-session:approver:<approval_id>`, title "Cần đăng nhập lại để quy trình chạy tiếp", target `/login?next=/runs/<run>`, message = the exact owner copy. **Resume**: `GET /auth/me` → `routes_sessions_resume.resume_session_waits` → `mcp_person_session.refill_waits`. It writes the caller's live bearer into exactly the slot the parked step reads, using the worker id recorded on the wait. A wait is refilled only by its assignee. An approver slot is refilled only while that person is still the approver of the gating approval. Then `resume_shifts_awaiting_login` runs per source. The O-5 path is reused, not forked. **Mock**: `contract.expired_bearer` gives 401 `token_expired` on `/mcp*` and `/tools/*` for every server, before the PAT check. A token with no readable `exp` (`test-token`) is still accepted, and signatures are never verified. Proof level: unit/integration through the real hub + activity + resume path on PG, plus **E2E on kind** (new lane case, below). | `tools/mcp_person_session.py` (new), `tools/mcp_person_pat.py`, `tools/mcp_wire.py`, `tools/mcp_aegis_result.py`, `tools/mcp_client_hub.py` (1 arg), `activities/mcp_call.py`, `api/routes_auth.py`, `api/routes_sessions_resume.py`, `tools/mcp_mock/{contract,server}.py` | exp check → 2 failed · gateway 401 → 1 · upstream 401 → 1 · refill → 2 · approver entitlement → 1 · `/auth/me` hook → 1 · mock exp → 1 |
| **P1-2** usage_id | `usage_id` added to `RESERVED_CALL_INPUTS`. An authored `inputs.step_id` must equal the step's own id (`_assert_no_reserved_inputs`). The activity ignores any `usage_id` input: the usage is its OWN `step_id` with `[i]` stripped. That is the same value `step_for_each` stamps, so for_each is unchanged. It is used for `approver_of` (approver PAT + bearer), the owner-secret usage and the egress step. | `tools/mcp_gate.py`, `activities/mcp_call.py` | reserved → 1 · step_id pin → 1 · activity own step → 1 (`s_grant` with `usage_id: s_grant2` now acts as s_grant's approver) |
| **P2 a** bearer at decide | `gates_approver_step` stores the bearer only when the decided approval is an ancestor (`_gating_approvals`) of a usage of THIS run's definition whose effective strategy is `approver_pat` (`definition_usages` ∩ `usage_strategies`). Before, any `approver_pat` server in the tenant was enough. | `tools/mcp_person_pat.py` | old tenant-wide rule → 2 failed · ancestor check off → 1 |
| **P2 b** self-granted binding | **Chosen: filter the legacy pick + bind once.** `session_vault.PERSONAL_SESSION_KEY_SQL` keeps the two non-service-eligible newest-binding picks (`session_binding_resolver` Priority 3, `workflow_session_bindings` activation snapshot) to login sessions, never `api_cred:` / `social_token:`. This closes the leak class for every machine key, including the pre-existing owner/user slots. `person_identity` binds only when the worker is not yet bound, so `bound_at` is no longer re-stamped per call. **Why not bind→read→unbind**: two parallel steps of the same person and worker race (one unbinds while the other reads), and an unbind could delete a binding the owner made on purpose. **Why not a person read path**: it would be a second vault door. The person check (`owner_sub` = server-derived acting person) stays the authority. The service-eligible pick (Priority 1/`service_eligible_bindings`) was already safe: `bind_worker` never sets it. | `session_vault.py`, `session_binding_resolver.py`, `workflow_session_bindings.py`, `tools/mcp_person_pat.py` | bind-once off → 1 · SQL filter off → 1 |
| **P2 c** admin rotate | `rotate_credential` is owner-only, admin included: "Chỉ chủ sở hữu được thay mã của kết nối này; quản trị chỉ thu hồi được." Revoke is unchanged. (`register_credential` on behalf is not exposed by any route: the route stamps `owner_sub = caller`. Left as is, and an existing test pins it.) | `tools/mcp_credentials.py` | 1 |
| **P2 d** runs.worker_id | Root cause: `Store.create_run`, the only writer of `runs` and so every door, now stamps `worker_id = (SELECT worker_id FROM workflows WHERE id = …)` at start. The F2 `COALESCE(... workflows.worker_id)` fallback is **removed**: decide reads `runs.worker_id`, the start-time snapshot, the same value the dispatch gives the activity as `inputs.worker_id`. The session refill uses the worker id recorded on the wait, i.e. exactly what the activity used. | `store.py` (956 = ceiling), `tools/mcp_person_pat.py` | 1 (and the F2 test is replaced by "transfer after start changes neither") |
| **P2 e** refusal audit | `acting_identity(..., step_id)`: `approver_pat` ⇒ `approver_of(run, step).decided_by`. The activity passes its own usage. | `tools/mcp_credential_gate.py`, `activities/mcp_call.py` | 1 |
| **3b** Confluence ambiguity | Contract key **`x-agentos-presence: "<boolean property>"`** (`mcp_aegis_result.PRESENCE_KEY`). The absent answer carries `false` (`absent_output`). Every other answer gets `true` from `presence_view`, inside `mcp_wire.contract_view`, which is the one normaliser of the hub and the golden engine. Declared on both user lookups (`jira_get_user_access`, `confluence_get_user_groups`, + `found: boolean` property). SR-10.1 **1.3.2** (authoring overlay → cross-pack finish, which changes only `ams-w6-access-config-admin`): the Confluence guards and degrade case read `s02d_confluence_get_user_groups.found`. The display line still lists `.items`. Jira keeps `.name`, which was never ambiguous. Mock mode `no_groups` and golden case `sr10_confluence_account_without_groups` (90003, existing, 0 groups ⇒ phiếu → grant → comment). | `tools/mcp_mock/fixtures/{jira,confluence}.json`, `tools/mcp_aegis_result.py`, `tools/mcp_wire.py`, packs (authoring + finished), golden jsonl, `docs/integrations/mcp-tool-contracts.html` (regenerated) | presence off → 3 failed (contract + golden ×2) · absent `false` off → 1 · pack guard `.found`→`.items` → golden 2 failed (both tenants) |

## E2E (coordinator message) — approval title rule

`e2e/helpers/guideRun.ts`: new `approvalButtonName(page, approval)` applies the Portal order `title → summary → "<workflow_name> — cần anh/chị duyệt"` (from `GET /v2/runs/{id}`) `→ "Một ca làm cần anh/chị duyệt"`. It is used by `aegis-access-grant.spec.ts` (`decide`) and `team-guide-sample.spec.ts`. There is no step-id fallback any more. Also new: `signIn(page, user)`, reused by `guideSession`.

Lane hygiene (aegis): `runFromMenu` / `askInChat` / `decide` sign the actor in again first. The bearer kept at Chạy/Duyệt otherwise has as little as 60 s left (the BFF refreshes only under 60 s; the kind token lives 300 s), so an unrelated case could legitimately park on the new session wait. The dedicated case below tests that wait.

### Lane `aegis-access-grant` (kind, through the ingress): **11 passed (7.2 m)**

The first run had 10 passed plus the new case failing at its inbox step. Its own result explained why: any full Portal load is a sign-in moment (`/auth/me`), so the wait had **already resumed** when the runner opened Việc chờ tôi. That run (`run_6277ee70f7154d8e`) ended `succeeded`: task `mcp-session` completed, comment written. The case was rewritten to prove the sign-in path itself:

| New case | Result |
|---|---|
| Run → `awaiting_approval` → wait **330 s** (kind token 300 s) → AMS approves | `awaiting_login`. `runs.error` = the exact owner sentence, and NOT "không có quyền". Writes **role 1 / group 1 / comment 0**: grants ran as AMS with the bearer kept at Duyệt; only the runner's comment waits. |
| Việc chờ tôi task (read via `GET /tasks/pending`, no Portal load) | title "Cần đăng nhập lại để quy trình chạy tiếp", `source_system=mcp-session`, target `/login?next=/runs/<run>` |
| Open the task's target `/login?next=…`, wait 3 s | still `awaiting_login` (loading the login page does not resume) |
| Sign in | lands on `/runs/<run>` → `succeeded`, writes **1 / 1 / 1**, task gone from pending |

All 10 earlier cases are green, including happy path, reject, 90099, Testers, Jira-only, Tailieu 409, AMS-without-PAT and runner-revokes-PAT.

The first run used `E2E_GUIDE_SHOTS=1`: screenshots 01–11 were retaken, and no 12/12b is kept (it cannot be shot before the resume). A sub-agent read them (the main context never opened an image): no PAT, email or phone. **05** and **08** show raw ids in the run-log lines (`step_id=s03_approval`, `amount=null`, `source_system=mcp-pat:jira`). That is FE log rendering, for the FE owner.

### Lane `team-guide-sample`: **5 failed / 5**, all BEFORE any approval

The changed `approvalButtonName` is not reached in any of them.

| Flow | Stops at | Cause (not in this stage's files) |
|---|---|---|
| wf_ams_inc_08_1, wf_ams_sr_12_1, wf_hr_12, wf_hr_14 | chat clarify | "không có lựa chọn cho …": the Tím clarifier offers other workflows, not the target (intent dispatch/LLM choice) |
| wf_ams_inc_12_1 | `POST /run` refused | "chưa có kết nối RSA Ecom / PIM / Jira + Confluence (AIN) — chủ sở hữu cần đăng ký": owner connections not registered on kind |

The FE/approval-title change is therefore verified only on the SR-10.1 path, which has a title. The summary and workflow-name branches are covered by the FE unit tests (stage-4-fe).

## Exit gate (outputs)

```
pytest -n 0, related batch (117 files: every changed module + neighbours — mcp_*, tb_byot_*, dwf_gate_*,
  routes_mcp_*, routes_tasks, auth_*, ext_t10/12/13, s1c for_each, mr_f_hitl, approvals, session_*,
  d4 bindings, start_run, handoff, run_terminal, W6 pack/golden, s1d finish, store, version pin, …)
  → 2202 passed, 14 skipped; 36 failed + 4 errors, all pre-existing/env (see Open items:
    test_mcp_external_chart ×24 + test_ext_t10_infra_wiring ×2 = missing untracked helm symlink
    data/fake_vendor.py; test_routes_mcp_credentials_triggers ×4 = dwf-wire-demo aegis server without
    base_url)
pytest -n 0 after the last test additions: test_mcp_person_pat, test_mcp_person_session (new),
  test_s3_w6_golden, test_s3_w6_pack, test_mcp_mock_contract, test_mcp_tool_contracts_doc,
  test_mcp_requirements_doc, test_mcp_credentials_store, test_s1d_finish → 303 passed, 2 skipped
mutation run (19 mutations, each restored): 19 RED (table above; 2 were GREEN on the first pass — approver entitlement, P2a gating — and got sharper tests: `test_a_wait_is_not_refilled_once_its_person_no_longer_approves`, `test_an_approval_that_gates_no_approver_step_keeps_no_bearer`); pack guard .found→.items → golden RED
golden SR-10.1 (fake engine): fptshop + long_chau exit 0, 7 cases (4 granted / 3 stopped, +
  sr10_confluence_account_without_groups), decision_strict 1.0, unapproved_writes 0, evidence_rate 1.0,
  http_5xx 0, pii_hits 0; _broken set exit 1 (as designed)
mock contract tests: test_mcp_mock_contract (presence + absent) green; kind probe from the worker pod:
  expired JWT → 401 {"error":"token_expired"}; live JWT / test-token pass the bearer check
cross-pack finish (checked-in drafts + every overlay) → only ams-w6-access-config-admin changed
ruff (all changed .py) → All checks passed
scripts/lint-guardrails.sh (whole repo) → 0 BLOCK in source (the only BLOCKs were in the gitignored
  services/ui-v2/test-results/ trace artifacts of the lane running at that moment)
size: mcp_call 496, mcp_client_hub 484, mcp_wire 482, mcp_gate 405, mcp_credentials 413,
  mcp_person_pat 365, mcp_person_session 166, store 956 (= ceiling 956), routes_auth 206,
  routes_sessions_resume 138, mock server 455, contract 349; tests ≤ 800 (mock_contract 785)
ui-v2: npm run check:e2e ok · eslint --quiet (2 specs + helpers/guideRun.ts) ok
playwright --project=aegis-access-grant → 11 passed (7.2 m)
playwright --project=team-guide-sample → 5 failed (pre-approval; see above)
secret-scan.sh <every changed file + 12 PNGs + guide + regenerated contracts doc> → BLOCK=0 WARN=0 CLEAN
```

## Kind state changes (for B)

- `deploy-fast api worker` (build) + a later `FAST_NO_BUILD=1 … worker api` restart (to drop the policy caches after the catalog refresh).
- Mock image rebuilt (`docker build -f tools/mcp_mock/Dockerfile -t mcp-mock:dev .`), `kind load`, `kubectl apply -f infra/kind/mcp-mocks.yaml`, and every `mcp-mock*` deployment restarted. Probed from the worker pod: a JWT with a past `exp` gets 401 `token_expired`; a live one and `test-token` pass the bearer check.
- Catalog rows `jira.jira_get_user_access` / `confluence.confluence_get_user_groups` (fptshop, long_chau) deleted, and W6 re-seeded in the api pod. This is the same refresh 3b did: catalog rows win over contracts. All 4 rows now carry `x-agentos-presence`. **Any environment that seeded these servers needs the same refresh.**
- `wf_ams_sr_10_1.fptshop` published **1.3.2** (1.3.0/1.3.1 kept, superseded); owner still `finance.lead`.
- `AGENTOS_PLATFORM_ENVIRONMENT=ci` still set on api/worker (verified after the restarts).

## Decisions taken (for spec §Design / B)

- **D-4-1 — the sign-in moment is `GET /auth/me`.** The BFF calls it with the fresh token on password and SSO login, and the Portal calls it on every app load. So "Đăng nhập lại Portal/Cowork" resumes, and so does F5 with a live BFF session. It costs one indexed `human_tasks` SELECT per `/auth/me` and is never fatal to `/me`. Cowork is assumed to fetch `/auth/me` on sign-in like the Portal (**unverified**: no Cowork code in this repo).
- **D-4-2 — upstream 401 ⇒ PAT wait, gateway 401 ⇒ session wait.** The coordinator wrote "401 ⇒ the session wait". On aegis the GATEWAY authenticates the bearer (gateway 401 = session). An upstream 401 is Jira/Confluence refusing the PAT itself, and signing in again cannot fix that, so it re-uses the PAT wait (copy "…chưa đăng ký PAT … (hoặc PAT đã hết hạn/bị thu hồi)…", fixed by Thay mã/registering). Both are resolvable waits assigned to that person. Only 403 is final. **Unverified on real aegis** (only the 404 shape was probed).
- **D-4-3 — the session wait also covers "no approver bearer at all"** (e.g. a vault fault at decide). That fixes review P3 "vault fault shows the wrong message": the approver signs in, gets refilled, and the run resumes.
- **D-4-4 — clock skew 30 s** (`mcp_person_session.CLOCK_SKEW_S`).
- **D-4-5 — `x-agentos-presence` is declared on both user lookups**. SR-10.1 reads it only for Confluence.

## Open items / proposed ledger rows

- **FE (owner of `services/ui-v2/src`)**: (1) the run log lines show raw ids (`step_id=s03_approval`, `amount=null`, `source_system=…`, screenshots 05/08). (2) The session-wait card label is the generic "Mở trang để làm tiếp", because `/login` is not a nav item (`TaskActionCard.taskActionLabel`). Suggest "Đăng nhập lại" for a target under `/login`. The lane matches the current label.
- **P2 (existing, now visible)**: the runner's bearer kept at run start can have only ~60 s of life left (BFF refresh skew). Any run whose post-approval `runner_pat` step runs later than that parks on the session wait, by design. With real Keycloak lifespans this will be common for slow approvals. B: accept, or make the BFF hand core a freshly refreshed token on `POST /runs`.
- **P2**: SR-10.1 consent text (review P1-3) is still B's open decision. It was not touched.
- **P3 (pre-existing, not this branch's change)**: in the related batch, `test_mcp_external_chart.py` (24) + `test_ext_t10_infra_wiring.py` (2) fail because `helm template` needs the untracked symlink `…/agentos-mcp-external-gateway/data/fake_vendor.py`; `test_routes_mcp_credentials_triggers.py` (4 errors) fails because pack `dwf-wire-demo` has an aegis server with no `base_url` and the test env has no `AGENTOS_MCP_AEGIS_BASE_URL` (writers R-14 rule from stage 3b). Not touched; both are outside the files changed here.
- Review P3 items not addressed (out of scope): system branch of `_PAT_SQL`, second active PAT per system, re-delivery re-store (now resolvable through the session wait), `operation_errors` prefixes, DDL lock per boot, `entry_link_id` regex, multi-pack server overwrite, retry noise of `AwaitingLoginError`.
