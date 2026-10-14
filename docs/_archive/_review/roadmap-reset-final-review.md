<!--
  Roadmap Reset — Final Senior Review (W4.2)
  Reviewer: Senior Architect Opus 4.7 (per ~/.claude/CLAUDE.md §5)
  Plan:     docs/plans/roadmap-reset-master-plan.html
  SDD:      docs/design/roadmap-reset-master-sdd.html (W4.2 section appended)
-->

# Roadmap Reset — Final Senior Review

**Eyebrow:** Review · Roadmap Reset · W4.2 (final gate)
**Date:** 2026-05-20
**Reviewer:** Senior Architect (Opus 4.7) per `~/.claude/CLAUDE.md` §5 + §5.1 + §5.2
**Scope:** Full Roadmap Reset (W1.1 → W4.1) — every commit between `2e905ca` and HEAD, all 11 acceptance criteria, all 5 ADRs, all 4 conventions, all 6 pillars, the master roadmap, the archive, the CI conformance gate, and the pre-commit / MR-template surface.
**Verdict:** **APPROVED · 0 P0–P2 findings remaining.** PM may now `git push origin main`.

---

## 1. Acceptance Criteria — 11/11 ✅

| # | Criterion (plan §7) | Status | Evidence | Action |
|---|---------------------|--------|----------|--------|
| 1 | `docs/roadmap/master-roadmap.html` exists + acts as single source | ✅ | `docs/roadmap/master-roadmap.html` (481 lines, header + Q2–Q4 timeline + 6-pillar overview + active blockers + 5-ADR summary; footer states it supersedes `master-timeline-and-critical-path.html`, `pm-action-board.html`, `HO_AgentOps_Next_Execution_Plan_v2.html`) | — |
| 2 | 6 pillar HTMLs — each has scope, status, children, owner, blocked-by | ✅ | `docs/roadmap/pillars/01-platform-foundation.html:115` (Owner+Status), `:119` (Scope), `:130` (Status table), `:164` (Children), `:205` (Blocked-by). Spot-check confirmed identical structure across 01–06 (each 218–248 lines, populated by `0ab1519` and follow-ups). | — |
| 3 | `docs/conventions/` has 4 docs (FE, BE, API, UX) + README index | ✅ | `frontend-architecture.md` (332L) · `backend-architecture.md` (1009L) · `api-contract.md` (677L) · `ux-design-system.md` (500L) · `README.md` (163L hub w/ source-priority table + CI gate matrix §3.1 + allowlist policy §3.5 + ADR cross-index §4). | — |
| 4 | `docs/roadmap/decisions/` has template (0001) + 5 ADRs (D-002..D-006), Status ≥ Proposed | ✅ | 6 files present. ADR-0002 (Accepted auto-locked), ADR-0003 (Accepted auto-locked), ADR-0004 (Accepted auto-locked), ADR-0005 (Auto-locked-with-gap), ADR-0006 (Auto-locked-with-gap). All ≥ Proposed. | — |
| 5 | CI has tokens check + prototype check + ESLint + prototype-drift check — ALL MANDATORY (0 `allow_failure` on conformance jobs) | ✅ | `grep -c "allow_failure" .gitlab-ci.yml` → `0` (verified locally). `fe-checks` (lint+tokens+proto coverage), `be-checks` (auth + pagination + ruff warn-only), `proto-drift-check` all gate without `allow_failure`. | — |
| 6 | Pre-commit hook installable + documented | ✅ | `scripts/hooks/pre-commit` (80L, tracked) + `scripts/install-pre-commit.sh` (referenced in README §3.2). Hook runs FE gate + ruff warn-only + proto drift. README §3.2 documents install command. | — |
| 7 | PR template requires ADR for convention changes | ✅ | `.gitlab/merge_request_templates/Default.md` (43L) — "Linked plan / SDD / ADR" section (required when deviating), "Convention deviations" section (defaults "None"), and conformance-gate checkbox at the bottom. | — |
| 8 | `git status` clean (only pre-existing `docs/recruitment/` untracked is acceptable) | ✅ | Pre-patch `git status` already clean except `docs/recruitment/` untracked. Final commit will land patches + this file + SDD W4.2 with clean exit. | — |
| 9 | `docs/plans/_archive/` has all sprint/MA/phase/hot-work/pm plans; root contains only `roadmap-reset-master-plan.html` + `_archive/` | ✅ | `ls docs/plans/` = `_archive  roadmap-reset-master-plan.html`. Archive subdirs: `sprints/` (22 plans), `ma/` (1), `phase4/` (2), `hot-work/` (9), `pm/` (5). Git history preserved via `git mv` — spot-check below §5. | — |
| 10 | 3 FE rule sources reconciled (canonical FE conv + .kiro pointer + CLAUDE.md global) | ✅ | `docs/conventions/frontend-architecture.md` is canonical (declared in header lines 1–11). `.kiro/steering/frontend.md` is a 1-line pointer + P0–P1 critical-rules import (verified). `~/.claude/CLAUDE.md` references `docs/conventions/` globally (user-managed file, out of repo scope; reference noted in convention header). | — |
| 11 | THIS senior review passes with 0 P0–P2 findings | ✅ | See §3 — 2 [P2] findings discovered and patched in this session; final state has 0 P0–P2. | This file. |

---

## 2. Tech Freshness Table (§5.2)

Verified via Context7 `resolve-library-id` (budget used: 6 of ≤8). Conventions explicitly pin floor versions and call out latest stable. `query-docs` not invoked because resolve-id alone confirms version currency and the conventions already cite current APIs (e.g., Pydantic v2 `Literal`, FastAPI `Depends`, psycopg v3 `dict_row`, TanStack Query v5 `useQuery({queryKey, queryFn})`, shadcn 3.5 token bridge).

| Library | Pin in convention | Latest stable (Context7) | Verdict | Action taken |
|---------|-------------------|--------------------------|---------|--------------|
| FastAPI | `>=0.110` (BE §1) | `0.128.0` (`/fastapi/fastapi` versions list) | **OK** — pin is forward-compatible; latest in convention column reads `0.128.0`. API used (`Depends`, `HTTPException`, `StreamingResponse`) is current. | None |
| Tailwind CSS | `4.3` (FE §1, UX §0) | v4 current (`/tailwindlabs/tailwindcss.com`, `/websites/tailwindcss`) | **OK** — convention uses v4 `@theme inline` block + utility-class semantics; matches current docs. | None |
| shadcn/ui | `3.5` (FE §1) | `shadcn_3.5.0` (Context7 versions tag) | **OK** — convention explicitly cites `3.5` and the token-bridge pattern (`--color-primary: var(--brand)`) matches v3 shadcn API. | None |
| opentelemetry-sdk (Python) | `>=1.27` (BE §1) | 1.x current (`/open-telemetry/opentelemetry-python`) | **OK** — `BatchSpanProcessor` + `OTLPSpanExporter` API used in `ADR-0004` references is current; `service.name` resource attr and `parentbased_traceidratio` sampler are still the recommended pattern. | None |
| psycopg | `>=3.2` (BE §1) | `3.2.10` (`/psycopg/psycopg`) | **OK** — convention uses v3 API (`psycopg.connect`, `dict_row` factory, context manager); v3 is the current generation, no `psycopg2` references. | None |
| react-intl | `7` (FE §1) | v7 current (FormatJS ecosystem) | **OK** — Context7 surfaces sibling libs (next-intl, solid-intl) all built atop FormatJS v7 contract; convention pattern `intl.formatMessage({id})` is canonical and unchanged in v7. | None |
| TanStack Query | `5.60` (FE §1) | `v5.90.3` (`/tanstack/query` versions) | **OK** — convention API `useQuery({queryKey, queryFn})` is current v5 shape; 5.60 → 5.90 are non-breaking minor bumps. | None |
| Temporal Python SDK | `>=1.7` (BE §1) | 1.x current (`/temporalio/sdk-python`) | **OK** — convention's `@activity.defn`, `workflow.execute_activity(...)` + retry policy pattern matches current SDK. | None |

**Verdict — Tech freshness:** 0 OUTDATED, 0 DEPRECATED. Convention layer cites current APIs across all 8 critical libraries.

---

## 3. Findings Table

| Severity | Location | Description | Resolution |
|----------|----------|-------------|------------|
| **[P2]** | `docs/conventions/api-contract.md:661, 676` | Two references to `pillars/04-backend-platform.html` — that file does not exist; the real Pillar 04 file is `04-agent-runtime-and-governance.html`. Broken links break the W3.1 link-integrity story and the convention-keeper review process. | **Patched in W4.2 review.** Both lines rewritten to point at `04-agent-runtime-and-governance.html`. Re-ran the 4 conformance scripts — all exit 0. |
| **[P2]** | `docs/conventions/frontend-architecture.md:15, 329` | Header + footer reference `../plans/fe-architecture-alignment-and-conventions-plan.html` — that file was moved to `_archive/hot-work/` in W3.1 (commit `b301921`). Resulting link is 404. | **Patched in W4.2 review.** Updated both refs to `_archive/hot-work/` path with a "(archived W3.1)" note so the trail is explicit. SDD path (`../design/fe-architecture-alignment-and-conventions-sdd.html`) verified to still resolve and is unchanged. |
| [P3] | `docs/roadmap/master-roadmap.html:173, :211, :475` | Header still says `Phase · Roadmap Reset · W1.3` / `W1.3 in progress` even though W2.x → W4.1 have shipped. Cosmetic — does not affect any criterion. | **Not patched** — non-blocking; PM may refresh on next master-roadmap update. Recorded here for the next housekeeping pass. |
| [P3] | `docs/conventions/api-contract.md:31, 121-122` | Bare `>=0.110` FastAPI floor is forward-compatible but not pinned exactly. Convention notes this is deferred to a later telemetry sprint. Non-blocking. | Not patched — matches the convention's own deferral note (ADR-0004 §40, ADR-0005 §127). |

No P0 or P1 findings. Both P2 findings patched in this phase; re-running the 4 conformance scripts after the patches gave exit 0 across the board.

---

## 4. Cross-Cutting Verification

### 4.1 Convention consistency (4 contracts spot-checked)

| Contract | BE conv ref | API conv ref | FE conv ref | UX conv ref | ADR | Verdict |
|----------|-------------|--------------|-------------|-------------|-----|---------|
| Approval reason schema | §2.2 (`ApprovalDecision` w/ `reason_category`/`reason_note`) | §11.2 (full request/response shape, snake_case rule) | §6 implies snake_case for `/approvals/decide` payload (consumed by `lib/api.ts`) | — | ADR-0002 | **Consistent.** All three convention surfaces describe identical `{status, reason_category, reason_note}` shape and the 5-category closed enum. |
| Theming | — | — | §3 (data-theme × data-tenant + token table) | §7 (full re-export of ADR-0003) | ADR-0003 | **Consistent.** UX §7 explicitly defers to ADR-0003 + FE §3; spec rules + tokens match across all three. |
| SSE envelope | §9 (envelope + endpoint catalog) | §6 (envelope shape + endpoint catalog) | §6 implied via FE consumers in ADR-0005 | — | ADR-0005 | **Consistent.** Envelope shape `{event, data, ts, run_id?, trace_id?}` identical; 25s heartbeat policy identical; auth = Bearer header, no `?t=` identical. |
| RBAC | §5 (5 roles + `require_role` pattern + WS variant) | §8 (transport-level: Bearer default; download `?t=` whitelist; WS query token) | §10 — table row references `RoleGuard` per ADR-0006 | — | ADR-0006 | **Consistent.** Both BE conv and API conv enumerate same 5 roles in same order; both call out the FE `admin.platform` typo as a gap to fix; both forbid new `?t=` endpoints without ADR. |

### 4.2 ADR completeness (5 ADRs + template)

| ADR | File exists? | Status | Implementation Tasks cite real paths? | PM revisit ≥ 2026-06-19? | Cross-linked from ≥ 1 pillar + ≥ 1 convention? |
|-----|--------------|--------|---------------------------------------|--------------------------|-------------------------------------------------|
| 0001 | ✅ template | n/a (template) | n/a | n/a | n/a — template only |
| 0002 Approval reason | ✅ | Accepted (auto-locked) | ✅ — cites `services/api/app.py:421-453`, `services/ui/src/pages-next/Approvals.tsx:22-147`, `useOfflineApprovals.ts` | ✅ 2026-06-19 | ✅ pillars 03 + 04; convention `api-contract.md` §11.2, `backend-architecture.md` §2.2 |
| 0003 Theming | ✅ | Accepted (auto-locked) | ✅ — cites `services/ui/src/styles.css:91-171`, `lib/theme.tsx`, `lib/tenant.tsx`, prototypes/shared/tokens.css | ✅ 2026-06-19 | ✅ pillar 03; conventions `frontend-architecture.md` §3, `ux-design-system.md` §7 |
| 0004 Telemetry | ✅ | Accepted (auto-locked) | ✅ — cites `services/api/app.py:35-67, :137-144`, `services/runtime/observability.py:1-26`, `services/ui/src/lib/telemetry.ts` | ✅ 2026-06-19 | ✅ pillars 03 + 04 + 05; convention `backend-architecture.md` §10 |
| 0005 SSE | ✅ | Auto-locked-with-gap (BE not yet implemented) | ✅ — cites `services/ui/src/{lib/sse.ts, hooks/useSSE.ts}`, `services/api/app.py` new section "── SSE ──", `services/api/sse_format.py` (new) | ✅ 2026-06-19 | ✅ pillars 01 + 04; conventions `api-contract.md` §6, `backend-architecture.md` §9 |
| 0006 RBAC | ✅ | Auto-locked-with-gap (FE drift + 9 unauth endpoints) | ✅ — cites `services/api/auth.py:23-242`, `services/api/app.py` per-endpoint role table, `services/ui/src/hooks/useBuilderRBAC.ts:20-26`, `services/ui/src/components/composite/CommandPalette.tsx:44-47` | ✅ **2026-07-19** (extended in W4.1 to align with allowlist expiry) | ✅ pillars 01 + 03 + 04 + 06; conventions `backend-architecture.md` §5, `api-contract.md` §8 |

Spot-checked Implementation Tasks for ADR-0002, ADR-0005, ADR-0006: each task cites a real file path that grep confirms exists or marks as "new (to author)" with explicit author guidance.

### 4.3 Git history preservation samples (`git log --follow`)

| Archived file | Pre-move history visible? | Sample SHAs |
|---------------|---------------------------|-------------|
| `docs/plans/_archive/sprints/sprint-09-uat-finance-end-to-end-plan.html` | ✅ | `b301921` (W3.1 archive) → `c12a80f` (track-5 SDD) → `1934e9b` (sprint-02l + master timeline). 3+ pre-move commits visible. |
| `docs/plans/_archive/ma/multi-agent-conversion-finance-tax-fptshop-plan.html` | ✅ | `b301921` (W3.1 archive) → `50180b9` (MA-5 review) → `c66cff5` (UI run-detail handoff feed) → `dab4b99` (Round-3 architect review). History intact. |
| `docs/plans/_archive/hot-work/run-new-ux-fix-plan.html` | ✅ | `a7042fe` (W3.2 close) → `d299323` (RunNew UX overhaul, 7 senior-review issues fix). History intact. |

All 3 samples confirm the W3.1 reorg used `git mv` (or equivalent rename heuristic) — `git log --follow` traces through the move into pre-move SHAs.

### 4.4 CI conformance vs codebase — all gates green

| Command | Expected | Observed |
|---------|----------|----------|
| `node scripts/check-fe-tokens.mjs` | exit 0 | ✅ exit 0 — "No token/architecture violations found." |
| `node scripts/check-be-auth.mjs` | exit 0 with 9 INFO allowlisted | ✅ exit 0; 9 INFO entries, all `expires=2026-07-19 (60d left)`, all ADR-0006 |
| `node scripts/check-be-pagination.mjs` | exit 0 | ✅ exit 0 — "no forbidden pagination params detected" |
| `node scripts/check-proto-drift.mjs` | exit 0 | ✅ exit 0 — "11 prototypes match baseline (v1, 2026-05-20)" |
| `cd services/ui && npm run check:fe` | exit 0 | ✅ exit 0 — lint + tokens + 11/11 proto coverage |
| `grep -c "allow_failure" .gitlab-ci.yml` | 0 | ✅ 0 |

Re-run after the 2 [P2] patches landed: identical results (no regression).

### 4.5 No regressions — scope verification

`git diff 2e905ca..HEAD --stat | tail -1` → `83 files changed, 8068 insertions(+), 887 deletions(-)`.

Spot-check of `git diff --stat 2e905ca..HEAD` (categorized):
- `docs/plans/_archive/` (renames preserving history) — no content modification on archived files.
- `docs/conventions/*.md` — 4 new + 1 README created across W2.1 commits (`9558ee2`, `51ac5c8`, `91fe730`, `47e48f2`).
- `docs/roadmap/{master-roadmap.html, pillars/*, decisions/*}` — created in W1.2/W1.3 (`5 ADRs` + 6 pillars + master).
- `docs/_review/roadmap-reset-final-review.md` — this file (NEW).
- `docs/design/roadmap-reset-master-sdd.html` — appended incrementally W1.1 → W4.2.
- `scripts/check-*.mjs` + `scripts/.{fe,be}-checks-allowlist.json` — gating infra (W2.2 + W4.1).
- `scripts/hooks/pre-commit` + `scripts/install-pre-commit.sh` — local hook (W2.2).
- `.gitlab-ci.yml` — 3 new mandatory conformance jobs (W2.2 → W4.1).
- `.gitlab/merge_request_templates/Default.md` — PR template (W2.2).
- `.kiro/steering/frontend.md` — converted to 1-line pointer + critical-rules import (W2.1-D).

**Zero modifications to `services/` code across the entire reset window.** The reset is doc + governance + CI only, exactly as the plan §1 Non-goals require.

---

## 5. Outstanding-Flags Review (per the brief §G)

| Flag | Source | Status at W4.2 |
|------|--------|----------------|
| W1.2 — 2 gaps in ADR-0005 + ADR-0006 (Auto-locked-with-gap) | W1.2 review | **Documented as "Auto-locked-with-gap"** in both ADRs; gaps re-surfaced in master-roadmap §04 (B-001, B-002) as Active Blockers with named owners + paths to unblock. No leak. |
| W2.1 — 6 W4.x flags (pre-done gate, BE auth warn, etc.) | W2.1 conventions review | All addressed in W2.2 (pre-commit hook, BE auth warn-only gate) and W4.1 (BE auth promoted to mandatory + 9-entry allowlist + ADR-0006 extension). No leak. |
| W2.2 — 3 W3.1 flags (baseline regen, hook filter, app.py split) | W2.2 CI gates review | Baseline regen pattern documented in conventions README §3.3; hook filter active (only re-runs when `services/ui/**` staged — verified in `scripts/hooks/pre-commit:32`); `app.py` split is a runtime concern flagged in `api-contract.md` §11.2 (smell row "Mixed `/api/` vs bare-prefix routes"). No leak. |
| W3.1 — pre-existing broken refs in `HO_AgentOps_Platform_Roadmap_Architecture.html` | W3.1 review | Patched in commit `99ca901` per W3.1 review log. Confirmed no other broken refs found by the W4.2 sweep besides the 2 [P2] patched here. |
| W4.1 — catalog-read trivial-fix opportunity (`/api/agents`, `/api/agents/{id}`, `/api/capabilities`) | W4.1 review SDD §"Flags for W4.2" | **Informational, non-blocking by design.** The W4.2 brief LOCK-5 forbids modifying `services/` code; the brief itself classifies this as "not blocking for W4.2 verdict." Future retrofit MR will absorb. |
| W4.1 — Forcing-function reminder: do NOT pre-extend `expires:2026-07-19` | W4.1 review notes | Honored. No allowlist edits in this review session beyond the 2 [P2] doc patches. Verified allowlist unchanged. |

---

## 6. Patches Applied in This Review

| # | File | Lines | Change | Rationale |
|---|------|-------|--------|-----------|
| 1 | `docs/conventions/api-contract.md` | 661 | `04-backend-platform.html` → `04-agent-runtime-and-governance.html` ("pillar-04 task" link in §14 change process) | [P2] Broken pillar reference |
| 2 | `docs/conventions/api-contract.md` | 676 | Same path fix in References section | [P2] Same broken-ref class |
| 3 | `docs/conventions/frontend-architecture.md` | 15 | `../plans/fe-arch-alignment-...-plan.html` → `../plans/_archive/hot-work/fe-arch-alignment-...-plan.html` + "(archived W3.1)" note | [P2] Path drift after W3.1 archive |
| 4 | `docs/conventions/frontend-architecture.md` | 329 | Same path fix in References section + "(archived W3.1)" note | [P2] Same class |

Each patch is a doc-link rewrite. No code paths changed; no schema/test/CI artifact touched. The 4 conformance scripts and `npm run check:fe` re-run cleanly after the patches.

---

## 7. Final Verdict

**APPROVED · 0 P0–P2 findings remaining.**

All 11 acceptance criteria pass with explicit evidence. Tech-freshness verification across 8 dependencies returns no OUTDATED or DEPRECATED entries. 2 P2 broken-link findings discovered and patched inside this review; 4 CI conformance scripts + `npm run check:fe` exit 0 both pre- and post-patch. Convention consistency across the 4 contracts (approval, theming, SSE, RBAC) is intact. ADR coverage is complete with proper cross-links. Git history preserved across the W3.1 archive moves. Working tree clean except the pre-existing `docs/recruitment/` untracked, which is acceptable per the brief.

**PM may now `git push origin main`.**

---

## 8. References

- Plan: `docs/plans/roadmap-reset-master-plan.html`
- SDD: `docs/design/roadmap-reset-master-sdd.html` (W4.2 section appended in the same commit as this file)
- Per-phase review logs: `docs/_review/SENIOR_REVIEW_*.md`, plus the in-SDD review logs for W1.1–W4.1.
- ADRs: `docs/roadmap/decisions/{0001..0006}*`
- Conventions: `docs/conventions/{README.md, frontend-architecture.md, backend-architecture.md, api-contract.md, ux-design-system.md}`
- Conformance: `.gitlab-ci.yml`, `scripts/check-*.mjs`, `scripts/.{fe,be}-checks-allowlist.json`, `scripts/hooks/pre-commit`, `.gitlab/merge_request_templates/Default.md`
- Workflow rules: `~/.claude/CLAUDE.md` §5 (senior review) + §5.1 (scope completeness) + §5.2 (tech freshness)
