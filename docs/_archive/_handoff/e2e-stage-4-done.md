# E2E Stage 4 Done — CI Integration + Smoke + Performance

> Completed: 2026-05-23

## Files created/modified

- `.gitlab-ci.yml` — added `e2e` stage + 3 jobs (e2e-smoke, e2e-full, perf-gate)
- `services/ui/e2e/smoke/all-screens.spec.ts` — 9 routes + health + API reachability
- `services/ui/e2e/helpers/wait-for-run.ts` — poll helper
- `services/ui/e2e/helpers/test-data.ts` — uniqueName(), testCsvBuffer()
- `services/ui/e2e/helpers/index.ts` — barrel export
- `scripts/load-test/k6-ci-gate.js` — CI gate with thresholds (p95<500ms, error<1%)

## CI pipeline structure
```
stages: [test, e2e, deploy]

e2e-smoke: every MR + default branch → auth-setup + smoke + contracts
e2e-full: schedule + tag → parallel:4 with --shard
perf-gate: schedule + tag → k6 thresholds
```
