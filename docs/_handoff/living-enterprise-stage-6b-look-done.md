# living-enterprise — Stage 6B · look — PAUSED by the owner (2026-11-07, ~20:40)

> Brief `/tmp/le-s6-look.md`. Branch `feat/living-enterprise`, all untracked, **no commit, no push**.
> The owner's pause message arrived mid-slice. I stopped there: no new work, no more e2e runs or captures. The code is left compiling (tsc and eslint clean).
> I did not write the shared `living-enterprise-stage-6b-paused.md` or the "Owner paused" entry in `living-enterprise.md`. Both are orchestrator files and outside my FILES TO WRITE. Use this file as the LOOK row of that summary.

## State at pause (run once, from apps/living-enterprise)

| Check | Result |
|---|---|
| `npx tsc --noEmit` | **clean** (exit 0) |
| `npx eslint src --max-warnings=0` | **clean** |
| `npx vitest run` | 83/85 files, 1206/1208 tests. The **2 failing tests are not mine**, both in BUILDING's files: `src/scene/podBanner.test.ts` "places every pod's banner at the default camera…" and `src/scene/pods.test.ts` "keeps the pods apart: no two rugs overlap". My tests (`brands.test.ts` 10, `introPath.test.ts` 5) are green. |
| `npx playwright test e2e/look.spec.ts --workers=1 --output=test-results/stage-6b-look/pw` | **3/3 passed.** The first run had 1 failure (the intro test hit the UI's wall-clock intro fallback). I fixed the test order and the shell's latch, then re-ran that test, which passed in 28 s. The other 2 passed on the first run. |

## Files (LOC now)

New:
- `public/brand/longchau-on-dark.png`
- `public/brand/longchau-on-light.png`
- `public/brand/longchau-vaccine-on-light.png`
- `src/scene/EffectsTier.ts` 44
- `src/scene/introPath.test.ts` 69
- `e2e/look.spec.ts` 88

Edited:
- `public/brand/SOURCES.md`
- `src/demo/brands.ts` 88
- `src/demo/brands.test.ts` 56
- `src/scene/IntroExterior.tsx` 214 (rewritten)
- `src/scene/BrandWall.tsx` 137
- `src/scene/brandTextures.ts` 81
- `src/scene/Effects.tsx` 57
- `src/scene/Lighting.tsx` 94
- `src/scene/CinematicIntro.tsx` 70
- `src/scene/introPath.ts` 88
- `src/scene/cityMaterial.ts` 300 (new `officeGlassMaterial`)
- `src/scene/WorldBackdrop.tsx` (new `towerFacade()`; the tower glass is darker, with fewer lit windows)

Deleted:
- `public/brand/longchau-on-dark.svg`
- `public/brand/longchau-on-light.svg`
- `src/scene/LightingShafts.tsx`, which I created and then removed again in this slice

Tools (gitignored `tmp/stage-6b-look/`):
- `render-logos.cjs`
- `render-on-blue.cjs`
- `capture.cjs`, which runs Metal captures with optional DEV switches for tone mapping and exposure
- `intro-fps.cjs`
- the downloaded originals in `logos/`

## Per requirement

- **R6-1 Long Châu logo: PASS** (file and provenance), with a blind read of the facade capture.
  - **Where the file comes from.** nhathuoclongchau.com.vn's Cloudflare challenge was **not** bypassed. A plain request for a missing path returned the site's normal 404 page. That page's CMS settings include the **current header logo** (`header.logo.url`, white text "NHÀ THUỐC / LONG CHÂU" with the FPT tile) and the menu logo (navy text), both on the pharmacy's own CDN. The page also links the footer "Tiêm chủng Long Châu" logo. The site shows the header logo on its blue header (#1250dc → #306de4).
  - **What the old file was.** The old Commons file is the same drawing as the site's schema.org `logo_organization.svg`: the older, heavier "FPT Retail · NHÀ THUỐC LONG CHÂU" lockup.
  - **Provenance** (URLs, date, what each file shows) is recorded in `public/brand/SOURCES.md`.
  - **Sub-agent check before use.** A sub-agent described the files before I used them. Its notes: the header PNG has white text, a dark-navy tile and no "FPT Retail" line, and the navy tile has low contrast on blue, exactly as on the site.
  - **Facade.** The Long Châu logo sits on a brand-blue backlit panel, with the FPT Shop logo on a dark panel beside it. Both stand proud of the fins.
  - **Brand wall.** Long Châu sits on the blue plate. Tiêm chủng Long Châu now uses its real logo instead of the text plate.
  - **Old files removed.** The two SVGs are deleted. A test asserts they are gone and that every logo file is listed in SOURCES.
  - **Blind read (facade, r2):** "The blue panel reads 'NHÀ THUỐC LONG CHÂU' … diacritics are correct and it is clearly readable … none [of the fins] cross the Long Châu or FPT Shop panels."
  - **Limit:** no SVG or larger raster of the current logo was found (the unprefixed CDN path answers 403). The file is 549 px wide, which is enough at the sign's size.
- **R6-7 art direction: PARTIAL.**
  - **Tone mapping finding.** The composer forces NoToneMapping, so the full tier had **no tone mapping at all**, while the degraded tier used ACES. Now there is one operator on every tier, `neutral` at exposure 1.12 (`EffectsTier.ts`). I picked it by blind A/B against linear and ACES: the reader ranked neutral first, linear second, ACES last ("washed out").
  - **Post-FX chain.** Bloom threshold is now 1.2, intensity 0.42 (lowered after the reader saw blown "white balls"). SMAA was added. N8AO stays on the full tier only, and the vignette is kept. Tiers: full = auto/high, lite = balanced, off = low/degraded.
  - **Lights per floor.** The lighting rig follows `useWalk.viewFloor`: ceiling lights sit under that floor's ceiling, and the sun and its target move with the floor. The light positions are still `ceilingPlan.ts` repeated per floor, because BUILDING exports no per-floor light positions yet.
  - **Light shafts removed.** The atrium light shafts were invisible in the blind A/B and risked the owner's old "no light beams" rule, so I removed them.
  - **Not done:**
    - reflections on the lobby floor only (that is `OfficeBuilding` / `Office3D`, BUILDING's files);
    - the height-fog gradient;
    - a per-effect cost table on Metal.
- **Exterior tower: PARTIAL.**
  - **What it is.** The office floors form one warm glass band, matching `levels.ts` (3 × 4.6 m). Floor 0 is the real office. Floors 1–2 are a curtain-wall shell (`officeGlassMaterial`). The band has vertical fins (left clear at the entry gap), light lines at every floor plate, a sign band above it, then the darker tower and crown with "FPT Retail".
  - **No popping.** The outside-only parts are hidden while the camera is inside, and the e2e test checks this.
  - **Blind read:** "fairly modern … mid-tier rather than premium". Open points from that read:
    - a stray bar before "FPT RETAIL" on the crown (not found yet);
    - floor 0 reads white, not warm;
    - the window grid is repetitive.
- **Intro polish: PASS.**
  - **Path.** The camera travels by arc length with a monotone cubic (PCHIP) over time. Keys are hit at their times, and the path starts and ends at rest.
  - **Smoothness metric.** The largest frame-to-frame speed jump is now **0.009** of peak speed; the old path measured 0.33. The test (`introPath.test.ts`) fails above 0.03.
  - **New key and entry.** A new key at 9.2 s frames the office band and the signs, and the camera enters below floor 1 through the fin gap (tested).
  - **DEV hook.** `window.__livingEnterpriseIntro.hold(t)` holds the intro at a given time.
- **e2e `look.spec.ts`: PASS (3/3).** It covers:
  - the facade logo mesh and its texture load;
  - the shell hiding once inside;
  - no page errors;
  - the brand-wall logos loading and sitting on the wall;
  - the FX tier following quality without errors.

## FPS (Metal 1440×900; the machine was shared, load average 11–15)

| Scenario | Before | After |
|---|---|---|
| idle (`tmp/fps-probe.cjs`) | 53.5 | **50.0** (814 draws) |
| follow | not measured (that probe run hung, with others' code half-edited) | **46.3** (468 draws, worst frame 117 ms) |
| intro, held at 3 / 6.5 / 9.2 / 12.4 / 15.5 s | – | 47.3 / 48.2 / 60 / 57.5 / 56.9 |

Everything stays ≥ 45 fps, but follow sits close to the line under this load. One capture run (r2) went to the **degraded** tier because the machine was overloaded (load 14), so its look is not representative. Files: `tmp/fps-probe-look-before.json`, `tmp/fps-probe-look-after.json`, `tmp/stage-6b-look/intro-fps-after.json`.

## Visual regression (steering: the 13:37 captures are the minimum bar)

The blind comparisons of my captures against `tmp/le-hero-r3/01-office-default.png` found these problems. They are **not** in LOOK's files:
- the steep, far default camera and tiny people (BUILDING/WALK presets);
- translucent "ghost" figures (lite figures, HUD/BUILDING);
- the mirrored "FPT RETAIL" floor reflection and a z-fighting carpet patch (BUILDING);
- a huge flat blue panel in the eye-level view (BUILDING);
- thin cyan/lavender vertical lines hanging from the ceiling, present with and without my shafts (owner unknown; BUILDING to check).

On my side, the eye-level warmth was judged "about equal" to the reference and the contrast "slightly worse". The default view cannot be judged on colour until the camera is fixed.

## Remaining LOOK work, in order (after the pause)

1. Recapture on an idle machine on the full tier: default, eye, each floor, exterior. Then a blind side-by-side against 13:37. Tune exposure and warmth until it is equal or better (the `capture.cjs` tone and exposure switches are ready).
2. Exterior: find the bar before "FPT RETAIL"; warm floor 0 from outside or tint its glass; break up the window grid.
3. Per-effect Metal cost (N8AO, SMAA, bloom). Check follow ≥ 45 fps with margin.
4. Height-fog and depth in the atrium, only if it pays visually (the shafts were removed).

## Requests to other agents

- **BUILDING:**
  - floor reflections on the lobby only, and remove the mirrored "FPT RETAIL" reflection;
  - the z-fighting carpet;
  - the ceiling's thin vertical lines;
  - export per-floor light positions from `src/scene/building/` (Lighting will read them);
  - the 2 red vitest tests above;
  - `Office3D` still sets `ACESFilmicToneMapping`. It is now overridden by `Effects` (one operator on every tier), so it can be set to `NeutralToneMapping` for clarity.
- **HUD:** `ui/shell/reveal/RevealBrand.tsx` shows `brand.onDark` for Long Châu. Put it on `brand.plate` (the pharmacy's blue `LONG_CHAU_BLUE`), because its navy tile vanishes on navy.

## Decisions I made alone

- I chose the `neutral` tone-mapping operator (not AgX or ACES) by blind result. It keeps the brand colours true.
- I removed the atrium light shafts (invisible in the blind read, plus the old "no beams" rule).
- The Long Châu sign uses the white header logo on the site's own blue panel. This replaces the earlier decision of the light logo on a white plate: I found that file is the older lockup, from the vaccination site.

## Chưa kiểm (not checked)

- A full-tier capture on an idle machine after the bloom and sign fixes (r2 rendered degraded under load).
- SwiftShader FPS.
- Walk mode and each floor's FPS with my lighting (the floors and walk mode were still in progress in other slices).
- `npm run build`.
- The full e2e suite.
- The crown "I" bar.

[STEERING steer-0dbe5567-be47-4b92-9632-e6b0dae7d7e6: the 13:37 bar is applied to LOOK. Captures were compared blind against 01-office-default. Tone mapping, bloom and sign were changed from those results. Regressions in other slices' files are listed above for the orchestrator to route.]
[STEERING steer-760d1703-a273-4079-a7a2-73521e9535f3: LOOK stopped, with no more e2e runs or captures. Code is left compiling. tsc, eslint and vitest were run once (above). The LOOK paused state is in this file. The shared paused file and the living-enterprise.md entry are for the orchestrator.]
