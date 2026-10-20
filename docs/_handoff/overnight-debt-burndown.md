# overnight-debt-burndown — Execution Prompt
> Plan: docs/specs/overnight-debt-burndown.html (B approved 2026-10-20) · Stages: S0–S4 · Deliverables: R-1…R-6

## TASK
Check every open debt line against code, fix all P1 Fix-now, get onboarding E2E green, fix as many P2/P3 as time allows, regress everything, review, commit by area, push and open MRs (not merged), deliver a morning report.

## WORKING DIR
`/Users/koi/Documents/workspaces/agentos`, branch `feat/v3-tax-recon-onboarding` (stacked on MR !5). Separate worktree `tmp/wt-config-fail-loud` = branch `fix/v3-config-fail-loud` (off `ci`).

## CONTEXT
- kind `kind-agentos`, ingress `https://agentos.test:8443`. PG tests ONLY on `127.0.0.1:5434`. **5433 = live v2 PG — forbidden.** Never touch `*agentops*`.
- Ledger: ~370 open lines (P1 36 · P2 181 · P3 153). S0 slices are in the agent prompts (6 × 62).
- Onboarding state: `docs/_handoff/tax-reconciliation-onboarding-stage-3-done.md` (+ orchestrator re-verification: intent 0.914, false_run 2 → TD-0613/0614).

## B DECISIONS
OQ-1: commit by area, push branch, open MR (not merged). OQ-2: External lines stay Open with an owner.

## CONSTRAINTS
- rules §0, §2, §10, §13.3 (two-attempt rule → stop and report);
- no new features;
- no edits to the CI cluster or DevOps repos;
- the ledger is edited ONLY by the orchestrator (single writer); agents report verdicts in their handoff.

## STAGES
- **S0** (6 read-only agents ‖ senior review of the tax-recon diff) → `overnight-debt-burndown-s0-{1..6}.md`
- **S1** P1 Fix-now + onboarding (TD-0613/0614, I-2, TD-0596/0601/0605, 4 intent misses, kb lane) — agents by area, disjoint files
- **S2** P2/P3 Fix-now batches by area
- **S3** deploy kind → all lanes → intent golden on a clean tenant + new held-out set (independent agent)
- **S4** senior review → scan → commit by area → push + MR → tracker/arch/spec/ledger sync → morning report `overnight-debt-burndown-report.md`
