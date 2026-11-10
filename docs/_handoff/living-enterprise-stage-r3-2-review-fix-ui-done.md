# living-enterprise · stage r3-2 review-fix UI: done (deadline 12:10, partial)

Captures: `tmp/le-fix2/ui/` (overview.png, overview-logo-crop.png, follow.png, selected-closeup.png, exp/ for the glass and glow experiments).
No git writes. Commit: none.

## Files changed

- Logo: `src/scene/companyBoard.ts` (new), `src/scene/companyBoard.test.ts` (new), `src/scene/BrandWall.tsx` (`CompanyBoard`), `src/scene/brandTextures.ts` (`loadLogoImage`, `lockup`, `makeBoardTexture`), `src/scene/building/Storey.tsx` (mounts it on the default floor), `src/scene/sceneMaterials.ts` (dashboard header), `public/brand/SOURCES.md`.
- Bars: `src/scene/progressBar/{progressBar.ts, progressBarMaterial.ts, ProgressBars.tsx, progressBar.test.ts}`.
- Words: `src/ui/profile/{messages.ts, ProfileHeader.tsx, ProfileGlance.tsx, glossary.ts, profile.test.tsx}`, `src/ui/shell/{AppShell.test.tsx, humans.test.tsx}`.
- Removed: `e2e/ui-review.spec.ts` (my measuring lane; removed as the coordinator asked, its numbers are below).

## Per defect

| # | Status | Evidence |
|---|---|---|
| 1 Logo | **Done** | Backlit board "FPT mark + FPT Retail" on the head rail of the glass meeting room, floor 2. In the default view at 1440×900: x 494–697, y 167–205 (203×38 px; the camera moved during this work, an earlier capture was 667–873 × 147–186). Seen in the capture: sharp, tiles in their own colours. Pixels: blue 100, orange 138, green 107, white 564, navy 5652 of 7035. File loaded, anisotropy 8, mipmaps on. The wall display header now says FPT Retail with the mark instead of LIVING ENTERPRISE. The mark is the unmodified file, sized by height from `aspect`. SOURCES.md updated (board, display header, demo video). Two draw calls. |
| 2 Bars | **Partial** | Now 61×10 up to 84×12 px, opaque dark track, fill `#27adff`. Measured in the follow capture: fill (51,165,246), track (0,3,17), contrast 7.7 : 1, saturation 0.79. No resting half transparency: past its range a bar fades out instead of holding at a share of its opacity. Live still shows the sweep, no percentage. **Not met literally:** "no overlap with a monitor" holds only for monitors in front of the owner. Applied to every monitor, it left no bar at all in the default view and turned `scene-figures` "bars only over" red. In the default capture `w_export`'s bar lies over `w_export__2`'s monitor, behind it. |
| 3 Milky glass | **Not done: needs a file I do not own (Request 1)** | Root cause measured, fix not applied. |
| 4 Blue column | **Not done: source is not my file (Request 2)** | Located, still visible in `follow.png` at about (700,450). |
| 5 Jargon | **Partial** | Panel: heading is the worker's own name, provenance is "Thông tin thật từ hệ thống vận hành, cập nhật {date}" / "Real data from our operations platform, as of {date}", copy number is "Hồ sơ này là bản thứ {k}", colleagues without "bản k/N", "monitor / requester / team" glossed through `plainTerms`. Seen in `selected-closeup.png`. **Still on screen:** "BẢN 1/6" in the speech bubble and name tags, the pink dot, and the pill misalignment (Requests 3–5). Also left, not asked: "Gemma 4 26B (H100 nội bộ)" and "L2" in the panel. The provenance and copy lines now wrap to two lines each in the header. |
| 6 Black figures | **Not done: cause not established** | Crop of look/overview (210,340): a standing person seen from behind, dark outfit and dark trousers, hair and hands visible, so not a missing texture. Whether it is the look or the shader was not determined (Request 6). |
| 7 Hint and pills | **Checked: OK with a caveat** | Default view: hint 540–960 × 737–784 and pill 648–852 × 790–834 lie over nobody, by a body box estimated from the seat (not pixels). In `overview.png` the hint covers the foot of the front desk; the person's feet end just above it. |

## Tests

See the section "Final runs" at the end.

## Test edits to be reviewed

These change what a test pins, because the requirement or another agent's code changed:

- `progressBar.test.ts`: room-size pin raised from 30×3 cm to 40×4.5 cm, as this review asked for a bigger bar. Other pins unchanged, including gone by 13.5 m and luminance > 0.35.
- `profile.test.tsx`, `AppShell.test.tsx`, `humans.test.tsx`: headings expect the base name; provenance text updated.
- `AppShell.test.tsx` intro card: expected "LIVING ENTERPRISE" went red because another agent's `IntroOverlay` no longer shows it (their `IntroOverlay.test.tsx` asserts that). Now expects "Gặp đồng nghiệp số". Please confirm that change is intended.

## Requests

1. **`src/scene/building/finishes.ts` (milky glass, defect 3).** Cause: the glass is lit like a pale diffuse surface at 10–12 % alpha. Runtime experiment at led/processing-far-back, box x600–1370, y450–800, mean lift against glass hidden: current **+20.4/255**; colour 0: −8.4; opacity 0.04 alone: +9.2; **colour × 0.12 with opacity 0.07 (near) and 0.08 (far): −3.0**, figures true to colour in `tmp/le-fix2/ui/exp/glass-dark012-op07.png`. Proposed patch: `color: new THREE.Color(0.12, 0.12, 0.12)` on both glass materials, opacity 0.07 / 0.08. Caveat: this was applied through a runtime override to all glass, and the skyline through the curtain wall reads darker. Floors 0–2 were not recaptured with it. To keep the curtain wall as it is, darken the vertex colours in `pieces/rooms.ts`, `pieces/workplace.ts`, `pieces/furniture.ts` instead.
2. **`src/scene/packets/` (blue column, defect 4).** A raycast at (685,420) hits `packet-lights-2` first, and no other layer changed the region when hidden. Most likely the docking flash (`glow.ts` FLASH_M 0.55, FLASH_GAIN 2.4) held by the paused mission, cut by depth where it meets nearby geometry; this is inferred, the packet layer was not isolated because it resets its own visibility each frame. Those files are being edited by another agent right now.
3. **`src/scene/Nameplate.tsx` (pink dot).** The bubble's dot uses `KIND_DOT[kind]`; use `DOT_CLASS[tone]` (status) as the plain tag does, or remove it.
4. **`src/demo/instances.ts` (`RUN_MSG.suffix` "bản {k}/{n}") and `src/scene/nameplateInfo.ts` (`CARD_MSG.run`).** Tags and bubbles still read "bản 1/6". They need a plain wording, or the base name in the tag, while keeping copies distinguishable.
5. **Pill alignment.** Measured: pill centre 750, walk centre 720 with no panel; further apart with the drawer open. `src/ui/mission/CommandBar.tsx` centres between `left` and `inset`; `src/ui/AppShell.tsx` `walk-dock` centres on the viewport. Give `walk-dock` the same `left`/`right`, or centre both on the same stage.
6. **Figures (defect 6).** Check whether the dark standing staff are a roster look or the shader; whoever owns the figure shaders.

## Final runs

After the last code edit:

- `npx tsc --noEmit`: clean (12:07). `npx eslint src --max-warnings=0`: clean (12:07).
- `vitest` on my files (progressBar, companyBoard, occluders, building, ui/profile, ui/shell, demo/brands): 47 files, 463 tests passed.
- `e2e/look.spec.ts`: 7 passed. `e2e/floors.spec.ts`: 1 passed. `e2e/budget.spec.ts`: 2 passed. `e2e/scene-figures.spec.ts -g "bars only over"`: 1 passed. Rest of `scene-figures`: not checked.
- `e2e/ui-review.spec.ts` (since removed): default-view test passed after the last edit; follow and panel tests passed on the run before it, not re-run.
- **`e2e/flicker.spec.ts`: no result.** The run ended at 12:10:01 and printed no pass or fail line, so it may have been cut off. Treat it as not checked, and run it before relying on it: the bars' sweep and rise are the changes that could affect it.
- check:i18n: not checked (no such script in this app's package.json). `led-figures`, `intro`, full e2e: not checked.
- The new copy has both `vi` and `en` in `PROFILE_MSG`; English in the panel was tested for jargon in `profile.test.tsx`, not looked at in a capture.
