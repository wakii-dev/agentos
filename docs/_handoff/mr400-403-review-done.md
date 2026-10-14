# Review batch !400–!403 — DONE

> Four MRs from @110199 reviewed, patched and merged to `ci` on 2026-07-30/31.
> Three are deployed; **!403 is merged but NOT deployed** — see §6, its migration is not additive.
> Reviewer: KhoiPD. Related earlier work in the same area: MR !399 (`docs/_handoff/` n/a — see §7).

## 1. Verdicts

| MR | Title | Verdict | Merge commit |
|----|-------|---------|--------------|
| !400 | pre-commit venv on Windows + `.gitignore` secret coverage + TD-0057/0060/0074 | APPROVE + 1 nit fixed | `fde90a46` |
| !401 | session-probe tier-4 differential (auth-delta oracle) | **CHANGES** — 2×P1, 1×P2 fixed | `d1612e0b` |
| !402 | PG-only harness for activate + intake dry-run (TD-0038/0039/0087) | APPROVE, no changes | `b48a8b9b` |
| !403 | portal-catalog self-service on `/sessions` | **CHANGES** — 1×P1, 1×P2, 1×P3 fixed | `c81495d0` |

All four claims in !400's TECHDEBT status updates were verified against the code, not taken
on trust: `git ls-files` → 0 files caught by the new ignore patterns; TD-0057's assertion is
already `re.fullmatch(r"E-Invoice · \d{2}/\d{2} \d{2}:\d{2}")`; TD-0060's test doubles already
absorb `success_pattern` via `**kw`.

## 2. !401 — findings + fixes (`3e21b832`)

The design is sound (fail-closed, ALIVE only on a real contrast, genuinely clean anonymous
context). Three things around it were not.

| Sev | Finding | Fix |
|-----|---------|-----|
| **P1** | `_anonymous_auth_outcome` minted its **own** `ProbeBudget`, removing the single `PROBE_OUTER_TIMEOUT_MS` (25 s) ceiling on a probe → worst case 50 s. `probe_session_outcomes` walks keys **sequentially**, and the FKE load balancer cuts at **~50 s** (`docs/devops-deployment/ci-analyze-50s-lb-timeout-handoff.md` — a measured incident). A 2-session gate could return an opaque 499 in place of the clean 409 this tier exists to produce. | Share the caller's budget; decline the fallback when less than `POOL_ACQUIRE_TIMEOUT_MS + SETTLE_MIN_MS` remains. |
| **P2** | `session_side` came from a raw `is_auth_context(last_url)`, bypassing `SettleMachine._dead_verdict`'s deliberate `not target_is_auth_shape` guard. When the target IS the login page — the **common** shape, since `session_identity` falls back to `portal_catalog.login_url` and e.g. alepay's is `…/login` — both sides read `auth` and a **healthy** session was typed `AUTH_REQUIRED`, telling the owner to re-login for nothing. | Skip the fallback entirely for login-shaped targets; keep the honest cap-exhausted unknown. |
| **P1** | The branch **shipped 2 red tests**: `test_closed_enum_values` and the reason→action table were never extended for `NOT_AUTH_GATED` / `AUTH_DELTA`. Found by running them, not by reading the diff. | Extended all four frozen tables (`ProbeReason`, `EvidenceKind`, `_EXPECTED`, `_EVIDENCE`). |

+2 tests pinning the two declines. **315 green.**

## 3. !403 — findings + fixes (`9446c099`, `2f414b51`)

| Sev | Finding | Fix |
|-----|---------|-----|
| **P1** | The endpoint serves two paths and only add-new is insert-only. Sending `source_system` takes the legacy upsert, whose `ON CONFLICT DO UPDATE` rewrites `login_url` (the probe TARGET) and `success_pattern` (the ALIVE oracle). `validate_success_pattern` only checks the regex **compiles**, so `"."` is legal and matches every URL — one unprivileged POST would make every session on that portal read alive regardless of its real state, turning the fail-closed run gate **fail-OPEN**. The MR added a role knob and defaulted it to *allow*, against CLAUDE.md §4.1 ("auth default → deny", "config default → fail-safe"). | Gate **only** the edit-by-slug path on `portal_catalog.admin`, through the one `authorize()` evaluator. Add-new stays open — the feature is untouched. |
| **P2** (TD-0140) | `portal_catalog` had no tenant column — the last shared-by-accident table on the session path. Harmless while it held five uneditable seed rows; a cross-tenant control channel the moment users can write it. Host de-duplication was global too, so one tenant claiming a host would **refuse** another tenant's registration of it. | Owner decision 2026-07-31: **one copy per tenant**. New migration `portal_catalog_tenant.py`; PK `(source_system)` → `(tenant_id, source_system)`. |
| **P3** | A slug collision between two **different** hosts reported "already registered" and dead-ended the user, whose host was in fact still unregistered. | Retry once with the hashed slug; the "already registered" message is now reserved for a genuine same-host race. |
| — | The branch shipped a frozen-surface guard that never learned about its own new `insert_portal`. | Updated. |

### 3.1 Blast radius of the tenant change

| Layer | Change |
|---|---|
| Schema | `tenant_id` added; PK widened; fan-out across `tenants` ∪ `DISTINCT sessions.tenant_id` ∪ `__legacy__` |
| Vault | all 5 accessors take `tenant_id` **required, no default** — a forgotten argument must fail at the call site, not silently widen the scope back |
| Liveness joins | `session_vault_probe.probe_context`, `session_vault_metadata.list_sessions`, `migrations/sessions_policy_backfill` |
| Operator tooling | `scripts/diagnose_session_policy.py` (2 joins) |
| Call-sites | 12, across api routes + runtime + the chat/analysis path |

+3 tests: a normal user cannot overwrite `report_frt`; add-new is still open to them; a portal
registered by one tenant is invisible to the other **and** does not block the other from
registering the same host.

## 4. Self-inflicted defects during the fix — found by machine, not by eye

Recorded because every one of them was invisible in review and only a run caught it.

| # | Defect | Caught by |
|---|--------|-----------|
| 1 | Migration fanned out **before** widening the PK → the second tenant's copy violated the still-active `(source_system)` key | PG test run |
| 2 | `cur.fetchone()[0]` under a `dict_row` connection → `KeyError: 0` (the repo has hit this before; migrations run under **both** factories) | PG test run |
| 3 | `tid` referenced inside a module-level helper that has no request scope | **ruff** (F821) |
| 4 | New DDL step appended after `session_remediations`, which `test_session_remediations_migration_pg` deliberately pins as the **last** DDL step | broad sweep |
| 5 | `scripts/diagnose_session_policy.py` still joined on `source_system` alone — the **pre-deploy census** would have read another tenant's policy | broad sweep |
| 6 | Two `base_schema` structural guards required the literal string `ON CONFLICT`, which is no longer expressible for these seeds | broad sweep |

On (6): `ON CONFLICT` may only name a real unique constraint. After the PK widened, naming
`source_system` alone fails at **every** boot with *"no unique or exclusion constraint matching
the ON CONFLICT specification"*. The seeds moved to `WHERE NOT EXISTS`, and the guards now
assert the **property** they exist for — a re-run is a no-op — instead of the mechanism.

Sweep history: **23 red → 2 red → 0**.

## 5. Verification

```
2336 passed, 23 skipped, 0 failed
  (session · portal · probe · vault · recording · teams · intake · migration · diagnose)
ruff clean over services/ + the touched script
§6 secret/PII scan: 0 hits across 5 categories, run per commit
pre-commit gate: secret scan CLEAN · code-health ALL CLEAN · error-contract OK
```

Local PG harness only (kind `ho-agentops`, port-forward :5433). **No test was ever pointed at
the CI database.**

## 6. Deploy state — !403 is the one that still needs care

| Service | Image | Carries |
|---------|-------|---------|
| api | `ci-15515` | !399 + !401 |
| worker | `ci-15514` | !399 + !401 |
| ui | `ci-14752` | unchanged; !403 touches FE but only adds the add-portal form |
| browser-worker | `ci-10122` | untouched by design — it execs `playwright run-server`, the TLS/probe decisions happen in api/worker |

**!403 is merged to `ci` and NOT deployed.** Unlike every other MR in this batch it is **not
additive**:

- `ALTER TABLE portal_catalog DROP CONSTRAINT` takes `AccessExclusiveLock`. `lock_timeout=60s`
  is set, so it fails loudly rather than hanging — but a failure mid-way means rolling back.
- Deploy **api first, wait for 1/1, then worker.** Migrations run at api boot.
- If api crash-loops, look for `portal_catalog.tenant_id is absent or still nullable` — that is
  this migration's own post-condition assertion. Do **not** deploy worker in that state.
- **Rollback is not free.** Old code writes the catalog with `ON CONFLICT (source_system)`,
  which breaks on the new key. Reads are fine. If you must roll back, roll back **both** api and
  worker, and keep users off "add portal" until you are forward again.

Post-deploy checks: image tags; pods 1/1 with 0 restarts; logs free of traceback/critical;
`portal_catalog` has `tenant_id` with PK `(tenant_id, source_system)`; row count = portals ×
tenants; and one `report_frt` probe still returns `alive/VERIFIED` in ~3 s.

## 7. Context this batch sits in

The same area was fixed two days earlier by MR !399 (`474a03c9`, deployed as api `ci-14880` /
worker `ci-14911`): the probe could only ever prove a session **dead**, never **alive**, because
the sole ALIVE path was a hand-typed `portal_catalog.success_pattern`. `report_frt` carried
`signin-oidc|/home|dashboard` while the authenticated landing page is
`/report/ict/serviceRequestReport`. The CI incident was unblocked by a **data** fix (widen the
pattern, and point the probe at the page the recording actually opens) — not by code. !401's
tier-4 differential and !403's per-tenant catalog are both downstream of that same root: the
catalog row is load-bearing for liveness, so who may write it and whose sessions it governs are
security questions, not config questions.

## 8. Open / follow-up

- **Deploy !403** (§6) — the only blocking item.
- Tell the author about the recurring class: this repo has several **frozen-surface / closed-enum
  guards** (`test_session_vault_characterization`, `test_session_probe_outcome`,
  `test_session_run_gate_contract`, `test_migration_registry_split`). Adding a public method, an
  enum member or a seed statement means updating them in the same commit. It bit !401 and !403.
- TD-0140 can be closed once !403 is deployed and verified.
- `!400` nit shipped: `!*.tfvars.example` negation added alongside `!*.example.tfvars` — the
  former is the spelling the Terraform docs use.
- Not addressed, pre-existing, noted only: a user-supplied `login_url` is https-validated but not
  IP/host-restricted, so the pooled browser can be pointed at an internal host. This was already
  reachable through `POST /sessions` (`target_url`) and the recording flow, so !403 opens no new
  hole — but it remains an unowned SSRF surface.
