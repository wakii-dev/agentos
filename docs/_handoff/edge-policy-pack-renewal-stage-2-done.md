# edge-policy-pack-renewal — stage 2 done (E2E kind, T-4)

> Reads: `edge-policy-pack-renewal-stage-1-done.md`. Cluster `kind-agentos`, ingress `https://agentos.test:8443`.

## Deploy
- `./scripts/deploy-fast.sh api` from `tmp/wt-policy-renew` → pod `agentos-api` Running. `policy_renewal.RENEW_FRACTION == 0.5` imported in the pod. `/api/healthz` 200.

## Renewal E2E (simulated machine via `scripts/e2e/device_e2e_lib.Machine`, real ingress + gateway)
Script: the session scratchpad (`e2e_policy_renewal.py`, not committed; a one-off probe). Steps: link a machine → hello v1 → DB kind `jsonb_set(expires_at, '2026-01-01')` on the active device pack → wait for a frame.

| Check | Result |
|---|---|
| hello carries a signed pack the host holds | PASS v=1 |
| gateway pushes `policy_pack` without reconnect | PASS v1 → v2 in 2.8 s |
| new pack verifies with the key pinned at enrolment, expires ≈ now + 24 h | PASS |
| DB: one active row, version+1, `created_by='renewal'` | PASS |
| no further renewal within the window (~3 beats) | PASS |
| reconnect: hello carries v2 | PASS |

7/7 (run twice, both 7/7). Machine revoked at the end.

## Metric
In-pod `GET :8000/metrics`: `agentos_edge_policy_renewed_total{outcome="renewed",scope_kind="device"} 1.0`; log `policy pack renewed scope=device/<id> version=1->2`.
(`/api/metrics` through the ingress answers 403 — blocked by design.)

## Regression lanes
- `device1` PASS 48/48 · `device_recon` PASS 25/25 · `device2` PASS 84/84 (after `npm ci` in `services/ui-v2` + `apps/cowork-extension`; the first attempt stopped before running because `@playwright/test` was missing in the worktree).

## Tests (orchestrator rerun)
- Gate set (6 files): 154 passed.
- `-k "device or edge or policy or de_"`: 7 failed, 1 error — 6 identical on clean `origin/ci`; `test_approval_amendments::test_choices_are_loaded_…` passes alone (xdist flake, TD-2237 family); `test_s2c_generator` errors only where the local use-case workbooks exist (skipped on a fresh `ci` worktree), untouched by this branch.

## After senior review Pass 2 (2 P1 patched: publish/revoke race → shared `_lock_scope`)
- PG device set (7 files incl. `test_device_write_approvals.py`): **193 passed**; ruff clean; `policy_pack.py` 499/500.
- Redeployed kind `api`; renewal E2E **7/7** again (v1 → v2 in 2.8 s); `device1` 48/48 · `device2` 84/84 · `device_recon` 25/25.
- Ledger: TD-2264 (incident, Done) · TD-2265 (key rotation, OQ-3) · TD-2266 (updater error detail, OQ-4) · TD-2267 (policy_pack.py size) · TD-2268/TD-2269 (review P3).
- Remaining: T-5 commit + MR (waiting for B), T-6 CI check after deploy.
