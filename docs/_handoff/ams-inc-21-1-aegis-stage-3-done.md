# ams-inc-21-1-aegis — Stage 3 done (T-2: library-ict-sales 1.3.0)

> Spec R-1 / R-8 / R-9 · reads `ams-inc-21-1-aegis-stage-2-done.md` · issue #2051. Template: SR-02.1 T-2 (1.2.0). Nothing committed.

## Files changed

| File | Change |
|---|---|
| `services/runtime/workforce_seed/packs/library-ict-sales.json` | `pack_version` 1.2.0 → **1.3.0**; one `_comment` line; 3 NEW definitions @1.0.0 APPENDED; the 5 published entries byte-identical (JSON prefix equal to `origin/ci`, checked) |
| `services/tests/test_ict_sales_library_defs.py` | pack pin 1.3.0; INC-21.1 section appended (13 tests: appended order, one aegis read each, contract trial ×3, cut field refused, select field-for-field, DTO types, no cut / personal field, golden records, wire + argument refusal ×3) — 531 LOC |
| `services/tests/test_ict_sr021_library_defs.py` | pin only: pack 1.3.0, SR-02.1 entries are `skills[2:5]` (was `[2:]`) — outside the spec file list, required by the append |

`packs/sync/manifest.json` unchanged — `library-ict-sales` is already listed.

## Definitions (all `published`, `fetch`, L0, credential `required`, `library_key mcp:<server>.<tool>`)

| skill_id | inputs → aegis args | outputs (= select keys) |
|---|---|---|
| `mcp_ict_boom_read_get_boom_status` | `shop_code` → `shopCode`, `item_code` → `itemCode` | `totalCount` number, `items` array |
| `mcp_ict_boom_read_get_shop_stock` | `shop_code` → `shopCode`, `item_code` → `itemCode` | `inventories` array |
| `mcp_ict_pim_category_read_get_product_categories` | `sku` → `sku` | `items` array |

Contract-trial signatures on the mock (first 16 hex): `7676265f4c44b183`, `dc4a6729ee10345d`, `9ee349a279224fc4`.

## Gate outputs

- `scripts/pack_lint.py packs/library-ict-sales.json` → `OK (0 finding(s))`.
- `scripts/check_pack_versions.py --base origin/ci packs/library-ict-sales.json` → rc 0.
- Offline `pytest test_ict_sales_library_defs.py test_ict_sr021_library_defs.py` → **52 passed**.
- `ruff check` → All checks passed.
