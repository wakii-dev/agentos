# D14 Decision — Phase 4A Persistence Backend

**Date:** 2026-05-18 17:50 +07  
**Decision owner:** Platform Arch + SRE  
**Decision:** Phase 4A accountable/audit persistence must migrate to Postgres before Phase 4B starts.

## Decision

SQLite remains allowed only for local development and isolated unit tests. It is not accepted as the authoritative backend for Phase 4B+ accountability, contribution, policy decision, idempotency, or audit flows.

Phase 4B cannot start until the Phase 4A registry/contribution/policy/idempotency path has Postgres-backed contract verification against a real Postgres service.

## Rationale

- Agent accountability and audit trails are production data, not local cache.
- The production deployment posture is Postgres/Keycloak/Temporal/MinIO via Helm.
- `save_to_db()` plus SQLite-compatible defaults are useful for dev/test, but they do not close the production concurrency and durability questions raised by the architecture review.

## Acceptance Gate

- Postgres-backed tests pass for agent registry persistence, display-name uniqueness, contributions, policy decisions, idempotency keys, and retry/cache behavior.
- Helm/render/deploy path uses `AGENTOPS_DB_URL=postgresql://...` from secret manager.
- No Phase 4B implementation begins until the Postgres gate is green or Architecture Board explicitly revises this decision.

## Related Evidence

- `docs/plans/_archive/pm/pm-action-board.html` item 14.
- `docs/plans/_archive/pm/master-timeline-and-critical-path.html` section 5 and 5.5.
- `docs/deployment/env-and-secrets-matrix.md` production DB row.
