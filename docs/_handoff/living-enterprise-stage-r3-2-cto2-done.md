# living-enterprise — R3-2 CTO, seated version done

> Owner rejected the standing figure in the aisle: "không đứng ở giữa, không thể hiện được sự cao quý và lãnh đạo". He now sits at a large desk at the head of the department.
> Mac, Apple M2, GPU lane, Chromium 156. No git writes. Replaces the position and pose in `living-enterprise-stage-r3-2-cto-done.md`; what that file says about his being on no roster still holds.

## Position

Floor 2, seat at **(x 0, z −7)**, facing the room (+z). That is the building's axis, on one line with the two central team leads (x ±5, z −7), with the FPT Retail board and the sunset straight behind him.

**One departure from the brief:** his digital workers are beside and behind him, not in front. Behind the department's rows, where they would be in front of him, there is no room:

- At z −11.5 the innermost desk leaves 1.6 m on the axis (x −0.8 to 0.8).
- The wall of the meeting room is at z −13.4, and its door is on the axis.

No pod or seat moved. Every desk faces +z, so from the front he reads as heading them, with the two leads at his sides and the rows fanning out behind.

The platform is the obstacle: x ±1.22, z −7.5 to −5.58, 16 cm high. It is no wider because at x ±1.26 a handoff's packet route swung out round a whole pod and left the follow shot's frame (`followCamera.test.ts` caught it). The passages either side are about 3 m wide.

## Pose: folded hands on the desk, not crossed arms

I did not try true crossed arms. Folded hands read well, and they avoid forearms going through the chest.

- **Arms:** elbows by the ribs. They are at most 4 cm wider than the shoulders (test limit; measured 3.5 cm), and the forearms rest on the desk top. On the real rig, nothing of the forearms or hands goes below the desk top. Across the front of the body they stay clear of the torso.
- **Elbow contact:** at the side, the inner elbow may touch the ribs. The test does not check that, and the arm covers it from the front.
- **Shoulders:** square to the room. The collarbones are lifted 0.08 rad, because with the arms down the neck read long. At 0.14 the shoulders looked padded.
- **Hands:** right over left, palm down. The name plate stands just in front of them, so from the room only a little of the fingers shows.
- **Face:** level, aimed at a point in the room, with a very slow drift. Reduced motion stops the drift.

## The place

Dark walnut desk, 2.2 × 0.88 m, with a closed fluted front and two pedestals. Also: a leather writing surface, a high-backed leather chair, a small brass lamp, a closed folio, two low plants, the platform with a rug and a thin warm line at its foot, and the existing light pool.

**Name plate:** "Phạm Đăng Khôi" over "Giám đốc Công nghệ" on two lines, brass on black. It reads sharp at the walker's stop, so I kept it. On one line it would be too small to read. It is Vietnamese in both languages.

No new asset files. It draws one mesh per finish, one for the pool and one for the plate.

## The walker

`walkTo('h_cto')` stops at (0, −3.4), 3.6 m from the seat and about 2.2 m from the platform's edge, facing him (yaw π, pitch about −0.106; the run logged −0.126 at the earlier hold value of 0.07). It reported `arrivedAt` and `prompt` as `h_cto`, and E opened his card.

- **Framing:** the whole board, his head and torso, the desk top; the dock covers the desk's front.
- **The reticle ring:** it sits on his upper chest.

## Film camera poses

Hide the UI and set them the way `tmp/le-film/capture-full.cjs` does, by overriding `PRESET_POSE['floor-2']`. Both were captured at 1440×900; I did not try 1440×810.

| Shot | Position | Target |
|---|---|---|
| Wide | `[0, 12.2, 0.8]` | `[0, 10.4, -9]` |
| Medium | `[0, 10.75, -2.6]` | `[0, 10.45, -7]` |

The old film poses in `capture-full.cjs` (`__leCto`) aim at z −5.6 and now need replacing.

## Views he appears in

- **Default view:** yes, small, mid-frame behind the front pods. Desk and suit read; the face is too small to judge.
- **Floor-2 presets and walk mode on floor 2:** he is on the floor. I only looked at the captures listed below.
- **Tower section:** the budget scenario ran with him in scope, but I did not look at the picture.
- **Live Mode:** none of it. In a browser, no `named-*` or `worker-h_cto` objects exist, and no obstacle covers his place.

## How he reads

Captures in `tmp/le-fix4/cto2/`, all opened at 1440×900: `wide.png`, `medium.png`, `default.png`, `arrival.png`, `card.png`.

- **Leader of the floor:** yes in `wide` and `medium`. He has the axis, the board above him and the only desk of its kind, raised and facing the room. This is much stronger than the standing version.
- **Shoulders and arms:** no wings any more. The upper arms still have a soft bump at the shoulder, which is the rig's mesh.
- **Hands:** at normal size they read as folded hands. In a 2× crop they are a knobbly cluster, which is the rig's limit, and the plate hides most of it.
- **Face:** the same smooth, stylised mannequin. No likeness. In profile it is flat.
- **Background:** his head and chair overlap the chart display in the meeting room behind him. The chair's high back separates the head from it.
- **Right-hand plant:** at the walker's stop its leaves overlap a digital worker's monitor, not a face.

## Files

- **New:**
  - `src/scene/humanRigPresiding.ts`, `src/scene/humanRigPresiding.test.ts`
  - `src/scene/building/pieces/executive.ts`, `src/scene/building/pieces/executive.test.ts`
- **Changed:**
  - `src/demo/namedPeople.ts`
  - `src/domain/types.ts`: `stands` renamed `ownPlace`
  - `src/scene/NamedPeople.tsx`
  - `src/scene/building/plan.ts`
  - `src/scene/building/walkable.ts`: Live Mode leaves out his obstacle
  - `src/scene/encounterPose.ts`: activity `presiding`, field `plinthY`
  - `src/scene/humanRig.ts`
  - `src/scene/humanRigFigure.ts`: shoulder bones added for everyone, reset each frame, nothing else done to them
  - `src/scene/liveAnchor.ts`
  - `src/scene/walk/path.ts`, `src/scene/walk/world.ts`

**Tests changed because the requirement changed:** in `src/demo/namedPeople.test.ts` the pinned standing pose became the seated one; in `src/scene/walk/session.test.ts` the standing-visitor block became the front-of-desk block. `src/scene/building/walkable.test.ts` has additions only. Nothing else was edited or loosened.

**Fixed along the way:** in Live Mode his old obstacle stayed on the floor as an invisible box, which a 2.4 m platform would have made an invisible wall.

## Exit gate

- `npx tsc --noEmit`: clean. `npx eslint src --max-warnings=0`: exit 0.
- `npx vitest run`: 191 files, 2832 tests passed.
- `walk`, `floors`, `budget`, `office-life` through the lock: 5 passed (2.7 min). Smooth default view: 60.2 fps.

| Draw calls, median | Before | After | Target |
|---|---|---|---|
| default | 216 | 222 | 250 |
| walk-floor2 | 211 | 217 | 250 |
| day | 220 | 226 | 250 |
| xray-wip | 217 | 223 | 250 |
| two-futures | 217 | 217 | 300 |
| walk-floor0 | 176 | 176 | 250 |
| tower-section | 417 | 423 | 450 |

**FPS, default view:** 60.2 with him, 60.2 with him and the place removed, 60.1 with them back, worst frame 16.8 ms each time. The browser caps at 60, so this shows no visible drop but cannot show a small cost below the cap.

**No figure changed:** the page text of `/office`, `/colleagues`, `/economy`, `/performance` and `/mission` is byte-identical to a capture taken before the first edit. The floor-2 seats around the axis are also unchanged.

## Not checked

- Other e2e specs (`intro`, `look`, `scene`, `scene-figures`, `life`, and the rest). `scene-figures` and `look` may have pictures that now include the desk.
- The day summary text; only the five pages above were compared.
- Whether a tour or follow-camera shot passes close to the desk in a browser. `followCamera.test.ts` passes, but those cameras do not know about the desk as furniture.
- Encounter routes and timings before and after. The routes do change near him; no figure on those five pages changed.
- English in a browser, and him from behind.
- Whether the owner likes the name plate or the pose. His agreement to appear is the owner's report.
