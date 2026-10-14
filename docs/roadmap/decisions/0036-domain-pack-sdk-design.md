# ADR-0036: Domain Pack SDK Design

**Status**: Accepted
**Date**: 2026-05-23
**Context**: CASAN Phase 3 WS 3.7

## Decision

Provide a self-service Domain Pack SDK (Python + TypeScript) enabling internal teams and external partners to create, validate, test, and publish domain packs without platform team involvement.

## Key Design Choices

1. **Dual SDK**: Python for backend/CLI, TypeScript for FE validation + registration UI
2. **Lifecycle state machine**: draft → testing → review → publish (with rollback to draft)
3. **Schema validation**: Templates validated against `workflow-dsl.v1.json`
4. **Sandbox isolation**: In-memory store, network allowlist, cost cap
5. **Review queue**: Platform team approves before publish; audit-logged
6. **CLI-first**: `agentops-pack scaffold/validate/submit-for-review`

## Pack Structure

```
my_pack/
├── pack.json          # Manifest (name, version, vertical, redactor, templates, rbac_roles)
├── __init__.py
├── detectors.py
├── transformers.py
└── reports.py
```

## Quality Gates

- Schema validation (workflow-dsl.v1 compliance)
- Security scan (no hardcoded secrets)
- RBAC role uniqueness
- Sandbox test pass (cost cap, execution traces)

## Deferred

- `[DEFERRED-HUMAN]` External partner onboarding (POC documented)
- `[DEFERRED-FE]` Full UI integration with design system
- `[DEFERRED-INFRA]` Marketplace registry (package hosting)

## Alternatives Considered

1. **YAML-only config**: Rejected — insufficient for complex domain logic
2. **Plugin system (dynamic loading)**: Rejected — security risk, harder to validate
3. **Monorepo-only**: Rejected — external partners need independent repos
