# living-enterprise — Stage 5 comms (FAST MODE) — done

Work packets replace the light-beam streams. Spec: `/tmp/le-stage5-comms.md`; owner decision in `docs/_handoff/living-enterprise.md` §"Owner decision (2026-11-07): a bigger workforce, and smarter communication than light beams". Nothing committed, nothing staged.

## Files (all under `apps/living-enterprise/`)

| File | LOC | Change |
|---|---|---|
| `src/scene/packets/timeline.ts` | 178 | new. Pure timing: which links become packets (`packetsFrom`, `packetsOf`, `missionPacketsOf`, `missionHandoffsOf`), fan-out stagger, `packetPhase`, `landingPulse`, `travellingPacket`. Memoised per `snapshot.links` array, so all consumers in one frame share one answer |
| `src/scene/packets/route.ts` | 91 | new. Aisle route sender monitor → receiver monitor through the walkers' planner (`floorplan.bestRoute` + `EXIT_SPOTS`/`VISIT_SPOTS`), cached per obstacle array and pair; `planAt` and `packetPoint` write into an output object, no allocation |
| `src/scene/packets/title.ts` | 66 | new. `packetTitle(label, locale)`, 4 acknowledgements (vi + en), `ackOf` picks one by FNV hash of the link |
| `src/scene/packets/speech.ts` | 29 | new. `handoffSpeech(s, id)`: the sender's label at departure, the receiver's acknowledgement on docking. Mission only; ignores the toggle |
| `src/scene/packets/packetSlots.ts` | 231 | new. Pooled three objects per slot: billboard card (canvas title + folder in the sender's kind colour), glow, receiver monitor glow, "+1" badge, floor-trace ribbon (shader, 64 samples, buffers allocated once) |
| `src/scene/packets/PacketLayer.tsx` | 147 | new. R3F layer: keeps each packet in its slot, drives the slots per frame, writes `sceneDebug.streams/activeLinks/streamHead` and the packet debug |
| `src/scene/packets/where.ts` | 27 | new. `routeOf` / `packetWorld`: one answer for the layer and the camera |
| `src/scene/packets/debug.ts` | 35 | new. `window.__le_scene.packets` (DEV only): `count, mission, ambient, positions, keys, route, routeKey, head`; `clearPacketDebug` |
| `src/scene/packets/{timeline,route,title}.test.ts` | 130 / 78 / 56 | new unit tests (25) |
| `src/scene/CollaborationLinks.tsx` | 88 → 19 | now only mounts `PacketLayer` when `showLinks` is on. Kept the name because `Office3D.tsx` (not mine) imports it |
| `src/scene/streams.ts` | 35 → 33 | same exports (`streamsOf`, `inStream`, `landingAt`, `travellingStream`) now backed by mission packets; ambient traffic never counts |
| `src/scene/linkSlots.ts` | 263 → 28 | beam code deleted (tube/halo shaders, comet, chevrons, landing ring). What is left: `streamCurve` (still called by `NameplateProjector.tsx`, now a flat segment at travelling height) and `CORE_R = CARD_H / 2` (read by `humanDigital.test.ts`) |
| `src/scene/followCamera.ts` | 193 → 197 | key logic reads packets: `handoff|from|to` while the mission packet travels, then `worker|to` until local progress 0.8 (the packet that left first wins). Beam comments removed |
| `src/scene/CameraRig.tsx` | 222 → 280 | `trackPacket`: during `handoff|…` the two-shot position is held and the aim leans towards the packet plus a velocity lead (0.45 s, max 1.6 m), at the largest pull in [0.45, 0.3, 0.15] that keeps both ends within ±30° of the aim. Otherwise no lean |
| `src/ui/SettingsPanel.tsx` | 157 | toggle label "Đường phối hợp / Collaboration links" changed to "Hiện luồng công việc / Show work flow" |
| `e2e/scene.spec.ts` | 664 → 641 | stream pixel-profile assertions replaced with packet assertions (see e2e below) |

Not changed: `followFocus.ts`, `FollowMarker.tsx`, `cameraShots.ts`. They had nothing beam-specific.

## Design as built

- **Timeline** (local progress of a link, which lasts 20 s mission time, about 5 s real at 4×): rise out of the sender's monitor 0–0.05, aisle travel 0.05–0.40 (ease in-out), sink into the receiver's monitor 0.40–0.46. The monitor glow runs 0.40–0.54. The "+1" badge shows 0.40–0.90. The name-tag landing pulse runs 0.40–0.56.
- **Height:** packets travel at `PACKET_Y = 1.5` m, just above seated heads and monitors. When no aisle route exists, the route is marked `direct` and the packet flies straight at `DIRECT_Y = 2.3` m, above the partitions. It never passes through the desks.
- **Mission vs ambient:**
  - Mission packets get the full treatment: titled card, glow, floor trace, monitor glow, "+1", bubbles, and the camera follows them.
  - Ambient packets are an untitled folder card at 0.55 scale and 0.55 opacity. They get no glow, trace, badge or bubbles, never move the camera, and never keep a name tag up.
- **Cap:** at most 12 packets at once, mission first. Ambient packets are capped at 8, or 4 on the lite tier (quality low or degraded). The lite tier also drops the glow and the trace.
- **Fan-out:** links from one sender with the same progress (±1 ms of mission time) leave in the script's order, 150 ms of real time apart (`STAGGER_STEP = 0.03`). A staggered packet is hidden until its turn.
- **Reduced motion:** the packet does not travel. It fades in at the receiver's monitor and fades out. The monitor glow is steady at 0.6, and the badge and bubbles are static.
- **Floor trace:** a 0.14 m ribbon drawn in the sender's kind colour at 0.6 opacity. It is lit up to 0.35 of the route ahead of the packet and fades over 0.14 behind it. It is drawn only along the aisle part of the route.
- **Bubbles:** these do not exist on screen yet; see Requests. `handoffSpeech` provides them through the existing bubble path (`poseNow(...).speech`), so no second bubble system was built. The existing encounters already speak the label for mission handoffs when people walk over, call or brief, so the sender's departure line is a fallback for the moments nobody is talking.

## Per item

| # | Item | Status | Evidence |
|---|---|---|---|
| 1 | Work packet: card + title, rise, aisle route, dock, monitor lights, "+1" | PASS (code + unit + e2e; not looked at) | `route.test.ts` (ends are the two monitors; waypoints and aisle part not inside any box; deterministic + cached; rise/cruise/dock heights). `timeline.test.ts` "rises, travels…, docks, then shows the inbox badge". e2e: a route of ≥3 points from the sender's seat to the receiver's, the card ≤0.3 m from its route, in frame, 4.4 m → 17.1 m along an 8-point route between +3 s and +5 s |
| 2 | Message + acknowledgement bubbles | PARTIAL | `handoffSpeech` plus tests: label at departure, acknowledgement from `ACKS` on docking, stays with the toggle off, never for ambient. **Not on screen** until the workforce agent wires it in (Requests 1) |
| 3 | Route trace | PASS (code; not looked at) | No unit test for the shader. Visibility rules are in `PacketLayer.tsx` (mission, full tier, motion on, until 0.46) |
| 4 | Ambient vs mission | PASS (unit) | `timeline.test.ts`: mission first, ambient capped, lite has fewer ambient; ambient never takes the camera; ambient never speaks. The ambient feed itself comes from the workforce agent; with no ambient links nothing changes |
| 5 | Fan-out stagger | PASS (unit) | `timeline.test.ts`: delays 0 / 0.03 / 0.06 in order, hidden before its turn, no stagger for different moments |
| 6 | Camera frames sender + receiver + packet, gentle lead, settles on receiver | PASS (e2e) | e2e test 1: shot `handoff|from|to`, both tags visible, then `worker|to` with `data-landing`, target within 4.5 m. The first run failed because a fixed 0.5 pull lost the receiver from frame; I fixed it with the "both ends within ±30°" limit, and the re-run passed |
| 7 | Settings "Hiện luồng công việc" controls packets + traces | PASS (e2e) | e2e: toggle off gives `streams` 0 and `packets.count` 0 |
| 8 | Delete beam code, pooled objects, cap, quality tiers | PASS | `linkSlots.ts` 263 → 28 LOC. Slots are created once. The frame loop allocates no new objects except DEV debug arrays, see Decisions |
| — | Reduced motion | PASS (unit) | `timeline.test.ts` "reduced motion: no travel…" |
| — | Title derivation vi + en, length cap | PASS (unit) | `title.test.ts`: "12 ticket BHXH" / "12 BHXH tickets", "48 giao dịch lỗi" / "48 failed", clause fallback, ≤22 characters with "…", fallback "Hồ sơ công việc" / "Work item" |

## Gates (from `apps/living-enterprise`)

- `npx tsc --noEmit`: clean.
- `npx eslint src --max-warnings=0`: clean.
- `npx vitest run`, last run: 1084 passed, 4 failed. All 4 failures are in the workforce agent's files, which were being edited during the run: `src/demo/missions.test.ts` (2), `src/scene/podBanner.test.ts` (1, `h_ops_director` banner 154.8 < 160 px), `src/scene/encounters.test.ts` (1). Earlier runs showed up to 84 failures in `src/demo/roster.test.ts`, `pods.test.ts`, `defaultFrame.test.ts`, `ui/shell/*`, and so on, including a parse error in `src/engine/presets.ts`. Their messages are about the roster, the pods and the floor; I did not trace their imports one by one.
- My tests: `src/scene/packets/*` + `humanDigital.test.ts`: 29 passed.

## e2e: `npx playwright test e2e/scene.spec.ts --workers=1` (reused the dev server on 127.0.0.1:5290, which I did not start)

Full run (`/tmp/le-comms-e2e.log`): 6 passed, 5 failed. Then targeted re-runs:

- **Fixed (my regression):** "work packets show who hands work to whom…" failed because the receiver's tag was hidden. Re-run after the pull limit: **passed** (`/tmp/le-comms-e2e1.log`).
- "rewind path" failed in the full run with the store undefined, after a page reload caused by other agents' edits. Re-run: **passed**.
- "a packet in flight…" passed in the full run. One re-run failed with "Execution context was destroyed (navigation)", which is a Vite reload. The next re-run **passed** (`/tmp/le-comms-e2e3.log`).
- "a packet is never sent by a person…": **passed**.
- **Still failing, workforce scope, assertions not changed by me:**
  - "five pods, each digital worker beside its lead": 37 workers are more than 4 m from their lead on the new floor.
  - "the attract loop … default camera still holds all five pods": the spec's copied `OVERVIEW_POSITION = [1, 11, 24]` no longer matches `presets.ts`, which the workforce agent changed to `[0, 20, 28.5]`.
  - "the default camera holds every desk … 40 px": the spec expects 19 figures; there are now 71, about 31 px tall.

Assertions I changed because the intended behaviour changed:

- The stream pixel profile (lit behind the head, dark ahead) was replaced by packet checks: on its route, in frame, moving forward along it, and the toggle zeroes `packets.count`.
- "human handoff: `activeLinks` 1" became "mission (non-ambient) links in the store = 1, `streams` 0", because ambient traffic adds links.
- Test titles and log lines were renamed from stream to packet.

## Decisions I made alone

- Reused the people's aisle planner (`floorplan.bestRoute`) instead of writing a separate Manhattan router (G4: one canonical path). If no route exists, the packet flies straight above the partitions (`direct`, 2.3 m). In `route.test.ts`, 8 of 60 sampled pairs on the new floor have no route; see Requests 3.
- `streams.ts`, `CollaborationLinks.tsx` and `linkSlots.ts` keep their names and exports so the files I do not own keep compiling. `CORE_R` now means half the card height, so the old "≥6 px at the default camera" test measures the packet card.
- Docking at 0.40 keeps the e2e moments at +3 s (travelling) and +9 s (docked).
- The camera follows the mission packet that left first, not the newest one, so a new dispatch does not cut a flight short. Settling uses the same rule.
- Per-frame allocation is zero for slots, materials, geometry, route sampling and camera aim. The remaining allocations:
  - `packetsFrom` runs once per new `snapshot.links` array.
  - `streamsOf` maps an array for its callers.
  - DEV-only debug arrays.
  - Route A* runs once per new pair, then is cached. A first-time pair may cause a short stall while ambient traffic is busy.
- A card's title is redrawn when the locale changes.

## Requests to other agents (workforce owns these files)

1. **Bubbles:** in `Nameplate.tsx` (line ~65) and `NameplateProjector.tsx` (wherever `pose?.speech` is read: lift, `engaged`, `first`, `speech`), use `poseNow(s, id)?.speech ?? handoffSpeech(s, id)` with `import { handoffSpeech } from "./packets/speech"`. This makes the sender's departure line and the receiver's acknowledgement appear through the existing bubble path. The encounter's own speech keeps priority.
2. `NameplateProjector.tsx` `streamRects` still calls `streamCurve` from `linkSlots.ts`, which now returns a flat segment between the monitors. Either drop `streamRects`, or sample `packets/where.ts::routeOf(s, p)` for `missionPacketsOf(s)`. After that, `streamCurve` can be deleted. `humanDigital.test.ts` could import `CARD_H` from `packets/packetSlots` and rename its describe to "packet card at the default camera".
3. **Floor plan:** several desks have no aisle route to other desks. Examples: `w_coordinator__3` at (−15.35, −9.4) → `w_incident__2`, `w_integrator__4`, `r_fs_stock`, `h_ams_orders`; `w_coordinator__2` → `w_hrbp`; `w_incident__2` → `w_marketing`. Their exit/visit spots exist but `findRoute` finds no path. Walkers are affected too; encounters fall back to calls.
4. `e2e/scene.spec.ts` is mine, but its three failing assertions (`OVERVIEW_POSITION`, 19 figures, pods within 4 m of the lead) depend on the workforce floor and roster. Tell the orchestrator the final values and they can be updated.

## Chưa kiểm (not checked)

- Nothing was checked visually: no screenshot was taken or viewed. Card readability, colours, glow, trace look, badge legibility, the card's size against 71 figures, and whether the trace shows through desks are all unseen.
- The bubbles from `handoffSpeech` are not on screen until Request 1 is done.
- Ambient packets are tested only with synthetic links. I did not check whether the workforce agent's ambient feed was live during my e2e runs.
- The real-time frame cost on a GPU, and the A* stall for first-time pairs, were not measured.
- Reduced motion and the lite tier were checked only in unit tests, not in the browser. The rewind lane ran the degraded tier and reduced motion for brightness only.
- The three remaining e2e failures (workforce scope) were not investigated further.
