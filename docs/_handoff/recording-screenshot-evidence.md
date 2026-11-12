# recording-screenshot-evidence — Execution Prompt
> Plan: docs/specs/recording-screenshot-evidence.html (approved 2026-11-12) · Stages: 2 · Deliverables: T-1…T-5, T-7 (T-6 waits for OQ-1…OQ-4)

## TASK
Platform capability: a `screenshot` action in browser recordings; the server-side replay (saved login
session) turns each one into a PNG `minio://` ref that a later step reads; WF-W1-02 attaches many images.

## WORKING DIR
`tmp/wt-2029` (branch `feat/2029-recording-screenshot-evidence`, cut from `origin/ci`). Issue #2029.

## CONTEXT
- Replay: `services/runtime/replay_engine.py::replay` (732 LOC, over budget — ratchet, must not grow;
  new logic goes in `services/runtime/replay/screenshot.py`). Server replay end-shot in
  `browser_worker.py:323` (568 LOC, same ratchet) — uploader `browser_worker_artifacts.py` returns an
  artifact id only.
- Fetch: `activities/recording_fetch.py:351` raises when the replay downloaded no file.
- Jira path that runs: W2 handoff `evidence_ref` → W1-02 `s06a_jira_add_attachment`
  (`mcp_jira_files_write_jira_add_attachment`) → `tools/mcp_file_input.py` (own-file check, 5 MB).
- Tests: `bash scripts/test-eks.sh <paths> -n 4` (Job on EKS, `DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker`).

## OWNER DECISIONS
- Approved 2026-11-12. OQ-5: default scope = `full_page` (absent `scope` ⇒ full page).
- Screenshot capability first; INC-15.1 wiring (T-6) later. Device lane (Cowork) refuses screenshot steps.

## CONSTRAINTS
G0, G4 (read module + callers + one example first; canonical paths; no gold-plating), G5 (size
ratchet `scripts/.code-health-size-baseline.tsv`, no raw env), P1.2 (no per-case names in production
code — no `inc15`/`promotion` in runtime), P2.3, P4 (tokens, i18n `t()`, en==vi), P8 (packs only via
`scripts/pack_from_template.py` + authoring overlay; version +1 patch on changed workflows).
No commit, no push inside a stage.

## STAGES (DAG)
### Stage 1 — three agents in parallel (no shared files)
| Agent | Deliverables | FILES TO WRITE | Template |
|---|---|---|---|
| A runtime | T-1 (Python), T-2, T-4, R-7, R-10 | `services/runtime/skill_types/_schemas.py`, `services/runtime/devices/step_noise.py`, **new** `services/runtime/replay/screenshot.py`, `services/runtime/replay_engine.py` (dispatch only), `services/runtime/browser_worker.py`, `services/runtime/browser_worker_artifacts.py`, `services/runtime/activities/recording_fetch.py`, `services/runtime/specs/fetch_sources.py` (if needed), library skill in `services/runtime/workforce_seed/packs/library-*.json` (+trials copy if the pack has one), **new** tests `services/tests/test_replay_screenshot*.py`, `services/tests/test_recording_fetch_screenshot*.py` | `capture_page` / `read_text` handling; `_capture_failure_screenshot`; `table_evidence_image` (output ref shape) |
| B extension + FE | T-1 (extension), T-3, R-9 | `apps/cowork-extension/src/steps.ts`, `apps/cowork-extension/src/replay.ts` (+ its tests), `services/ui-v2/src/lib/recordingApi.ts`, `services/ui-v2/src/components/recording/*` (step editor), `services/ui-v2/src/i18n/en/*.json`, `services/ui-v2/src/i18n/vi.json` (generated), `docs/guide/user-guide.html`, `docs/guide/agentops-user-guide.html` | `capture_page` in steps.ts; existing step editor rows |
| C packs | T-5 | `services/runtime/workforce_seed/packs/{,authoring/,drafts/}ams-w1-ticket-coordination.json`, W1-02 goldens in `services/tests/fixtures/workflow_golden/wf_ams_w1_02*.jsonl`, the W1 pack test (`services/tests/test_s3_w1_pack.py` or the existing one) | `s06a_jira_add_attachment` + `step_for_each.py` usage in the same pack |

Contract shared by A and B (fixed by the spec §Design): action `screenshot`; fields `name`
(`^[a-z][a-z0-9-]{0,62}$`, unique per recording), `scope` (`viewport`|`full_page`|`element`, default
`full_page`), `selectors` (required when `element`), `mask` (selector list, optional). Replay result
`screenshots[] = {name, filename (<name>.png), ref (minio://…), size_bytes, sha256}`.

Contract shared by A and C: W1-02 input `evidence_files` = list of `{ref, filename}`; refs are
`minio://<bucket>/tenants/<t>/runs/<run>/…`.

- Exit gate:
  - A: `bash scripts/test-eks.sh services/tests/test_replay_screenshot*.py services/tests/test_recording_fetch_screenshot*.py services/tests/test_skill_types* -n 4` green; `bash scripts/lint-guardrails.sh` clean on touched files; `ruff check` touched files.
  - B: `cd services/ui-v2 && npm run check:fe && npm run test`; extension `npm test` (its package script) green.
  - C: pack rebuilt with `scripts/pack_from_template.py`, lint 0 findings; `bash scripts/test-eks.sh <W1 pack test> -n 4` green.
- Handoff: `docs/_handoff/recording-screenshot-evidence-stage-1-done.md` (each agent appends its section).

### Final stage: deploy (`./scripts/deploy-fast.sh api worker ui-v2`) → real E2E on EKS (T-7: capture a
session on a mock portal, record with a screenshot step, run, check refs + W1-02 attachment on the Jira
mock) → senior review (G8) → security scan (G9) → report to B (commit only after B tests).

## ORCHESTRATOR
re-read spec each stage · verify each exit gate by command · FAIL ⇒ G4.3 · write handoff · next stage.

## ERROR RECOVERY
agent returns short ⇒ rerun the missing slice narrowly · infra down ⇒ restart, no mock · long job ⇒ background.

## FINAL EXIT
R-1…R-5, R-7…R-10 ✅ · E2E on EKS · review 0 P0–P1 · scan CLEAN · B tests → commit.
