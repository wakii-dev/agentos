# living-enterprise — Stage 4 (shell: Value Reveal, failing test, legend + strip) — done

> App: `apps/living-enterprise`. No new dependencies, no git state changed (read-only `git status` only). Files stayed inside the shell's Stage 4 list.
> Evidence dates (2026-11-07): unit gate 11:08 · smoke e2e 10:59–11:07 (20/20) · captures 11:04–11:05 · visual read of the captures by a sub-agent 11:10.
> Branch `feat/living-enterprise`; everything untracked and uncommitted, as before.

## Exit gate (run from `apps/living-enterprise`)

| Check | Result |
|---|---|
| `npx tsc --noEmit` | exit 0 (an earlier run showed `src/scene/encounterSequence.test.ts(55,77)` TS2339 — another slice's file; it was gone by the final run) |
| `npx eslint src --max-warnings=0` | exit 0 |
| `npx vitest run` | **58 files, 907 tests pass** (of which `src/ui/{shell,profile,timeline}`: 16 files, 188 tests; new `src/ui/shell/reveal/*.test.*`: 3 files, 16 tests) |
| `npx playwright test e2e/smoke.spec.ts --workers=1` | **20 passed, 0 failed, 7.8 min**, on the shared dev server at 127.0.0.1:5290 (reused, not started by me) |
| Captures | `apps/living-enterprise/test-results/shell-round/` — `reveal-1440.png`, `reveal-1280.png`, `reveal-stopped-1280.png`, `legend-strip-1440.png`, `legend-strip-lead-open-1440.png`. **Warning:** every Playwright run by any agent clears `test-results/` (Playwright's `outputDir`); the same five files are backed up at `/tmp/le-shell-round/` (outside the repo) |

## Tasks

| # | Task | Status | Evidence |
|---|---|---|---|
| 1 | **Value Reveal, full stage** | **PASS** | `src/ui/shell/reveal/` (8 source files, each ≤ 130 LOC). Fires on the transition into "completed"/"stopped" once per run (`useMissionEnd.ts`, pure `guardStep` with 7 unit tests: no re-fire on scrub back past the end and forward; re-arm on reset / start / clock to 0 / another mission; quiet under the intro and in Live Mode; attract loop fires once per end). Staging: stage dims at 0 ms (backdrop `z-[5]`, under the chrome), title at 350 ms, headline count-up from 900 ms over 1.6 s (`REVEAL_COUNT_MS`), evidence + Tiếp tục at 1.9 s; reduced motion = one static layout, no count-up. Headline = `usd(valueUsd, 0)` large and centred; one row: time saved · cost reconciled `$X AI (tự vận hành) + $Y hạ tầng = $Z` (`CostLine`, three numbers on screen together) · steps `done/total` · approved by (roles, via `actorName`; "Không cần phê duyệt" otherwise). Evidence strip: one card per step that ran (`evidenceOf`), worker disc + name + step, last two outputs (`snapshot.steps[id].outputs`), tokens, duration, approval line, status; row scrolls sideways with a 56 px fade and ‹ › buttons when overflowing; a card calls `selectWorker` (drawer z-30 opens above the reveal). Tiếp tục (or Escape) settles it into the HUD record (`ValueMoment`, now with the cost reconciled too). jsdom: `missionHud.test.tsx` "value reveal" (10 tests) incl. count-up, Tiếp tục, scrub-back guard, attract loop, intro/Live. e2e: "mission runs deterministically…" and "the Value Reveal fits the free stage at 1440×900 / 1280×720": card inside the viewport, below the KPI strip, above the timeline, `scrollHeight − clientHeight ≤ 1`, `scrollWidth ≤ clientWidth` on `reveal-value`/`reveal-title`/`reveal-cost`/`reveal-approvers`, evidence row overflows at both sizes (8 cards) and the › button moves it, cards equal width, a card opens the dialog. Captures `reveal-1440.png`, `reveal-1280.png` |
| 2 | **Stopped mission** | **PASS** | `StoppedHeadline`: "Đã dừng" (48 px, status-err), "Dừng ở bước {i}/{n}: {step} · {worker}", the error, "Không ghi nhận giá trị…", cost incurred reconciled, steps `4/6`; no `reveal-value`; evidence up to the failure (steps that never started leave no card), the failed card red with the error, and the row opens scrolled so the failed card is in view (`focusStepId`). The KPI tile does not land. jsdom: "a mission that stopped" (3 tests). e2e: "a mission that stopped reveals where and why…" on the real `m_finance` at 1280×720 (stops at step 5 of 6 in the current script, 4 succeeded — the brief said "step 4 of 6"; the test reads the index from the data), asserts the failed card's box lies inside the scroller's box. Capture `reveal-stopped-1280.png` |
| 3 | **Failing unit test** | **PASS** | `npx vitest run src/ui/shell/AppShell.test.tsx` → 38 pass. Decision below. The department header remains the way to focus a department from the roster (button, `aria-pressed`, toggles `focusDepartment`); the test now picks the first department that has anyone in it and asserts that an empty department (the executive meeting space) renders no group |
| 4 | **Legend + team strip in a browser** | **PASS** (with one e2e step moved to jsdom) | e2e "the legend is always on the Living Office…": `pod-legend` visible with `human/ai/automation/lead` items and "1 người phụ trách cả đội"; `pod-strip` with exactly 5 chips `pod-h_*` reading `<role> · N nhân viên số`; clicking the first chip → `camera = worker-closeup:<leadId>`, dialog open, `human-team` lists N workers, chip `aria-pressed=true`. Visual read confirms 4 legend items with distinguishable amber/cyan/green dots and 5 chips unwrapped at 1440. Live Mode: covered in jsdom (`PodStrip.test.tsx` "shows nothing in Live Mode"), **not toggled in the browser** — see "Requests to other agents" #1 (switching the real page to Live Mode currently throws in the scene's pods and unmounts the app). Active chip made stronger after the visual read (`bg-human/25 ring-1 ring-human/70 font-semibold`); not re-captured. Captures `legend-strip-1440.png`, `legend-strip-lead-open-1440.png` |
| 5 | **KPI tile: achievement, not monitoring** | **PASS** | `shell/reveal/useValueLanding.ts` + `KpiCard` `landing` prop: when the count-up lands (`REVEAL_VALUE_MS + REVEAL_COUNT_MS`, or at once with reduced motion) the value tile pulses once (`scale 1 → 1.12 → 1`), gets a green tint and its label reads `+$X vừa ghi nhận` for 6 s (`LANDING_MS`); nothing for a stopped run; the period total is not changed. The chrome is above the reveal's dim, so this is visible during the reveal. jsdom: `useValueLanding.test.tsx` (2). e2e: `kpi-value[data-landing="true"]`, label matches `/vừa ghi nhận/`, label not clipped. Visual read: "+$680 VỪA GHI NHẬN" on the first tile in both reveal captures, absent in the stopped one |
| 6 | **README** | **PASS** | `README.md`: new "Value Reveal" row, Mission HUD row rewritten, Teams legend row (always visible, five teams), People row (empty department not listed, header still focuses), intro paragraph |

## Decisions made alone

- **Task 3 — why the test, not the component.** `DepartmentGroup` returns null for a department with no people and no workers (the executive zone holds no desks, `src/demo/workers.ts:18`). A header over nothing would be the wrong fix; so would inventing a department chip elsewhere when the header already offers the focus toggle. The test picked `departments[0]` (executive) by position; it now picks an occupied department and asserts the empty one is absent.
- **Reveal above the command dock.** The command slice's `command-dock` ("Giao nhiệm vụ" pill, `z-20`, bottom-centre of the free stage) intercepted the first "Tiếp tục" click. The reveal card now sits at `z-[25]` (above HUD and dock, below the drawer at z-30), and Tiếp tục lives in the evidence header row rather than at the card's bottom. The dock may still show below a short card.
- **Dim under the chrome, not over it.** The backdrop is `z-[5]` (`bg-bg/80`): the 3D stage and its nameplates dim, the KPI strip / legend / timeline stay crisp and clickable, so the KPI landing is seen while the reveal is up and the transport stays usable. Nameplates are only dimmed, not hidden (see requests).
- **HUD record and stopped card wait for Tiếp tục.** One number at a time: `mission-hud-value` / `mission-hud-stopped` render only once the reveal is dismissed; the running-cost readout no longer shows for a stopped mission (the reveal carries the cost incurred). Tests in `missionHud.test.tsx`, `missionStatus.test.tsx`, `AppShell.test.tsx` updated accordingly (`reveal-continue` clicked first); no assertion was loosened.
- **Period total unchanged on landing** (owner-decision item from Stage 3): the tile says what arrived instead of adding a mission's estimate to a period's simulated total.
- **The old corner spotlight is removed** (`ValueSpotlight`, `useValueSpotlight`, `SPOTLIGHT_MS`, `useCalmCorner`, `calmObstacles`): the reveal replaces it.
- **e2e starts missions through the store**, not the `start-mission` button: the button was not visible during one run while the command slice reworks Mission Control; the end-of-mission behaviour is what this test is about.
- **Focus** goes to Tiếp tục when the reveal arms and the run is not the attract loop (keyboard users land on the way on; the loop keeps focus where it was). A capture taken after keyboard input therefore shows a focus ring — correct, if louder than a mouse flow.
- **Cost mismatch avoided**: `money()` (shell) is used for all three cost numbers and the landing text; `usd(…, 0)` for the headline, as before.

## Requests to other agents

1. **scene — Live Mode crash (P1).** `setMode("live")` on the real page throws `pods: worker "w_coordinator" is supervised by "h_ams_lead", who is not on the floor` (`src/demo/pods.ts:28` via `src/scene/pods.ts` `buildPods`) because `store.humans` is `[]` in Live Mode while `workers` still carry `supervisorId` until the adapter replaces them. The whole React tree unmounts (no error boundary). `buildPods` should degrade to "no pod" for an unknown supervisor (or the scene should skip pods when `humans.length === 0`). My e2e dropped the Live toggle for this reason.
2. **scene — nameplates under the chrome.** `src/scene/Nameplate.tsx` `CHROME_TEST_IDS` hides plates under listed test ids. Please add `pod-legend`, `pod-strip` (a plate text bleeds between the legend and the chips in `legend-strip-lead-open-1440.png`) and `value-reveal` (an "An Xuất Dữ Liệu" plate pokes out beside the card in `reveal-1440.png`).
3. **command — the dock during the reveal.** Consider hiding `command-dock` while `[data-testid="value-reveal"]` is in the DOM (the dock sits in the same band, under the card at z-20).
4. **content — worker name without spaces.** `src/demo/platformSnapshot.ts:139` `"An Kiểm Tra KênhTíchHợp"` (also asserted in `roster.test.ts:81`, `missions.test.ts:279`) renders as one word on the evidence card and nameplate. If that is the platform's real spelling, keep it; otherwise fix at the source.
5. **scene (minor).** In `legend-strip-1440.png` the "Lãnh đạo giao việc" speech bubble covers a nameplate.

## Chưa kiểm (not checked)

- Chưa kiểm: motion and timing on a real GPU. All browser evidence is SwiftShader; the count-up is time-based, but its last frame can lag the KPI landing on slow frames (one capture showed the headline at $674 while the tile already said +$680; the e2e waits for the exact value before asserting).
- Chưa kiểm: the active-chip style change in `PodStrip.tsx` was made after the last capture; `PodStrip.test.tsx` passes but no new capture or visual read.
- Chưa kiểm: Live Mode in a real browser (crashes in another slice's code, see request #1); covered in jsdom only.
- Chưa kiểm: the reveal during Presentation Mode (the presentation card is z-40 and `useChromeRect` does not know the reveal; they may overlap). No test drives a presentation to a mission end.
- Chưa kiểm: viewports other than 1440×900 and 1280×720; at 720 the card's top is ≈13 px under the team strip and ≈20 px above the timeline (it fills the free stage by design).
- Chưa kiểm: deploy to EKS, senior review (G8), pre-commit secret scan, the full `npm run build`. Nothing is committed.
- One slip to record: I called the plain file reader on PNGs in the main session (output was binary noise, discarded). All visual judgements above come from the sub-agent's text reads.

## Files (shell slice)

| File | LOC | Change |
|---|---|---|
| `src/ui/shell/reveal/ValueReveal.tsx` | 120 | new — overlay, staging, backdrop, Tiếp tục |
| `src/ui/shell/reveal/RevealHeadline.tsx` | 129 | new — success / stopped headline, `CostLine` |
| `src/ui/shell/reveal/EvidenceStrip.tsx` | 123 | new — cards, fade, ‹ ›, focus on failed step |
| `src/ui/shell/reveal/revealModel.ts` | 74 | new — `evidenceOf`, `approversOf`, `failurePointOf` |
| `src/ui/shell/reveal/useMissionEnd.ts` | 56 | new — `guardStep` + hook |
| `src/ui/shell/reveal/useValueLanding.ts` | 34 | new — KPI landing |
| `src/ui/shell/reveal/messages.ts` | 35 | new — vi/en copy |
| `src/ui/shell/reveal/timing.ts` | 11 | new |
| `src/ui/shell/reveal/useMissionEnd.test.ts` | 69 | new (7 tests) |
| `src/ui/shell/reveal/revealModel.test.ts` | 95 | new (7 tests) |
| `src/ui/shell/reveal/useValueLanding.test.tsx` | 63 | new (2 tests) |
| `src/ui/MissionHud.tsx` | 125 | end detection, reveal mount, record after dismiss |
| `src/ui/KpiBar.tsx` | 121 | landing on the value tile (demo only) |
| `src/ui/shell/KpiCard.tsx` | 59 | `landing` prop, pulse |
| `src/ui/shell/ValueMoment.tsx` | 90 | spotlight removed; record gains `CostLine` (`hud-cost-*`) |
| `src/ui/shell/useHudSlot.ts` | 95 | `useCalmCorner`/`calmObstacles` removed |
| `src/ui/shell/useScrollFade.ts` | 59 | optional `fadePx` |
| `src/ui/shell/PodStrip.tsx` | 125 | stronger active chip |
| `src/ui/shell/missionHud.test.tsx` | 382 | "value reveal" + stopped tests rewritten (22 tests) |
| `src/ui/shell/AppShell.test.tsx` | 585 | dept test fixed; HUD value test goes through Tiếp tục |
| `src/ui/shell/missionStatus.test.tsx` | 288 | two tests go through Tiếp tục |
| `e2e/smoke.spec.ts` | 750 | `dismissReveal`/`stoppedMissionId` helpers; value test rewritten; +4 tests (reveal ×2 viewports, stopped, legend + strip); long-names test dismisses the reveal |
| `README.md` | 83 | reveal, HUD, legend, people |

Test ids added: `value-reveal[data-phase|data-stage]`, `reveal-backdrop`, `reveal-title`, `reveal-value`, `reveal-outcome`, `reveal-hours`, `reveal-cost{,-ai,-infra,-total}`, `reveal-steps`, `reveal-approvers`, `reveal-stopped`, `reveal-stopped-at`, `reveal-stopped-why`, `reveal-no-value`, `reveal-evidence`, `reveal-evidence-scroller`, `reveal-scroll-controls`, `evidence-<stepId>[data-status]`, `reveal-continue`, `kpi-value[data-landing]`, `hud-cost{,-ai,-infra,-total}`. Removed: `value-spotlight`, `spotlight-value`, `spotlight-outcome`, `hud-ai-cost`, `hud-infra`.

---

# Round 2 — blind-review defects H1–H7 (shell)

> Brief: `/tmp/le-round2.md` §SHELL. Same file ownership as round 1. No git state changed, no dependencies. Dev server at 127.0.0.1:5290 reused (not started by me; other agents' edits hot-reload it during my runs, see "Chưa kiểm").
> Evidence (2026-11-07): unit gate 13:0x · smoke e2e runs 12:1x–13:1x (see table) · captures 12:5x–13:0x · visual reads of the captures by a sub-agent (two passes: before and after the H1 fade fix).

## One design decision that H2 + H3 forced together

H3 dims the chrome while the reveal is up, so the KPI strip cannot be where the value is *seen* to land. One truth now (`src/ui/shell/reveal/revealStore.ts`, new): the value of a completed run is **recorded** the moment the run completes (`recorded` grows; the reveal's new secondary line "Tổng hôm nay: $48.740" reads it), and **shown** on the strip when the reveal leaves the stage (Tiếp tục/Escape, or the attract loop moving on): the value and hours tiles count from what they showed to the new totals (`useCountUp` gained a `from`), the value tile pulses and says "+$640 vừa ghi nhận" for 6 s. The headline figure moves, and it moves to exactly the number the reveal announced. Supersedes the round-1 owner-decision note "period total unchanged on landing". Consequences: the attract loop grows the period with every completed loop iteration (each is a completion); a stopped run records nothing; a scrub back past the end and forward does not count twice (the end guard fires once per run); a reset + restart of the same mission is a new run and counts. Also: scrubbing a never-run mission to its end *is* a completion (the reveal already fired there), so it records — the e2e helpers that scan missions by seeking to their end now let that landing settle before measuring.

The store is driven by one ref-counted subscription (`useRevealDriver`, mounted by `MissionHud` and `KpiBar`, so each works alone in jsdom); the last consumer to unmount resets it. `useMissionEnd.ts` → `endGuard.ts` (pure guard, unchanged logic, 7 tests); `useMissionEnd()` now reads the store.

## Tasks

| # | Defect | Status | What changed · evidence |
|---|---|---|---|
| H1 | Evidence card cut at the row's right edge (07, 17) | **PASS** (second attempt) | Root cause was two things: a fixed 224 px card width that never divided the row, and a 56 px edge fade over the last whole card, which the reviewer (correctly) read as a crop. Now `shell/useColumns.ts` (new, `columnsFor` pure + ResizeObserver hook, 2 tests) sizes the row into as many equal columns ≥ 224 px as fit (1072 px inner → 4 × 262), the row snaps by one card (`scroll-snap-type: x mandatory`, ‹ › scroll by one stride), and the **fade is gone** (`useScrollFade` is read only for the ‹ › enabled states). My first capture after the column fix still showed the 4th card "cut" — the sub-agent read traced it to the fade; removed, re-captured, re-read: "every visible card is complete… no faded or cut partial card" at both sizes. e2e `expectWholeCards` (each card wholly inside or wholly outside the row, ±1 px) before and after a › click (after waiting for the smooth scroll to settle), plus `maskImage === "none"` on the scroller. Capture `tmp/le-hero-r2/shell/04-value-reveal-{1440,1280}.png` |
| H2 | Headline KPI never becomes $48.740 | **PASS** | See the decision above. `KpiBar.tsx` reads `periodKpis` (new `reveal/periodTotals.ts`, one derivation shared with the reveal) + `landing.shown`, counting from `landing.from` over `REVEAL_COUNT_MS`; hours too; ROI recomputed on the grown value. jsdom `useValueLanding.test.tsx` rewritten (3): held while the reveal is up → Tiếp tục → `data-landing`, label `+$680 vừa ghi nhận`, value = period + 680, label lets go, total stays; attract/scrub case: scrub back lands it, forward again records nothing, reset+restart counts again; stopped records nothing. e2e "mission runs deterministically…": `kpi-value-value` = `periodBefore` while the reveal is up, then after Tiếp tục `data-landing`, label contains the mission value, value = `money(periodBefore + value)`, unchanged by scrub back/forward and by Reset. Capture script read-out: "kpi value $48.100 → $48.740" at both sizes; visual read: 05 "$48.100 / +$640 VỪA GHI NHẬN", 06 "$48.740 / +$640 VỪA GHI NHẬN", second tile "965,4h". Captures `05-kpi-counting-*`, `06-kpi-landed-*` |
| H3 | Reveal not full-screen; $640 reads as trivial under $48.100 | **PASS** | `AppShell.tsx`: new `chrome-dimmable` wrapper (`data-dimmed`, `inert`, `opacity-15`, 500 ms) around header/KPI/pods/timeline; the rail stays outside it; `ContextPanel` dims its toggle the same way. Backdrop `bg-bg/85`. Card now spans `TOP_INSET → BOTTOM_INSET` (header to timeline), `min(1120px, 100%)` wide; headline 96 px (72 px under 800 px tall); the mission's own figures first (time saved, steps, cost, approvers) and the period as the secondary line `reveal-period-total`. Visual read: 1440 card ≈ 1120×512 (was 960×428), 1280 ≈ 1115×490; "KPI strip, legend, chips, timeline, header… dimmed/faint; the left nav rail remains crisp". jsdom `AppShell.test.tsx` "dims everything but the rail…" (dimmable contains kpi-bar + timeline-bar, not nav-rail; toggle `data-dimmed`; back on Tiếp tục). e2e: `chrome-dimmable[data-dimmed=true]` + `inert` while up, `false` after; card under the header and above the timeline; width ≥ min(1120, free) − 2; headline box ≥ 64 px; `reveal-period-total` not clipped and = `money(periodBefore + value)` |
| H4 | "$0,2667", "$0 AI" | **PASS** | `shell/money.ts`: never more than two decimals (`<$0,01` under half a cent instead of a "$0,00" that reads as nothing); `money.test.ts` updated (0.2667 → "$0,27"). `shell/selfHosted.ts`: `aiCostText()` → "$0 (mô hình tự vận hành)" / "$0 (self-hosted)", used by the HUD running row (label now "Chi phí AI"), the reveal's `CostLine` ("AI $0 (mô hình tự vận hành) + hạ tầng $1,60 = $1,60") and the HUD record. Visual read 03: "Chi phí AI — $0 (mô hình tự vận hành)", "Hạ tầng — $0,27"; 04: cost line quoted above. jsdom: `AppShell.test` "labels the HUD's costs plainly…" (`hud-run-ai` = "$0 (mô hình tự vận hành)", `hud-run-infra` no 3+ decimals), `missionHud.test` cost-ai contains money + the note. e2e: no `[.,]\d{3}` on `reveal-cost-*` (both variants); `reveal-cost-ai` matches `^\$0 \((mô hình tự vận hành|self-hosted)\)$` when $0 |
| H5 | "1/14 đang làm" vs roll-call "1/4" | **PASS** | `KpiBar.tsx`: while `commission.phase` is `planning` or `mobilizing` (the roll call is on the stage in both), the last tile reads `summoned/total` = `commission.workerIds.length / rollCallOrder(mission).length` — the same pure function the mobilisation panel uses (imported read-only from `ui/mission/commissionSequence.ts`) — with label "Nhân viên số được huy động" and hint "Điều phối viên AI đang gọi đội"; back to the busy fraction on `running`. jsdom `AppShell.test` "counts the roll call…". Visual read 02: KPI "1/4 NHÂN VIÊN SỐ ĐƯỢC HUY ĐỘNG" beside the panel's "1/4 NHÂN VIÊN SỐ ĐÃ VÀO VIỆC" |
| H6 | Legend ≈10 px; "Đồng nghiệp" cut at the right edge | **PASS** | Legend `text-[11px]`, pill 28 px (`PODS_BAND_H` stays 64). The "Đồng nghiệp" pill is the context panel's toggle: closed, it was a tab flush with the viewport edge by design (`rounded-r-none`, translated by `PANEL_W + MARGIN`), which read as clipped. Now closed = whole `rounded-xl` pill one margin in (`translateX(PANEL_W)`); open = the tab on the panel's edge as before. The chips were never cut (they end 22 px from the 1280 edge and scroll with a fade when they must). Visual read 01: legend ≈ 12 px, pill "x 1154–1268 at 1280, ≈ 12 px margin, complete rounded pill". e2e: legend `fontSize ≥ 11`; every chip and the toggle end ≥ 8–12 px inside the viewport; in "the panel opens per view…" (both sizes) the closed toggle ends ≤ `viewport − 8` and has a non-zero top-right radius |
| H7 | Nameplate wedged between the KPI strip and the legend | **PASS** (shell side) | The scene already lists `pod-legend`/`pod-strip` (my round-1 request), but both were `w-fit` pills: the band right of the legend (x > 524) and the 8 px gap under the KPI strip were open. `PodStrip.tsx`: `data-testid="pod-strip"` is now the **band** — `left: MARGIN, right: inset, top: TOP_BAND_BOTTOM, height: PODS_BAND_H + 8` (full width from the KPI strip's bottom edge over the gap and both rows; transparent, `pointer-events-none`); the chip nav is `pod-chips`. The scene's `chromeRects` reads that rect unchanged. jsdom `PodStrip.test` "reports the whole band…" (top/height/left/right, legend ≥ 11 px) + test ids updated. e2e: band `y ≈ kpi.bottom`, bottom ≥ chips' bottom, right ≥ viewport − 13. Visual read 01/11-equivalents: "no nameplate/floating label in the band y≈112–184" at either size (round 1 had one in 04 and 07) |

## Exit gate (from `apps/living-enterprise`)

| Check | Result |
|---|---|
| `npx tsc --noEmit` | exit 0 for my files. `e2e/scene.spec.ts(111,16)` and `(121,7)` TS6133 unused locals — the scene agent's file, mid-edit; not touched |
| `npx eslint src --max-warnings=0` | exit 0 |
| `npx vitest run` | **60 files, 930 tests pass** (shell/profile/timeline: 17 files, 195 tests; new: `useColumns.test.ts` 2, `useValueLanding.test.tsx` rewritten 3, `AppShell.test.tsx` +2, `PodStrip.test.tsx` +1, `money.test.ts` +1) |
| `npx playwright test e2e/smoke.spec.ts --workers=1` | **Run 5 (full, final code, 13:00–13:09): 20 passed, 0 failed, 8.9 min.** History: run 1 (before test fixes) 18/20, the 2 failures were my own e2e assumptions (scanning missions by seeking to their end records value — see the decision) → fixed, run 2 of those 2: 2/2. Run 3: 18/20 — the two failures ("fits at 1280": the reveal vanished within 30 s; "stopped": the reveal never appeared) coincided with the scene agent saving `src/scene/Office3D.tsx` / `NameplateProjector.tsx` at 12:45–12:47 (HMR remounts reset the reveal store); run 4 of those 3 tests: 3/3 |
| Captures | `tmp/le-hero-r2/shell/` (repo root, outside Playwright's `test-results`, which other agents' runs clear): `01-office-default-{1440,1280}.png` (legend, chips, whole toggle pill, empty band), `02-mobilisation-kpi-{1440,1280}.png` (1/4 vs 1/4), `03-running-cost-{1440,1280}.png` ($0 (mô hình tự vận hành), $0,27), `04-value-reveal-{1440,1280}.png` (full stage, dimmed chrome, whole cards, Tổng hôm nay), `05-kpi-counting-{1440,1280}.png`, `06-kpi-landed-{1440,1280}.png` ($48.100 → $48.740), `report.json`, `pageerrors.txt`. Backup `/tmp/le-shell-r2/captures/`. Capture script `tmp/capture-shell-r2.cjs` (copy of `capture-hero.cjs`, adapted; original untouched). e2e also writes `test-results/shell-round/{reveal-1440,reveal-1280,kpi-landing-1440,kpi-landing-1280,reveal-stopped-1280,legend-strip-*}.png` |

## Contract for the command agent (C5)

The reveal is on the stage exactly while `[data-testid="value-reveal"]` is in the DOM, and exactly while `selectRevealOpen(useReveal.getState())` is true (`src/ui/shell/reveal/revealStore.ts`, exported `useReveal`, `selectRevealOpen`, `useMissionEnd`). The shell owns writing to it (`fire`/`clear` from the driver, `dismiss` from Tiếp tục/Escape); other slices read. I see `CommandBar.tsx` and `commandBar.test.tsx` already import it — the test's `useReveal.setState({ end, dismissedSeq })` shape is stable.

## Requests to other agents

1. **command — the "Nhiệm vụ hoàn tất" toast vs the HUD record at 1280×720** (seen in `05/06-kpi-*-1280.png`): after Tiếp tục, the `command-bar` toast (bottom centre) overlaps the HUD's value record in the bottom-left slot ("BƯỚC THÀNH CÔNG" and the cost line partly covered). `useHudSlot` lists `command-bar` as an obstacle and polls every 200 ms, so every slot was covered and it took the least-covered one. Either narrow the toast at 1280, or hide it while `mission-hud-value` is on screen, or tell me the toast's final geometry and I will add a slot.
2. **scene** — nothing new; `pod-strip` is now the full band (H7), `pod-legend` unchanged, `chrome-dimmable`/`panel-toggle` need no entry (plates are dimmed by the backdrop while the reveal is up, as before).
3. **content (carried over)** — `"An Kiểm Tra KênhTíchHợp"` still renders as one word on the evidence card.

## Chưa kiểm (not checked)

- Chưa kiểm: the KPI count-up and the "+$640" chip on a real GPU; SwiftShader screenshots take 1–3 s each, so `06-kpi-landed` (nominally 3 s after Tiếp tục) was taken near the end of the 6 s chip (the script's text read after it already said "Giá trị kinh doanh").
- Chưa kiểm: the reveal with the context panel open (right inset 424 px) at 1280 — the card is `min(1120, 100%)` so it shrinks; the column logic adapts, but no capture.
- Chưa kiểm: Live Mode in a real browser (unchanged from round 1; `dimmed` and the landing are gated on `mode === "demo"` in jsdom only).
- Chưa kiểm: the attract loop's 9 s hold with the chrome dimmed, as a viewer would see it over several loops (the e2e/jsdom cover one transition).
- Chưa kiểm: deploy, senior review (G8), secret scan, `npm run build`. Nothing committed.
- Slip to record (G12): three times in this round I included PNG paths in a parallel `read_file` batch (binary noise in my context, discarded). Every visual claim above comes from the sub-agent's text reads, not from those.

## Files (round 2)

| File | LOC | Change |
|---|---|---|
| `src/ui/shell/reveal/revealStore.ts` | 97 | new — one truth for the end: `end`, `dismissedSeq`, `recorded`/`shown`/`from`, landing; ref-counted driver |
| `src/ui/shell/reveal/endGuard.ts` (was `useMissionEnd.ts`) | 38 | pure guard only; hook moved to the store |
| `src/ui/shell/reveal/endGuard.test.ts` (was `useMissionEnd.test.ts`) | 69 | import path |
| `src/ui/shell/reveal/periodTotals.ts` | 12 | new — `periodKpis`, shared by KPI strip and reveal |
| `src/ui/shell/reveal/useValueLanding.ts` | 45 | landing on leave; returns chip + shown/from/animate |
| `src/ui/shell/reveal/useValueLanding.test.tsx` | 103 | rewritten (3) |
| `src/ui/shell/reveal/ValueReveal.tsx` | 126 | full-stage geometry, period total, store-driven |
| `src/ui/shell/reveal/RevealHeadline.tsx` | 132 | 96 px headline, `reveal-period-total`, `CostLine` wording, figures order |
| `src/ui/shell/reveal/EvidenceStrip.tsx` | 133 | equal columns, snap, no fade, `reveal-evidence-row[data-columns]` |
| `src/ui/shell/reveal/messages.ts` | 36 | `periodTotal` |
| `src/ui/shell/useColumns.ts` / `.test.ts` | 37 / 17 | new |
| `src/ui/shell/useCountUp.ts` | 35 | `from` |
| `src/ui/shell/money.ts` / `.test.ts` | 19 / 39 | ≤ 2 decimals, `<$0,01` |
| `src/ui/shell/selfHosted.ts` | 25 | `note`, `aiCostText`, `aiCost` label shortened |
| `src/ui/shell/PodStrip.tsx` | 134 | band = `pod-strip`, nav = `pod-chips`, legend 11 px / 28 px |
| `src/ui/shell/PodStrip.test.tsx` | 173 | ids, band geometry test |
| `src/ui/shell/ContextPanel.tsx` | 100 | closed toggle = whole pill; dims under the reveal |
| `src/ui/shell/layout.ts` | 29 | comment (28 px legend) |
| `src/ui/AppShell.tsx` | 80 | `chrome-dimmable` wrapper; rail outside it |
| `src/ui/KpiBar.tsx` | 149 | absorbs value/hours with count-up; roll-call tile |
| `src/ui/MissionHud.tsx` | 128 | store-driven reveal/dismiss; `aiCostText` |
| `src/ui/shell/AppShell.test.tsx` | 626 | +2 tests (roll call, dim), cost assertions |
| `src/ui/shell/missionHud.test.tsx` | 388 | cost-ai + period total assertions |
| `e2e/smoke.spec.ts` | 825 | `expectWholeCards`; deterministic/fits/stopped/legend/panel tests extended |
| `README.md` | 83 | KPI strip, contextual panel, Mission HUD, Value Reveal, Teams legend rows |

Test ids added: `chrome-dimmable[data-dimmed]`, `panel-toggle[data-dimmed]`, `reveal-period-total`, `reveal-evidence-row[data-columns]`, `pod-chips`. Changed meaning: `pod-strip` (now the band wrapper). Removed: none.

---

# Round 3 — blind-review verdicts H8–H11 (shell)

> Brief: `/tmp/le-round3.md` §SHELL. Same file ownership as rounds 1–2. No git state changed, no dependencies. Dev server at 127.0.0.1:5290 reused (not started by me).
> Evidence (2026-11-07): unit gate 14:1x · smoke e2e full runs 14:2x–14:4x (see table) · captures `tmp/le-hero-r3b/shell/` 14:1x · blind read of those captures by a sub-agent (images only, exact reviewer questions) 14:2x.

## Tasks

| # | Defect | Status | What changed · evidence |
|---|---|---|---|
| H8 | "$640 is the headline, the small number" | **PASS** | `RevealHeadline.tsx`: new `Multiple` line directly under the number — `Chi phí $1,60 → giá trị $640` + pill `×400` (17/20 px, `reveal-multiple`, `reveal-multiple-times`), computed by pure `valueMultiple(econ)` = value / totalCost, hidden when cost ≤ 0, value ≤ 0 or ratio < 2 (`MIN_MULTIPLE`); `multipleText` prints whole numbers from ×10, one decimal below (`×2,5`). "Ước tính" left the eyebrow (now plain "Giá trị quy đổi"); the DEMO badge left the title row; both moved with "Tổng hôm nay" into one `Footnote` line (`reveal-footnote`) under the figures grid (12 px, ink-2). `reveal-period-total` keeps its id (and now rounds like the KPI strip). Stopped variant gets the same footnote (no period total). Unit: `valueMultiple.test.ts` (3); `missionHud.test.tsx` asserts the multiple text, `×400`-style value, footnote contents, and that "Ước tính" comes after the headline in the card. e2e "mission runs deterministically…": multiple visible with `×round(value/cost)` when cost > 0 and ratio ≥ 2 (count 0 otherwise), footnote holds the period total + Ước tính + demo badge below the headline box, the eyebrow over the number has no "Ước tính". **Blind read (verbatim):** "Headline number on the central card: '$640' (very large, bright green, centered). The first line directly under it reads: 'Chi phí $1,60 → giá trị $640' followed by a green pill '×400'. … The card reads as an achievement: $640 dominates by a wide margin — it is roughly 8–10x the size of any other text, green, and alone in the center. '$48.740' appears only once on the card, in a small gray mid-card footnote 'Tổng hôm nay: $48.740 · Ước tính [DEMO]' … $48.740 does not steal attention." · "'Ước tính' is NOT anywhere above the big number." (same answers for the 1280 capture) |
| H9 | All six evidence cards visible at 1440 without paging | **PASS** | New pure `reveal/evidenceLayout.ts` (`evidenceLayout(cards, available, minW, gap, maxRows)`): one row when the cards fit at their minimum width; two rows of `ceil(n/2)` columns when the stage is tall (`useTallStage`, `innerHeight ≥ 800` — the headline's own breakpoint) and those columns still meet 224 px; otherwise one paged row (unchanged behaviour). `useColumns` also reports the measured width. `EvidenceStrip.tsx`: CSS grid for two rows (`overflow-hidden`, no ‹ ›, `data-rows`, `data-paged`), flex + snap + ‹ › only when paged. At 1440×900 the 6-step hero shows 3×2 (352 px cards), the 8-step `m_today` 4×2 (262 px); 10+ cards fall back to paging (unit-tested). At 1280×720 the stage is short → one paged row of 4, as before (brief: acceptable). Unit: `evidenceLayout.test.ts` (4). e2e: new "at 1440×900 a six-step mission shows all six evidence cards at once, without paging" (`data-paged=false`, `data-rows=2`, no controls, every card wholly inside the row box incl. vertically, card not scrolling, above the timeline; capture `test-results/shell-round/reveal-six-cards-1440.png`); the "fits" test at 1440 now also requires `data-paged=false` + all cards in view (8 cards). **Blind read (verbatim), 1440:** "Evidence cards fully visible: 6 — 'BƯỚC 1' through 'BƯỚC 6', each with a '✓ THÀNH CÔNG' tag. Arranged in TWO rows of three … No ‹ › arrow buttons visible. No card is cut off at any edge." **1280:** "4 — 'BƯỚC 1'…'BƯỚC 4', arranged in ONE row. Yes, there are ‹ › arrow buttons … No card is cut off at an edge." |
| H10 | KPI strip read $48.727 while the reveal said $48.740 | **PASS** | Root cause: the count-up is driven by `requestAnimationFrame`, which SwiftShader starves (a few frames/s); the capture caught the last rendered frame before the one that would have hit the target. `useCountUp.ts`: a `setTimeout(durationMs)` snaps the value to the exact target and cancels the frame loop, so after `REVEAL_COUNT_MS` the figure IS the target whatever the frame rate (`countUpAt` was already exact at the end). `useValueLanding.ts`: the chip is now derived in render from `landedSeq` (hide by an expiry timer), so the first frame after Tiếp tục already counts from the old total — the old effect-set chip let one frame show the new total, then jump back. `RevealHeadline` rounds the period total the same way the strip does. e2e "mission runs deterministically…" imports `REVEAL_COUNT_MS` from `src/ui/shell/reveal/timing.ts`, waits `REVEAL_COUNT_MS + 250` after Tiếp tục and asserts `kpi-value-value` **equals** the `$…` read from the reveal's `reveal-period-total` (no retry window), then the money regex; capture `kpi-settled-1440.png`. Capture script (`tmp/capture-shell-r3b.cjs`) read-outs: 1440 "settled (2400 ms after Tiếp tục): kpi $48.740 · label +$640 vừa ghi nhận · reveal said Tổng hôm nay: $48.740"; 1280 the same. **Blind read (verbatim):** D (1440) "Yes — the leftmost KPI tile reads exactly '$48.740'." E (1280) "Yes — the leftmost KPI tile reads exactly '$48.740'." C (400 ms after Tiếp tục, chrome still fading in) "big number '$48.100'; small line under it '+$640 VỪA GHI NHẬN'" — the count starting from the old total, as designed |
| H11 | Rail stays bright beside the modal | **PASS** (dimmed, not justified) | `AppShell.tsx`: the `NavRail` wrapper moved inside `chrome-dimmable`, so it dims (`opacity-15`) and is `inert` with the rest of the chrome while the reveal is up; nothing else about its geometry changed (same absolute offsets). The reveal is modal in intent (Tiếp tục / Escape are the ways on), so a reachable rail beside it was the inconsistency, not a feature. jsdom `AppShell.test.tsx` "dims the whole chrome, rail included…" (asserts `nav-rail` inside the dimmable). e2e: the rail is inside `chrome-dimmable[data-dimmed=true]` while the reveal is up. **Blind read (verbatim), 1440:** "The left vertical icon rail is dimmed, the same as the rest of the chrome. Its icons are dark gray outlines on a near-black translucent strip, comparable in brightness to the dimmed top KPI strip … The rail is not brighter than the KPI strip." 1280: "Left vertical icon rail: dimmed, same as the rest of the chrome … Not brighter." |

Also from the blind read, not a defect: "the blue 'Tiếp tục' button … its bottom edge comes within a few pixels of the top of the BƯỚC 3 card — close, but not overlapping" → evidence header margin `mb-1.5 → mb-2` after the capture (not re-captured; e2e green after the change).

## Exit gate (from `apps/living-enterprise`)

| Check | Result |
|---|---|
| `npx tsc --noEmit` | exit 0 |
| `npx eslint src --max-warnings=0` | exit 0 |
| `npx vitest run` | **62 files, 938 tests pass** (round 2: 60 / 930; new `evidenceLayout.test.ts` 4, `valueMultiple.test.ts` 3; `missionHud.test.tsx` +assertions) |
| `npx playwright test e2e/smoke.spec.ts --workers=1` | **Run 2 (full, final code): 21 passed, 0 failed, 8.2 min.** Run 1 (full): 20/21 — "office renders, intro can be skipped…" failed at `Escape` not closing the worker drawer (dialog still visible after 5 s). Not reproduced: the same test passed 2/2 when rerun alone (27 s each) and in full run 2. Not traced to a cause; the only Escape handlers are the drawer's focus trap (closes), the reveal's section (`preventDefault` + continue, only when focus is inside it) and `AppShell`'s window fallback. Recorded as not reproduced, not as fixed. Reveal-only subset before the full runs: 5/5 |
| Captures | `tmp/le-hero-r3b/shell/` (repo root): `07-value-reveal-1440.png` (×400 line, footnote, 6 cards in 2 rows, no ‹ ›, rail dimmed), `17-value-reveal-1280.png` (4 cards + ‹ ›), `09-kpi-counting-1440.png` (400 ms after Tiếp tục: $48.100 / +$640), `10-kpi-settled-1440.png` and `18-kpi-settled-1280.png` ($48.740 / +$640 VỪA GHI NHẬN), `report.json` (text read-outs), `pageerrors.txt` (empty, 0 page errors). Backup `/tmp/le-shell-r3b/shell/`. Script `tmp/capture-shell-r3b.cjs` (starts the hero `m_hr` via the store at ×16, grants approvals, shoots 3 s after finish, then 400 ms and `REVEAL_COUNT_MS + 800` ms after Tiếp tục). e2e also writes `test-results/shell-round/{reveal-six-cards-1440,kpi-settled-1440,…}.png` (cleared by any agent's Playwright run) |

## Decisions made alone

- **Two rows by viewport height, not by measuring.** `useTallStage` reads `innerHeight ≥ 800`, the same threshold the headline uses for 96 → 72 px, so the two decisions cannot disagree; jsdom (768) takes the paged path, which keeps every existing jsdom test meaningful. Measuring the free height after the headline rendered would have been a two-pass layout for the same answer.
- **Cap at two rows.** Three rows do not fit even at 900 px with the 96 px headline; more cards than 2 × columns page as before (unit-tested with 10 cards).
- **Multiple format.** `×400` from `value / totalCost` using the real `MissionEconomy` (LLM $0 self-hosted + infra); whole number from ×10, one decimal below so ×2,5 is not read as ×3; hidden below ×2 and for a $0 cost (no honest multiple). Copy in `messages.ts` (vi/en), the `×N` as its own message so it can be styled.
- **Rail dimmed + inert** (not justified as reachable): see H11.
- **Snap by timer in `useCountUp`**, not by polling the clock in a layout effect: one place, applies to the headline count-up as well.

## Requests to other agents

1. **scene (minor, seen in `18-kpi-settled-1280.png`)** — at 1280 the pod banner "Giám đốc Vận hành · phụ trách 2 nhân viên số" is partly covered by "Giám đốc Nhân sự · phụ trách 4 nhân viên số" (S11 collision-avoid).
2. **command (carried over from round 2)** — the completion toast vs the HUD record at 1280 after Tiếp tục.
3. Nothing new for the content slice.

## Chưa kiểm (not checked)

- Chưa kiểm: the two-row grid at viewport heights between 800 and 900 px other than 900, and at widths where `ceil(n/2)` columns land exactly on 224 px; the rule is unit-tested, the browser was only 1440×900 and 1280×720.
- Chưa kiểm: the count-up on a real GPU (SwiftShader only); the timer snap makes the end exact regardless, the e2e asserts it.
- Chưa kiểm: the `Escape` failure in full run 1 — not reproduced in three later runs; cause unknown (another slice's HMR during the run is a guess, not a finding).
- Chưa kiểm: `mb-2` header spacing after the last capture (e2e green, no new blind read).
- Chưa kiểm: Live Mode in a real browser (unchanged, another slice's crash); deploy, senior review (G8), secret scan, `npm run build`. Nothing committed.
- Slip to record (G12): twice in this round I put PNG paths into a parallel `read_file` batch (binary noise in my context, discarded). Every visual claim above is the sub-agent's text read of the images; none comes from those reads.

## Files (round 3)

| File | LOC | Change |
|---|---|---|
| `src/ui/shell/reveal/evidenceLayout.ts` / `.test.ts` | 28 / 27 | new — rows/columns/paged rule + `TALL_STAGE_PX` |
| `src/ui/shell/useTallStage.ts` | 20 | new — `innerHeight ≥ 800` |
| `src/ui/shell/useColumns.ts` | 45 | `widthFor`, hook also reports `available` |
| `src/ui/shell/reveal/EvidenceStrip.tsx` | 141 | grid for two rows, paging only when `paged`, `data-rows`/`data-paged`, header `mb-2` |
| `src/ui/shell/reveal/RevealHeadline.tsx` | 177 | `valueMultiple`, `multipleText`, `Multiple`, `Footnote`; eyebrow and title row without Ước tính / DEMO |
| `src/ui/shell/reveal/valueMultiple.test.ts` | 30 | new (3) |
| `src/ui/shell/reveal/messages.ts` | 39 | `multipleLead`, `multipleTimes` |
| `src/ui/shell/useCountUp.ts` | 41 | timer snap to target at `durationMs` |
| `src/ui/shell/reveal/useValueLanding.ts` | 51 | chip derived in render; expiry timer |
| `src/ui/AppShell.tsx` | 80 | rail inside `chrome-dimmable` |
| `src/ui/shell/AppShell.test.tsx` | 626 | dim test: rail inside |
| `src/ui/shell/missionHud.test.tsx` | 395 | multiple + footnote assertions |
| `e2e/smoke.spec.ts` | 899 | imports `REVEAL_COUNT_MS`; deterministic test: rail in dimmable, multiple, footnote, eyebrow, exact settle after the count; fits test: all cards in view on a tall stage; new six-card test; `expectAllCardsInView` |
| `README.md` | 83 | Value Reveal row: ×N line, footnote, two rows / paging rule, rail dims, exact settle |

Test ids added: `reveal-multiple`, `reveal-multiple-times`, `reveal-footnote`, `reveal-evidence-row[data-rows|data-paged]`. Changed placement: `reveal-period-total` and `demo-badge` (success reveal) now inside `reveal-footnote`. Removed: none.
