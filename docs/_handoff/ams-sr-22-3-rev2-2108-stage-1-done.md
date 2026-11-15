# ams-sr-22-3-rev2-2108 — Stage 1 / agent L done (T-8)

> Spec `docs/specs/ams-sr-22-3-aegis.html` bản sửa 2 (R-10, R-11, AD-12) · orchestrator `docs/_handoff/ams-sr-22-3-rev2-2108.md` · issue #2108.
> Worktree `tmp/wt-2108`, branch `feat/2108-ams-sr-22-3-aegis`. Nothing committed, pushed or stashed. W1 / W2 packs untouched.
> Template: T-1 (`docs/_handoff/ams-sr-22-3-aegis-stage-1-done.md`): `mcp_lc_rsa_order_invoice_read_get_order_invoice` + `lc-rsa-order-invoice-read.json` + `mcp-mock-lc-rsa-order-invoice-read`.
> Contract source: `connectors/aegis` branch `feat/lc-rsa-order-invoice-buyer-fields` (MR !223, not merged) — `kong-routes/apis/lc-rsa-ecom-api/tools.yaml` (tool `getOrderInvoiceBuyer`, `response.select`) + `openapi.yaml` (`InvoiceIntegrationResponse200`: every buyer field `type: string`), read 2026-11-15.
> Grep before writing: no buyer skill existed in any pack (only "not used" mentions in the 1.1.0 SR-22.3 tests / invoice fixture). New definition, no published entry edited.

## Files changed

| File | Change |
|---|---|
| `services/runtime/workforce_seed/packs/library-lc.json` | pack 1.3.0 → **1.4.0**. Text splice: 1 `_comment` line + 1 new entry at the end. The diff's only `-` lines are the version line and the last comment line (gained a comma). All 9 earlier contract-trial signatures unchanged (below). |
| `tools/mcp_mock/fixtures/lc-rsa-order-invoice-buyer-read.json` | **new** (synthetic) |
| `infra/eks/mcp-mocks.yaml` | Deployment + Service `mcp-mock-lc-rsa-order-invoice-buyer-read` = copy of the invoice-read pair (`mcp-transport: aegis`, `--server lc-rsa-order-invoice-buyer-read`); header list updated. 68 YAML documents. |
| `docs/specs/_tools/dwf_catalog.py` | 1 server row (tenant `long_chau`, R / `L0 (PII)`), on the same line as the lc-rsa-order-* rows ⇒ still **500 LOC**. Label "Long Châu — người mua trên HĐĐT của đơn hàng" (44 chars; `test_pack_lint_display_labels` caps labels at 48 — the longer "hoá đơn điện tử" form was 55 and went red). |
| `docs/specs/_tools/dwf_server_notes.py` | 1 note |
| `services/tests/test_lc_order_invoice_buyer_library_defs.py` | **new**, 10 tests, 217 LOC |
| `services/tests/test_lc_library_defs.py` | pins pack_version 1.4.0 (docstring names the new test) |
| `services/tests/test_lc_order_invoice_library_defs.py` | its "appended last + pack 1.3.0" test now finds the invoice entry by index (right after the 1.2.0 loyalty read); docstring "buyer … not used — OQ-7" → "its own PII-high server, AD-12". The version pin lives in the newest test. |
| `services/tests/test_mcp_mock_catalog.py`, `test_mcp_conformance_checker.py` | the aegis-shaped key sets include `lc-rsa-order-invoice-buyer-read` |
| `docs/integrations/mcp-tool-contracts.html` | **Outside the brief's list — required.** Regenerated with `python docs/integrations/_tools/build_mcp_tool_contracts.py` (it is built from the mock fixtures + catalog). Without it `test_mcp_tool_contracts_doc::test_build_is_deterministic_and_committed_file_is_current` went red (it is GREEN on clean origin/ci). The diff is only the new server section + counts. Stage 2: rerun the builder after any fixture/binding change. |

Not touched (stage 2): the W2 pack, `docs/specs/_tools/dwf-tool-bindings.json`, `docs/integrations/mcp-requirements.{html,xlsx}`, `test_lc_order_voucher_points_library_defs.py` (already index-based, stayed green).

## Skill (`1.0.0`, published, `fetch`, L0, credential `required`, `library_key mcp:lc-rsa-order-invoice-buyer-read.getOrderInvoiceBuyer`)

`mcp_lc_rsa_order_invoice_buyer_read_get_order_invoice_buyer`. Input `order_code`* (string) → aegis `orderCode` (path).

PII level: the library has no PII field. Like `mcp_lc_rsa_order_customer_read_get_order_customer`, it is said in the mission ("dữ liệu cá nhân mức cao: chỉ gọi khi cần người mua của đúng đơn đó, không đưa vào nội dung ticket") and in the catalog (`L0 (PII)`); the fixture field descriptions mark the PII ones. The test pins those phrases.

| # | output | type | aegis source | popup label (R-11) |
|---|---|---|---|---|
| 1 | orderCode | string | datas.orderCode (may be 24 digits) | — |
| 2 | custCode | string | datas.custCode | Mã KH xuất HĐ |
| 3 | taxCode | string | datas.taxCode | Mã số thuế |
| 4 | custBuy | string | datas.custBuy | Tên người mua hàng |
| 5 | custName | string | datas.custName | Tên đơn vị mua hàng |
| 6 | phone | string | datas.phone | Số điện thoại |
| 7 | email | string | datas.email | Email |
| 8 | address | string | datas.address | Địa chỉ |
| 9 | poCode | string | datas.poCode | Số PO/Hợp đồng |
| 10 | budgetUnitCode | string | datas.budgetUnitCode | Mã đơn vị quan hệ ngân sách |
| 11 | idNumber | string | datas.idNumber | Căn cước công dân |
| 12 | passportNumber | string | datas.passportNumber | Số hộ chiếu |

## Contract notes for Stage 2

- **Every output is optional**: `required: []`, every type `["string","null"]`; GJSON omits a missing key. A field may be absent, `null` or `""` — the form must render all three as "—" (fixture covers each: …2204 absent, …2203 null, …2202 "").
- **Unknown order / no permission = upstream 403 tool error** (…2209), no `x-agentos-absent-on`. Per R-10 a failed buyer read degrades (AD-11), never a conclusion.
- **No invoice field on this server** (test pinned): searchCode, numBill, symBill, form, paymentMethod come from `getOrderInvoice`; the popup (R-11) joins both reads by the path code.
- **AD-9**: …2201 answers `orderCode` = path code + "1" (24 digits), same as the invoice fixture. Match on the code you sent.
- **Fixture codes vs the invoice fixture**: same codes, but the buyer answers are NOT derived from the invoice state — invoice …2202 is the REDUCED answer (no official invoice) while buyer …2202 still answers a person buyer (as the brief asked). Real RSA would likely return few buyer keys for a reduced invoice; the workflow must not infer the invoice state from this server.
- **R-14**: buyer values must never reach `ticket_note` — the mission says so; stage 2 tests it.
- Pack `mcp_servers` base_url: `http://mcp-mock-lc-rsa-order-invoice-buyer-read.agentos.svc.cluster.local:8000/mcp/lc-rsa-order-invoice-buyer-read`.
- `verified_against` null; wire = aegis (no annotations / outputSchema / structured content).
- Stale wording outside this slice: `tools/mcp_mock/fixtures/lc-rsa-order-invoice-read.json` `_comment[1]` still says the buyer server is "NOT used by AgentOS (spec OQ-7)" — true for 1.1.0, superseded by AD-12. Left untouched (not in the file list; comment only, no contract effect) — stage 2 / review may update it.

## Fixture cases (synthetic)

Order code = `99001` + zero padding + case (23 digits). Names "Khách Mẫu …" / "Công ty Mẫu …", phones `090****2nn`, emails `mau22nn@example.com`, ids `KH-MOCK-*`, `MST-MOCK-*`, `CCCD-MOCK-*`, `HC-MOCK-*`, `PO-MOCK-*`, budget unit `1002nnn` (7 digits). No 9+ digit run outside the order codes (pinned by a test).

| Case | Answer |
|---|---|
| …2201 | **company buyer**, all 12 keys: custName "Công ty Mẫu Hai Hai Không Một" ≠ custBuy "Khách Mẫu Hai Hai Không Một"; orderCode 24 digits |
| …2202 | **person buyer**: custBuy == custName; poCode / budgetUnitCode / passportNumber = `""` |
| …2203 | **person buyer**: same three = `null` |
| …2204 | **sparse**: only orderCode, custCode, taxCode, custBuy, custName (rest absent) |
| …2205 | company buyer, every key |
| …2209 | **upstream 403 tool error** `OMS_ORDER_NOT_FOUND` |
| any other | default …2200: company buyer, every key (contract trial) |

## Gate outputs

- **ruff** on the 7 touched `.py` files: `All checks passed!`
- **Fixture**: `json.load` ok; `validate_fixture(expected_key="lc-rsa-order-invoice-buyer-read")` ok; every non-error canned answer validates against output_schema after `hub_view` + `contract_view`; default has every key (in the new test).
- **Contract trial, all 10 library-lc entries** — the 9 earlier signatures equal the T-1 handoff:

  | skill_id@version | signature (16) |
  |---|---|
  | mcp_lc_order_read_get_order_by_order_code@1.0.0 | deaf6d840051c322 |
  | mcp_lc_payment_read_get_payment_request@1.0.0 | 1891eda114c8d96c |
  | mcp_lc_payment_read_get_payment_history@1.0.0 | 01a7f06390fb6e07 |
  | mcp_lc_payment_read_get_payment_history@1.1.0 | fc716849e05998cc |
  | mcp_lc_rsa_order_read_get_order_history@1.0.0 | f362779e4f91fab2 |
  | mcp_lc_rsa_order_customer_read_get_order_customer@1.0.0 | 90acac214b5428d7 |
  | mcp_lc_voucher_read_get_voucher_by_series_code@1.0.0 | edaebd21b103056f |
  | mcp_lc_loyalty_point_read_get_point_transactions_by_phone@1.0.0 | c6d0cb3d88234c30 |
  | mcp_lc_rsa_order_invoice_read_get_order_invoice@1.0.0 | 61bdce7cc7839954 |
  | **mcp_lc_rsa_order_invoice_buyer_read_get_order_invoice_buyer@1.0.0** | **cab9a06069a10b03** |

- **pack_lint** (`scripts/pack_lint.py services/runtime/workforce_seed/packs/*.json --json`): branch 62 packs / 2 findings; clean origin/ci 62 / 2; **new findings: none**. `library-lc.json`: `ok: true, findings: []`. (rc 1 on both trees from the 2 pre-existing findings.)
- **`scripts/check_pack_versions.py --base origin/ci services/runtime/workforce_seed/packs/library-lc.json`**: rc 0.
- **secret scan** (`bash scripts/secret-scan.sh` on the 11 touched files incl. the new fixture, new test, regenerated html): `BLOCK=0 WARN=0 INFO=0 CLEAN`.
- **Offline pytest** (`/home/hungnt49/agentos/.venv/bin/python -m pytest --noconftest -o addopts=''`), new file + 32 related files (`test_lc_*`, `test_ict_sales_library_defs`, `test_dwf_library_defs`, `test_wl_orders_library_defs`, `test_mcp_mock_*`, `test_mcp_conformance_checker`, `test_mcp_catalog_aegis`, `test_kind_aegis_egress`, `test_mcp_requirements_doc`, `test_mcp_tool_contracts_doc`, `test_pack_sync_plan`, `test_dwf_pack_from_template`, `test_wf_readiness`, `test_dwf_pack_lint`, `test_pack_catalog_reseed`, `test_pack_lint_display_labels`, `test_ams_2077*`, `test_ams_2082*`):

  | Tree | Failed | Passed | Skipped | Errors |
  |---|---|---|---|---|
  | Branch | 11 | 1354 | 12 | 25 |
  | Clean origin/ci worktree (scratchpad, same files minus the new one; removed after) | 11 | 1344 | 12 | 25 |

  FAILED + ERROR lists **identical** (`diff` empty) ⇒ pre-existing: `test_dwf_pack_from_template` ×8, `test_mcp_requirements_doc::test_no_deferred_tool_is_asked_for`, `test_wl_orders_library_defs::test_every_family_row_is_answered_by_a_definition_on_its_server`, `test_lc_library_defs::test_every_canned_history_answer_carries_the_four_new_keys`; the 25 errors are PG fixtures. New file: **10 passed**.
- **EKS PG run: not run** (offline gates only, as the brief asked).

## Not verified

- The real CI answer through AgentOS (`verified_against` null); MR !223 not merged/delivered, server not granted to UC-AO-001 (stage 3).
- Whether a real reduced/preview invoice answer carries buyer keys (see contract note) — stage 2 must not depend on it.
- The 25 PG-fixture tests; the mock pod on EKS (applied by `install-all.sh` at stage 3).
