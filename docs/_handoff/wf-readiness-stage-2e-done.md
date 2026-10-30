# wf-readiness — Stage 2, agent E (T-5 HR-12 authoring: provenance + declared_gaps) — DONE

> Spec `docs/specs/wf-readiness.html` R-5/R-6, T-5 · Issue #1583 · Branch `feat/hr-12-bhxh-decrease-resigned` · 2026-10-30 · nothing committed.
> Harness component: **Context** (the pack states what it cannot infer; the readiness tool reads it deterministically).

## Files changed (`git diff --stat` vs HEAD — the pack files also carry the earlier, uncommitted HR-12 T-5″ intent change, not mine)

| File | Change |
|---|---|
| `services/runtime/workforce_seed/packs/authoring/hr-h6-social-insurance.json` | table `hr_leave_type_codes` + `provenance: "synthetic"`, `owner: "HR QHLĐ"`; `workflows.wf_hr_12.declared_gaps` (5 entries, below); one `_comment` line. Values only (overlay key order kept, file still round-trips `json.dumps(indent=2)`). |
| `services/runtime/workforce_seed/packs/hr-h6-social-insurance.json` | **regenerated through the generator's finish path** (`pack_from_template.finished()` over the checked-in `drafts/` + every `authoring/` overlay, i.e. `finish → derive_dispatch → widen_contracts → check_markers → dump`). The xlsx templates are not on this machine (`tmp/hr`, `tmp/ams` absent), so `--template … --finish` cannot run; the 13 other finished packs came out **byte-identical** through this same path, which proves it is the generator's output, not a hand edit. Diff vs HEAD = the 2 table keys + the `declared_gaps` block (+ the pre-existing intent lines). |
| `services/tests/test_s1d_finish.py` | +1 test `test_the_overlay_provenance_and_declared_gaps_land_in_the_finished_pack` (223 → 241 LOC, budget 800): overlay → `fin.finish` AND the shipped pack both carry `declared_gaps` on `wf_hr_12` only and the table's `provenance`/`owner`. |

Not touched: `drafts/`, xlsx, `scripts/`, fixtures, `test_wf_readiness.py` (agent D).

## Provenance decision

`hr_leave_type_codes` → **`provenance: "synthetic"`**, `owner: "HR QHLĐ"`. Reason: the table's own `description` in the overlay says "bảng do HR QHLĐ duyệt; SYNTHETIC tới khi HR xác nhận danh mục thật — OQ-H6-1" — a code list, but not yet the real one. Owner = the team named there (HR Quan hệ lao động), never a person. Note: `wf_hr_12` does not bind `${table.hr_leave_type_codes}` (it is wf_hr_08's), so the readiness `table` layer of `wf_hr_12` still says "(không có bảng)"; the field is read when wf_hr_08 is checked.

## `workflows.wf_hr_12.declared_gaps` (exact, as shipped)

```json
[
  {"kind": "structure", "owner": "builder",
   "text": "v2 cần 9 bước mới (3× table_lookup, column_derive, template_report_fill) — cấu trúc phải sinh từ dòng WF-HR-12 của xlsx HR-Workflow-AI-v02 (--finish), không hand-edit draft",
   "ref": "docs/_handoff/hr-12-bhxh-decrease-resigned-stage-2-done.md"},
  {"kind": "capability", "owner": "agentos",
   "text": "thiếu kỹ năng gộp exceptions của row_rule_check về cột ghi_chu theo khóa dòng (R-5 cột AJ)",
   "ref": "docs/specs/hr-12-bhxh-decrease-resigned.html"},
  {"kind": "data", "owner": "data_owner",
   "text": "bảng mã BO (shopOrganCode → regionCode) hiện synthetic",
   "ref": "docs/specs/hr-12-bhxh-decrease-resigned.html"},
  {"kind": "data", "owner": "data_owner",
   "text": "bảng MA_VUNG (regionCode → mã vùng BHXH) hiện synthetic",
   "ref": "docs/specs/hr-12-bhxh-decrease-resigned.html"},
  {"kind": "file", "owner": "business",
   "text": "file mẫu D02-LT có marker hiện synthetic (services/tests/fixtures/workflow_golden/files/d02lt-decrease-marked-template.xlsx); cần file mẫu thật của HR",
   "ref": "docs/_handoff/hr-12-bhxh-decrease-resigned-stage-2-done.md"}
]
```
`inside.list_resigned_employees` not on aegis is deliberately NOT declared (the tool derives it from the registry).

## `scripts/wf_readiness.py --workflow wf_hr_12 --json` — before → after

Before: `by_status {missing: 1, unknown: 7, ok: 15}`, exit 1. After: **`{missing: 6, unknown: 7, ok: 15}`**, exit 1. The 5 new `missing` gaps, with layer/owner as the tool maps `kind`:

| subject | layer | owner | evidence |
|---|---|---|---|
| `declared_gaps[0]` | structure | builder | v2 cần 9 bước mới … |
| `declared_gaps[1]` | skill | agentos | thiếu kỹ năng gộp exceptions … |
| `declared_gaps[2]` | table | data_owner | bảng mã BO … synthetic |
| `declared_gaps[3]` | table | data_owner | bảng MA_VUNG … synthetic |
| `declared_gaps[4]` | file | business | file mẫu D02-LT … synthetic |

Unchanged non-ok: `tool/unknown` ×4 (`inside.list_employee_changes verified_against`, `mcp_endpoints[inside,ci]`, `mcp_servers[fptshop|long_chau,inside]`), `env/unknown` ×3 (`AGENTOS_MCP_AEGIS_BASE_URL`, `mcp_credentials[fptshop|long_chau,inside]`), `test/missing` `e2e_lane`.

## Exit gate (commands run)

- Offline pytest `test_s1d_finish.py test_s2_h6_pack.py test_s2c_data.py test_dwf_pack_lint.py test_dwf_worker_pack_schema.py`:
  - **before**: `1 failed, 122 passed, 2 skipped, 1 error` — FAILED `test_s1d_finish.py::test_an_omitted_last_step_is_dropped_and_nothing_else_moves` (pre-existing, AMS W1 "cannot omit s04_jira_add_comment"); ERROR `test_s2_h6_pack.py::test_installs_in_both_tenants_and_publishes_only_once_bound` (needs `pg_store`, not run).
  - **after**: `1 failed, 123 passed, 2 skipped, 1 error` — **same two names**; +1 = the new test.
  - (`test_dwf_pack_from_template.py` is not in this gate's list; stage 1A's other two reds live there.)
- `uvx ruff check services/tests/test_s1d_finish.py` → All checks passed.
- `scripts/pack_lint.py services/runtime/workforce_seed/packs/hr-h6-social-insurance.json` → `OK (0 finding(s))` before and after.
- `scripts/secret-scan.sh` on the 3 files → CLEAN.
- Not run (needs PG): the `pg_store` test above. Not run: `--template … --finish` / `test_the_shipped_finished_packs_are_a_fresh_finish` (xlsx local-only, skipped) — when B's workbook is on a machine, `--check` must return rc 0 for this pack (expected: the overlay only adds values).
