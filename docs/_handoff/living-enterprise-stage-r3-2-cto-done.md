# living-enterprise — R3-2 CTO done

> Owner request: add Phạm Đăng Khôi, Giám đốc Công nghệ, to Demo Mode. Owner update: he heads the Systems and Technology department, with its digital workers around him, in the most memorable spot in the office. The owner reports that he agreed to appear; that was not checked here.
> Mac, Apple M2, GPU lane, Chromium 156. No git writes.

## Where he stands

Floor 2, at (x 0, z −5.6), facing the entrance (+z). This is the open aisle between the department's two central pods, directly under the FPT Retail board on the glass meeting room, with the sunset through the back facade behind him.

No pod was moved and no seat changed. The department is `it_ops` (21 digital workers, three pods). Its pods sit behind him on both sides.

A warm light pool on the floor is the only addition to the spot (one mesh).

## How the walker reaches him

- `useWalk.getState().walkTo("h_cto")`, from any floor; it takes the lift by itself. There is no pin on the floor map, because pins are pod leads.
- He stops at (0, −2.4), 3.2 m in front, facing him (yaw π, pitch −0.113).
- `arrivedAt` and `prompt` both reported `h_cto` in a real run, E opened his card, and no F or G is offered.

**Best still:** position `[0, 10.85, -0.72]`, target `[0, 9.94, -8.72]`, with the UI hidden. This is `still.png`, taken by walking back from the arrival point. He is seen whole, with about six digital workers easy to read, the board and the sunset. At that distance nobody is under the reticle, so the walk hint returns and lies over the top of the board.

## How he looks

Captures are in `tmp/le-fix4/cto/`, all opened, 1440×900.

- `arrival.png` (3.2 m): from the front, head to mid-thigh; the walk dock covers his lower legs. By eye, about eight digital workers are around and behind him, partly hidden by their monitors, with the whole board above. It is a strong picture. His head stands against the meeting room's chart display, not the sky.
- `close-2m.png` (2.1 m): no tilt and no stretched neck, because he stands. The face reads as a smooth stylised mannequin, with flat cheeks and heavy shading by the nose. Acceptable, but not flattering. So 3.2 m is the stop, and 2.1 m is the closest I would film.
- At any distance the hands are a little stiff and splayed, and the white shirt panel is wide. It is a dark suit with a tie and a lanyard, no LEDs. No likeness is attempted.
- `card.png`: name, title, department, responsibility, then the 21 digital workers. Nothing empty or awkward.
- `default.png`: **he is visible in the default view**, small, standing mid-frame among the back pods. He reads as a person in a dark suit and did not visibly cover a face. This is a change to the default picture for the owner to judge.

## How he is added

He is deliberately on no roster. `store.namedPeople` holds him, not `humans`, `DEMO_HUMANS` or `peopleOf`, so counts, pods, seat plans, missions, background work and office life cannot see him. Live Mode empties the list.

`findPerson`, `selectHuman` and the walk do find him. Anything reading `[...s.workers, ...s.humans]` will not.

His pose is one constant: standing, no words, no destination.

**Team:** supervisors are unchanged. Giving him `supervisorId` would have changed other cards and pod counts, so the card lists the department's digital workers grouped under their existing leads, with him above them. The 21 on his card is a count of existing workers.

## Files

- New:
  - `src/demo/namedPeople.ts`, `src/demo/namedPeople.test.ts`
  - `src/scene/NamedPeople.tsx`
  - `src/ui/profile/NamedProfile.tsx`, `src/ui/profile/NamedProfile.test.tsx`
- Changed:
  - `src/domain/types.ts`: optional `name`, `stands`, `attire`
  - `src/engine/store.ts`
  - `src/scene/people.ts`
  - `src/scene/encounters.ts`: `poseNow`
  - `src/scene/figureLook.ts`: `attire`, because the wardrobe has no dark suit
  - `src/scene/Workstation.tsx`
  - `src/scene/building/plan.ts`: his place and body obstacle
  - `src/scene/walk/path.ts`, `src/scene/walk/world.ts`
  - `src/ui/WorkerProfilePanel.tsx`
  - `src/ui/profile/HumanProfile.tsx`: exports `TeamRow`
  - `src/ui/walk/WalkOverlay.tsx`
  - `src/scene/walk/session.test.ts`: two tests added

**Tests changed:** only additions. No existing test or pinned count was edited or loosened.

**One change that reaches everyone:** the walk hint now hides whenever someone is under the reticle, for any colleague. It was lying across the board on arrival.

## Exit gate

- `npx tsc --noEmit`: clean. `npx eslint src --max-warnings=0`: exit 0.
- `npx vitest run`: 189 files, 2806 tests passed.
- `walk`, `floors`, `budget` and `office-life` specs through the lock: 5 passed (2.7 min).
- Draw calls, this run against `test-results/budget.json` from the earlier run today (same lane, not a clean baseline of this change):

| Scenario | Before | After | Target |
|---|---|---|---|
| default | 211 | 216 | 250 |
| walk-floor2 | 206 | 211 | 250 |
| day | 215 | 220 | 250 |
| two-futures | 213 | 217 | 300 |
| tower-section | not noted | 417 | 450 |

## No figure changed

Compared with him and with `DEMO_NAMED_PEOPLE` temporarily empty, then restored. His body obstacle stayed in place in the "without" run.

- All page text of `/office`, `/colleagues`, `/economy`, `/performance` and `/mission`: identical. That includes $342.715 value, $8.617 cost and "86 nhân viên số · 15 nhân viên".
- Day summary: byte-identical (964 tasks, 241 hours, $11.055).

## For the owner to decide

1. **Department name.** The demo calls it "Vận hành AMS & CNTT" and his card says "Vận hành CNTT", not "Phòng Hệ thống và Công nghệ". I did not rename it, because that changes signs and copy elsewhere.
2. **The prompt's wording.** The E action reads "Trò chuyện" (Talk), which is the same for everyone. He has no speech, and E only opens his card.

## Known limits

- With name tags switched on he has no tag, because tags are drawn for the roster. His name shows in the walk prompt and on his card.
- No hover card, and the right-click menu does not open on him, which also keeps "Giao việc" away from him. Clicking him opens his card without moving the camera; the close-up shot cannot show him, as it is built for seated people and cuts the floor.
- His obstacle can reroute colleagues walking that aisle. No figure can depend on it, and office life passed, but I did not compare encounter routes or timings before and after.

## Not checked

- Other e2e specs (`intro`, `look`, `scene`, `scene-figures`, `life`, and the rest).
- Whether a tour or follow-camera shot passes through or is blocked by him; those cameras do not know about him.
- A browser run in Live Mode (unit tests only) or in English (unit test of the card only).
- Him from behind or the side.
- Clicking him in orbit view in a browser (unit test of the store only).
- FPS.
- His agreement to appear (owner's report).
