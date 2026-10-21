# Overnight debt burndown: morning report (2026-10-21)

> Spec: `docs/specs/overnight-debt-burndown.html` (B approved 2026-10-20). Branch `feat/v3-tax-recon-onboarding` → **MR !8** (merged with `ci`, including !5/!6/!7; no conflicts). MR !7 is merged.

## Results

| Measure | Before | After |
|---|---|---|
| Ledger: Done | 180 | **429** |
| Ledger: Open (needs code) | ~370 | **116** (P1 11, P2 61, P3 44) |
| Ledger: External (owner named) | — | 61 |
| Ledger: Deferred | 15 | 21 |
| PG suite failing ids (full run, S1-e) | 98 | 76 (TD-0617) |
| KB golden strict / citations / leaks | 0.733 / 0.929 / 0 | **0.767 / 1.000 / 0** |
| Intent golden (both doors) / false-run | 0.914 / 2 | **1.000 / 0** |
| Intent held-out (blind) | — | 0.927 (TD-0618) |
| Guard held-out recall / false-block | 98.6% / 0% | **100% / 0%** |

## Lanes on kind through the real ingress (S3)

- golden2 50/50
- teach_byot ✅
- device1 48/48
- device2 60/60
- device_recon 25/25
- parity 20/20
- kb 15/15
- intent_chat ✅
- extension lane 60/60
- **teach:** 18/19. One flaky case: the model sometimes leaves the "difference > 1,000 đồng" rule as free text. This was already on `ci` before tonight → **TD-0623 (P1)**.

## Stages

| Stage | Result | Handoff |
|---|---|---|
| S0 | 373 open lines checked against code: Done 35 · Obsolete 18 · External 61 · Fix-now 259 | `overnight-debt-burndown-s0-{1..6}.md` |
| S1 | Every P1 fixable in the repo is fixed: device job lifecycle, tenant-scoped object keys, ticket-only WebSockets, BFF denylist, bulk insert, infer-join, unattributed worker, render-helm, Keycloak policy, chat undo, pre-existing reds, intent | `-s1-{a..f}.md` |
| S2 | P2/P3 batches by area: runtime/AI 26 · devices 11 · infra 20 · ui-v2 6 · api/runtime/tests ≈56 · remaining ≈41 | `-s2-{1..6}.md` |
| S3 | Deploy to kind (pgvector 0.8.7, `--helm api` for TD-0521) and all lanes | `-s3-done.md` |
| S4 | Senior review: 0 P0/P1; patched 2 P2 + 2 P3 | spec Reviewer Log Pass 1 |

## Decisions B needs to make

- **TD-0442:** making `workflow_version_id` NOT NULL breaks the v2 ETL. How should migrated runs be pinned to a version?
- **TD-0260:** a real regression. Run inputs must override the DSL `dynamic_params` (v2 fixed this in `4b49bf85`). Porting the fix changes 2 asserts in `test_recording_fetch`.
- **TD-0218 / TD-0351** (KB): need B.
- **react-router 7:** a breaking upgrade (TD-0566).
- **Extension TypeScript 7.0.2 → 5.9.3:** needed because typescript-eslint 8.71 supports TypeScript < 6.1 only. Accept, or wait for ESLint support.
- **deploy-prod.sh G5:** still deploys the deleted `agentos-ui` chart and never deploys bff or edge-gateway. That deploy order is D's call.

## CI (DevOps)

DevOps has fixed the templates, Vault keys, network and Ingress (`ci-agentos.frt.vn`). What remains: R2-1 to R2-5 in `docs/devops-deployment/ci-v3-bringup-fixes.md` §Round 2.
- **R2-1:** the Ingress for bff and edge-gateway uses the wrong port, so they return 503.
- **R2-2:** 3 `env.ci` MRs !2 pending.
- **R2-3:** BFF OIDC config.
- **R2-4:** `AGENTOS_EDGE_INTERNAL_TOKEN` is required before deploying MR !8.
- **R2-5:** delete the interim Secrets.

Realm `ain-dev` already brokers company SSO through `frt-identity` / `frt-identity-lc`.

## Still open

- **P1 (11):** TD-0623 (teach rule parser), TD-0318 remainder (pod-boot migrate URL plus env), and the External P1 items: secrets on the old cluster, CA for Chromium, GPU for prod.
- **P2 (61) / P3 (44)** are listed in the ledger. Each has its S0 approach and owner.
