# MR !405 + !406 — Review Follow-up Handoff

> **Status:** CHANGES REQUESTED on both MRs  
> **Prepared:** 2026-08-06  
> **Reviewer:** KhoiPD · `KhoiPD@fpt.com`  
> **Target branch at review time:** `ci`  
> **Purpose:** continue fixes without repeating the investigation; preserve fail-closed session governance across credential, remediation, API, DB, and UI boundaries.

## 0. Resume here

Do **not** trust the commit hashes below after the author pushes again. At the start of the next pass:

1. Fetch each GitLab merge ref into a review-only ref; do not checkout over a dirty workspace.
2. Record the new base/head and inspect only the delta from the reviewed head.
3. Read the source spec before editing:
   - MR !405: `docs/specs/session-liveness-pattern-optional-differential.html`
   - MR !406: `docs/specs/session-rebind-ttl-decouple.html`
4. Fix in this order:
   1. MR !405 credential-generation write-back races.
   2. Merge/rebase MR !405 into `ci`.
   3. Rebase MR !406 so destination validation can use the same `credential_generation` contract.
   4. MR !406 legacy lifecycle + destination TOCTOU + canonical TTL semantics/UI copy.
5. Run all verification gates in §8, then repeat senior review. Do not approve either MR while a finding below remains.

## 1. Reviewed revisions and verdicts

| MR | Reviewed base | Reviewed head | Scope | Verdict |
|---|---|---|---|---|
| !405 | `42ce733a6872` | `c8f7dae9b63a` | 31 files, +1782/-180 | **CHANGES REQUESTED** — 1×P1, 1×P2 remain |
| !406 | `42ce733a6872` | `ed58ff7bebb3` | 10 files, +483/-107 | **CHANGES REQUESTED** — 2×P1, 2×P2 remain |

No P0 was found. No source branch, GitLab comment, commit, or application file was modified during review. Validation ran in detached temporary worktrees against local kind PostgreSQL.

## 2. Architecture / governance framing

### Harness mapping

- **MR !405:** Validation + Context. Session liveness must be proved against the exact credential generation and exact effective target. No old observation may convict or acquit a replacement credential.
- **MR !406:** Governance + Validation + Orchestration. A remediation is an immutable server-side authority snapshot; apply must re-prove caller authority, destination authority, destination liveness/version, source-target integrity, and one-time consumption.

### Non-negotiable invariants

1. **Fail closed:** only a current credential with current evidence may become ALIVE; uncertainty blocks without mutating a newer credential.
2. **Generation consistency:** every probe-derived write-back that changes durable session truth must be conditional on the credential generation observed at probe start.
3. **No stale destination proof:** owner/tenant/portal/liveness checked before a long probe must be re-checked under lock before remediation mutation.
4. **Unconsumed remediation remains repairable:** removing TTL means wall clock is no longer authorization. Existing rows created by the old clock-based sweep need a compatibility bridge.
5. **One source of truth:** API, domain model, tests, and UI copy must all agree that `expires_at` is audit metadata, not a repair deadline.
6. **One-time replay protection remains:** an applied remediation must never apply twice.
7. Both changes affect session governance and are **L3**: Responsible AI human approval is required before merge.

---

# Part A — MR !405

## 3. What the latest MR !405 update fixed correctly

The follow-up commit `c8f7dae9` correctly closed the two earlier P1 blockers:

### 3.1 Auth-gate cache is now target-bound

- Migration adds `sessions.observed_auth_gate_target`.
- `AuthGateCache.fresh_side(now, current_target)` requires exact target equality.
- A legacy/NULL cache target is a miss.
- A target mismatch opens the anonymous context again and rewrites the cache for the current target.
- Regression test covers target A cached as `auth`, target B live as public/non-auth, and verifies B is `NOT_AUTH_GATED`, never false-ALIVE.

Relevant files:

- `services/runtime/migrations/sessions_observed_auth_gate.py`
- `services/runtime/session_probe_differential.py`
- `services/runtime/session_vault_probe.py`
- `services/runtime/session_vault_metadata.py`
- `services/tests/test_session_probe_differential.py`

### 3.2 Frozen contract tests were updated

Both previous deterministic CI failures are fixed:

- `test_session_vault_characterization.py` now includes `record_auth_gate` and `mark_probe_alive` signatures.
- `test_session_vault_surface_characterization.py` now includes `policy_state` in the exact list projection.

### 3.3 ALIVE write-back has a generation CAS

- Migration adds `sessions.credential_generation BIGINT NOT NULL DEFAULT 0`.
- `SessionVault.put()` bumps the generation on credential replacement.
- `ProbeContext` reads the generation.
- The browser probe passes the generation observed at start to `_finish()`.
- `mark_probe_alive(..., expected_generation=N)` updates only when the row is still generation N.

This closes the old-probe-ALIVE-after-recapture race, but only for the ALIVE branch. The two remaining findings are below.

## 4. Remaining MR !405 findings

### 405-F1 — [P1] A stale DEAD probe can expire a newer credential

**Files / boundaries**

- `services/runtime/session_outcome.py` — `_finish()`
- `services/runtime/session_vault_metadata.py` — `mark_expired()`
- Every metadata/browser path calling `_finish()`

**Current behavior**

`credential_generation` is passed to `_finish()`, but only the ALIVE branch uses it. The DEAD branch still calls:

```python
vault.mark_expired(outcome.session_key, tenant_id=tenant_id)
```

`mark_expired()` updates by key/tenant/revoked only; it has no generation predicate.

**Failing interleaving**

1. Probe starts on credential generation N.
2. User re-captures successfully; `put()` stores generation N+1.
3. Old probe N finishes as `AUTH_REQUIRED`/DEAD.
4. `_finish()` unconditionally marks the row expired.
5. Fresh credential N+1 is refused by metadata without being probed.

**Concrete evidence**

A temporary real-PostgreSQL regression test on head `c8f7dae9` produced:

```text
AssertionError: assert 'expired' != 'expired'
```

The test recaptured generation 1, then completed a DEAD outcome carrying expected generation 0. The new row became `expired`.

**Required fix**

1. Add `expected_generation: int | None = None` to `mark_expired()` or introduce a dedicated generation-conditional method.
2. Build parameterized fixed-literal clauses as done by `mark_probe_alive()`:

```sql
UPDATE sessions
SET status='expired', expires_at=NOW()
WHERE key=%s
  AND tenant_id=%s
  AND revoked=FALSE
  AND credential_generation=%s
```

3. Pass the generation observed in `ProbeContext` through every context-derived `_finish()` call:
   - browser-derived DEAD;
   - metadata-derived EXPIRED/DEAD;
   - batch path and single-key path.
4. A context-read failure/UNKNOWN must remain no-write.
5. Preserve REVOKED behavior: `_finish()` currently avoids redundant `mark_expired` for `REVOKED`; do not weaken it.

**Tests to add**

- Browser probe N → recapture N+1 → old probe DEAD → row N+1 remains active/captured.
- Metadata path reads expired generation N → recapture N+1 before `_finish` → N+1 remains active.
- Current-generation DEAD still expires normally.
- Mismatched-generation update changes zero rows and does not raise.

### 405-F2 — [P2] Credential replacement and old ALIVE-proof invalidation are not atomic

**Files / boundaries**

- `services/runtime/session_vault.py` — `SessionVault.put()`
- `services/runtime/session_vault_metadata.py` — `_write_meta()`
- Capture lanes in `services/api/routes_sessions.py` and `routes_sessions_ws.py`

**Current behavior**

`put()` replaces `encrypted`, sets the session active, bumps `credential_generation`, and commits. `last_probe_alive_at` is cleared only later by `_write_meta()` using another connection/transaction.

A read or process crash between these commits exposes the replacement credential with the previous credential's ALIVE proof, so `list_sessions()` can derive `policy_state='ready'` indefinitely.

**Concrete evidence**

A temporary real-PostgreSQL test performed:

1. `mark_probe_alive()` on generation 0;
2. `vault.put()` replacement credential (generation 1);
3. no `_write_meta()` call, simulating a crash window.

Result:

```text
AssertionError: assert 'ready' == 'verifiable'
```

**Required fix**

Clear credential-bound proof in the same SQL statement that replaces the credential:

```sql
... ON CONFLICT (key) DO UPDATE SET
    encrypted=EXCLUDED.encrypted,
    ...,
    credential_generation=COALESCE(sessions.credential_generation, 0) + 1,
    last_probe_alive_at=NULL
```

Keep `_write_meta()`'s clear as an idempotent defense-in-depth operation.

Do **not** blindly clear `observed_auth_gate`: it is target-bound, not credential-bound. Exact target matching already makes it safe; clear it only if design explicitly changes that invariant.

**Test to add**

- Stamp ALIVE → call real `vault.put()` only → assert generation incremented and `last_probe_alive_at IS NULL` immediately, before metadata persistence.

## 5. MR !405 completion checklist

- [ ] 405-F1 generation-guards every DEAD/status write-back.
- [ ] 405-F2 clears `last_probe_alive_at` atomically in `put()`.
- [ ] Target-bound cache behavior remains unchanged and green.
- [ ] Pattern-null navigable session still reaches tier 4; no `INVALID_POLICY` regression.
- [ ] Changed backend tests and both frozen characterization suites pass.
- [ ] UI three-state readiness tests pass.
- [ ] Re-run independent review with zero P0–P3 findings.

---

# Part B — MR !406

## 6. What MR !406 does correctly

For descriptors still in `state='pending'`, the core TTL removal works:

- `pending_id_for_session()` no longer filters `expires_at`.
- GET no longer sweeps overdue pending rows to `expired`.
- Apply no longer checks wall-clock expiry.
- Role, tenant, owner/admin, same-portal destination, and destination-liveness checks remain.
- Apply still re-locks the descriptor and source targets.
- `mark_applied` still uses a one-time state guard.
- Notify-only UI no longer auto-navigates after a 10–20 second verification completes.

These positive paths are covered by real PostgreSQL and Vitest suites. They do not close the findings below.

## 7. Remaining MR !406 findings

### 406-F1 — [P1] Destination authority/liveness is TOCTOU-stale before mutation

**Files / boundaries**

- `services/api/_session_remediation_apply.py`
- Destination session row in `sessions`
- MR !405 `credential_generation` contract (after rebase)

**Current sequence**

1. Phase 1 reads destination owner/portal.
2. Phase 2 performs a potentially 25-second liveness probe outside locks.
3. Phase 3 re-locks only the remediation descriptor and source targets.
4. Phase 3 does **not** re-read/lock the destination session before repointing and consuming.

During phase 2, another request can transfer ownership, revoke, recapture, or change the destination portal. Apply still moves every recording/workflow/agent target to that changed destination.

**Concrete evidence**

A temporary real-PostgreSQL test changed the destination to another owner and set `revoked=TRUE/status='revoked'` immediately after the liveness seam. Apply still returned:

```text
HTTP 200
state=applied
updated={recordings:1, workflow_bindings:2, agent_bindings:1}
```

**Required fix**

Prefer rebasing !406 after !405 so one version contract is shared.

1. Before probe, snapshot destination authority:
   - key + tenant;
   - actor/owner;
   - source system/portal;
   - revoked/status/expiry state;
   - `credential_generation`.
2. Run the liveness probe.
3. In phase 3, lock the destination row (`SELECT ... FOR UPDATE`) and re-check all fields above.
4. Require unchanged `credential_generation`; a recapture during probe must force retry/re-probe.
5. If ownership/portal/status/generation changed, abort before any target mutation with a typed conflict/not-ready response.
6. Keep descriptor/source-target integrity checks and one-time consumption in the same transaction.

**Tests to add**

- Transfer destination owner during probe → 403/typed conflict, zero targets moved.
- Revoke destination during probe → `SESSION_NOT_READY`, zero targets moved.
- Recapture destination during probe (generation increments) → retry required, zero targets moved.
- Change destination portal during probe → `SOURCE_SYSTEM_MISMATCH`, zero targets moved.
- Unchanged destination → successful atomic apply.

### 406-F2 — [P1] Legacy durable `expired` remediation remains an unreachable/lossy repair path

**Files / boundaries**

- `services/runtime/session_remediation_store.py` — lookup only `state='pending'`
- `services/api/_session_remediation_apply.py` — explicit 410 for `EXPIRED`
- `services/runtime/session_remediation_targets.py` — direct-agent unbind deletes source rows
- `services/ui/src/pages-next/useSessionsPage.ts` — revoked rows hidden
- `services/ui/src/components/composite/SessionOutcomesBanner.tsx` — null-id fallback

**Contract contradiction**

The spec says an unconsumed remediation remains repairable regardless of age, but rows already changed to durable `state='expired'` by the old sweep are still:

- excluded from run-refusal remediation lookup;
- returned as `remediation_id=null`;
- rejected by apply with 410;
- unreachable from the Sessions list because revoked rows are hidden.

This is existing production state, not a hypothetical future state.

**Why “revoke again” is not a safe recovery**

An explicit second revoke can mint a new ID, but it cannot reliably reconstruct the immutable original snapshot. The first revoke deletes direct-agent bindings in `unbind_all()`.

A temporary real-PostgreSQL comparison did:

1. create a complete four-shape remediation;
2. force its state to `expired`;
3. revoke the same session again;
4. compare old and new `binding_targets`.

Result:

```text
AssertionError: new binding_targets != original binding_targets
```

The repeated snapshot is lossy; direct-agent delegation fields can be gone permanently. Therefore the original immutable expired snapshot must be bridged, not discarded.

**Preferred fix**

Add an idempotent legacy reconciliation/migration:

- For an expired-but-unapplied descriptor with no competing pending descriptor for the same `(tenant_id, source_session_key)`, restore it to `pending`.
- Handle duplicates deterministically; do not violate `uq_session_remediations_pending`.
- Preserve the original immutable target payload/hash/counts.
- Keep `applied` terminal and replay-safe.

**Alternative**

Allow one-time apply directly from legacy `expired` under the same five gates, then atomically transition it to `applied`. If this option is chosen, update all of:

- run lookup (`pending` or legacy-unconsumed `expired`);
- `assert_consumable`;
- `mark_applied` CAS;
- FE state handling;
- tests and error contract.

Do not merely mint a new descriptor from current rows; that loses snapshot data.

**Required E2E contract test**

Start from a real pre-existing expired descriptor containing every target variant:

1. run refusal includes its opaque remediation id;
2. panel loads;
3. valid current destination passes all authority/liveness checks;
4. apply restores every original target exactly once;
5. second apply is rejected as already applied.

### 406-F3 — [P2] Canonical domain semantics still enforce the removed TTL

**Files**

- `services/runtime/session_remediation.py`
- `services/tests/test_session_remediation_model.py`
- `services/runtime/session_remediation_store.py` (`expire_if_overdue` remains exported)

`SessionRemediation.is_consumable()` still returns:

```python
state is PENDING and not is_expired(now)
```

The API now consumes the same overdue pending descriptor. The domain producer and API consumer therefore disagree on the meaning of “consumable,” and model tests still freeze the obsolete clock-based rule.

**Required fix**

- Make canonical consumability state/lifecycle-based, not wall-clock-based.
- Retain `expires_at` only as explicitly named audit/forensic metadata.
- Update model docs and tests.
- Remove/deprecate `expire_if_overdue` from the public runtime surface, or make its non-authoritative housekeeping purpose impossible to confuse with request-path policy.
- Ensure no future caller can reintroduce TTL by choosing the domain helper instead of the route helper.

### 406-F4 — [P2] UI still says the audit timestamp is a validity deadline

**Files**

- `services/ui/src/pages-next/sessions/RemediationPanel.tsx`
- `services/ui/src/i18n/en.json`
- `services/ui/src/i18n/vi.json`

The panel still interpolates `expires_at` into:

```text
Portal: {system} · valid until {expires}
Cổng: {system} · còn hiệu lực đến {expires}
```

For the exact fixed scenario—an 18-hour-overdue pending descriptor—the UI says it is no longer valid while the Apply button and server correctly allow it.

**Required fix**

- Remove the timestamp from end-user validity copy, or relabel it unambiguously as historical/audit metadata that does not expire.
- Prefer showing `created_at` if a user-facing timestamp is needed.
- Add vi/en UI tests with a past `expires_at`; neither rendered string may imply expiry or invalidity.

### 406-F5 — [P2] R-6 null-id fallback is navigation, not a proven create+bind flow

`SessionOutcomesBanner` changes descriptor-less `rebind` from a hidden-row highlight to generic `/sessions`. This removes one dead link, but it does not itself open capture or reconstruct/bind the immutable target set.

Once 406-F2 bridges legacy expired rows, this fallback should be rare. Still, either:

- implement the create/bind behavior promised by R-6 with durable server context; or
- narrow the spec and UI copy to the actual generic Sessions fallback.

A test that only asserts `navigate('/sessions')` does not prove “capture + bind works.”

## 8. Verification gates

### 8.1 Environment

Use the repo's PostgreSQL-only harness. Export a local test DSN without committing credentials:

```bash
export AGENTOPS_TEST_PG_URL='<postgresql test DSN via local kind port-forward>'
```

Do not use SQLite. Do not run E2E through standalone uvicorn.

### 8.2 MR !405 targeted backend

```bash
.venv/bin/python -m pytest -q \
  services/tests/test_session_probe_differential.py \
  services/tests/test_session_probe_outcome.py \
  services/tests/test_session_badge_and_infra_signal.py \
  services/tests/test_session_vault_characterization.py \
  services/tests/test_session_vault_surface_characterization.py \
  services/tests/test_migration_registry_split.py
```

Add and run the two new race files/cases required by 405-F1/F2. Do not accept tests that only call `_write_meta()` directly; at least one must exercise real `vault.put()`.

### 8.3 MR !405 frontend/static

```bash
cd services/ui
npx vitest run src/__tests__/SessionPolicyReadiness.test.tsx
npx tsc --noEmit --pretty false
npx eslint \
  src/__tests__/SessionPolicyReadiness.test.tsx \
  src/lib/sessionStatus.ts \
  src/pages-next/SessionsModel.ts \
  src/pages-next/sessions/useSessionProbe.ts \
  src/types/api.ts \
  --max-warnings=0
```

Run Ruff on every changed Python file and `git diff --check`.

### 8.4 MR !406 backend

```bash
.venv/bin/python -m pytest -q \
  services/tests/test_session_remediation_routes_pg.py \
  services/tests/test_session_remediation_model.py \
  services/tests/test_session_contract_ui_parity.py
```

Required new cases:

- destination owner/revoked/portal/generation changed between probe and phase 3;
- legacy expired full-target restore + one-time replay;
- overdue pending remains usable;
- cross-tenant/non-owner remains 404/403 with zero side effects;
- destination dead remains blocked;
- portal mismatch remains blocked.

### 8.5 MR !406 frontend/static

```bash
cd services/ui
npx vitest run \
  src/__tests__/SessionOutcomesBanner.test.tsx \
  src/__tests__/Sessions.remediation.test.tsx
npx tsc --noEmit --pretty false
npx eslint \
  src/components/composite/SessionOutcomesBanner.tsx \
  src/pages-next/sessions/useSessionRemediation.ts \
  src/__tests__/SessionOutcomesBanner.test.tsx \
  src/__tests__/Sessions.remediation.test.tsx \
  --max-warnings=0
```

Add a UI assertion that a past audit timestamp is not rendered as “valid until” / “còn hiệu lực đến.”

### 8.6 Full CI compatibility

Before approval, run the mandatory broad backend lane locally or verify it green in CI:

```bash
.venv/bin/python -m pytest services/tests -k 'not integration' \
  --maxfail=5 -q
```

Also run:

```bash
.venv/bin/ruff check services/
git diff --check <target>...HEAD
```

### 8.7 Kind E2E — mandatory after code changes

Redeploy first; pods otherwise run stale images:

```bash
./scripts/deploy-fast.sh api ui
```

Exercise through `https://agentops.test` ingress, never standalone uvicorn/port-forward HTTP.

**MR !405 E2E scenarios**

- Pattern-null valid session → tier-4 ALIVE → ready badge.
- Re-capture while old probe is in flight → old ALIVE and old DEAD outcomes cannot mutate the replacement credential.
- Target change invalidates auth-gate cache and runs a fresh anonymous comparison.

**MR !406 E2E scenarios**

- Overdue pending remediation → run refusal contains id → capture destination → apply → verify; no auto-navigation.
- Legacy expired remediation fixture → same complete repair path, preserving all targets.
- Mutate/revoke/recapture destination during probe → apply blocks and moves zero targets.
- Re-apply consumed remediation → typed already-applied conflict.
- UI never describes audit `expires_at` as a deadline.

After any temporary auth override, remove it immediately. `AGENTOPS_DEV_AUTH=1` must not remain in a mergeable state.

## 9. Evidence from the review session

| Area | Result |
|---|---|
| MR !405 focused backend on real PG | **211 passed** |
| MR !405 readiness UI | **15 passed** |
| MR !405 static | Ruff, ESLint, TypeScript, diff-check passed |
| MR !405 custom race: old DEAD vs new credential | **FAILED as expected** — new credential became expired |
| MR !405 custom race: `put()` vs old ALIVE proof | **FAILED as expected** — replacement stayed ready |
| MR !406 backend remediation/model/contract on real PG | **190 passed** |
| MR !406 UI remediation/banner | **38 passed** |
| MR !406 static | Ruff, ESLint, TypeScript, diff-check passed |
| MR !406 custom race: destination changes after probe | **FAILED as expected** — apply still returned 200 and moved all targets |
| MR !406 custom legacy target comparison | **FAILED as expected** — repeated revoke produced a different/lossy target set |
| Independent senior audits | Confirmed all P1/P2 findings above; no P0 |

The temporary reproducer files were deleted after execution. The review did not independently rerun full browser E2E; the MR specs contain author-provided E2E claims, but those claims do not cover the failing race/legacy scenarios above.

## 10. Definition of done

Neither MR is ready until all items below are true:

### MR !405

- [ ] Old-generation ALIVE cannot stamp a replacement credential.
- [ ] Old-generation DEAD cannot expire a replacement credential.
- [ ] Credential replacement atomically clears old `last_probe_alive_at`.
- [ ] Target-bound cache still misses on target changes.
- [ ] Full focused + broad suites pass.

### MR !406

- [ ] Destination authority/status/portal/generation are re-proved under lock after liveness and before mutation.
- [ ] Legacy expired-but-unapplied descriptors have a lossless path using the original immutable snapshot.
- [ ] One-time replay guard remains effective for both normal and legacy paths.
- [ ] Domain model, store, API, tests, and UI agree: TTL is not consumability authority.
- [ ] UI no longer presents `expires_at` as a deadline.
- [ ] Full PG, UI, static, and kind E2E gates pass.

### Workflow gates

- [ ] Senior review loop exits with zero actionable P0–P3 findings.
- [ ] Boundary-shape trace covers DB → runtime → API → UI for each new/changed field and state.
- [ ] RAI checklist / L3 human approval completed.
- [ ] Security scan is CLEAN before every commit/push; do not bypass hooks.

## 11. Suggested next-review prompt

```text
Re-review MR !405 and !406 after the follow-up push.

MR !405:
- Verify every probe-derived durable write-back is credential-generation conditional.
- Reproduce old DEAD vs recaptured credential and put/crash proof invalidation.
- Verify target-bound auth cache and frozen contracts remain green.

MR !406:
- Verify destination authority + liveness version are re-checked under lock after probe.
- Verify legacy expired remediation restores the ORIGINAL immutable target set losslessly.
- Verify one-time replay remains blocked.
- Verify domain/API/UI all treat expires_at as audit-only, not a deadline.

Use real PostgreSQL. Read both specs first. Run targeted tests, broad tests, static checks,
then kind E2E through ingress. Report findings [P0]–[P3] and do not approve with any
remaining actionable finding.
```
