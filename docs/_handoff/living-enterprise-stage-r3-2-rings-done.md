# living-enterprise — Stage R3-2 rings done (owner 2026-11-08: no rings on the floor, a progress bar over working DWs)

> Brief: rings (+ LED handoff requests 1–6). Machine: Mac, Apple M2, GPU lane `ANGLE (Apple, ANGLE Metal Renderer: Apple M2)`, Chromium 156.
> Two other workers edited the tree during the run: every number is under load. No git write of any kind.

## Outcome

- **Every floor ring around a worker is gone, generically.** Removed:
  - FollowMarker's steady and pulsing rings;
  - the state ring, the selected glow ring and the team rings (Workstation.tsx);
  - `kind-halo` / `kind-halo-fill` (KindBadges.tsx, file deleted);
  - WorkerAvatar's landing pulse ring;
  - the automation progress rings (`automation/ProgressRings.tsx`, `progressRing.ts`, deleted);
  - the pod lead's double ring and its `pod-head-ring` anchor (PodMarkers).

  Pod rugs and their calm rims stay. Status and role: nothing on the floor (LEDs + badge). Automation progress: the running LED lines plus the new bar.
- **Soft pool** (`softPool.ts`, drawn by `FollowMarker.tsx`):
  - The followed person stands in a pool of POOL_STRENGTH.follow 0.7 of warm white. Hover and selection get the same pool, dimmer (focus 0.42).
  - Radius 1.35 m. Profile (1−r²)², which is zero in value and in slope at the rim, so there is no edge and no line.
  - Fades in over 0.6 s (smoothstep of a linear ramp), then holds steady with no pulse. It fades out the same way, and a role change eases.
  - One instanced draw per floor drawn in full, none while no pool is lit, at most 4 pools. Additive, never writes depth.
- **Progress bar over a digital worker at work** (`progressBar/`):
  - **Who:** only DWs in WORKING / COLLABORATING. Humans: never.
  - **Fill:** the worker's own step share on the mission clock (`station.runProgress`), so it pauses and scrubs with the mission.
  - **Unknown** (Live always; Demo work outside a step of its own): a slow sweep, SWEEP_S 2.8 s, over a faint fill-colour glow. Said in code comments and in a test.
  - `runProgress` lost its invented 24 s cycle fallback.
  - **Colour:** `LED_STATE_HEX.WORKING` (processing blue), peak 0.85, on a dark slate track.
  - **Size:** held 34–60 × 5–6.5 CSS px, never under 3 device px. Far away it fades out instead of shrinking: by width growth, and by the room left under the name tag.
  - **Placement:** camera-facing in the vertex shader. It floats a 2–10 px gap over the head top, under the tag foot (0.32 m), at every size.
  - **Draw cost:** one instanced draw per floor in full, no DOM per figure.
  - **Selector:** at most MAX_BARS 6, chosen by the pure `pickBars`. Order: focus (hover/selected/followed), then mission work (known fill or in a stream), then nearest, with a sticky 0.8 share.
  - **Bars step aside** when:
    - one overlaps another bar already picked;
    - a name tag covers it (`underTag`);
    - its owner speaks (the bubble wins);
    - the head is behind a column or plant (`headHidden`, as tags);
    - the bar sits under a slab from inside another storey (`behindSlab`);
    - the head is behind its own monitor seen across the desk (`behindOwnMonitor`);
    - the floor is not drawn in full, or is cut away.
  - **Fade:** in and out with τ 0.6 s (calmLight), reduced motion included. A fade is not motion; the sweep holds still under reduced motion.
  - **Head position:** in plan the bar follows the drawn head joint (`drawnHead.ts`: rig `DEF-head`, fallback `avatar-head`), used only within MARKER_MAX_OFFSET_M of liveAnchor. Measured: liveAnchor's seated head is 0.4–15 cm off the drawn head, which is visible at arm's length.
  - **Hidden list:** `sceneDebug.hidden` (who a column hides) is now written by ProgressBars (it was KindBadges). Same rule, same digital workers.
- **LED requests 1–6:**
  - `avatarGeometry`: DW in the silver uniform via `figureLook.dressOf`, with its own skin, hair and face. `digitalHead`, `glow`, `visor` and `KIND_HEX` dropped.
  - `WorkstationScreens`: no `KIND_HEX`. The idle screen is the same for everyone, and the resting DW desk glow is removed.
  - `emblem.ts` + test deleted (only `haloShown` was live, and it went with the halo); `anchors.EMBLEM_LIFT_M` deleted (dead).
  - `display.ts` comment updated.
  - PodStrip legend:
    - "Đèn = trạng thái": five dots `data-led` online/processing/approval/error/resting, no purple.
    - "Biểu tượng vai = loại": Sparkle AI, Cog automation, Network coordinator. The coordinator is shown only if the data has one (`coordinatorsOf`).
    - Human, then the lead rule.
    - `data-legend` human/ai/automation/lead are kept for smoke-people.
  - `encounters.ts`: not touched.

## G4.1 record

- **Location:** scene markers layer.
  - New: `src/scene/softPool*`, `src/scene/progressBar/**`.
  - Edited: FollowMarker, Workstation, WorkerAvatar, PodMarkers, WorkstationScreens, avatarGeometry, anchors, `automation/station*`, `automation/kindPalette.test` (comment), Office3D (mount only), `engine/display.ts` (comment), `ui/shell/PodStrip*`, `e2e/scene.spec.ts`.
  - Deleted: KindBadges.tsx, `automation/ProgressRings.tsx`, `automation/progressRing.ts`, `emblem.ts`, `emblem.test.ts`.
- **Templates:**
  - the per-floor instanced marker of KindBadges/ProgressRings (`userData.floor`, `userData.ids`);
  - the pure rule + component split (life/screenLevel ↔ WorkstationScreens);
  - calmLight easing.
- **Canonical paths reused:** `liveAnchor` / `floorHidden` / `markerExempt` / `personFloor`, `markerRules.markerFeet`, `MARKER_MAX_OFFSET_M`, `sightline.headHidden`, `station.stepSpans` / `runProgress`, `LED_STATE_HEX`, `figureShaderLed.ledRadiance` / `cameraPixel`, `nameplateLayout.overlaps` / `Rect`, `Nameplate.cards`, `figureLook.dressOf`, `figureProfileRole.coordinatorsOf`, `life/calmLight.easeLight`.
- **Contracts:**
  - `runProgress(spans, id, tMs): number | null`: the 4th argument is gone; null outside the worker's own step.
  - `screenTint(state)`: the person argument is gone.
  - `AvatarGeometry` without `glow` / `visor`.
  - Scene names:
    - `soft-pools`, `soft-pool-floor-N` (`userData.ids`), and `follow-pool` (not drawn; replaces `follow-marker`);
    - `progress-bars`, with `userData.onScreen` (DEV readout);
    - `progress-bars-floor-N` (`userData.floor`, `ids`) > `progress-bar`.
  - `avatar-head` names WorkerAvatar's head joint.

## Tests changed because the owner's decision changed them

| Where | Was | Now |
|---|---|---|
| scene.spec "digital workers wear a halo…" | kind-halo counts, the focused worker's halo | "nothing rings anyone on the floor; a soft pool under the person in focus only; nothing is drawn for a hidden figure": no visible ring geometry or removed marker name, no pool at rest, the focused AI's or person's pool and only theirs; the hidden-figure loop now also checks bars |
| scene.spec "one follow marker, and every floor marker within 0.6 m…" | follow-marker, pod-head-ring, kind-halo | "one follow pool, and every pool and bar on the figure it belongs to": follow-pool once and ≤ 0.6 m from the subject; every lit pool and bar ≤ 0.6 m in plan, pools on the figure's floor, bars 1.3–2.4 m over it; check threshold > 20 (was > 100: that count came from 13 always-present head-ring anchors) and bars > 0; waits 10 frames (PersonFigure holds a pose up to 8) |
| scene.spec helper `followMarker` | reads `follow-marker` | reads `follow-pool` |
| scene.spec led-figures "chair at every desk…" | "a progress ring per automation worker" | each automation worker in its floor's `progress-bars-floor-N` ids; no `automation-ring*` drawn |
| `automation/station.test` | runProgress cycle outside a step; progress ring geometry and material | no share outside the own step; ring tests removed with the ring |
| `emblem.test` | emblem size, halo rule | deleted with `emblem.ts` |
| `PodStrip.test` legend | kind dots `bg-ai` / `bg-automation`, exact old text | LED status key (5, no updating), role icons with svg, coordinator from data, no kind colour; English copy |

New: `progressBar.test` (20), `drawnHead.test` (3), `softPool.test` (6), and scene.spec "rings slice" (2 tests).

## Exit gate (real numbers, under load)

| Check | Result |
|---|---|
| `npx tsc --noEmit` | 1 error, in another worker's scratch `e2e/zz-look2-stats.spec.ts` (`s` unused); 0 in my files |
| `npx eslint src --max-warnings=0` | 0 |
| `npx vitest run` (whole suite) | 170 files / 2622 tests passed |
| my files | progressBar 20, drawnHead 3, softPool 6, station 3, kindPalette 8, WorkstationScreens 3, PodStrip 15: all passed |
| `e2e/scene.spec.ts` (lock) | 17/18 in 4.6 min. Red: `:714` "h_cfo is hero size" 151.16 px > 150, in 2 full runs. That is the figure height at the default camera; presets.ts, layout.ts and the roster are being changed by another slice, and none of my files moves a camera or a figure. Earlier full runs also had `:230` (preset stayed executive-overview, 5 s poll) and the pool check once read empty; both passed on rerun (twice each), while other workers' HMR errors were showing in the page |
| rings slice (scene.spec) | default: 5–6 bars lit, 6 picked, 1 draw on 1 floor, 5.0–5.8 device px · follow: 6 lit, 1 draw on 3 floors in full, 5.2–6.2 px · walk: 2 lit, 5.2–6.6 px · no bar under its own or anyone's tag, none stacked, none over a non-DW or a non-processing state; fill 0.30 → (paused, 1 s) same → 0.75 → back 0.30 |
| `e2e/flicker.spec.ts` (lock) | 10/10: 8 in the run, plus 2 smooth ones on rerun; the first try's page lost its store during another worker's HMR reload. Light, worst cell: WCAG ≤ 2/s, soft ≤ 3/s, steady ≤ 1.25/s, jump ≤ 0.91 %. Bars are in the light recordings (only `worker-*` and skinned meshes are hidden) |
| `e2e/floors.spec.ts` | 1/1, 0 violations in all 8 views |
| `e2e/budget.spec.ts` | 2/2; median calls: default 208 · xray 204–209 · two-futures 215 · day 212 · walk 163 / 206 · tower-section 413 (target 450); Smooth default 58.6–60.1 fps; `budget-exceptions.json` unchanged |
| `e2e/smoke-people.spec.ts` | passed (legend not clipped, keys visible) |
| fps-probe | not checked |
| Live Mode in a browser | not checked (unit-tested: `barFill("live", …)` is always null) |

## Visual review (three sub-agent passes, 1440×900 captures in `tmp/le-rings/`: default, follow, walk, selected-closeup, manifest.json with each bar's rect)

- **Rings:** gone in every capture; only the zone and pod outlines remain.
- **default.png / follow.png:** "not worse than the bar", and cleaner than 01 and 04 (their foot rings are gone).
  - Bars are small and calm. Far ones (≥ 15 m) are faint against the window band.
- **Pools:**
  - follow.png: soft and visible, with no edge or banding.
  - selected-closeup.png: faint, because the desk hides most of the floor under a seated person.
- **walk.png:** "marginal".
  - The bar is now centred over the head (about 10 px off) and 10 px over the hair, at 60 × 6.5 px.
  - Seen from right behind a seated person, it still lies visually on the desk behind them and can read like a desk light.
  - Earlier iterations (162 × 14 px, 70 px off-centre) were fixed by the screen-size clamp and drawnHead.
- Not mine, flagged by the reviewer: a bright cyan halo on the followed worker's monitor (HoloStatus / screens) is the loudest element in follow.png.

## What is left

- Close-up walk reading of the bar (above). Options for the owner: hide bars within about 2 m in walk, or keep them.
- Bars under DOM panels (the AI coordinator card) still take one of the 6 places: 5 of the 14 bars in the final captures sat under it (request 8).
- In the captured moments every drawn bar was a sweep (no mission step owner was near the camera). The fill path is proven by the scrub test, not by a capture.

## Requests to orchestrator

1. `src/scene/avatarRig.ts`: `RigRefs.pulse`, `RigState.pulseAge` and the COMPLETED pulse block are dead (WorkerAvatar passes `pulse: null`). Remove them, and `pulse: null` in `avatarRig.test` NO_REFS. `badge` is already always null.
2. `src/scene/markerRules.ts` `inFocus` has no production caller now (kind halo and lead ring gone); `markerRules.test` "who carries a floor ring" tests it. Also drop `MOVES_WITH_FIGURE` (WorkerAvatar's pulse is gone). `occupantAway`, `deskMarkerShown` and `markerFeet` are still used.
3. `src/scene/people.ts` `teamOf` and `src/scene/sceneMaterials.ts` `geo.ring` have no caller left (only people.test uses teamOf).
4. `src/scene/parallel/ExtraTeam.tsx` still draws a teal floor ring under every forecast desk (`parallel-rings`, What-If split). Replace it with the soft pool or drop it (forecast owner).
5. Kind is still a colour in 3D: `packets/PacketLayer.tsx` (packet tint by kind) and `HoloStatus.tsx` (AI panel in `KIND_HEX.ai`). kindPalette.test's comment now names them.
6. `styles.css`: add `--color-led-{online,processing,approval,error,resting}` equal to `LED_HEX`, with a parity test. The PodStrip legend dots then use them instead of the nearest status tokens (`bg-status-ok/info/warn/err`, `bg-ink/60`).
7. Stale comments (not my files):
   - `liveAnchor.ts` lines 3, 21, 29 and 50 (emblem, halo, ring);
   - `sightline.ts:3`, `pods.ts:22`, the `figureProfile.ts` header (emblems, stems);
   - `markerRules.ts:36` (kind halo, lead's ring);
   - `avatarSkin.ts:42` (visor and chest core no longer exist);
   - `followFocus.ts:3` ("ground marker" is now the follow pool);
   - `encounters.ts:139-141, 185` (stations; office-life).
8. `src/scene/signGuard.ts`: export the floating-UI rects that `setUiPanels` stores, so the bars skip candidates under a panel, as signs do. Reading the DOM a second time from the bar layer would open a second path.
9. `liveAnchor`: the seated head is 5–15 cm off the drawn head in plan (hero mission, 34 DWs measured). `drawnHead.ts` refines the bar only. Making liveAnchor follow the drawn head would serve tags and bubbles too and remove drawnHead.ts.
10. Persistent red outside my files: scene.spec `:714` h_cfo 151 px > 150 at the default camera (two runs); and the scratch files `e2e/zz-look2-stats.spec.ts`, `src/scene/zz_look2_pose.scratch.test.ts` (tsc errors seen mid-run).
11. Owner question: should a bar show for people within arm's length in walk mode, where the visitor already has the prompt card?
