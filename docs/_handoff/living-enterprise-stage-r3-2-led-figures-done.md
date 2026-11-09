# living-enterprise — Stage R3-2 led-figures done (owner design sheet 2026-11-08 17:40)

> Brief: led-figures, revised 2026-11-08 17:40 (uniformed people with status LEDs; replaces "LED people" and "LED eyes").
> Machine: Mac, Apple M2, GPU lane ANGLE Metal (first verified here: `ANGLE (Apple, ANGLE Metal Renderer: Apple M2)`, Chromium 156). Two other workers edited the tree during the run, so every number below is **under load**. No git write of any kind.

## What a digital worker is now

- **A real person** on the shared rig: its own skin, hair (24 styles, by id) and face from the roster, with a subtle expression driven by real events (a smile after a finished step, brows lifted when work arrives, a natural blink). Silver-grey tech uniform (`DW_UNIFORM`: jacket `#9aa1aa`, dark trousers, modern shoes on a light sole, graphite stand collar and cuffs), a navy lanyard with a staff card. Humans keep their own varied clothes and wear no LED.
- **LEDs in four places only**, all painted in the body shader (no extra mesh or draw call): a short strip in the stand collar, thin lines over the shoulders and down the arms (lit only while processing), the "DW//" logo high on the left chest, one vertical line down the back.
- **LED colour = status only** (`LED_STATE_HEX`): IDLE and COMPLETED green, WORKING and COLLABORATING blue, WAITING_APPROVAL yellow, FAILED red, OFFLINE dim white. Purple (`updating`) is defined and is never shown, because no state maps to it.
- **Three intensities**:
  - steady: soft and even;
  - running: while processing, a light runs slowly along the lines, one pass every 2.6 s;
  - pulse: when someone must step in, one cosine swell every 1.6 s, never below 42 %, never a blink.
  - Reduced motion holds each at its own level. Peak radiance is 1 in the brightest channel, which keeps luminance under the bloom threshold of 1.2.
  - The colours are scaled by their brightest channel. Scaling them to one luminance washed red to pink and blue to white under ACES.
- **Far level of detail**: lines widen to about 1.4 screen px (from the camera's pixel, not the surface derivative, which ran along silhouettes like a rim light), the collar strip becomes a thin ring all round, the logo fades out between about 3 and 8 m at 1440×900, and the hair is painted on the scalp beyond a head about 28 px tall.
- **Kind is not a colour**: AI / automation / coordinator are told apart by a printed icon on a patch on the left upper arm (spark / cog / three joined nodes) and on the badge, never by LED colour. `KIND_HEX` no longer touches the figure, its LEDs, the halo or the progress ring.
- **Staff badge**: "DW" over "001" in a 5×5 shader font, with the role icon in the card's top band. Demo: `DW-001…DW-086` in roster order, deterministic. Live: "DW" alone, no icon, no number.
- **Coordinator**, derived generically from the data and never by name: the owner of a mission's opening step (no inputs) and its closing step, plus its parallel runs (`instanceOf`). In the Demo data that is `w_coordinator` and its 5 runs.
- **Reactions**, kept from the previous run and checked against real state and mission events:
  - finished step: cheer;
  - handover: a wave to the receiver;
  - WAITING_APPROVAL: looks to the approver and waits;
  - FAILED: scratches its head.

  All are seated, small and eased over about 1 s, with at most 3 prominent at once (pure `pickProminent`), and reduced motion is respected. The FAILED hand target moved 2.5 cm off the hair.
- **Automation workers** sit on a chair like anyone and never leave it. Chairs are back at every desk. Their progress ring shows only while running, in a quiet processing blue. Waiting and failed are left to the LEDs and the desk's own state ring: the ring used to be a third light in that colour on the floor, and it outshone the worker.
- **Floating kind emblems and stems are gone.** No far-view marker was added. My reasons:
  - The owner's text limits LED to four places on the body.
  - At the default camera the collar and arm LEDs plus the silver uniform tell a DW from a person.
  - Waiting and failed already have the desk's state ring.
  - `display.emblems` now switches the shoulder and badge icons.
- **Token-free** (in `src/ui/profile/EconomySections.tsx`, the component that shows tokens):
  - A Demo automation worker shows the chip "Đồng nghiệp miễn phí token" / "Token-free colleague" in place of any token figure, in "Kinh tế token" and in the mission-token row.
  - Live (`source` undefined, kind only guessed from names): nothing special, and "Mức dùng tính phí" is N/A with "Hệ thống chưa báo số token theo từng nhân viên". Before this, Live showed 0-token rows that were made up.

## Audit of the previous run (kept / removed)

**Kept:**
- automation drawn as seated people on the shared rig;
- station geometry deleted (`AutomationStations`, `StationSeat`, `stationGeometry`);
- progress rings (`automation/ProgressRings.tsx`, `progressRing.ts`);
- reactions (`humanRigReactions.ts`, `figureProfileCue.ts`, `cueAt`, `pickProminent`, `avatarRig` reactions);
- `humanRigParts.ts`.

**Removed (replaced by the design):**
- the LED dot grid (`ledSurface`, `ledGrid`, `LED_BAND_GLSL`, `ledLevel`);
- LED eyes (`ledEyes`, `eyeVisibility`, `EYE_*`);
- the dark LED body, `ledOf(kind)`;
- the kind-coloured fallback LED rows;
- `metresPerPixel`.

**Renamed:** `EyeMood` → `FaceMood` ("neutral" | "smile" | "attentive"), `Cue.eyes` → `Cue.face`, `HAPPY_S`/`WIDE_S` → `SMILE_S`/`ATTENTIVE_S`.

The two tests left red at the hold (`humanDigital.test`, `avatarSkin.test`) are rewritten for the new design. Only the assertions the owner's decision changed were changed; every other check is kept.

Scratch files: my own `src/scene/zz_ledprobe.scratch.test.ts` and `e2e/zz_led_*.spec.ts` are deleted. `src/scene/building/zz_density2.scratch.test.ts` and `src/scene/intro/zz_scratch*` belong to the density and intro slices.

## Files

| File | Change |
|---|---|
| `src/ui/labels.ts` | add `LedStatus`, `LED_HEX`, `LED_STATE_HEX` (LED only; the `KIND_HEX` comment now points at kindPalette.test) |
| `src/ui/labels.test.ts` | new, 5 tests |
| `src/scene/figureShader.ts` | rewritten: `dwPaint` (uniform, collar, zip, cuffs, shoes, badge, shoulder patch, 4 LEDs), scalp hair (`hairMask`), face expression (`uFace`), `figurePaint(p, depth, …)`, `bodyMaterial(dress, head, badge)`, `FigureUniforms`; cache key `figure-body-10` |
| `src/scene/figureShaderLed.ts` | new: `ledOf(state)`, `pulseAt`, `runAt`, `ledRadiance`, `setLed`, `ledUniforms`, `LED_SHARED`, `tickLeds`, `cameraPixel`, `LED_GLSL` |
| `src/scene/figureShaderLed.test.ts` | new, 9 tests |
| `src/scene/figureShaderBadge.ts` | new: 5×5 font, `badgeCodes`, `badgeOf`, `ROLE_ICON`, `BADGE_GLSL` (`badgeText`, `roleIcon`) |
| `src/scene/figureProfileRole.ts` | new: `coordinatorsOf`, `roleOf`, `staffNoOf` |
| `src/scene/figureProfileRole.test.ts` | new, 8 tests (role, staff number, Live, font) |
| `src/scene/figureProfile.ts` | `FaceMood` rename (reaction rules unchanged) |
| `src/scene/figureProfile.test.ts` | new, 9 tests (reaction mapping truthful, at most 3) |
| `src/scene/figureLook.ts` | `dressOf` (DW uniform, natural skin offline), `hairStyleOf`, `DW_UNIFORM`, hair for everyone; `ledOf`/`KIND_HEX` gone |
| `src/scene/humanRig.ts` | `buildFigure(…, badge?)`, `Figure.hair`, `Figure.uniforms`, LEDs set on state change, face every frame, FAILED hand off the hair |
| `src/scene/humanRigReactions.ts` | `driveFace` for a person's face; scratch hand off the hair |
| `src/scene/PersonFigure.tsx` | badge from the store, `tickLeds`, hair level of detail (hysteresis) |
| `src/scene/WorkerAvatar.tsx`, `src/scene/avatarSkin.ts` | fallback: status LEDs per figure (collar, upper arms, logo bar, back), one draw call |
| `src/scene/avatarSkin.test.ts` | the LED test rewritten; the graphite-head test removed (owner decision) |
| `src/scene/humanDigital.test.ts` | rewritten, 8 tests (uniform, solid, one shader, LEDs DW only, colour by status not kind, packets) |
| `src/scene/KindBadges.tsx` | emblems and stems removed; neutral focus halo, hidden list, rings |
| `src/scene/NameplateProjector.tsx` | tag lift no longer sits on an emblem |
| `src/scene/automation/{station.ts,ProgressRings.tsx,progressRing.ts}` | comments; rings running-only, LED processing colour, quieter |
| `src/scene/automation/kindPalette.test.ts` | kept for the CSS kind tokens (chips, legend) and for `KIND_HEX` (still used by avatarGeometry and WorkstationScreens); took over the chip-contrast and one-palette checks |
| `src/scene/chairs.ts`, `src/scene/chairs.test.ts` | deleted (every desk has a chair) |
| `src/scene/Workstation.tsx` | chairs restored only (filter and import removed) |
| `src/ui/profile/EconomySections.tsx`, `src/ui/profile/messages.ts` | `tokenView`, `TokenFree`, `tokenFree`, `tokensNotReported` (vi + en) |
| `src/ui/profile/tokenFree.test.tsx` | new, 5 tests |
| `e2e/scene.spec.ts` | see below |

Contracts:
- `buildFigure(scene, animations, person, offline, badge = null)`: the old 4-argument callers (MeetingPeople, LobbyVisitors) are unchanged and keep hair always on.
- `material.userData.figure: { face: {value: Vector3}, led: LedUniforms | null }`. This replaces `userData.blink` and `userData.led`.
- `tickLeds(LedFrame)`: any figure calls it once a frame.

## e2e/scene.spec.ts edits (owner decision changed them)

1. **KINDS "no chair and no figure at an automation desk, its station on its seat"** becomes **"a chair at every desk, every automation worker drawn seated on its own and never leaving it, through the hero mission"**. `chairs === desks` on each floor, a skinned figure in `worker-<id>`, no `automation-station*` object, a progress ring per automation worker, within 0.05 m of its seat at 9 moments of the hero mission.
2. **"kind halo and emblem"** becomes **"halo … when in focus"**: `kind-stem` count 0 (was = digital workers); the halo checks are unchanged.
3. A KINDS comment in "in-person vs call share" now says "sits on its chair" instead of "is a station".
4. New: **"the LEDs light in the status colour and nothing else, people wear none, and no emblem floats over a head"**. On every visible figure, the LED uniform equals `LED_STATE_HEX[state]` and the mode equals `ledOf(state)`; a person has `led === null`; no `emblem-*` or `kind-stem`; processing and approval both seen.
5. New: **captures** of each LED status, close / mid / far, front / back, at 1440×900, plus `overview-default` and `overview-isometric`, into `tmp/le-led/`, with `manifest.json`. The test asserts the target is in the named state at that moment.

## Exit gate (real numbers, under load)

| Check | Result |
|---|---|
| `npx tsc --noEmit` | 0 errors |
| `npx eslint src --max-warnings=0` | 0 |
| `npx vitest run` (whole suite) | 162 files / 2498 tests passed |
| my files | labels 5, figureShaderLed 9, figureProfileRole 8, figureProfile 9, humanDigital 8, avatarSkin 4, tokenFree 5, kindPalette 8, station 3: all passed |
| `e2e/scene.spec.ts` | 16/16 passed (3.8 min). An earlier full run had 2 red (`:202` and `:518`). Their DEV camera handles read undefined or 0,0,0, which looks like another worker's edit reloading the page; both passed on re-run. |
| `e2e/smoke-people.spec.ts` + `e2e/floors.spec.ts` + `e2e/budget.spec.ts` | 6/6 passed |
| budget draw calls (median) | default 209 · xray 205–210 · two-futures 217 · day 213 · walk 161 / 202 · tower-section 411 (target 450). An earlier run read 531 at default while another worker was mid-edit; the re-run read 209. |
| Smooth default | 60.1 fps |
| `node scripts/fps-probe.cjs --size 1440x900 --min-fps 45 --target-calls 250` | exit 0. Every scenario at every quality 59.2–59.9 fps (vsync-capped, M2). Draw calls in the full run: auto default 344 and high default 329, but 212 when default is measured alone (`--views default`). The full run measures default right after the previous quality's scenarios and carries their state. tower-section 411, follow 271, presentation 452. Logs in `tmp/le-led/logs/`. |
| `--dpr 2` | default 216 calls, follow 274 |
| `e2e/flicker.spec.ts` (not mine, run read-only) | 10/10 passed; worst light-only WCAG 2/s. With people (not gated): up to 3/s in 4 cells. Typing hands and the scratch hand's small rub are the likely cause; I did not isolate it. |
| fallback figure shader | compiled in the browser with no shader error, by a scratch check since deleted. Not inspected visually. |

Figures cost ≤ 1 draw call each beyond the hair range. HEAD drew 2 for everyone, because the hair mesh was always on. Near by, hair, ears and glasses add 1, as they did for everyone before.

## Honest limits

- `public/models/worker.glb` (Quaternius UAL, CC0) is a **mannequin**. It has one smooth head with no face geometry (eyes, nose and mouth are painted), mitten-like hands, puffy shoulder joints and no hair mesh; the hair is a procedural shell, hard-edged at the nape. Close-ups read as "stylised person", not the sheet's photoreal render. Getting there needs a different licensed model with a face rig and hair cards. I did not add heavy assets.
- The badge is legible only in close-up (glyph pixel 3 mm), and "DW//" from about 2 m. Further off, both average to a soft patch and the logo fades by design.
- Under a coloured zone floor, the silver jacket picks up the floor's tint (brown on red, charcoal under a magenta glow).
- At the default camera, about a quarter of the DWs show a readable LED colour. The rest face away, or their monitor hides the collar and chest. From behind at mid range only the back line shows, and a chair back can cover it.
- The procedural fallback (software renderer, model loading) has status LEDs, but its clothes and head still come from `avatarGeometry.ts`: a dark kind-tinted suit and a graphite head (request 1).

## Requests to orchestrator

1. **`src/scene/avatarGeometry.ts`**: dress a DW like the rig, in the silver-grey uniform with its own skin, hair and eyes and no kind tint, and drop `digitalHead`, `glow` and `visor`. Then `KIND_HEX` in 3D survives only in `WorkstationScreens`.
2. **`src/scene/WorkstationScreens.tsx`**: a DW desk's idle screen and floor glow are lit in the **kind** colour. The magenta automation glow reads close to the error red and contradicts "kind is not a colour". Make it neutral or follow `LED_STATE_HEX`.
3. **`src/scene/emblem.ts` + `emblem.test.ts`**: `emblemSize`, `emblemShown`, `stemLength`, `emblemTop` and `EMBLEM_NEAR_M` are now dead (only `haloShown` and `HEAD_TOP_M` are used). Delete them and their tests. Also fix the comments in `src/scene/anchors.ts:37`, `liveAnchor.ts`, `sightline.ts`, `pods.ts:22` and `figureProfile.ts` header, which mention emblems.
4. **`src/engine/display.ts`**: `emblems` now switches the role icons on shoulder and badge. Its label "Biểu tượng nhân viên số / Digital worker emblems" still fits; the comment "Small AI / automation emblem over digital workers" should say "role icon on the uniform".
5. **`src/ui/shell/PodStrip.tsx` legend** (`data-legend` human / ai / automation): its dots use the kind colours, which no longer appear on the figures. The legend should explain "LED = status" (the five colours) and show the shoulder icons for the kinds.
6. **`src/scene/encounters.ts:139-141, 185`**: the comments still speak of "a station" and "AutomationStations". Behaviour is unchanged and correct; only the comments need fixing.
7. **Live kind**: `Nameplate.tsx`'s tooltip still prints `KIND_LABEL[kind]` in Live, where the kind is a name-keyword guess. I left it, because it is outside this brief's token rule. Decide whether Live should hide it.
8. **Floor artefacts** seen in every capture, outside my files: horizontal banding and stair-stepping on the zone carpets (right side of the close-ups, the green-zone edge in the default view). Probably the crisp or density slices.
9. **Owner question**: the reference view read the kind from icons over heads. Status at the default camera now relies on the body LEDs plus the desk state ring. If the owner wants status readable for every DW at the overview, the options are a small status mark over the head (against "LED in only 4 places") or the desk glow in status colour (request 2).
