# hr-07a-econtract-import-prep — Execution Prompt (Implementation Plan)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build `wf_hr_07a` (pack `hr-h5-labor-contract-review`, worker `wk_hr_h5`, tenant `long_chau`). HR uploads one 9-column Excel file per đợt. The workflow reads Inside once, checks each row, and returns 4 eContract import files, 1 PPX import file and 2 tables (Bị loại, Cảnh báo). Read only, no approval step.

**Architecture:**
- The workflow is a new hand-written fragment with 31 deterministic steps, built from existing library skills. It has no LLM step.
- Three generic increments carry it:
  - `dt_add_months` in a new `specs/expr_dates.py`;
  - `uploaded_table_intake@1.2.0`, which adds a composite key `unique_key_columns` and `max_rows`;
  - a finisher fix so a pack whose only deployed workflows are fragments still finishes.
- One new aegis tool contract, `lc-inside-hr.getEmployeeProfilesByCodes`, with its mock, library skill and catalog row.
- The UI is unchanged. HR uses the existing Portal run page, Ca làm, and Tím chat on Cowork.

**Tech Stack:** Python 3 (pandas, openpyxl, simpleeval, stdlib `calendar`), pack JSON, MCP mock (`tools/mcp_mock`), Playwright 1.60 (`services/ui-v2/e2e`), httpx E2E scripts, dev EKS (`eks-agentos-dev` / ns `agentos`).

**Spec:** `docs/specs/hr-07a-econtract-import-prep.html` (v9; B approved 2026-11-11 with `approve spec hr-07a-econtract-import-prep`). Executors read the spec and this plan. When the spec and this plan disagree, this plan's **Autonomous Decisions** win. They are written back into spec §Design in Stage 0.

- **Stages:** 0 … 5
- **Deliverables:** T-3a, T-3b, T-3c, T-4, T-5, T-6a, T-6b, T-6c, T-6d, T-7, T-8, T-9, T-10

---

## TASK
Implement the approved spec. Run the work as a DAG of sub-agents (rules §2). Each stage ends with an exit gate run by command, plus a handoff file `docs/_handoff/hr-07a-econtract-import-prep-stage-N-done.md`.

## WORKING DIR
- Repo: `/Users/macbook/orca/workspaces/agentos/HR-07`.
- Branch: `feat/1997-hr-07a-econtract-import-prep`, from `origin/ci` 9d9122a9. Issue: #1997. Jira: AIN-1513 (Sub-task of AIN-1372).

## CONTEXT
- Spec v9 is approved. The spec, the flow diagram (`docs/architecture/hr-07-labor-contract-flow.html`) and the BU report (`docs/architecture/hr-07a.html`) are untracked files on the branch.
- The precedent is HR-12c: fragment `packs/authoring/fragments/wf_hr_12c.json`, its tests in `services/tests/test_hr_bhxh_increase_pack.py`, and the handoffs `docs/_handoff/hr-12c-bhxh-increase-new-contract-stage-*-done.md`. Pack paths below are relative to `services/runtime/workforce_seed/`.
- Offline tests: `.venv/bin/python -m pytest --noconftest -o addopts='' <files> -q`.
- PG tests: `DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh <files> -n 4`.
- BU source copies contain real PII and stay outside the repo: `/tmp/hdld/v2/mapping.xlsx` and `/tmp/hdld/v2/guide.txt`. Read only header rows ("Tên dữ liệu", "Nguồn", column titles). **Never copy the "Mẫu" rows, the Chức danh values or the PPX sample rows.**
- External blockers. None of them blocks Stages 0–4:
  - T-0: real blank import files from BU.
  - T-1: the aegis tool.
  - A signs the RAI.
  - OQ-T15: the E2E account. It is needed only at T-9.

## QUYẾT ĐỊNH B (bắt buộc phản ánh)
- Long Châu only. Keep `wk_hr_h5`. Turn off `wf_hr_07` (`{"deploy": false}`). No approval step in GĐ1.
- Inside is called once for the whole đợt. An API error stops the run.
- The PPX file is built in the same run. Templates are stored inside the workflow, and a new layout needs dev work (OQ-T9).
- Two ways in. Both are Must:
  - Tím chat on Cowork (R-13);
  - the Portal run page (R-1).
- Results show in the Cowork card and on the Ca làm page (R-10).
- OQ-T13: `max_rows: 200`. Zero rows or more than 200 rows ⇒ refuse the whole file.
- OQ-T15: B supplies the account later, before T-9.
- OQ-T14: B has not answered. Default (Autonomous): keep the fptshop worker instance and check what fptshop sees on EKS at T-9.

## AUTONOMOUS DECISIONS (from plan research, 2026-11-11 — copy into spec §Design in Stage 0)
| # | Decision | Why (evidence) |
|---|---|---|
| AD-1 | **Finisher fix (generic):** `finish()` counts the included fragments before it raises `no workflow is deployed`. | `scripts/_pack_from_template_finish.py:350` raises before `INCLUDE.include` (~:358). hr-h5 already holds `wf_hr_06` back, so turning off `wf_hr_07` would leave `kept` empty and the finish fails. HR-12 never hit this because `wf_hr_08` stayed deployed. |
| AD-2 | **The composite key is a NEW optional input/param `unique_key_columns` (array, ≥2 names).** `unique_key` keeps its string type. Declaring both ⇒ fail loud. | `skills/versioning.py::infer_bump` treats changing the type of an existing input as a MAJOR bump, and `test_library_versions_no_major_bump.py` turns red. The merge params schema (`operation_kinds.schema.json:215`) is `additionalProperties: false` and `unique_key` is a string there. Spec R-15 wording ("unique_key nhận thêm danh sách") is met in spirit. |
| AD-3 | **The mock of `getEmployeeProfilesByCodes` answers `fixtures.default` only.** That answer holds every synthetic employee; there is no `fixture_by_argument`. A code missing from the default ⇒ the left join finds nothing ⇒ E-INSIDE. Mode `__forbidden__` covers the "API error ⇒ stop" golden case. | `tools/mcp_mock/answers.py:72-75` looks up `fixture_overrides.get(list)`, which raises TypeError on an array argument. `apply_filter` only supports substring/equals. |
| AD-4 | **The mock's name, description and input schema are the spec's PROPOSED contract** ("Hợp đồng nguồn đề nghị"). They are re-copied verbatim from aegis tools.yaml when T-1 ships. | The aegis tool does not exist yet. `test_mcp_catalog_aegis.py` pins a wire list only for tools aegis already serves. |
| AD-5 | **E-INSIDE uses `_join_status == "left_only"`** (first join). E-TEMPLATE "pair not found" uses `_join_status_3`. V4 "Chức danh not found" uses `_join_status_2`. These replace the spec's `employeeName == ""`. | The meaning is the same, but this is exact: an Inside row may carry an empty name. The join-status naming follows `hr-h9` `s12_keep`. |
| AD-6 | **The Cowork E2E checks results through `GET /runs/{id}/summary` and artifacts**, not a `run_result` frame. | The `/chat` confirm stream relays only `run_status` cards (`routes_chat_gateway.py::_confirm_stream`). The desktop builds the "Kết quả ca làm" card from the run summary (`apps/cowork/src/ui/RunResultTablesView.tsx` docstring). |
| AD-7 | **The cell-by-cell comparison runs in Python** (`hr_07a_cowork_e2e.py`, openpyxl), checked against the golden's expected `s10_*` records. Playwright checks the UI path: 6 stored inputs, upload, run, 2 named tables, 5 downloads with bytes > 0. | `services/ui-v2` has no xlsx library. |
| AD-8 | **`_run` in `test_hr_bhxh_decrease_pack.py` gains keyword-only `intakes` and `templates`.** The default behaviour does not change. This keeps one golden-intake path (DRY). | 07a has 3 intake steps reading 2 different file inputs, plus 5 templates. The file is at 772 LOC, under the 800 budget. |
| AD-9 | **Synthetic xlsx fixtures are built by a throwaway openpyxl script under `tmp/`** (not committed), as HR-12 did. Headers are copied verbatim from the BU sheets; values are synthetic. | Precedent: hr-12 handoffs say the fixtures were "hand-built with openpyxl". |
| AD-10 | **Salary text must match `^[0-9]+$` or `^[0-9]{1,3}([., ][0-9]{3})+$` (after trimming), otherwise E-FILE.** Only then are the separators stripped and `num()` applied. | Without it, "4.812.000,50" is silently read as 481200050 (Review Focus 2). |
| AD-11 | **Output filenames, in English kebab case (§13.1):** `hr07a-econtract-hdtv.xlsx`, `hr07a-econtract-hd12t.xlsx`, `hr07a-econtract-hd24t.xlsx`, `hr07a-econtract-hd24t-plbn.xlsx`, `hr07a-ppx-import.xlsx`. Synthetic template sheets are named `Import`, and the name is fragment data so T-0 can change it. | The real import files are not in yet (T-0). |
| AD-12 | **Saving the 6 stored inputs on EKS needs `workflow.edit` plus ownership** (`routes_workflow_templates.py:89`, `load_for_write`). Use the owner or an admin account; this joins OQ-T15. | — |

## Global Constraints
- **Commits:** do not commit in any stage. B tests, then T-10 commits with "#1997" and "AIN-1513" in the message. Push only when B asks.
- **Data:** synthetic data only in fixtures, mocks and goldens (R-17). Codes look like `NV-MOCK-07xx`; CCCD values like `CCCD-MOCK-07xx`; phones like `090****7xx`. No run of 9 or more digits.
- **Size budgets** (`scripts/lint-guardrails.sh::size_budget_for`): source ≤ 500 LOC, test ≤ 800, `expr_engine.py` ≤ 1010 (ratchet), `test_mcp_catalog_aegis.py` stays 800 (edit in place only).
- **Env access:** no `os.getenv` outside config modules. E2E scripts follow `intent_chat_e2e.py`, including the `# guardrail-ignore` comment on the env read.
- **Language:** user-facing copy in Vietnamese. Ids, paths, filenames and slugs in English ASCII kebab/snake (§13.1).
- **Immutability:**
  - Published skill versions are immutable. 1.1.0 of `uploaded_table_intake` stays byte-identical.
  - Library pack bump: `library-table` 1.19.0 → 1.20.0.
  - hr-h5 `pack_version` 1.0.0 → 1.1.0. `wf_hr_07a` version 1.0.0.
- **Shared Inside server block:** the `lc-inside-hr` block in the fragment copies hr-h6's block (`display_name` "Inside — nghỉ việc, thai sản, ký HĐLĐ lần đầu", transport aegis, `token_strategy` user, L0, `timeout_s` 30, the same `base_url`). Only `allow_tools` differs: `["getEmployeeProfilesByCodes"]`.
- **Copy rules:** labels ≤ 48 chars (`_pack_lint_labels`). Tenant `long_chau` only.

## Review Focus
1. **Codes typed as Excel numbers or with stray spaces.** For example, Mã loại HĐ `5` (number) or Mã mẫu `"HD12T "`. Expected behaviour: the row is refused, and the reason quotes the exact value ("Mã loại HĐ '5' không thuộc 7 mã…", "Mẫu 'HD12T ' …"). Nothing is silently matched. Tests in Task T-6a/T-6b, golden rows `r16`, `r17`.
2. **Salary text in an unexpected format.** "4.812.000,50" and "4,812,000.5" ⇒ E-FILE. "4.812.000", "4,812,000", "4812000" and the number 4812000 are all valid (AD-10). Golden rows `r09`, `r10`.
3. **Blank rows in the file.** A fully blank row, whether trailing or in the middle, carries no data. It is neither counted against `max_rows` nor listed as Bị loại. Partly blank rows stay E-FILE. Unit/e2e test in T-3b and golden row `r18`. If the Excel reader keeps fully blank rows, T-3b **stops and reports** before anything is patched.
4. **A long rejection reason.** A row that hits every error keeps its `ly_do_loi` under 500 characters (`CHAT_CELL_MAX_CHARS`), so the Cowork card still shows the Bị loại table. Asserted on golden row `r13`.
5. **Inside returns the same `employeeCode` twice.** Today `table_lookup` would double the HR row and produce two contracts, a silent-wrong. **This needs B to decide (OQ-T16, raised in the plan reply).** Until then, T-6b pins the current behaviour with a skipped test that states the expected fail-loud behaviour (`pytest.mark.skip(reason="OQ-T16")`). It is not hidden.

---

## FILE OWNERSHIP (conflict check: no two agents of one stage write the same file)
| Stage | Agent | Files it creates / modifies |
|---|---|---|
| 0 | orchestrator | the spec HTML (§Design Autonomous Decisions, Changelog) |
| 1 | A1 (T-3a) | create `services/runtime/specs/expr_dates.py`, `services/tests/test_expr_dates.py`; modify `services/runtime/specs/expr_engine.py`, `services/runtime/operations/_derive_dates.py` |
| 1 | A2 (T-3b) | modify `services/runtime/operations/_intake_checks.py`, `services/runtime/specs/schemas/operation_kinds.schema.json`, `packs/library-table.json`, `packs/trials/library-table.json`, `services/tests/test_uploaded_table_intake_sheet.py` |
| 1 | A3 (T-4) | modify `tools/mcp_mock/fixtures/lc-inside-hr.json`, `packs/library-inside.json`, `docs/specs/_tools/dwf_catalog.py`, `services/tests/test_mcp_catalog_aegis.py` (one line), `services/tests/test_hr_bhxh_decrease_pack.py` (only the `effects` dict of `test_one_read_tool_and_nothing_is_submitted`); create `services/tests/test_lc_inside_hr_profiles_contract.py`; regenerate `docs/integrations/mcp-requirements.{html,xlsx}`, `docs/integrations/mcp-tool-contracts.html` |
| 1 | A4 (T-3c) | modify `scripts/_pack_from_template_finish.py`, `services/tests/test_s1d_finish.py` |
| 1 | A5 (T-6a) | create `services/tests/fixtures/workflow_golden/files/hr07a-*.xlsx` (14 files, listed in T-6a) |
| 2 | B1 (T-5) | create `packs/authoring/fragments/wf_hr_07a.json`; modify `packs/authoring/hr-h5-labor-contract-review.json`; regenerate `packs/hr-h5-labor-contract-review.json`, then `docs/integrations/mcp-requirements.{html,xlsx}` and `docs/integrations/mcp-tool-contracts.html` (the generators read the worker packs) |
| 2 | B2 (T-7) | modify `docs/governance/rai/hr-h5-labor-contract-review.json` |
| 2 | B3 (T-6c) | create `services/tests/fixtures/packs/hr-h5-labor-contract-review-1.0.0.json` (= `git show HEAD:services/runtime/workforce_seed/packs/hr-h5-labor-contract-review.json`), `services/tests/_legacy_hr_h5_pack.py`; modify `services/tests/test_dwf_usage_token_strategy.py`, `docs/guide/digital-worker-team-test-guide.html` |
| 3 | C1 (T-6b) | create `services/tests/test_hr_07a_econtract_import_pack.py`, `services/tests/fixtures/workflow_golden/wf_hr_07a.jsonl`, `wf_hr_07a_broken.jsonl`; modify `services/tests/test_hr_bhxh_decrease_pack.py` (`_run` only, AD-8), `services/tests/test_s3_h5_pack.py`; delete `services/tests/test_s3_h5_golden.py`, `fixtures/workflow_golden/wf_hr_07{,_broken}.jsonl` |
| 3 | C2 (T-6d, blind) | modify `services/tests/fixtures/intent_golden/factory.jsonl` (append rows) |
| 3 | C3 (T-6e) | create `services/ui-v2/e2e/hr-07a-econtract-import.spec.ts`, `scripts/e2e/hr_07a_cowork_e2e.py`; modify `services/ui-v2/playwright.config.ts`, `scripts/e2e-local.sh` |
| 4 | reviewer | patches anywhere (sequential, single owner) |

Stage 1 has five parallel branches with disjoint files. `test_hr_bhxh_decrease_pack.py` is touched in Stage 1 (A3, one dict) and Stage 3 (C1, `_run`), so the two edits are sequential.

---

## STAGE 0 — orchestrator, before any agent runs
- [ ] Write AD-1 … AD-12 into spec §Design "Autonomous Decisions" (replacing "Chưa có.").
- [ ] Add a Changelog row: "Plan viết 2026-11-11; AD-1…AD-12; OQ-T16 (Inside trùng mã) chờ B".
- [ ] Add OQ-T16 to the spec's technical OQ table. Options: (a) a generic `table_lookup` option `reference_unique: true`, where a duplicate key in the reference ⇒ fail loud naming the key; (b) leave it to the Inside contract (one row per code). Proposal: (a).
- [ ] Exit gate:
  - `python3 /tmp/htmlcheck.py docs/specs/hr-07a-econtract-import-prep.html` reports 0 errors;
  - `bash scripts/secret-scan.sh docs/specs/hr-07a-econtract-import-prep.html docs/_handoff/hr-07a-econtract-import-prep.md` prints CLEAN.

---

## STAGE 1 — generic increments + fixtures (5 parallel agents) — Reads: this file

### Task T-3a: `dt_add_months` (R-14)

**Files:**
- Create: `services/runtime/specs/expr_dates.py`
- Create: `services/tests/test_expr_dates.py`
- Modify: `services/runtime/specs/expr_engine.py`:
  - move `_dt_add_days` / `_dt_add` (333-356);
  - in `SAFE_FUNCTIONS` (~532-533), `_CALL_SHAPES` (~568-569) and `SAFE_FUNCTION_DOCS` (~722-729), spread `**DATE_FUNCTIONS`, `**DATE_CALL_SHAPES` and `**DATE_VOCAB` on existing lines.
- Modify: `services/runtime/operations/_derive_dates.py:54-63`, adding `"dt_add_months": _ONE` to `_MOMENT_ARGS`.

**Interfaces:**
- Produces: the expression function `dt_add_months(value, months)`. T-5 uses it in s06a: `dt_add_days(dt_add_months(ngay_bat_dau, n), -1)`.
- Module `expr_dates` exports `DATE_FUNCTIONS`, `DATE_CALL_SHAPES` and `DATE_VOCAB`, the same pattern as `expr_rows.py`. It holds `_dt_add_days`, `_dt_add` and `_dt_add_months`, plus their shapes `_C(2,2)`, `_C(1,5, allowed_keywords=(days,hours,minutes,seconds))`, `_C(2,2)` and their `VocabEntry` values. The existing vi/en text for `dt_add_days` / `dt_add` is moved verbatim.

- [ ] **Step 1: Write the failing tests** in `services/tests/test_expr_dates.py`:
```python
from datetime import datetime
import pandas as pd, pytest
from services.runtime.specs.expr_engine import ExprEngine, ExprSyntaxError, check_expr
E = ExprEngine()
def ev(expr, **ctx): return E.evaluate(expr, ctx)

@pytest.mark.parametrize(("start", "n", "want"), [
    (datetime(2027, 1, 31), 1, datetime(2027, 2, 28)),      # clamp to month end
    (datetime(2028, 1, 31), 1, datetime(2028, 2, 29)),      # leap February
    (datetime(2028, 2, 29), 12, datetime(2029, 2, 28)),     # 29/02 + 12 (OQ-B8)
    (datetime(2026, 3, 31), -1, datetime(2026, 2, 28)),     # negative
    (datetime(2026, 11, 14), 12, datetime(2027, 11, 14)),
])
def test_add_months_clamps_to_the_target_month_end(start, n, want):
    assert ev("dt_add_months(d, n)", d=start, n=n) == want

@pytest.mark.parametrize(("start", "n", "end"), [            # spec R-7 golden values
    (datetime(2026, 11, 14), 12, datetime(2027, 11, 13)),
    (datetime(2026, 11, 15), 24, datetime(2028, 11, 14)),
    (datetime(2027, 3, 1), 12, datetime(2028, 2, 29)),
])
def test_contract_end_is_months_later_minus_one_day(start, n, end):
    assert ev("dt_add_days(dt_add_months(d, n), -1)", d=start, n=n) == end

def test_null_moment_and_null_months_give_null():
    assert ev("dt_add_months(null, 12)") is None
    assert ev("dt_add_months(d, null)", d=datetime(2026, 1, 1)) is None

def test_integral_float_months_work_and_a_timestamp_stays_a_timestamp():
    got = ev("dt_add_months(d, 12.0)", d=pd.Timestamp("2026-11-14"))
    assert isinstance(got, pd.Timestamp) and got == pd.Timestamp("2027-11-14")

@pytest.mark.parametrize("months", ["1.5", "'12'", "true"])
def test_a_non_whole_number_of_months_fails_loud(months):
    with pytest.raises(ExprSyntaxError):
        ev(f"dt_add_months(d, {months})", d=datetime(2026, 1, 1))

def test_wrong_arity_is_refused_at_save_time():
    with pytest.raises(ExprSyntaxError):
        check_expr("dt_add_months(d)", strict_vocabulary=True)
    check_expr("dt_add_months(d, 12)", strict_vocabulary=True)
```
- [ ] **Step 2: Run the tests and see them fail.**
  - Run: `.venv/bin/python -m pytest --noconftest -o addopts='' services/tests/test_expr_dates.py -q`
  - Expected: FAIL with an unknown name `dt_add_months` (ExprSecurityError).
- [ ] **Step 3: Implement `_dt_add_months(value: Any, months: Any) -> Any`** in `expr_dates.py`:
  - `moment = coerce_scalar(value)`; if moment is None or months is None, return None.
  - A `bool`, a non-integral float or anything that is not int/float ⇒ raise `ExprSyntaxError("dt_add_months needs a whole number of months")`. Get the class via `expr_text._expr_errors()`.
  - Compute the target year/month. `day = min(moment.day, calendar.monthrange(y, m)[1])`. Return `moment.replace(year=y, month=m, day=day)`.
  - Vocab vi: "Dời một thời điểm đi số tháng (âm hoặc dương); ngày vượt cuối tháng đích lấy ngày cuối tháng; null → null." en: "Shift a moment by whole months (may be negative); a day past the target month's end becomes its last day; null → null." Example: `dt_add_months(col['Ngày'], 12)`.
  - Then move the two existing helpers, and wire the engine with `**` spreads.
- [ ] **Step 4: Run the tests and see them pass.**
  - Run: `.venv/bin/python -m pytest --noconftest -o addopts='' services/tests/test_expr_dates.py services/tests/test_s1e_derive_dates.py services/tests/test_safe_expression_vocabulary.py -q`
  - Expected: all pass. `test_signature_table_covers_every_dt_primitive` must pass, which needs the `_MOMENT_ARGS` row.
- [ ] **Step 5: Size gate.** `wc -l services/runtime/specs/expr_engine.py` ≤ 1010 and `wc -l services/runtime/specs/expr_dates.py` ≤ 500.

### Task T-3b: `uploaded_table_intake@1.2.0` — `unique_key_columns` + `max_rows` (R-15, OQ-T13)

**Files:**
- Modify: `services/runtime/operations/_intake_checks.py`:
  - `KEYS` += `"unique_key_columns", "max_rows"`;
  - new checks in `apply`;
  - module docstring bullets.
- Modify: `services/runtime/specs/schemas/operation_kinds.schema.json`, merge params (~211-215). Add:
  - `"unique_key_columns": {"type":"array","minItems":2,"uniqueItems":true,"items":{"$ref":"#/$defs/fieldName"}}`;
  - `"max_rows": {"type":"integer","minimum":1}`.
- Modify: `packs/library-table.json`:
  - append `uploaded_table_intake@1.2.0` right after 1.1.0;
  - `pack_version` "1.20.0";
  - a `_comment` line "1.20.0 (spec hr-07a-econtract-import-prep R-15, OQ-T13): uploaded_table_intake@1.2.0 = 1.1.0 + OPTIONAL `unique_key_columns` (≥2 columns, the pair must be unique) and `max_rows` (0 rows or more ⇒ stop naming the count). No library key; 1.0.0/1.1.0 unchanged."
- Modify: `packs/trials/library-table.json`. Add a 1.2.0 case: copy the 1.1.0 case and add `unique_key_columns` on two columns plus `max_rows: 5`.
- Test: `services/tests/test_uploaded_table_intake_sheet.py`, next to the existing `_intake_checks` unit tests (136-170).

**Interfaces:**
- Produces, for T-5: usage params of `uploaded_table_intake@1.2.0`: `sheet`, `required_columns`, `text_columns`, `unique_key` (str) OR `unique_key_columns` (list ≥2), and `max_rows` (int ≥1). The output is `rows`.
- The skill entry for 1.2.0 is 1.1.0's entry with:
  - `parameters` += `{name:"unique_key_columns", description:"Các cột cùng làm khoá không trùng (từ 2 cột); trùng cặp ⇒ dừng, nêu cặp", required:false}` and `{name:"max_rows", description:"Số dòng tối đa của bảng; 0 dòng hoặc vượt ⇒ dừng, nêu số dòng", required:false}`;
  - `spec.inputs` += `{name:"unique_key_columns", type:"array", source:"const", required:false, …}` and `{name:"max_rows", type:"integer", source:"const", required:false, …}`;
  - op params += `"unique_key_columns": "${unique_key_columns}"`, `"max_rows": "${max_rows}"`;
  - mission and op description updated;
  - one more acceptance criterion `{id:"row_count_within_limit", kind:"invariant", expect:"0 dòng hoặc quá max_rows dòng thì dừng, nêu số dòng."}`;
  - no `provenance`.

- [ ] **Step 1: Write the failing tests** (`_intake_checks.apply(pd.DataFrame(...), {...})`):
```python
def test_a_two_column_key_stops_on_a_duplicate_pair_naming_it():
    frame = pd.DataFrame({"Mã": ["0008", "0008", "0005"], "Mẫu": ["HD24T", "HD24T", "HD12T"]})
    with pytest.raises(OperationError, match=r"Mã = '0008' / Mẫu = 'HD24T'.*bị trùng"):
        _intake_checks.apply(frame, {"unique_key_columns": ["Mã", "Mẫu"]})

def test_a_two_column_key_accepts_the_same_code_with_another_template():
    frame = pd.DataFrame({"Mã": ["0008", "0008"], "Mẫu": ["HD24T", "HD24T_PLBN"]})
    assert len(_intake_checks.apply(frame, {"unique_key_columns": ["Mã", "Mẫu"]})) == 2

def test_a_row_with_a_blank_key_cell_is_not_a_key():
    frame = pd.DataFrame({"Mã": ["0012", "0012"], "Mẫu": [None, ""]})
    assert len(_intake_checks.apply(frame, {"unique_key_columns": ["Mã", "Mẫu"]})) == 2

@pytest.mark.parametrize("bad", [["Mã"], "Mã", ["Mã", "Mã"], []])
def test_unique_key_columns_needs_two_distinct_names(bad):
    with pytest.raises(OperationError, match="unique_key_columns"):
        _intake_checks.apply(pd.DataFrame({"Mã": ["1"]}), {"unique_key_columns": bad})

def test_unique_key_and_unique_key_columns_are_exclusive():
    with pytest.raises(OperationError, match="chỉ khai một"):
        _intake_checks.apply(pd.DataFrame({"a": ["1"], "b": ["2"]}),
                             {"unique_key": "a", "unique_key_columns": ["a", "b"]})

@pytest.mark.parametrize(("rows", "ok"), [(0, False), (1, True), (200, True), (201, False)])
def test_max_rows_bounds_the_table(rows, ok):
    frame = pd.DataFrame({"Mã NV": [f"NV-{i}" for i in range(rows)]})
    if ok:
        assert len(_intake_checks.apply(frame, {"max_rows": 200})) == rows
    else:
        with pytest.raises(OperationError, match=rf"có {rows} dòng|không có dòng"):
            _intake_checks.apply(frame, {"max_rows": 200})

@pytest.mark.parametrize("bad", [0, -1, True, "200", 2.5])
def test_max_rows_must_be_a_positive_integer(bad):
    with pytest.raises(OperationError, match="max_rows"):
        _intake_checks.apply(pd.DataFrame({"a": ["1"]}), {"max_rows": bad})
```
  Also add an end-to-end case using the existing `upload` fixture and `run()`. A workbook with rows [data, fully blank, data, blank, blank, blank], read with `max_rows: 2`, ⇒ passes with exactly 2 rows (Review Focus 3). If `run()` turns out to count blank rows, **stop and report** before changing any reader. Do not patch around it.
- [ ] **Step 2: Run the tests and see them fail.** Run `.venv/bin/python -m pytest --noconftest -o addopts='' services/tests/test_uploaded_table_intake_sheet.py -q`. The new tests fail.
- [ ] **Step 3: Implement.**
  - Message for a duplicate pair: `f"{_where(params)}: cặp giá trị ({' / '.join(f\"{c} = '{v}'\" for c, v in pair)}) của khoá bị trùng — mỗi cặp chỉ được có một dòng"`.
  - Message for rows out of range: `f"{_where(params)} có {n} dòng, quá {limit} dòng một lần chạy"`; for an empty table: `f"{_where(params)}: không có dòng dữ liệu nào"`.
  - Messages for bad params: "merge 'unique_key_columns' phải là danh sách từ 2 tên cột khác nhau"; "merge chỉ khai một trong 'unique_key' hoặc 'unique_key_columns'"; "merge 'max_rows' phải là số nguyên ≥ 1".
  - Count rows on the frame `apply` receives. Text coercion happens first.
- [ ] **Step 4: Run the tests and see them pass.**
  - Run: `.venv/bin/python -m pytest --noconftest -o addopts='' services/tests/test_uploaded_table_intake_sheet.py services/tests/test_library_versions_no_major_bump.py services/tests/test_s2a_library_defs.py services/tests/test_library_packs_trial_green.py -q`
  - Expected: all pass. `form_upload:file` still resolves to 1.0.0.

### Task T-3c: finisher counts fragments (AD-1)

**Files:**
- Modify: `scripts/_pack_from_template_finish.py:350-360`. Move the `if not kept` check after `INCLUDE.include(...)`, so it reads `if not pack["workflows"]: raise FinishError(f"{stem}: no workflow is deployed")`.
- Test: `services/tests/test_s1d_finish.py`, next to `test_deploy_false_drops_the_workflow_its_label_its_tools_and_narrows_tenants` (252).

- [ ] **Step 1: Write the failing tests.** Copy the fixtures used by the neighbouring tests (`library`, `tmp_path` fragment dir).
  - `test_a_pack_whose_draft_workflows_are_all_held_finishes_with_its_fragments`: the overlay sets every draft workflow `deploy:false` and `include_workflows: [<one fragment>]` ⇒ the finished pack has exactly that workflow, its intent label, its servers, and the narrowed tenants.
  - `test_no_draft_workflow_and_no_fragment_is_still_refused`: ⇒ `FinishError` matching `no workflow is deployed`.
- [ ] **Step 2: Run.** `.venv/bin/python -m pytest --noconftest -o addopts='' services/tests/test_s1d_finish.py -q`. The first new test fails.
- [ ] **Step 3: Implement** the move. Keep `pack["workflows"] = kept` and the intent-label and server recomputation where they are.
- [ ] **Step 4: Run** the same command. Everything passes. Then `wc -l scripts/_pack_from_template_finish.py` ≤ 500.

### Task T-4: aegis tool contract `getEmployeeProfilesByCodes` (R-3, AD-3, AD-4)

**Files:**
- Modify: `tools/mcp_mock/fixtures/lc-inside-hr.json`:
  - append a tool entry after `getCoreEmployeesByShopChange`;
  - add one `_comment` line;
  - keep `display_name` unchanged.
- Modify: `packs/library-inside.json`. Add the skill `mcp_lc_inside_hr_get_employee_profiles_by_codes@1.0.0` after `…get_first_contract_employees` (314-393), with the same shape.
- Modify: `docs/specs/_tools/dwf_catalog.py:307-313`. In the lc-inside-hr row add `("getEmployeeProfilesByCodes", R, "L0 (PII)", "employeeCodes[1..200]", "totalEmployee, data[{19 trường UC-03}]"),  # hr-07a R-3 (đề nghị, chờ aegis T-1)`.
- Modify: `services/tests/test_mcp_catalog_aegis.py:698`. Add `"getEmployeeProfilesByCodes"` to the set. This is the only edit; the file stays at 800 LOC.
- Modify: `services/tests/test_hr_bhxh_decrease_pack.py`. In `test_one_read_tool_and_nothing_is_submitted` (~242), the `effects` dict gets `"getEmployeeProfilesByCodes": "read"`. `allow_tools` of hr-h6 is unchanged.
- Create: `services/tests/test_lc_inside_hr_profiles_contract.py`.
- Regenerate:
  - `.venv/bin/python docs/integrations/_tools/build_mcp_requirements.py`
  - `.venv/bin/python docs/integrations/_tools/build_mcp_tool_contracts.py`

**Interfaces:**
- Tool input: `{"employeeCodes": {"type":"array","items":{"type":"string","minLength":1},"minItems":1,"maxItems":200}}`, required, `additionalProperties:false`.
- Output: `{totalEmployee:int≥0, data:[row]}`. Each row has exactly the 19 required keys, with `additionalProperties:false`:
  - `employeeCode`: string, minLength 1;
  - `employeeName`: string;
  - the dates `longChauStartDate`, `currentContractEndDate`, `dateOfBirth`, `idCardIssueDate`: `["string","null"]` with pattern `^([0-9]{2}/[0-9]{2}/[0-9]{4})?$`;
  - `hasTwoConsecutiveFixedTermContracts`: `["boolean","null"]`;
  - every other field: `["string","null"]`.
- Tool metadata: `effects` read, L0, `idempotency` none. Fixtures: `default` (below) and `__forbidden__` (the same 403 `$tool_error` as `getFirstContractEmployees`). No `fixture_by_argument`.
- Library skill:
  - parameter `employee_codes` (required, "Danh sách mã nhân viên của đợt (tối đa 200)");
  - input `{name:"employee_codes", type:"array", required:true}`;
  - outputs `totalEmployee` (integer), `data` (array);
  - op `call_get_employee_profiles_by_codes` with `arguments {"employeeCodes":"${employee_codes}"}`;
  - `provenance.library_key` `"mcp:lc-inside-hr.getEmployeeProfilesByCodes"`;
  - `credential` required, L0.
- T-5 calls it as `skill_ref {mcp_lc_inside_hr_get_employee_profiles_by_codes, 1.0.0}`, `params {"employee_codes": "${s02f_with_code.unmatched.*.ma_nv}"}`.

**`fixtures.default.data`** (synthetic, `totalEmployee` 17). Every row has every field. The defaults below apply unless the table changes them:
- `employeeName`: "Nhân Viên Mock <nn>";
- `longChauStartDate`: "01/06/2026";
- `currentContract`: "0018";
- `currentContractEndDate`: "31/07/2026";
- `dateOfBirth`: "15/03/1998"; `placeOfBirth`: "Tỉnh Mock"; `gender`: "Nữ";
- `idCardAddress`: "Số <nn> Đường Mock, Phường Mock, Tỉnh Mock"; `idCardNumber`: "CCCD-MOCK-07<nn>"; `idCardIssueDate`: "01/01/2021"; `idCardIssuePlace`: "Cục CS QLHC về TTXH";
- `phoneNumber1`: "090****7<nn>"; `fptEmail`: "nv.mock07<nn>@example.com";
- `jobCode`: "JD-MOCK-01"; `fptLevel`: "21N";
- `hasTwoConsecutiveFixedTermContracts`: false;
- `ppxCode`: "PPX-MOCK-07<nn>"; `employeeRecordNumber`: "1".

| Code | Differs from the defaults | Used by golden row |
|---|---|---|
| NV-MOCK-0701 | longChauStartDate 03/11/2026, currentContract null, currentContractEndDate null, employeeRecordNumber "0" | r01 HDTV 0018 |
| NV-MOCK-0702 | currentContractEndDate 13/11/2026 | r02 HD12T 0005 |
| NV-MOCK-0703 | currentContractEndDate 14/11/2026 | r03 HD24T 0006 |
| NV-MOCK-0704 | currentContractEndDate 14/11/2026 | r04 HD24T 0008 (không thời hạn) |
| NV-MOCK-0705 | currentContractEndDate 30/11/2026, jobCode JD-MOCK-02 (Khối BO, level M), fptLevel "32M" | r05 HD24T_PLBN 0008 |
| NV-MOCK-0706 | currentContractEndDate 28/02/2027 | r06 HD12T 0005 (năm nhuận) |
| NV-MOCK-0707 | hasTwoConsecutiveFixedTermContracts true | r07 V2 (0005) |
| NV-MOCK-0708 | idCardNumber "" | r08 V1 |
| NV-MOCK-0709 | jobCode JD-MOCK-99 (not in Chức danh) | r11 V4 |
| NV-MOCK-0710 | fptLevel "ABC" | r12 V5 |
| NV-MOCK-0711 | employeeName "Nhân Viên Mock Khác Tên" | r14 W-NAME |
| NV-MOCK-0712 | ppxCode null | r15 E-PPX-DATA |
| NV-MOCK-0713 | currentContractEndDate 14/11/2026 | r16 (code typed as a number) |
| NV-MOCK-0714 | longChauStartDate "", currentContractEndDate "", idCardNumber "", fptLevel "x" | r13 many errors |
| NV-MOCK-0715 | currentContractEndDate 14/11/2026 | r17 (template with a trailing space) |
| NV-MOCK-0716 | currentContractEndDate 14/11/2026 | r09 (salary with a decimal part) |
| NV-MOCK-0717 | currentContractEndDate 14/11/2026, jobCode JD-MOCK-02, fptLevel "32M" | r19 (0006 + HD24T_PLBN) |

- [ ] **Step 1: Write the failing tests** in `test_lc_inside_hr_profiles_contract.py`, modelled on `test_lc_inside_hr_answers_the_dated_contracts_field_for_field` (739):
  - `test_the_tool_is_read_l0_with_the_19_uc03_fields`: effects, level, idempotency; `required` == the 19 names; no `fixture_by_argument`.
  - `test_the_default_answer_is_valid_and_counts_its_rows`: `jsonschema.validate(resolve_output("lc-inside-hr", TOOL, {"employeeCodes": ["NV-MOCK-0701"]}), output_schema)`; `totalEmployee == len(data) == 17`.
  - `test_the_mock_refuses_an_empty_a_too_long_or_a_misspelt_list`: `[]`, 201 codes, `{"employee_codes": [...]}` ⇒ `jsonschema.ValidationError` from `validate_arguments`; 200 codes ⇒ accepted.
  - `test_the_forbidden_mode_is_the_403_tool_error`.
  - `test_the_library_skill_wraps_exactly_this_tool`: `load_pack("library-inside")` entry, arguments, `trial(mock, entry) == gate_signature(entry["spec"])` (as `test_hr_bhxh_increase_pack.py:127`).
  - `test_no_fixture_value_looks_like_personal_data`: no `\d{9,}` in the fixture entry JSON.
- [ ] **Step 2: Run them and see them fail.** `.venv/bin/python -m pytest --noconftest -o addopts='' services/tests/test_lc_inside_hr_profiles_contract.py -q`
- [ ] **Step 3: Implement** the fixture entry, the library skill and the catalog row, then regenerate the docs. The tool `description` (proposed, VN): "Trả hồ sơ nhân viên Long Châu theo danh sách mã nhân viên (tối đa 200 mã một lần): ngày vào Long Châu, hợp đồng hiện tại và ngày hết hạn, ngày và nơi sinh, giới tính, CCCD (địa chỉ, số, ngày và nơi cấp), số điện thoại, email FPT, mã chức danh, level FPT, cờ đã có 2 HĐ xác định thời hạn liên tiếp, mã PeopleX và số hồ sơ nhân sự. Mã không có trên Inside thì không có dòng. Dữ liệu cá nhân nhạy cảm: chỉ đưa vào câu trả lời đúng trường người dùng hỏi."
- [ ] **Step 4: Run.**
  - Command: `.venv/bin/python -m pytest --noconftest -o addopts='' services/tests/test_lc_inside_hr_profiles_contract.py services/tests/test_mcp_catalog_aegis.py services/tests/test_mcp_mock_contract.py services/tests/test_mcp_tool_contracts_doc.py services/tests/test_mcp_requirements_doc.py services/tests/test_hr_bhxh_decrease_pack.py services/tests/test_pack_lint_display_labels.py -q`
  - Expected: no FAILED other than the baseline. Compare the FAILED list against a clean HEAD worktree (`git worktree add --detach tmp/wt-head HEAD`), as the 12c stage-1a handoff did. PG-fixture errors are expected under `--noconftest`.

### Task T-6a: synthetic fixtures (R-17, AD-9, AD-11)

**Files.** Create in `services/tests/fixtures/workflow_golden/files/`. Build them with a throwaway openpyxl script under `tmp/` (not committed):

| File | Content |
|---|---|
| `hr07a-contract-list-synthetic.xlsx` | Sheet "Danh sách ký". Header row = the 9 columns verbatim: `Mã NV`, `Tên NV`, `Mã loại HĐ mới`, `Mã mẫu`, `Mức lương HĐ`, `Số quyết định bổ nhiệm`, `Ngày quyết định`, `Ngày kết thúc`, `Mức lương phụ lục`. Rows r01 … r17 and r19 below in order, with r18 (fully blank) between r09 and r10, then 3 fully blank trailing rows. |
| `hr07a-contract-list-missing-column.xlsx` | The same without `Mức lương HĐ`. |
| `hr07a-contract-list-duplicate-code.xlsx` | Rows r01, r02, then r01 again. |
| `hr07a-contract-list-empty.xlsx` | Header row only. |
| `hr07a-contract-list-201-rows.xlsx` | 201 rows `NV-MOCK-1001` … `NV-MOCK-1201`, each `0005`, `HD12T`, `5000000`. |
| `hr07a-mapping-synthetic.xlsx` | Sheet "Chức danh": the header row copied verbatim from BU sheet "Chức danh"; 3 rows `JD-MOCK-01` (Khối Shop, Thời hạn thử việc "60 ngày", every người ký / xem xét / đóng dấu / chức danh HĐ field set to "Mock …"), `JD-MOCK-02` (Khối BO), `JD-MOCK-03` ("Chức danh chạy HĐ chính thức" blank). Sheet "HĐ": BU's 5 headers plus the 5 proposed columns (`Ký hiệu tên tài liệu`, `Tên loại HĐ ghi trên hợp đồng`, `Thời hạn`, `Chặn khi đã có 2 HĐ liên tiếp`, `Trạng thái`); 11 rows with BU's codes and templates (0008 twice; 0012/0014/0017 without a template) and the values in spec §Design "Đề nghị BU thêm vào sheet HĐ" (0024/0007 "Ký hiệu tên tài liệu" = `HĐ12TH-MOCK` / `HĐ36TH-MOCK`). Plus one extra sheet "Ghi chú" with a single cell, to prove other sheets are ignored. |
| `hr07a-mapping-duplicate-pair.xlsx` | Like the synthetic mapping, with a second identical row "0008 / HD24T". |
| `hr07a-mapping-missing-sheet.xlsx` | Like the synthetic mapping, without the "HĐ" sheet. |
| `hr07a-mapping-plbn-0006.xlsx` | Like the synthetic mapping, plus one HĐ row "0006 / HD24T_PLBN" (R-4: a new pair is data, not a workflow change). |
| `hr07a-hdtv-marked-template.xlsx`, `hr07a-hd12t-marked-template.xlsx`, `hr07a-hd24t-marked-template.xlsx`, `hr07a-hd24t-plbn-marked-template.xlsx` | Sheet "Import". Row 1 = the "Tên dữ liệu" values of BU sheet HDTV / HD12T / HD24T / HD24T_PLBN, in column order (55 / 43 / 29 / 65). Row 2 = markers `{{<marker>}}`. |
| `hr07a-ppx-marked-template.xlsx` | Sheet "Import". Rows 1–5 = the 5 header rows of BU sheet "PPX_Import HĐ", columns B–AB (27 columns) copied as-is (group, VN name, field code, field code with *, note), column A dropped. Row 6 = 27 markers: column B → `action` (it has no row-3 code), columns C–AB → their row-3 field codes (Ruling: PPX = 27). |

**Marker rule** (T-5 uses it too): take "Tên dữ liệu" (PPX: row-3 field code), lowercase it, strip Vietnamese diacritics (đ→d), and replace each run of non `[a-z0-9]` with `_`. Trim `_`. A repeated marker gets `_2`, `_3` … in column order.

**Golden rows of `hr07a-contract-list-synthetic.xlsx`.** Mức lương HĐ is a number unless shown as text.

| Row | Mã NV | Mã loại HĐ mới | Mã mẫu | Mức lương HĐ | PL columns | Expected |
|---|---|---|---|---|---|---|
| r01 | NV-MOCK-0701 | 0018 | HDTV | 4812000 | — | hợp lệ; PPX StartDate 03/11/2026, ExpectedDateTo 01/01/2027; HSNS "0" kept |
| r02 | NV-MOCK-0702 | 0005 | HD12T | "4.812.000" | — | hợp lệ; 14/11/2026 → 13/11/2027 |
| r03 | NV-MOCK-0703 | 0006 | HD24T | 5560000 | — | hợp lệ; 15-11-2026 → 14-11-2028 |
| r04 | NV-MOCK-0704 | 0008 | HD24T | 5560000 | — | hợp lệ; only a start date; ExpectedDateTo empty |
| r05 | NV-MOCK-0705 | 0008 | HD24T_PLBN | 5560000 | QĐ-MOCK-01 · 15/12/2026 (date cell) · 30/06/2027 (text) · "5.812.000" | hợp lệ; PL 15/12/2026 → 30/06/2027; level 2.1N |
| r06 | NV-MOCK-0706 | 0005 | HD12T | 5000000 | — | hợp lệ; 01-03-2027 → 29-02-2028 |
| r07 | NV-MOCK-0707 | 0005 | HD12T | 5000000 | — | Bị loại V2 |
| r08 | NV-MOCK-0708 | 0005 | HD12T | 5000000 | — | Bị loại V1 (CCCD) |
| r09 | NV-MOCK-0716 | 0006 | HD24T | "4.812.000,50" | — | Bị loại E-FILE (salary) |
| r10 | NV-MOCK-0799 | 0005 | HD12T | "4,812,000" | — | Bị loại E-INSIDE only (no V1/V4 noise) |
| r11 | NV-MOCK-0709 | 0005 | HD12T | 5000000 | — | Bị loại V4 |
| r12 | NV-MOCK-0710 | 0005 | HD12T | 5000000 | — | Bị loại V5 |
| r13 | NV-MOCK-0714 | 0008 | HD24T_PLBN | "" | QĐ only | Bị loại with several reasons (E-FILE, E-PLBN ×3, V1 …); `len(ly_do_loi) < 500` |
| r14 | NV-MOCK-0711 | 0005 | HD12T | 5000000 | — | hợp lệ + Cảnh báo W-NAME |
| r15 | NV-MOCK-0712 | 0005 | HD12T | 5000000 | — | hợp lệ in eContract; not in PPX; Cảnh báo E-PPX-DATA |
| r16 | NV-MOCK-0713 | 5 (number cell) | HD24T | 5000000 | — | Bị loại E-FILE quoting '5' |
| r17 | NV-MOCK-0715 | 0006 | "HD12T " | 5000000 | — | Bị loại E-TEMPLATE quoting 'HD12T ' |
| r18 | (fully blank row between r09 and r10, all 9 cells empty) | | | | | ignored: not counted, not Bị loại |
| r19 | NV-MOCK-0717 | 0006 | HD24T_PLBN | 5560000 | QĐ-MOCK-02 · 15/12/2026 · 14/11/2028 · 5812000 | synthetic mapping ⇒ Bị loại E-TEMPLATE (R-2); `plbn-0006` mapping ⇒ hợp lệ (R-4) |

Totals with the synthetic mapping: 18 data rows = 8 hợp lệ (r01–r06, r14, r15) + 10 Bị loại (r07–r13, r16, r17, r19). Cảnh báo = 2 (r14, r15). Every Mã NV is distinct, so `unique_key` passes.

- [ ] **Step 1:** Build the files.
- [ ] **Step 2: Verify by command.** `.venv/bin/python - <<'EOF'` with openpyxl must check:
  - each template's row-1 headers == the BU sheet's "Tên dữ liệu" values, compared by reading `/tmp/hdld/v2/mapping.xlsx` header rows;
  - marker count 55/43/29/65/27;
  - markers unique;
  - `bash scripts/secret-scan.sh` CLEAN on a CSV dump of every fixture under `tmp/`;
  - no cell of the fixtures equals any cell of BU rows "Mẫu", Chức danh data or PPX rows 8–11 (set comparison).

### Stage 1 exit gate (orchestrator runs it)
- [ ] `.venv/bin/python -m pytest --noconftest -o addopts='' services/tests/test_expr_dates.py services/tests/test_s1e_derive_dates.py services/tests/test_safe_expression_vocabulary.py services/tests/test_uploaded_table_intake_sheet.py services/tests/test_library_versions_no_major_bump.py services/tests/test_s1d_finish.py services/tests/test_lc_inside_hr_profiles_contract.py services/tests/test_mcp_catalog_aegis.py services/tests/test_mcp_mock_contract.py -q`. Nothing FAILED outside the baseline list.
- [ ] `wc -l services/runtime/specs/expr_engine.py`: the value must be ≤ 1010.
- [ ] `ls services/tests/fixtures/workflow_golden/files/hr07a-* | wc -l`: the value must be 14.
- [ ] The mock default has 17 rows and covers every golden row code except `NV-MOCK-0799`.
- [ ] Write the handoff `docs/_handoff/hr-07a-econtract-import-prep-stage-1-done.md`: files changed, contracts and shapes (the 1.2.0 params, the tool schema), test counts, the baseline FAILED list, and the Context7 note (stdlib only, no new library).

---

## STAGE 2 — pack (3 parallel agents) — Reads: stage-1-done

### Task T-5: fragment `wf_hr_07a` + overlay + finished pack (R-1 … R-13 data)

**Files:**
- Create: `packs/authoring/fragments/wf_hr_07a.json`. Top-level keys only: `_comment`, `workflow`, `mcp_servers`, `intent_labels: ["workflow:wf_hr_07a"]`, `tenants: ["long_chau"]`.
- Modify: `packs/authoring/hr-h5-labor-contract-review.json`:
  - add `"include_workflows": ["wf_hr_07a"]`;
  - `pack.pack_version` "1.1.0";
  - replace the `wf_hr_07` block with `{"deploy": false}`;
  - rewrite `pack._comment`: Long Châu only, WF-HR-07a deployed, WF-HR-07 (mock, one CBNV per run) and WF-HR-06 held.
- Regenerate `packs/hr-h5-labor-contract-review.json` by running, twice, and checking the same sha256:
```
.venv/bin/python - <<'EOF'
import sys; sys.path[:0] = ["scripts", "."]
from services.tests._dwf_finish_support import finished_text
open("services/runtime/workforce_seed/packs/hr-h5-labor-contract-review.json", "w", encoding="utf-8").write(finished_text("hr-h5-labor-contract-review"))
EOF
```
  If the import path differs, read how the 12c stage-2 handoff ran it (line 15) and do exactly that.
- Regenerate the MCP docs after the finished pack (both generators read the worker packs, so s03 now shows `wf_hr_07a` as a user of the tool): `.venv/bin/python docs/integrations/_tools/build_mcp_requirements.py` then `.venv/bin/python docs/integrations/_tools/build_mcp_tool_contracts.py`. Run each twice; the files must not change on the second run.

**Interfaces:**
- Consumes:
  - `uploaded_table_intake@1.2.0` params (T-3b);
  - `dt_add_months` (T-3a);
  - `mcp_lc_inside_hr_get_employee_profiles_by_codes@1.0.0` with `employee_codes` → `data` (T-4);
  - fixture headers and the marker rule (T-6a).
- Produces, for T-6b / T-6e:
  - workflow id `wf_hr_07a` (instance `wf_hr_07a.long_chau`);
  - name "HR-07a - Chuẩn bị file import HĐLĐ lên eContract và PPX", version "1.0.0", status published, domain hr, `source_ref` the spec, `golden` `services/tests/fixtures/workflow_golden/wf_hr_07a.jsonl`;
  - `data_classes` `["employee_personal_data","labor_contract"]`;
  - `data_purpose` listing the 19 UC-03 fields, "chỉ đọc, không gửi dữ liệu nhân viên vào mô hình (Nghị định 13/2023)";
  - `triggers [{"kind":"chat"}]`;
  - `definition.form {"columns": 2}`, `tenant_timezone` "Asia/Ho_Chi_Minh".
- **Inputs, in this order:**
  1. `contract_list`: file, required, not stored, `accept` ".xlsx", label "Danh sách ký HĐLĐ (file 9 cột)", with a note about the 9 columns and ≤ 200 dòng.
  2. `hdld_mapping`: file, required, stored, label "File quy đổi (sheet Chức danh, HĐ)".
  3. `tpl_hdtv`: file, required, stored, label "Mẫu import eContract HĐ thử việc (HDTV)".
  4. `tpl_hd12t`: file, required, stored, label "Mẫu import eContract HĐ 12 tháng (HD12T)".
  5. `tpl_hd24t`: file, required, stored, label "Mẫu import eContract HĐ 24/36 tháng, KXĐ (HD24T)".
  6. `tpl_hd24t_plbn`: file, required, stored, label "Mẫu import eContract kèm PL bổ nhiệm".
  7. `tpl_ppx`: file, required, stored, label "Mẫu import PPX (PeopleX)".
  - Every stored input carries `provenance: "synthetic"`, `owner: "HR QHLĐ"`, `advanced: false`, `accept: ".xlsx"`, and a note in the 12c style. Every label must be ≤ 48 chars, so shorten them if lint says so.
- **Steps** (32 = the spec's 31 + `s02f_with_code` per Ruling; every `type: "ai_generated"`, `skill_ref` as an object). `S` = step id:

| S | skill@ver | depends_on | inputs / key params |
|---|---|---|---|
| s01_contract_list | uploaded_table_intake@1.2.0 | [] | file `${contract_list}`; required_columns = the 9 headers; text_columns `["Mã NV","Mã loại HĐ mới","Mã mẫu","Mức lương HĐ","Mức lương phụ lục","Số quyết định bổ nhiệm"]`; unique_key "Mã NV"; max_rows 200 |
| s02_rename | template_columns_select@1.0.1 | s01 | columns `{field,as}`: Mã NV→ma_nv, Tên NV→ten_nv, Mã loại HĐ mới→loai_hd_moi, Mã mẫu→ma_mau, Mức lương HĐ→muc_luong, Số quyết định bổ nhiệm→so_quyet_dinh, Ngày quyết định→ngay_quyet_dinh, Ngày kết thúc→ngay_ket_thuc_bn, Mức lương phụ lục→muc_luong_pl |
| s02f_with_code | rule_partition@1.0.0 | s02 | rows `${s02_rename.rows_templated}`; checks [{id:"thieu_ma_nv", conditions:[{column:"ma_nv",op:"==",value:""}], reason:"Thiếu Mã NV"}] ⇒ `unmatched` = rows with a code (Ruling: Inside gets only non-blank codes) |
| s03_inside | mcp_lc_inside_hr_get_employee_profiles_by_codes@1.0.0 | s02f | employee_codes `${s02f_with_code.unmatched.*.ma_nv}` |
| s04c_job_title_table | uploaded_table_intake@1.1.0 | [] | file `${hdld_mapping?}`; sheet "Chức danh"; required_columns = the Chức danh headers the templates read; text_columns ["Mã chức danh"]; unique_key "Mã chức danh" |
| s04h_contract_type_table | uploaded_table_intake@1.2.0 | [] | file `${hdld_mapping?}`; sheet "HĐ"; required_columns = 5 BU + 5 proposed headers, EXACTLY as in the fixture/BU file (trailing spaces kept, e.g. "Mã loại Hợp đồng "; copy them by code from the xlsx, never retype); text_columns ["Mã loại Hợp đồng"]; unique_key_columns ["Mã loại Hợp đồng","Template chuẩn sẽ tạo trên Agent (flow 0)"] |
| s05a_join_inside | table_lookup@1.0.0 | s02, s03 | rows `${s02_rename.rows_templated}`, reference `${s03_inside.data}`; left_on [ma_nv], right_on [employeeCode] |
| s05b_join_job_title | table_lookup@1.0.0 | s05a, s04c | rows `${s05a_join_inside.rows_mapped}`, reference `${s04c_job_title_table.rows}`; left_on [jobCode], right_on ["Mã chức danh"] |
| s05c_join_contract_type | table_lookup@1.0.0 | s05b, s04h | rows `${s05b_join_job_title.rows_mapped}`, reference `${s04h_contract_type_table.rows}`; left_on [loai_hd_moi, ma_mau], right_on ["Mã loại Hợp đồng","Template chuẩn sẽ tạo trên Agent (flow 0)"] |
| s06a_dates | column_derive@1.1.0 | s05c | rows `${s05c_join_contract_type.rows_mapped}`; column_formats: longChauStartDate, currentContractEndDate, ngay_quyet_dinh, ngay_ket_thuc_bn = "dd/MM/yyyy"; derivations per spec §Design "Cột tính" s06a |
| s06b_texts | column_derive@1.1.0 | s06a | rows `${s06a_dates.rows_derived}`; derivations per spec s06b + AD-10 salary regex + `luong_so`, `luong_pl_so` (numbers for the templates) |
| s07_errors | row_rule_check@1.2.0 | s06b | rows `${s06b_texts.rows_derived}`; reason_column `ly_do_loi`; checks E-FILE, E-TEMPLATE, E-PLBN, E-INSIDE, V1, V2, V4, V5 per spec §Design "Kiểm dòng" + AD-5; every check severity "error"; V-checks also need `_join_status != "left_only"` |
| s07w_warnings | row_rule_check@1.2.0 | s07 | rows `${s07_errors.checked}`; reason_column `canh_bao`; W-NAME, E-PPX-DATA; severity "warn" |
| s08_split | rule_partition@1.0.0 | s07w | rows `${s07w_warnings.checked}`; checks [{id:"bi_loai", conditions:[{column:"ly_do_loi",op:"!=",value:""}], reason:"Bị loại"}] ⇒ `matched` = bị loại, `unmatched` = hợp lệ |
| s08e_rejected | template_columns_select@1.0.1 | s08 | **title "Bị loại"**; rows `${s08_split.matched}`; columns ma_nv, ten_nv, ma_mau, ly_do_loi |
| s08w1_warned | rule_partition@1.0.0 | s08 | rows `${s08_split.unmatched}` (warnings only for valid rows); checks canh_bao != "" ⇒ `matched` |
| s08w2_warnings | template_columns_select@1.0.1 | s08w1 | **title "Cảnh báo"**; rows `${s08w1_warned.matched}`; columns ma_nv, ten_nv, canh_bao |
| s09_<x> (×5) | rule_partition@1.0.0 | s08 | rows `${s08_split.unmatched}`; x ∈ hdtv/hd12t/hd24t/hd24t_plbn: ma_mau == "HDTV"/"HD12T"/"HD24T"/"HD24T_PLBN"; ppx: conditions ppxCode != "" AND employeeRecordNumber != "" |
| s10_<x> (×5) | template_columns_select@1.0.1 | s09_<x> | rows `${s09_<x>.matched}`; columns `{field: <work column>, as: <marker>}`, one per template column in template order (spec §Design "Điền mẫu" source rules) |
| s11_<x> (×5) | template_report_fill@1.2.0 | s10_<x> | rows `${s10_<x>.rows_templated}`; template_input tpl_<x>; sheet "Import"; mode "marker"; filename per AD-11 |

- `definition.result_steps`:
```json
[{"step": "s08e_rejected", "columns": ["ma_nv", "ten_nv", "ma_mau", "ly_do_loi"],
  "labels": {"ma_nv": "Mã NV", "ten_nv": "Tên NV", "ma_mau": "Mã mẫu", "ly_do_loi": "Lý do"}},
 {"step": "s08w2_warnings", "columns": ["ma_nv", "ten_nv", "canh_bao"],
  "labels": {"ma_nv": "Mã NV", "ten_nv": "Tên NV", "canh_bao": "Cảnh báo"}}]
```
- **Intent:** ≥ 8 `examples` and ≥ 3 `negative_examples`.
  - Examples: "chuẩn bị file import hợp đồng eContract cho đợt ký", "tạo file import eContract cho danh sách ký hợp đồng", "làm file PPX import hợp đồng cho đợt này", "chuẩn bị hợp đồng ký eContract cho đợt 01/12", "điền mẫu import eContract HĐ thử việc và tái ký cho danh sách", "tạo file import hợp đồng lao động lên eContract và PeopleX", "chạy hợp đồng ký eContract cho danh sách nhân viên", "chuẩn bị hồ sơ import HĐLĐ đợt ngày 10".
  - Negatives include "báo tăng BHXH cho nhân viên mới ký hợp đồng", "báo giảm BHXH cho nhân viên nghỉ việc", "nhắc nhân viên ký hợp đồng trên eContract", "tra cứu số ngày phép còn lại của tôi".
  - No positive may be shared with 12a–12e or wf_hr_08.
- **Notes from the Stage 1 reviews (stage-1-done handoff):**
  - **HĐ header names.** The table above writes them without trailing spaces for readability. In the fragment every HĐ header (`required_columns`, `text_columns`, `unique_key_columns`, s05c `right_on`, every `col['…']`) uses the exact header from the fixture, trailing space included (`'Mã loại Hợp đồng '`, `'Ký hiệu Hợp đồng '`, `'Tên Hợp đồng '`). Read them from `hr07a-mapping-synthetic.xlsx` by code and paste the result.
  - **s04h `text_columns`** = [`'Mã loại Hợp đồng '`, `'Thời hạn'`]. "Thời hạn" mixes numbers and text in BU's sheet; read as text, it does not change type between rows.
  - **Ngày quyết định / Ngày kết thúc** arrive as an Excel date cell (golden r05 `Ngày quyết định`) or as text "dd/mm/yyyy" (r05 `Ngày kết thúc`, r19 `Ngày quyết định`). The s06a derivations must give the same result for both forms.
  - **Marker `giay_uy_uyen`** comes from a BU typo in "Tên dữ liệu". Bind it exactly; do not correct the spelling (the real import file has the same header).
  - **A file where every Mã NV is blank** leaves `s02f_with_code.unmatched` empty, so s03 fails loud on the tool schema (`minItems 1`). This is accepted; add no guard.
  - **Salary values** in examples and expectations are the 4812000 / 5812000 families (Ruling), not the BU sample "4.726.000".
  - **PPX** has 27 columns B–AB. Column B marker is `action`, filled with the constant "CREATE".
- **Sheet HĐ columns:** the 5 proposed columns are required (spec §Design "Đề nghị BU thêm vào sheet HĐ"). If BU declines them (T-0), they move into the fragment, which is a spec change for B.
- **Expressions:** only safe functions. No `.strip` or `.zfill`; the 12c handoff says they are refused. Use `cell_text`, `text_replace`, `regex_match`, `num`, `dt_text`, `dt_add_days`, `dt_add_months`, `dt_gt`. Read Vietnamese columns with `col['…']`.

- [ ] **Step 1:** Write the fragment and the overlay. Then run the regeneration twice; the sha256 must match.
- [ ] **Step 2: Gates.**
  - `.venv/bin/python scripts/pack_lint.py services/runtime/workforce_seed/packs/hr-h5-labor-contract-review.json`: only `[rai]` findings until A signs (precedent 12c).
  - `.venv/bin/python scripts/wf_readiness.py --pack services/runtime/workforce_seed/packs/hr-h5-labor-contract-review.json --workflow wf_hr_07a`: exit 0, or exit 1 only for the stored files and the aegis credential. List them in the handoff.
  - `.venv/bin/python scripts/check_pack_versions.py --base origin/ci`: exit 0.
  - `python3 -c` check: the finished pack has `deployment.tenants == ["long_chau"]`, the workflow ids are exactly `["wf_hr_07a"]`, and the `lc-inside-hr` block equals hr-h6's except `allow_tools`.

### Task T-7: RAI record (R-16)

**Files:** Modify `docs/governance/rai/hr-h5-labor-contract-review.json`:
- `pack_version` "1.1.0";
- `data_classes` `{"wf_hr_07a": ["employee_personal_data","labor_contract"]}` (drop `wf_hr_07`);
- `effective_level` "L0" (every call is a read);
- the `evidence` items rewritten for 07a (read-only, aegis token of the user, no model, synthetic data only, real data only on CI with A's permission per OQ-T8);
- `notes` → revision objects following the h6 precedent (`{revision, date, source, signature, changes[]}`), with "Chờ A ký 1.1.0" as the signature;
- `signed_by` / `signed_at` / `authority` keep 1.0.0's values until A signs.

- [ ] **Gate:** `.venv/bin/python scripts/pack_lint.py …hr-h5….json --json` ⇒ the only RAI problem is the signature / pack_version (no `validate_checklist` item error).

### Task T-6c: frozen hr-h5 1.0.0 for unrelated tests + guide doc (R-12)

**Files:**
- Create `services/tests/fixtures/packs/hr-h5-labor-contract-review-1.0.0.json` from `git show HEAD:services/runtime/workforce_seed/packs/hr-h5-labor-contract-review.json` (it is synthetic).
- Create `services/tests/_legacy_hr_h5_pack.py`, modelled on `_legacy_leave_pack.py`, exporting `LEGACY_HR_H5_PACK_PATH` and `legacy_hr_h5_pack()`. Its docstring says it is a TEST fixture: the shipped hr-h5 1.0.0 that tests about token strategy read.
- Modify `services/tests/test_dwf_usage_token_strategy.py`:
  - `HR_PACK = str(LEGACY_HR_H5_PACK_PATH)`;
  - `_install` adds `--tenant` when `pack_id == HR_PACK`;
  - `_hr_owner` reads the frozen file.
- Modify `docs/guide/digital-worker-team-test-guide.html`:
  - lines ~131 and ~382: `wf_hr_07` → `wf_hr_07a`, name "HR-07a - Chuẩn bị file import HĐLĐ lên eContract và PPX", tenant long_chau;
  - chat example "chuẩn bị hợp đồng ký eContract cho đợt này";
  - no approval role (GĐ1 has none).

- [ ] **Gate:** `DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh services/tests/test_dwf_usage_token_strategy.py -n 2` ⇒ pass, run AFTER T-5 regenerated the shipped pack. Also run `python3 /tmp/htmlcheck.py docs/guide/digital-worker-team-test-guide.html`.

### Stage 2 exit gate
- [ ] All three task gates are green (lint shows only `[rai]`).
- [ ] `git diff --stat` shows only the files in FILE OWNERSHIP for stages 1–2.
- [ ] Write the handoff `…-stage-2-done.md`:
  - the step table as built, with the per-template field → work-column map;
  - the intent examples;
  - lint and readiness output;
  - the sha256 of the finished pack.

---

## STAGE 3 — tests, golden, E2E artifacts (3 parallel agents) — Reads: stage-2-done

### Task T-6b: pack test + golden (R-1 … R-12, Review Focus 1–5)

**Files:**
- Create `services/tests/test_hr_07a_econtract_import_pack.py`. It must stay ≤ 800 LOC; split into `_marker` / `_golden` modules if needed.
- Create `services/tests/fixtures/workflow_golden/wf_hr_07a.jsonl` and `wf_hr_07a_broken.jsonl`.
- Modify `services/tests/test_hr_bhxh_decrease_pack.py::_run`:
  - add keyword-only `intakes: Mapping[str, str] | None = None` (step id → run-input name; default `{s: "bhxh_mapping" for s in INTAKES}`);
  - add `templates: Mapping[str, Path] | None = None` (default `{template_input: template}`);
  - the reader uses `vars_[intakes[sid]]`.
- Modify `services/tests/test_s3_h5_pack.py`: drop the `wf_hr_07`-specific tests (`test_the_360_review…`, `test_hr_is_shared_by_both_tenants…`, `test_every_l3_write…`, `test_the_inside_attach…`, the PG `test_installs_in_both_tenants…`). Keep the draft / overlay / lint tests and retarget them to the new deployment (`["long_chau"]`, workflows `["wf_hr_07a"]`).
- Delete `services/tests/test_s3_h5_golden.py` and `fixtures/workflow_golden/wf_hr_07{,_broken}.jsonl` (precedent: `wf_hr_12`).

**Golden format:** see `wf_hr_12c.jsonl`.
- Line 1 `golden_config`: `{pack_id:"hr-h5-labor-contract-review", workflow_id:"wf_hr_07a", synthetic:true, mock_servers:{"lc-inside-hr":"http://mcp-mock-lc-inside-hr.agentos.svc.cluster.local:8000"}, users:{requester:"hr.operator"}, timezone:"Asia/Ho_Chi_Minh", thresholds:{decision_strict_min:0.9}}`.
- Every case passes `contract_list`, `hdld_mapping` and the 5 templates as `{"fixture_file": …}`.

| Case id | contract_list / mapping | mock | expect |
|---|---|---|---|
| `h07a_batch_rules_and_rejections` | synthetic / synthetic | `{}` | `run.status` succeeded; `outputs.s08e_rejected.rows_templated.records` = rows r07–r13, r16, r17, r19 (10) with the exact reasons; `outputs.s08w2_warnings…` = r14, r15; each `outputs.s10_<x>.rows_templated.records` = exact cells of r01–r06, r14, r15 in template order; `calls.lc-inside-hr.getEmployeeProfilesByCodes` 1; `writes` [] |
| `h07a_missing_column_stops` | missing-column | `{}` | run failed at s01; error names `Mức lương HĐ` |
| `h07a_duplicate_code_stops` | duplicate-code | `{}` | failed at s01 naming `NV-MOCK-0701` |
| `h07a_empty_file_stops` | empty | `{}` | failed at s01, "không có dòng" |
| `h07a_201_rows_stops` | 201-rows | `{}` | failed at s01, "201 dòng, quá 200"; Inside not called |
| `h07a_duplicate_pair_stops` | synthetic / duplicate-pair | `{}` | failed at s04h naming `Mã loại Hợp đồng = '0008' / … = 'HD24T'` |
| `h07a_missing_sheet_stops` | synthetic / missing-sheet | `{}` | failed at s04h naming sheet "HĐ" |
| `h07a_new_pair_in_sheet_hd_needs_no_workflow_change` | synthetic / plbn-0006 | `{}` | r19 is in `outputs.s10_hd24t_plbn.rows_templated.records` and not in Bị loại (R-4) |
| `h07a_inside_403_stops` | synthetic / synthetic | `{"lc-inside-hr":{"lc-inside-hr.getEmployeeProfilesByCodes":"__forbidden__"}}` | failed at s03; no file produced |

`_broken.jsonl` has one case: the batch case with `run.status` expected "failed" (deliberately wrong).

- [ ] **Step 1: Write the tests**, in the `test_hr_bhxh_increase_pack.py` style. Each one is listed with its key assertions:
  - `test_the_workflow_is_hr_07a_of_the_h5_worker_long_chau_only`: name, version 1.0.0, worker `wk_hr_h5`, `pack_v2.workflow_scope == ["long_chau"]`, triggers chat, `form.columns == 2`, the pack's workflows are `["wf_hr_07a"]`, `deployment.tenants == ["long_chau"]`.
  - `test_the_run_form_is_one_upload_and_six_stored_files`: input order and types (`contract_list` not stored).
  - `test_the_steps_are_the_33_of_the_plan_with_their_skills`: ids and skill_refs equal the T-5 table as built (stage-2-done; 33 with `s07r_reason_values`); there is no `approval` step and no model kind (`MODEL_KINDS`).
  - `test_every_call_is_a_read_of_the_one_inside_tool`: compiled `mcp_call` steps = 1, read, arguments `{"employeeCodes": "${s02f_with_code.unmatched.*.ma_nv}"}`.
  - `test_the_inside_server_block_matches_hr_h6_but_its_tools`.
  - `test_result_steps_show_the_two_tables_with_titles_and_labels`: the steps' `title` is "Bị loại" / "Cảnh báo"; `result_steps` equals T-5's JSON.
  - `test_each_template_has_its_markers_on_one_row_and_matches_the_select` (parametrised ×5): the openpyxl markers equal `[c["as"] for c in s10.params.columns]` in order, the header row equals the BU field list, the counts are 55/43/29/65/27, and every marker is unique.
  - `test_the_select_reads_only_columns_the_workflow_makes`: every `field` of s10_* is produced upstream (an s02 / Inside / Chức danh / HĐ column, or an s06 derivation).
  - `test_the_intents_do_not_overlap_with_hr_12` (as `test_hr_bhxh_increase_pack.py:284`).
  - `test_the_golden_names_synthetic_pii_clean_files` (as 12c).
  - `test_the_golden_passes_every_gate_in_long_chau`, which uses `_run(tmp_path, GOLDEN/"wf_hr_07a.jsonl", "long_chau", pack=_pack(), intakes={"s01_contract_list":"contract_list","s04c_job_title_table":"hdld_mapping","s04h_contract_type_table":"hdld_mapping"}, templates={…5…})`. Expected: `code == 0` and `decision_strict == 1.0`.
  - `test_the_deliberately_broken_case_exits_non_zero`.
  - `test_valid_plus_rejected_rows_equal_the_rows_hr_sent`: 18 data rows = 8 valid + 10 rejected. The fully blank r18 and the 3 trailing blank rows are not counted (Review Focus 3).
  - `test_dates_follow_r7` (r01, r02, r03, r04, r05, r06 values as in T-6a).
  - `test_codes_and_salary_variants_fail_loud_with_the_value_quoted` (r09, r16, r17; Review Focus 1–2).
  - `test_a_row_with_every_error_keeps_its_reason_under_500_chars` (r13; Review Focus 4).
  - `test_ppx_rows_need_ppx_code_and_record_number_and_zero_is_valid` (r01 in PPX with HSNS "0"; r15 not in PPX).
  - **From Stage 2 (stage-2-done handoff):**
    - `test_a_bad_inside_date_rejects_the_row_quoting_the_value`: red-when-reverted, one case each for dateOfBirth (all templates), idCardIssueDate, longChauStartDate (HDTV), currentContractEndDate (HD12T/HD24T/HD24T_PLBN); reuse the cases of `tmp/hr07a-t5/repro.py` (run the real s06a/s06b/s07/s07r ops on frames; the mock default cannot vary per code). A good row stays valid.
    - `test_an_empty_inside_answer_fails_loud`: `data: []` from Inside ⇒ the run fails (pin today's loud failure and its step; debt issue covers the cryptic message).
    - `test_reasons_quote_the_raw_value`: r16 ('5'), r17 ('HD12T '), r09 ('4.812.000,50') reasons contain the exact value (s07r).
    - Golden counts stay 10 Bị loại / 2 Cảnh báo / 8 hợp lệ / 5 files; salaries in the filled files are numbers (float `4812000.0` when the column has blanks).
  - `@pytest.mark.skip(reason="OQ-T16: chờ B quyết") test_inside_returning_a_code_twice_fails_loud` (Review Focus 5). Its body asserts the run fails at s05a naming the code.
- [ ] **Step 2: Run.**
  - `.venv/bin/python -m pytest --noconftest -o addopts='' services/tests/test_hr_07a_econtract_import_pack.py services/tests/test_s3_h5_pack.py services/tests/test_hr_bhxh_decrease_pack.py services/tests/test_hr_bhxh_increase_pack.py -q`.
  - Iterate on the fragment ONLY through §13.3 (a full sample of failures; root cause per layer; a 2-attempt rule per area). Fixing the fragment is allowed in this stage because C1 then becomes the single owner of `wf_hr_07a.json`; record that in the stage-3 handoff.
- [ ] **Step 3:** Regenerate the finished pack after every fragment change, using the T-5 command.

### Task T-6d: intent golden rows (independent, blind — R-13, G7)
- [ ] A sub-agent that has NOT read the fragment's `intent` writes 10 rows: 6 positives for `workflow:wf_hr_07a` and 4 near-misses (HR-12c, the 07b nhắc ký, the KB question about the HĐLĐ policy, the 12a nghỉ việc). Rows go into `services/tests/fixtures/intent_golden/factory.jsonl` with the next free `f-NNNN` ids, format `{"id","tenant_id":"long_chau","surface":"cowork","text","label","family":"task","expect":{"decision":"route","wants_action":true},"note":"hr-07a R-13"}`. Near-misses carry their own label or `kb:default`.
- [ ] **Gate:** `.venv/bin/python -m pytest --noconftest -o addopts='' services/tests/test_intent_golden_fixture.py -q`.

### Task T-6e: E2E artifacts (R-1, R-10, R-13; AD-6, AD-7)

**Files:**
- `services/ui-v2/playwright.config.ts`: add `{ name: "hr-07a", testMatch: /hr-07a-econtract-import\.spec\.ts/, timeout: 600_000, use: { ...devices["Desktop Chrome"] } }`.
- `scripts/e2e-local.sh` changes:
  - `LANES_ALL` += `hr_07a`;
  - `lane_hr_07a() { python3 scripts/e2e/hr_07a_cowork_e2e.py || return $?; pw_run hr-07a; }` (first non-zero code wins, as `lane_mcp_onboarding`);
  - a `lane_desc` line;
  - `need_playwright` += `hr_07a`;
  - a header comment row.
- `services/ui-v2/e2e/hr-07a-econtract-import.spec.ts`, ≤ 500 LOC:
  - `const HR = process.env.E2E_HR07A_USER ?? "hr.operator"` (OQ-T15, a single place);
  - `guideSession(browser, HR)` → `goto("/workflows/wf_hr_07a.long_chau")` → button "Chạy quy trình";
  - `expect(getByText(/Đang dùng mẫu đã lưu/)).toHaveCount(6)`;
  - `locator("#run-contract_list").setInputFiles(<repo>/services/tests/fixtures/workflow_golden/files/hr07a-contract-list-synthetic.xlsx)`;
  - expect "Đã tải lên 1 tệp.";
  - button "Chạy" (exact) → URL `/runs/<id>` → `waitStatus(page, id, s => !["running","queued","pending"].includes(s))`, then status "succeeded";
  - `getByRole("region", {name: "Bị loại"})` has 10 data rows; "Cảnh báo" has 2;
  - the "Báo cáo" card has 5 buttons with aria-label `Tải hr07a-…`;
  - for each artifact: `apiCall(page, "/artifacts/<id>/download-url")` → `page.request.get(url)` → status 200 and body > 0 bytes.
- `scripts/e2e/hr_07a_cowork_e2e.py`, ≤ 500 LOC, built from `intent_chat_e2e.py` (`L._assert_sandbox()`, `L._client()`, `L.Session(USER)`, `USER = L.user(os.environ.get("E2E_HR07A_USER", "hr.operator"))  # guardrail-ignore: …`) and `sheet_row_enrich_lib.download_artifact`. Flow:
  1. `POST /uploads` (multipart `file`) ⇒ `key`.
  2. Text turn `{"surface":"cowork","conversation_id":"e2e-hr07a-<hex10>","message":{"kind":"text","text":"chuẩn bị hợp đồng ký eContract cho đợt 01/12"}}` ⇒ exactly one `form` card whose only field has `type == "file"` and `name == "contract_list"`.
  3. Form turn `{"kind":"form","of_turn":<form card turn_id>,"form_id":<form_id>,"values":{"contract_list":key}}` ⇒ a `confirm` card (keep `turn_id`, `plan_hash`).
  4. Confirm `{"kind":"confirm","of_turn":…,"plan_hash":…,"decision":"approve"}` with header `Idempotency-Key` ⇒ `run_status` cards ⇒ `run_id`.
  5. Poll `GET /runs/{id}` ≤ 10 min until the run is terminal; expect `succeeded`.
  6. `GET /runs/{id}/summary`: `[t["title"] for t in results] == ["Bị loại", "Cảnh báo"]`, columns as `result_steps`, 5 artifacts.
  7. For each artifact, `download_artifact` → openpyxl → data rows (eContract: from row 2, the marker row; PPX: from row 6) == the golden batch case's expected `outputs.s10_<x>.rows_templated.records`, in marker order.
  8. Print one summary line and exit with 0 or 1.
- [ ] **Gate (offline):**
  - `python3 -m py_compile scripts/e2e/hr_07a_cowork_e2e.py`;
  - `cd services/ui-v2 && npx tsc --noEmit -p tsconfig.json` (if e2e is part of the project, else `npx playwright test --list --project=hr-07a`);
  - `bash -n scripts/e2e-local.sh`;
  - `bash scripts/e2e-local.sh --list | grep hr_07a`.

### Stage 3 exit gate
- [ ] Offline: `.venv/bin/python -m pytest --noconftest -o addopts='' services/tests/test_hr_07a_econtract_import_pack.py services/tests/test_s3_h5_pack.py services/tests/test_hr_bhxh_decrease_pack.py services/tests/test_hr_bhxh_increase_pack.py services/tests/test_intent_golden_fixture.py services/tests/test_lc_inside_hr_profiles_contract.py -q`. Nothing FAILED outside the baseline; only OQ-T16 is skipped.
- [ ] PG: `bash scripts/test-eks.sh` on the same files plus `test_dwf_usage_token_strategy.py`, `test_s1d_finish.py`, `test_uploaded_table_intake_sheet.py`, `test_mcp_mock_contract.py`. Compare the FAILED list with the `ci` baseline.
- [ ] `bash scripts/lint-guardrails.sh` on the changed `.py` / `.ts` files: no BLOCK.
- [ ] Write the handoff `…-stage-3-done.md`: test counts, the golden metrics, the FAILED list compared with the baseline.

---

## STAGE 4 — T-8 senior review (§8) + scan (§9) — Reads: stage-3-done
- [ ] Spawn one reviewer on the most capable model with the §8.8 prompt. Its inputs are the spec, this plan and `git diff origin/ci...` plus the untracked files. Loop until there is 0 P0–P3 actionable.
- [ ] Check the boundaries in spec §Design "Boundary contracts", reading both sides of each.
- [ ] Re-run the Stage 3 gates after the patches.
- [ ] `bash scripts/secret-scan.sh` on every changed and new file (CLEAN). Grep the diff for every name, email and Mã PS of `/tmp/hdld/v2/mapping.xlsx` (0 hits).
- [ ] Write the handoff `…-stage-4-done.md`.

## STAGE 5 — T-9 E2E on dev EKS → T-10 (needs OQ-T15 account; B)
- [ ] `./scripts/deploy-fast.sh api worker`. Rebuild and roll the mocks with `bash infra/helm/bootstrap/install-all.sh` (mcp-mock images; precedent install-all.sh:459-471), or, if the tag already exists, `kubectl --context eks-agentos-dev -n agentos rollout restart deployment/mcp-mock deployment/mcp-mock-lc-inside-hr`.
- [ ] Check the sync:
  - `wf_hr_07a.long_chau` is published under `wk_hr_h5.long_chau`;
  - `wf_hr_07.long_chau` and `wf_hr_07.fptshop` are archived;
  - record what fptshop sees of `wk_hr_h5` (OQ-T14);
  - the logs are clean.
- [ ] Save the 6 synthetic stored files with `POST /api/workflows/wf_hr_07a.long_chau/stored-templates/{input_name}` (AD-12). Then `GET …/stored-templates` must list 6.
- [ ] `bash scripts/e2e-local.sh --only hr_07a`: the Cowork-door script, then Playwright; both green.
- [ ] Workflow golden on EKS, exactly as the hr-12c stage-2 handoff (lines 103–112) ran it:
  - `python -m services.runtime.ai.eval.workflow_golden_run --golden services/tests/fixtures/workflow_golden/wf_hr_07a.jsonl --out tmp/golden/hr07a --tenant long_chau …`;
  - then `workflow_golden_score` and `workflow_golden_report`.
- [ ] Intent golden on EKS: `bash scripts/e2e-local.sh --only intent_chat`. The `wf_hr_07a` rows pass, and the HR-12 rows do not regress compared with the previous run.
- [ ] Time one run with 50 rows and record it in the handoff (Outcome).
- [ ] B runs it once on the real Cowork app (Tím → "Chọn tệp" → "Tiếp tục" → "Đồng ý" → "Tải …") and once on the Portal.
- [ ] Write the handoff `…-stage-5-done.md`. Then **T-10:** after B's test, commit with a message referencing #1997, and open the MR into `ci` only when B says so.

## ORCHESTRATOR
- Re-read the spec at every stage.
- Run each stage with sub-agents, using the brief template in rules §2 (TASK, FILES TO READ, FILES TO WRITE from FILE OWNERSHIP, EXIT GATE, HANDOFF).
- Verify each exit gate yourself, by command.
- A FAIL means the §13.3 procedure inside that stage: no skipping, and no loosening a test.
- Mark each R / T ✅ or ❌ in spec §Tasks with its evidence at the end of every stage.

## ERROR RECOVERY
- An agent returns with work missing ⇒ re-run only the missing scope.
- A test that was already red ⇒ prove it on a clean HEAD worktree, then report it as debt (a GitLab issue, because the ledger is frozen since 2026-10-30).
- The infrastructure is down ⇒ restart it; never mock it.
- Long jobs run in the background.

## FINAL EXIT
- Every R-1 … R-18 and every task is ✅, apart from the external blockers (T-0, T-1, A signature) which are listed.
- E2E and golden green on EKS.
- Review shows 0 P0–P1.
- Scan CLEAN.
- B has tested.
- Commit (#1997).
