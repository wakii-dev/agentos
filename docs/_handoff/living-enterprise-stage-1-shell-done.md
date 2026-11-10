# living-enterprise — Stage 1 (UI shell) — DONE

> Scope: executive UI shell of `apps/living-enterprise` — app shell (rail + header), KPI bar, roster,
> worker profile drawer (5 tabs), bottom live timeline, cinematic intro overlay. Date: 2026-11-06.
> Stage owner edited ONLY the files listed below (stub replacements + new sub-modules). No deps added. No git.

## Files written (33 files, 2319 LOC — every .tsx ≤ 300, .ts ≤ 500)

| File | LOC |
|---|---|
| `src/ui/AppShell.tsx` | 67 |
| `src/ui/ColleaguesPanel.tsx` | 129 |
| `src/ui/IntroOverlay.tsx` | 138 |
| `src/ui/KpiBar.tsx` | 120 |
| `src/ui/TimelineBar.tsx` | 24 |
| `src/ui/WorkerProfilePanel.tsx` | 99 |
| `src/ui/profile/ActivityTab.tsx` | 117 |
| `src/ui/profile/DimensionBars.tsx` | 44 |
| `src/ui/profile/EconomySections.tsx` | 88 |
| `src/ui/profile/EconomyTab.tsx` | 22 |
| `src/ui/profile/HistoryTab.tsx` | 80 |
| `src/ui/profile/OverviewTab.tsx` | 37 |
| `src/ui/profile/ProductivityTab.tsx` | 32 |
| `src/ui/profile/ProfileHeader.tsx` | 47 |
| `src/ui/profile/Section.tsx` | 43 |
| `src/ui/profile/demoHistory.ts` | 55 |
| `src/ui/profile/economyModel.ts` | 56 |
| `src/ui/profile/messages.ts` | 113 |
| `src/ui/shell/AppShell.test.tsx` | 160 |
| `src/ui/shell/AvatarDisc.tsx` | 53 |
| `src/ui/shell/ColleagueRow.tsx` | 68 |
| `src/ui/shell/Header.tsx` | 115 |
| `src/ui/shell/KpiCard.tsx` | 36 |
| `src/ui/shell/NavRail.tsx` | 77 |
| `src/ui/shell/useFocusTrap.ts` | 50 |
| `src/ui/shell/useLocalStorageState.ts` | 26 |
| `src/ui/timeline/ActivityTicker.tsx` | 34 |
| `src/ui/timeline/Scrubber.tsx` | 55 |
| `src/ui/timeline/StepStrip.tsx` | 71 |
| `src/ui/timeline/Transport.tsx` | 76 |
| `src/ui/timeline/describeEvent.test.ts` | 74 |
| `src/ui/timeline/describeEvent.ts` | 72 |
| `src/ui/timeline/messages.ts` | 41 |

## Exit gate (run from `apps/living-enterprise`)

- `npx tsc --noEmit` → exit 0 (whole app, incl. other stages' files).
- `npx eslint src --max-warnings=0` → exit 0.
- `npx vitest run src/ui` → 5 files / 57 tests green. Mine: `src/ui/timeline/describeEvent.test.ts`
  (25 tests: 12 event shapes × vi/en, degrade-to-raw-id, tones) + `src/ui/shell/AppShell.test.tsx`
  (9 render-level smoke tests in jsdom: rail/aria-current, 10 KPI cards, Live-mode N/A → measured,
  roster → drawer → tabs → Esc, filters/search, department focus toggle, play/pause/scrubber/reset/
  step strip, intro skip → title card, rail collapse persisted). Plain DOM assertions (jest-dom is not a dep).
- `npx vite build` → OK (dist removed afterwards). Guardrail greps: no `agent|archetype|op-chain|trợ lý`
  in copy, no raw Tailwind palette classes, no `any`, no emoji.
- **Chưa kiểm:** visual check in a real browser / Playwright through the running app — tạm miễn G13
  (local-overrides §1); static + jsdom only. The 3D scene (other stage) is not rendered by the smoke test.

## Verified versions (G3)

| Dep | Installed | Verified how | Pattern used |
|---|---|---|---|
| motion | 14.10.0 (`motion/react` re-exports framer-motion 14.10.0) | `node_modules/motion/dist/react.d.ts` + Context7 `/motiondivision/motion/v14.9.1` | `import { motion, AnimatePresence, useReducedMotion } from "motion/react"`; `initial={false}` when reduced; `useReducedMotion(): boolean \| null` |
| react-router-dom | 6.28.0 | Context7 `/websites/reactrouter/6.30.3` (NavLink) | `NavLink` `className={({isActive}) => …}` + children-as-function; `aria-current="page"` is automatic |
| lucide-react | 1.70.0 | `dist/lucide-react.d.ts` | `Building2`/`History`/`CheckCircle2`/`AlertTriangle` exist only as legacy aliases → used canonical `BuildingComplex`, `RotateCcwClock` (no deprecated names in new code) |
| zustand | 5.0.16 | `node_modules/zustand/react/shallow.d.ts` | `useShallow` for vector selectors (roster states, link partners) |
| react / react-dom | 19.3.1 | package.json | — |
| vite / vitest / @testing-library/react | 8.3.6 / 5.1.0 / 16.3.3 | package.json | jsdom env from `vite.config.ts` |

## Component API (props kept exactly as `src/App.tsx` consumes them)

- `AppShell({ top, right, bottom, children })` — CSS grid `[rail 232|64] minmax(0,1fr) 400` × `56 auto minmax(0,1fr) 112`,
  `gap-2 p-2`, rail spans 4 rows; header + KPI + footer span the two right columns; centre `<main data-testid="stage">`
  is `relative overflow-hidden` (canvas + overlays fill it); right `<aside data-testid="right-panel">` scrolls (`scroll-thin glass`).
  Rail collapse persisted at `localStorage["living-enterprise.rail-collapsed"]` (export `RAIL_COLLAPSED_KEY`).
  Global `Esc` → `selectWorker(null)` (ignored when `defaultPrevented`). `data-rail-collapsed` on the root.
- `shell/NavRail` — 9 `NavLink`s in `VIEWS` order, icons Building(Complex)/Users/Target/Workflow/Gauge/Coins/Cpu/RotateCcwClock/Settings2,
  active = `bg-accent-soft text-ink` + 0.5 px accent bar; collapsed = icon-only with `aria-label`/`title`; toggle `aria-expanded`.
- `shell/Header` — wordmark `t(PRODUCT.title)` (`[font-variant:small-caps] tracking-[0.18em]`, `title` = subtitle); `DemoBadge`
  or LIVE `Chip` (`live.state` → tone, `data-testid="live-badge"`); camera `<select aria-label>` ↔ `camera.preset`/`setCameraPreset`;
  VI/EN `aria-pressed` group → `setLocale`; Present (`setPresentation({active:true, scene:0})`, `data-testid="present-button"`);
  Replay intro (`setIntro("pending")`, `data-testid="replay-intro"`); fullscreen toggle (tracks `fullscreenchange`, `aria-pressed`).
- `KpiBar()` — `data-testid="kpi-bar"`, cards `data-testid="kpi-{total|active|tasks|hours|llm|cost|value|cpt|vpk|success}"`.
  Demo: `workforceKpis(workers.map(w => workerEconomy(w, tokenCostUsd…)), selectActiveCount)` memoised on `[workers, activeCount, locale]`;
  leading block shows `workers[0].stats.period` + `Provenance simulated`. Live: `liveSummary` → LLM cost / hours / value /
  value-per-1K (provenance measured, window shown); roster counts only while `live.state === "connected"`; everything else N/A
  with `COMMON.unavailable` hint. Hints are data-derived only (no fabricated deltas — no prior period exists).
- `shell/KpiCard({ label, value, hint?, tone?, testId? })` — 150×64, `value: null` ⇒ N/A.
- `ColleaguesPanel({ compact? })` — `data-testid="colleagues-panel"`; search `<input type="search" aria-label>`; filter chips
  (`aria-pressed`) All/AI/Automation + the 7 `WORKER_STATES`; groups `data-testid="dept-<id>"` in `DEPARTMENTS` order, header button
  (`aria-pressed`, inline dot `backgroundColor=dept.color`) toggles `focusDepartment`; rows `shell/ColleagueRow`
  (`data-testid="colleague-<id>"`, `data-state`) — select button `aria-label="Mở hồ sơ <name>"` + Crosshair `IconButton` → `focusWorker`;
  hover → `hoverWorker`. State vector read with `useShallow`, each row subscribes to its own slice.
- `shell/AvatarDisc({ name, kind, look?, size xs…xl, glow?, className? })` + `initialsOf(name)` — ring = `look.outfit` hex,
  glow = `KIND_HEX[kind]` (inline, matches the 3D materials).
- `WorkerProfilePanel()` — `AnimatePresence` + `motion.aside` (x-slide 280 ms, fade only under reduced motion), `fixed right-2 top-[72px]
  bottom-2 w-[440px] z-40 glass-strong`; inner `role="dialog" aria-modal aria-labelledby` (`data-testid="worker-profile"`,
  `data-worker-id`); `shell/useFocusTrap(ref, open, onEscape)` (Tab cycle, Esc → `selectWorker(null)`, focus restored to the previous
  element when still in the DOM, else blurred to body). Header: avatar xl, name (h2), role, `DEPARTMENT_SHORT`, kind chip, live state chip
  (`profile-state`), `L{n}` chip (sr-only label), skill-type mono chips, Focus camera (`profile-focus`), Close (`profile-close`).
  `Tabs` Overview/Activity/Productivity/Economy/History (`profile-tab-<id>` on the panel). Tab module files: `profile/OverviewTab`,
  `ActivityTab` (current step card w/ ticking `Elapsed`, partners from `snapshot.links` via `useShallow`, approval box `approval-box`,
  outputs, error, retries, this worker's step list), `ProductivityTab` (9 `Metric`s with provenance), `EconomyTab` → `EconomySections`
  (`TokenEconomics`, `SalaryBreakdown`, `ModelMix` incl. mission-time tokens + `llmCostByWorker`) + `DimensionBars` (5 `role="meter"`
  bars = raw ÷ roster max, methodology hint inline; `economyModel.dimensionsOf`), `HistoryTab` (`demoHistory.demoExecutions` — FNV-1a +
  mulberry32 seeded by worker id, 8 rows, DEMO-badged; mission events = `snapshot.passed` touching the worker, newest first, approvals/
  errors highlighted, text via `describeEvent`).
- `TimelineBar()` — `data-testid="timeline-bar"`, `h-28`. `timeline/Transport` (title + DEMO, `play-button` (Play/Pause/Restart label,
  `aria-pressed`), `reset-button`, `speed-select` from `SPEEDS`, ticking `Clock` `data-testid="clock"`, playback chip);
  `timeline/Scrubber` (`data-testid="scrubber"` range 0…`durationMs` step 1000 → `seek`, `aria-valuetext`, tick marks approval amber /
  failed red / completed green + playhead); `timeline/StepStrip` (`data-testid="step-strip"`, chips `data-step-id/status/current`,
  click → `focusWorker`, current pulses, ShieldCheck on `requiresApproval`, selected worker's steps ringed); `timeline/ActivityTicker`
  (last 3 `snapshot.passed`, newest first, tone dot + clock).
- `timeline/describeEvent(ev, workers, steps = [])` → string (vi/en, all 11 event types; `steps` is optional so the signature stays
  `(ev, workers)`-compatible — without it step events fall back to the step id) and `eventTone(ev)`; messages in `timeline/messages.ts`.
- `IntroOverlay()` — `absolute inset-0 z-30 pointer-events-none` inside the stage; `data-phase`. Playing: letterbox 10 % top/bottom,
  captions 0–6 / 6–12 / 12–17 s (own rAF timer started on "playing"), white flash bell 10–12 s (direct style write, no re-render),
  `skip-intro` button (`pointer-events-auto`) → `setIntro("done")`; fail-safe `setIntro("done")` at 18.5 s if the scene never signals.
  Done: title card (`intro-title-card`) 3.5 s, 2 s when skipped or reduced motion; reduced motion ⇒ no bars/captions/animation.
- `shell/useLocalStorageState(key, initial, validate)` — JSON-persisted state, storage failures degrade to memory.

## Integration contract for the other stages (please read)

1. **Intro phases**: the scene owns `pending → playing` (when the canvas is ready) and should set `done` at the end of its ~18 s path;
   the overlay only adds a fallback `done` at 18.5 s. Replay = `setIntro("pending")` (header button).
2. **Drawer geometry**: `fixed` at `top: 72px` (header 56 + shell padding/gap), 440 px wide — it overlaps the right panel + 32 px of the stage.
3. **Esc** is global (window) + inside the dialog; a panel that needs Esc for itself should `preventDefault()`.
4. **Hex inline styles** are used only for department dots and avatar rings/glow (must match three.js materials).
5. Every copy string goes through `defineMessages`/`t` with vi + en; locale re-render via `useLocale()` in each leaf.

## Autonomous decisions / limitations

- Live-mode KPI roster counts (total/active) show once `live.state === "connected"` (they come from the adapter, not demo stats);
  the four `liveSummary` numbers are the only "measured" cards; all others N/A.
- KPI hint lines carry data-derived context (kind split, failed count, token volume, LLM share, ROI), not deltas — no prior period exists.
- Focus restore prefers the previously focused element (a11y best practice) and falls back to body as the brief says.
- Trust dimension = share of tasks without human intervention (1 − interventionRate); all five bars are raw ÷ roster max.
- `offsetParent` is null in jsdom, so the focus trap focuses the dialog root in tests; in browsers it focuses the Close button.
- Not done here (other stages): 3D scene, PresentationMode, the six right-panel views, adapters, charts.
