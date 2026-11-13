# living-enterprise — Stage 5 integration (done)

Scope: the five integration items from the orchestrator, after the comms and workforce slices. Nothing committed (branch `feat/living-enterprise`, all untracked).

## Files changed

| File | Change | LOC now |
|---|---|---|
| `src/scene/packets/speech.ts` | new `speechOf(s, id, pose?)`: encounter speech first, else `handoffSpeech` | 39 |
| `src/scene/Nameplate.tsx` | bubble text from `speechOf` | 136 |
| `src/scene/NameplateProjector.tsx` | one `speech = speechOf(s, w.id, pose)` per plate, used for lift, `engaged`, `first` (claims screen first) and the tail; `streamRects`/`streamCurve` replaced by `packetRects` (a 56×56 px box at each mission packet's current position, `packets/where.ts::packetWorld`); unused imports removed | 206 |
| `src/scene/linkSlots.ts` | **deleted** (only `streamCurve` + `CORE_R` were left; nothing else imported them) | — |
| `src/scene/humanDigital.test.ts` | `CORE_R * 2` → `CARD_H` from `packets/packetSlots`; describe renamed "packet card at the default camera" | — |
| `src/scene/anchors.ts` | comment no longer cites `linkSlots` | — |
| `src/ui/profile/glance.ts`, `src/ui/profile/ActivityTab.tsx` | ambient links no longer counted as mission partners | — |
| `src/scene/ambientCamera.test.ts` | new, 3 tests (below) | 49 |
| `src/demo/pods.ts` + `pods.test.ts` | `POD_REACH_M = 6` exported, the unit test uses it | — |
| `src/engine/presets.ts` + `src/scene/defaultFrame.test.ts` | `DEFAULT_FRAME_MIN_FIGURE_PX = 30` exported (owner floor), the unit test uses it | — |
| `e2e/scene.spec.ts` | stale values replaced by runtime reads (below) | 669 |

Kept: `src/scene/streams.ts` (live helpers `inStream`/`landingAt`/`streamsOf`/`travellingStream`, used by Nameplate, KindBadges, projector) and `src/scene/CollaborationLinks.tsx` (the Settings toggle wrapper around `PacketLayer`, mounted by `Office3D.tsx`). Neither is a dead shim.

## Per item

1. **Handoff bubbles — PASS (unit + e2e suite green; not looked at).** Both files call the one `speechOf`. Test: `speechOf` returns the mission label, equals `handoffSpeech`, returns the encounter line when a pose has speech, and null for ambient.
2. **Beam path rule — PASS.** Replaced by the packet's current position (cheap: `packetWorld` reuses the cached route). `streamCurve` and `linkSlots.ts` deleted; `grep -rn "linkSlots\|streamCurve\|CORE_R" src e2e` → no hits.
3. **Ambient never takes the camera / mission caption — PASS (unit).** Camera paths (`followKey`, `CameraRig.trackPacket`, settle) already go through `missionPacketsOf`/`travellingPacket`, which drop ambient. HUD caption, activity ticker, `describeEvent`, KPIs read events (`snapshot.passed`), not links; ambient adds no events (`engine/ambient.ts`). `WorkflowDag` matches links by step edge; `ambient:<k>` matches none. Two leaks fixed: profile glance (`workNowOf`, `humanPartnersOf`) and `ActivityTab` partners listed ambient partners as mission partners. `usePartnerOf` (head turn toward partner) still includes ambient on purpose: it is a pose, not a caption. New `ambientCamera.test.ts`: `followKey` with an ambient link in flight or docked equals `followKey` with no links; a mission link gives `handoff|a|b`; ambient never speaks; ambient never names a profile partner.
4. **`e2e/scene.spec.ts` — PASS.** What changed:
   - `OVERVIEW_POSITION` no longer copied: read at runtime in the page via `import("/src/engine/presets.ts")` → `PRESET_POSE["executive-overview"].position` (now `[0, 19, 30.5]`). Tolerance 0.8 m unchanged.
   - Pod / rug / banner counts = `store.humans.length` (one pod per person, as `defaultFrame.test.ts`); figure count = `workers.length + humans.length`.
   - Worker-to-lead bound 3.5 m → `POD_REACH_M` (6 m), read at runtime from `/src/demo/pods.ts`, the same constant `pods.test.ts` now asserts.
   - Figure height floor 40 px (36 below 1440 wide) → `DEFAULT_FRAME_MIN_FIGURE_PX * vp.height/900` (30 px at 1440×900), the owner's Stage 5 floor already used by `defaultFrame.test.ts`. Measured smallest: 31 px.
   - Chrome bounds were hard-coded (x > 70, y > 195, bottom < vp.height − 110 = 790). They are now measured from the DOM: rail right edge 62 px, header + KPI bottom 112 px, timeline top 792 px. Effect: left bound 8 px looser, bottom 2 px looser, top 83 px looser. The top value was stale: with the default pose `w_coordinator`'s head is at y = 177, under the real 112 px band, and the unit test's own safe area is t = 120.
   - Titles: "five pods" → "one pod per person" / "every pod"; "40 px" → "the owner floor".

## Gates (from `apps/living-enterprise`)

- `npx tsc --noEmit` (includes `e2e/`): clean.
- `npx eslint src --max-warnings=0`: clean.
- `npx vitest run`: **1093 passed / 1093**.
- `npm run build`: built in 439 ms (chunk-size warnings only: three 1,357 kB, index 758 kB).
- `npx playwright test --workers=1` (reused the dev server on 127.0.0.1:5290, which I did not start): **38 passed, 1 failed** in 22.2 min (`/tmp/le-integration-e2e.log`). The failure was the round-3 default-camera test, "w_coordinator is below the header band: 177 > 195" (stale bound, item 4). After the fix, a rerun of that test alone **passed** (21.1 s). No HMR reloads were seen in this run.

## Decisions I made alone

- Packet keep-off box is 28 px half-size around the card's current screen position (old beam samples were 22 px each along the arc).
- `POD_REACH_M` lives in `src/demo/pods.ts` and `DEFAULT_FRAME_MIN_FIGURE_PX` in `src/engine/presets.ts`, so the unit tests and the e2e share one value.
- The e2e reads app constants via a Vite dynamic import inside the page, not through a Node import (the previous comment said the spec cannot import app modules, because of the `@/` aliases).

## Requests

- Workforce / scene: in the round-3 run, one pod banner sat at y = 60 px (`924,60 335×46`), above the 112 px header band bottom. The banner test passes, so a banner may overlap the header/KPI strip. I have not looked at it.

## Chưa kiểm (not checked)

- Nothing was checked visually: no screenshot taken or viewed. Not seen: handoff bubbles on screen, the packet keep-off box, banner placement.
- Only the one failed e2e test was rerun after the fix. The other 38 passed on the code before the chrome-bound edit; that edit only touches the failed test.
- The e2e does not assert that a handoff bubble (sender label / receiver acknowledgement) actually renders. Only the unit tests cover `speechOf`.
- Live Mode was not exercised.
