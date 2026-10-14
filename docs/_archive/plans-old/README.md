# Archived Plans

These documents are historical. The current authoritative source is
`docs/roadmap/` (master-roadmap.html + pillars/ + decisions/).

Subfolders:

- `sprints/` — sprint-*.html (S0–S15) — 22 files
- `ma/` — multi-agent-*.html (Multi-Agent Conversion plan) — 1 file
- `phase4/` — phase-4*.html and sprint-phase4-*.html — 2 files
- `hot-work/` — historical in-flight plans (architecture board, production
  gap hardening) — 3 files
- `pm/` — PM-facing planning docs (master-timeline, pm-action-board,
  HO_AgentOps_Next_Execution_Plan_v2, overnight prompt) — 5 files

If you need an active in-flight plan, look in `docs/plans/` root (W3.2
may move them after disposition):

- `roadmap-reset-master-plan.html` — active source-of-truth for the
  Roadmap Reset.
- `b3-fptchat-port-plan.html` — held in root pending W3.2 disposition
  (active in-flight technical port plan with branch + Context7 verdict).
- `devops-deployment-docs-deep-refresh-plan.html`,
  `production-deployment-documentation-plan.html`,
  `production-ready-file-download-plan.html`,
  `run-new-ux-fix-plan.html`,
  `fe-architecture-alignment-and-conventions-plan.html` — W3.2 will
  triage these.

## History preservation

All moves used `git mv`. To trace a file back to its original location:

```
git log --follow docs/plans/_archive/<subfolder>/<file>
```

Example:

```
git log --follow docs/plans/_archive/sprints/sprint-09-uat-finance-end-to-end-plan.html
```

Migration commit: see commit titled
`docs(plans): W3.1 — archive sprint/MA/phase4/hot-work/pm plans`.

Source plan: `docs/plans/roadmap-reset-master-plan.html` §6 W3.1.
