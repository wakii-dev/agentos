# CASAN Roadmap — Plan & Specs Workspace

> Workspace nơi AI Agentic coding agents đọc spec và execute từng workstream của lộ trình AgentOps lên CASAN Cấp 5 (Native).

## Mục đích

Nguồn tham chiếu chính thức: [Roadmap to Cấp 5 (PDF)](../../architecture/agentops-casan-roadmap-to-level-5.pdf) — 24 tháng, 4 phases, 35 workstreams.

Workspace này phân rã roadmap thành **specs chi tiết AI agent có thể execute không cần thêm context**. Mỗi workstream = 1 file `.md` với front matter, acceptance criteria, file paths cụ thể, tests required, và Definition of Done.

## Cấu trúc

```
docs/plans/casan/
├── README.md                    ← bạn đang ở đây
├── 00-conventions.md            ← How AI agents work in this workspace
├── 00-master-plan.md            ← Tracking dashboard (all 35 WS)
├── 00-spec-template.md          ← Template cho specs mới
├── phase-1-hardening/
│   ├── 00-overview.md           ← Phase 1 scope + exit criteria
│   └── ws-1.X-*.md              ← Spec per workstream
├── phase-2-expansion/
├── phase-3-cap5-foundations/
└── phase-4-native/
```

## Workflow

1. **Author spec** — copy `00-spec-template.md` → fill in cho workstream cụ thể
2. **Review spec** — human review pass: clarity, completeness, testability
3. **Generate execution prompt** — khi tất cả specs trong 1 phase ready, tạo `docs/_handoff/casan-phase-X.md` theo `docs/_handoff/PROMPT_TEMPLATE.md` (Variant A — Kiro CLI sub-agent)
4. **Run orchestrator** — paste execution prompt vào Kiro CLI (hoặc orchestrator tool), nó sẽ dispatch `use_subagent` per stage
5. **Sub-agent reads spec** — mỗi sub-agent đọc spec file của WS được assign + 00-conventions.md
6. **Agent updates status** — agent ghi `Status` field + append `Status Log` trong spec; cập nhật `00-master-plan.md` row
7. **Stage exit gate** — orchestrator verify command-based gates; ghi handoff file `docs/_handoff/casan-phase-X-stage-Y-done.md`; proceed next stage hoặc fix
8. **Phase exit gate** — khi tất cả specs trong phase = REVIEW, run final exit criteria checklist; human verifier flips REVIEW → DONE

## Two-layer architecture

| Layer | File | Purpose |
|---|---|---|
| **Sub-agent context** | `phase-X/ws-X.Y-*.md` | Per-WS detail (AC, files, tests, design); sub-agent reads when dispatched |
| **Orchestrator prompt** | `docs/_handoff/casan-phase-X.md` | Stage breakdown, parallelism, exit gates, handoff protocol; orchestrator dispatches sub-agents |

Specs là **asset** (sub-agent reads to know what to do); execution prompt là **conductor** (orchestrator runs to coordinate).

## Quick links

- [Conventions cho AI agents](./00-conventions.md)
- [Master tracking dashboard](./00-master-plan.md)
- [Spec template](./00-spec-template.md)
- [PROMPT_TEMPLATE (orchestrator format)](../../_handoff/PROMPT_TEMPLATE.md)
- [Phase 1 — Hardening](./phase-1-hardening/00-overview.md) — execution prompt: [`docs/_handoff/casan-phase-1.md`](../../_handoff/casan-phase-1.md)
- [Phase 2 — Expansion](./phase-2-expansion/00-overview.md) — execution prompt TBD
- [Phase 3 — Cấp 5 Foundations](./phase-3-cap5-foundations/00-overview.md) — execution prompt TBD
- [Phase 4 — Native](./phase-4-native/00-overview.md) — execution prompt TBD

## Status

**Setup phase** — framework + sample specs created. Specs còn lại sẽ được fill in iteratively.

| Phase | Specs total | Drafted | Reviewed | Executable |
|---|---|---|---|---|
| Phase 1 | 10 | 3 | 0 | 0 |
| Phase 2 | 10 | 0 | 0 | 0 |
| Phase 3 | 9 | 0 | 0 | 0 |
| Phase 4 | 6 | 0 | 0 | 0 |
| **Total** | **35** | **3** | **0** | **0** |
