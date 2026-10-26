# digital-worker-factory — Wave L slice WL-orders (order & payment systems) — 2026-10-25

> Worktree `tmp/wt-factory-lib`, branch `feat/digital-worker-factory-lib` @ `5e5d95cb`. Nothing committed. No kind.
> Harness: **Tool** (14 one-tool library definitions, same T-0c shape) · **Validation** (each trialled on the MCP
> mock contract before `mark_tested`; dry runs proven non-mutating on the mock ledger) · **Governance** (the one
> write is L3 and sits right after an approval in the template; dry runs stay L0 reads).

## Definitions (all `1.0.0`, published, `ho_shared [fptshop, long_chau]`, credential required, no owner)
| id | pack (version) | server | kind / level | params (req; *opt*) | outputs | key |
|---|---|---|---|---|---|---|
| `mcp_rsa_get_voucher_state` | `library-rsa` 1.0.0 → **1.1.0** | rsa-ecom | fetch L0 | order_code | vouchers | `mcp:rsa.get_voucher_state` |
| `mcp_rsa_check_order_payment` | library-rsa | rsa-pharmacy | fetch L0 (dry run) | order_code | would_fail, error_message | `mcp:rsa.check_order_payment` |
| `mcp_rsa_check_return` | library-rsa | rsa-ict | fetch L0 (dry run) | order_code, lines[] | would_fail, error_message | `mcp:rsa.check_return` |
| `mcp_rsa_list_user_actions` | library-rsa | rsa-by-project | fetch L0 | order_code, from, to; *customer_code, username* | actions | `mcp:rsa.list_user_actions` |
| `mcp_rsa_list_bill_payments` | library-rsa | rsa-ecom | fetch L0 | phone, from, to | transactions | `mcp:rsa.list_bill_payments` |
| `mcp_rsa_get_shop` | library-rsa | rsa-vaccine | fetch L0 | shop_code | address, accounts | `mcp:rsa.get_shop` |
| `mcp_rsa_list_calls` | library-rsa | rsa-vaccine | fetch L0 | phone, from, to | calls | `mcp:rsa.list_calls` |
| `mcp_rsa_update_customer` | library-rsa | rsa-vaccine | **action L3**, `tool_call`, `run_step` | customer_code, changes{tcqg_code?, status?} | updated_fields, audit_ref | `mcp:rsa.update_customer` |
| `mcp_promotion_get_promotion` | `library-promotion` 1.0.0 → **1.1.0** | promotion | fetch L0 | promotion_code; *sku* | channels, input_conditions, output_conditions, valid_from, valid_to | `mcp:promotion.get_promotion` |
| `mcp_outbound_fsell_list_points_history` | `library-outbound-fsell` (**new**) | outbound-fsell | fetch L0 | order_code; *phone* | lines | `mcp:outbound-fsell.list_points_history` |
| `mcp_omni_search_comments` | `library-omni` (**new**) | omni | fetch L0 | omni_link, from, to; *post_url, conversation_id, keyword* | comments | `mcp:omni.search_comments` |
| `mcp_pos_get_order` | `library-pos` (**new**) | pos | fetch L0 | order_code | status, created_at, completed_at | `mcp:pos.get_order` |
| `mcp_pim_get_transaction` | `library-pim` (**new**) | pim | fetch L0 | order_code | type, amount, status, partner_ref | `mcp:pim.get_transaction` |
| `mcp_ar_get_deposit_refund` | `library-ar` (**new**) | ar | fetch L0 | order_code | ar_order_no, refund_status, amount | `mcp:ar.get_deposit_refund` |

T-0c entries of `library-rsa` (5) and `library-promotion` (1) unchanged; one `_comment` line added. Catalog
(`dwf_catalog.py`) and mock fixtures **unchanged** — every contract already matched.

## Steps now covered by this family (checked by in-memory regeneration of the generator)
| Worker | Rows newly mapped | Family steps total | Still "cần skill mới" (not this family) |
|---|---|---|---|
| **W2** order/payment | 6: INC-03.2#4.2, INC-10.1#2, INC-14.1#3, INC-15.1#3, INC-15.2#3, SR-02.1#1.2 → **0 new left** | 34 | — |
| **W4** channel check | 5: INC-02.1#6, INC-04.1#1, INC-04.2#1, INC-09.1#5, INC-18.1#2.1 | 12 | 9: `fetch:tra web/app fptshop` ×6, `fetch:tra facebook` ×2, `action:thực hiện` ×1 (browser/Cowork, no MCP) |
| **W5** vaccination | 4: SR-01.1#4, SR-01.2#4, SR-15.1#2.2, SR-16.1#1 | 16 | 2: `action:thực hiện` (SR-01.x#5, "ảnh chụp kết quả") |
| W3 (bonus, same servers) | 3: INC-12.1#1, INC-12.1#2, INC-19.1#2 → **0 new left** | 8 | — |

## Tests — `services/tests/test_wl_orders_library_defs.py` (321 LOC)
- PG :5434 under the mutex: **`25 passed in 11.40s`** (14 mock contracts · shape/keys · packs · dry runs write nothing ·
  only write = approved L3 · 3 drift refusals · pilot rows answered on the right server · update follows an approval ·
  regenerated drafts have 0 family TODO · install → maintainer CLI `trial` → `tested` → publish, 14 × 2 tenants, same
  `definition_hash`; `resolve_step` of the write (long_chau) + omni (fptshop), unbound optional slots omitted,
  unknown param refused).
- `pack_lint.py --json` on the 7 packs: 0 findings, rc 0. ruff clean. `secret-scan.sh` `BLOCK=0 WARN=0 INFO=0 CLEAN`.
- Neighbours (12 files: dwf library/s1 library/s2a/s2b library, pack_from_template, pack_lint, mcp_mock catalog+contract,
  s1c_route_support, seed CLI, workforce_seed_pack, pack schema): **`560 passed, 2 failed`** — both expected Wave L
  integration reds, see requests 1–2 (caused by new library packs of every WL slice, not a bug).
- **Red-on-revert:** packs reverted to HEAD + new packs removed → `test_every_family_row_is_answered…` and
  `test_regenerated_workers_need_no_new_definition…` **2 failed**; restored → 25 passed.

## Autonomous decisions
- **Dry runs (`check_order_payment`, `check_return`) are `fetch` L0**, as the tool contract says (effects read); the
  template calls them "Thực hiện" but nothing is executed. The real writes (`retry_order_payment`, `submit_return`,
  `push_tcqg_dose`) are NOT defined: no template row uses them with an approval.
- **anyOf tools:** the alternative the template rows use is required (promotion_code, order_code, omni_link, order_code
  for user actions); the others are optional (left out when unbound). Same convention as `get_voucher_status`.
- **Server per tool:** `rsa` is one key family; each definition targets the one server that serves the tool
  (`list_user_actions` → `rsa-by-project`, as the W2 draft asks).
- One pack per new server (`library-<server>`), like `library-ptt-notify`.

## Integration requests (orchestrator)
1. `services/tests/test_dwf_s1_library_defs.py::test_the_library_directory_is_t0c_plus_stage1` (exact set): add
   `WL_ORDERS_PACKS = ("library-ar", "library-omni", "library-outbound-fsell", "library-pim", "library-pos")` to the
   union (or turn it into ⊇ like `test_dwf_library_defs`, since every WL slice adds packs).
2. Regenerate drafts + mapping report (`scripts/pack_from_template.py --template ams=… --template hr=… --finish`) after
   all WL slices land; `test_checked_in_drafts_match_a_fresh_run` is red until then. Finished W3 pack: unchanged by my packs.
3. CI seeding: `library-rsa` 1.1.0, `library-promotion` 1.1.0, new `library-{outbound-fsell,omni,pos,pim,ar}` —
   seed `--owner-sub` → `maintainer_cli trial` → seed `--maintainer-sub`.

## Open questions / new debt
- **OQ** W4 `fetch:tra web/app fptshop` / `fetch:tra facebook` and `action:thực hiện` (W4/W5/W6) have no MCP server:
  browser (Cowork) or person step? Not this family.
- **P3** `get_promotion` by `sku` only (INC-02.1 reads the product page first) — the usage must bind `promotion_code`;
  if AMS needs SKU-only lookups, make `promotion_code` optional with a lint rule "one of".
- **P3** Generator marks anyOf-optional params neither TODO nor required — an author could leave all alternatives
  unbound; the server refuses at run (fail loud), but `pack_lint` could flag "anyOf unbound" earlier.

## Versions
No new dependency; Context7 not used (no library API) — `unverified`.
