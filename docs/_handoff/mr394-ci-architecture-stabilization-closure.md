# MR !394 CI-architecture stabilization — PLAN CLOSED (2026-07-27)

Owner decision (KhoiPD): stop executing the 39-stage chain. **Stages 1–21 are committed;
Stage 22 was never started.** Everything done after the morning of 2026-07-27 happened
OUTSIDE that chain — a pre-deploy regression audit, a remediation batch, and a patch-all pass
over every finding the audit left open.

This document is the disposition of the remaining eighteen stages, so nobody re-opens them
expecting undone work.

## Why the chain stopped rather than finished

Re-read against their own exit gates, **ten of the eighteen remaining stages produce no change
by definition**:

- **Stages 23–26** (`env.ci` owner for api / worker / browser-worker / UI) each require
  *"record deterministic `not_applicable` for the CA slot and `pipeline_not_configured` for the
  repository; keep detached `base=head`, **create no branch/commit/MR**"*. Four stages whose
  deliverable is the sentence "not applicable".
- **Stages 29–32** (cleanup phase per service) each require *"record deterministic
  `no_additional_cleanup`, preserve detached `base=head`, and **create no branch/commit/MR**"*.
  Four more.
- **Stage 33** commits a schema/template only.
- **Stage 34** reconciles eighteen frozen owners with *"Expected unplanned implementation count
  is zero"* — it is written to find nothing.

The eight-stage `env.ci` block also cannot do the thing its title suggests: those files live in
the DevOps GitOps repositories (`ci-configuration/bo/*.git`, see `.kiro/steering/deploy.md`
§12), which this repo cannot reach. Pushing `AGENTOPS_ENVIRONMENT=ci` and the TLS bridge flag
is DevOps work, tracked as **TD-0111** — not something eight stages here can close.

## Disposition of every remaining stage

| Stage | Disposition | Why |
|---|---|---|
| 22 — zero-custom-CA stock trust | Deferred into the TLS-retirement item | Produces evidence, not code — its own gate allows "a verified no-source-change result". Useful only as the precondition for Stage 28. |
| 23–26 — `env.ci` owners | **Dropped** | Empty by their own exit gates; the target files are in DevOps GitOps repos. Superseded by TD-0111. |
| 27 — bypass-OFF E2E harness | Deferred into the TLS-retirement item | Builds a harness and explicitly does *not* populate results; the run needs the CI cluster. |
| 28 — bridge retirement | Deferred, **blocked on DevOps** | The one remaining change with real value: delete the TLS bypass surface entirely (TD-0054/TD-0055). Acceptance waits on a bypass-OFF E2E that needs the CI cluster and TD-0111. |
| 29–32 — cleanup phases | **Dropped** | Empty by their own exit gates. |
| 33 — closeout schema | **Dropped** | Schema/template only; the evidence root already carries per-stage handoffs with SHA-256. |
| 34 — eighteen-owner closeout | **Dropped** | Expects zero findings. The file-size gate it serves measures only `*.py` (TD-0099), so the `.ts/.tsx` owners were never enforced anyway; the one real item — the 3,449-LOC wizard host — stays open as TD-0092 with a ratchet test guarding it. |
| 35 — cumulative consolidation | **Dropped** | Consolidation exists: `RUN-STATE.md`, 21 stage handoffs with hashes, and the SDD through Reviewer Log Pass 20. |
| 36 — global senior review | **Satisfied** | Reviewer Log Passes 19 and 20 reviewed the audit remediation and all seven patch batches adversarially; ten defects were found and fixed, two of them regressions the batches themselves created. |
| 37 — local-kind authenticated E2E | **Executing now** | The largest untested gap: everything is verified by unit/integration tests against real PostgreSQL, but nothing has run in a live system. |
| 38 — immutable manifest + final security | Partly satisfied, rest dropped | Every commit carries a frozen `git diff --cached --binary` plus SHA-256 in the evidence root and an independent security scan. A further manifest layer adds ceremony, not assurance. |
| 39 — final evidence report + push gate | Reduced to the push gate | No push/MR happens without the owner's decision; the report is this document plus `RUN-STATE.md`. |

## What actually remains

1. **Local-kind authenticated E2E** — deploy and exercise the changed paths in a running system.
2. **TLS bridge retirement** — one item, blocked in this order: TD-0111 (DevOps pushes two keys
   into the three `env.ci` sources) → stock-trust proof → bypass-OFF E2E on the CI cluster →
   delete the bridge. Absorbs stages 22, 27 and 28.
3. **Session curation before any deploy** — one command:
   `python3 scripts/diagnose_session_policy.py --dsn "$AGENTOPS_DB_URL"` (TD-0138).
4. **Two questions for the owner** — TD-0131 (should an infrastructure-caused `unknown` fail
   OPEN, so a browser-pool outage does not refuse every session-bound run?) and TD-0140 (does
   `portal_catalog` need a tenant column?).

## State at closure

Commits on this branch since the frozen base `d6840bae`: stages 1–21, then the audit
remediation, the sixteen ledger rows, seven patch batches, one senior-review commit and the
design records.

Gates, all measured at closure:

| Gate | Result |
|---|---|
| Backend suite (real PostgreSQL) | **8153 passed, 0 failed**, 77 skipped |
| Frontend | 145 files / 1729 tests; `tsc`, lint, tokens clean; i18n 2213 = 2213 |
| `ruff check services/` | exit 0 |
| `scripts/lint-guardrails.sh` | 37 errors / 0 warnings (unchanged baseline) |
| `scripts/ci/tests` | 263 passed + 56 subtests — and now **run by CI** (TD-0116 closed) |
| Assurance manifest | ok, **0 unknown** across all 3069 tracked files |
| be-auth · be-pagination · error-contract baseline | pass |

Tech-debt ledger: 143 rows. Opened by this work and still open: TD-0139 (browser-worker cannot
host a metrics endpoint — its container execs `playwright run-server`), TD-0140, TD-0141
(per-process alert suppression), TD-0142 (a pre-existing `s3.agentops.test` dev default that
blocks a full `render-helm.sh` run).
