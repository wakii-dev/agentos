# living-enterprise, stage r3-2, review fix: camera and story, round 2

Stopped early by owner decision; what is left is deferred. No git writes. Captures: `tmp/le-fix3/camera/` (`intro/` from the final run, `look/` from the last follow run, `intro-baseline/` before this slice). Probe specs and tests deleted.

## Items

| Item | Status | One line |
|---|---|---|
| 1 Follow: focal person | done, one weak frame | New `followLong.ts`: spots ring the receiver, not the middle of the line. Over the 22 long flights a digital worker sends: nobody on screen nearer than the receiver 10 to 21 of 22 at the last full measure (not re-read after the final tuning; the test holds 0.9 at the stricter 15 % margin), mean distance 8.1 to under 5.5 m, both heads and the packet stay in frame. Weak: in the hero handoff the receiver sits at the lower right behind their monitor, centre of the frame empty, because the far end must stay in frame (`follow-0.png`); `follow-1.png` reads well. |
| 1 Follow: ceiling measure | done | Cause: the old measure stopped 25 m on and used the planned aim, while the rig's lean lifted the view up to 6°. New measure over the drawn frame reads 32 % for the hero, as the eye read. Mean 28.8 to about 10 %, max 38 to 14-15 %, test limit 15 %. |
| 1 Follow: motion | done | Peak 26.4 to at most 21 m/s and 358 to at most 240 °/s, in a simulation of the rig's spring (test), not measured in a browser. The longest moves slow down (`followSmoothTime`). |
| 2 Glow column | done | Isolated: old flash alone at local 0.47 shows the column (`isolate-old-flash-on.png`), packet layer off removes it. Cause: depth-tested sprite cut by the monitor's edge, gain 2.4 blooming. Now drawn uncut, gain 1, dimmed from behind the monitor; `dock-8100.png` shows no hard edge. |
| 3 Intro 04 | partial | Receiver now within 7 m, flight centred, trail visible in some frames. Still wrong in the hero: the receiver is seen from behind and a bystander facing the lens beside them looks as large (`intro/04-work-arrives.png`); trail barely visible in the final capture (the page flies towards the lens). A head is cut at the bottom edge at x 1340. |
| 4 Intro 02 lobby | done | New key and look-back from a search on the planned track. `intro/02-lobby.png`: showroom and company name whole, open floor in the lower picture, only a sofa corner and plant at the lower right. |
| 5 Speech on long handoffs | done | Follow camera on a long or cross-floor handoff: far sender silent, receiver says "Em nhận: <title>" (new copy, vi and en), then the ack. Read from the store, so paused frames agree (`follow-0.png`). |
| 6 `05b` capture | done | `intro/05b-approved.png`: green tick whole, on the page in the approver's hands. |
| 7 Run intro.spec | done | Final tree: 5 passed. |
| A1 Near-plane heads | partial | Way bends round people (`ways.dodged`, `glideCorners`). Nearest head in frame: hero 2.46 m at the last measure, test holds 2.3; worst mission m_hr 1.3 to 1.47 m, test holds 1.4, so not fully gone there. Not re-checked by eye at 16 s of the film. |
| A2 Eye-level preset | done | `eye-level.png`: aisle among FPT Shop's teams, no totem. Ceiling is large, about 25 % or more, and most people are seen from behind. `e2e/smoke.spec.ts` for this preset not run. |
| A3 Day replay camera | partial | Label now "Theo một nhân viên" / "Follow one worker" (came from `presets.ts`). `onePersonShot` used for the rig's close-ups; test: no head cut at the bottom for any digital worker. Day replay itself NOT captured: my scratch used a wrong test id and the slice stopped. In `one-w_integrator.png` a neighbour still looks larger than the subject. |
| A4 Intro 07 section | partial | Bands: the top and bottom bars are the intended 10 % letterbox (`IntroOverlay`, `LETTERBOX`). The extra dark strip under the top bar was empty space over the roof edge, now gone. Slab now whole, not cropped (`intro/07-section.png`), but it is blank blue: see Requests. |

## Deferred (for debt issues)

1. Hero follow handoff: receiver off-centre and partly behind their monitor; centring needs dropping the far end from frame, which `followCamera.test` and `scene.spec` require.
2. Intro 04, hero: receiver from behind, a bystander as large, a head cut at the bottom edge, trail weak when the page flies towards the lens.
3. Near-plane: m_hr glide still passes a head at 1.47 m.
4. Day replay framing not verified in a browser; subject not always the largest in `onePersonShot`.
5. Warm-up and frame gaps: final run warm-up 4597 ms (2176 before this slice), 2 gaps over 50 ms, longest 66.9 ms at the seek at 26.2 s (0 gaps, 40.9 ms before). Likely the heavier planning (`clearDuring`, more frame spots), not profiled; another agent shared the machine. FPS probe not checked.
6. Tour got shorter: 48.7 to 42.9 s (cause not traced; 40-50 s still holds, and the tests pass).
7. `followCamera.ts` header comment still says a handoff pulls back to hold both ends.

## Tests

- `tsc --noEmit`: clean. `eslint src --max-warnings=0`: clean (before two comment-only test edits).
- vitest on my files: 178 of 178, 17 files. After that, comment-only edits and a re-run of `followCamera.test.ts` and `framing.test.ts`: see the final message.
- `e2e/intro.spec.ts` on the final tree: 5 passed (2.6 m), no reload.
- `e2e/scene.spec.ts`, `e2e/floors.spec.ts`: passed in the 13:4x run, on the same source. That run: 15 passed, 2 failed: my scratch spec (wrong test id) and intro "plays on load" (the page reloaded mid-test from a dev server update; passed on rerun).
- Not checked: `e2e/smoke.spec.ts`, `e2e/look.spec.ts`, `e2e/day.spec.ts`, the FPS probe, the draw-call budget e2e. The packet layer stays one draw call per floor by construction.

## Changes to tests and constants to look at

- `MIN_HEAD_PX` 92 (earlier slice, was 46): kept. A 46 px halo would sit wholly behind the 50 px page.
- `followCamera.test`: lean checks now call `travellingAim`, the path the rig really takes; assertions unchanged. `FOCAL_SHARE_MIN` 0.4 to 0.85 and `FOCUS_TEST_MAX` 50 to 2: raised, none lowered.
- `framing.test` and `tour.test`: only additions. `LOBBY_LIFT_M` changed with the higher lobby eye, so the view is still level at the slab line.
- `FROM_SHAFT_M` 9 to 7 in `packetFrame.ts`: a relaxed planning constant, not a test; it let the hero's frame reach the receiver. The glide and pan tests still pass.
- `FLASH_GAIN` 2.4 to 1.

## Lobby: attempts (G4.3)

Eye at z 19 (front wall, jolt, stair); same with a waypoint (jolt, stair); z 12 with the old look-back (tests green, but the capture 0.4 s on turned onto the island); z 11 with a left look (stair, slab line); a blended look (pitch lag at the slab). Changed approach: a grid search on the planned track itself, which gave the final key.

## Files changed

`src/scene/followLong.ts` (new, outside the list, for the size budget), `followCamera.ts`, `CameraRig.tsx`, `intro/tour.ts`, `intro/packetFrame.ts`, `intro/ways.ts`, `intro/glide.ts`, `introPath.ts`, `packets/PacketLayer.tsx`, `packetSlots.ts`, `glow.ts`, `speech.ts`, `timeline.ts`, `src/engine/presets.ts`, their tests, `e2e/intro.spec.ts`.

## Requests

1. `src/scene/building/pieces/rooms.ts`, reception totem: a blank blue panel; give it the logo. It shows in intro 07.
2. `src/demo/lobby.ts` or the bubble layer: lobby visitors' bubbles appear during the tour (seen at 20-22 s in the baseline run); earlier capture of 04 had one over the frame.
3. `src/scene/building/plan.ts`: the lounge island sits under the rise column, so any rising shot passes it; moving it would free the lobby.
4. `src/scene/CameraRigPacket.ts`: fold the level lean of `followLong.travellingAim` into `packetAim`.
5. `e2e/look.spec.ts`: captures still write to `tmp/le-fix/look`.
