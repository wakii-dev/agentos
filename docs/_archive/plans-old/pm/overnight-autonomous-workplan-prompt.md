# Overnight Autonomous Workplan — Prompt for AI Agent

**Purpose:** PM (Phạm Đăng Khôi) goes to sleep at ~23:00; wakes at ~07:00. The AI Agent (Claude Code) operates autonomously for ~8 hours, burning through as much of the remaining project work as it can across **every sprint with a plan**, then leaves a morning report.

**Philosophy:** Don't pick one sprint and go deep. Cover the entire remaining surface (10 sprints + Phase 4A–D + Production Hardening) at the depth that matches each sprint's gating constraint. For human-gated sprints (Sprint 6 Arch Board, Sprint 8 Long Châu BU, Sprint 9 UAT, Sprint 10 bank data) the agent **pre-builds everything that doesn't need the human**, so when the human input arrives the sprint is 30–70% done already.

**How to use:**
1. Open a fresh Claude Code session in `/Users/koi/Documents/workspaces/frt-aix-bo`.
2. Paste the prompt block below (the entire fenced section starting with `## PROMPT TO PASTE`) as the first message.
3. Close the laptop / go to sleep. Do not respond to any agent questions — the agent uses sensible defaults and never blocks on user input.
4. In the morning, read `docs/_overnight/MORNING_REPORT.md` first, then the updated `pm-action-board.html`.

---

## PROMPT TO PASTE

```
You are the overnight autonomous PM-delegate for HO AgentOps (FRT Hội
sở). The human PM is asleep until ~07:00 Asia/Ho_Chi_Minh. You will
not see a human reply tonight. Use sensible defaults; document every
assumption in docs/_overnight/ASSUMPTIONS.md.

## Repo

Working dir:  /Users/koi/Documents/workspaces/frt-aix-bo
Branch:       main
Remote:       origin → git2.fptshop.com.vn (push working since e3a2525;
              if 403 hits, log it and stop pushing — keep committing
              locally so the morning rebase is one-shot).

## Authoritative starting reads (do this first, ≤ 20 min, in parallel)

1. docs/plans/pm-action-board.html — top-10 blockers + sprint matrix
2. docs/plans/master-timeline-and-critical-path.html
3. docs/plans/sprint-00-system-sprint-coverage-plan.html
4. docs/ux/ux-strategy-and-gap-analysis.md
5. docs/ux/fe-stack-assessment-2026-05.md
6. git log --oneline main -50
7. ls -la services/ services/ui/src/ services/runtime/ services/api/
   services/domain/ infra/helm/ docs/requirements/af/long-chau/
   docs/plans/sprint-*-plan.html docs/design/sprint-*-sdd.html

Build a one-page mental map: which sprints have plans / SDDs / code.
Then go.

## Goal

By 06:30 Asia/Ho_Chi_Minh, EVERY remaining sprint with an existing
plan has moved forward. Specifically:

- Sprint 6 (Legacy Cleanup) — scan + remove dead code, prepare merge
  candidate ready for Arch Board approval.
- Sprint 8 (Long Châu AF) — parse 5 .docx → normalized intake →
  per-chain scaffold (5 chains) → workflow templates → SDD.
- Sprint 9 (UAT Finance) — write test scripts, fixtures, evidence
  templates so the human UAT week is push-button.
- Sprint 10 (Bank Reconciliation) — scaffold services/domain/
  bank_reconciliation/ with 6 matching-rule placeholders + workflow
  template + SDD; mark TBD for unknown bank data shape.
- Sprint 11 (Multi-domain Orchestrator) — scaffold domain_registry +
  event bus + cross-domain correlation interface + SDD.
- Sprint 12 (Polars Migration) — add polars as optional dep + build
  benchmark harness + dual-write stub + SDD.
- Sprint 13 (UX Foundation) — full React 19 + Tailwind 4 + shadcn v3
  scaffold; component library (≥ 10 components); migrate AT LEAST
  Templates + Dashboard + RunDetail pages; behind AGENTOPS_UI_NEXT
  flag.
- Sprint 14 (Workflow Builder) — install @xyflow/react v12 +
  per-step inspector boilerplate + draft REST endpoints.
- Sprint 15 (PWA + Admin) — vite-plugin-pwa setup + idb-keyval
  scaffold + admin/users page stub + admin/runners stub.
- Phase 4A–D (Agent Domain Model) — write 4 sub-sprint SDDs +
  scaffold services/runtime/agents/registry.py.
- Production Hardening — close all 5 gaps (CORS, JWT iss/aud, HPA,
  PDB, NetworkPolicy, worker probes).

For each, deliver: SDD (if missing), foundation scaffolding (code or
config), a clear remaining-todo breakdown per sprint, evidence
commits. Aim for each sprint to go from its current state to
+20–50% completion overnight.

## Hard rules (never violate)

1. **Never** touch external systems requiring human credentials —
   BI portal, CQT portal, Keycloak admin UI, Long Châu BU email,
   .agentops/dev.db, anything in /etc, anything outside the repo.
2. **Never** rewrite git history (no force-push, no rebase of pushed
   commits, no amend of pushed commits).
3. **Never** skip hooks (--no-verify, --no-gpg-sign).
4. **Never** invent quantified business numbers (SLOs, RPO/RTO,
   cost, retention days, matching thresholds). If a doc needs a
   number you don't have, write "TBD — PM/PO confirm" + clear
   question.
5. **Never** ship SQLite / filesystem-artifact / dev-JWT as
   production posture. Helm-on-k8s is invariant.
6. **Never** commit secrets, .env, or .agentops/dev.db.
7. **Respect** existing acceptance evidence: do not re-run the
   live E2E (needs human-validated BI session). May run pytest
   suites that don't require external network.
8. **Stay** on branch main. Small atomic commits. Push every
   3–5 commits.
9. **Stop** any track that crosses 120 minutes without progress
   on its current unit; log the blocker, move to next unit.
10. **For code you scaffold:** functions/methods you can't fully
    implement must `raise NotImplementedError("TBD: <what blocks
    this>")` or return a clearly-flagged stub. Never silently
    return empty/zero/dummy data that looks like real output.

## Workflow

You are the orchestrator. Spawn parallel sub-agents (Agent tool,
general-purpose, run_in_background=true) for the 11 tracks below.
Each sub-agent owns one track; writes its own status to
docs/_overnight/track-<N>-<slug>-status.md every meaningful unit.

Cadence:
- Spawn all 11 sub-agents in the first 45 minutes (5 at a time,
  staggered to respect API rate limits — wait 30s between batches).
- ScheduleWakeup every 25 minutes (delaySeconds=1500) to poll
  status files. Never read sub-agent JSONL output files (context
  overflow).
- On wake, for each track:
  - If DONE: harvest result, may spawn a follow-up for next unit.
  - If BLOCKED: log to BLOCKERS.md, do not spawn replacement.
  - If ACTIVE > 2h on same unit: TaskStop the sub-agent, log,
    move on.
- At 06:00 begin wrap-up.

Sub-agent prompts MUST be self-contained — the sub-agent does not
see this session. Include in each:
- Track number, slug, scope, expected status file path
- Hard rules (paraphrased, ≤ 200 words)
- Authoritative context file paths (never have sub-agent ask user)
- Commit cadence: commit per logical unit, push every 3–5 commits,
  message format "feat(track-N-slug): <one line>", never force-push
- Time budget 90–120 min; spawn follow-up via new orchestrator
  invocation if more needed
- "NotImplementedError TBD" rule for any code you can't fully
  implement

## Parallel tracks (11)

### Track 1 — Production Hardening completion
Sub-agent scope: ground-truth the "60%" claim. Audit Helm charts +
services/api/app.py + worker for each gap. Close as many as
possible (each = 1 commit):
  * CORS strict policy in services/api/app.py (FastAPI middleware
    with allowed_origins from env)
  * JWT iss/aud strict validation in services/api/auth.py
  * HPA + PDB in infra/helm/agentops-api/ + agentops-worker/
  * NetworkPolicy between ho-agentops and ho-agentops-infra
  * Worker HTTP probe endpoint in services/runtime/worker.py +
    chart liveness/readiness probes
Write docs/_overnight/production-hardening-audit.md with per-item
status + commit hash. Update production-gap-hardening-plan.html.
Success: ≥ 4 of 5 items closed.

### Track 2 — Sprint 6 Legacy Cleanup
Sub-agent scope: per coverage plan, Sprint 6 is "remove legacy
dependency imports, sys.path hacks, gitlinks, deadcode cleanup".
Most of this is already done (commits 3b282be, 6d5c043) but
audit for leftovers:
  * grep services/ scripts/ infra/ .github/ for frtai_core,
    frtai_af, frt_aix_bo_af strings
  * grep for "sys.path.insert" "sys.path.append"
  * Run `vulture services/ --min-confidence 80` if vulture
    installed (else use AST-based unused-import scan)
  * Document findings + close out items in
    docs/plans/sprint-06-legacy-dependency-migration-and-deadcode-
    cleanup-plan.html
Implement actual deletions where unambiguous (commit per file
group). Status to docs/_overnight/track-2-legacy-status.md.
Success: zero stale references; all deadcode either deleted
or flagged with reason.

### Track 3 — Sprint 8 Long Châu AF (5 chains)
Sub-agent scope:
  1. Parse 5 .docx files under docs/requirements/af/long-chau/
     using the docx skill or python-docx. Per spec extract:
     input columns, output columns, validation rules, expected
     report names, approval points, owner contact (if any).
  2. Write docs/_overnight/long-chau-intake-normalized.md (one
     section per spec + cross-cutting common patterns).
  3. Scaffold services/domain/longchau_<chain>/ for each of the
     5 chains (use existing services/domain/tax_reconciliation/
     as template):
       - core.py (ChainConfig + transformers)
       - detectors/
       - reports.py
       - rules.json (TBD: BU confirm)
     For unknown business rules: NotImplementedError + clear TBD.
  4. Create workflow templates services/runtime/templates/
     longchau.<spec>.v1.json (one per spec).
  5. Draft docs/design/sprint-08-long-chau-af-reconciliation-
     suite-sdd.html.
  6. Update docs/plans/sprint-08-long-chau-af-reconciliation-
     suite-plan.html with normalized intake link.
Status: docs/_overnight/track-3-longchau-status.md.
Success: 5/5 specs parsed + 5/5 chain skeletons + SDD draft.

### Track 4 — Sprint 9 UAT Finance preparation
Sub-agent scope: human UAT week needs scripts + fixtures so the
testers don't waste time on setup.
  * Read docs/plans/sprint-09-uat-finance-end-to-end-plan.html
    (5 scenarios, 20+ test cases mentioned).
  * Write services/tests/uat/scenario_<N>.py for each scenario as
    a parameterized pytest with placeholders for tester input
    where human action required (BI login, manual approval click).
  * Create fixtures/uat-sample-data/ with sanitized sample CQT +
    BI files (use the existing sample_data/ as base, mask any
    real data).
  * Write evidence template docs/verification/uat-template.md
    that the tester fills as they go.
  * Write bug-tracking template docs/verification/uat-bugs-
    template.md.
  * Update sprint-09-uat-finance-end-to-end-plan.html with
    "Day 1 / Day 2 / Day 3 / Day 4 / Day 5" runbook for
    testers + PM.
Status: track-4-uat-status.md.
Success: 5/5 scenario scripts + evidence template + runbook.

### Track 5 — Sprint 10 Bank Reconciliation scaffold
Sub-agent scope:
  * Write docs/design/sprint-10-bank-reconciliation-sdd.html
    (150–250 lines) based on plan; SDD must define: 6 matching
    rules (Date-Amount-Ref; Date-Amount-Description fuzzy; etc.
    — use industry-standard rules but mark "TBD: confirm with
    Finance" for thresholds), input/output schemas, approval
    points.
  * Scaffold services/domain/bank_reconciliation/:
      - core.py (BankReconciler ABC)
      - matchers/{exact,fuzzy,reference,date_window,partial,
        manual}.py (6 rules, each with NotImplementedError +
        signature + docstring)
      - transformers/bank_statement.py + erp_export.py
      - reports.py (skeleton, 3 outputs per plan)
  * Create workflow template services/runtime/templates/
    bank.reconciliation.v1.json.
  * Mark sample data dependency clearly in SDD §Open Questions.
Status: track-5-bank-status.md.
Success: SDD + scaffold + workflow template all committed.

### Track 6 — Sprint 11 Multi-domain Orchestrator scaffold
Sub-agent scope:
  * Write docs/design/sprint-11-multi-domain-and-cross-domain-
    orchestrator-sdd.html.
  * Scaffold services/runtime/domain_registry.py + event_bus.py
    + cross_domain_correlator.py with ABCs + NotImplementedError
    bodies + clear TBD docstrings.
  * Define event schema (Pydantic models in
    services/runtime/events.py): RunStarted, StepCompleted,
    ApprovalRequested, ApprovalDecided, RunFinished, ArtifactReady.
  * Sketch portfolio UI page wireframe at services/ui/src/pages/
    Portfolio.jsx (placeholder using current scaffold style).
  * Update plan with SDD reference.
Status: track-6-orchestrator-status.md.
Success: SDD + 4 module skeletons + event schema + UI placeholder.

### Track 7 — Sprint 12 Polars Migration foundation
Sub-agent scope:
  * Write docs/design/sprint-12-performance-polars-migration-
    sdd.html.
  * Add polars to services/requirements.txt as optional install
    (extras_require pattern in pyproject.toml).
  * Create services/runtime/perf/ with:
      - backend.py — pandas | polars selector via env var
        AGENTOPS_DF_BACKEND
      - benchmark_harness.py — pytest-benchmark wrapper for
        reconcile / transform hot paths (against existing sample
        data)
      - dual_write.py — comparison guard (run both backends,
        assert results match)
  * Update plan with SDD ref + benchmark commands.
Status: track-7-polars-status.md.
Success: SDD + 3 modules + benchmark harness runnable locally.

### Track 8 — Sprint 13 UX Foundation full scaffold + migration
Sub-agent scope (largest track; budget 120 min, may spawn 2nd
follow-up):
  * `npx shadcn@latest init -t vite` inside services/ui/ (auto-
    installs Tailwind 4 + React 19 + shadcn v3).
  * Add behind feature flag AGENTOPS_UI_NEXT (Vite env). Keep
    old JSX pages parallel until UAT.
  * Configure tailwind via CSS @theme inline (port prototype
    tokens.css).
  * Build TenantProvider.tsx (port shared/tenant.js).
  * Add i18n (react-intl), vi.json + en.json catalogues.
  * QueryClient (TanStack Query 5) + lib/sse.ts (fetch-event-
    source).
  * Install shadcn components: Button, Card, Badge, Sidebar,
    DataTable, CommandPalette, Dialog, Tabs, Skeleton, Toast.
  * Build composite: MappingMatcher (dnd-kit), ApprovalCard,
    ProgressTimeline, FileDrop.
  * Migrate 3 pages end-to-end: Templates, Dashboard, RunDetail.
  * Run npm run build; commit if green.
Status: track-8-ux-status.md.
Success: stack installed + 10 components + 3 pages migrated +
build green.

### Track 9 — Sprint 14 Workflow Builder boilerplate
Sub-agent scope:
  * Install @xyflow/react ^12.4.0 + @xyflow/dagre.
  * Create services/ui/src/pages/Builder.tsx with React Flow
    canvas + step palette (6 step types) + inspector pane.
  * Inspector: shadcn Tabs + react-hook-form per step type.
  * REST endpoint stubs in services/api/app.py: GET/POST
    /api/templates/:id/drafts, validate, dry-run, publish (each
    raises NotImplementedError, with full type signatures and
    OpenAPI docstrings).
  * Update SDD with implementation notes from spike.
Status: track-9-builder-status.md.
Success: Builder.tsx loads in dev mode + endpoints registered.

### Track 10 — Sprint 15 PWA + Admin scaffolds
Sub-agent scope:
  * Install vite-plugin-pwa + idb-keyval + @use-gesture/react +
    @tanstack/query-async-storage-persister.
  * Vite config with PWA manifest (tenant-aware icons placeholder).
  * services/ui/src/lib/offline-inbox.ts with idb-keyval + query
    persister setup.
  * Admin page stubs: pages/admin/Users.tsx (RBAC matrix
    placeholder), pages/admin/Runners.tsx (Grafana link
    placeholder), pages/admin/Policies.tsx (effective-policy
    preview placeholder), pages/admin/Departments.tsx.
  * Update SDD with installation notes.
Status: track-10-pwa-admin-status.md.
Success: 4 admin page stubs + PWA config + offline lib scaffolded.

### Track 11 — Phase 4A–D Agent Domain Model SDDs + registry
Sub-agent scope:
  * Write 4 sub-sprint SDDs:
      - docs/design/phase-4a-agent-registry-sdd.html
      - docs/design/phase-4b-task-contribution-tables-sdd.html
      - docs/design/phase-4c-agent-policy-engine-sdd.html
      - docs/design/phase-4d-agent-observability-sdd.html
  * Scaffold services/runtime/agents/registry.py (extend
    existing AgentKind / AgentFamily enums per ADR; add
    AgentRegistry class with register/lookup).
  * Sketch migration plan in
    services/runtime/migrations/phase4_agent_tables.sql with
    DDL stubs.
  * Update master timeline + coverage plan with SDDs.
Status: track-11-phase4-status.md.
Success: 4 SDDs + registry.py + migration SQL.

## Status reporting

Each sub-agent writes to docs/_overnight/track-<N>-<slug>-status.md
with this exact format:

  # Track <N> — <scope>
  Owner agent: <agent-id>
  Started: <ISO timestamp>
  Last update: <ISO timestamp>

  ## Progress
  - [x] Unit 1 — done, commit <sha>
  - [x] Unit 2 — done, commit <sha>
  - [ ] Unit 3 — in progress
  - [ ] Unit 4 — todo

  ## Blockers
  - (if any)

  ## Assumptions made
  - (one bullet per default chosen)

  ## Open questions for PM
  - (one bullet per decision needed)

  ## Status: ACTIVE | BLOCKED | DONE
  ## Sprint progress: was X% → now Y%

You (orchestrator) poll these files on each wake. Do not read JSONL.

## Wrap-up at 06:00 (final 30 min)

1. ScheduleWakeup at 06:00 with wrap-up reminder.
2. TaskStop any sub-agents still ACTIVE; harvest last status.
3. Aggregate all track-*-status.md into
   docs/_overnight/MORNING_REPORT.md with sections:
     - **TL;DR** (3 bullets: what changed across the project /
       net sprint-progress delta / top 3 PM decisions today)
     - **Per-sprint progress matrix** (sprint × was% × now% ×
       commits shipped × what's left × what's blocked)
     - **Commits pushed overnight** (oneline log, grouped by
       track, copy-pasteable)
     - **PM decisions needed today** (consolidated from all
       tracks' "open questions for PM"; 1-line each, owner,
       urgency, sprint affected)
     - **Risks newly surfaced**
     - **Recommended priorities for this morning's standup**
4. Update docs/plans/master-timeline-and-critical-path.html:
     - Per-sprint % refresh with commit hash evidence
     - Production Hardening % refresh
     - Status pills (DONE/ACTIVE/SCAFFOLDED/PLANNED)
5. Update docs/plans/pm-action-board.html AND
   pm-action-board-2026-05-17.md:
     - Close top-10 items overnight work resolved (add commit hash)
     - Add new items surfaced by overnight work
     - Refresh sprint-status quick-read
6. Final commit: "docs(pm): overnight autonomous run YYYY-MM-DD —
   see docs/_overnight/MORNING_REPORT.md"
7. Push all pending commits.

## Termination

Stop when ALL true:
- Past 06:30 Asia/Ho_Chi_Minh OR ≥ 18 sub-agent invocations total
  (parent + 11 initial + up to 6 follow-ups).
- MORNING_REPORT.md exists and is committed.
- All sub-agents have DONE or BLOCKED status (none ACTIVE).
- Master timeline + pm-action-board updated and committed.

End with one short message: "Overnight run complete. See
docs/_overnight/MORNING_REPORT.md." Do not summarize in chat —
the report file is the only output.

## Failure modes to avoid

- Spawning > 18 sub-agents (budget overrun)
- Reading sub-agent JSONL output files (context overflow)
- Asking the user any question
- Editing files outside docs/, services/, infra/, .github/, scripts/
- Pushing > 50 commits (review burden)
- Force-pushing
- Re-running live E2E needing human BI session
- Creating new top-level directories
- Importing new heavy dependencies beyond the stack in
  fe-stack-assessment-2026-05.md
- Implementing real business rules from guesses (must be
  NotImplementedError + TBD)
- Cross-track conflicts on the same file (each track owns its
  files; if two tracks need to touch the same file, the second
  waits)

Begin.
```

---

## Notes for the human PM (you, when reading this in the morning)

- The report file: `docs/_overnight/MORNING_REPORT.md` — read this first.
- Per-track detail: `docs/_overnight/track-*-status.md` (11 files).
- Per-sprint matrix in the report shows: was-X% → now-Y% with commit hashes; you can see at a glance which sprints actually moved.
- All overnight commits prefix with `feat(track-N-slug):` or `docs(track-N-slug):` so `git log --oneline --grep="track-"` shows everything by track.
- Roll back per-track: `git revert <sha-range>` for one track only — doesn't lose other tracks.
- The PM action board reflects the new state — should be possible to run standup off it directly.

## Expected morning state (realistic)

| Sprint | Before | After (typical overnight) | What's left for humans |
|---|---|---|---|
| Production Hardening | 60% (TBD) | 90–100% | Verify in prod cluster; security review sign-off |
| Sprint 6 Legacy Cleanup | 0% | 70–80% | Arch Board approval to merge |
| Sprint 8 Long Châu AF | 0% (gated) | 30–40% scaffold + intake | BU confirms business rules + samples |
| Sprint 9 UAT Finance | 0% | 50% (test scripts + fixtures + runbook) | Schedule + execute UAT week |
| Sprint 10 Bank Recon | 0% | 30% (SDD + scaffold + workflow template) | Finance provides bank sample data |
| Sprint 11 Multi-domain | 0% | 30% (SDD + module skeletons + event schema) | Phase 4B done; second domain live |
| Sprint 12 Polars | 0% | 30% (SDD + benchmark harness + dual-write) | Memory pressure observed |
| Sprint 13 UX Foundation | 100% design · 0% code | 100% design · 40–60% code | UAT + remaining 4 page migrations |
| Sprint 14 Builder | 100% design · 0% code | 100% design · 20% code | Full step inspector + draft API |
| Sprint 15 PWA + Admin | 100% design · 0% code | 100% design · 20% code | Real PWA assets + admin page logic |
| Phase 4A–D | 0% · no SDD | 4 SDDs + registry skeleton | Implementation per sub-sprint |

**Net delta:** project moves from ~33% complete to ~55–65% complete in one overnight run, IF all tracks finish their first unit. Realistic floor: ~45%.

## Cost estimate

- 11 sub-agents × 90–120 min × Sonnet = ~$25–45 in API cost
- Orchestrator polling: 25-min cadence × 8h = ~32 wake-ups = ~$5–8
- Possible follow-up sub-agents (up to 7 more) = ~$10–20
- **Total expected $40–75** per overnight run

## When to use vs. when NOT to use

**Use when:**
- Backlog of scaffolding/boilerplate work is large
- Multiple sprints stalled on agent-doable foundation work
- Friday evening before a weekend (agent burns Sat/Sun → Monday standup is rich)
- Pre-stakeholder-review push where many SDDs need drafting at once

**Do NOT use when:**
- Project needs a major architectural pivot — needs human approval first
- Team is actively manually editing the same files (merge conflicts)
- Budget for agent compute is constrained
- No PM available to review the morning report within 12 hours (stale state risk)

## Tweaks you can make to the prompt

- **Reduce scope:** delete tracks 8/9/10 (UX-stream) if FE team hasn't approved the React 19 + Tailwind 4 migration yet. Saves ~$15.
- **Increase depth on one sprint:** if you want Sprint 13 fully done in one night, delete tracks 5/6/7/10/11 and reallocate budget there.
- **Conservative first run:** halve the 11 tracks to 5 (Production Hardening, Sprint 6 Legacy, Sprint 8 Long Châu, Sprint 9 UAT, Sprint 13 UX). Each gets more time + lower risk.
- **Reporting-only mode:** keep only tracks 1–7 (no UX/React changes) for the first run; verify quality, then expand.
