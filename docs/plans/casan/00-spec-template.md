---
id: ws-X.Y
phase: <1|2|3|4>
title: <Concise title>
status: TODO
priority: <P0|P1|P2>
owner_agent: none
owner_human: <name>
estimated_effort: <X FTE-weeks>
dependencies: []
created: 2026-MM-DD
updated: 2026-MM-DD
---

# <Title>

## Context & Why

<2-4 sentences. Why this workstream exists. Link to roadmap section + relevant CASAN doc section.>

References:
- Roadmap: `docs/architecture/agentops-casan-roadmap-to-level-5.html` §<section>
- CASAN doc: <relevant section>
- Existing code: <files to be aware of>

## Scope

### In scope
- <Bullet list of what this WS will deliver>

### Out of scope
- <Explicitly call out what is NOT this WS — to prevent scope creep>

## Acceptance Criteria

Numbered, atomic, testable. Each AC must be verifiable by a single check (test, command, file existence, metric threshold).

1. **AC-1:** <Statement>. Verified by: `<command/test/check>`.
2. **AC-2:** <Statement>. Verified by: `<command/test/check>`.
3. ...

## Technical Approach

### Design summary
<Sketch: components, data flow, integration points>

### Key decisions
- <Decision> — <Rationale>
- ...

### Existing code to leverage
- `<path>:<lines>` — <how it's used>

### Patterns to follow
- See `docs/conventions/backend-architecture.md` §<X>
- See `docs/conventions/frontend-architecture.md` §<Y> (if FE)

## Files to Create / Modify

### New files
- `<path>` — <purpose, ~lines>

### Modified files
- `<path>:<lines>` — <change summary>

### Documentation
- `<doc path>` — <purpose>

## Tests Required

| Type | Location | Count | Coverage |
|---|---|---|---|
| Unit | `services/tests/` | <N> | <which functions/classes> |
| Integration | `services/tests/` | <N> | <which flows> |
| E2E | `services/ui/e2e/` | <N or N/A> | <user journeys> |
| Security | `services/tests/security/` | <N or N/A> | <which attacks> |
| Performance | `scripts/load-test/` | <N or N/A> | <which scenarios> |

### Specific test cases
- `<test name>` — <what it verifies>

## Dependencies

### Internal (other WS)
- <ws-X.Y> — <how it's needed>

### External
- Library: `<package>>=<version>`
- Service: `<service>` — <reason>
- Tool: `<tool>` — <reason>

## Definition of Done

- [ ] All acceptance criteria pass (verified by listed commands/tests)
- [ ] All required tests written + green in CI
- [ ] CI gates green: `ruff check`, `pytest`, `npm run check:fe` (if FE)
- [ ] Documentation updated (if applicable)
- [ ] ADR added to `docs/roadmap/decisions/` (if architectural decision made)
- [ ] No regressions: existing tests still green
- [ ] PR/MR opened with linked spec + AC checkboxes
- [ ] Status = REVIEW + verifier identified
- [ ] Master plan row (`00-master-plan.md`) updated

## Status Log

<!-- Append-only. Format per 00-conventions.md §3 -->

### 2026-MM-DDTHH:MM:SS+07:00 — Spec authored
- Author: <name>
- Status: TODO

## Risks & Mitigations

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| <Risk> | L/M/H | L/M/H | <Mitigation> |

## Notes

<Any extra context, links to research, alternative approaches considered>
