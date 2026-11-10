# living-enterprise · stage r3-2 review-fix UI 2: done (scope cut to defect 1 by owner decision)

No git writes. Captures: `tmp/le-fix3/ui/`. Scratch specs of mine deleted.

## Camera pose for the logos (for the demo video)

**Position (3.38, 1.6, -10.0), target (3.38, 2.85, -13.3)**, fov 48, ground floor, 3.3 m from the wall. Exported as `BRAND_WALL_POSE` in `src/scene/BrandWall.tsx`.

Proof: `tmp/le-fix3/ui/brand-wall-3m.png`, opened at 1440×900. All three plates and the FPT Retail board are whole, legible and unobstructed. Plate centres are at x 279, 720, 1161, all at y 500. The file colours and aspect are unchanged. The FPT Shop plate's left edge is about 4 px from the nav rail, so with chrome on it is tight but not covered. Cabinets and what stands on them are below the plates. The network display is cut off at the right edge of this frame.

From the real lobby, (2.5, 1.6, 11): `tmp/le-fix3/ui/brand-wall-lobby.png`. The wall is visible and clear above everything in that view. "FPT Retail" reads; the chain plates are small at that distance (about 24 m), recognisable by colour and mark rather than readable.

## Gate (after the last code edit)

- `npx tsc --noEmit`: clean. `npx eslint src --max-warnings=0`: no output (exit not captured directly).
- `npx vitest run` on my areas plus `src/engine`, `src/ui`, `src/demo`, `src/scene/intro/framing`: 93 files, 1515 tests passed.
- `e2e/look.spec.ts`: 7 passed (50.3 s).
- Everything else in e2e is not checked on the final tree. An earlier run of `look` + `scene-figures` passed 15 of 15, but that was before the second list of fixes and before the final wall layout. The run of smoke, smoke-reveal, xray, day, watch, whatif and flicker was stopped on the coordinator's order, with no result.

## Defect 1: the logos

**Done.** Cause, measured: two independent ones.
1. `signFitsFrame` hid the plates: its width rule needs about 7 m for a 3.15 m plate. At 3 m and 6 m the logos reported `visible: false`; at 10 m true.
2. Even when drawn, they were behind a meeting pod standing against that panel (`f0-hub-l`, x -3.5..-0.1, z -13.2..-10.3). The orchestrator's camera at (-3.25, 1.6, -10.4) was inside that pod's footprint; the "chart screen" was the pod's own screen and the light bar its own lamp.

Fix: mounted plates and boards no longer use the sign guard (`Sign`, the floating text labels, still does). All signs moved to the open side of the back wall, right of the door, on a taller wood wall above the file cabinets (x 1.06..7.2, up to 3.8 m). The company now has a board with the FPT mark and name, 4.4 m wide (the earlier plate was 3.15 m). The left panel is plain wood. The city sign on the wall is removed; the header still shows the city.

Trade-off: to fit all three plates in frame at about 3 m, they are 1.4 m wide with logos about 0.29 m tall, smaller than the 1.78 m plates I first tried.

## Test edits to be reviewed

These change what a test pins, because the requirement changed. No threshold was lowered and nothing was skipped.
- `roster.test.ts`, `missions.test.ts`: shown name is "Kênh Tích Hợp"; the verbatim pin now applies to the platform record, not the display. Copies read "bàn k".
- `profile.test.tsx`: provenance, desk and "Cấp n" wording.
- `i18n/index.test.ts`: `fmt.usd` now follows the language. The old test pinned the opposite.
- `answerLive.test.ts`, `askAnswer.test.tsx`, `charts.test.tsx`: vi separators.
- `describeEvent.test.ts`: plain model label.
- `missionHud.test.tsx`: the reveal draws with its content, replacing the staged-reveal pin; running-total label.
- `day.test.ts`: the rate comes from the period.
- `proposalCopy.test.ts`: one row added.
- `codeHealth.test.ts`: LEGACY entry removed, because the second money formatter is gone. The list only shrank.

## All other items: keep or debt

Status "done" means the code is in, unit tests are green and I looked where stated. Except where a line says otherwise, none of these was re-run in a browser on the final tree, so each still needs its lane.

| Item | Status | Cause / note |
|---|---|---|
| 2 "Thông tin thật" beside "Mô phỏng" | done | Copy now "Mô phỏng theo hồ sơ trên nền tảng, 07/11/2026". Seen in vi and en. |
| 3 "bản 1/6" | done | Now "· bàn k" in tags, base name in bubbles, profile says desks. Seen. |
| 4 pills not centred | done | Measured: both 750 with no panel, both 524 with the drawer open. Shared `STAGE_LEFT`. |
| 5 number format | done | `fmt.usd` was pinned to en-US and `charts.usd` was a second formatter; folded into one. Percent by-hand formats routed too. Seen: $1.700, en $1,233. |
| 6 model names, jargon | partial | Done: `modelLabel`, "Cấp n", "AI", ticket AMS glossed in role, summary, capabilities, spaced name. Deferred: "Trưởng nhóm AMS", mission titles and worker name still say AMS/Ticket (`demo/humans.ts`, `missionA.ts`). Live keeps the portal's name as it comes. |
| 7 dark staff | done | `WARDROBE` had near-black jackets and trousers; lifted with a luminance test. Back-row people seen in colour. A pixel-level re-check at the original (210,340) spot was not done. |
| 8 uniform colours | done | Moved to `DW_UNIFORM`; overrides removed from `figureShader.ts`, `avatarGeometry.ts`, `figureShaderDw.ts`. |
| 9 progress bars | done | Stronger rim, longer sweep, tail to the head, small rise off monitors behind. Crop seen. "bars are drawn" green in the earlier run. A monitor behind can still sit under a bar when no small rise clears it. |
| 10 ROOM_GLASS | done, value unchanged | True to colour, reads as glass by frame and band. Glass vs none: floors 0–2 presets abs 2.8 / 1.5 / 1.7 of 255, close views -4 to -9 (the "none" set also hid the curtain wall, so those overstate it). |
| Flicker `smooth · tower-section` | **deferred, red when last run** | Not the glass and not the bars. Hiding `packet-lights-*` removes it (wcag 1, twice); hiding the bars keeps it (5/s). It fires at about 54.5–55.8 s of `m_today`, so it depends on timing: same mission, 1.3 s later gave 0. Fix belongs to the packets owner (`src/scene/packets/`), which I was told not to edit. Which packet effect flashes is not isolated. |
| Film 1 "Tổng hôm nay" | done | It is October's $342.715 plus this session's runs. Now "Cộng dồn từ 01/10/2026: $343.395". Seen. |
| Film 2 hourly value | done | Three rates: mission's own ($88), period ($45,71), day used the missions' rate ($110). The day's rate now comes from the period, so its USD falls from $26.551 to about $11.055, a visible number change. 31 days equals the period (test). Mission and period rates are labelled. Day summary not re-captured. |
| Film 3 duration | done | 12m30 was the script length with its tail; one selector `missionRunMs` gives 11m 2s. 9m55 is the sum of steps; the reveal now says both. Seen on the reveal; Time Travel not re-captured. |
| Film 4 "5 phần việc" / decisions | done | Step 1 wording now "Kế hoạch 8 bước: xuất dữ liệu, rà 5 phần việc, rồi tổng hợp"; 6 colleagues plus the coordinator was already right. Cards cut to 2 outputs dropped decision 1; now 3. Seen. |
| Film 5 proposal vs split | partial | 1.950/1.956 is the clock moving between two reads: not unified, both now say "Số liệu lúc". "12 phút" was rounding beside truncated clocks; now read from the two clocks (test). Not captured. |
| Film 6 X-Ray | partial | Background work moved numbers while the script clock stood: numbers held per clock moment, stamp has seconds. Not reproduced in the app. The 16:31 stamp is my reading only: a restarted run; after scrubbing to the end `tMs` stays at the end. Stamp is not day-monotonic across runs. |
| Film 7 Time Travel | done | Outcome shown before the replay reached it; state chip ignored approvals given. Unit tests only; not captured. |
| Film 8 blank card | done | Staged fades on wall-clock timers. Card now draws with content; number counts from 60 %. Fit at 1440×900: 718 of 718 px, headline 96 to 80 px. Seen. |
| Hint over the X-Ray legend | done | Found while checking; hint hidden while X-Ray is on. |

## Deferred list (for debt issues)

1. Flicker `smooth · tower-section`: packet layer at about 54.5–55.8 s of `m_today`.
2. Plain wording for "AMS" and "Ticket" in `demo/humans.ts`, `missionA.ts` and worker names.
3. Proposal and split read the backlog at different moments (labelled, not unified).
4. X-Ray stamp is per run, not day-monotonic; the film's 16:31 case was not reproduced.
5. Browser lanes not run on the final tree: `scene-figures`, smoke, smoke-reveal, smoke-display, xray, day, watch, whatif, flicker. `e2e/smoke-reveal.spec.ts` line 50 comment still says "the day's total"; its assertions read only the money.

## Requests

1. `src/scene/intro/framing.test.ts` hard-codes the company plate (x 3.25, y 2.32, w 3.15). It is now x 3.38, y 3.3, w 4.4 (`BRAND_SIGNS.board`). The test still passes on stale numbers: please import or update them.
2. `src/domain/types.ts` comment near `baseName` still says "bản k/N".
3. Second-list fixes touched files outside my original list, as that list asked: `demo/day.ts`, `demo/missions/missionToday.ts`, `engine/xray.ts`, `engine/ask/format.ts`, `ui/forecast/*`, `ui/watch/*`.
4. `e2e/zz-cam3.spec.ts`, `src/scene/zzCam.test.ts`, `zzLobby.test.ts` and `zzMotion.test.ts` were seen earlier and are not mine; at the last check they were gone.
