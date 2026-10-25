# digital-worker-factory — Stage 2 slice S2b (platform gaps from the HR pilot) — 2026-10-25

> Worktree `tmp/wt-factory-s2`, branch `feat/digital-worker-factory-s2` @ `07a9c939` (on top of the
> uncommitted S2a slice). Nothing committed. No kind.
> Harness: **Context** (a later step gets the real rows / text behind a ref) · **Tool** (3 generic
> definitions, 2 op kinds) · **Validation** (caps, schema check, deterministic continuity, 0.95
> threshold) · **Security** (one object-store door, platform bucket only, OCR only on a self-hosted
> vision tier, redaction fail-closed before the field model) · **Governance** (unverified field ⇒ person).

## Result (exit gate)
- **P1 refs → tables:** WF-HR-02's generated comparison (`s04a list_payroll_rows → s04b ref_table_read
  → s04c keyed_reconcile`) runs on the real in-process `Executor` with the PUBLISHED definitions, the
  read on the real mock contract (`rows_ref = minio://mock/payroll/2026-10-mock.csv`) and the synthetic
  CSV in the in-memory object store: buckets `match / mismatch / missing_right / missing_left` on real
  rows; a payroll file lacking a declared column stops the run loud.
- **P1 attachments → OCR:** WF-HR-08's generated `s01b get_ticket → s02a document_text_extract →
  s02b document_ocr_fields` runs on the executor: SSC attachment (PNG built in-test) → KB OCR path
  (vision gateway doubled, 1 call) → anchors `source: ocr` → fields → `review.route = auto` when every
  required field is verified, `human` with `below: ["ngay_nghi"]` when the OCR text lacks it.
- **HR-08 continuity:** `interval_continuity` (generic, deterministic) + generator rule from the Bước
  condition ("đứt quãng"); WF-HR-08 draft = `… list_leave_records → interval_continuity (rows bound
  to leaves) → keyed_reconcile …`.
- 3 definitions trialled by the maintainer CLI and **published in fptshop + long_chau**, same
  `definition_hash`. `pack_from_template.py --finish --check` **rc 0**; `pack_lint` library packs
  **0 findings**. Mapping report: steps 433 → **436**, mapped 292 → **295**, cần skill mới 93.

## Definitions (all `1.0.0`, published, `ho_shared [fptshop, long_chau]`, credential none, L0)
| id | pack (version) | skill_type / op | params | key |
|---|---|---|---|---|
| `ref_table_read` | `library-table` 1.2.0 → **1.3.0** | fetch / `read_ref` (table) | `columns` (schema check), `max_rows?`=50000 (≤200000) | `fetch:đọc bảng từ tệp tham chiếu` |
| `interval_continuity` | `library-table` 1.3.0 | transform / `interval_continuity` | `keys`, `start_field`, `end_field`, `end_inclusive?`=true, `allowed_gap_days?`=0 | `transform:kiểm tra khoảng ngày liên tục` |
| `document_text_extract` | `library-text` 1.1.0 → **1.2.0** | fetch / `read_ref` (document) | `max_files?`=10 (≤50) | `extractor:đọc chữ từ tệp đính kèm` |

Contract cases: `packs/trials/library-table.json` (+2), `packs/trials/library-text.json` (+1, a
synthetic text-layer PDF as base64 — new case key `objects`).

## Contracts / shapes
- **Ref** (`services/runtime/object_refs.py`): `minio://<bucket>/<key>` | `s3://<bucket>/<key>`; refused:
  other scheme, empty/absolute key, `''`/`.`/`..` segment, `\`, control char, **bucket ≠ platform bucket**
  (`get_s3_bucket`). Bytes via `activities._s3.download_bytes_from_s3(key, max_bytes=25 MiB)` (the one
  metered client). Trial: `extra["ref_objects"][ref]` only (never the store).
- **op `read_ref`** (`operation_kinds.schema.json` `params_read_ref`): `{content_kind: table|document,
  format: auto|csv|xlsx, columns[] (required for table), max_rows 1..200000, sheet, max_files 1..50}`.
  - table → `pandas.DataFrame` via `csv_io.read_csv_robust` / `read_excel_robust`; > max_rows ⇒ refuse
    (never truncate); missing column ⇒ `OperationError` with `available_columns` (header only).
  - document → input ref str | `{ref, mime}` | list | frame with `ref` column (records seam). Output
    `DocumentEnvelope` (`make_envelope`): `text` = `<!-- attachment: i -->` / `<!-- page: N -->` blocks;
    `metadata = {format: "attachments", attachments: [{index, filename, media_type, pages, sha256,
    ocr_pages[]}], anchors: [{attachment, page, start, end, source: text_layer|ocr|simulated}],
    ocr_low_text_pages: [{attachment, page}]}` (`start/end` = char offsets in `text`).
  - Media: pdf / png / jpeg (magic bytes checked) / docx / html / md (`materialize_document`).
- **op `interval_continuity`** (`params_interval_continuity`): output one row per key (first-appearance
  order): `keys…, intervals, first_start, last_end, covered_days, continuous, gap_count, gap_days,
  gaps[{after, before, days}]`. **Rule:** inclusive (default) — contiguous when `next.start = end+1`,
  gap `= next.start − end − 1`; exclusive — contiguous when `next.start = end`, gap `= next.start − end`;
  overlaps merge; gap ≤ `allowed_gap_days` listed but continuous. Bad/empty date, end < start, missing
  column ⇒ fail loud (row index, no cell value).
- **Op families** (`skill_types.SKILL_TYPE_OP_FAMILY` ↔ `intake_mapper._OP_KIND_TO_SKILL_TYPE`):
  fetch += `read_ref`, transform += `interval_continuity`.
- **Data flow** (`workforce_seed/data_flow._ACCEPTS`): a `document` input now accepts a `document`
  value (a reader's output) — was refused at install ("document expected, the binding yields a document").

## Generator rules (config data, `scripts/_pack_from_template_config.json`)
- **materialise** — `flow.ref_output` (MCP READ part whose definition outputs a name in
  `materialise.<table|document>.refs`: `rows_ref, dataset_ref` / `attachments, cv_file_refs, file_ref`)
  followed by `flow.consumes` (non-MCP part with a `table`/`document` DATA input) ⇒ reader part inserted
  (`parts._materialise`), also across rows (`wf_ctx["pending_ref"]`; a person row in between clears it).
  Reader `inputs` = `{ref|attachments: "${<producer>.<ref output>}"}` (`wrapped_refs` ⇒ `[{ref}]`);
  consumer's single input of that kind (or `consumer_inputs`: `keyed_reconcile → right`) bound to the
  reader output. IDs follow the part scheme (`s04b_read_rows`, `s02a_read_text`).
- **continuity** — `flow.asks_continuity`: row type ∈ `continuity.row_types` and the Bước condition
  contains `condition_words` (`đứt quãng`, `xuyên suốt`) ⇒ `interval_continuity` right after the row's
  table source, `rows` bound to it. HR template now has `templates[].conditions` (Bước, `ID use case`,
  `TT`, `Điều kiện / Nếu sai →`) — only H4/H6 drafts changed; AMS finished packs unchanged.

## Files
| File | Change |
|---|---|
| `services/runtime/object_refs.py` | **new** — ref parse/validate + capped read (one door) |
| `services/runtime/operations/read_ref.py`, `_ref_document.py` | **new** — `read_ref` op (table / document) |
| `services/runtime/operations/interval_continuity.py` | **new** — op |
| `services/runtime/operations/__init__.py` (+2) | register the two ops |
| `packs/library-table.json`, `library-text.json`, `trials/library-{table,text}.json` | 3 definitions + cases |
| `scripts/_pack_from_template_{flow,parts,build}.py`, `_config.json` | the two rules (build 499 ≤ 500) |
| `packs/drafts/hr-h4-*.json`, `hr-h6-*.json`, `docs/_handoff/…-stage-0b-gen-mapping.md` | regenerated |
| `services/tests/test_s2b_{support,refs,document,intervals,gen,library_defs}.py` | **new** tests |

**Outside my list (minimal, please review):**
- `services/runtime/specs/schemas/operation_kinds.schema.json`: kind enum + `params_read_ref`, `params_interval_continuity`.
- `services/runtime/skill_types/__init__.py` (+2), `services/runtime/ai/intake_mapper.py` (+2): op families.
- `services/runtime/skills/contract_trial_cases.py` (+12): case key `objects` → `extra["ref_objects"]`.
- `services/runtime/workforce_seed/data_flow.py` (1 line): document ← document.
- Pinned tests updated to the deliberate change: `test_op_family.py` (2 asserts),
  `test_s2a_gen.py` (2 expected shapes), `test_s2a_library_defs.py` (pilot kinds).

## Tests (PG :5434, mutex, `-n 0`)
- `test_s2b_*` → **`68 passed in 17.13s`** (refs 22 · document 14 · intervals 14 · gen 8 · library_defs 10).
- Broad regression (141 files: s1*/s2*/dwf/workflow_golden/workforce_seed/seed_worker/op/extract/
  contract/document/interpreter/data_flow/mcp/kb_ocr/pack_lint/…): **`2465 passed, 9 skipped`**, 8 red
  first run → 7 fixed (pinned shapes above + a `Flow()`-without-config bug in my `after_step`, fixed),
  re-run of the affected files `79 passed`. Remaining red **pre-existing on clean HEAD 07a9c939**
  (detached worktree, removed): `test_dag_validator::test_activate_flow_strict_outputs_default_off_allows_untyped`.
- `ruff` clean; `secret-scan.sh` on new/changed files `BLOCK=0 WARN=0 INFO=0 CLEAN`.

## Red-on-revert (probe applied, `test_s2b_*` run, restored → 68 passed)
ref rule off → 3 failed · continuity rule off → 1 · `forget_ref` no-op → 1 · document←document
acceptance reverted → 2 · self-hosted vision gate off → 1 · no thin-page OCR → 9 · bucket check off → 1 ·
row cap off → 1 · inclusive rule → exclusive → 4 failed + 4 errors · case `objects` not passed → 4+4 ·
schema check off → 3.

## Autonomous decisions
- **New op kinds instead of `fetch` + new source**: a fetch `source` would enter the fetch-source
  dropdown/canonicalizer/synthesizer paths; `read_ref` reads only the platform's own store, so it is
  a separate fetch-family kind (the "no second MCP op kind" invariant holds). `dataset_source` was not
  reused: it reads catalog period datasets (L3), not an object ref.
- **Platform bucket only** — a tool answer never makes the platform read a foreign store.
- **OCR gate = vision tier provider must be `openai_compat`** (pixels cannot be redacted); text is
  redacted fail-closed by the `extract` op of the consuming definition.
- Every page without a text layer is OCR'd (differs from KB's "keep serviceable doc on text layer"),
  short OCR pages are kept + flagged; a document with no text at all fails loud.
- Generator binds the consumer only when unambiguous (single input of the kind, or config).

## Fix round (orchestrator decisions 2026-10-25: OQ-S2b-1, OCR P2, `_s3` log P3)
1. **Tenant isolation (OQ-S2b-1, P1) — closed.** Reused the ONE tenant key convention
   `tenants/<tenant_id>/…` (`services/infra/object_key_scope.require_tenant_scoped_key`, TD-0198).
   - `object_refs.require_tenant_ref` / `read_ref_bytes`: the ref key must be under the RUN's tenant
     (`extra["tenant_id"]` / `tenant_of`; a trial = tenant `trial`) — other tenant, lookalike id, bare
     prefix, KB/platform area, no tenant ⇒ `RefError` before any read. Every ref consumer goes through it.
   - Servers learn the tenant: client hub sends **`X-AgentOS-Tenant: <policy.tenant_id>`** on every
     call (`mcp_client_hub.call_tool`, constant `object_key_scope.TENANT_HEADER`); the name is in
     `mcp_credentials_resolve.RESERVED_HEADERS` (a credential header cannot spoof it).
   - SDK `connectors/agentos-mcps-template/sdk/agentos_mcp_sdk/refs.py` (**new**, no helper existed):
     `object_key/object_ref(headers, server_key, *parts, bucket)` → `minio://<b>/tenants/<t>/mcp/<server>/…`,
     no/unclean tenant or part ⇒ `ToolFailure invalid_arguments`; SDK mock mode renders `{tenant}`.
   - Mock: every fixture ref is `minio://mock/tenants/{tenant}/mcp/<server>/…` (9 fixtures);
     `run_call(…, tenant=)` renders it from the header (both transports); no tenant ⇒ placeholder stays ⇒
     platform read refused. `MockMcp` (test support) passes the activity's tenant.
2. **OCR page images (P2) — closed.** `services/runtime/workflow_ocr.py` (**new**):
   `page_key` = `tenants/<t>/workflow-ocr/<run_id>/<hash>/page-NNNN.jpg` (via `pdf_ocr.ocr_pdf_to_markdown(page_key=…)`,
   new optional kwarg; KB default unchanged). Retention `workflow.ocr.retention_days` (int 1–365, default 30,
   `tenant_config`, same `SettingDef`/row shape as intent settings). Admin API `GET/PUT /admin/workflow-ocr-settings`
   (`routes_admin_workflow_ocr_settings.py`, `admin_flags.manage`, audit `admin.workflow_ocr_setting.set`,
   mounted in `routes_admin_flags`), OpenAPI + regenerated TS/Py clients, Portal panel **"Ảnh OCR chứng từ"**
   (`WorkflowOcrSettingsPanel.tsx` + `adminWorkflowOcrSettingsApi.ts`, on `/admin/settings`), user guides VN+EN.
   Daily job `job:workflow-ocr-expiry` (cron `30 2 * * *` Asia/Ho_Chi_Minh, overlap SKIP) →
   `WorkflowOcrExpiryWorkflow` → `run_workflow_ocr_expiry_daily` (claims `(workflow_ocr_expiry, day)` in
   `scheduled_job_days`) → `expire_page_images` (per tenant prefix, `LastModified < now − retention`).
   Registered through `DAILY_JOB_ACTIVITIES` / `TRIGGER_WORKFLOWS` / `arm_daily_jobs` (already spread in
   `worker.py` — worker.py itself unchanged). Audit `workflow.ocr`: `{action: ocr, pages}` per OCR'd document,
   `{action: expire, deleted, retention_days}` per tenant with deletions.
3. **`_s3` reader log (P3) — closed.** `download_from_s3` / `download_bytes_from_s3` log `sha256:<12>` of the key.

**Fix-round tests:** `test_s2b_tenant.py` (13), `test_s2b_ocr_retention.py` (12, incl. API round-trip + audit,
expiry, once-a-day), `test_s2b_*` total **`96 passed`**; vitest `WorkflowOcrSettings.test.tsx` 4 + intent 5 passed;
tsc + eslint clean. Regression (173 files incl. mcp/kb ocr/uc10/s3/admin/contracts/daily jobs) **`3069 passed,
9 skipped`, 3 red — all pre-existing**: `test_dag_validator::…allows_untyped` (proven on clean 07a9c939),
`test_sot_guard` / `test_config_sot_p5_clean` (offenders `kb_faq_golden_run.py:339`, `kb_faq_golden_build.py:245`,
pre-existing per W3-fix2). `--check` rc 0, library lint 0, ruff clean, size ceilings kept, scan CLEAN.
Red-on-revert (each reverted → red): tenant scope 8 · hub header 1 · reserved header 1 · SDK tenant check 2 ·
mock render 3 · KB prefix for OCR 1 · retention read 1 · expiry cutoff 1 · `_s3` key log 1 · OCR audit event 1.

**Also touched (fix round):** `services/infra/object_key_scope.py` (+5), `runtime/tools/mcp_client_hub.py` (net 0),
`mcp_credentials_resolve.py` (+1), `knowledge/pdf_ocr.py` (+6), `activities/_s3.py` (+8), `triggers/daily_jobs.py`,
`triggers/workflows.py`, `tools/mcp_mock/{__init__,server}.py` + fixtures, SDK `server.py`/`__init__.py`,
`test_dwf_trigger_daily_jobs.py` (arm test now 2 schedules), `test_s1c_data_support.py` (MockMcp tenant),
`intake_mapper.py`/`skill_types/__init__.py` reflowed to stay at their legacy ceilings.

**Remaining debt / notes:**
- **P2** `X-AgentOS-Tenant` must be forwarded by agentgateway on the gateway path (verify on kind;
  without it servers refuse to build refs — fail closed, not silent). `mcp` SDK not installed in `.venv`:
  SDK/mock **server** wiring is ruff+compile-checked only; the pure parts are tested.
- `lint-guardrails` legacy-name BLOCKs are in S2a files (`library-report.json:7,119`, `test_s2a_gen.py:42`,
  `test_s2a_library_defs.py:149,194` — the word "agent"), not in S2b files.

## Open questions (B)
- ~~OQ-S2b-1~~ decided by the orchestrator: `tenants/<t>/…` (see fix round).
- **OQ-S2b-2** Weekends/holidays in "xuyên suốt": `allowed_gap_days` is the generic knob; a calendar-aware
  rule needs a working-day table.

## New debt (orchestrator to ledger)
- ~~P1 tenant-scoped ref keys~~, ~~P2 OCR images under KB prefix / no retention~~, ~~P3 `_s3` key log~~ — fixed (fix round).
- **P3** the vision call's `ai_invocations` feature label is still `kb.ocr` (audit event is `workflow.ocr`).
- **P3** Temporal engine not exercised by a test for `read_ref` (parity by construction: both engines call
  `specs.run_skill_spec_exec.execute_skill_spec_step`).
- **P3** Drafts: `keyed_reconcile.left` / `interval_continuity` params remain TODO_AUTHOR (author binds).

## Integration requests
1. CI seeding: `library-table` 1.3.0, `library-text` 1.2.0 (seed `--owner-sub` → `maintainer_cli trial` →
   seed `--maintainer-sub`), after S2a's packs.
2. Spec §Tasks T-20/T-21: S2b platform gaps ✅ (this slice); TECHDEBT: close S2a's two P1 refs/OCR rows
   and OQ-S2a-2 with this evidence.

## Versions
No new dependency (pandas, openpyxl, pymupdf 1.28.2, psycopg as pinned); Context7 not used (no new
library API) — `unverified`.
