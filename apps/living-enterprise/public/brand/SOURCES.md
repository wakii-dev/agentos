# Brand logo sources

Every file here was downloaded from the brand owner's own website or CDN (FPT Corporation, FPT Retail,
FPT Shop, Nhà thuốc Long Châu) with a plain HTTP GET. No bot protection was bypassed and no third-party
logo site was used. The files are used as they are: no redraw, recolour, stretch or crop. Consumers size
by height and take the width from `aspect` in `src/demo/brands.ts`.

These files were restored on 2026-11-07. The earlier copies were never committed (the repo's root
`.gitignore` ignored `public/`) and were lost. Where the earlier file's size could not be found again on an
official source, the closest official file was used and its `aspect` in `brands.ts` was updated to match.
Replace them with brand-team originals when available.

Usage: identification only, inside FPT Retail's own internal executive demo of its AgentOS platform (not public
marketing, not a product of any other company). Where each file shows: the header's FPT mark (`fpt-mark.svg`); the
intro tower's facade (`fptshop-on-dark.png`, `longchau-on-dark.png`); the office brand wall's backlit plates
(`fptshop-on-light.png`, `longchau-on-dark.png` on the brand blue, `longchau-vaccine-on-light.png`); the Value Reveal's
chain logo above the mission title (the chain's `*-on-dark.png`, by mission in `src/demo/brands.ts`).
`longchau-on-light.png` is kept as an official alternative and shown nowhere. No file is used anywhere else.

| File | Size (px) | Source URL | Fetched | Processing | What it shows |
|---|---|---|---|---|---|
| `fpt-mark.svg` | 183 × 128 (viewBox) | https://fpt.com/fpt-logo.svg (the `<img alt="FPT Logo">` in fpt.com's header) | 2026-11-07 | Added `width="183" height="128"` to the root `<svg>`, equal to its existing `viewBox`. The drawing is unchanged. | FPT group logo: blue/orange/green tiles with white "F P T" letters and ®, transparent background |
| `fptshop-on-dark.png` | 300 × 80 | https://cdn2.fptshop.com.vn/small/logo_main_bth_ab188048e6.png (fptshop.com.vn header logo, shown on its red header) | 2026-11-07 | None | FPT tiles with white "Shop.com.vn" text, transparent background |
| `fptshop-on-light.png` | 550 × 152 | https://cdn.frt.vn/cms/logo_a3088aea9f.png (frt.vn, FPT Retail's corporate site; CMS media "logo-FPTShop.png" from `https://api.frt.vn/common/frt-new/api/v1/pages/home`) | 2026-11-07 | None | FPT tiles with black "Shop.com.vn" text, transparent background |
| `longchau-on-dark.png` | 549 × 138 | https://cdn.nhathuoclongchau.com.vn/v1/static/smalls/Size_XL_Color_Default_Vertical_False_FPT_Retail_True_Full_text_Full_text2_aff9ad37e9.png (nhathuoclongchau.com.vn CMS `header.logo.url`, shown on its blue header #1250dc) | 2026-11-07 | None | Navy/orange/green FPT tile with white "NHÀ THUỐC / LONG CHÂU" text, transparent background; for the brand blue `LONG_CHAU_BLUE`, not navy |
| `longchau-on-light.png` | 384 × 96 | https://cdn.nhathuoclongchau.com.vn/v1/static/smalls/Logo_Nha_thuoc_Long_Chau_Ben_trong_Menu_Navigation_tren_Responsive_78b1ce199e.png (nhathuoclongchau.com.vn CMS `header.menuLogo.url`) | 2026-11-07 | None | FPT tile with navy "NHÀ THUỐC / LONG CHÂU" text, transparent background |
| `longchau-vaccine-on-light.png` | 402 × 96 | https://cdn.nhathuoclongchau.com.vn/v1/static/smalls/Logo_Tiem_chung_cceec569d7.png (the "Tiêm chủng Long Châu" footer logo on nhathuoclongchau.com.vn) | 2026-11-07 | None | FPT tile and "FPT Retail" with royal-blue "TIÊM CHỦNG / LONG CHÂU" text, transparent background |
