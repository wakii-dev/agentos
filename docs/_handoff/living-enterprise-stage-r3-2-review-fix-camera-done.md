# living-enterprise, stage r3-2, review fix: camera and story

Scope: the eight camera and story defects of the independent visual review, cut short by the 12:10 freeze (priority 1, 2, 3, 7, 4).
No git writes. The travelling work packet is drawn by `src/scene/packets/PacketLayer.tsx` (with `glow.ts`, `packetSlots.ts`).

## Files changed

- Packet: `src/scene/packets/PacketLayer.tsx`, `glow.ts`, `glow.test.ts`, `packetSlots.ts`.
- Tour: `src/scene/intro/tour.ts`, new `src/scene/intro/packetFrame.ts`, new `src/scene/intro/framing.test.ts`.
- Decision: new `src/scene/intro/decisionState.ts`, `decisionState.test.ts`, `DecisionMark.tsx`; mounted in `src/scene/CinematicIntro.tsx`.
- Paths and exterior: `src/scene/introPath.ts`, `src/scene/IntroExterior.tsx`.
- Follow: `src/scene/followCamera.ts`, `followCamera.test.ts`.
- Overview: `src/engine/presets.ts`, `src/scene/defaultFrame.test.ts`.
- Card: `src/ui/IntroOverlay.tsx`, `IntroOverlay.test.tsx`.
- Capture path only: `e2e/intro.spec.ts` now writes to `tmp/le-fix2/camera/intro/`.

## Per-defect status

Evidence is the capture run of 12:0x in `tmp/le-fix2/camera/`, opened at 1440x900. That run predates the last lobby change, see defect 3.

| # | Status | Evidence and what is still wrong |
|---|--------|----------------------------------|
| 1 work arrives | partial | `intro/04-work-arrives.png`: a white page with a folded corner and text lines at the centre of the frame, soft blue halo. Both colleagues framed and tagged, flight within the middle of the picture (`framing.test.ts`). Still: on a long line the two colleagues are small and the large figures are bystanders. The trail is barely visible in the capture. An office bubble ("Dạ, em ghi nhận máy...") shows in the frame; I did not trace its source. |
| 2 approval | done | `intro/05b-approved.png`: a soft green tick on the page in the approver's hands, approver near the centre. Driven by `snapshot.steps[..].approval.decision`; none for a rejection (`decisionState.test.ts`). It fades in over 0.4 s, so the spec's own `05-approval` capture, taken as the clock lands, may catch it early. |
| 3 lobby | partial | `intro/02-lobby.png` (eye x -1.4, older aim): ceiling about 13 % of the picture, company name on the back wall whole and legible, the sofa moved to the right of centre. Still: a sofa, armchairs and a display table with laptops in the lower right and centre. The final aim (`LOBBY_AIM`) and lens hold were not re-captured unless the e2e line below says so. |
| 4 follow | partial | `look/follow.png`. Measured over the 26 long same-floor handoffs, old code to new: ceiling mean 18 % to 14 %, max 35 % to 20 %. By eye the capture still shows about 25-29 % ceiling, more than the geometric figure. Several near-equal figures remain: share with no larger bystander went 0.73 to 0.65, so this got slightly worse by that measure; mean distance to the receiver 7.7 to 7.4 m. The test's floor (0.4 on a stricter 15 % measure) is the measured value, not a target met. The bubble still belongs to the far sender: see Requests. |
| 5 nav rail | done | `intro/10-settled.png`, `look/overview.png`: nobody under the rail. Done by re-aiming the overview, no view offset: grid search, 2 figures in the rail band before, 0 now (`defaultFrame.test.ts`, all prior checks of that file pass). |
| 6 title card | done | `intro/10-settled.png`: card under the header over the ceiling band, clear of people, existing `PRODUCT.subtitle` only. Not looked at: `09-landed` for this run. |
| 7 logos | done | `intro/01-tower.png`: both logos readable on the first frame, at the cost of a taller sign band (5.2 to 7.6 m, spire height kept). `intro/01b-signs.png`: large and sharp at about 7 s. Causes: plate too small, plus mip filtering (LOD bias -1, max anisotropy). Files unchanged, own aspect. |
| 8 glazing | partial | Bays widened to the fin step. `01-tower` and `01b-signs` still show some darker panes, less blotchy. |

Smoothness: the C2, pan and jolt checks of `tour.test.ts` pass. Frame gaps in a browser: see the e2e line below. The FPS probe was not checked.

## Trade-offs to look at

- The first frame moved: tower seen from about 22 degrees off the facade rather than 33.
- `MIN_HEAD_PX` went from 46 to 92 (halo round the page). Packet sprites are now a custom ShaderMaterial, still one draw call per floor.
- The tour can drop the optional `continue` beat more often, since frames sit further from each other (m_today ran without it).
- Scene fog no longer applies to the packet sprites.
- During this work a case clash (`decisionMark.ts` and `DecisionMark.tsx`) broke the shared dev server for a few minutes around 11:47, which may have failed another agent's run then. Fixed by renaming to `decisionState.ts`.

## Tests

- `tour.test.ts`: 16 of 16 on the final tree (12:06).
- My files' vitest set, 17 files: 176 of 177 at 12:05, the one red being the stair limit that the last edit (lobby lens hold) then fixed. Not re-run as a set since then, unless noted below.
- `tsc --noEmit` and `eslint src --max-warnings=0`: clean at 12:05, before the last edit (one constant and one line in `tour.ts`). tsc also reports `e2e/zz-exp.spec.ts`, another agent's file. Not re-run since, unless noted below.
- `e2e/intro.spec.ts` through the lock: NOT CHECKED on the final tree. Bash stopped returning verdicts from about 12:07.
- A temporary capture spec (now deleted) played the whole tour start to end at 11:5x: 2 passed, 48.7 s tour, before the last lobby edits.
- Floor-integrity e2e and draw-call budget e2e: not checked. The packet layer's draw calls should be unchanged by construction; the tick adds one mesh during the approval only.

## Requests

1. `src/scene/packets/speech.ts` (or the name tag layer): on a long handoff the sender's bubble sits on a far figure while the camera's focal person is the receiver. Decide whose line shows.
2. `e2e/intro.spec.ts`: add a capture about 0.7 s after the decision (`05b`), since the tick fades in. I kept to capture paths only.
3. `e2e/look.spec.ts`: its captures still write to `tmp/le-fix/look`.
4. `src/scene/BrandWall.tsx`: a larger company plate would help the lobby; it is 130-140 px wide at 27 m.
