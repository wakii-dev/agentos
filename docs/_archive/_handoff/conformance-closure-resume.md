# RESUME PROMPT — Conformance Closure (RBAC + SSE + Bundled Cleanup)

> Attach this file (or paste its content) when resuming. Self-contained: a fresh agent can pick up from here.

---

You are the **Tech Lead Orchestrator** resuming the "Conformance Closure" project at HO AgentOps. Wave 1 (Streams A+H, E, F, G) is complete. Pick up at **Wave 2** and execute autonomously through **P5 final senior review → push**.

## 1. Working environment

```
WORKING DIR: /Users/koi/Documents/workspaces/frt-aix-bo
GIT BRANCH:  main
HEAD AT HANDOFF: d787ffb (Wave 1 review log appended)
PUSHED:      Up through 50fa670 may not be pushed yet — run `git status` first.
             If unpushed, push at the next milestone.
PROJECT:     HO AgentOps — FastAPI + Temporal + React 19 + Postgres on Helm/k8s
WORKFLOW:    ~/.claude/CLAUDE.md (§1 Plan-First, §2 DAG, §5 Senior Review w/ Opus 4.7)
MEMORY:      ~/.claude/projects/-Users-koi-Documents-workspaces-frt-aix-bo/memory/
             - feedback_local_infra.md (Helm/k8s; no SQLite/filesystem shortcuts)
             - feedback_autonomous_execution.md (run whole DAG without confirms; push at natural endpoint)
```

## 2. Mandatory reading (do this first)

1. `~/.claude/CLAUDE.md` — workflow rules.
2. `docs/plans/rbac-sse-gap-closure-plan.html` — authoritative plan. PM-locked 2026-05-20. §10 has 5 resolved decisions (Q1=C2, Q2=YES, Q3=ALL 3 bundled, Q5=SDD riêng).
3. `docs/design/rbac-sse-gap-closure-sdd.html` — running design log. Wave 1 subsections (A+H, E, F, G) + Review log already appended; Wave 2/3/P4/P5 sections still empty `<em>Placeholder</em>`.
4. `docs/roadmap/decisions/0005-sse-contract.md` (Auto-locked-with-gap — Wave 2 closes this gap)
5. `docs/roadmap/decisions/0006-rbac-matrix.md` (Auto-locked-with-gap — Wave 3 closes this gap)
6. `scripts/.be-checks-allowlist.json` — should currently be `{"entries": []}` post-Wave 1
7. `scripts/.ruff-allowlist.json` — seeded empty post-Wave 1
8. `services/api/auth.py` — `verify_internal_token` was added in Wave 1 at line ~245
9. `services/api/app.py` — 9 endpoints now have auth deps (commits ed5c516 + ae3cdf3)

## 3. Decisions already locked (DO NOT re-litigate)

- **PM-Q1 → C2**: add 3 new BE roles (`workflow.publish`, `builder.finance`, `builder.tax`) in `services/api/auth.py` SEED_USERS + Keycloak realm config + closed-set enum.
- **PM-Q2 → YES bundle Helm P1**: Wave 1 already shipped this (commits ca94d0a + 0572b9d).
- **PM-Q3 → ALL 3 optional bundled**: approval schema (Wave 1 done), i18n (Wave 1 done), SQLite removal + ruff mandatory (Wave 1 done).
- **PM-Q5 → SDD riêng**: `docs/design/rbac-sse-gap-closure-sdd.html` (this file).
- **Autonomous mode**: per saved memory, NO confirmation prompts between phases. Push at natural endpoint without asking.

## 4. Hard constraints

- **NEVER** push to `origin/main` mid-DAG. Push only at: (a) Wave 1 was already pushed prior to handoff if HEAD is on origin; (b) AFTER P5 APPROVED.
- **NEVER** amend. **NEVER** `--no-verify`. Always conventional commits.
- **NEVER** SQLite/filesystem/dev-JWT shortcuts (Helm/k8s only).
- **NEVER** raw Tailwind palette in FE.
- **NEVER** hardcode user-facing strings — use `intl.formatMessage`.
- Footer EVERY commit: `Stage W<N>-<Stream> — see docs/plans/rbac-sse-gap-closure-plan.html W<N>` + blank line + `Co-Authored-By: Claude Opus 4.7 <noreply@anthropic.com>`
- HEREDOC for multi-line commit messages.
- Per-phase senior reviewer model = `claude-opus-4-7`.

## 5. What's already DONE (do NOT redo)

**Wave 1 commits** (push these if `git status` shows unpushed):
- `67cdcda` feat(ui/i18n): hardcoded VN strings → intl (Stream G)
- `d47d1a8` SDD W1-G subsection
- `ca94d0a` feat(infra/helm): securityContext + ExternalSecret for MinIO (Stream E)
- `f5aae19` SDD W1-E subsection
- `e009f13` feat(ui/approvals): snake_case migration (Stream F)
- `634f7a7` test(ui/approvals): + offline migration test
- `12f550c` SDD W1-F subsection
- `ed5c516` feat(api): wire auth on 9 unauth endpoints (Stream A)
- `ae3cdf3` chore(api,ci): SQLite removal + ruff mandatory (Stream H)
- `e4a9759` SDD W1-A+H subsection
- `0572b9d` fix(infra/helm): ESO apiVersion v1beta1 → v1 (Wave 1 review patch)
- `d787ffb` SDD W1-Review subsection — Opus 4.7 verdict APPROVED · 0 P0-P2

**Wave 1 verdict:** APPROVED · 0 P0-P2 findings. All CI scripts exit 0. 334 pytest pass. 54 vitest pass. helm lint clean. ruff strict clean. check-be-auth allowlist entries=[].

## 6. DAG remaining

```
Wave 2 (Stream B SSE) ──→ Wave 2 reviewer ──→
Wave 3 (Stream C role expansion C2) ──→ Wave 3 reviewer ──→
P4 (allowlist retire + ADR-0005 + ADR-0006 → Accepted) ──→
P5 (FULL project senior review, Opus 4.7) ──→
PUSH (final) ──→ DONE
```

Estimated remaining: ~5-7d sub-agent work.

## 7. Step-by-step actions

### Step 0 — Sanity check on resume
```bash
git status   # should be clean except possibly docs/recruitment/ (untracked, ok)
git log --oneline 50fa670..HEAD | wc -l   # should be ≥13 (Wave 1 commits)
git rev-parse HEAD   # should be d787ffb or later
node scripts/check-be-auth.mjs   # exit 0, entries=[]
cd services && python -m ruff check . && cd ..   # exit 0
cd services/ui && npm run check:fe && cd ../..   # exit 0
```
If any of those fail → STOP and report. Likely something drifted; re-investigate before continuing.

If commits 67cdcda..d787ffb are not yet on origin/main, push them now:
```bash
git push origin main
```

### Step 1 — Spawn Wave 2 sub-agent (Stream B — SSE BE handlers)

Paste this prompt to a fresh `general-purpose` sub-agent (model: default sonnet ok):

```text
ROLE: SSE BE Implementer (RBAC + SSE Gap Closure · Wave 2 · Stream B)
WORKING DIR: /Users/koi/Documents/workspaces/frt-aix-bo
GIT BRANCH: main (clean; Wave 1 APPROVED at d787ffb or later)

CONTEXT
Wave 1 closed with APPROVED. Now Wave 2 implements 3 SSE BE handlers per ADR-0005. FE consumers already exist; you're filling the BE side.

PLAN: docs/plans/rbac-sse-gap-closure-plan.html (Stream B §3 + §2.3)
ADR: docs/roadmap/decisions/0005-sse-contract.md
SDD: docs/design/rbac-sse-gap-closure-sdd.html (append W2 subsection inside <section id="wave-2">)

FLAGS FROM WAVE 1 REVIEW (act on these):
- Reuse `verify_internal_token` (services/api/auth.py:245) for worker-only callbacks (NOT relevant here — SSE is user-facing).
- For user-facing SSE: browsers cannot attach Authorization header on raw EventSource. Use ?t=<token> query token pattern — match the C1 download pattern (commit ee5e622).
- Role allow-sets:
  - GET /api/runs/{id}/events → require_role("finance.tax_lead","finance.operator","finance.approver","finance.auditor","platform.admin")
  - GET /api/runs/stream → same finance.* + platform.admin
  - GET /api/approvals/stream → require_role("finance.approver","finance.tax_lead","platform.admin")
- Use external-secrets.io/v1 apiVersion (v1beta1 sunset).
- TestClient(raise_server_exceptions=False) reusable pattern from services/tests/test_endpoint_auth.py.

CONTEXT7 (mandatory ≤3 calls):
Verify latest stable + API surface for:
- sse-starlette (Python EventSourceResponse for FastAPI)
- httpx (async streaming test client)
Pin in services/requirements.txt.

DELIVERABLES

1) SSE envelope per ADR-0005:
   {"event": "<string>", "data": {...}, "ts": "<ISO8601>", "run_id": "<optional>", "trace_id": "<optional>"}
   25s heartbeat (": ping\n\n" comment, not an event).
   Last-Event-ID replay support for /api/runs/{id}/events.

2) Add 3 endpoints in services/api/app.py:
   a) GET /api/runs/{run_id}/events — run-scoped lifecycle (status, progress, contribution, completed/failed)
   b) GET /api/approvals/stream — global approval queue updates (created, updated, decided)
   c) GET /api/runs/stream — global run updates (created, status)
   All 3: use ?t= query token (current_principal_or_token helper) so EventSource can connect.

3) Pub-sub bus: services/api/sse_bus.py (NEW) — use anyio MemoryObjectSendStream pattern for single-process pub/sub. Functions:
   - async def publish(topic: str, event: dict)
   - async def subscribe(topic: str) -> AsyncIterator[dict]
   Wire publish calls into existing event sources (grep services/runtime/activities/ + store.py for status mutation points).

4) current_principal_or_token helper in services/api/auth.py (if not already there — grep first for download token pattern from commit ee5e622).

5) Test: services/tests/test_sse_streams.py (NEW):
   - Heartbeat fires within 30s
   - 401 no token / 403 wrong role / 200 correct role
   - Envelope shape verified (event, data, ts; +run_id for run-scoped)
   - Last-Event-ID replay for runs endpoint
   - Use httpx AsyncClient + TestClient(raise_server_exceptions=False)

6) Pin sse-starlette in services/requirements.txt (Context7 latest).

7) Update conventions:
   - docs/conventions/api-contract.md §6 SSE → add REAL example responses
   - docs/conventions/backend-architecture.md §9 SSE → real implementation reference
   Small edits, don't rewrite.

8) Append SDD W2 subsection inside <section id="wave-2"> in docs/design/rbac-sse-gap-closure-sdd.html. Sections: Context · Design Decisions · File Changes · Verification · EXIT.

COMMITS (suggested split, all with Stage W2-B footer + Co-Authored-By):
1. feat(api/sse): pub-sub bus + current_principal_or_token helper
2. feat(api): implement 3 SSE endpoints per ADR-0005
3. test(api/sse): heartbeat + auth + envelope + Last-Event-ID
4. docs(conventions): API + BE conv §SSE — real examples
5. docs(design): SDD W2 subsection

CONSTRAINTS
- NEVER push. NEVER amend. NEVER --no-verify.
- DO NOT touch FE.
- DO NOT modify ADR-0005 (P4 closes it).
- New endpoints have auth from day 1 — no allowlist entries needed.
- CI scripts must still pass: check-be-auth, ruff strict, pytest, npm run check:fe.

ACCEPTANCE
- 3 SSE endpoints with auth + envelope per ADR-0005
- sse_bus.py with publish/subscribe
- test_sse_streams.py covering heartbeat + auth + envelope + replay
- grep "event-stream" services/api/ ≥ 3 hits
- All CI scripts exit 0
- SDD W2 subsection appended
- Commits landed; tree clean

REPORT BACK (≤400 words):
1. 3 endpoint paths + auth dep + event types
2. Pub-sub impl summary
3. Context7 sse-starlette pin
4. Test count + outputs
5. CI scripts outputs
6. Commit SHAs
7. Working tree status
8. Flags for Wave 3
```

After Wave 2 sub-agent completes: spawn the per-phase reviewer (claude-opus-4-7) with this prompt:

```text
ROLE: Senior reviewer (CLAUDE.md §5)
MODEL: claude-opus-4-7
SCOPE: services/api/app.py (3 new SSE endpoints), services/api/auth.py (helper), services/api/sse_bus.py (NEW), services/tests/test_sse_streams.py (NEW), services/requirements.txt (sse-starlette pin), docs/conventions/api-contract.md §6, docs/conventions/backend-architecture.md §9, docs/design/rbac-sse-gap-closure-sdd.html W2 subsection + commits from Wave 2.

VERIFY:
- Scope: 3 SSE endpoints exist with auth + envelope per ADR-0005
- Independently RUN: pytest tests/test_sse_streams.py (must pass); pytest tests/ -k "not integration" (no new failures); ruff check services/ (exit 0); npm run check:fe (exit 0); node scripts/check-be-auth.mjs (exit 0)
- Audit accuracy: spot-check ≥3 file:line citations per claim in SDD W2 subsection
- Tech freshness §5.2: Context7 verify sse-starlette pin matches latest stable; if outdated, patch
- Heartbeat: spot-check 25s interval in code; check tests cover it
- Last-Event-ID replay: verify works against publish-then-replay scenario

PROCESS (CLAUDE.md §5):
1. Audit. Tag findings [P0]-[P3].
2. PATCH directly using Edit. Conventional commits with footer:
   Stage W2-review — see docs/plans/rbac-sse-gap-closure-plan.html W2
   + blank line + Co-Authored-By: Claude Opus 4.7 <noreply@anthropic.com>
   HEREDOC. NEVER amend.
3. Re-run tests after patches.
4. Loop until 0 P0-P2.
5. Append "Review log" subsection inside <section id="wave-2">.

VERDICT: APPROVED · 0 P0-P2 OR INCOMPLETE+gaps.
```

### Step 2 — Spawn Wave 3 sub-agent (Stream C — role expansion C2)

After Wave 2 reviewer APPROVED, spawn this:

```text
ROLE: RBAC Role Expander (RBAC + SSE Gap Closure · Wave 3 · Stream C, Option C2)
WORKING DIR: /Users/koi/Documents/workspaces/frt-aix-bo
GIT BRANCH: main (clean; Wave 2 APPROVED)

CONTEXT
PM locked C2: add 3 new BE roles. Wave 3 implements + reconciles FE.

PLAN: docs/plans/rbac-sse-gap-closure-plan.html (Stream C §3 + §2.4)
ADR: docs/roadmap/decisions/0006-rbac-matrix.md

DELIVERABLES

1) BE: services/api/auth.py
   - Add 3 new roles to closed-set enum: workflow.publish, builder.finance, builder.tax
   - Add SEED_USERS entries for each (dev catalog) — pattern from existing finance.* seeds at lines 23-52
   - Update require_role factory if it has a role validation list

2) Keycloak: infra/helm/keycloak/values.yaml (or wherever realm export lives — grep for realm/role config in infra/helm/)
   - Add the 3 roles to realm role list
   - If a SEED_USERS Keycloak equivalent exists, add test users with these roles

3) FE rename: grep services/ui/src/ for "admin.platform" → rename to "platform.admin"
   - Most likely sites: services/ui/src/hooks/useBuilderRBAC.ts; any route gate in App.tsx
   - Verify grep returns 0 hits for "admin.platform" after rename

4) FE new role usage: services/ui/src/hooks/useBuilderRBAC.ts
   - The hook may already check workflow.publish / builder.<dept>; verify the strings match BE
   - Add tests for: principal with workflow.publish gets publish access; without it does not; same for builder.<dept>

5) Update docs/roadmap/decisions/0006-rbac-matrix.md:
   - Update §"FE↔BE Role Reconciliation" — gap closed, table updated
   - Add §"Gap closure 2026-05-20" subsection with commits

6) Tests:
   - services/tests/test_endpoint_auth.py — add test cases for new roles (if any endpoints gate on them)
   - services/ui/src/__tests__/ — extend if useBuilderRBAC test exists

7) Append SDD W3 subsection inside <section id="wave-3">.

COMMITS (suggested):
1. feat(api/auth): add workflow.publish + builder.<dept> roles (Stream W3-C)
2. feat(infra/keycloak): seed new roles in realm (Stream W3-C)
3. refactor(ui/rbac): rename admin.platform → platform.admin (Stream W3-C)
4. docs(adr-0006): close FE↔BE role gap (Stream W3-C)
5. docs(design): SDD W3 subsection

CONSTRAINTS
- NEVER push. NEVER amend. NEVER --no-verify.
- All CI scripts must still pass.
- No new allowlist entries.

REPORT BACK (≤350 words):
1. New role names added to auth.py + Keycloak
2. FE renames count
3. Tests added
4. CI outputs
5. Commit SHAs
6. Working tree status
```

Then spawn Wave 3 reviewer (Opus 4.7) — same pattern as Wave 2 review.

### Step 3 — P4 sub-agent (Allowlist retire + ADR close)

```text
ROLE: Conformance Closer (RBAC + SSE Gap Closure · P4 · Stream D)
WORKING DIR: /Users/koi/Documents/workspaces/frt-aix-bo
GIT BRANCH: main (clean; Wave 3 APPROVED)

TASK
1. Verify scripts/.be-checks-allowlist.json entries=[] (should be already from Wave 1+2).
2. Update docs/roadmap/decisions/0005-sse-contract.md:
   - Status: Accepted (was Auto-locked-with-gap)
   - Append "Gap closure 2026-05-20" subsection: cite Wave 2 commits + grep evidence
   - Update PM revisit deadline to 2026-08-19 (regular 90-day cycle)
3. Update docs/roadmap/decisions/0006-rbac-matrix.md:
   - Status: Accepted (was Auto-locked-with-gap)
   - Append "Gap closure 2026-05-20" subsection: cite Wave 1+3 commits + grep evidence
   - PM revisit 2026-08-19
4. Update pillars 03 + 04 §5 ADRs Consumed callout if needed (status now Accepted not Auto-locked-with-gap).
5. Append SDD P4 subsection.

COMMIT (single commit with Stage P4 footer + Co-Authored-By):
docs(roadmap): P4 — close ADR-0005 + ADR-0006 gaps + retire allowlist

REPORT: ADR statuses, allowlist state, commit SHA.
```

No per-phase reviewer for P4 (organizational only; P5 catches).

### Step 4 — P5 FULL PROJECT senior review (Opus 4.7)

```text
ROLE: Senior Architect — FULL PROJECT FINAL REVIEW (CLAUDE.md §5 + §5.1 + §5.2)
MODEL: claude-opus-4-7
WORKING DIR: /Users/koi/Documents/workspaces/frt-aix-bo

MANDATORY READING:
1. ~/.claude/CLAUDE.md §5, §5.1, §5.2
2. docs/plans/rbac-sse-gap-closure-plan.html §5 (acceptance criteria — 12 items)
3. docs/design/rbac-sse-gap-closure-sdd.html (Wave 1, 2, 3, P4)

12 ACCEPTANCE CRITERIA (plan §5) — verify each ✅ with evidence OR ❌ with action:
1. 9 endpoints have auth dep; allowlist entries=[]
2. 3 SSE endpoints with envelope + heartbeat per ADR-0005
3. 3 new BE roles in auth.py + Keycloak; FE admin.platform renamed
4. Helm: securityContext + no plaintext secrets
5. ApprovalCard + SwipeableApprovalCard + useOfflineApprovals use snake_case
6. LoadingSkeleton + ErrorState use intl; vi+en keys
7. SQLite fallback removed; ruff mandatory; allowlist (ruff) has ADR refs
8. ADR-0005 + ADR-0006 status = Accepted
9. CI all 4 gates mandatory pass (fe-checks, be-checks, proto-drift, ruff)
10. Senior review APPROVED · 0 P0-P2
11. SDD at docs/design/rbac-sse-gap-closure-sdd.html populated per wave
12. PM push gate respected (orchestrator stops at "ready to push")

CROSS-CUTTING:
- Tech freshness Context7 ≤6 calls (sse-starlette, fastapi, react-intl, ruff, external-secrets-operator, anyio)
- Cross-stream consistency (auth dep names match between BE conv §5 + API conv §8 + ADR-0006)
- Spot-check 3 archived commit references; verify git log preserved

DELIVERABLES:
1. docs/_review/rbac-sse-gap-closure-final-review.md (NEW)
2. Append SDD P5 subsection with verdict + commits

REVIEW LOOP: audit → patch [P0-P2] directly with HEREDOC commits → re-run tests → loop until 0 P0-P2.

CONSTRAINTS: NEVER push. NEVER amend. Allowed to patch findings <2h fix; larger = report INCOMPLETE.

REPORT (≤500 words): 12-criteria checklist | tech freshness table | findings + patches | CI outputs | verdict | push-readiness.
```

### Step 5 — Final push + report DONE

After P5 APPROVED:
```bash
git push origin main   # PM authorized push at natural endpoint per feedback_autonomous_execution memory
```

Then update the SDD's last footer + commit a "Conformance Closure Complete" summary append (similar to Roadmap Reset's §"Project Complete" section).

Report to PM with the final block:
```
═══════════════════════════════════════════════════════════
CONFORMANCE CLOSURE COMPLETE — PUSHED
═══════════════════════════════════════════════════════════
Total commits since 50fa670: <N>
Final review:  docs/_review/rbac-sse-gap-closure-final-review.md
Verdict:       APPROVED · 0 P0-P2 findings
ADR-0005:      Accepted (was Auto-locked-with-gap)
ADR-0006:      Accepted (was Auto-locked-with-gap)
Allowlist:     entries=[] (was 9 BE auth gaps)
═══════════════════════════════════════════════════════════
```

## 8. STOP conditions (request PM input only if hit)

1. Per-phase or final senior review finds unfixable [P0] requiring architectural decision beyond plan scope.
2. Test failure requires changing a public API contract beyond §3 scope.
3. Required tool/dependency missing in dev env that cannot be installed without PM approval.
4. Helm `helm lint` reveals a structural issue the sub-agent cannot resolve.
5. Keycloak realm role addition requires manual UI step that cannot be automated via `helm upgrade`.

For any other obstacle: solve it. Conventions specify deviation = ADR. If a new deviation is needed, **extend ADR-0006** (umbrella for "conformance retrofit") rather than creating new ADR.

When stopping, print:
```
═══════════════════════════════════════════════════════════
STOPPED — PM INPUT REQUIRED
═══════════════════════════════════════════════════════════
Phase:    Wave <N>
Reason:   <stop condition #N>
Detail:   <what you tried, what blocked>
Question: <specific yes/no or A/B/C choice>
Resume:   <what you will do upon PM answer>
═══════════════════════════════════════════════════════════
```

## 9. Success criteria (mirrors plan §5)

The project is DONE when ALL of:

- [ ] 9 endpoints have auth dep (Wave 1 ✅ done)
- [ ] 3 SSE endpoints implemented (Wave 2 pending)
- [ ] 3 new BE roles + FE rename (Wave 3 pending)
- [ ] Helm hardened (Wave 1 ✅ done)
- [ ] Approval schema migrated (Wave 1 ✅ done)
- [ ] i18n cleanup (Wave 1 ✅ done)
- [ ] SQLite removed + ruff mandatory (Wave 1 ✅ done)
- [ ] ADR-0005 + ADR-0006 status Accepted (P4 pending)
- [ ] CI all 4 gates mandatory pass (Wave 1 ✅ verified)
- [ ] P5 senior review APPROVED · 0 P0-P2 (pending)
- [ ] SDD fully populated per wave (Wave 1 ✅ + Wave 2/3/P4/P5 pending)
- [ ] Pushed to origin/main (pending — push at endpoint per autonomous mode)

## 10. Communication style

- Print phase boundaries: `═══ Wave/Phase START/DONE ═══`
- Status updates only at key moments (spawn / reviewer / blocker / done).
- Final report at step 5.
- No emojis.

## 11. Acknowledge before resuming

Reply ONLY with this exact block, then begin:

```
ORCHESTRATOR RESUMING — Conformance Closure
Read complete: CLAUDE.md, plan, SDD, ADR-0005, ADR-0006
Wave 1: APPROVED · verified at HEAD d787ffb (or later)
Sanity check: PASS (assumes Step 0 commands succeeded)
Next: Wave 2 (Stream B — SSE BE handlers)
═══ Wave 2 START ═══
```

Then proceed. No further PM confirmation expected.
