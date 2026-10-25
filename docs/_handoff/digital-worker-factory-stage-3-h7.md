# digital-worker-factory — Stage 3 H7 "Hỗ trợ CBNV" (WF-HR-05 → kb_chat, WF-HR-10, WF-HR-11) — 2026-10-25

> Worktree `tmp/wt-factory-lib`, branch `feat/digital-worker-factory-lib`. Nothing committed. No kind.
> Harness: **Validation** (deterministic compare / merge, golden gate) · **Governance** (every L3 write after an
> `hr.approver` approval; import only on a matched certificate; both workflows held `tested`) · **Security**
> (children's data minimised to 2 fields, no model call, data classes declared for the GOV2 guard) ·
> **Orchestration/Context** (HR-05 left to the KB cascade by declaring no label).

## Workflows
| Workflow | Steps (generated) | Status | Why / what is missing |
|---|---|---|---|
| WF-HR-05 reset pass / Authen | none | — (not a workflow) | B OQ-WLhr-2: guidance answered on `kb_chat`. Generator emits no step; pack declares no label; both H7 workflows carry reset-pass/Authen **negatives**; route test below. |
| WF-HR-10 Thông tin Fsmall | s01 list_uploads → s02a get_dependents → s02b keyed_reconcile → s03 report → s04 send_employee_message (L2) → s05 approval → s06 import_dependents (L3) | **tested** | **No certificate OCR part**: row HR-10#1 "OCR giấy khai sinh" is mapped to `long-chill.list_uploads` only (Wave L P2: `uploads[].file_ref` not reached by the materialise rule). The certificate fields are a required run input `certificate {full_name, birth_date}` (HR reads the image) until the generator adds the OCR part ⇒ not published. |
| WF-HR-11 Noti EHO | s01 uploaded_table_intake → s02 column_derive (mail merge) → s03 approval → s04 eho.upload_content (L3) | **tested** | **No producer of the EHO-format content FILE**: `upload_content` needs `content_ref`/`audience_ref` refs; no step turns the merged rows into a file, and EHO's import format is undefined (template HR-11 TT4). s04 runs only when both refs are given as advanced inputs, else skipped with a reason (degraded). |

Authored values (overlay `packs/authoring/hr-h7-employee-support.json`): owner/requested_by `khoipd`; `ho_shared [fptshop,
long_chau]`, `tenant_params` `{}` per tenant (no tenant-specific value in the template); approver `hr.approver` (realm
stand-in for "HR QHLĐ"); WF-HR-10 inputs `employee_id, campaign, since, certificate`; compare keys `[full_name,
birth_date]`, `compare_fields []`, tolerance 0; report `ket-qua-kiem-giay-khai-sinh.xlsx`; message text without child data;
import guard `s02b_compare.reconciled.0._match == 'match'` + degrade reason, records = the 2 certificate fields only.
WF-HR-11: upload table columns `ma_nv, ho_ten, chi_tiet, mau_noi_dung` (placeholders `{ho_ten}`, `{chi_tiet}`);
derivations `thieu_truong` (missing field ⇒ reason, sheet "Thiếu trường … không tạo dòng đó, báo HR") and `noi_dung`
(`text_replace`, null when a field is missing). Intent ≥ 8 vi + 5 negatives per workflow.

## Children's data (HR-10) — same rules as the finished WF-HR-08 (H6)
Fixed minimal field list in the pack (2 compare keys, 2 imported fields), read-only Inside read used only for the
comparison, no model call (when the OCR part comes: the template's 3 fields, threshold in the definition, self-hosted
vision tier), `data_classes [employee_personal_data, children_data]` ⇒ GOV2 guard + `sensitive` retention, the message to
the CBNV carries no child data, write (L3) only after HR approval. RAI record `docs/governance/rai/hr-h7-employee-support.json`
signed khoipd 2026-10-25 (conditions: DPIA extended to H7, OCR part, EHO format).

## Gates (real output)
- Stem-scoped `--check` (generator functions in-process, only my stem; the orchestrator's note): `drift: none` rc 0.
  Whole-repo `pack_from_template.py --check` at the time of the run: **rc 0** (0 drift lines).
- `pack_lint.py packs/hr-h7-employee-support.json --json` → `"ok": true, "findings": []`.
- Goldens on the shared fake engine: `wf_hr_10` (4 cases) and `wf_hr_11` (2 cases) **exit 0 in fptshop and long_chau**
  (decision_strict 1.0, evidence 1.0, unapproved_writes 0, pii 0); each `_broken` **exits 1**.
- PG :5434 (mutex): seed installs both workflows in both tenants as `tested`; publish refused `mcp_credential` → bind
  (wf_hr_10: 4 usages, wf_hr_11: 1) → `published`.
- Tests: `test_s3_h7_pack.py` + `test_s3_h7_route.py` + `test_s3_h7_golden.py` → **`32 passed in 12.56s`**.
- ruff clean; `legacy_name_gate.py` rc 0; `secret-scan.sh` on all 10 files `BLOCK=0 WARN=0 INFO=0 CLEAN`.

## HR-05 intent/route test (`test_s3_h7_route.py`)
Real T0 rule `intent.router.decide` over the corpus of EVERY finished worker pack (bag-of-folded-words embedding double):
5 synthetic reset-pass/Authen turns ⇒ `kb:default` (`kind_of` = `kb_answer`); every H7 example routes to its own
workflow (no other worker in the margin); no H7 negative routes to its own workflow; a pack cannot declare a `kb:` label.

## Red-on-revert (overlay mutated → finish → tests → restored → 31 passed, `--check` drift none)
import guard removed → **6 failed** · upload guard removed → **2 failed** · reset-pass phrase added as a WF-HR-11
positive → **2 failed** · child name in the CBNV message → **1 failed**.

## Files
New: `packs/authoring/hr-h7-employee-support.json`, `packs/hr-h7-employee-support.json` (written by the stem-scoped
finish), `services/tests/fixtures/workflow_golden/wf_hr_{10,11}{,_broken}.jsonl`, `services/tests/test_s3_h7_{pack,golden,route}.py`,
`docs/governance/rai/hr-h7-employee-support.json`, this handoff. Draft untouched; no shared file edited.

## Integration requests
1. **Generator (owner: H2 agent this stage)** — an `extractor` row on an MCP read that returns file refs (HR-10#1,
   `long-chill.list_uploads.uploads[].file_ref`) gets the document parts after the read (`document_text_extract` +
   `document_ocr_fields`, as WF-HR-08 #2.1/2.2), per upload; then WF-HR-10's `certificate` input becomes the OCR output.
2. **Generator** — a `dataset_sink` row on an MCP write that takes file refs (HR-11#4 `eho.upload_content`) after a
   transform needs a file part (`table_report_file`) producing the ref; `content_ref` then binds to it.
3. **Generator (P2)** — WF-HR-10 order: template puts "Trả kết quả cho CBNV" (L2) BEFORE the HR approval; consider the
   notify after the approval (as WF-HR-08 s06b), so the CBNV hears the decided result.
4. **Intent golden (owner of `fixtures/intent_golden/factory*.json*`)** — f-0067..f-0071 and f-0096 still label HR-05
   `workflow:wf_hr_05`/`status:wf_hr_05`, and `factory_scenario.json` lists `wf_hr_05` in pack H7; after OQ-WLhr-2 they
   should be `kb:default` (and the scenario entry removed).
5. **Golden format (scorer owner)** — `expect.evidence` must be non-empty with tools; a case whose conclusion needs no
   tool call (WF-HR-11 rejected / no-ref path) cannot be a golden case — covered by direct engine tests instead.
6. **DPIA** — extend `docs/governance/dpia/hr-pilot-2026-10.md` to H7 (children's data) before real data.

## New debt (orchestrator to ledger)
- **P2** WF-HR-10 guard sees only `reconciled.0`: a CBNV with 2 children on Inside whose certificate matches the 2nd
  child sorts a `missing_left` row first ⇒ no import (safe false negative, degraded). Needs a "any row match" guard /
  filter step (same class as H6 P3).
- **P2** `reconcile` output carries Inside's `parent_names` into the report file (not compared, not imported) — a column
  select step would drop it.
- **P3** WF-HR-11 template text must be a column of the uploaded table: a definition param cannot take a per-run `${…}`
  (H6 P3), so the template cannot be a separate run input.
- **P3** `long-chill.list_uploads` read in WF-HR-10 is evidence only (no per-employee filter in the tool contract).

## Versions
No new dependency; Context7 not used (no library API) — `unverified`.
