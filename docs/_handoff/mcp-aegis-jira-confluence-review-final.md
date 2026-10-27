# mcp-aegis-jira-confluence — final senior review (Pass 2, whole branch)

> 2026-10-28 · branch `docs/mcp-aegis-jira-confluence` (uncommitted vs `ci`, 107 tracked files + 35 new).
> Spec `docs/specs/mcp-aegis-jira-confluence.html` (Reviewer Log Pass 2 appended). Reads: rules.md, spec,
> every handoff (1a, 1b, 2, 3, 3b, 3b-fe, 4-fix, 4-fe, review-early, team-guide-sample-rca).
> The reviewer patched 3 findings itself (below). Nothing committed, pushed or branch-switched.

## Verdict

**CHƯA SẴN SÀNG (NOT READY) for commit — the one blocker is P1-3 / OQ-10 (consent text), which waits for B.**
Everything else is at 0 open P0–P1. Count after this pass: **P0 0 · P1 1 open (OQ-10, B) + 2 found and patched · P2 6 open · P3 10 open.**
Once B signs the consent wording (and the commit syncs tracker / TECHDEBT / spec §Tasks, P2-1), the branch is ready.

## Findings

| Sev | file:line | finding | action |
|---|---|---|---|
| **P1** (patched) | `services/runtime/specs/guard_algebra.py:31-62` | **The gate's guard algebra rewrote text inside string literals.** `guard_conjuncts` replaced `a \|\| b` runs and index paths everywhere, including inside quotes, and the placeholder strips whitespace. So `kind == 'a \|\| b'` (approval) and `kind == 'a\|\|b'` (write) became ONE conjunct, while the evaluator (`guard._TOKEN_RE`, string first) reads two different values. Probe: with `kind='a\|\|b'` the approval guard is False (skipped, no human), the write guard True, and `assert_mcp_gate` ACCEPTED it. An author (PUT /workflows, pack data) could ship an L3 write that runs without a human. | Fixed: ONE left-to-right pass `_CANON_RE` = string literal first (kept verbatim), then fallback / index path, same order as the evaluator. Test `test_mcp_gate.py::test_a_string_literal_is_never_rewritten_into_another` (2 cases) — RED with the old rewrite (2 failed), GREEN with the fix. |
| **P1** (patched; pre-existing on `ci`, in the function this branch rewrote) | `services/runtime/tools/mcp_gate.py:210-238` (`_enforces`) | **The "same guard" rule ignored WHEN the guard is read.** Approval and write sharing `later.ok`, where `later` runs AFTER the approval: at the barrier `later` is unset ⇒ `eval_guard_tristate` = cleanly False ⇒ approval skipped; `later` then sets `ok`, the write's guard is True ⇒ the write runs with no human. `assert_mcp_gate` ACCEPTED it (probe). Stage 3b added the right check (`_decided_before`) only to the new implied-guard rule. | Fixed: both guard rules (same text, implied) now require `_decided_before`; without a definition (`steps is None`) only the identical guard counts, as before. Impact check: 25 same-guard approval/write pairs in every pack + template, **0** affected; `pack_lint.py` clean on every pack; 171 gate/pack + 74 pack/notice tests green. Test `test_the_same_guard_reading_a_step_after_the_approval_never_gates` — RED without the fix, GREEN with it. |
| **P1** (open — B) | `services/api/_mcp_credentials_view.py:21-23` | Consent text `mcp-owner-consent-v1` ("chỉ trong các bước tôi gắn kết nối") does not describe `runner_pat` / `approver_pat` use (no binding; used as approver in other people's runs). OQ-10. **Wording not changed by the reviewer (owner decision).** This is the only open P1. | B approves a second consent version for personal-PAT systems; then wire the version per server system. |
| P2 (patched) | `services/tests/test_mcp_catalog_aegis.py:314-318` | Branch test red: AD-3 made `_server_base_url` look up the tenant's registered row, the test still passed `store=None` ⇒ `AttributeError`, not the asserted `PackValidationError`. Missed by stage exit gates (file not in their batches). | Test now uses a stub store and pins both AD-3 arms: no row ⇒ "no base_url" fail loud; registered row ⇒ kept (`None`). 25 passed. |
| P2 | spec §Tasks, `docs/project/tracker.md`, `docs/techdebt/TECHDEBT.md` | §1.10 sync still missing: T-4/T-5/T-7/T-9 read ⬜ although done/doing; R-5/R-6 not marked; no tracker line; none of the ledger rows below exist yet. | Orchestrator: sync in the SAME commit (rule [H]: tracker + regenerated tracker.html). |
| P2 | `services/runtime/tools/mcp_run_readiness.py:111-131` | R-6 is fail-OPEN when `AGENTOS_PLATFORM_ENVIRONMENT` is unset (logged, rule skipped) or when `mcp_endpoints` has no `doc-library` row for the environment (D-3b-4). On CI, Tailieu would then run its mock/agentgateway write next to a real Jira comment — the exact R-6 risk. Documented in the guide + DevOps note, not enforced. | DevOps: add `AGENTOS_PLATFORM_ENVIRONMENT=ci` to env.ci (api + worker) and set `doc-library`/`ci` = `planned` before the first CI run of SR-10.1 (R-8b precondition). Ledger. |
| P2 | `services/runtime/approval_skip.py` + engines (D-3b-1) | Platform-wide: a guard-false approval is no longer an "approved by system" row. Consumers checked: `workers/pre_action.py:115`, `workers/runtime.py:521` (risky precondition), `tools/mcp_egress_guard.py:235` (evidence), `mcp_person_pat.approver_of` (already excluded system deciders), reconciler `store.py:661` (terminal rows only), dev executor parity, golden engine, FE AuditTimeline label. **Nothing silently weakened** — all stricter, matching their "a human approved" contract. One real behaviour change: a `risky_action` registry worker behind a guard-skipped approval now blocks (`pre_action_block`) instead of running. No current pack/template has that shape (14 conditional approvals, all MCP/notice gates). | B signs D-3b-1 (spec Changelog already says "đưa ra senior review + B"). Ledger. |
| P2 | `services/runtime/tools/mcp_person_session.py` / BFF (stage-4 open item) | The runner's bearer vaulted at run start may have ~60 s left (BFF refresh skew); with Keycloak lifespans on ain-dev (unverified) almost every SR-10.1 whose approval is slower than the token parks the comment step on "Cần đăng nhập lại". Resolvable and honest, but frequent. | B: accept, or have the BFF hand core a freshly refreshed token on `POST /runs`. Ledger. |
| P2 | `services/runtime/workflow.py:1290` (stage-3b open item) | A skipped approval still leaves `{"status":"auto_approved"}` on the blackboard, so a `degrade_when_skipped` declared ON an approval never fires. Changing it changes downstream guard inputs ⇒ needs a `workflow.patched` id. | Ledger. |
| P2 | `docs/guide/agentops-user-guide.html` | R-13 (c) partial: the 3-role SR-10.1 walkthrough exists only in the VN team-test guide; EN has the PAT section only. | Ledger (EN SR-10.1 section). |
| P3 | `services/runtime/tools/mcp_run_readiness.py:67-87` | `_input_conjuncts` uses `guard.neutralize_fallbacks`, which also rewrites `\|\|` inside string literals ⇒ a conjunct like `x != 'a \|\| b'` is evaluated on altered text. Readiness only (over-refuse or skip the R-6 check), never the HITL gate. | Ledger: reuse a string-safe neutraliser. |
| P3 | `services/tests/test_approval_no_guard_failclosed.py::test_guardless_approval_proceeds_after_human_approves` | Failed once in the 41-file batch (Temporal time-skipping run), passed 3× alone and in the 7-file sequence. File's only branch change is another test. Not proven pre-existing on `ci`. | Ledger as flaky. |
| P3 | `services/runtime/tools/mcp_credentials.py:183-199` | Owner-only rotation now applies to EVERY PAT row, incl. `skill_owner_secret` (an admin used to be able to rotate an owner's PAT, e.g. after the owner left). Tighter, intended for R-11 c; B should know. | Note for B; ledger. |
| P3 | `services/runtime/tools/mcp_person_pat.py:218-219` | The person-PAT worker binding is written once and never removed (outlives run and rotation). Legacy newest-binding picks now skip machine keys (`PERSONAL_SESSION_KEY_SQL`), so no leak today; the vault's worker check is still self-granted for person PATs. | Ledger (run-scoped grant or person-aware vault read later). |
| P3 | `services/ui-v2/src/components/approvals/TaskActionCard.tsx:41-49` · `docs/guide/user-guide.html`, `agentops-user-guide.html` | Session-wait card label is the generic "Mở trang để làm tiếp" (target `/login` is no nav item); the two user guides do not describe this task (team-test guide does). Run log lines show raw ids (`step_id=…`, screenshots 05/08). | FE owner; ledger. |
| P3 | carried from Pass 1, unaddressed | `_PAT_SQL` system branch matches a NULL-system server's key; second active PAT per system; strategy CHECK re-added every boot (ACCESS EXCLUSIVE); `entry_link_id` regex `[0-9]+$` / case-sensitive role match; one pack overwrites another's `mcp_servers` row (OQ-6); `AwaitingLoginError` retried ×3 (log noise); `operation_errors` prefixes. | Ledger (one row each). |

## Early-review fixes — verified on code (Pass 1 → Stage 4)

| Item | Verified | Evidence |
|---|---|---|
| P1-1 bearer exp + 401 vs 403 + resume | ✅ | `mcp_person_session.bearer_expired` (unverified `exp`, 30 s skew; opaque/absent handled) called before the dial in `person_identity:236`; `mcp_wire.rpc` codes gateway 401 `unauthenticated` / 403 `forbidden`; `mcp_aegis_result.STATUS_REASONS` upstream 401/403; `refused_by_system`: gateway 401 ⇒ session wait, upstream 401 ⇒ PAT wait, else final. Resume: `/auth/me` → `resume_session_waits` → `refill_waits` only for waits assigned to the authenticated caller, approver slot only while that person is still `approver_of` the gating approval; token must be live. Mock refuses expired `exp`. Tests `test_mcp_person_session.py` (15) green; E2E case on kind (stage 4). |
| P1-2 usage_id | ✅ | `usage_id` in `RESERVED_CALL_INPUTS`; authored `inputs.step_id` must equal the step id; activity derives `usage_id` from its own `step_id` (`[i]` stripped) and never reads an input `usage_id` (grep: only `step_for_each` stamps it). |
| P2 bearer stored only for approver_pat gating | ✅ | `gates_approver_step`: decided approval must be an ancestor of a usage of THIS run's definition whose effective strategy is `approver_pat`. |
| P2 self-granted binding | ✅ (residual P3) | bind once (`bound_workers` check); Priority-3 + activation snapshot SQL exclude `api_cred:` / `social_token:`. |
| P2 owner-only rotation | ✅ | `rotate_credential` refuses any actor ≠ owner; `registered(row)` resumes keyed on `owner_sub` = authenticated caller (route stamps it; rotation now owner-only). |
| P2 runs.worker_id | ✅ | `Store.create_run` stamps `(SELECT worker_id FROM workflows WHERE id=…)`; decide reads `runs.worker_id`; F2 COALESCE removed. |
| P2 acting_as | ✅ | `acting_identity(..., step_id)`: `approver_pat` ⇒ `approver_of(...).decided_by`. |

## New since early review — soundness / correctness

- **`guard_algebra` + `_enforces`**: sound after the 2 patches. Write `X and G` behind approval `G`: G false ⇒ approval skipped AND write guard false; G true ⇒ human decides. Values G reads must come from run inputs (immutable `vars_ = dict(inputs)`) or approval ancestors (`vars_[step_id]` written once per step). Unevaluable G ⇒ barrier enforces (tristate `None`), write's strict guard raises. Reject ⇒ `break` (no writes).
- **`approval_skip`**: see P2 row; replay-safe (activity results recorded; workflow body unchanged on the skip path).
- **`mcp_aegis_result`**: one anchored parser of `call failed, status: <n>`; absent answer only for READS whose stored schema lists the status in `x-agentos-absent-on`, only when every required field is an array; presence field `false` only on the absent answer, `true` otherwise (`contract_view`, shared by hub, contract trial and golden engine). Writes never get it.
- **`mcp_run_readiness`**: env from `AGENTOS_PLATFORM_ENVIRONMENT` (unset ⇒ registry rule skipped + logged; P2). Server rows read per tenant; `mcp_endpoints` is a platform registry (no tenant column by design, ADR-0095). Inputs-only conjunct test is sound (a cleanly false conjunct makes the `and` false).
- **`mcp_person_session` + `/auth/me`**: no cross-person resume (assignee = authenticated caller; approver entitlement re-checked); no replay of a dead token (`bearer_expired` on refill); slot = run-scoped vault key + worker id recorded on the wait; never fatal to `/me`.
- **R-14**: `aegis_endpoint` is the one formula for hub (call time) and writer (seed); no branch on mock/server names in production code (grep: pack data + comments only).
- **`required_with` + generator union**: `_required` widens the hand-off union with `required_with` inputs; cross-pack finish changes only W6 (stage 3b evidence; pack/notice tests green after this pass).
- **writers.py aegis branch (AD-3)**: v2 aegis server ⇒ aegis base or pack URL, else keep a registered row, else fail loud; every written URL passes `assert_safe_mcp_base_url`.

## Boundary table (§8.5)

| Contract | Side A | Side B | Match |
|---|---|---|---|
| Pack `mcp_servers[]` → schema → writer | `token_strategy ∈ {runner_pat, approver_pat}`, `credential_system`, `credential_headers`, `transport: aegis`, `base_url` | `worker-pack.schema.json` + generated ts/py/rs; `writers._seed_servers` (`_credential_system` slug check, aegis URL branch); DDL CHECKs (both widened idempotently) | ✅ |
| Seed row → hub | `mcp_servers` + `mcp_usage_strategies` | `_resolve_token` → `person_identity`; `aegis_endpoint(server_key, row.base_url)` at call time | ✅ |
| Hub output → pack guards/templates | `{name,display_name,active,groups,found}`; `{items,found}`; entries `items[{key,value}]`; absent `{}`/`{items:[]}` + `found:false` | SR-10.1 1.3.2 guards `s02a.name`, `s02d.found`, `s02c_role_id.matched.0.id`; degrade cases `${s02b….items.*.key}` | ✅ (golden 7 cases, both tenants) |
| Fixture ↔ mock ↔ real aegis (Changelog 2026-10-27) | fixtures 90001/90002 exist, 90099 → real 404 text; Confluence array; PAT headers `X-Jira-Token` / `X-Confluence-Token` | Higress 404 text probed; 401/403 tool-error mapping and 204-write bodies **unverified** on real aegis | ✅ / ⚠ unverified parts named |
| `GET /tasks` → ui-v2 | `source_system`, `input_fields[].type='session_login'` + `target_url` | `HumanTask.source_system`, `HumanTaskField.target_url`, `taskAction` (`mcp-pat:` prefix) | ✅ |
| Approvals → ui-v2 | `payload.title` / `summary`; `GET /v2/runs/{id}.workflow_name` | `approvalTitle` / `useApprovalTitle` | ✅ |
| `GET /mcp/credentials` → ui-v2 | `servers[].credential_system` (one per system) | `OwnerSecretServer.credential_system`, `taskActionLabel` | ✅ |
| Run message | `runs.error` (park / degrade sentence) | `RunResult.tsx` + `readableRunMessage` | ✅ |
| Decide → grant step | `store_approver_token(run, approval, runs.worker_id)` | `load_approver_token(run, approver_of(own step).approval_id, inputs.worker_id)` — one worker derivation | ✅ |

## Scope (R-1…R-16)

R-1 ✅ · R-2 ✅ (two write bodies + `jira_list_project_roles` shape still "TODO T-0") · R-3 ✅ · R-4 ✅ · R-5 ✅ · R-6 ✅ with P2 precondition (env + registry row) · R-7 ✅ · R-8 a ✅ / b ❌ blocked (OQ-1, T-8) · R-9 Hoãn (OQ-7, needs ledger row) · R-10 ❌ partial (tracker + TECHDEBT missing) · R-11 ✅ (b unverified on real aegis) · R-12 ✅ · R-13 ✅ a/b/d, c partial (EN) · R-14 ✅ · R-15 ✅ · R-16 ✅.

## Security (§8.6 step 5, §9)

PAT only in `CallIdentity.headers` (`repr=False`), hub scrubs identity values from errors, activity redacts step errors, ledger stores `identity_sub` + `credential_id`; bearer only in vault slots (run-scoped, TTL, worker-bound), logs print `type(exc).__name__`. No cross-person PAT (`owner_sub = acting person`, approver from the run's own definition, no fallback). Tenant-filtered SQL, parameterised (f-strings only table constants). DDL idempotent (`IF NOT EXISTS`, `DROP … IF EXISTS` + `ADD`; tested twice). `secret-scan.sh` on every changed + new file: BLOCK 0 / WARN 0 (INFO 7 test fixtures). No new dependency (`git diff ci` of requirements / package.json / pyproject: empty). `lint-guardrails.sh`: PASSED WITH WARNINGS (0 BLOCK). Sizes within budget (gate 409, guard_algebra 93, hub 484, wire 482, store 956 = ceiling, workflow 2079 ≤ 2218).

## §8.2 step 5

- (a) symptom vs cause: two gate holes were patched at the generic tier (one rule for both guard kinds; one canonicaliser). No per-case code found.
- (b) untraceable files: none; every file maps to R-1…R-16 / AD-1…AD-3 / review items.
- (c) unverified symbols: none in code (tests import them); unverified FACTS: real-aegis 401/403 tool-error text, 204 write bodies, ain-dev token lifespan, Cowork calling `/auth/me`.
- (d) mould / canonical path: hub `_resolve_token` / `_dial`, `assert_run_ready`, `park_and_raise_awaiting_login`, `resume_shifts_awaiting_login`, generator `--finish` — reused; no second path.

## Tests run (this pass)

```
pytest -n 0 (41 files: gate, aegis transport, person PAT/session, readiness, HITL idempotency, approval
  fail-closed, executor, ma3b, degrade, tasks, W6 golden/pack, finish, mock contract, credentials store,
  pre_action, temporal governance, intent chat, catalog aegis, library defs, pack lint, er2, W6 s1,
  user token, wire, hub, credentials call, routes credentials, tb_byot ×3, d4, gate runs/doors, handoff,
  egress guard, guard parity, contracts doc)            → 908 passed, 3 skipped, 2 failed
    · test_mcp_catalog_aegis[None]  → branch regression, PATCHED (25 passed)
    · test_guardless_approval_proceeds_after_human_approves → flake (3/3 green alone; P3)
after patches: test_mcp_gate + W6 pack + pack lint + finish + dwf_gate ×5 → 171 passed, 2 skipped
  pack/notice tests (W2–W5, W3, H1/H2/H5/H7, notice approval) → 74 passed, 7 skipped
  routes_mcp_credentials_triggers/headers, tb_byot grants/audit, start_run session, mock catalog,
  requirements doc, s1c/s1d handoff, egress golden → 325 passed
mutations: string-literal fix off → 2 failed; same-guard ancestor check off → 1 failed (both restored)
pack_lint.py on every packs/*.json → 0 failing
ui-v2: vitest (8 changed test files) 93 passed · check:ts ok · eslint --quiet (changed src + e2e) ok
ruff (patched files) ok · secret-scan CLEAN
```

E2E: see "Kind" below.

## Proposed ledger rows (TECHDEBT.md)

| Sev | Area | Description | Fix |
|---|---|---|---|
| P2 | infra | R-6 fail-open without `AGENTOS_PLATFORM_ENVIRONMENT` / `mcp_endpoints` row | env.ci api+worker + `doc-library`/`ci`=`planned` before R-8b |
| P2 | worker | runner bearer ~60 s left at run start ⇒ frequent session waits | BFF hands a fresh token on `POST /runs` (B) |
| P2 | worker | skipped approval keeps `auto_approved` on the blackboard; `degrade_when_skipped` on an approval never fires | `workflow.patched` change |
| P2 | api | D-3b-1 skip record platform-wide (pre_action/risky precondition stricter) | B sign-off |
| P2 | docs | EN guide has no SR-10.1 3-role walkthrough (R-13 c) | add EN section |
| P2 | api | R-9 username ↔ ticket check deferred (OQ-7) | spec follow-up |
| P2 | api | W1 hand-off does not forward optional target inputs (space_key, jira_project, jira_role, doc_group) | B decision |
| P3 | worker | `_input_conjuncts` neutraliser not string-safe | reuse string-safe canonicaliser |
| P3 | test | `test_guardless_approval_proceeds_after_human_approves` flaky in long batches | stabilise time-skipping wait |
| P3 | api | owner-only rotation also for `skill_owner_secret` rows | B confirm |
| P3 | worker | person-PAT worker binding permanent | run-scoped grant / person-aware vault read |
| P3 | ui | session-wait card label + run-log raw ids; user guides silent on "Cần đăng nhập lại" | FE owner |
| P3 | worker | `_PAT_SQL` system branch; 2nd active PAT per system; CHECK re-add per boot; `entry_link_id` regex; multi-pack server overwrite (OQ-6); AwaitingLoginError retries; `operation_errors` prefixes | one row each |

## Kind

- `./scripts/deploy-fast.sh api worker` (build + rollout). The new pods run the patched `mcp_gate.py` / `guard_algebra.py` (checked in the pods). `/api/healthz` returns 200, the api log has no errors, and `AGENTOS_PLATFORM_ENVIRONMENT=ci` is still set on api + worker.
- `PLAYWRIGHT_BASE_URL=https://agentos.test:8443 npx playwright test --project=aegis-access-grant` → **11 passed (7.4 m)**. This includes the case where the runner's session expires before the AMS approves.
- No catalog, seed or registry rows were changed by this pass.
