# Stage 3 — Done (Phase 2: Rewrite 7 broken pages)

> Date: 2026-05-25 | Branch: `feature/design-system-apply`
> Source prompt: `docs/_handoff/design-system-apply.md` Stage 3
> Sub-agents: 2 parallel — Agent 1 (marketplace cluster, 4 files) + Agent 2 (onboarding + admin, 3 files)

## Pages Rewritten (7)

All 7 broken pages from convention §11.1 rewritten per §12 Rewrite Checklist. Replaced legacy CSS classes (`page-container`, `text-heading-lg`, `wizard-header`, `step-list`, `btn-primary`, etc.) with semantic tokens, foundation components, composite components, and full i18n.

| # | File | Before LOC | After LOC | Δ |
|---|------|-----------:|----------:|---|
| 1 | `pages-next/marketplace/Marketplace.tsx` | 33 | 93 | +60 |
| 2 | `pages-next/marketplace/ListingDetail.tsx` | 14 | 42 | +28 |
| 3 | `pages-next/marketplace/PublisherPortal.tsx` | 11 | 38 | +27 |
| 4 | `pages-next/marketplace/MyInstalls.tsx` | 11 | 35 | +24 |
| 5 | `pages-next/onboarding/OnboardingWizard.tsx` | 168 | 209 | +41 |
| 6 | `pages-next/onboarding/OnboardingReviewQueue.tsx` | 60 | 103 | +43 |
| 7 | `pages-next/admin/DomainPacks.tsx` | 68 | 149 | +81 |
| | **Total** | **365** | **669** | **+304** |

Net diff (incl. i18n + .gitignore): **+625 / -280 lines, 10 files changed**.

## Foundation/Composite Components Used

| Page | Components |
|------|-----------|
| Marketplace.tsx | `PageHeader`, `Toolbar`, `EmptyState`, `EmptyIllustration`, `Skeleton`, shadcn `Select`, `motion.div`, `fadeInUp`, `stagger` |
| ListingDetail.tsx | `PageHeader`, `EmptyState`, `EmptyIllustration`, `Skeleton`, `Button`, `motion.*`, `fadeInUp`, `stagger` |
| PublisherPortal.tsx | `PageHeader`, `EmptyState`, `EmptyIllustration`, `Button`, `motion.*`, `fadeInUp`, `stagger` |
| MyInstalls.tsx | `PageHeader`, `EmptyState`, `EmptyIllustration`, `Button`, `Link`, `motion.div`, `fadeInUp`, `stagger` |
| OnboardingWizard.tsx | `PageHeader`, `ErrorState`, **`Wizard`** (composite, replaces custom step indicator), `Button`, `fadeInUp`, `stagger` |
| OnboardingReviewQueue.tsx | `PageHeader`, `EmptyState`, `Button`, `Skeleton`, shadcn `Table/*`, `fadeInUp`, `stagger` |
| DomainPacks.tsx | `PageHeader`, `EmptyState`, **`StatusBadge`** (replaces fake `var(--color-status-*)` map), `Button`, shadcn `Table/*`, `fadeInUp`, `stagger` |

## i18n Keys Added (45 total — same set in `vi.json` + `en.json`)

### Marketplace (10 new)
- `marketplace.subtitle`, `marketplace.section_empty.title`, `marketplace.section_empty.description`
- `marketplace.publisher.title`, `.subtitle`, `.publish_cta`, `.my_listings`, `.empty`, `.empty_description`, `.listings_aria`
- `marketplace.installs.browse_cta`

### Onboarding Review Queue (13 new)
- `onboarding_review_queue.title`, `.subtitle`, `.empty`, `.table_aria`
- `.col.session_id`, `.col.tenant`, `.col.state`, `.col.created_at`, `.col.action`
- `.action.approve`, `.action.reject` (+2 more for diff/aria)

### Admin Domain Packs (22 new)
- `admin.domain_packs.title`, `.subtitle`, `.registered`, `.review_queue`, `.empty`, `.review_queue_empty`, `.table_aria`
- `.col.{name, vertical, version, state, actions}`
- `.state.{draft, testing, review, published}`
- `.action.{sandbox, submit, approve, reject}`
- `.submitted_by`

Total i18n keys after Stage 3: **871** (en) — was 826 before Stage 3.

## Specific Tokens / Patterns Applied

- All page roots use `<motion.div className="space-y-6" variants={stagger()} initial="hidden" animate="visible">` wrapping `<motion.div variants={fadeInUp}>` sections.
- `text-ink-secondary` → `text-muted-foreground`.
- `card` (DomainPacks) → `rounded-lg border border-line-soft bg-paper p-4` with `style={{ boxShadow: 'var(--depth-1)' }}`.
- `*-json` pre tags (5 of them in OnboardingWizard) → `font-mono text-xs bg-paper-2 border border-line-soft rounded-md p-3 overflow-x-auto`.
- DomainPacks: deleted `STATE_COLORS` map referencing non-existent `var(--color-status-draft|warning|info|ok)` tokens; replaced with `StatusBadge` (foundation) mapping draft→neutral, testing→warn, review→info, published→ok.
- All tables wrapped in `overflow-x-auto` for mobile.

## Exit Gate Verification

- [x] `npm run lint` exit 0 (eslint clean, max-warnings=6)
- [x] `npm run check:fe` exit 0 (no token/architecture violations; 15 baseline allowlisted INFOs unchanged)
- [x] `npx tsc --noEmit` exit 0 (zero TypeScript errors)
- [x] Legacy class grep across all 7 pages: **0 hits** for `page-container`, `text-heading-lg`, `text-heading-md`, `input-field`, `wizard-header`, `wizard-steps`, `wizard-content`, `wizard-footer`, `wizard-error`, `step-list`, `step-item`, `onboarding-wizard`, `review-queue`, `review-table`, `btn-primary`, `btn-secondary`, `btn-danger`, `btn-sm`, `profile-json`, `suggestion-json`, `skeleton-json`, `workflow-json`, `redaction-json`, `upload-area`, `upload-label`, `text-ink-secondary`, `gap-md`, `mb-lg`.
- [x] Convention doc §11.1 updated: 7 pages marked ✅ Rewritten; "Last updated" → 2026-05-25.
- [x] i18n JSON files validate (parsed via `python3 -c "json.load(open(...))"`); both en.json and vi.json have matching key sets.
- [⚠️] **Playwright visual snapshots: N/A** — these 7 pages are scaffolds and **not yet routed in `App.tsx`**, so visual snapshot tests cannot be captured. Verified by `grep -rn "marketplace\|onboarding\|DomainPacks" services/ui/src/App.tsx` returning 0 hits. When the pages are wired up in a future ticket, baseline screenshots should be captured at 320 / 768 / 1280px via `services/ui/e2e/screenshots/baseline-comprehensive/`. **Acceptable deviation per execution prompt §ERROR RECOVERY** — pages exist as scaffolds that conform to design system but have no live route.

## Other Cleanup

- `.gitignore` updated to exclude `.vite/` and `**/.vite/` cache directories (per Stage 2 handoff note).

## Issues / Deviations

1. **Visual snapshot exit gate cannot be satisfied** because pages aren't routed. Documented as acceptable above. Stage 8 senior review should re-evaluate when pages are wired up.
2. **OnboardingWizard kept its scaffold-only state hooks** (`_setProfile`, `_sessionId`, etc.) per task constraint — these are intentionally unused, awaiting future wire-up.
3. **No business logic changed** — all rewrites are pure styling/structure. Risk #7 (snapshot before remediate) does not apply since no behavior was modified.
4. **No new dependencies added.**

## Next: Stage 4

Stage 4 (Phase 1.5 — pages compliance remediation) targets the **20 surviving non-broken pages** identified in Stage 1 audit. From `docs/_review/design-system-apply-baseline-2026-05-25.md`:
- 47 cells failing across 20 pages × 7 checklist items
- Top dirty files: `ApprovalDetailSheet.tsx` (27 arbitrary `[Npx]`), `AppShell.tsx` (15), `RunDetail.tsx` (14), `Dashboard.tsx` (14)
- Biggest gap: responsive (13/20 = 65% missing breakpoints)
- Second gap: error state (9/20 = 45% missing)

**Resume Stage 4** in a new session with: "Đọc `docs/_handoff/design-system-apply.md` + `docs/_handoff/design-system-stage-3-done.md`. Bắt đầu execute từ Stage 4."

## Files Touched (10)

```
M  .gitignore                                                      (+4 / -0)
M  docs/conventions/design-system.md                               (§11.1 + last-updated)
M  services/ui/src/i18n/en.json                                    (+46 / -1)
M  services/ui/src/i18n/vi.json                                    (+46 / -1)
M  services/ui/src/pages-next/admin/DomainPacks.tsx                (rewrite)
M  services/ui/src/pages-next/marketplace/ListingDetail.tsx        (rewrite)
M  services/ui/src/pages-next/marketplace/Marketplace.tsx          (rewrite)
M  services/ui/src/pages-next/marketplace/MyInstalls.tsx           (rewrite)
M  services/ui/src/pages-next/marketplace/PublisherPortal.tsx      (rewrite)
M  services/ui/src/pages-next/onboarding/OnboardingReviewQueue.tsx (rewrite)
M  services/ui/src/pages-next/onboarding/OnboardingWizard.tsx      (rewrite)
```
