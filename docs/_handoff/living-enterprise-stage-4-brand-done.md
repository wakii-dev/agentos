# living-enterprise — Stage 4 brand (real logos) — done

Owner (2026-11-07): real Long Châu / FPT Shop / FPT logos, downloaded (`apps/living-enterprise/public/brand/SOURCES.md`). Fast mode: no screenshots.

## Files (apps/living-enterprise unless noted)
- NEW `src/demo/brands.ts` (72): chain → logo files (on-dark / on-light, aspect from the file), `FPT_MARK`, `MISSION_BRAND` (m_incident → fptShop, m_hr / m_vaccine → longChau, m_finance / m_today → none), `brandOfMission`, `logoUrl` (base-path aware), alt texts vi+en.
- NEW `src/demo/brands.test.ts` (43): files exist, `aspect` matches the PNG header / SVG width-height, every demo mission is mapped, URL building.
- NEW `src/scene/brandTextures.ts` (67): `loadLogoTexture` / `useLogoTexture`: image → 2048 px wide CanvasTexture at the file's aspect, shared cache; load error → `null`.
- `src/scene/BrandWall.tsx` (84 → 136): `SignPlate` = bezel + backlit white face; FPT Shop and Long Châu show the on-light logo (60% of plate height, clear space around); Tiêm chủng Long Châu and FPT Retail are text plates in the same style; logo missing/failed → text plate. `BRAND_PANELS` unchanged.
- `src/scene/IntroExterior.tsx` (74 → 110): tower facade plate shows Long Châu lockup + FPT Shop logo (on-dark) side by side with a light divider and a light line under the plate; until both load / if one fails → the old "FPT Retail" text.
- `src/ui/shell/Header.tsx` (120 → 144): FPT tile mark 32×20 fixed box, alt "Biểu trưng FPT / FPT logo", before "FPT Retail · TP. Hồ Chí Minh"; hidden on error.
- NEW `src/ui/shell/reveal/RevealBrand.tsx` (34) + `ValueReveal.tsx` (+2): chain logo (on-dark, 20 px) above the reveal title; none for company-wide missions or on error.
- `src/demo/company.ts`: header comment. `README.md`: Conventions line → `public/brand/SOURCES.md`. `docs/_handoff/living-enterprise.md`: section "Owner decision (2026-11-07): real logos".
- `src/scene/OfficeBuilding.tsx`: not changed (not needed).

## Results
- `npx tsc --noEmit && npx eslint src --max-warnings=0 && npx vitest run`: PASS, 67 files / 971 tests (brands.test.ts 7/7).
- `npm run build`: PASS; `dist/brand/` holds all 5 files.
- `npx playwright test e2e/smoke.spec.ts -g "full-bleed layout" --workers=1` (reused dev server :5290): 8/8 PASS at 1440×900 and 1280×720, including the header pill gap > 60 px.

## Decisions made alone
- Wall uses on-light files on white plates (native colours); facade, header and reveal use on-dark files (dark backgrounds).
- Mission → chain by mission id, not department (departments are functions, not chains). Finance reconciliation and "today" get no chain logo.
- Tiêm chủng Long Châu: text plate only (no lockup above it), to avoid reading as a made-up logo.
- Facade: the lockup already carries "FPT Retail", so the text name was replaced, not kept beside it.

## Requests to other agents
None.

## Chưa kiểm
- Nothing was looked at visually: no screenshot of the brand wall, the facade in the intro's closing frames, the header mark or the reveal logo. Sizes, crispness, contrast of the white plates under bloom/tone mapping, and facade readability are unverified.
- The texture-failure fallback was not exercised at runtime (only the code path; no test forces a load error).
- Value Reveal at 1280×720 with the extra 22 px row: no e2e run for the reveal (only the "full-bleed layout" group ran).
- The full Playwright suite was not run.
