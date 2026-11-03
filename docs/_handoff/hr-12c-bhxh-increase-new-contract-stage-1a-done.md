# hr-12c-bhxh-increase-new-contract — stage 1a done (T-1, AgentOS side)

> Spec `docs/specs/hr-12c-bhxh-increase-new-contract.html` · GitLab #1784 · branch
> `feat/1784-hr-12c-bhxh-increase-new-contract` · contract source aegis `17f0dbd`
> (`kong-routes/apis/lc-inside-hr/{tools.yaml,openapi.yaml}`, read only, aegis repo not touched).

## Files changed (this slice only)

| File | Change |
|---|---|
| `tools/mcp_mock/fixtures/lc-inside-hr.json` | + tool `getFirstContractEmployees` (name/description/inputSchema verbatim from tools.yaml + `additionalProperties: false`); 21-field output_schema; fixtures default + overrides `2026-10-01` / `2026-11-01` / `2026-12-01`; `_comment` line; `display_name` |
| `services/runtime/workforce_seed/packs/library-inside.json` | + skill `mcp_lc_inside_hr_get_first_contract_employees@1.0.0` (after the maternity one, same shape) |
| `docs/specs/_tools/dwf_catalog.py` | lc-inside-hr row: + `getFirstContractEmployees` (`L0 (PII)`), label `Inside — nghỉ việc, thai sản, ký HĐLĐ lần đầu`, comment `# hr-12c R-1 (aegis 17f0dbd)` |
| `services/tests/test_mcp_catalog_aegis.py` | tool appended to `LC_INSIDE_HR_TOOLS_LIST` (verbatim, checked equal to tools.yaml); the maternity contract test is now parametrized over maternity + first contract (`test_lc_inside_hr_answers_the_dated_contracts_field_for_field`) |
| `docs/integrations/mcp-tool-contracts.html`, `mcp-requirements.html`, `mcp-requirements.xlsx` | regenerated (`build_mcp_tool_contracts.py`, `build_mcp_requirements.py`) |

**Autonomous decision: server label.** The brief asked for "Inside — nhân viên nghỉ việc, nghỉ thai sản, ký HĐLĐ lần đầu" (60 chars).
`scripts/_pack_lint_labels.py::label_problem` caps end-user labels at 48 chars (GitLab #1661), and
`test_pack_lint_display_labels.py::test_catalog_labels_are_end_user_labels_and_notes_name_real_servers`
went red. Label used instead: **"Inside — nghỉ việc, thai sản, ký HĐLĐ lần đầu"** (45 chars), the same in the catalog and the
mock `display_name` (+ " (aegis lc-inside-hr)", as before). The fragments that carry
`display_name` (`wf_hr_bhxh_decrease*.json`, edited by another agent) still use the 60-char label and must be aligned.

## Contract shape (`EmployeeFirstContractDto`, aegis 17f0dbd)

Input `{fromDate, toDate}`: strings in YYYY-MM-DD, both required, nothing else allowed. Output `{totalEmployee ≥ 0, data[]}`. Every row has
exactly these 21 required keys (`additionalProperties: false`):

| Field | Mock schema |
|---|---|
| employeeCode | string, minLength 1 |
| employeeName | string |
| contractSignDate | `["string","null"]`, pattern `^[0-9]{2}/[0-9]{2}/[0-9]{4}$` (null allowed, "" not) |
| dateOfBirth | `["string","null"]`, pattern `^([0-9]{2}/[0-9]{2}/[0-9]{4})?$` ("" allowed) |
| boFoFlag | enum FO \| BO \| null |
| positionSalary | `["number","null"]`, minimum 0 |
| dualInsuranceFlag | `["boolean","null"]` |
| socialInsuranceCode, gender, idCardNumber, jobCode, jobName, shopOrganCode, shopOrganAddress, wardCode, regionCode, regionName, socialInsuranceRate, permanentAddress, permanentWard, phoneNumber1 | `["string","null"]` |

The output has no `shopOrganName`. effects `read`, L0, idempotency `none`, `fixture_by_argument: fromDate`.

## Fixture rows (synthetic, R-12)

Defaults for every row unless the table says otherwise: dateOfBirth `15/03/1998`, CCCD `CCCD-MOCK-<n>`,
sổ `BHXH-MOCK-<n>`, phone `SDT-MOCK-<n>`, jobCode `00992` (Bác Sĩ), shopOrganCode `SHOP-MOCK-<last 2>`,
shopOrganAddress `Số <nn> Đường Mock, Phường Mock, TP Mock` (BO rows: `Tầng 3 Toà Mock, Đường Mock, Quận Mock, TP Mock`),
wardCode `99902` (Vùng 2, KCB 99 / 99001), FO, region `RG-MOCK-01`, positionSalary `9000000`, rate `32PT`,
dualInsuranceFlag `false`, permanentAddress `Số <nn> Đường Mock, Phường Mock Hai, Tỉnh Mock`, permanentWard `99101`.

| fromDate key | Code | Sex | contractSignDate | Case it covers |
|---|---|---|---|---|
| 2026-10-01 | NV-MOCK-0411 | Nam | 01/10/2026 | start boundary; shopOrganAddress `Số 11 Đường Mock, Phường Hoà Bình, Cần Thơ` (Mapping-tỉnh phrase); **clean** |
| 2026-10-01 | NV-MOCK-0412 | Nữ | 31/10/2026 | end boundary; jobCode 00991 (Điều Dưỡng); dual **true**; permanentWard `09102` (leading 0); **clean** |
| 2026-10-01 | NV-MOCK-0413 | Nữ | 05/10/2026 | day ≠ month (catches a day/month swap); **BO**; **clean** |
| 2026-10-01 | NV-MOCK-0414 | Nam | 10/10/2026 | socialInsuranceCode `""`; dual **null**; wardCode 99901 (Vùng 1, no Mã nơi KCB); jobCode `JOB-MOCK-99` (not in the map, jobName "Chức Danh Mock Ngoài Bảng") |
| 2026-10-01 | NV-MOCK-0415 | Nữ | 15/10/2026 | socialInsuranceCode **null**; positionSalary **null**; wardCode 99903 (Vùng 3, KCB 99 / 99002); jobCode 00991; rate 05PT |
| 2026-10-01 | NV-MOCK-0416 | Nam | 20/10/2026 | idCardNumber **null** + dateOfBirth `""`; dual true |
| 2026-10-01 | NV-MOCK-0417 | Nữ | 12/10/2026 | wardCode `99999` (not in the map); permanentAddress `""` |
| 2026-10-01 | NV-MOCK-0418 | Nam | 25/10/2026 | wardCode `""`; permanentWard **null**; BO |
| 2026-10-01 | NV-MOCK-0419 | Nữ | 28/10/2026 | phoneNumber1 `""` |
| 2026-10-01 | NV-MOCK-0420 | Nam | **null** | contractSignDate null |
| 2026-11-01 | NV-MOCK-0431 | Nam | 01/11/2026 | next month, dual false; clean |
| 2026-12-01 | NV-MOCK-0441 | Nữ | 31/12/2026 | year end, BO, dual true, wardCode 99903; clean |
| default (any other fromDate) | NV-MOCK-0401 | Nữ | 15/10/2026 | one clean row (same rule as getMaternityLeaveEmployees: `fixtures.default` = 1 row) |

Stage 2 golden: the CCCD and phone placeholders are `*-MOCK-*` and cannot start with 0. The only value with a leading zero
is permanentWard `09102` on row 0412. If R-6 needs CCCD or phone values starting with 0, choose a PII-scan-safe shape at that stage.

## Tests (offline, `--noconftest`)

Exit gate (`test_mcp_catalog_aegis.py` + `test_hr_bhxh_decrease_pack.py` + `test_hr_bhxh_decrease_maternity_pack.py`):

- Clean copy = HEAD + only the 7 files above: `1 failed, 61 passed, 15 errors`. The 15 errors are the pre-existing PG-fixture tests.
  The failure is `test_hr_bhxh_decrease_pack.py::test_one_read_tool_and_nothing_is_submitted`.
  Its HEAD assertion `effects == {AEGIS_TOOL: "read", MATERNITY_TOOL: "read"}` lists every tool of the server, so a third tool breaks it by design.
- Shared worktree (other agents' in-progress edits included): `2 failed, 60 passed, 15 errors`.
  1. `test_the_h6_pack_carries_the_fragment_long_chau_only` expects `pack_version 1.2.0`.
  2. `test_one_read_tool_and_nothing_is_submitted` expects `allow_tools` to include `getFirstContractEmployees`.
  Both are expectations the other agent wrote; they pass once its stage-2 pack is regenerated. The `effects` line in that test already includes the new tool.
- All 6 `lc_inside_hr` tests pass, including `[getFirstContractEmployees-fields1]`.
- I ran the 68 test files that touch lc-inside-hr / mock / catalog / library on HEAD and on HEAD plus my 7 files and compared the FAILED lists.
  The only new failure is the `effects` assertion above. HEAD's list is the baseline: 20 failed, 109 errors (all PG fixtures or pre-existing).
  `test_mcp_tool_contracts_doc.py` and `test_mcp_requirements_doc.py` pass with the regenerated docs.

`test_mcp_catalog_aegis.py` is 800 LOC, exactly the test budget (no baseline row).

Docs diff: only the lc-inside-hr section changed (title, new `getFirstContractEmployees` section, maternity section anchor line),
plus the totals in the header and KPI (118 → 119 tools, 92 → 93 reads; requirements 109 → 110), the plan-date list and the appendix matrix.
The 6 stale sections from #1791 did not move: the generator's output matched the committed files exactly before my change.

`bash scripts/secret-scan.sh <the 6 text files>` → `BLOCK=0 WARN=0 INFO=0 CLEAN`.
