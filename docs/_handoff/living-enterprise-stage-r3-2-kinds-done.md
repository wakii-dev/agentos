# living-enterprise — Stage R3-2 KINDS done (human / AI / automation look + behaviour)

> Brief: scratchpad/kiro/brief-kinds.md · Reads: living-enterprise.md §"WIP handoff 2026-11-08", living-enterprise-r3.md, living-enterprise-stage-r3-0-done.md, rules.md G4 + P4
> Date: 2026-11-08 · Machine: Mac, Apple M2, GPU lane ANGLE Metal · No git writes.

## Result

- **The last open item is fixed and gated.** `followCamera.handoffShot` keeps the travelling packet's route points in the pair shot (`routeKept`, already in the WIP snapshot 4efb0497). This run proves it:
  - The unit test is red without the fix: `m_today handoff|w_coordinator|w_export shot@+3000 t+3000: packet at -2,467`.
  - The e2e is red without the fix: `the packet is in frame`, received 1.005084 at scene.spec.ts:253. This reproduces the reported 1.004.
  - Both are green with the fix.
  - The fix is unchanged this session: `followCamera.ts` equals HEAD.
- **The approved decisions hold, and each now has a test:**
  - Kind colours sit at ΔE ≥ 20 from every status colour, with AI teal, automation violet and people a warm neutral (new `kindPalette.test.ts`).
  - Automation never walks (render-level e2e plus the existing `encounters.test`).
  - No chair at automation seats (render-level e2e plus the existing `chairs.test`).
  - No palette value had to change.

## Files changed (all inside YOUR FILES)

| File | Change |
|---|---|
| `src/scene/followCamera.test.ts` | The packet-in-frame test now runs over every same-floor handoff (27), not only the 20 with a station at one end, because the fix is generic. It requires more than one checked shot per handoff, and at least one handoff with a station. It is red without the fix (see above). |
| `src/scene/automation/kindPalette.test.ts` | New, 6 tests, node environment. See "Kind palette" below. |
| `e2e/scene.spec.ts` | New describe "kinds: automation workers are stations", 1 test. See "Stations as drawn" below. |

`followCamera.ts`, `src/scene/automation/*.ts(x)`, `encounters.ts` and `encounters.test.ts` are unchanged.

## Contracts

- **Untouched:** `handoffShot(from, to, boxes, lens, s?)`, `followShot`, `pairShot(…, keep)`, `routeKept`, `staysAtStation` and `hasChair`.
- **Read by the new tests, not changed:**
  - `styles.css` tokens `--color-{ai,automation,human,status-*}` and `KIND_HEX`/`STATE_HEX` in `ui/labels.ts`.
  - The scene graph names `desks-<f>` › `desk-seat`, `automation-stations-floor-<f>` › `automation-station` (`userData.ids`) and `worker-<id>`.
  - The modules `building/floorView.ts` (`currentFloorView`, `keepsZ`), `engine/levels.ts` (`floorOf`) and `demo/lobby.ts` (`FRONT_DESK_ID`), loaded at runtime and never copied.

### Kind palette (`kindPalette.test.ts`)

- **Every theme block.** The test scans `styles.css` by brace depth. `@theme` holds nested `@keyframes`, and a light theme could sit in `@media`, `@layer` or a selector. Each block that sets a kind or status colour is checked over the base values.
- **Hue identity, in CIELAB LCh.** The bands below hold in every theme block and for `KIND_HEX`:

  | Kind | Hue | Chroma | Lightness |
  |---|---|---|---|
  | AI | 180–235° | ≥ 25 | ≥ 60 |
  | Automation | 280–330° | ≥ 40 | ≥ 55 |
  | People | 30–100° | 4–25 | ≥ 70 |

- **Distance.** CIEDE2000 ≥ 20 from every `status-*` colour and between kinds, in every theme block. `KIND_HEX` is held to the same distance from every `STATE_HEX`.
- **Self-test.** The check is fed a synthetic `@media (prefers-color-scheme: light)` block and a `[data-theme="light"]` block. It must find both, and flag info = AI teal and an orange people colour.

### Stations as drawn (`scene.spec.ts`)

- **Per floor (presets `floor-0`, `floor-1`, `floor-2`):**
  - No `desk-seat` instance within 0.35 m of an automation seat, and one at every other desk.
  - The chair count equals desks minus stations.
  - Every automation worker on the floor has a station instance, within 0.05 m of its seat.
  - Its `worker-<id>` group sits on the seat and holds no drawn mesh.
- **Over the hero mission:** the same checks at 9 moments on the default floor.

## Gates (run in `apps/living-enterprise`)

| Command | Result |
|---|---|
| `npx tsc --noEmit` | 0 errors (final run). One earlier run had 1 error in `src/scene/density/probe.scratch.test.ts`, a DENSITY file that was being edited at the time; it was gone by the final run. |
| `npx eslint src --max-warnings=0` | 0 |
| `npx vitest run src/scene/followCamera.test.ts src/scene/automation src/scene/encounters.test.ts src/scene/humanDigital.test.ts src/scene/chairs.test.ts` | 6 files, 111 tests passed. followCamera.test logs: live heads checked on 27 of 27 same-floor handoffs; 54 packet shots over 27 handoffs, 40 of them with a station at one end. |
| Full `npx vitest run` | not checked (the brief asks for my files only) |
| `e2e-lock.sh npx playwright test e2e/scene.spec.ts --workers=1` | **14/14 passed in 3.0 min** (final run). Global setup: `ANGLE (Apple, ANGLE Metal Renderer: Apple M2, Unspecified Version) (Chromium 156.0.8078.4)`. This is the first verified run of `--use-angle=metal`, and it works. |
| Mutation: fix off (`routeKept` returns `[]`) | unit test red (1 failed, 4 passed); e2e red at scene.spec.ts:253, received 1.005084 |
| fps-probe | not checked (no performance-related change) |

Earlier runs of the full spec during this session ended with 14/14, then 11/14 and 12/14 passing. Every failure came from other workers' edits reloading the dev server, not from these files:

- `pageerror: groupOf is not defined` while `src/demo/meetings.ts` was being edited.
- `[vite] SyntaxError … adaptiveQuality.ts does not provide an export named 'FPS_BOUNDS'`.
- `window.__le_scene` / `__livingEnterpriseStore` undefined after a page reload.
- `enter()` timing out while the app did not boot.

In each of those runs the packet assertions at :253 had already passed. The final run, once the tree had settled, was 14/14. Stations per floor in that run: floor 0 has 28 desks, 14 stations and 14 chairs; floor 1 has 28 desks, 16 stations and 12 chairs; floor 2 has 44 desks, 27 stations and 17 chairs. DENSITY had grown the roster between runs; the first run had 24/11/13 and 23/12/11 on floors 0 and 1.

## Visual bar

The captures were read through a sub-agent at 1440×900:

| Capture | Path |
|---|---|
| Approved reference | `tmp/le-hero-r3/04-running-follow.png` |
| Handoff frame, fix off | `/tmp/le-kinds/nofix-live-handoff.png` |
| Handoff frame, fix on | `/tmp/le-kinds/fix-live-handoff.png` |

- **With the fix vs without: better.** In the frame without the fix, the packet is a sliver at x ≈ 0–10 and the sender's bubble touches the nav rail. With the fix, the packet is a clear glow at about (315, 455) and the bubble sits clear of the rail. Figure size and clutter are about the same.
- **The cost, measured with a real THREE camera at 1440×900 over the 27 handoff shots at +3 s:**
  - 14 shots are unchanged.
  - The hero shot `w_coordinator>w_export` goes from figures of 112/112 px with the packet at x = −2, to 96/86 px with the packet at x = 132.
  - The other 12 changed shots lose about 15–25 % of figure height (for example 180→137 px and 233→179 px). That is the step back needed to keep the route on stage.
  - In the e2e mid-flight test the ends are w_coordinator 91 px and w_export 88 px, inside the 80–150 px hero band.
- **Against the approved 04-running-follow: worse in framing, but not caused by this fix.** The reviewer measured figures of about 30–50 px today against about 200–300 px in the reference, with about 28 % of the frame given to ceiling and a cluttered foreground (whiteboard, planter, plants). Those figure sizes are the reviewer's estimates; the THREE-camera measurement of this shot gives 88–96 px. The same distance and clutter are in the frame without the fix, so they come from today's base follow framing and the new interior, at a different moment and on a different build. See Requests.

### Tried and reverted (followCamera.ts is back at HEAD)

1. **Route points need only the safe area, without tag room.** No shot changed.
2. **Route points need only the full frame (24 px margin).** This brought 21 of 27 shots back to their earlier size. I rejected it because it lets the packet pass under the nav rail, which hides it.
3. **Finer distance steps `[1, 1.1, 1.2, 1.35, 0.75]`.** About 15–20 % larger figures on 10 shots, and the hero shot did not change. It also changes `teamShot` and `approvalShot`, which no reviewer has seen, so it is left as a proposal (Requests, item 4).

## What is left

- Nothing in the KINDS brief is open.
- The app has one theme today (`html { color-scheme: dark }`; there is no light block in `styles.css`). The "both themes" rule is enforced by `kindPalette.test.ts` and will hold any light theme the day one lands.
- The new e2e chair test was not mutation-checked. Proving it red would need an edit to `Workstation.tsx`, which is not my file. It was checked by reasoning only: without `hasChair`, seats would appear at automation desks and the count would differ.

## Requests to orchestrator

1. **The follow two-shot framing is below the approved bar.** It is pre-existing, not from this fix: figures far smaller than in `04-running-follow.png`, about 28 % ceiling, and a foreground whiteboard and planter in front of the handoff. The base follow framing (distance and height in `handoffShot`/`pairShot`, the rig in `CameraRig*`) and the foreground occluders need a pass with a visual review. `CameraRig*` belongs to the forecast row, and the interior to building/DENSITY.
2. **`text-human` is used on surfaces that are not people.** The ask title in `ui/mission/AskAnswer.tsx:81`, the pill icon in `CommandBar.tsx:63`, and the titles in `CommandComposer.tsx:131` and `MobilisationSequence.tsx:58`. `styles.css` says a kind colour is "used for that kind ONLY". Suggest `text-accent` or `text-ink-2` (owners: ask / mission).
3. **Palette points, for the owner to decide; the current values pass the approved rule.**
   - `--color-automation` #e879f9 (Tailwind fuchsia-400) sits at hue 323°, the magenta end of violet. A truer violet would be about 290–310°. Two neighbours at 305° and 294° make that hard: `--color-ai-2`/`--color-dept-executive` #a78bfa and `STATE_HEX.COLLABORATING` #818cf8, with ΔE 13.1 and 21.0 from the current automation colour.
   - Kind against department colours (departments are not statuses, so this is outside the approved rule): AI vs `--color-dept-it-ops` #22d3ee is ΔE 5.0, nearly the same colour. Automation vs `--color-dept-hr` #f472b6 and vs `--color-dept-executive` are both ΔE 13.1.
   - `--color-ai-2` (violet, named for AI) has no user in `src/`. Suggest removing it so that no "AI" token is violet.
4. **Optional:** finer distance steps in `pairShot` (`[1, 1.1, 1.2, 1.35, 0.75]`) win back about 15–20 % figure height on 10 handoff shots with the packet still on stage. It needs a visual review because it also moves `teamShot` and `approvalShot`. It is in my file, so I can apply it on request.
5. **Test dedupe:** `humanDigital.test.ts` (not my file) and `kindPalette.test.ts` both carry the same CIEDE2000 code. Move it to one test helper when someone next touches `humanDigital.test.ts`.
