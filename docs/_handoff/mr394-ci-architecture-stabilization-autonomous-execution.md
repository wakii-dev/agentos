# MR !394 + MR !396 + CI Architecture Stabilization — Autonomous Execution Prompt

> Generated from Pass 35 of `docs/specs/mr394-ci-architecture-stabilization.html`.
> Platform: Kiro CLI (Variant A — `subagent` available)
> Stages: 39 | exact owner set: 18
> Mode: AUTHORIZED UNINTERRUPTED RUN under user directive `2026-07-25T10:29:36.714+07:00`; Stage 39 performs bounded unmerged packaging then emits the final evidence report

## TASK
Continue the preserved MR !394/MR !396 stabilization run through all 39 stages without human execution pauses or remote governance dependencies. Re-freeze Stages 1–2 under the new document hashes, implement and verify the exact amended scope, keep MR !396 at `reject_and_replace`, run senior reviews to zero P0–P3 and authenticated local-kind E2E, then perform bounded security-scanned unmerged packaging and emit the Stage 39 final evidence report. Do not merge or deploy to any non-local environment.

## WORKING DIR
- **Control checkout (only these two Pass-35 documents may change here):** `/Users/koi/Documents/workspaces/frt-aix-bo`.
- **Preserved run ID:** `20260725T024621Z-d73a8f4d-5937-4cd5-adae-9dbd85311df1`.
- **Preserved app branch:** `autonomous/mr394-20260725T024621Z-d73a8f4d-5937-4cd5-adae-9dbd85311df1`.
- **Preserved app worktree:** `/Users/koi/Documents/workspaces/frt-aix-bo-mr394-autonomous-20260725T024621Z-d73a8f4d-5937-4cd5-adae-9dbd85311df1`.
- **Preserved evidence root:** `/Users/koi/Documents/workspaces/mr394-stabilization-evidence/20260725T024621Z-d73a8f4d-5937-4cd5-adae-9dbd85311df1` (mode `0700`).
- **External GitOps state:** preserve the four frozen Stage-1/2 base SHAs; Stage 3 creates detached worktrees if absent. Never mutate CI/UAT/production.
- After re-freeze, every code/test/SDD command runs in the preserved app worktree unless a stage explicitly names a GitOps worktree. Never modify, clean, reset or stash the dirty control checkout.

## CONTEXT
- The user directive `dẹp mấy trò approve đi, đây là repo tôi xử lý, đã approve plan và design rồi thì cứ làm tiếp đi` at `2026-07-25T10:29:36.714+07:00` is the execution authority for this amendment and uninterrupted continuation. New spec/prompt hashes supersede `b93e...`/`2784...`; Stages 1–2 re-freeze against the full new hashes.
- Target remains frozen `origin/ci=d6840baeaf44fa7a8e867a918175621fb3e4bd99`; exact MR !394 and !396 references from the existing evidence remain inputs and are revalidated, not replaced.
- Exact 18-owner set: `routes_sessions.py`, `session_vault.py`, `Sessions.tsx`, `TeamCreation.tsx`, `draftReducer.ts`, `config_infra.py`, `routes_runs.py`, `session_preflight.py`, `RunNew.tsx`, `services/runtime/migrations/__init__.py`, `NeonOrchestrationDiagram.tsx`, `RecordingStudio.tsx`, `OpRowParts.tsx`, `IntakeOpChainContainer.tsx`, `IntakePanel.tsx`, `OpChainEditorCore.tsx`, `OpChainPickers3.tsx`, `UnresolvedPanel.tsx`.
- MR !396 leaf remains exact `reject_and_replace`; its `*.frt.vn` Sectigo leaf (`CA:FALSE`, no `keyCertSign`, 54 days remaining) is never imported. This run selects zero custom CA from exact A0 stock-WebPKI proof. All four GitOps repositories are `env.ci`-only with Auto DevOps OFF, no CI definition and zero pipeline history; freeze CA-slot `not_applicable` plus repository `pipeline_not_configured` evidence and never fake pipelines.
- Order remains implementation → cumulative tests → global review loop → local-kind E2E → final equivalence/security/release-evidence review → final evidence report.

## AUTHORITY AND STOP CONDITIONS
The current user directive authorizes the amended run; do not ask for any section confirmation or final confirmation. Preserve the run ID/worktree/evidence root and re-freeze Stage 1 and Stage 2 with the new complete document hashes before Stage 3. Reviewer Log history is not execution authority, but senior review verdicts and security scans remain technical gates.

Only these conditions may interrupt:
1. A confirmed security `[BLOCK]` requiring credential/PII rotation or human remediation.
2. Another mandatory technical dependency is proven impossible after bounded alternatives. Absence of a private CA is not a blocker while zero-custom-CA stock WebPKI passes every required runtime; a private CA is required only after an exact managed environment proves interception or stock-trust failure.
3. A critical out-of-plan expansion beyond the exact 18-owner contract (a nineteenth owner).

Treat security `[WARN]` fail-closed: remediate and re-scan. Test failures, routed baseline source failures, local Helm ownership repair, review findings, E2E defects and bounded scope gaps are fixed autonomously. Stage 39 writes the final evidence report and stops; no merge or CI/UAT/production deployment.

## HARD CONSTRAINTS
- Re-read the Pass-35 plan before every stage and map every file change to an explicit package/requirement (W6).
- Harness-first: changes belong to Context/Validation/Security/Governance/AgentOps/Orchestration at the generic tier; no per-portal/use-case production branches or hardcoded cases.
- PostgreSQL only; no SQLite, runtime in-memory persistence, file-state runtime or mocked infrastructure for integration proof.
- `DraftState` is the only durable FE workflow writer. Preserve shared wizard edit surfaces and typed API boundaries.
- Decompose an oversized owner before its semantic change. Source >500 LOC, route/controller >400 LOC, React component >300 LOC must be split per steering before commit.
- No scattered `os.environ.get`/`os.getenv`; parameterized SQL only; fail-safe auth/config; no broad CORS; no silent `except Exception`; external calls need latency/error metrics.
- FE: semantic tokens, router navigation, typed API/TanStack Query, a11y labels/focus; no raw palette, raw fetch or `(api as any)`.
- Security scan before **every** local commit and **every** push. Stage explicit files only; never `git add .`; never `--no-verify`.
- Use commit author `KhoiPD <KhoiPD@fpt.com>` and conventional messages. Keep package commits local through Stage 38; every Stage-39 push requires its own security scan.
- No dependency upgrades unless required by the plan and verified through Context7. Pin any unavoidable new dependency exactly. Never trust/import a certificate by filename or MR description; exact !396 head, CA semantics, provenance, chain and no-private-key proof are mandatory.
- Stages 1–39 never mutate CI/UAT/production, remote governance settings or audit configuration. A0 may reversibly repair only local-kind PostgreSQL Helm field ownership; Stage 4 mirrors any required chart/value correction in source. Stage 39 may push generated branches and create unmerged MRs after security scans, but performs no merge or non-local deploy.
- Never use standalone `uvicorn`, localhost API, or port-forward as full E2E. E2E is through `https://agentops.test` on local kind with real services.
- Never leave `AGENTOPS_DEV_AUTH=1`; authenticated E2E uses real Keycloak. If temporarily enabled for diagnosis, revert and prove absence before continuing.
- Populated runtime results, MR/available-CI IDs and final report metadata stay out-of-band and keyed to exact heads; never commit self-referential evidence.

## COMMON STAGE CONTRACT (W1–W6)
Apply this contract in every stage in addition to the stage-specific gate.

1. **Stay on track + amended hashes:** read the prior handoff, recompute both Pass-35 document SHA-256 values in the control checkout, and require the Stage-1/2 re-freeze record to bind the preserved run to them. New hashes supersede old hashes. Then read the spec and previous handoff; do not re-implement completed work. Later hash drift is a technical integrity failure, never a prompt for human confirmation.
2. **Context7 before code:** use `resolve-library-id` then `query-docs` for every external library/API touched. Verify repo version, latest stable, deprecations and current pattern. For an internal-only/no-API stage, explicitly record `N/A — no external API changed`; do not invent a dependency. Reuse the plan's verified React/Playwright evidence only after confirming no version drift.
3. **SDD alongside code:** Stages 1–3 are no-code/source-freeze gates: record design notes out-of-band and do not create/update any tracked SDD before Stage 3 captures exact !394 import equality. Stage 4 creates `docs/design/mr394-ci-architecture-stabilization-execution.html` alongside the first Package 0 code/docs correction; Stages 4–36 update it as applicable. Stage 36 freezes the complete tracked SDD inside the A2-reviewed source hash. Stages 37–39 write operational notes/results out-of-band only; any later tracked SDD edit is a source change and must re-enter Stage 35→36→37→38. The SDD is self-contained Apple-style HTML with inline CSS, light/dark support and sections `Context`, `Requirements`, `Design Decisions`, `Autonomous Decisions`, `File Changes`, `Verification`. The orchestrator is the sole SDD writer; parallel agents return notes instead of editing it concurrently.
4. **Focused verification:** run package-specific unit/type/lint/contract tests. Fix failures before proceeding. Do not run local-kind E2E before Stage 37.
5. **Scope completeness:** enumerate each stage deliverable as ✅ code/config exists, ✅ wired, ✅ focused test, ✅ user/runtime behavior. Implement missing in-scope items immediately.
6. **Code-health check:** run line counts on changed sources, grep changed files for scattered env access and unjustified broad exceptions, inspect SQL/auth/path/CORS/external-call metrics, and verify no duplicate helper/client path was introduced.
7. **Security + local commit:** before each package commit, spawn a read-only security reviewer over staged diff, all untracked-to-add files and full content of new files. Use pattern and semantic checks from `security-precommit.md`. `[BLOCK]` stops; ambiguous findings are remediated. Stage explicit paths and make exactly traceable local commits.
8. **Handoff:** write the named dynamic handoff only beneath `$EVIDENCE_ROOT/handoffs/` and always include the current Pass-35 `SPEC_SHA` and `PROMPT_SHA`, deliverable checklist, files, local commit SHAs, tests/counts, contracts/boundaries, Context7 versions, security verdict, autonomous decisions and next-stage assumptions. These files are mode `0700`, out-of-band and never staged. The static orchestrator prompt is the only repository-local `docs/_handoff/` artifact; do not create populated stage-done files there or include SHAs/counts/IDs/results/identities/logs in a tracked handoff.

## A0 SOURCE-DEFECT ROUTING (TOTAL, BEFORE A1)
A0 may pass while source tests fail only when every failure is enumerated and routed exactly once; A0 itself makes no source edit.
- **Stage 4 / Package 0:** every non-oversized FE baseline failure; `test_mrm_cache_fidelity_singleflight` missing workflow parent; `test_phase4b_tasks` stale dropped-DB app singleton; and any chart/value correction proven necessary by the reversible local-only PostgreSQL Helm repair. Both harness defects require real-PG regressions.
- **Stage 7→8:** baseline failures in exactly `NeonOrchestrationDiagram.tsx(675)`, `RecordingStudio.tsx(562)`, `OpRowParts.tsx(350)`, `IntakeOpChainContainer.tsx(455)`, `IntakePanel.tsx(765)`, `OpChainEditorCore.tsx(374)`, `OpChainPickers3.tsx(395)`, `UnresolvedPanel.tsx(331)`. Stage 7 is behavior-preserving prep; Stage 8 fixes routed baseline semantics. RecordingStudio session/remediation semantics remain Stage 13.
- **Existing semantic routes:** `Sessions.tsx` !394 assurance → Stage 7 prep then Stage 8; `TeamCreation.tsx`/`draftReducer.ts` trial → Stages 15–18; `routes_sessions.py`, `session_vault.py`, `routes_runs.py`, `session_preflight.py`, `RunNew.tsx`, migration registry and session UI → Stages 10–13; `config_infra.py` → Stages 19–20; exact MR !396 → Stage 22.
- A nineteenth owner or truly new architecture package is a critical out-of-plan technical blocker. Do not assign it opportunistically and do not ask for a routine human pause.

## EXECUTION — 39-STAGE DEPENDENCY CHAIN

> This is the orchestrator prompt. Every dependency boundary has its own sequential stage and out-of-band handoff. Run each stage as a blocking `subagent` DAG, verify commands directly, and never skip ahead. Parallel agents appear only where their work is independent.

---
### Stage 1 — A0a — preserve run and re-freeze authority/source
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-01-done.md`, current Pass-35 spec/prompt and user directive. **Sub-agents:** 1 blocking agent.

**Agent deliverable (5 bounded operations):**
1. Preserve exact run ID, branch, app worktree and evidence root; do not create replacements.
2. Compute full new spec/prompt SHA-256 values, record that they supersede old values, and bind the user directive timestamp/text to this existing run.
3. Revalidate frozen control status, `origin/ci`, exact MR !394/!396 base/head/merge-base/diff/blob sets and four GitOps bases without changing source.
4. Revalidate rollback/cleanup, tool/security-hook and identity paths; preserve dirty control bytes/status.
5. Write a new Stage-1 re-freeze handoff under the same evidence root; no source edit, import, push or deployment.

**Exit gate:** preserved run/worktree/evidence identity; new complete hashes recorded; exact MR/source/GitOps evidence revalidated; control checkout unchanged except the two authorized Pass-35 documents; no source operation.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-01-pass35-refreeze.md`.

---
### Stage 2 — A0b — reclassify blockers and close technical prerequisites
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-01-pass35-refreeze.md` and `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-02-done.md`. **Sub-agents:** 2 parallel agents.

**Sub-agent 1 — baseline/routing (5 deliverables):** revalidate the existing FE/BE/PG/session/trial/TLS baseline evidence in the preserved clean app worktree; freeze the exact 18-owner inventory/LOC; route every non-oversized FE failure and both generic PG harness defects to Stage 4; route the eight added oversized files to Stage 7→8 with RecordingStudio session semantics at Stage 13; prove every remaining failure has exactly one existing semantic route. Source failures may remain red at A0 when and only when this routing is total.

**Sub-agent 2 — infra/trust/GitOps (5 deliverables):** retain MR !396 disposition `reject_and_replace` and freeze its exact `*.frt.vn` Sectigo leaf evidence (`CA:FALSE`, no `keyCertSign`, 54 days remaining, never imported); freeze the 2026-07-25 zero-custom-CA A0 proof—host OpenSSL/curl chain `CN=report.frt.vn -> Google Trust Services WE1 -> GTS Root R4`, `ssl_verify_result=0`, HTTP 200; local-kind `agentops-api`, `agentops-worker`, `agentops-worker-browser` Python default contexts issuer WE1 and Playwright HTTP 200 with `ignore_https_errors=false`; no AGENTOPS TLS/HTTPS bypass, `NODE_EXTRA_CA_CERTS`, `SSL_CERT_FILE` or `REQUESTS_CA_BUNDLE`; browser-worker separately tested through its deployment despite using the worker image. Reversibly repair the local-kind PostgreSQL Helm field-manager conflict if required and capture any chart/value source correction for Stage 4; verify Docker/kind/real services; freeze each GitOps repository as `pipeline_not_configured` with the CA slot `not_applicable`, exact base/tree, Auto DevOps OFF, CI-definition/history absence, local `env.ci` validation plan, diff/blob-equivalence method and security method. Never mutate CI/UAT/production.

**Exit gate:**
- [ ] Exactly 18 owners and no nineteenth owner; every source failure is routed once.
- [ ] A0 is allowed to pass with routed source failures; environment/tool/runtime prerequisites are usable.
- [ ] Local PostgreSQL Helm release is healthy after reversible local-only repair, or no repair was needed; any source mirror is assigned to Stage 4.
- [ ] Exact !396 leaf is rejected and never imported; Stage 2 exits with either verified `zero_custom_ca` stock trust (the selected/current evidence) or a compliant managed private CA only when exact managed-environment interception/stock failure proves it necessary. Absence of private-CA material is not a blocker while stock trust passes.
- [ ] Four complete `pipeline_not_configured` evidence records exist; no GitOps pipeline is demanded/faked.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-02-pass35-refreeze.md`.

---
### Stage 3 — A1 — import exact !394 and create detached GitOps worktrees
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-02-pass35-refreeze.md`.  **Sub-agents:** 1 blocking agent.

**Single A1 deliverable:** after Stage 2 is fully green, fetch MR !394 frozen head to a temporary ref, import its exact reviewed commits/diff onto the clean integration branch, and prove base→head diff/blob equality before corrections. Keep MR !396 on its frozen read-only ref; its proposed leaf/content never enters as trust; Stage 22 implements/reviews the selected zero-custom-CA stock-trust design, with the compliant managed-CA branch dormant unless an exact managed environment later proves interception or stock failure. Then create API/worker/browser-worker/UI worktrees with `git worktree add --detach <path> <exact-base-sha>`. Keep each detached until its first proven non-empty CA/cleanup commit; never create a branch for aggregate N/A.

**Context7 + SDD:** Apply the Common Stage Contract. Record `N/A — no external API changed` only when true; the orchestrator is the sole SDD writer.

**Key files/resources:** MR !394 temporary ref; app integration worktree; four GitOps base SHAs

**Exit gate:**
- [ ] Imported !394 diff/blob set exactly equals A0 evidence and is distinguishable from later Package 0 corrections.
- [ ] All four GitOps worktrees are detached at frozen bases, clean and unpushed.
- [ ] App integration branch/worktree and dirty control checkout remain isolated.
- [ ] No Package 0 edit, GitOps commit, MR, pipeline or deployment occurred.
- [ ] Common W1–W6, focused verification, scope, code-health and security/commit gates pass.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-03-done.md`.

---
### Stage 4 — Package 0 — !394 manifest + routed non-owner/PG/Helm corrections
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-03-done.md`. **Sub-agents:** 1 blocking agent.

Verify exact imported !394 equality and 18-owner manifest. Apply all A0-routed non-oversized FE baseline corrections. Fix both generic PostgreSQL harness defects: seed a valid workflow parent in `test_mrm_cache_fidelity_singleflight`, and ensure `test_phase4b_tasks` cannot reuse an app singleton bound to a dropped per-test database. Add real-PG regressions proving FK-valid singleflight and fresh app/database lifecycle. If Stage 2 repaired local Helm ownership and identified source drift, mirror only that chart/value correction and prove source-render/live local equivalence. Oversized FE baseline failures wait for Stage 7→8.

**Exit gate:** exact !394 traceability; non-oversized FE gate green; both real-PG regressions and relevant canonical suites green; optional Helm source mirror reproduces a deployed local release; security-clean commit; no CI/UAT/production mutation.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-04-done.md`.

---
### Stage 5 — Package 0A — deterministic assurance manifest
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-04-done.md`.  **Sub-agents:** 1 blocking agent.

Implement the additive path-class→required-job manifest for FE, BE/runtime/store, domain, infra/browser/deploy, CI definition and docs-only fallback. Unknown paths fail closed. Run CI-lint/local selected scripts; record settings without mutating them; freeze app A4 expected jobs.

**Context7 + SDD:** Apply the Common Stage Contract. Record `N/A — no external API changed` only when true; the orchestrator is the sole SDD writer.

**Key files/resources:** .gitlab-ci.yml; `.gitlab/**`; `scripts/ci/**`; CI runbook/checklist

**Exit gate:**
- [ ] Mixed-diff unions are deduplicated/deterministic and unknown paths fail closed.
- [ ] CI-lint and selected scripts pass; expected jobs cannot false-green empty.
- [ ] Package 0A security-clean local commit exists; no remote mutation.
- [ ] Common W1–W6, focused verification, scope, code-health and security/commit gates pass.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-05-done.md`.

---
### Stage 6 — Package 0B — conditional CI bootstrap
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-05-done.md`.  **Sub-agents:** 1 blocking agent.

If 0A cannot realize its frozen job set, minimally patch CI rules/runbook/checklist and deterministic sanitized evidence schema with recomputable SHA-256/Git-blob manifest. Otherwise record a tested out-of-band N/A decision and make no fake commit.

**Context7 + SDD:** Apply the Common Stage Contract. Record `N/A — no external API changed` only when true; the orchestrator is the sole SDD writer.

**Key files/resources:** .gitlab-ci.yml; CI runbook/checklist; deterministic CI-bootstrap contract

**Exit gate:**
- [ ] Condition is proven from Stage 5 output.
- [ ] Executed bootstrap passes CI-lint/hash/blob verification, or N/A proof is complete.
- [ ] If executed, security-clean Package 0B commit exists; no push/pipeline.
- [ ] Common W1–W6, focused verification, scope, code-health and security/commit gates pass.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-06-done.md`.

---
### Stage 7 — Package 0C — assurance FE owner prep
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-06-done.md`. **Sub-agents:** 2 parallel agents, five named owners plus four named owners.

**Agent 1 (5 deliverables):** characterize and split `Sessions.tsx(1000)`, `NeonOrchestrationDiagram.tsx(675)`, `RecordingStudio.tsx(562)`, `OpRowParts.tsx(350)`, `IntakeOpChainContainer.tsx(455)` without semantic change; run focused parity/type/lint tests; return extraction notes; do not implement RecordingStudio session semantics.

**Agent 2 (4 deliverables):** characterize and split `IntakePanel.tsx(765)`, `OpChainEditorCore.tsx(374)`, `OpChainPickers3.tsx(395)`, `UnresolvedPanel.tsx(331)` without semantic change; preserve the one shared `OpChainEditorCore` + container/`agentOpAdapter` and `DraftState` invariants; run focused parity/type/lint tests; return extraction notes.

The orchestrator owns shared helper naming/SDD and resolves any overlap before commit. Agents have 5 and 4 file deliverables respectively; no file has two writers.

**Exit gate:** all nine Stage-7 owners meet React/source limits with characterization parity; full focused FE/type/lint/conformance green; security-clean prep commit; no baseline/session semantic change.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-07-done.md`.

---
### Stage 8 — Package 0D — complete !394 tranche
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-07-done.md`.  **Sub-agents:** 1 blocking agent.

Apply exact !394 semantics and every Stage-7-routed oversized baseline correction after prep. RecordingStudio changes here are limited to the routed non-session baseline behavior; its session/remediation semantics remain Stage 13. Run the full FE gate and exact !394/routed-defect tests; do not review remotely or trigger a pipeline.

**Context7 + SDD:** Apply the Common Stage Contract. Record `N/A — no external API changed` only when true; the orchestrator is the sole SDD writer.

**Key files/resources:** prepared FE owners and exact !394 paths/tests

**Exit gate:**
- [ ] Full FE check, affected Vitest, TypeScript, i18n and conformance scans pass.
- [ ] No raw palette/fetch/router/a11y violation or owner-size regression.
- [ ] Security-clean Package 0D commit exists; no remote effect.
- [ ] Common W1–W6, focused verification, scope, code-health and security/commit gates pass.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-08-done.md`.

---
### Stage 9 — Package 1 — assurance rules/runbook
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-08-done.md`.  **Sub-agents:** 1 blocking agent.

Align CI rules, !395 trigger wording, checklist and runbook. Ensure actually configured app jobs are opt-in executable and cannot false-green empty; freeze app job evidence and the four GitOps `pipeline_not_configured` records.

**Context7 + SDD:** Apply the Common Stage Contract. Record `N/A — no external API changed` only when true; the orchestrator is the sole SDD writer.

**Key files/resources:** .gitlab-ci.yml; CI runbook/checklist; !395 documentation

**Exit gate:**
- [ ] CI-lint/local selected jobs pass and docs/rules agree.
- [ ] Final assurance requirements map to 0A and A0 pipeline contracts.
- [ ] Security-clean Package 1 commit exists; no project setting/push/deploy.
- [ ] Common W1–W6, focused verification, scope, code-health and security/commit gates pass.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-09-done.md`.

---
### Stage 10 — Package 2A.1 — backend session gate owner prep
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-09-done.md`.  **Sub-agents:** 2 parallel agents.

**Sub-agent 1 (3 deliverables):** characterize and split `services/api/routes_sessions.py` and `services/api/routes_runs.py` into bounded route/service modules; preserve every path, auth dependency, current envelope and pre-dispatch ordering; run focused route characterization.

**Sub-agent 2 (3 deliverables):** characterize and extract the probe/gate slice from `services/runtime/session_preflight.py`; preserve public calls, keyed requirement resolution and dispatch behavior; run focused no-semantic-change tests. Ingress parity remains deferred to Stage 37.

**Context7 + SDD:** Apply the Common Stage Contract. Record `N/A — no external API changed` only when true; the orchestrator is the sole SDD writer.

**Key files/resources:** `services/api/routes_sessions.py`; `services/api/routes_runs.py`; `services/runtime/session_preflight.py`; route/preflight tests

**Exit gate:**
- [ ] Route/preflight characterization and focused auth/envelope/no-dispatch-order tests pass.
- [ ] All three backend owners meet mandatory size limits and public contracts are unchanged.
- [ ] Security-clean 2A.1 commit exists.
- [ ] Common W1–W6, focused verification, scope, code-health and security/commit gates pass.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-10-done.md`.

---
### Stage 11 — Package 2A.2 — session vault + migration registry prep
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-10-done.md`.  **Sub-agents:** 2 parallel agents.

**Sub-agent 1 (3 deliverables):** characterize and split `services/runtime/session_vault.py` metadata/catalog/probe storage ownership; preserve encryption, tenant/owner gates and public APIs against real PostgreSQL.

**Sub-agent 2 (3 deliverables):** characterize and decompose oversized `services/runtime/migrations/__init__.py` into a bounded registry plus migration modules without changing DDL, order or idempotency; prove fresh/existing PostgreSQL parity. Stage 13—not this prep stage—adds remediation DDL.

**Context7 + SDD:** Apply the Common Stage Contract. Record `N/A — no external API changed` only when true; the orchestrator is the sole SDD writer.

**Key files/resources:** `services/runtime/session_vault.py`; `services/runtime/migrations/__init__.py`; extracted migration registry/modules; fresh/existing PG tests

**Exit gate:**
- [ ] Real-PG characterization/encryption/tenant and fresh/existing migration-order tests pass.
- [ ] Vault and migration-registry owners meet size limits; public APIs, DDL order and stored compatibility are unchanged.
- [ ] Security-clean 2A.2 commit exists.
- [ ] Common W1–W6, focused verification, scope, code-health and security/commit gates pass.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-11-done.md`.

---
### Stage 12 — Package 2A.3 — session management + run-start FE prep
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-11-done.md`.  **Sub-agents:** 2 parallel agents.

**Sub-agent 1 (3 deliverables):** verify/reuse the Stage-7 `Sessions.tsx` extraction, isolate the session-specific page/tile/dialog/hook adapter needed by Stage 13 without behavior change, and run focused characterization.

**Sub-agent 2 (3 deliverables):** split `services/ui/src/pages-next/RunNew.tsx` into bounded run-form/preflight/error components/hooks without changing run-start ordering or envelope handling; run focused characterization. Shared API contract semantics remain unchanged until Stage 13.

**Context7 + SDD:** Apply the Common Stage Contract. Record `N/A — no external API changed` only when true; the orchestrator is the sole SDD writer.

**Key files/resources:** `Sessions.tsx`; `RunNew.tsx`; UI API/hooks/dialogs/run-form/tests

**Exit gate:**
- [ ] Both UI owner characterization/Vitest/type/lint/i18n suites pass.
- [ ] Sessions and RunNew owners meet React size gates; typed API/a11y/semantic tokens conform.
- [ ] Security-clean 2A.3 commit exists.
- [ ] Common W1–W6, focused verification, scope, code-health and security/commit gates pass.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-12-done.md`.

---
### Stage 13 — Package 2B — typed session probe + remediation contract
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-12-done.md`.  **Sub-agents:** 1 blocking agent.

**Agent deliverables (5 bounded operations, in order):**
1. Persist server-resolved source identity, target and validated non-empty pattern in both creation lanes; reject empty/invalid writes and deterministically type legacy missing/invalid policy as unknown. Replace every boolean/dead-only producer with `ProbeOutcome {session_key,status,reason,checked_at,target_source,evidence_kind}`; all six fields are required and non-null, using the closed `none` sentinels rather than null/empty. Closed enums: `status=alive|dead|unknown`; `reason=VERIFIED|REVOKED|EXPIRED|AUTH_REQUIRED|TIMEOUT|PROBE_UNAVAILABLE|NAVIGATION_ERROR|SETTLE_CAP_EXHAUSTED|INVALID_POLICY|UNPROBEABLE`; `target_source=catalog|explicit|captured|none`; `evidence_kind=success_pattern|metadata|auth_url|auth_dom|infra|none`.
2. Implement the single numeric monotonic policy: `POOL_ACQUIRE_TIMEOUT_MS=3000`, `NAVIGATION_TIMEOUT_MS=10000`, `SETTLE_MIN_MS=3000`, `SETTLE_POLL_MS=250`, `SETTLE_CAP_MS=10000`, `PROBE_OUTER_TIMEOUT_MS=25000`. Outer time starts before pool/context creation and includes acquisition, navigation, settle/final sample and cleanup; each await uses `min(phase_limit, remaining_outer)`. Navigation `domcontentloaded` starts settle time. Sample at t=0 and every 250 ms; before t=3000 no browser-derived verdict and pre-minimum auth observations never count toward confirmation. Clear/start the auth-URL streak at the t=3000 decision-window transition. For each t≥3000, evaluate password prompt or a second consecutive auth-URL sample wholly within that window when the resolved target was not auth-shaped → dead first, then validated success-pattern on non-auth URL → alive, else continue; reset the auth streak on non-auth and never kill an auth-shaped target from URL alone. At t=10000 take the same ordered final sample; unresolved → unknown/cap. Metadata revoked/expired is immediately dead; invalid/missing target/blob/policy and all phase/outer failures are typed unknown. Never accept a first app shell, bare non-auth URL, absent list row or degraded error as alive.
3. Migrate `/sessions/{id}/probe`, `POST /runs`, interactive/scheduled/trial gates and workers to the same keyed producer. Preserve `POST /sessions/{id}/probe` as `{ok:true,data:ProbeOutcome}` and typed-client `data` unwrapping with no `alive` field. Freeze run rejection as HTTP 409 `application/problem+json`, no `{ok,data}` wrapper, canonical ProblemDetails top-level fields plus required top-level `session_outcomes: RunSessionOutcome[]`, where `RunSessionOutcome = ProbeOutcome + {remediation_id:string|null,recommended_action:rebind|relogin|retry|configure}`. Code is `SESSION_EXPIRED` if any required row is dead (including mixed dead+unknown), otherwise `SESSION_NOT_READY`. `remediation_id` is non-null only for `rebind|relogin` with a complete descriptor; timeout/pool/navigation/cap reasons map to `retry`+null, and invalid/unprobeable map to `configure`+null. Both return before run-row creation, Temporal start and in-process DAG dispatch.
4. Replace post-revoke `bound_agents[0]` and client return authority with the exact server snapshot. `SessionRemediation {remediation_id,action,state,tenant_id,owner_subject,source_session_key,source_system,binding_targets,return_to,created_at,expires_at,target_set_hash}` persists immutable `tenant_id` and `owner_subject` for authorization after source deletion; it has `action=rebind|relogin` (`REVOKED→rebind`, `EXPIRED|AUTH_REQUIRED→relogin`), `state=pending|applied|expired`, `expires_at=created_at+30 minutes`; `return_to` is a server-derived normalized same-origin relative route. CTA/query/router carries only `remediation_id`—never action, return, owner or target hints. Every descriptor has this non-empty order-normalized target union:
   - `RecordingTarget {owner_kind:"recording",recording_id}`; unique recording ID, exactly one `agent_recordings` row.
   - `DraftWorkflowTarget {owner_kind:"workflow",workflow_scope:"draft",team_session_id,agent_id,recording_id:string|null}`; unique `(team_session_id,agent_id)`, exactly one draft binding.
   - `PublishedWorkflowTarget {owner_kind:"workflow",workflow_scope:"published",workflow_id,agent_id,recording_id:string|null}`; unique `(workflow_id,agent_id)`, exactly one published binding.
   - `DirectAgentTarget {owner_kind:"agent",agent_id,service_eligible:boolean,authorized_by:string|null,bound_by:string|null}`; unique agent ID, exactly one source binding and preserved delegation fields.
   An idempotent additive migration creates `session_remediations(remediation_id UUID PRIMARY KEY, tenant_id TEXT NOT NULL, owner_subject TEXT NOT NULL, action checked rebind|relogin, state checked pending|applied|expired, source_session_key TEXT NOT NULL, source_system TEXT NOT NULL, binding_targets JSONB NOT NULL, return_to TEXT NOT NULL, target_set_hash CHAR(64) NOT NULL, created_at/expires_at TIMESTAMPTZ NOT NULL, applied_at TIMESTAMPTZ NULL, destination_session_key TEXT NULL)`. Named checks require `expires_at=created_at+30 minutes`, a non-empty target array, and the exact iff invariant `(state='applied' AND applied_at IS NOT NULL AND destination_session_key IS NOT NULL) OR (state IN ('pending','expired') AND applied_at IS NULL AND destination_session_key IS NULL)`; a partial unique `(tenant_id,source_session_key) WHERE state='pending'` plus tenant/owner/state and expiry indexes enforce live ownership. There is no source-session FK. Validate the closed target union before insert/after load, never update immutable authority/target columns, row-lock and transition overdue pending rows to expired, and consume only pending/unexpired rows. Fresh/existing PG migration tests prove ordering, idempotency, every valid/invalid state+applied_at+destination combination, constraints/indexes and old-app compatibility. All new capture/start/update lanes require non-blank `sessions.actor` and `sessions.source_system`. For legacy rows, tenant-scope and row-lock first; require `p.is_admin` or exact non-blank `sessions.actor==p.username`, never infer/backfill actor/source from caller, bindings, host or UI. If targets exist and actor/source is blank, return `409 REMEDIATION_CONTEXT_MISSING` before any mutation; a zero-target row may revoke without a descriptor only after the same owner/admin gate (blank actor therefore requires admin). Before revoke/unbind, that same PostgreSQL transaction locks source/owner rows, persists immutable tenant/owner authorization, and writes the immutable pending snapshot/hash/counts when at least one canonical owner exists, marks revoked and removes bindings; any failure rolls back. A proven zero-owner session revokes with `remediation_id:null`; empty/incomplete resolution when owners are expected fails before mutation. Legacy revoked/missing state without a complete snapshot fails `REMEDIATION_CONTEXT_MISSING` and never guesses. Implement exact routes: `POST /sessions/{session_id}/revoke` requires coarse `sessions.manage` plus source-owner or `p.is_admin` inside the same transaction and returns `200 {ok:true,data:{status:"revoked",session_key,remediation_id:string|null}}`; tenant-scoped missing/cross-tenant → `404 SESSION_NOT_FOUND`, same-tenant non-owner → `403 PERMISSION_DENIED`, missing legacy actor/source or expected target context → `409 REMEDIATION_CONTEXT_MISSING`, and snapshot/revoke/unbind failure → full rollback + `500 SESSION_REVOKE_FAILED`; `GET /session-remediations/{id}` → `200 {ok:true,data:SessionRemediation}`; `POST /session-remediations/{id}/apply` body `{destination_session_key}` → `200 {ok:true,data:{remediation_id,state:"applied",destination_session_key,updated:{recordings,workflow_bindings,agent_bindings},return_to}}`. Apply row-locks snapshot/source/destination, owner/tenant/source-authorizes, requires destination `alive/VERIFIED`, rechecks immutable hash/counts and recording/workflow rows still pointing at source; direct-agent rows are reconstructed only from their pre-unbind snapshot. It mutates all targets and consumes the snapshot in one transaction; then refetch/re-probe and navigate only to snapshot `return_to`.
5. Wire typed UI/API for every enum and exact envelope; preserve encrypted target bytes and expose only redacted evidence. Add fake-clock, API/UI and isolated real-PG tests. Fake-clock cases include auth first at 2750/2999 and again at 3000 (still first eligible sample) then 3250 (earliest URL-only dead), proving the streak starts at the settle floor. Revoke tests cover owner/admin success, 404/403, legacy blank actor/source 409 before mutation, zero-target admin behavior and forced full rollback. Error matrix is normative: malformed body/unknown fields `422 VALIDATION_ERROR`; unknown/cross-tenant ID `404 REMEDIATION_NOT_FOUND`; same-tenant unauthorized `403 REMEDIATION_FORBIDDEN`; expired `410 REMEDIATION_EXPIRED`; replayed/applied `409 REMEDIATION_ALREADY_APPLIED`; dead/unknown destination `409 SESSION_NOT_READY`; portal mismatch `409 SOURCE_SYSTEM_MISMATCH`; target hash/count/row mismatch `409 REMEDIATION_STALE`; incomplete context `409 REMEDIATION_CONTEXT_MISSING`; attempted partial mutation fully rolls back and returns `500 REMEDIATION_APPLY_FAILED`.

**Context7 + SDD:** Apply the Common Stage Contract. This stage changes internal HTTP contracts, so record the exact repo API conventions and current React/Playwright evidence; do not write `N/A` for API shape work. The orchestrator is the sole SDD writer.

**Key files/resources:** catalog writer; vault; migration registry/new remediation migration; `session_probe.py`; `session_reconcile.py`; `session_preflight.py`; `routes_runs.py`; API schemas/routes; typed UI API; Sessions/DeadSessionsBanner/RunNew/RecordingStudio/BindSessionDialog; canonical binding resolver/mutation; worker consumers

**Exit gate:**
- [ ] Empty/invalid catalog regex rejects; legacy missing/invalid policy→typed unknown. Fake-clock tests assert exact 250 ms cadence, t=2999 no verdict, t=3000 dead-before-success precedence, auth at 2750/2999→3000 not yet dead and 3250 second-eligible-sample dead, t=10000 final-sample/cap behavior, initial app shell→delayed auth/password, first/second auth samples, auth-shaped target with/without password, success before/at minimum and delayed auth/success races, each phase budget and 25000 ms outer timeout.
- [ ] Field-by-field catalog→vault→probe→route/client/run/UI/worker traces prove required non-null enums and keyed correlation; `{ok,data}` exists only on the probe route, run ProblemDetails has top-level `session_outcomes[]`, and no boolean/absence/non-auth/degraded path returns alive.
- [ ] Real-PG no-dispatch tests prove every dead/unknown interactive/scheduled/trial result returns before run insert, Temporal call and in-process dispatch, including mixed dead+unknown.
- [ ] Fresh/existing PostgreSQL migration tests prove `session_remediations` DDL order/idempotency/checks/indexes/old-app compatibility and non-destructive app rollback; remediation tests cover all four discriminated variants, duplicate/blank/unknown-field rejection, exact target hash/counts, 30-minute TTL boundaries, pending→applied one-time consumption, pre-unbind atomic snapshot (or proven zero-owner null descriptor), all three owner tables, source-owner/admin revoke authorization, legacy actor/source fail-closed handling, exact applied-state iff constraints, delegation preservation, server-only `return_to`, and every frozen 4xx/5xx code with rollback/compensation. Context-free `/sessions` navigation and client-supplied targets/action/return are impossible.
- [ ] Authenticated UI flow transports only opaque ID, loads owner-authorized snapshot, captures/selects same-portal destination, applies all targets, invalidates/refetches, obtains `alive/VERIFIED`, then resumes; failures remain blocked and render typed action. Focused FE/BE tests and security-clean 2B commit pass.
- [ ] Common W1–W6, focused verification, scope, code-health and security/commit gates pass.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-13-done.md`.

---
### Stage 14 — Package 3A.1 — trial PG store prep
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-13-done.md`.  **Sub-agents:** 1 blocking agent.

Extract/characterize JSONB persistence owner, legacy-key absence and old-code extra-key compatibility; identify sole runtime fallback seam and row-lock/CAS points without semantics.

**Context7 + SDD:** Apply the Common Stage Contract. Record `N/A — no external API changed` only when true; the orchestrator is the sole SDD writer.

**Key files/resources:** team-session PG store and tests

**Exit gate:**
- [ ] Real-PG parity and compatibility tests pass.
- [ ] Persistence owner meets size/ownership gate; no generation/CAS semantics yet.
- [ ] Security-clean 3A.1 commit exists.
- [ ] Common W1–W6, focused verification, scope, code-health and security/commit gates pass.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-14-done.md`.

---
### Stage 15 — Package 3A.2 — trial reducer prep
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-14-done.md`.  **Sub-agents:** 1 blocking agent.

Extract trial state/transitions from `draftReducer.ts`; `DraftState` remains the single durable FE writer with no sidecar state.

**Context7 + SDD:** Apply the Common Stage Contract. Record `N/A — no external API changed` only when true; the orchestrator is the sole SDD writer.

**Key files/resources:** `draftReducer.ts` and reducer tests

**Exit gate:**
- [ ] Reducer characterization including absent vs empty passes.
- [ ] Owner meets size gate and downstream invalidation behavior is unchanged.
- [ ] Security-clean 3A.2 commit exists.
- [ ] Common W1–W6, focused verification, scope, code-health and security/commit gates pass.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-15-done.md`.

---
### Stage 16 — Package 3A.3 — trial host prep
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-15-done.md`.  **Sub-agents:** 1 blocking agent.

Extract trial orchestration/presentation from `TeamCreation.tsx` while preserving phase flow, publish gate, hydration and UI behavior.

**Context7 + SDD:** Apply the Common Stage Contract. Record `N/A — no external API changed` only when true; the orchestrator is the sole SDD writer.

**Key files/resources:** `TeamCreation.tsx`; trial host components/tests

**Exit gate:**
- [ ] Host characterization and focused UI tests pass.
- [ ] Host owner meets React size gate; workflow continuity remains intact.
- [ ] Security-clean 3A.3 commit exists.
- [ ] Common W1–W6, focused verification, scope, code-health and security/commit gates pass.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-16-done.md`.

---
### Stage 17 — Package 3A.4 — trial typed API prep
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-16-done.md`.  **Sub-agents:** 1 blocking agent.

Extract typed trial API mapping without wire change; characterize absent field versus explicitly present empty results.

**Context7 + SDD:** Apply the Common Stage Contract. Record `N/A — no external API changed` only when true; the orchestrator is the sole SDD writer.

**Key files/resources:** typed UI API; trial schemas/routes/tests

**Exit gate:**
- [ ] Producer/consumer mapping tests pass for absent and empty.
- [ ] No raw fetch/api-any; typed API contract is unchanged.
- [ ] Security-clean 3A.4 commit exists.
- [ ] Common W1–W6, focused verification, scope, code-health and security/commit gates pass.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-17-done.md`.

---
### Stage 18 — Package 3B — PG-only latest-start-wins state machine
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-17-done.md`.  **Sub-agents:** 1 blocking agent.

Remove/disallow runtime `InMemoryTeamsSessionStore`; close every A0 defect routed through trial prep→3B and implement named no-verdict/not-ready/executed transitions, `trial_generation` + `active_trial_run_id`, row lock, invalidation and completion CAS. Contradictory/malformed writes fail loud; present empty HYDRATE clears state.

**Context7 + SDD:** Apply the Common Stage Contract. Record `N/A — no external API changed` only when true; the orchestrator is the sole SDD writer.

**Key files/resources:** PG store; trial routes/schemas; reducer/host/API; concurrency tests

**Exit gate:**
- [ ] No runtime SQLite/in-memory selector; isolated PostgreSQL only.
- [ ] Not-ready atomically clears rows/stale green authority.
- [ ] Competing starts/invalidation/stale older completion prove latest-start-wins and no stale write.
- [ ] GET→typed API→HYDRATE empty trace and activation/publish gates pass; security-clean 3B commit exists.
- [ ] Common W1–W6, focused verification, scope, code-health and security/commit gates pass.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-18-done.md`.

---
### Stage 19 — Package 4P — TLS config owner prep
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-18-done.md`.  **Sub-agents:** 1 blocking agent.

Characterize and split `services/api/config_infra.py` before policy changes, preserving public imports and getter/environment behavior.

**Context7 + SDD:** Apply the Common Stage Contract. Record `N/A — no external API changed` only when true; the orchestrator is the sole SDD writer.

**Key files/resources:** `services/api/config_infra.py` and config tests

**Exit gate:**
- [ ] Getter/import/env characterization passes.
- [ ] Config owner meets mandatory size gate before 4A.
- [ ] Security-clean 4P commit exists.
- [ ] Common W1–W6, focused verification, scope, code-health and security/commit gates pass.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-19-done.md`.

---
### Stage 20 — Package 4A — shared TLS context policy
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-19-done.md`.  **Sub-agents:** 1 blocking agent.

Route active `BiClient` and every production browser context through one shared policy/factory; close every A0 defect routed through 4P→4A; AST inventory covers aliases/constructors. Unknown/local/PROD refuse bypass; CI is explicit/auditable.

**Context7 + SDD:** Apply the Common Stage Contract. Record `N/A — no external API changed` only when true; the orchestrator is the sole SDD writer.

**Key files/resources:** browser context factories/constructors; config policy; AST tests

**Exit gate:**
- [ ] AST inventory reports zero unwrapped production context creators.
- [ ] Default OFF, CI explicit ON and PROD/unknown refusal tests pass.
- [ ] Focused policy tests and security-clean 4A commit pass.
- [ ] Common W1–W6, focused verification, scope, code-health and security/commit gates pass.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-20-done.md`.

---
### Stage 21 — Package 4B.0 — deterministic trust/readiness/image/GitOps-N/A verifier
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-20-done.md`. **Sub-agents:** 1 blocking agent.

Implement one concise non-mutating schema/verifier covering: exact MR !396 `reject_and_replace` plus its rejected leaf properties; a strategy union of verified `zero_custom_ca` stock WebPKI or compliant managed private CA only after exact interception/stock-failure proof; API/worker/browser-worker image build-context/digest/runtime-identity/system+NSS trust/cache/profile/read-only-root/private-key absence; and four GitOps CA-slot `not_applicable` plus repository `pipeline_not_configured` records. GitOps evidence requires exact base/tree, Auto DevOps OFF, empty CI path, absent repository/external config, zero history, local `env.ci` validation, diff/blob equivalence and security scan. Reject invented pipeline/jobs/IDs. If CI appears, freeze the actual native contract.

**Exit gate:** positive/negative stock-trust and conditional managed-CA, readiness, image/runtime-identity/system+NSS/cache/read-only-root, GitOps `not_applicable`/absence, local-env, diff/blob and security verifier tests pass; leaf/private-key/duplicate/copy-only/custom-env cases fail; runtime values remain out-of-band; no legacy merge/governance mutation suite; security-clean commit.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-21-done.md`.

---
### Stage 22 — Package 4B.1 — zero-custom-CA stock-trust browser images
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-21-done.md`.  **Sub-agents:** 1 blocking agent.

Re-fetch/prove the A0-frozen exact MR !396 base/head/merge-base, changed paths, binary-safe diff and every blob hash. Its proposed `*.frt.vn` Sectigo leaf remains exact `reject_and_replace`: `CA:FALSE`, no `keyCertSign`, 54 days remaining, and never imported. The selected replacement strategy for this run is `zero_custom_ca`, supported by the exact 2026-07-25 A0 public-chain/default-context/Playwright evidence. Retain/ensure distro `ca-certificates`; add no cert file; remove/reject !396 cert-copy, NSS `C,,` and `NODE_EXTRA_CA_CERTS` changes; require AGENTOPS TLS/HTTPS bypass, `SSL_CERT_FILE` and `REQUESTS_CA_BUNDLE` absent. Never generate, copy or trust an anchor by name. A compliant private-CA candidate is required only if a later exact managed environment proves TLS interception or stock-trust failure; only then apply the existing managed System/source-controlled-enterprise, full CA/private-key/signature/key/EKU/validity/chain and second-source/documented-chain corroboration policy.

Review `infra/docker/api.Dockerfile`, `infra/docker/worker.Dockerfile` and `infra/browser-worker/Dockerfile` consistently. Freeze every real root build context and `.dockerignore`, Docker layer/cache ordering and all system/NSS/driver trust paths; prove no custom cert enters a context. Derive each final Kubernetes UID/GID, passwd entry, `HOME`, Chromium profile/cache and system/NSS paths rather than assuming uid 1000. Preserve exact ownership/modes, non-root/read-only-root compatibility and deterministic rebuild/cache behavior. Browser-worker currently uses the worker image but must be tested separately through its deployment/runtime identity.

Run image-level tests as each final runtime identity. Prove stock public-chain resolution through system and NSS paths, no custom fingerprint/import, no NSS `C,,` anchor, no trust override env, no duplicate/shadow/leaf/private-key/copy-only trust, HOME/cache/profile permissions, read-only root, deterministic rebuild/cache, and API/worker/browser-worker launch modes with `ignore_https_errors=false` and bypass OFF. Retain bridge wiring for recovery only until Stage 28.

**Context7 + SDD:** Apply the Common Stage Contract. Record `N/A — no external API changed` only when true; the orchestrator is the sole SDD writer.

**Key files/resources:** exact MR !396 ref/diff/blobs; `.dockerignore`; `infra/docker/api.Dockerfile`; `infra/docker/worker.Dockerfile`; `infra/browser-worker/Dockerfile`; stock trust/image tests; Option-A runbook. No `infra/certs/**` addition.

**Exit gate:**
- [ ] Exact !396 equality is proven; the Sectigo leaf evidence remains `reject_and_replace` and no leaf/custom cert file is imported.
- [ ] Verified `zero_custom_ca` stock trust passes now. The dormant managed-private-CA schema is validated but requires exact managed-environment interception/stock-failure proof before activation; absence is not a blocker while stock trust passes.
- [ ] Distro `ca-certificates`, system/NSS trust, final UID/GID/passwd/HOME/cache/profile, ownership/modes, non-root/read-only-root, deterministic cache and all three launch-mode image tests pass; browser-worker is separately proven despite sharing the worker image.
- [ ] No !396 cert copy, NSS `C,,`, `NODE_EXTRA_CA_CERTS`, `SSL_CERT_FILE`, `REQUESTS_CA_BUNDLE`, duplicate trust, private key, leaf trust or copy-only change remains.
- [ ] Security-clean 4B.1 commit exists if source changes are required; a verified no-source-change result is recorded without a copy-only commit. No image deployed/pushed.
- [ ] Common W1–W6, focused verification, scope, code-health and security/commit gates pass.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-22-done.md`.

---
### Stage 23 — Package 4B.2 — API env.ci owner
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-22-done.md`. **Sub-agents:** 1 blocking agent.

Classify and locally validate the API `env.ci` trust/image slot. Selected zero-custom-CA stock trust requires no custom trust/env change, so record deterministic `not_applicable` for the CA slot and `pipeline_not_configured` for the repository; keep detached `base=head`, create no branch/commit/MR, and freeze exact base/tree, Auto DevOps OFF, CI-definition/history absence, local env validation, empty diff/blob equivalence and security evidence. Only if a later exact managed-environment interception/stock-failure proof activates a compliant managed CA may a non-empty consumer patch exist. Never demand or fake a pipeline.

**Exit gate:** CA slot is deterministic `not_applicable`; repository has a complete `pipeline_not_configured` record and detached `base=head`/empty diff; no custom trust/env commit, remote or environment mutation.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-23-done.md`.

---
### Stage 24 — Package 4B.2 — worker env.ci owner
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-23-done.md`. **Sub-agents:** 1 blocking agent.

Classify and locally validate the worker `env.ci` trust/image slot. Selected zero-custom-CA stock trust requires no custom trust/env change, so record deterministic `not_applicable` for the CA slot and `pipeline_not_configured` for the repository; keep detached `base=head`, create no branch/commit/MR, and freeze exact base/tree, Auto DevOps OFF, CI-definition/history absence, local env validation, empty diff/blob equivalence and security evidence. Only if a later exact managed-environment interception/stock-failure proof activates a compliant managed CA may a non-empty consumer patch exist. Never demand or fake a pipeline.

**Exit gate:** CA slot is deterministic `not_applicable`; repository has a complete `pipeline_not_configured` record and detached `base=head`/empty diff; no custom trust/env commit, remote or environment mutation.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-24-done.md`.

---
### Stage 25 — Package 4B.2 — browser-worker env.ci owner
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-24-done.md`. **Sub-agents:** 1 blocking agent.

Classify and locally validate the browser-worker `env.ci` trust/image slot. Selected zero-custom-CA stock trust requires no custom trust/env change, so record deterministic `not_applicable` for the CA slot and `pipeline_not_configured` for the repository; keep detached `base=head`, create no branch/commit/MR, and freeze exact base/tree, Auto DevOps OFF, CI-definition/history absence, local env validation, empty diff/blob equivalence and security evidence. Only if a later exact managed-environment interception/stock-failure proof activates a compliant managed CA may a non-empty consumer patch exist. Never demand or fake a pipeline.

**Exit gate:** CA slot is deterministic `not_applicable`; repository has a complete `pipeline_not_configured` record and detached `base=head`/empty diff; no custom trust/env commit, remote or environment mutation.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-25-done.md`.

---
### Stage 26 — Package 4B.2 — UI env.ci owner
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-25-done.md`. **Sub-agents:** 1 blocking agent.

Classify and locally validate the UI `env.ci` trust/image slot. Selected zero-custom-CA stock trust requires no custom trust/env change, so record deterministic `not_applicable` for the CA slot and `pipeline_not_configured` for the repository; keep detached `base=head`, create no branch/commit/MR, and freeze exact base/tree, Auto DevOps OFF, CI-definition/history absence, local env validation, empty diff/blob equivalence and security evidence. Only if a later exact managed-environment interception/stock-failure proof activates a compliant managed CA may a non-empty consumer patch exist. Never demand or fake a pipeline.

**Exit gate:** CA slot is deterministic `not_applicable`; repository has a complete `pipeline_not_configured` record and detached `base=head`/empty diff; no custom trust/env commit, remote or environment mutation.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-26-done.md`.

---
### Stage 27 — Package 4B.3 — bypass-OFF E2E harness
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-26-done.md`.  **Sub-agents:** 1 blocking agent.

Implement deterministic rollout schema, exact 60-sample/30-minute manifest, env projections, metrics/log queries, rollback drill and four cleanup phase slots. Do not populate pass results.

**Context7 + SDD:** Apply the Common Stage Contract. Record `N/A — no external API changed` only when true; the orchestrator is the sole SDD writer.

**Key files/resources:** rollout contract; metrics/log/env query scripts/tests

**Exit gate:**
- [ ] Harness enforces unique request IDs/exact denominator/no retries/restart/TLS/5xx thresholds.
- [ ] Cleanup slots distinguish phase status from final aggregate repo status.
- [ ] Security-clean 4B.3 commit exists; no kind deploy yet.
- [ ] Common W1–W6, focused verification, scope, code-health and security/commit gates pass.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-27-done.md`.

---
### Stage 28 — Package 4B.4 — bridge retirement source
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-27-done.md`.  **Sub-agents:** 1 blocking agent.

Remove bridge getter/config/helper wiring, bridge tests and dead app references while retaining distro stock WebPKI trust and fail-safe policy. Acceptance waits for E2E.

**Context7 + SDD:** Apply the Common Stage Contract. Record `N/A — no external API changed` only when true; the orchestrator is the sole SDD writer.

**Key files/resources:** TLS config/policy/helpers/tests

**Exit gate:**
- [ ] Source/runtime inventory finds no bridge wiring/default-on path.
- [ ] PROD/unknown refusal and zero-custom-CA stock image tests remain green.
- [ ] Security-clean 4B.4 commit exists.
- [ ] Common W1–W6, focused verification, scope, code-health and security/commit gates pass.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-28-done.md`.

---
### Stage 29 — Package 4B.5 — API cleanup phase
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-28-done.md`.  **Sub-agents:** 1 blocking agent.

Set API cleanup phase status for selected zero-custom-CA trust. Because the CA phase is `not_applicable` and no custom trust/env state exists, record deterministic `no_additional_cleanup`, preserve detached `base=head`, and create no branch/commit/MR. If exact evidence unexpectedly finds stale !396/custom trust state, remove it only through the bounded app/image source package; do not invent GitOps CA state.

**Context7 + SDD:** Apply the Common Stage Contract. Record `N/A — no external API changed` only when true; the orchestrator is the sole SDD writer.

**Key files/resources:** API GitOps worktree; app cleanup status contract

**Exit gate:**
- [ ] API cleanup status is `no_additional_cleanup`; CA slot remains `not_applicable`.
- [ ] Aggregate N/A is detached `base=head` with empty diff and repository `pipeline_not_configured`; no prior custom CA content exists to preserve.
- [ ] No API cleanup commit/branch/MR exists; exact base/tree and security evidence are recorded.
- [ ] Common W1–W6, focused verification, scope, code-health and security/commit gates pass.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-29-done.md`.

---
### Stage 30 — Package 4B.5 — worker cleanup phase
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-29-done.md`.  **Sub-agents:** 1 blocking agent.

Set worker cleanup phase status for selected zero-custom-CA trust. Because the CA phase is `not_applicable` and no custom trust/env state exists, record deterministic `no_additional_cleanup`, preserve detached `base=head`, and create no branch/commit/MR. If exact evidence unexpectedly finds stale !396/custom trust state, remove it only through the bounded app/image source package; do not invent GitOps CA state.

**Context7 + SDD:** Apply the Common Stage Contract. Record `N/A — no external API changed` only when true; the orchestrator is the sole SDD writer.

**Key files/resources:** worker GitOps worktree; app cleanup status contract

**Exit gate:**
- [ ] worker cleanup status is `no_additional_cleanup`; CA slot remains `not_applicable`.
- [ ] Aggregate N/A is detached `base=head` with empty diff and repository `pipeline_not_configured`; no prior custom CA content exists to preserve.
- [ ] No worker cleanup commit/branch/MR exists; exact base/tree and security evidence are recorded.
- [ ] Common W1–W6, focused verification, scope, code-health and security/commit gates pass.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-30-done.md`.

---
### Stage 31 — Package 4B.5 — browser-worker cleanup phase
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-30-done.md`.  **Sub-agents:** 1 blocking agent.

Set browser-worker cleanup phase status for selected zero-custom-CA trust. Because the CA phase is `not_applicable` and no custom trust/env state exists, record deterministic `no_additional_cleanup`, preserve detached `base=head`, and create no branch/commit/MR. If exact evidence unexpectedly finds stale !396/custom trust state, remove it only through the bounded app/image source package; do not invent GitOps CA state.

**Context7 + SDD:** Apply the Common Stage Contract. Record `N/A — no external API changed` only when true; the orchestrator is the sole SDD writer.

**Key files/resources:** browser-worker GitOps worktree; app cleanup status contract

**Exit gate:**
- [ ] browser-worker cleanup status is `no_additional_cleanup`; CA slot remains `not_applicable`.
- [ ] Aggregate N/A is detached `base=head` with empty diff and repository `pipeline_not_configured`; no prior custom CA content exists to preserve.
- [ ] No browser-worker cleanup commit/branch/MR exists; exact base/tree and security evidence are recorded.
- [ ] Common W1–W6, focused verification, scope, code-health and security/commit gates pass.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-31-done.md`.

---
### Stage 32 — Package 4B.5 — UI cleanup phase
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-31-done.md`.  **Sub-agents:** 1 blocking agent.

Set UI cleanup phase status for selected zero-custom-CA trust. Because the CA phase is `not_applicable` and no custom trust/env state exists, record deterministic `no_additional_cleanup`, preserve detached `base=head`, and create no branch/commit/MR. If exact evidence unexpectedly finds stale !396/custom trust state, remove it only through the bounded app/image source package; do not invent GitOps CA state.

**Context7 + SDD:** Apply the Common Stage Contract. Record `N/A — no external API changed` only when true; the orchestrator is the sole SDD writer.

**Key files/resources:** UI GitOps worktree; app cleanup status contract

**Exit gate:**
- [ ] UI cleanup status is `no_additional_cleanup`; CA slot remains `not_applicable`.
- [ ] Aggregate N/A is detached `base=head` with empty diff and repository `pipeline_not_configured`; no prior custom CA content exists to preserve.
- [ ] No UI cleanup commit/branch/MR exists; exact base/tree and security evidence are recorded.
- [ ] Common W1–W6, focused verification, scope, code-health and security/commit gates pass.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-32-done.md`.

---
### Stage 33 — Package 4B.6 — deterministic TLS closeout contract
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-32-done.md`.  **Sub-agents:** 1 blocking agent.

Commit only strict deterministic closeout schema/template. Define out-of-band keys for reviewed source/image/config, two phase statuses/final aggregate status, bypass absence, tests/metrics/logs/rollback and later manifest/MR/available-CI/GitOps-N/A metadata.

**Context7 + SDD:** Apply the Common Stage Contract. Record `N/A — no external API changed` only when true; the orchestrator is the sole SDD writer.

**Key files/resources:** TLS closeout schema/template/tests

**Exit gate:**
- [ ] Template validates deterministic empty form and rejects populated/self-referential tracked data.
- [ ] Phase and final aggregate GitOps states represent deterministic CA-slot `not_applicable`, cleanup `no_additional_cleanup` and repository `pipeline_not_configured` without inventing prior CA patches.
- [ ] Security-clean 4B.6 commit exists.
- [ ] Common W1–W6, focused verification, scope, code-health and security/commit gates pass.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-33-done.md`.

---
### Stage 34 — Package 5 — finite eighteen-owner closeout
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-33-done.md`.  **Sub-agents:** 1 blocking agent.

Reconcile exactly eighteen frozen owners to prep/semantic commits, final LOC, characterization and parity evidence. Expected unplanned implementation count is zero.

**Context7 + SDD:** Apply the Common Stage Contract. Record `N/A — no external API changed` only when true; the orchestrator is the sole SDD writer.

**Key files/resources:** eighteen owner files; all package handoffs/commits

**Exit gate:**
- [ ] V-01 package scope and exactly eighteen owner terminals; prep-before-semantic ancestry and LOC/parity proof pass.
- [ ] No nineteenth owner or missing package deliverable.
- [ ] Security-clean Package 5 commit exists; packages 0–5 complete.
- [ ] Common W1–W6, focused verification, scope, code-health and security/commit gates pass.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-34-done.md`.

---
### Stage 35 — T-A6 — cumulative consolidation
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-34-done.md`.  **Sub-agents:** 1 blocking agent.

**Single consolidation deliverable (4 bounded gates):** run complete FE checks; run cumulative BE/session/trial/TLS/verifier and real-PG contracts; build field-by-field probe outcome, revoked-remediation, trial and TLS/MR-!396 boundary traces plus a 100% plan scope checklist; run eighteen-owner ancestry/LOC, architecture, code-health and full branch security checks. Fix every in-scope gap, security-scan/commit and repeat the full matrix.

**Context7 + SDD:** Apply the Common Stage Contract. Record `N/A — no external API changed` only when true; the orchestrator is the sole SDD writer.

**Key files/resources:** all app/GitOps diffs and Stage 1–34 out-of-band handoffs

**Exit gate:**
- [ ] V-02 FE cumulative green with exact commands/counts.
- [ ] V-03 BE/PG cumulative green with real PostgreSQL and no runtime memory/SQLite.
- [ ] V-04 every requirement/package is code/config+wired+tested; four real boundary traces (probe, remediation, trial, TLS/!396) are green.
- [ ] Eighteen-owner/harness/conformance/security gates green after final consolidation commit.
- [ ] Common W1–W6, focused verification, scope, code-health and security/commit gates pass.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-35-done.md`.

---
### Stage 36 — A2 — one global senior-review/patch loop
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-35-done.md`.  **Sub-agents:** 1 independent senior reviewer.

**Senior reviewer deliverable (highest available model):** read current spec/hash, SDD, every app/GitOps changed file and all Stage 35 evidence. Enumerate R-01–R-10, packages 0–5 and V-01–V-09. Review correctness, edge cases, cross-platform consistency, fail-safe security, PostgreSQL-only persistence, owner ancestry, scope completeness, Context7 freshness and every producer↔consumer boundary. Tag and directly patch every [P0]–[P3]. After each patch run focused tests, security-scan/commit, rerun Stage 35, then spawn a fresh full reviewer pass. Exit only at `CLEAN — zero actionable P0–P3`, scope 100%, all boundaries/current APIs/cumulative tests green.

**Context7 + SDD:** Apply the Common Stage Contract. Record `N/A — no external API changed` only when true; the orchestrator is the sole SDD writer.

**Key files/resources:** current spec + SDD; all changed app/GitOps files; Stage 35 handoff

**Exit gate:**
- [ ] V-06 independent final verdict is CLEAN with zero actionable P0–P3 and scope 100%.
- [ ] All cumulative tests pass after final reviewer patch.
- [ ] Tech freshness and session/trial/TLS boundary shape tables pass.
- [ ] Freeze A2 app commit/tree—including complete tracked execution SDD—and image inputs plus each GitOps head/tree/diff; no push. Stages 37–39 cannot edit tracked SDD without full re-entry.
- [ ] Common W1–W6, focused verification, scope, code-health and security/commit gates pass.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-36-done.md`.

---
### Stage 37 — A3 — local-kind authenticated E2E convergence
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-36-done.md`.  **Sub-agents:** 1 blocking agent.

**Single deployment/E2E deliverable:** reverify cluster/`.dockerignore`; deploy `./scripts/deploy-fast.sh api ui worker` (use `--helm` only for chart/value/env changes); prove rollout status/image/env/restarts/logs for `agentops-api`, `agentops-ui`, `agentops-worker` and `agentops-worker-browser` (the `worker` selector must cover both worker deployments) and prove bypass OFF. Re-prove stock trust with no AGENTOPS TLS/HTTPS bypass, `NODE_EXTRA_CA_CERTS`, `SSL_CERT_FILE` or `REQUESTS_CA_BUNDLE`; Python default context must resolve issuer WE1 and Playwright Chromium must return HTTP 200 with `ignore_https_errors=false` in API, worker and separately tested browser-worker deployment (even while browser-worker uses the worker image). Through `https://agentops.test` with real Keycloak, prove app-shell→delayed-login dead, delayed success-pattern alive, timeout/pool/navigation unknown, dead/unknown blocked before any DAG dispatch, and revoked CTA opaque-ID→server snapshot authorization→capture/select→all-target canonical mutation→refetch/re-probe→resume; exercise trial lifecycle/latest-start-wins/activation and CA trust through browser-pool plus API/worker fallback modes with real PG/Temporal/MinIO/browser-worker. Run 30-minute/60-sample evidence and rollback drill out-of-band. Any source/config/test/template defect must loop Stage 35→36→37; infrastructure flakes are diagnosed/retried, never bypassed.

**Context7 + SDD:** Apply the Common Stage Contract. Record `N/A — no external API changed` only when true; the orchestrator is the sole SDD writer.

**Key files/resources:** `scripts/deploy-fast.sh`; kind deployments/services; authenticated E2E; out-of-band evidence

**Exit gate:**
- [ ] All four deployments healthy on frozen hashes; `AGENTOPS_DEV_AUTH` absent/0 and bypass absent/OFF.
- [ ] V-07 authenticated ingress probe/run-gate/remediation/trial/TLS flows pass with all real backing services; stock WebPKI bypass-OFF proof passes in all three launch modes and separate browser-worker deployment; no outcome absence maps to alive and no CTA ends at `/sessions` without a completed mutation.
- [ ] 30-minute exact-population evidence and rollback drill pass out-of-band.
- [ ] A2 review and A3 E2E refer to identical final source/config; no branch pushed/non-local environment changed.
- [ ] Common W1–W6, focused verification, scope, code-health and security/commit gates pass.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-37-done.md`.

---
### Stage 38 — A4a — immutable manifest, equivalence and final security
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-37-done.md`.  **Sub-agents:** 1 blocking agent.

**Single audit deliverable (5 bounded operations):** freeze out-of-band cross-repo manifest with app source/tree/image, exact MR !396 source/base/head/disposition/certificate fingerprints, and each repo base/head/tree/binary-diff hash/stable patch IDs/blob hashes/phase+aggregate status/N/A sentinel plus available app-CI contract and four GitOps `pipeline_not_configured` records; reconstruct bounded app and final-non-empty GitOps branch stack without changing content; prove app aggregate and each GitOps tree/diff/blob equality to A2/A3; run whole-tree/untracked/staged/history/to-be-pushed security scans; on any mismatch/source change loop Stage 35→36→37 and rebuild this stage.

**Context7 + SDD:** Apply the Common Stage Contract. Record `N/A — no external API changed` only when true; the orchestrator is the sole SDD writer.

**Key files/resources:** A2/A3 hashes; every local app/GitOps branch/worktree; full security catalog

**Exit gate:**
- [ ] Immutable manifest includes actual app-CI contract when configured, four GitOps `pipeline_not_configured` records and aggregate statuses.
- [ ] V-08 convergence: app aggregate and every GitOps reviewed snapshot are byte/content equivalent.
- [ ] Aggregate N/A repos are detached `base=head`/empty diff/branchless with CA slot `not_applicable`, cleanup `no_additional_cleanup` and repository `pipeline_not_configured`; no custom CA content exists.
- [ ] V-05 continuous/final security: history/diff/tree verdict CLEAN with no `[BLOCK]`; no push/MR/pipeline yet.
- [ ] Common W1–W6, focused verification, scope, code-health and security/commit gates pass.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-38-done.md`.

---
### Stage 39 — A4b — final evidence report
**Reads:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-38-done.md`. **Sub-agents:** 2 sequential agents: packaging/evidence operator, then independent senior release-evidence reviewer.

**Operator (5 deliverables):** (1) security-scan before every push; push only generated app/final-non-empty GitOps branches; (2) create bounded unmerged MRs where applicable; (3) verify actually configured app CI against its frozen real contract, while closing each GitOps repo with `pipeline_not_configured` base/tree/absence/local-env/diff-blob/security evidence—never trigger or invent GitOps pipelines; (4) prove all remote heads/MR diffs remain byte-equivalent to Stage 38 and record rollback/cleanup; (5) write the immutable final evidence report under the preserved evidence root. No rule, role, audit configuration, synthetic governance action, merge or non-local deploy.

**Independent senior release-evidence reviewer:** read the Pass-35 hashes/directive, Stage 36 code-review verdict, Stage 37 E2E, Stage 38 manifest/security proof, applicable MRs/app-CI evidence, four GitOps N/A records and final report. Review completeness, equivalence, security, rollback, CA provenance/image evidence and boundary shape. Tag and correct every P0–P3 evidence defect; source/content defects re-enter Stage 35→36→37→38→39. Exit only at `CLEAN — zero actionable P0–P3`.

**Exit gate:**
- [ ] Applicable generated branches/MRs are unmerged and byte-equivalent; every push was security-scanned.
- [ ] Actual app CI passes when configured; all four GitOps `pipeline_not_configured` records pass deterministic verification with no fake pipeline.
- [ ] Exact MR !396 remains `reject_and_replace`; zero-custom-CA stock image/runtime evidence passes. A managed private-CA record is required only if exact later interception/stock failure activates the closed policy.
- [ ] Independent release-evidence review is `CLEAN — zero actionable P0–P3` after any required full re-entry.
- [ ] Final report contains current hashes, preserved run/worktree, R-01–R-10, V-01–V-09, 18-owner closure, tests, local-kind E2E, security, equivalence, CA/image, GitOps N/A, applicable MR/app-CI and rollback evidence.
- [ ] Stop after the report; no merge or non-local deploy.

**Handoff:** `$EVIDENCE_ROOT/handoffs/mr394-stabilization-stage-39-final-report.md`.

---
## ORCHESTRATOR INSTRUCTIONS (Variant A — Kiro CLI)
1. Preserve the exact run/worktree/evidence root and re-freeze Stages 1–2 against both Pass-35 hashes/directive.
2. Run Stages 1→39 strictly in order; each reads the prior out-of-band handoff and current spec.
3. Before each stage re-read/re-hash the spec/prompt and use Context7 where external APIs change. One orchestrator owns tracked SDD edits in Stages 4–36.
4. Verify command exit gates and scope completeness directly; routed A0 source failures are allowed only at their named later stage.
5. Keep ≤2 agents/stage and ≤5 deliverables/agent. Stage 7 is exactly two agents with five and four named owner files.
6. Security-scan before every commit/push. Senior code and release-evidence reviews patch/loop to zero P0–P3.
7. Source fixes after Stage 36 re-enter Stage 35→36→37→38→39; never hot-patch only cluster/evidence.
8. Dynamic handoffs/evidence remain under the preserved evidence root; do not stage them.
9. Stop only for the three technical interruption categories or after the Stage-39 final report.
10. Never mutate remote governance/audit settings, merge, force-push protected branches, push `ci`/main directly, or deploy outside local kind.

## ERROR RECOVERY
- **Sub-agent failure/partial:** inspect output, enumerate missing deliverables, rerun a narrower blocking agent; do not skip the stage.
- **Test/lint/type failure:** fix in current stage and repeat the exact gate. Baseline/flaky/tool failures after A1 are retried/fixed, not escalated as a new stop category.
- **Context pressure:** persist exact state in the stage handoff and continue with a fresh sub-agent/session; no human pause.
- **Context7 unavailable:** retry with bounded backoff. Internal-only changes may use already verified plan evidence and record `unverified-no-external-API-change`; any new/deprecated external API that cannot be verified is a mandatory dependency failure, never guessed.
- **Security WARN:** fail closed, remediate and re-scan. **Security BLOCK:** stop with file/line/category/remediation and rotation guidance.
- **Nineteenth owner/critical expansion:** stop, preserve worktrees and handoffs, report exact reason and required plan revision.
- **Review finding:** reviewer patches; cumulative tests and fresh review repeat to zero P0–P3.
- **E2E defect:** full Stage 35→36→37 re-entry. Do not hot-patch only the cluster.
- **A4 mismatch/pipeline source change:** close only generated unmerged MRs/branches through bounded cleanup, preserve evidence, return through Stage 35→36→37→38, then rebuild Stage 39 exact stack.

## FINAL EXIT CRITERIA
Source of truth remains `docs/specs/mr394-ci-architecture-stabilization.html`.

- [ ] R-01: one isolated autonomous run; dirty control checkout preserved.
- [ ] R-02: packages 0→5 are sequential local commits with focused gates and no intermediate remote/review/kind action.
- [ ] R-03: real field-by-field probe outcome, revoked-remediation, trial and TLS/MR-!396 producer→consumer traces pass.
- [ ] R-04: one cumulative independent senior-review/patch loop exits CLEAN with zero actionable P0–P3 and scope 100%.
- [ ] R-05: post-review local-kind authenticated ingress E2E passes for API/UI/worker/browser-worker with real PG/Keycloak/Temporal/MinIO; any patch completed full re-entry.
- [ ] R-06: generic harness architecture preserved; no per-case branch or silent-wrong behavior.
- [ ] R-07: exactly eighteen oversized owners have prep-before-semantic ancestry and size/parity proof; no nineteenth owner.
- [ ] R-08: every commit/push was security-scanned; final history/diff/tree scan is CLEAN with no `[BLOCK]`.
- [ ] R-09: Stage 39 generated-branch/unmerged-MR packaging and final evidence report are complete; no rule mutation, synthetic governance action, merge or non-local deployment occurred.
- [ ] R-10: exact MR !396 provenance/diff/certificate review and `reject_and_replace` disposition are evidenced; selected zero-custom-CA stock WebPKI is proven in system/NSS and all three launch modes with bypass OFF, no added cert/import/override env, and no leaf/private key/duplicate/copy-only trust patch. A compliant managed private CA is required only after exact interception/stock-failure proof.
- [ ] Session `ProbeOutcome` never maps unknown/absence/non-auth/degraded state→alive; the 3000/250/10000 ms settle clock, 3000 ms pool, 10000 ms navigation, 25000 ms outer deadline, dead-before-success order and 2999/3000/cap fake-clock races pass; every consumer honors the exact probe and run ProblemDetails envelopes.
- [ ] Revoked/missing remediation owner-gates revoke before mutation, rejects legacy missing actor/source when targets exist, and uses the additive idempotent `session_remediations` PG schema with exact applied-state iff constraints, closed four-variant target union, pre-unbind immutable hash/count snapshot (or proven zero-owner null descriptor), 30-minute pending/applied/expired state, opaque-ID-only CTA, server-owned `return_to`, exact revoke/load/apply routes and error matrix; the owner-authorized all-target PostgreSQL mutation proves row counts/rollback, refetches/re-probes to `alive/VERIFIED` and only then resumes.
- [ ] Trial is PG-only with `trial_generation`, `active_trial_run_id`, row lock and latest-start-wins CAS; present empty HYDRATE clears state.
- [ ] Shared TLS policy/factory covers every production context; distro `ca-certificates` stock WebPKI works in API/worker/browser-worker images and all three launch modes; system/NSS/runtime identity/cache/read-only-root tests pass; bypass bridge is absent/default-OFF; no custom cert file or trust override exists.
- [ ] Deterministic 4B schemas/verifier/tests are committed; populated A0/A3/A4 and remote metadata remain immutable out-of-band.
- [ ] Cross-repository final app aggregate and each GitOps tree/diff/blob set exactly equal the reviewed/E2E snapshots.
- [ ] SDD exists and is complete at `docs/design/mr394-ci-architecture-stabilization-execution.html`.
- [ ] Context7 tech freshness is documented; no deprecated API introduced.
- [ ] All focused and cumulative tests pass after final review/E2E patches.
- [ ] Stage handoffs 01–38 and final Stage 39 report are complete, out-of-band and internally consistent.
