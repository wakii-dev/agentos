# Digital Workforce — Living Enterprise

Cinematic, interactive **4D digital-workforce office** on top of AgentOS v3: an executive
visualization layer that shows digital workers as colleagues — identity, workstation, live state,
collaboration, token economics and business value — in a navigable 3D office with time travel.

> Tagline: **Đừng chỉ triển khai AI. Hãy xây dựng một đội ngũ nhân viên số.**

## Run

```bash
cd apps/living-enterprise
npm install
npm run dev            # http://127.0.0.1:5290  (Demo Mode — no backend needed)
npm run check          # eslint + tsc + vitest
npm run build          # production bundle → dist/
npm run e2e            # Playwright (boots the dev server; WebGL on the machine's GPU through ANGLE: Metal on macOS,
                       # D3D11 on Windows; LE_E2E_GL=swiftshader for a runner with no GPU)
```

What you see on open (Demo Mode): the cinematic intro (skippable, it has the screen to itself; at its decision the
approver is seen reading and signing the page, framed so the hands and the page are not behind a monitor,
`src/scene/deskShot.ts`), then
the office **comes alive by itself** — the scripted DEMO missions run back to back at ×4 (attract loop) and
a small Mission HUD counts tokens and cost, and at completion the Value Reveal shows value, hours saved,
cost and the evidence of work. Touching any
transport control (Start, Pause, Reset, scrubber, mission template) hands control to you and stops
the loop; the timeline shows an "Auto-run" chip while it is on, and it can be re-enabled in Settings →
"Tự chạy nhiệm vụ DEMO nối tiếp".

**Render quality.** Settings → "Chất lượng hiển thị 3D": Tự động (adapts to the machine), **Mượt** (Smooth:
a fixed light profile for slower computers, also a one-click switch in the header's "Hiển thị" popover),
Cao, Cân bằng, Thấp. The choice is kept for the next visit. On "Tự động", a machine that stays under
40 fps for 5 s is offered Smooth once per session. "Tự động", Mượt and **Cao** start at the screen's own pixel ratio
(capped at 2) and settle the resolution once from a measured frame rate, with no flash or pop (`src/scene/adaptiveQuality.ts`).
Cao settles only its resolution, never its look (AO, bloom, reflections stay): on the M2 Retina at 2× it ran 35–40 fps,
settled at 0.775 of the device pixels it runs 54–60 fps.

**FPS and draw-call probe** (spec R-30): with a dev server running,
`node scripts/fps-probe.cjs --size 1440x900 --min-fps 45 --target-calls 250` drives every scenario
(default, tower in section, each floor, walk, follow-workflow, presentation, X-Ray, the 60-second day)
in Smooth, Auto and High on the local GPU, writes `test-results/fps-probe.json` (machine, GPU, browser
included) and exits non-zero when a gated quality (Smooth and High by default, `--gate`) runs under
45 fps. `--gpu-timers` adds GPU ms per render pass; `--uncapped` lifts vsync for a remote desktop.
`e2e/budget.spec.ts` holds the draw-call targets; exceptions go in `e2e/budget-exceptions.json`.

## Layout

The 3D canvas fills the whole viewport and the UI floats over it as glass. The layers are transparent
to the pointer and only the chrome takes events, so orbit and click work everywhere else.

| Piece | Behaviour |
|---|---|
| Nav rail | Icon-only, floating, an opaque card (the office does not show through it); the label appears on hover or keyboard focus and is always the link's accessible name. |
| Header | Two slim floating glass pills (hairline edge, soft shadow, the card radius) with the stage between them: wordmark + FPT mark + where it is set + mode; **Hiển thị**, camera, VI/EN, Present, replay intro, fullscreen. |
| Display ("Hiển thị") | What is on screen (`src/engine/display.ts`), one choice read by the scene and the shell, kept per viewer in localStorage. Presets: **Ngắm văn phòng** (default: the office, the slim header, the command pill and this control; names on hover), **Điều hành** (+ headline numbers, team strip and banners, timeline, mission card), **Đầy đủ thông tin** (everything, name tags always on). Per layer: name tags off / on hover / always, digital worker emblems, team banners, work flow, headline numbers, team strip, timeline, mission card; a change that matches no preset reads "Tuỳ chỉnh". The header popover and Settings show the same form (`src/ui/shell/DisplayOptionsForm.tsx`). A mission the executive gives from the command bar shows the timeline and the mission card even in "Ngắm văn phòng" until its Value Reveal is dismissed (`src/ui/shell/useLayer.tsx`); the Value Reveal and approvals always show; Presentation Mode uses at least the "Điều hành" layers. In "Ngắm văn phòng" the nav rail fades back until the pointer or focus reaches it. |
| Name tags + LED card | No tag at rest in "on hover": the person under the pointer gets the **LED info card** (dark glass, an edge glowing in their kind colour, a dot-matrix title; name, role, team lead, live state with a pulse, the step they are on, today's output, autonomy, "bản k/N" for a run; a person gets the warm version with no metric). It sits beside the head with a thin leader line, never off-screen, fades in 120 ms, stays while the pointer moves onto it, and a click opens the profile (`src/scene/NameplateLed.tsx`, `nameplateInfo.ts`, placement `nameplateLayout.placeCard`). The selected person, the one the camera follows and the two ends of a handoff keep a compact one-line tag (status dot + name, ~11.5 px, at most 160 px); "always" gives everyone that tag; "off" leaves speech bubbles only (`nameplateLayout.tagKind`). Speech bubbles are dark glass too. |
| Digital workers | Owner design sheet (2026-11-08): a realistic person in a silver-grey tech uniform with a DW-xxx staff badge, on the same licensed rig as everyone (`public/models/worker.glb`). LEDs in four places only (collar, shoulders and arms, the "DW//" chest logo, one line down the back), their colour the status only: green online, blue processing, yellow waiting for approval, red error, dim white resting (`src/scene/figureShaderLed.ts`). Thin lines near by and at mid range, at least 5 px wide only far off. AI, automation and the coordinator are told apart by the shoulder icon and the badge, never by LED colour; automation stays seated. No rings on the floor: the followed or selected person gets a soft pool of light. A small progress bar over a digital worker while it processes, filled from its real step on the mission clock (when the share is not known, always in Live, a block a third of the bar long glides to and fro inside it: always some colour, never a claimed share); hidden further off than about 9–13 m, where it would no longer read (`src/scene/progressBar/`). Every figure is solid; nothing fades to a see-through ghost (columns and plants that stand in the view step aside in about 0.2 s, `src/scene/occluders.ts`). |
| "Thêm" menu | Owner 2026-11-08 ("fewer features, finish the core first"): Ask-and-fly, X-Ray, What-If + Two futures, the day in 60 s, the proposal card and the heartbeat HUD are one entry in the header (`src/ui/shell/moreFeatures.ts`). The intro replay and Presentation stop the day replay and leave walk mode first (`store.leaveForShow`). |
| Figure menu | Right-click (or long-press on touch) on a figure: **Xem hồ sơ**, **Theo dõi** (the camera stays on them, no profile), **Giao việc** (the command bar opens with "Giao cho <tên>: "), **Đi tới** (walk mode walks up to them, `useWalk.walkTo`). Arrows move round the ring, Enter acts, Escape or a click elsewhere closes (`src/ui/shell/FigureMenu.tsx`, `src/scene/figurePointer.ts`). |
| DEMO labels | Hidden by default (owner: "bỏ chữ demo, biểu diễn như thật"). **Settings → Hiện nhãn DEMO** brings every badge back at once (one hook, `useShowDemoLabels`, `src/ui/common/demoLabels.ts`), kept per viewer. Honesty stays: Settings → Giới thiệu always says "Số liệu vận hành là mô phỏng" in Demo Mode, every number keeps its Simulated / Measured / Estimated tag, the 14 platform workers keep their provenance line, and Live Mode never shows a simulated number. |
| Walk dock | `data-testid="walk-dock"`, bottom centre (on the timeline when it shows): the walk controls (`src/ui/walk`). The command pill sits just above it and steps aside while walking. |
| KPI strip | Five headline tiles (value, hours saved, total cost, success rate, active workers), each linking to the panel behind the number; the other metrics live in those panels. Tiles size to their content, so a number is never cut. The period grows with every DEMO mission that completes: when its reveal leaves the stage, the value and hours tiles count up to the new totals and the value tile says "+$X vừa ghi nhận" for a few seconds (`src/ui/shell/reveal/revealStore.ts`). While the AI coordinator mobilises a team, the last tile counts the roll call ("1/4 nhân viên số được huy động"), the same number the mobilisation panel shows. Live Mode shows only measured numbers and N/A. |
| Contextual panel | 400 px, floating, toggled by the button on its edge (`store.panelOpen`). Closed by default on `/office`, opened when navigating to any other view; closed, the toggle is a whole pill one margin in from the edge. A closed panel stays mounted, so typed filters and scroll content survive. |
| Mission HUD | Only what the timeline does not show: this mission's tokens and cost while it runs (AI cost reads "$0 (mô hình tự vận hành)" on self-hosted models; money never shows more than two decimals); the approval it waits for; after the Value Reveal, the record of the value (or of the stop). Moves between four slots so it never covers an active worker or their nameplate (`src/ui/shell/hudSlots.ts`). |
| Value Reveal | When a mission ends (Demo Mode only, once per run), the stage dims and the whole chrome dims with it (rail included), and a card takes the stage between the header and the timeline: the mission's title, the converted value counting up very large and centred, under it the contrast it is read against — "Chi phí $1,60 → giá trị $640 ×400" from the real numbers (hidden when the cost is $0 or the multiple is under ×2) — then time saved, steps succeeded, the cost of execution reconciled on one line (AI $0 (mô hình tự vận hành) + hạ tầng $Y = $Z), who approved, and one footnote line for the small print: "Tổng hôm nay: $X" (the period with this run in it) · Ước tính · DEMO. Then an **evidence strip** with one card per step (worker, outputs, tokens, duration; a card opens that worker's profile). Every card is on screen when they fit: on a stage ≥ 800 px tall the cards stack in two rows (six steps at 1440×900 show all six); only more cards than that page, one row snapping by whole cards with ‹ ›. **Tiếp tục** (or Escape) brings the chrome back, the KPI strip counts up to exactly the total the reveal announced (a timer snaps the figure at the end of the count, so a starved frame never leaves it short), and the HUD keeps the record. A mission that did not finish every step shows **Đã dừng**, where and why, the cost incurred and no value, with the evidence up to the failure in view, and nothing lands. Reduced motion: no count-up, one static layout. Scrubbing back past the end and forward again does not replay it or count the value twice; a reset or a new mission does. `src/ui/shell/reveal/`. |
| Timeline | Slim floating bar: transport + scrubber, step chips (the running step is the brightest thing in the strip and names its worker in full). The latest activity floats above it as a caption. |
| Profile drawer | 440 px over the panel, above the timeline; modal, Esc closes. Above the tabs, at a glance: identity, what they are on now, who with, value contributed. Digital Trust (Economy tab) shows the real delegation level L0–L5 in plain language beside success, failure and intervention. |
| Teams legend | On the Living Office only, always visible (Demo Mode): a colour key (employee, digital worker AI, digital worker automation, "1 person leads a whole team"; 11 px) and a "Đội" strip with one chip per team, "<role> · N nhân viên số" (ten teams on the current cast). A chip moves the camera to the person at the head and opens their card, which lists the team. Counts come from `Worker.supervisorId` (`shell/pods.ts`); nothing in Live Mode. A fixed-height band under the KPI strip (`PODS_BAND_H`); the chips scroll rather than wrap. The band (`data-testid="pod-strip"`) spans the free stage at full width from the KPI strip's bottom edge to the chips' bottom edge: the scene keeps nameplates out of it. |
| People | Human colleagues share the office, and one person leads many digital workers (`Worker.supervisorId`). The roster groups each department by person with their team under them (a department with nobody in it, such as the executive meeting space, is not listed; a department header still focuses the camera on its zone); a person's card opens on "Đội nhân viên số của tôi" with live states, and a worker's profile names "Người phụ trách". People have a warm "Nhân viên" tag, a filter of their own, and no metrics. They never enter a KPI, and there are none in Live Mode, where the roster is a flat list. Roles and who leads whom are illustrative. |

**Executive in the loop:** a mission you started waits at its approval gate until you press **Duyệt** (the store holds it; scrubbing is not held). The attract loop and Presentation Mode play the script through, and there the approval card only informs.

Geometry has one source: `src/ui/shell/layout.ts`. Presentation Mode places its card around the
chrome by test id (`src/ui/presentation/useChromeRect.ts`).

Live Mode (read-only, optional): run the portal BFF reachable at `/bff` and start with
`VITE_BFF_PROXY=http://127.0.0.1:<bff-port> npm run dev`, then switch **Settings → Live**.
The adapter only calls `GET /bff/api/workers` (all pages, up to 10 × 50), `GET /bff/api/metrics/value/summary`,
`GET /bff/api/v2/runs`, `GET /bff/api/approvals` and the SSE firehose `GET /bff/api/runs/stream`
(permissions `workers.read`, `metrics.read`, `sse.run`). Each source degrades on its own: a user without a
permission (403) sees that part as N/A with the reason "Không có quyền xem …" and everything else keeps working
(`metrics.read` and `sse.run` are finance roles only); a 401 sends the user to the portal login (back to this page);
network / 5xx is N/A and retried
with backoff and jitter. See `src/adapters/liveSources.ts`.
It never triggers workflows and never shows simulated numbers while in Live Mode. The roster does not say whether a
worker uses a language model, so its kind is "unknown" (no AI or automation claim); an org unit that maps to none of the
departments is "Chưa rõ khối" (`department: null`), counted in no department; every period number the roster does not
report (duration, hours, cost, value, …) is N/A, never 0 (`WorkerStats.reported`, `src/adapters/liveMapping.ts`).

## Architecture

```
AgentOS v3 (workers · runs · approvals · metrics · SSE)
        │  read-only                      scripted DEMO missions (deterministic)
        ▼                                          │
src/adapters/liveAdapter.ts            src/adapters/demoAdapter.ts · src/demo/**
        └──────────────► src/engine/store.ts (zustand, single writer) ◄─────────┘
                                  │ projectMission(mission, tMs) — pure, memoised
                                  ▼
        src/scene/** (R3F office, avatars, links, camera, intro, effects)
        src/ui/** (shell, KPI, profile, mission control, collaboration, economy, tokens, time travel, presentation)
```

* `src/domain/` — types, provider-specific token pricing, economy formulas (tested; N/A instead of ÷0).
* `src/engine/` — projection (event → state), store, clock, camera presets, autopilot (demo attract loop).
* `src/scene/` — procedural 3D: reflective floor + glowing zone strips, world-space facade shader for the
  intro city (`cityMaterial.ts`), seated avatars with faces/badges, desk screens with content, light pools
  and handoff arcs that read from the executive overview, N8AO + bloom + vignette post-processing.
* `src/demo/` — 86 digital workers (31 AI, 55 automation) and 14 people leading them in illustrative roles, in team pods over three floors (48×40 m each), and 5 missions, set at FPT Retail in Ho Chi Minh City. AI workers run on self-hosted models, so token cost is $0 and their cost is infrastructure. See "The workforce" below.
* `src/engine/ambient.ts` — the office's own background work in Demo Mode: workers the running mission does not use work in cycles and hand short labelled pieces of work to pod colleagues (at most 4 at once). Deterministic (seeded by mission time and ids), never touches the mission's people, carries no tokens, cost or value, and is excluded from "on a mission" counts. Off in Live Mode.
* Every number is tagged **Simulated / Measured / Estimated**; the **DEMO** badges show when Settings → "Hiện nhãn DEMO" is on (off by default).

## The workforce (Demo Mode)

| | Count | Where it comes from |
|---|---|---|
| Real workers | 14 (4 AI, 10 automation) | The AgentOS CI roster, read-only snapshot 2026-11-07 (`src/demo/platformSnapshot.ts`): name, delegation level, skill types, workflows. `source: "platform"`; the profile says "Từ nền tảng AgentOS (CI, 2026-11-07)". |
| Their parallel runs | 38 desks in all | Each real worker runs N copies at once, N = clamp(2 + round(4·ln(1+runs)/ln(1+maxRuns)), 1, 6) from its relative CI volume `ciRuns30d`; an offline worker runs 1 (`src/demo/instances.ts`). The busiest (An Điều Phối Ticket AMS) runs 6. A run reads "<name> · bản k/N" (en "· run k/N"); the period's simulated numbers are shared between the runs, so the totals do not change. |
| Demo roles | 23 (7 AI, 16 automation) | One job each, built only from the platform's 17 registered skill types, for FPT Shop (6), Long Châu pharmacies (6), Long Châu vaccination (5) and the back office: CNTT (2), kế toán (2), pháp chế (2) (`src/demo/rosterRoles.ts`). `source: "roster"`: no provenance claim and no per-worker tag; the Settings disclosure ("Số liệu vận hành là mô phỏng") and, when switched on, the DEMO badges cover them. |
| People | 10 team leads | Role titles only (`src/demo/humans.ts`). Each leads one pod of 4–8 digital workers; every digital worker has exactly one lead. The five department heads take part in the missions; the five Stage 5 leads (two AMS/IT, three store-side) run the office's background work. |
| Floor | 48×40 m, 10 pods in 3 rows | `src/demo/layout.ts`: the lead at the front, members in two rows behind (2.3 m × 2.25 m seat pitch), pods 10 m apart across and 9.2 m between rows; the meeting room behind the back row, the executive space and reception at the front. The default camera is solved so every pod is in frame with each seated figure ≥ 30 px at 1440×900 (`src/scene/defaultFrame.test.ts`). The "low" quality tier draws everyone with the simple figure. |

KPIs count every run as a digital worker (86 since the density slices; the table above is the Stage 5 cast it grew from). Every operating number is simulated and labelled.

## Conventions

- Brand logos: real files in `public/brand/`, used as-is; where each came from is in [`public/brand/SOURCES.md`](public/brand/SOURCES.md), the chain/mission mapping in `src/demo/brands.ts`.

Same gates as the portal: semantic tokens only (`src/styles.css`), bilingual copy via
`defineMessages`/`t` (vi source, en overlay), lucide icons, ≤ 300 LOC per component, no external
assets (all 3D is procedural), no secrets, no production writes.
