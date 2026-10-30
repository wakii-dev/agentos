# hr-12-bhxh-decrease-resigned — Stage 1 / agent B done (T-3)

> Spec: `docs/specs/hr-12-bhxh-decrease-resigned.html` R-1 · Harness component: **Tool** (registry + mock contract) · Not committed.

## Files changed
| File | Change |
|---|---|
| `docs/specs/_tools/dwf_catalog.py` | + `("list_resigned_employees", R, "L0 (PII)", "from_date, to_date …", "totalEmployee, data[{…}]")` in server `inside`, after `list_employee_changes`. |
| `services/runtime/workforce_seed/packs/library-inside.json` | + skill `mcp_inside_list_resigned_employees@1.0.0` (inserted after `mcp_inside_list_employee_changes`) + one `_comment` line. `pack_version` kept **1.1.0** (see Open issues). |
| `tools/mcp_mock/fixtures/inside.json` | + tool `list_resigned_employees` (before `list_leave_records`) + top-level `_comment_resigned`. |
| `docs/integrations/mcp-requirements.{xlsx,html}`, `docs/integrations/mcp-tool-contracts.html` | Regenerated. |

## Tool contract (`inside.list_resigned_employees`)
- Real upstream: `GET /api/inside/v2/employee-working-info/get-list-resigned-employees?FromDate=YYYY-MM-DD&ToDate=YYYY-MM-DD` (via aegis, ADR-0095 — not registered yet, T-9).
- `effects=read`, `delegation_level=L0`, `idempotency=none`, annotations read-only (same as siblings). No tenant-scope input (same as `list_employee_changes`).
- **Input** `{from_date: string(date), to_date: string(date)}` — both required, `additionalProperties:false`.
- **Output** (real shape, camelCase, `data` is an ARRAY): `{totalEmployee: int ≥0, data: [row]}`, both required, `additionalProperties:false`.
  Row: all 18 keys required; `employeeCode` (non-empty string), `employeeName` string, `lastDay` string `^dd/MM/yyyy$`;
  `dateOfBirth` string|null (`dd/MM/yyyy` or `""`); `socialInsuranceCode, gender, idCardNumber, jobCode, jobName, shopOrganCode, shopOrganName, shopOrganAddress, wardCode, regionCode, regionName, socialInsuranceRate` string|null;
  `boFoFlag` enum `FO|BO|null`; `positionSalary` number|null (≥0). No pattern on `socialInsuranceRate` on purpose (meaning is OQ-2).
- **Library skill** `mcp_inside_list_resigned_employees`: `skill_type=fetch`, `credential=required`, `delegation_level=L0`, parameters/inputs `from_date`, `to_date` (YYYY-MM-DD), op `call_list_resigned_employees` (`source=mcp`, `server=inside`, `tool=list_resigned_employees`, args `${from_date}`/`${to_date}`), **outputs `totalEmployee` (integer) + `data` (array)** — downstream table steps read `${s01.data}`; `totalEmployee` is there for a count check if stage 2 wants one. `provenance.library_key = mcp:inside.list_resigned_employees`.

## Mock fixture cases
Overrides keyed on **`from_date` only** (`fixture_by_argument` takes one input; `to_date` is validated but not matched).
All data SYNTHETIC: names `… Mock NN`, codes `NV-MOCK-02xx`, `BHXH-MOCK-02xx`, `CCCD-MOCK-02xx`, wards `999xx`, region `RG-MOCK-0x`.

| Key (`from_date`) | Kỳ | Rows |
|---|---|---|
| `default` | any other | 1 row `NV-MOCK-0221`, lastDay 15/10/2026, FO, Nữ |
| `2026-08-31` | 2026-09 (31/08–29/09) | 10 rows, below |
| `2026-09-30` | 2026-10 | `NV-MOCK-0231` lastDay **30/09/2026** (R-2 boundary "30/09 ⇒ kỳ 10") |
| `2026-12-31` | 2027-01 | `NV-MOCK-0232` lastDay **31/12/2026** (year boundary), BO, ward 99903 |

Kỳ 2026-09 rows (`NV-MOCK-0211…0220`):
| Code | Case |
|---|---|
| 0211 | Nam, FO, lastDay **31/08/2026** (month boundary), 32PT, jobName **Bác Sĩ** (in map), ward 99901 |
| 0212 | Nữ, FO, lastDay **29/09/2026**, jobName **Chức Danh Mock Ngoài Bảng** (not in map, OQ-9), ward 99902 |
| 0213 | Nữ, FO, rate **05PT** (the "0,5" placeholder) |
| 0214 | socialInsuranceCode **""** (thiếu sổ) |
| 0215 | Nữ, positionSalary **null** (thiếu lương) |
| 0216 | **BO**, wardCode **""**, shopOrganAddress "", region RG-MOCK-02 / Vùng Mock Miền Nam, shopOrgan = Phòng Mock Kế Toán (PB-MOCK-01) |
| 0217 | Nữ, **BO**, wardCode **99903** (BO ward) |
| 0218 | rate **99PT** (tỷ lệ lạ ⇒ row error) |
| 0219 | wardCode **99999** (meant to be absent from the synthetic ward table ⇒ không tra được mã vùng) |
| 0220 | Nữ, idCardNumber **null**, dateOfBirth **""** (thiếu CCCD + ngày sinh) |

All other rows: rate 32PT, jobName Bác Sĩ, dateOfBirth 15/03/1990, region RG-MOCK-01 / Vùng Mock Miền Bắc. `totalEmployee == len(data)` everywhere.
**For stage 2 / agent C:** the reference tables must line up with these keys — `hr_bhxh_ward_region` must contain 99901, 99902, 99903 and NOT 99999; `hr_bhxh_job_title_map` must contain "Bác Sĩ" and NOT "Chức Danh Mock Ngoài Bảng"; the rate table must decode 32PT and 05PT and NOT 99PT; `hr_bhxh_bo_workplace` keyed by shopOrganCode `PB-MOCK-01` and/or regionCode `RG-MOCK-02` / `RG-MOCK-01`.

## Commands run + output
- `pg_isready -h 127.0.0.1 -p 5433` → `no response` ⇒ **pytest under PG NOT run**.
- `python3 -c "tools.mcp_mock.validate_server(<every server>)"` → all ok; `resolve_output` returns 10 / 1 / 1 rows for the three windows.
- Contract trial (`services.runtime.skills.contract_trial.trial` on the mock, == `gate_signature`) for all 9 `library-inside` skills → all ok, incl. the new one.
- `python3 docs/integrations/_tools/build_mcp_requirements.py` → `{"systems": 39, "tools": 107, "reads": 81, …}` (baseline HEAD: 106/80).
- `python3 docs/integrations/_tools/build_mcp_tool_contracts.py` → `{"systems": 39, "tools": 116, …}` (baseline HEAD: 115). The tool appears in `mcp-requirements.*`. It does **not** yet appear in `mcp-tool-contracts.html` — that doc lists tools a worker-pack **step** calls (`_mcp_contracts_model.step_tools`), so it shows up once stage 2 adds the s01 step to `hr-h6-social-insurance.json`.
- `uv run --python 3.12 --with-requirements services/requirements.txt … pytest --noconftest` on `test_mcp_requirements_doc.py test_mcp_tool_contracts_doc.py test_mcp_mock_catalog.py test_s2a_library_defs.py test_wl_hr_library_defs.py test_workforce_seed_pack.py test_mcp_mock_contract.py` → **487 passed, 1 failed, 21 errors**. The 21 errors are PG fixtures (no conftest/PG). The 1 failure `test_mcp_mock_contract.py::test_schemas_are_byte_identical_between_mock_and_pack[lc-leave-request]` is **pre-existing** (reproduced red on a clean `HEAD` worktree; unrelated to inside).
- `uvx ruff check docs/specs/_tools/dwf_catalog.py` → All checks passed.
- `scripts/secret-scan.sh` on the 3 source files → CLEAN (BLOCK=0 WARN=0). No 9+-digit runs in `inside.json`.

## Open issues
1. **Stage 2 must regenerate both docs again** after adding `list_resigned_employees` to the hr-h6 pack (step + `allow_tools`), else `test_mcp_tool_contracts_doc.py` goes stale-red.
2. **Committed docs were already stale on `ci` HEAD** (regen on a clean HEAD worktree also changes all 3 files: last regen 2026-10-28, later commits changed inputs). So this regen diff also carries that catch-up, not only the new tool. Same output under Python 3.10 and 3.12 for `mcp-requirements.html` (md5 equal).
3. `library-inside` `pack_version` left at **1.1.0**: `test_wl_hr_library_defs.py::test_packs_are_ho_shared_and_extended_packs_bump_their_version` pins it to 1.1.0 and the seeder is idempotent per (skill, version, hash), so the new entry installs without a pack bump. If B wants a bump to 1.2.0, that test's `EXTENDED` must change too (not in this agent's files).
4. No test pins the new definition yet (S2a/WL tests parametrise fixed id lists). Stage 2/review: add `mcp_inside_list_resigned_employees` to a library-def test (e.g. trial + publish) — not in this agent's files.
5. CCCD in the fixture is `CCCD-MOCK-02xx`, not a 12-digit string: `test_mcp_mock_catalog.py::test_fixture_data_has_no_pii_shapes` (and `secret-scan.sh`) reject 9–19-digit runs. A golden/rule that checks CCCD length must not assume 12 digits on mock data.
6. `32PT` / `05PT` are placeholders; the real meaning of `"<n>PT"` is OQ-2.
7. Mock overrides match `from_date` only; a call with the right `from_date` and a different `to_date` gets the same rows.
