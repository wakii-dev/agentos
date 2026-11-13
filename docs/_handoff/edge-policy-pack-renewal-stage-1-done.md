# edge-policy-pack-renewal — Stage 1 done (T-1, T-2, T-3)

> Spec: `docs/specs/edge-policy-pack-renewal.html` · Branch `fix/edge-policy-pack-renewal` · Worktree `tmp/wt-policy-renew` · Not committed.

## Files changed

| File | Change | LOC (budget) |
|---|---|---|
| `services/runtime/devices/policy_renewal.py` | **new**: `RENEW_FRACTION`, `needs_renewal`, `renew_scope`, `fresh_pack` | 171 (500) |
| `services/runtime/devices/policy_pack.py` | new private `_next_version`, `_store_signed` (shared by `publish` and renewal); new `in_force` (the one device → user → tenant walk); `active_pack` now delegates to it | 496 (500) |
| `services/runtime/devices/metrics.py` | `EDGE_POLICY_RENEWED_TOTAL` (`agentos_edge_policy_renewed_total{scope_kind,outcome}`) + `record_policy_renewal` | 62 |
| `services/api/_devices_internal.py` | hello: denylist check first, then `fresh_pack` (only `status='active'`), else `active_pack`; presence: `fresh_pack` when active and the credential is not denylisted | 445 (500) |
| `services/tests/test_de_policy_renewal.py` | **new**: 9 PG tests | 312 (800) |
| spec | only the "Autonomous Decisions" list (AD-1..AD-8) | — |

## Signatures

```python
# services/runtime/devices/policy_renewal.py
RENEW_FRACTION = 0.5
def needs_renewal(pack: dict, *, now: datetime) -> bool
def renew_scope(store, connection, *, tenant_id, scope_kind, scope_ref, now=None) -> dict | None
def fresh_pack(store, connection, *, tenant_id, device_id, user_sub, now=None) -> dict | None
# services/runtime/devices/policy_pack.py
def in_force(store, connection, *, tenant_id, device_id, user_sub=None) -> tuple[str, str, dict | None] | None
def _next_version(store, connection, *, tenant_id, scope_kind, scope_ref) -> int
def _store_signed(store, connection, *, tenant_id, scope_kind, scope_ref, signed, created_by) -> None
```

## How it works

- **Trigger:** `fresh_pack` resolves the in-force scope via `in_force`; if `expires_at - now < policy_ttl_hours() * 0.5` it renews that scope.
- **Lock:** `renew_scope` runs `SELECT pg_advisory_xact_lock(hashtextextended('edge_policy_pack:<tenant>:<kind>:<ref>', 0))` (same form as `recording_live_store.py`), re-reads the active row with `scope_pack` under the lock and renews only if it is still stale. A caller that loses the race returns the winner's pack. The lock is held until the caller's transaction ends.
- **Renewal body:** the active pack copied unchanged except `policy_version` (`_next_version` = MAX+1, retired rows included), `issued_at`, `expires_at` (now + current TTL), then `policy_pack.sign_pack`, then `_store_signed(..., created_by='renewal')`, which retires the old row and inserts the new one.
- **Isolation (R-5):** `fresh_pack` wraps `renew_scope` in `connection.transaction()`, a SAVEPOINT inside the route's open transaction. It catches `RuntimeError` (signing: `DeviceCredentialError`, `EdgeConfigError`, `DevicePolicyError`), `ValueError` and `psycopg.Error`. On a catch: metric `outcome="error"`, `logger.warning(..., exc_info=True)`, and the current pack is returned. The caller's transaction stays usable (the test checks this).
- **Boundary:** both JSON responses keep the same keys; only `policy_version` and the pack contents change. No changes to gateway, Cowork, contracts or DB schema. No new env var, flag or endpoint. `publish` writes the same row as before (`created_by='server'` is now passed as a parameter).

## Tests: exit-gate run (PG 5434, mutex held)

```
pytest test_de_policy_renewal.py test_de_enrolment.py test_de_grants.py test_de_gateway_contract.py test_de_channel_seq.py test_device_site_grants.py -q
154 passed, 15 warnings in 17.45s
```
New file alone: `9 passed, 3 warnings in 11.17s`.
`ruff check` on the 5 changed .py files: `All checks passed!`

Coverage: R-1 time advance (0.4 → same version, 0.6 and 10×TTL → v+1, v+2, `verify_pack` True, expires > now) · R-2 canonical_json is equal with the 4 fields removed (folder grant + read_origins + write_effects=grant) · R-3 8 threads, each with its own psycopg connection and a shared barrier → exactly v+1, one active row, every caller gets v+1 · R-4 retired → None and no row; revoked and denylisted machines through the real hello + presence routes → no new row · R-5 `sign_pack` raises → current pack returned, error metric +1, no row · R-6 renewed counter · presence/hello routes return the renewed version (aged row, real clock) · hello renews a pack that expired 48 h ago.

## Red-on-revert

- `fresh_pack` returning `active_pack(...)` unchanged: **7 failed, 2 passed**. The 2 that still pass are the R-4 tests, which by design assert that no renewal happens. After restoring the code, all passed.
- Advisory lock removed: `test_r3_concurrent_hand_outs_renew_exactly_once` **failed 3/3 runs**. After restoring the lock, it passed.

## Decisions made autonomously

AD-1..AD-8 in the spec. The ones worth review: `in_force` was extracted so the scope-precedence logic exists only once; the SAVEPOINT lives in `fresh_pack` rather than in the route; presence also checks the denylist before renewing (R-4); an unreadable `expires_at` is treated as stale.

## Open concerns for T-4/T-5

- `policy_pack.py` is now 496/500 lines. Any further growth needs a split.
- The advisory lock is held until the route transaction commits. Normally that is milliseconds (`seq_marks` after hello), so this is not a concern.
- `renewed` is counted before the outer commit. If that commit fails, the metric over-counts by one. This is acceptable.
- Not checked: E2E on kind (T-4), and `/metrics` exposing the series on the deployed api.
