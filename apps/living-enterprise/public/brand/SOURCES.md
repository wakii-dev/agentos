# Brand logo sources

Source of the official files: supplied by the owner on 2026-11-09, from the company's website. Usage: internal only, identification
inside FPT Retail's own executive demo of its AgentOS platform (not public marketing, not a product of any other company).

The files are used as they are: no redraw, recolour or stretch. Consumers size by height and take the width from `aspect` in
`src/demo/brands.ts`. A crop only removes a file's own plain margin, or keeps the leaves alone (each is stated below). A logo with a white
background stands on a white plate wherever the ground is dark. Textures: the file's own pixels, mipmaps and anisotropy on.

| File | Size (px) | Source | Processing | What it shows | Where it shows |
|---|---|---|---|---|---|
| `fpt-retail-official.png` | 1177 × 367 | Owner's file 1, FPT Retail | None (byte-identical) | Three leaves (blue, orange, green) with no letters, "FPT Retail" in blue, ®, white ground | Everything that stands for the company: the company boards (default floor's meeting room, lobby's brand wall), the tower's crown, the header of the office's wall displays |
| `fpt-retail-leaves.png` | 612 × 367 | Crop of owner's file 1 | Cropped to the leaves and ® (x 0–612), no scaling. A small mark, with the name beside it in type | The leaves and ®, white ground | The app's header, on a small white plate, beside the chip "FPT Retail · TP. Hồ Chí Minh" |
| `longchau-pharmacy-official.png` | 1078 × 349 | Owner's file 2, Nhà thuốc Long Châu (2400 × 1260) | Navy margin cropped (x 124–2280, y 280–978; the artwork whole, with clear space), then halved. The navy is untouched; `LONG_CHAU_NAVY` is sampled from the file | Leaves, "FPT Retail" under them, "NHÀ THUỐC LONG CHÂU" in white, on brand navy | Tower's sign band; lobby's brand wall; Value Reveal for the Long Châu missions. Fills its plate |
| `longchau-vaccine-official.png` | 1200 × 630 | Owner's file 3, Tiêm chủng Long Châu | None (byte-identical) | Stacked: leaves + "FPT Retail", "TIÊM CHỦNG LONG CHÂU" in blue, pale teal gradient | Lobby's brand wall. Fills its plate |
| `fptshop-on-light.png` | 550 × 152 | https://cdn.frt.vn/cms/logo_a3088aea9f.png (frt.vn, FPT Retail's corporate site), fetched 2026-11-07 | None | Leaves with white letters F P T, "Shop.com.vn" in black, transparent ground | Tower's sign band; lobby's brand wall; Value Reveal for the FPT Shop mission. Always on a white plate |

`fptshop-on-light.png` is not the owner's file 4 itself (540 × 360, its artwork about 459 px wide): compared with it, it is the same logo
and sharper (550 px wide), so it stays, as the owner's decision allows.

Not updated here: the demo video `docs/guide/videos/living-enterprise-full-demo/` has its own copy of the earlier files in
`source/public/brand/` and was rendered with them.
