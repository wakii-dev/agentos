# living-enterprise stage r3-2: official logos

Owner supplied the official files on 2026-11-09. All logo surfaces in `apps/living-enterprise` now use them. No git writes.

## What shows where

| Surface | File | Ground |
|---|---|---|
| Company board, default floor (`CompanyBoard`) | `fpt-retail-official.png` | white board, 4.1 × 1.0 m (was navy, 4.6 × 0.82) |
| Company board, lobby wall | `fpt-retail-official.png` | white board, 2.5 × 0.66 m (was navy, 4.4 wide) |
| Tower crown (was "FPT RETAIL" in type) | `fpt-retail-official.png` | white panel; replaces the dark band, 2 draw calls as before |
| Wall displays' header (`makeDashboardTexture`) | `fpt-retail-official.png` | small white plate; the name in type only until the file loads or if it fails |
| App header, beside the chip "FPT Retail · TP. Hồ Chí Minh" | `fpt-retail-leaves.png` (crop of official 1) | small white plate |
| Lobby wall plate | `longchau-pharmacy-official.png` | its own navy, fills the plate |
| Lobby wall plate | `longchau-vaccine-official.png` | its own teal gradient, fills the plate |
| Lobby wall plate | `fptshop-on-light.png` | white plate |
| Tower sign band | `longchau-pharmacy-official.png`; `fptshop-on-light.png` | own navy; white panel (was dark) |
| Value Reveal | the mission's chain: the same two files | own navy; white plate. Height 20 to 32 px so the words can be read; `opacity-90` removed because it altered the colours |

Removed: `fpt-mark.svg`, `fptshop-on-dark.png`, `longchau-on-dark.png`, `longchau-on-light.png`, `longchau-vaccine-on-light.png`.

## Decisions to check

- **The navy margin of official 2 was cropped** (x 124-2280, y 280-978, then halved to 1078 × 349). The brief allowed cropping a white margin; I applied the same to the navy so the logo can be read on a plate. The artwork is whole, with clear space. Stated in SOURCES.
- **FPT Shop uses `fptshop-on-light.png`, not the owner's file 4.** I compared them by eye: same logo, and it is sharper (550 px wide against about 459 px of artwork). The brief allowed this. Its source is frt.vn, not the owner's file.
- **`LONG_CHAU_NAVY` = `#072c96`**, sampled from the file's corners.
- **`m_vaccine` still shows the Long Châu pharmacy logo in the Value Reveal**, not Tiêm chủng: an existing mapping that a test pins. Not changed.

## Files changed

- `public/brand/`: new files above, removals, `SOURCES.md` rewritten.
- `src/demo/brands.ts`: `BrandLogo` is now `{logo, plate, ownGround, alt}`; new `COMPANY_LOGO`, `COMPANY_MARK`, `LONG_CHAU_NAVY`, `PLATE_WHITE`; `FPT_MARK` and `LONG_CHAU_BLUE` gone.
- `src/scene/BrandWall.tsx`: plates sized per file (179 lines).
- `src/scene/companyBoard.ts`: board size; `BRAND_SIGNS` and `BRAND_WALL_POSE` moved here as pure numbers so they can be tested.
- `src/scene/brandTextures.ts`: a logo texture now uses the file's own pixels (at most 2048 wide), not an upscale to 2048; white board; `lockup` replaced by `centredLogo`.
- `src/scene/IntroExterior.tsx`: panels and `CrownSign` (299 lines).
- `src/scene/sceneMaterials.ts`: wall display header.
- `src/ui/shell/Header.tsx`, `src/ui/shell/reveal/RevealBrand.tsx`.
- Tests: `src/demo/brands.test.ts`, `src/scene/companyBoard.test.ts` (new checks that `BRAND_WALL_POSE` holds the board and all three plates whole, each plate at least 130 px high), `src/scene/intro/framing.test.ts` (old hard-coded plate replaced by `BRAND_SIGNS`), `e2e/look.spec.ts` (new file names, crown logo check).

## Results

| Check | Result |
|---|---|
| `npx tsc --noEmit` | clean |
| `npx eslint src --max-warnings=0` | clean |
| `npx vitest run` | 187 files, 2793 tests passed |
| `e2e/look.spec.ts` + `e2e/intro.spec.ts` + `e2e/smoke-reveal.spec.ts`, through the lock | 15 passed, 2 failed (both in smoke-reveal, see below) |
| `e2e/budget.spec.ts`, through the lock | 2 passed; Smooth default view 60.2 fps |
| grep for the old names in `src`, `e2e`, `public`, `index.html` | one hit only: the list in `brands.test.ts` asserting those files are gone |

**The 2 failures** are outside the exit gate, which named only look and intro. Both are `smoke-reveal.spec.ts:177` "fits the free stage" at 1440×900 and 1280×720: card width about 1107-1113 against a required 1118.
- They are not caused by the logo: with `RevealBrand` temporarily rendering nothing, the same two tests failed the same way (1112.1, 1112.0). The file is restored.
- Likely cause, not proven: the card's 0.98-to-1 scale entrance is still running when the test measures it (0.98 × 1120 = 1097.6).
- Not checked on a clean baseline: `HEAD` is far behind the working tree and git writes were out of scope.

**Texture budget (computed, not measured on the GPU):**
- Logo textures: 4.2 MP before, 1.65 MP after.
- The two board canvases: 1.38 MP before, 2.1 MP after.
- Net: about 5.6 MP before, about 3.8 MP after.
- Files on disk: 640 KB in total.

**Draw calls:** counted by reading the code, same or fewer per sign. `budget.spec` passes, but I did not compare its numbers with an earlier run.

## Captures, each opened and compared with its official file

In `tmp/le-fix4/logos/`, at 1440×900 except where noted:
- `lobby-wall.png` (from `BRAND_WALL_POSE`): board and three plates whole and legible, including the small words in the stacked Tiêm chủng logo. The Shop plate's left edge lands right beside the UI's left rail, without being covered. The network display is cut off on the right; the pose was never required to hold it.
- `tower-close.png`: Long Châu with "FPT Retail" under the leaves, on navy; FPT Shop on white. Both match.
- `tower-crown.png`, `tower-tour-open.png`: official 1 on the crown; legible in the tour's opening frame. FPT Shop's ".com.vn" is not legible at that distance.
- `tower-tour-9s.png`: taken but not opened.
- `default-view.png`: the board is visible over the meeting room, leaves without letters and "FPT Retail" in blue; small but readable. The wall displays show their plate.
- `header.png` (720 × 64 clip): leaves on a white plate beside the chip. The ® is too small to read at that size.
- `wall-display.png`: the plate and logo at the correct aspect, partly hidden by cabinets from the pose I chose. I did not retake it.
- `reveal-m_incident.png`, `reveal-m_hr.png` (clips): both plates correct. Faint dimmed chrome text runs behind the plate, level with it.

## Not official, or not changed

1. **Colours on screen differ a little from the files.** The files are untouched; the scene's post-processing grades everything, and `toneMapped: false` has no effect under the composer. Sampled from official 1 and the lobby capture:
   - green: file (81,183,71), rendered (63,195,47)
   - blue: file (3,77,162), rendered (0,77,177)
   - orange: file (243,112,32), rendered (243,109,39)
   - white plates render at about 243-245, not 255
   - navy: file (7,44,150), rendered (0,37,162)
   Fixing this means exempting the logos from the grade, which is a pipeline change for the owner to decide.
2. **The demo video still shows the old marks**, including `fpt-mark.svg`. `docs/guide/videos/living-enterprise-full-demo/` has its own copies in `source/public/brand/` and `source/src/Show.tsx` references them. It needs updating and re-rendering.
3. **"FPT Retail" in type remains** on the reception desk sign, in the intro title line and in `PublishedFacts`. These are text, not a logo.

Not checked: the logos in the English locale (the file artwork has no locale, but the fallback text does), and the failure fallbacks with a file actually missing.
