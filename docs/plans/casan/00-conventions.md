# Conventions cho AI Agents trong CASAN Workspace

> Doc này là **rule book** cho AI agents khi execute specs. Đọc kỹ trước khi bắt đầu.

## 0. Two-layer architecture

CASAN workspace có 2 layers, agent cần biết mình đang ở layer nào:

| Layer | Doc | Khi nào agent đọc |
|---|---|---|
| **Orchestrator** | `docs/_handoff/casan-phase-X.md` (theo `PROMPT_TEMPLATE.md` Variant A) | Khi user paste execution prompt vào main session — main session là orchestrator, dispatch sub-agents |
| **Sub-agent** | `docs/plans/casan/phase-X/ws-X.Y-*.md` (per-WS spec) | Khi sub-agent được dispatch — đọc spec để biết phải làm gì |

**Orchestrator** dispatch theo stages, verify exit gates, ghi handoff files. **Sub-agent** đọc 1 spec + execute, update Status Log + master plan, return.

Doc này áp dụng cho **cả 2 layers**.

## 1. Spec file structure (BẮT BUỘC)

Mọi spec file phải có cấu trúc sau, theo đúng thứ tự:

```markdown
---
id: ws-1.1
phase: 1
title: <Title>
status: TODO | IN_PROGRESS | BLOCKED | REVIEW | DONE
priority: P0 | P1 | P2
owner_agent: <none | agent-name>
owner_human: <name>
estimated_effort: <X FTE-weeks>
dependencies: [<other ws ids>]
created: YYYY-MM-DD
updated: YYYY-MM-DD
---

# <Title>

## Context & Why
<Why this workstream exists, link to roadmap section>

## Scope
### In scope
### Out of scope

## Acceptance Criteria
1. <Numbered, testable, atomic>
2. ...

## Technical Approach
<Design sketch, key decisions, references to existing code>

## Files to Create / Modify
- `path/to/file.py` — <purpose>
- ...

## Tests Required
- Unit: <count + scope>
- Integration: <count + scope>
- E2E: <if applicable>
- Security/compliance: <if applicable>

## Dependencies
- Internal (other WS): <list>
- External (tools, libs, services): <list>

## Definition of Done
- [ ] All acceptance criteria pass
- [ ] All tests written + green
- [ ] CI gates green (`ruff`, `npm run check:fe`, etc.)
- [ ] Doc updated (if applicable)
- [ ] ADR added (nếu có architectural decision)
- [ ] Status = REVIEW + human verifier identified
- [ ] Master plan row updated

## Status Log
<Timestamped append-only log. Format below.>

## Risks & Mitigations
| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| ... | L/M/H | L/M/H | ... |
```

## 2. Status values & transitions

```
TODO  →  IN_PROGRESS  →  REVIEW  →  DONE
              ↓
          BLOCKED  →  IN_PROGRESS (when unblocked)
```

| Status | Khi nào dùng | Ai set |
|---|---|---|
| `TODO` | Spec ready, chưa start | Spec author |
| `IN_PROGRESS` | Agent đang execute | Agent (start) |
| `BLOCKED` | Cần human input / dependency chưa xong | Agent |
| `REVIEW` | Agent xong, chờ human verify Definition of Done | Agent (complete) |
| `DONE` | Human đã verify | Human only |

**KHÔNG được tự set DONE** — chỉ human verifier mới có quyền.

## 3. Status Log format

Mỗi entry append-only, không sửa entries cũ:

```markdown
## Status Log

### 2026-07-01T09:00:00+07:00 — Spec authored
- Author: koi
- Status: TODO

### 2026-07-02T14:30:00+07:00 — Agent started
- Agent: kiro-cli (claude-opus-4.7)
- Status: TODO → IN_PROGRESS
- Plan: <brief execution plan>

### 2026-07-02T16:45:00+07:00 — Progress checkpoint
- Status: IN_PROGRESS
- Done: AC #1, #2
- Next: AC #3 — research OWASP Agentic LLM06 mitigation patterns
- Files modified: services/runtime/ai/redactor.py, docs/security/owasp-agentic-mapping.md

### 2026-07-03T10:00:00+07:00 — Blocked
- Status: IN_PROGRESS → BLOCKED
- Reason: Need access to <thing> from <person>
- ETA unblock: 2-3 days

### 2026-07-05T09:00:00+07:00 — Resumed
- Status: BLOCKED → IN_PROGRESS
- Resolution: <what unblocked>

### 2026-07-06T18:00:00+07:00 — Complete, ready for review
- Status: IN_PROGRESS → REVIEW
- All acceptance criteria pass
- Tests: 28 unit + 4 integration, all green
- CI: ruff + pytest pass
- PR/MR: <link>
- Verifier requested: <human>

### 2026-07-08T11:00:00+07:00 — Verified
- Status: REVIEW → DONE
- Verified by: koi
- Notes: <any deviations or follow-ups>
```

## 4. Agent execution rules

### Hard rules (non-negotiable)

1. **Read entire spec trước khi start.** Nếu spec không clear, set `BLOCKED` với reason — KHÔNG tự diễn giải.
2. **Update status log AT LEAST mỗi 4h hoặc mỗi major checkpoint.** Append-only.
3. **KHÔNG modify acceptance criteria.** Nếu thấy AC không đúng, set `BLOCKED`, propose changes trong status log.
4. **KHÔNG skip tests.** Nếu không có test framework cho 1 area, set `BLOCKED`, propose framework.
5. **Follow existing conventions** — đọc `docs/conventions/backend-architecture.md` + `docs/conventions/frontend-architecture.md` + `.kiro/steering/*.md` trước khi code.
6. **Run CI gates locally** trước khi mark REVIEW: `ruff check services/`, `npm run check:fe` (nếu touch FE).
7. **Update master plan row** (`00-master-plan.md`) khi chuyển status.
8. **Commit với conventional commits** — `feat(ws-1.1): ...`, `test(ws-1.1): ...`, `docs(ws-1.1): ...`.

### Soft rules (best practices)

1. Prefer existing patterns over new ones (audit-based, không aspirational).
2. Test-first khi possible (TDD).
3. Small commits with clear messages > big commit dump.
4. Reference existing files với line numbers (e.g. `services/api/app.py:430-435`).
5. Khi unsure, dùng `use_subagent` để delegate research, nhưng KHÔNG delegate decision-making.

### Spawn protocol

Khi user/orchestrator spawn agent cho 1 spec:

```
Execute spec at <path>.

Rules:
- Follow docs/plans/casan/00-conventions.md strictly.
- Update Status Log at least every 4h or major checkpoint.
- Update master plan row when status changes.
- Set BLOCKED with reason if any acceptance criterion is unclear.
- Set REVIEW (not DONE) when complete.
- Conventional commits on a feature branch.
```

## 5. Master plan update protocol

Khi agent transition status, update `00-master-plan.md` row:

| Field | Update khi nào |
|---|---|
| `Status` | Mọi transition |
| `Started` | First TODO → IN_PROGRESS |
| `Last Update` | Mọi transition + checkpoint |
| `% Complete` | Estimate dựa trên AC done / total |
| `Notes` | Significant events (block/unblock, deviations) |

Atomic update: agent dùng `fs_write str_replace` trên row để tránh conflict.

## 6. Branching & PR

- **Branch:** `casan/ws-X.Y-<short-desc>` từ `main`
- **PR title:** `[CASAN ws-X.Y] <Title>`
- **PR description template:** link spec file, list acceptance criteria with checkboxes, summarize changes
- **Reviewers:** auto-assign owner_human + 1 senior engineer

## 7. Cấm

- ❌ Tự set status `DONE` — chỉ human
- ❌ Modify acceptance criteria của spec đã `IN_PROGRESS`
- ❌ Push directly to `main`
- ❌ Touch unrelated code (scope creep)
- ❌ Disable existing tests để pass mới
- ❌ Skip CI gates
- ❌ Commit secrets / .env files
- ❌ Make architectural changes không có ADR
