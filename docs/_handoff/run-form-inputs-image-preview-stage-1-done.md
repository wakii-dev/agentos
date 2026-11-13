# run-form-inputs-image-preview — Stage 1 done

## Agent F (FE) — T-2 (R-1, R-2, R-3 FE, R-4, R-5, R-6 FE) + T-4 (R-7)

### What the run form shows now (input list of `wf_ams_inc_15_1`, 45 declared inputs)
One place decides: `services/ui-v2/src/pages/workflowRunInputs.ts::runFormSections`.
- **Main section:** `issue_key` *Mã ticket Jira* (required — its derive is `from_url` only, which needs the typed value itself, so it stays required) ·
  `project_key` *Project Jira* (optional on the form, hint "Để trống để tự lấy từ Mã ticket Jira.") ·
  `issue_type` *Loại ticket* (optional, hint "Để trống để tự tra theo Mã ticket Jira trên hệ thống nguồn.") ·
  `order_code` *Mã đơn hàng* (required) · `customer_phone` *SĐT khách hàng* (optional).
- **"Tuỳ chọn nâng cao"** (`<details>`, closed; auto-open when a field inside has an error): `pl` *PL do AMS kết luận*.
- **Hidden + never submitted:** the 39 `handoff_only` (+ `advanced`) inputs.
- Rules: `handoff_only` ⇒ dropped; derivable = `x-agentos-derive` with `from_slot` or a non-empty `from_tool` ⇒ `required:false` client-side
  (blank is omitted from the payload → server derives); placement by the DECLARED flags: `advanced && !required` ⇒ advanced section,
  `advanced && required` ⇒ main. Derive hint source = label of `from_slot.slot`, else of the first `{slot.x}` in `from_tool[].args`, else generic.
- Server 422 item with `reason: "derive_failed"` ⇒ the server `msg` under that field (fallback copy `work.workflows.run.derive-failed`).
  Boundary checked against agent A's `_run_form_derive._field_error` (`{loc, msg, type, key, reason}` inside `HTTPException(422, errors)` ⇒ `{detail:[…]}`) ✅.

### Components / files changed (services/ui-v2/src)
- `pages/workflowRunInputs.ts` (+`isHandoffOnly`, `isDerivable`, `deriveHint`, `runFormSections`), `pages/WorkflowRun.tsx` (sections, advanced `<details>`, derive_failed, only visible inputs submitted/validated; 239 LOC), `components/runs/TypedRunField.tsx` (+`extraHint` prop).
- Preview: `lib/artifactPreview/kinds.ts` (kind `image` for png/jpg/jpeg/webp by extension, or by `image/png|jpeg|webp` content type when no extension; SVG excluded; `imageMime`), `load.ts` (`ImageModel`), `source.ts` (`getBlob?` + `blobSource()` for sources served straight by the API; `getUrl` of such a source = blob URL revoked after 60 s), `fetchBytes.ts` (`getBlob` path with the same `MAX_PREVIEW_BYTES` cap ⇒ `too_large`, client error ⇒ `download_failed`), new `components/runs/preview/ImagePreview.tsx` (`<img>` from blob URL, alt = file name, revoked on close, decode error ⇒ `invalid_file`), `PreviewDialog.tsx` (image branch; `pdfError` → `renderError`).
- R-5: `RunResult.tsx` already passes `contentType={a.content_type}` to `ArtifactPreviewButton` → `previewKind` — no change needed (verified by test).
- R-6: `lib/approvalsApi.ts::approvalFileBlob(approvalId, fileId, signal)` → `call<Blob>('/approvals/{id}/files/{file_id}')` (BFF `/bff/api` base via `http.ts`); `lib/approvalPlannedActions.ts` (+`PlannedPreviewFile`, `PlannedAction.preview_files?`, `previewFilesOf` (drops malformed items), `approvalFileSource`); `components/approvals/PlannedActionsPanel.tsx` ("Tệp sẽ đính kèm" list, `FilePreviewButton` per file).
- `components/sessions/Modal.tsx`: open-modal stack — only the most recently opened modal handles Esc/Tab (the preview dialog opens INSIDE the approval decision dialog; before, Esc closed both).
- i18n: 6 new ids (`work.workflows.run.{advanced,derive-failed,derive-from-slot,derive-lookup,derive-generic}`, `work.approvals.planned.files`), EN in `src/i18n/en/work.json`, `vi.json` regenerated.
- Guides (R-7): `docs/guide/user-guide.html` new `#templates-run-form-compact` + image types in the result-preview callout + "Tệp sẽ đính kèm" bullet in `#approvals-planned`; `docs/guide/agentops-user-guide.html` new `#s5-run-form-compact` + image types in "Preview result files" + attached-files sentence in the approvals decision dialog paragraph.

### Tests (vitest)
- New: `pages/WorkflowRun.sections.test.tsx` (4: sections rule; handoff hidden + advanced closed + hints; run with ticket+order only, no handoff key, derived blank not sent; 422 derive_failed under the right field + aria-describedby), `components/runs/preview/ImagePreview.test.tsx` (8: kinds/mime, `<img>` alt + revoke, decode error, R-5 artifact image preview, oversize copy, blobSource cap / error / download URL revoke).
- Added: `PlannedActionsPanel.test.tsx` +2 (preview buttons call `approvalFileBlob("ap_x","f2",…)` and render the image; malformed `preview_files` ignored), `sessions/Modal.test.tsx` +1 (nested Esc closes only the top modal).
- Gate: `npm run check:fe` exit 0 (eslint 0 warnings, fe-tokens OK, fe-i18n OK 6290/6290, tsc, tsc e2e).
  `npm run test`: 2763 passed / 3 failed — `Approvals.test.tsx` R-13 summary title, `auditEventCatalog.test.ts` (#1675), `kbDocLabels.test.ts` sha256Hex;
  all 3 also fail on a clean `origin/ci` (30749639) worktree (baseline: 4 failed — the same 3 + `KbChat.test.tsx` persona greeting, flaky) ⇒ no net-new failure.
- `bash scripts/secret-scan.sh <touched files>` ⇒ CLEAN (BLOCK=0 WARN=0).

### Not verified / notes for stage 2
- Not run in a real browser / on CI (E2E is T-5): image rendering of a real evidence file, BFF passing binary bodies for the new route (same as the existing `/device-test-replays/…/screenshot` Blob call, so expected to work), the INC-15.1 form on live data.
- `auditEventCatalog.test.ts` scans BE source for audit event types; it is already red on baseline — if agent A added a new audit event for file preview, its label may be part of that list (check when the baseline red is fixed).
- Nested-modal fix relies on open order (a modal opened later is "on top"); two modals mounting in the same commit are not ordered — not a case in the app today.
- Placement decision: a required+advanced+derivable input stays in the main section (spec R-2 "bắt buộc không bao giờ bị giấu" read on the declared flag).

## Agent A (API) — T-1 (R-3) + T-3 (R-6 API)

### R-3 — derive at run start (`POST /v2/workflows/{id}/run`)
- Wiring: `services/api/routes_v2_workflows.py::v2_run_workflow` → `services/api/_run_form_derive.py::derive_run_inputs`
  (after `require_owned_uploads`, before `start_run`). Only when some input with `x-agentos-derive` is blank; otherwise
  no store / tenant lookup / read at all (so `/runs` and every caller with all inputs typed are untouched).
- ONE derive path: `derive_blank_inputs` calls the chat path's `slot_derive.prepare` (link pass) then
  `slot_derive.prepare_from_slots` (other-input pass) with `TurnReads` (one read per tool+args, the workflow's worker,
  read door `mcp_options.call_read` as the caller: bearer + username). No new helper in `intent/`.
  Typed values are `SOURCE_CALLER` (win; never offered to the deriver). Links are read from the text typed in the
  form's fields (so `from_url` fills only when the person pasted a link somewhere in the form). `handoff_only` inputs
  are never derived (`spec_from_input` drops them). Reads run in `asyncio.to_thread` (slot_derive is sync).
- A REQUIRED derivable input still blank ⇒ `HTTPException(422, [items])` (declaration order); an optional one stays blank.
  Item shape (= `CodedFieldError`, read by `serverFieldErrors`):
  ```json
  {"detail": [{"loc": ["body", "inputs", "issue_type"], "key": "issue_type", "type": "param_missing",
               "reason": "derive_failed",
               "msg": "Không tự lấy được «Loại ticket» từ «Mã ticket Jira» qua jira_get_issue: Em chưa đọc được «FADS-9» lúc này nên chưa biết «Loại ticket» — anh chị nhập giúp em."}]}
  ```
  Nothing to read from (e.g. `issue_key` blank, no link typed) ⇒ msg `Không tự lấy được «Mã ticket Jira» từ link anh chị dán vào form: chưa có giá trị nguồn để đọc — anh chị nhập giúp em.`
- `x-agentos-derive` survives `GET /workflows/{id}` enrichment and `/v2/workflows/{id}` (`shapes.workflow_detail` passes
  `inputs` verbatim) — checked on the W2 pack definition (`issue_key`, `project_key`, `issue_type` keep it). No change needed.
- Metric `agentos_run_form_derive_total{outcome=derived|failed|left_blank}` (+ the deriver's own `INTENT_SLOT_FILL`).

### R-6 — approval file preview
- Built where planned actions are built: `services/runtime/tools/approval_preview.py` (`attach_plan` / `plan_for_card`,
  `planned_actions` kept as the rows-only wrapper) + `services/runtime/tools/mcp_file_input.py::card_file_inputs`
  (`describe_file_inputs` now wraps it; same read, same text). `services/runtime/workflow.py` activity calls `attach_plan`.
- Which tools get `preview_files`: GENERIC — any planned action whose tool contract declares a TOP-LEVEL
  `format: agentos-object-content` argument (today `jira-files-write.jira_add_attachment`, e.g. W1-02
  `s06a_jira_add_attachment`, one row per `for_each` item) AND whose file the card could read (a run of this chain wrote
  it, within the declared `x-agentos-max-bytes`). A file the card cannot read gets no entry (and stays "không đọc được tệp").
  Row shape (key absent when the row attaches nothing):
  ```json
  {"step_id": "s06a_jira_add_attachment", "tool": "jira_add_attachment", "arguments": {"file": "payment-evidence.png (2.0 KB)", "...": "..."},
   "preview_files": [{"file_id": "3f9c…(32 hex)", "filename": "payment-evidence.png", "content_type": "image/png"}]}
  ```
  `file_id` = sha256(ref)[:32] (opaque); `filename` = the argument named by `x-agentos-filename-field` (else "tệp");
  `content_type` = sniffed from the stored bytes (png/jpeg/webp/pdf), else the declared mime if in the allow-list, else
  `application/octet-stream`.
- Server-side refs: payload key `_preview_file_refs = {file_id: {ref, max_bytes}}` (not rendered; an authored step
  payload's copy is popped in the activity before the platform writes its own). AUTONOMOUS DECISION (record in spec
  §Design): kept in the approval payload rather than a new table — the refs are the same strings the run's own
  inputs/outputs already carry for the same audience, and the endpoint re-checks everything (below), so a planted pair
  can never serve a file the approval's run chain did not write.
- Endpoint: `GET /approvals/{approval_id}/files/{file_id}` (`services/api/routes_approval_files.py`, mounted via
  `routes_approvals.router`; no `/api` prefix). Authz = the decide rule: `require_permission("approvals.decide")` +
  `routes_approvals._decidable` (tenant, assigned approver/assigned_sub, approver role, separation of duties — the
  initiator cannot preview). Unknown approval ⇒ 404; caller refused by a gate ⇒ that gate's 403; `file_id` not listed on a
  row / not held / digest ≠ id / not written by the approval's run chain / unreadable / over cap ⇒ 404 `file not found`
  (no key, no reason). Cap = min(tool's `x-agentos-max-bytes`, 20 MiB = FE `MAX_PREVIEW_BYTES`). Response = bytes,
  `Content-Type` sniffed (fallback the row's), `Content-Disposition: attachment; filename*=…` (same helper as artifact
  download), `X-Content-Type-Options: nosniff`, `Cache-Control: private, no-store`. Audit `approval.file_previewed`
  `{approval_id, file_id}`. BFF: no allowlist (`/bff/api/*` proxies every route) — no BFF change.
- Contracts: `contracts/openapi/agentos-core.yaml` covers neither `/v2/workflows/*` nor `/approvals*` ⇒ no contract change,
  `make contracts-gen` not needed.

### Files changed
`services/api/_run_form_derive.py` (new, 146) · `services/api/routes_approval_files.py` (new, 53) ·
`services/api/routes_v2_workflows.py` (174) · `services/api/routes_approvals.py` (+4 → 385, include router) ·
`services/runtime/tools/approval_preview.py` (189) · `services/runtime/tools/mcp_file_input.py` (261) ·
`services/runtime/workflow.py` (2196 ≤ baseline ceiling 2218) · tests `services/tests/test_run_form_derive.py` (new, 8) ·
`services/tests/test_approval_preview_files.py` (new, 11).

### Gates (offline, `--noconftest -o addopts=''`)
- New: 8 + 11 passed.
- Touched-module suites (20 files: mcp_file_input, approval_preview, approval_item_preview, intent_slot_derive,
  r3_gateway_slots, er2_run_execution_options, v2_upload_access, approval_auto_rules, approval_assigned_sub,
  ext_t10/t13 bindings, temporal_governance_gate, mr_f_hitl_idempotency, approval_no_guard_failclosed, tb_perm_approvals,
  mcp_person_pat, run_form_options, approval_decide_role_gate, approval_amendments, workflow_golden_fakes): per-file
  pass/fail/error LIST identical to a clean `origin/ci` (30749639) worktree (PG-needing tests error the same way there).
  `test_er2_run_execution_options` went red once on the branch (tenant read before checking anything was blank) — fixed
  (lazy tenant/store), now identical to baseline.
- ruff: all checks passed · `scripts/secret-scan.sh <files>`: CLEAN · `scripts/lint-guardrails.sh` (whole repo): nothing on these files.

### Not verified
- Anything needing PG / the app import (`test_run_form_options`, `test_approval_decide_role_gate`,
  `test_approval_amendments`, the PG halves of the suites above) — run `scripts/test-eks.sh` in stage 2.
- Real reads: `jira_get_issue` as the caller through aegis, a real MinIO evidence object through the endpoint, BFF passing
  the binary body — E2E on CI (T-5).
- FE `auditEventCatalog.test.ts` (already red on baseline, #1675) now also lists `approval.file_previewed` — add a label
  (`services/ui-v2/src/lib/auditEventCatalog*.ts`, FE scope) when that baseline red is fixed, or in stage 2.
- Existing approvals created before this change have no `preview_files` (no backfill) — only new cards show previews.

## Reviewer — Pass 1 (2026-11-13)

Senior review (G8) of the full branch diff vs `origin/ci` (base 30749639; newer ci commits touch none of these files).

### Findings (all patched)
| Sev | Where | Issue | Fix |
|---|---|---|---|
| P1 | `services/runtime/tools/approval_preview.py` (`PREVIEW_REFS_KEY`) / every approval read | `_preview_file_refs` (storage refs) returned by `GET /approvals`, `GET /runs/{id}` (`approvals`), chat approval cards, decide response — in `payload` AND the raw `payload_json` the store row also carries | ONE place: `Store._approval_view` → `approval_preview.strip_server_only(row)` (both keys); the files endpoint reads refs straight from the row via `approval_preview.held_refs(store, approval_id)`. Tests `test_every_approval_read_strips_the_server_side_refs`, `test_list_approvals_response_has_no_server_side_refs` (red when reverted). `store.py` 956 LOC = ceiling (one line merged). |
| P1 | `services/api/_run_form_derive.py` (required rule, `_declared`) | Used the chat rule "absent `required` ⇒ required" — the run path (`run_param_check`) and the form treat it as optional ⇒ 422 on a field the form calls optional (real case: `access_request` in a seed pack). `handoff_only` inputs with a derive (never sent by the form) were derived / 422'd | `_required()` = `required` truthy and not `optional`; `_declared` drops `handoff_only`. Tests `test_an_input_that_does_not_say_required_is_optional_like_the_run_form`, `test_a_handoff_only_input_is_never_derived_nor_refused` (red when reverted). |
| P2 | `services/ui-v2/src/lib/auditEventCatalogExtra.ts` | `approval.file_previewed` unlabelled | label vi + en (`admin.audit.event.approval-file-previewed`), `vi.json` regenerated (6291 ids, balanced). |
| P3 | `docs/guide/user-guide.html`, `docs/guide/agentops-user-guide.html` | said "people who may view or decide" open the files; the endpoint allows deciders only | wording fixed in both. |

### Boundary
| Contract | Producer | Consumer | Verdict |
|---|---|---|---|
| 422 derive item `{loc, key, type:"param_missing", reason:"derive_failed", msg}` in `{detail:[…]}` | `_run_form_derive._field_error` via `legacy_http_exception_handler` | `codedFieldErrors` (needs `type` string) → `serverFieldErrors` (key, `reason===derive_failed` ⇒ `msg`) | ✅ |
| `preview_files: [{file_id, filename, content_type}]` on a planned action | `approval_preview.describe_action` | `PlannedPreviewFile` / `previewFilesOf` (drops malformed) | ✅ |
| `GET /approvals/{id}/files/{file_id}` bytes | `routes_approval_files` (Content-Type sniffed, attachment, nosniff, no-store) | BFF `/bff/api/*` proxy: `arrayBuffer` → `Buffer` (not JSON-parsed), headers forwarded except hop-by-hop/encoding/length/set-cookie → `http.ts` `res.blob()` when not JSON → `approvalFileBlob` | ✅ |
| required semantics of derivable inputs | `_run_form_derive._required` (= `run_param_check`) | `runFormSections` (derivable ⇒ not required; `from_url`-only stays required) | ✅ after fix |

Checked, no finding: files endpoint default-deny (`approvals.decide` + `_decidable`: tenant, assigned approver, role, SoD), 404 for unknown/unlisted/digest-mismatch/foreign-run file, no path from user input, cap min(tool cap, 20 MiB); derive typed-wins, reads as caller, fail-loud 422, metric `agentos_run_form_derive_total`; FE handoff_only never submitted, advanced `<details>` closed, derivable not required, blob URLs revoked, SVG excluded; nested `Modal` Esc (whole vitest suite green apart from baseline reds).

### Tests
- pytest offline (`--noconftest`, 32 touched-module files + the 2 new ones, per-file): pass/fail/error lists IDENTICAL to a clean worktree at 30749639; new files 13 + 10 passed. PG-needing halves not run (use `scripts/test-eks.sh` before merge / T-5).
- vitest: branch 2762 passed / 4 failed (`Approvals.test.tsx` R-13, `auditEventCatalog.test.ts` — 6 pre-existing #1675 types, `approval.file_previewed` no longer listed —, `kbDocLabels.test.ts` sha256Hex, `TeachLessonPanel.test.tsx` 409 — flaky, green on rerun); baseline 2747 / 4 (same first 3 + `KbChat.test.tsx` flaky) ⇒ no net-new failure.
- `npm run check:fe` exit 0 (fe-tokens OK, fe-i18n OK 6291/6291); ruff clean; `scripts/secret-scan.sh` on touched files CLEAN; `lint-guardrails.sh` nothing on touched files.

### Files changed by the reviewer
`services/runtime/store.py`, `services/runtime/tools/approval_preview.py`, `services/api/_run_form_derive.py`,
`services/tests/test_approval_preview_files.py`, `services/tests/test_run_form_derive.py`,
`services/ui-v2/src/lib/auditEventCatalogExtra.ts`, `services/ui-v2/src/i18n/en/admin.json`, `services/ui-v2/src/i18n/vi.json`,
`docs/guide/user-guide.html`, `docs/guide/agentops-user-guide.html`, `docs/specs/run-form-inputs-image-preview.html` (AD-1..4, Reviewer Log Pass 1), this file.
