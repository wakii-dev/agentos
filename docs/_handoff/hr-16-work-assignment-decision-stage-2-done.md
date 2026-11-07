# hr-16-work-assignment-decision — Stage 2 agent D done (T-4: G-2 split_by + template_report_fill@1.3.0)

Plan: `docs/specs/hr-16-work-assignment-decision.html` §Design G-2. Branch `feat/1930-hr-16-work-assignment-decision`. No commit.

## Files
- `services/runtime/report_delivery/capabilities.py`: `DeliveryRequest.split_by`, `SPLIT_PLACEHOLDER`, `_split_by` (shape check), duplicate-name check skipped for a split deliverable (389 lines).
- `services/runtime/operations/report.py`: `REPORT_SPLIT_MAX_FILES = 500`, `_name_part`, `_memoized`, `_render_requested` (288 lines).
- `services/runtime/specs/schemas/operation_kinds.schema.json`: `params_report.deliverables.items.split_by`; template `else` branch now requires only `input` (a .docx template has no `sheet`; xlsx fill without `sheet` still fails loud in the writer).
- `packs/library-report.json`: `template_report_fill@1.3.0` (1.2.0 + optional `split_by`; `sheet` now optional for .docx); `packs/trials/library-report.json`: 1.3.0 contract case + refuse case.
- `services/tests/test_report_split_by.py` (new, 21 tests); `test_s2a_library_defs.py`: key `report:điền mẫu theo ô` now resolves to 1.3.0.

## Deliverable shape
`{"channel":"download","format":"docx|xlsx|csv|…","filename":"QDPC_{shopCode}_{ngay_file}.docx","split_by":"shopCode","template":{"input":"…","mode":"marker"}}`

## Rules
- `split_by` only with `channel: download`; `filename` must hold a `{column}` placeholder; not with `update_by_key`.
- Groups in first-seen order; one `RenderedDelivery` per group (each becomes an artifact via the existing materialize path).
- `{column}` value → `PurePosixPath(...).name`, unsafe chars → `_`, `..` runs → `_`, leading dot stripped; empty / `.` / `..` ⇒ fail loud. Two groups with the same name ⇒ fail loud.
- Missing split or placeholder column ⇒ fail loud naming it. More than 500 groups ⇒ fail loud. 0 rows ⇒ no file + warning.
- docx template: split/name columns that are not `{{cells}}` of the template are dropped from each group's frame before fill (so they need no cell). xlsx marker is unchanged, so its split column must be a marker.
- Template is read once per split (memoized loader, one `record_use`).
- 1.0.0–1.2.0 untouched; `definition_hash` tests for 1.0.0/1.1.0 still pass.

## Results
- Local: `test_report_split_by.py test_report_delivery.py test_s2a_library_defs.py test_template_docx_marker.py test_template_marker.py` → **139 passed, 1 error** (error = `pg_store` fixture absent with `--noconftest`; needs EKS PG).
- ruff on changed py files: clean. `lint-guardrails.sh` whole-repo: 1 BLOCK, `test_mcp_catalog_aegis.py` 859 LOC > 800 (not my file, another stage-1 agent).
- EKS gate: `kube context eks-agentos-dev not found (KUBECONFIG=/Users/llg94th/.kube/agentos-eks-dev.yaml)`; not run.
