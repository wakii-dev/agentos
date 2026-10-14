# ADR-0023: Agent Memory Architecture

## Status
**Accepted** — 2026-05-23

## Context
Agents need persistent memory across runs: short-term (within workflow execution,
TTL-based) and long-term (learned patterns, user preferences, cross-run context).
Memory must be per-tenant isolated, role-gated, and resistant to poisoning attacks.

## Decision

### Storage
Single `agent_memory` table in PostgreSQL with:
- `kind`: `short_term` | `long_term` — determines TTL behavior
- `ttl_seconds` + `expires_at`: short-term entries auto-expire
- `access_role`: RBAC role required to read (integrates with ws-2.2 tenant roles)
- `poison_score`: float 0.0–1.0 anomaly indicator

### Poisoning Detection
Simple heuristic scoring (not ML-based in Phase 2):
- Length spike: value significantly larger than historical average for same key
- Unusual characters: high ratio of control chars, unicode exploits
- Prompt injection keywords: known injection patterns in value content
- Score > 0.7 → flag for human review, do not serve to agents

### Access Control
- Every memory read checks `tenant_id` match (hard isolation)
- `access_role` field: if set, caller must have that role or higher
- Write: any agent in tenant can write; poisoning score computed on write

### TTL Management
- `expire_stale()` called periodically (cron or on-read lazy expiry)
- Short-term: default 1h TTL, max 24h
- Long-term: no TTL (explicit delete only)

## Consequences
- Per-tenant isolation strict (same pattern as ws-2.2 `tenant_config`)
- Poisoning detection is advisory in Phase 2 (flag, don't block)
- Future: ML-based anomaly detection in Phase 3 when training data available
- Memory store API: `put`, `get`, `query`, `expire_stale`
