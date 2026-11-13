# run-form-inputs-image-preview — Execution Prompt
> Plan: docs/specs/run-form-inputs-image-preview.html (approved by B 2026-11-13) · Stages: 2 · Deliverables: R-1…R-7, T-1…T-5
> Issue #2036 (claimed). Worktree `tmp/wt-2036`, branch `feat/2036-run-form-inputs-image-preview` (from origin/ci).
> No commit inside a stage. B's goal: merge into ci; pipeline deploys; then E2E on CI.

## TASK
Portal run form shows only what a person must fill (hide `handoff_only`, collapse `advanced`, derived fields optional and
derived server-side), plus image preview (PNG/JPEG/WebP) on the run result page and on approval cards (files a W1-02
approval will attach to Jira).

## CONTRACT (both agents implement exactly this)
1. **Run start derive (R-3).** `POST /v2/workflows/{id}/run` (services/api/routes_v2_workflows.py → start_run): for each
   declared input with `x-agentos-derive` whose submitted value is blank, derive it with the SAME code the chat path uses
   (`services/runtime/intent/slot_derive.py`), in declaration order (from_slot may depend on a derived/typed slot),
   with the caller's token for `from_tool`. A typed value always wins. A required input still blank after derivation ⇒
   HTTP 422 in the EXISTING per-field error shape the run form already reads (`serverFieldErrors` in
   services/ui-v2/src/pages/WorkflowRun.tsx: items with the input name + `reason` + `msg`) using
   `reason: "derive_failed"` and a Vietnamese `msg` naming the source (e.g. "Không tự lấy được Loại ticket từ Jira: …").
2. **Approval file preview (R-6).** The approval payload's planned actions that attach files (e.g. W1-02
   `jira_add_attachment` fed by `evidence_files` / `evidence_ref`) carry a new optional list
   `preview_files: [{file_id, filename, content_type}]` on that PlannedAction (built where planned_actions are built —
   find `approval_preview.py`). New endpoint beside the approvals routes: `GET /approvals/{approval_id}/files/{file_id}`
   → the file bytes with its content type; `file_id` must be one of that approval's `preview_files`; caller must be
   allowed to view/decide that approval (default DENY, 404 for unknown/unrelated ids, no path built from user input).
   The BFF proxies `/bff/api/*` as for every route (check no BFF allowlist change is needed; if one is, do it in the API agent).
3. **Image preview (R-4/R-5).** FE only: `PreviewDialog` supports `image/png|jpeg|webp` by content type with the same
   size limit / error copy pattern as the other kinds; run result artifacts already pass `content_type`.

## STAGES
### Stage 1 (parallel, disjoint files)
| Agent | Deliverables | FILES TO WRITE |
|---|---|---|
| A api | T-1 (R-3), T-3 (R-6 API) | `services/api/**` (run start / approvals routes + helpers), `services/runtime/**approval_preview*`, intent slot_derive only if a small public helper is needed, `contracts/**` if the OpenAPI covers these routes (+ `make contracts-gen` output), python tests |
| F fe | T-2 (R-1, R-2, R-4, R-5, R-6 FE), T-4 (R-7) | `services/ui-v2/**`, `docs/guide/user-guide.html`, `docs/guide/agentops-user-guide.html` |
- Exit gate A: new pytest offline green + existing tests of touched modules (failing list ⊆ clean origin/ci baseline); ruff; secret-scan.
- Exit gate F: `cd services/ui-v2 && npm run check:fe && npm run test` green (or failing list ⊆ baseline); i18n balanced.
- Handoff: `docs/_handoff/run-form-inputs-image-preview-stage-1-done.md` (each agent appends its own section).
### Stage 2 — senior review → scan → commit → MR → merge → pipeline → E2E on CI (orchestrator)
