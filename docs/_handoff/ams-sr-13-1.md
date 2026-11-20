# ams-sr-13-1 — Execution Prompt
> Plan: docs/specs/ams-sr-13-1.html (approved 2026-11-18 09:40, `approve spec ams-sr-13-1`) · Issue #2172 · This run: T-4…T-6 (mock only)

## TASK
SR-13.1 «Kiểm tra SMS/ZNS/OTP»: new `ptt-notify.list_messages` contract (T-4), `wf_ams_sr_13_1` new version in the W2 pack (T-5), golden 6 cases (T-6). T-1…T-3, T-7 wait for the Budibase key (OQ-3).

## WORKING DIR
`C:\Users\SonNT100\StudioProjects\agentos\tmp\wt-2172`, branch `feat/2172-ams-sr-13-1` (cut from origin/ci 44897127).

## CONTEXT
- `wf_ams_sr_13_1` 1.2.6 (published) reads only `messages.0`, W1-04 hand-off carries no `result`, step `s04c` title says W1-02, mock contract has no `from_sys`.
- `list_messages` skill 1.0.0 is also used by `wf_ams_inc_10_1` (W2) and `wf_ams_sr_15_1` (W5): those must stay green and unchanged.
- Finished packs are generated (draft + `packs/authoring/<stem>.json` overlay + `authoring/fragments/*.json`), never hand-edited. The xlsx workbooks are not on this machine: regenerate with the `--finish` functions exactly as `services/tests/_dwf_finish_support.py` does (precedent `docs/_handoff/ams-sr-23-ict-order-checks-stage-5-done.md`, pattern SR-23.1 #2126 = fragment carried verbatim).
- Tests: no EKS kubeconfig on this machine. Offline: `.venv\Scripts\python.exe -m pytest <file> -q --noconftest -p no:cacheprovider -o addopts=''` (set `PYTHONUTF8=1`). Full `test_s3_w2_golden.py` = 75 passed on baseline, 15 min ⇒ use `-k`.

## OWNER DECISIONS
- Window: time given ⇒ ±2h; date only ⇒ 00:00:00–23:59:59 Asia/Ho_Chi_Minh; crossing midnight is fine.
- Scope TADS + VADS only (FADS out). No message ⇒ PL2.3, assignee from tables (`ams_w2_conclusions` / `ams_assignee_by_pl`), VADS same as TADS (VietHQ3).
- FROMSYS code returned verbatim; no phone number in any comment; evidence = table of messages from the run (no screenshot).
- PTT error / expired key ⇒ fail loud, never "not_sent".

## CONSTRAINTS
rules G0, G4 (read module + callers + one example first; no hallucinated symbols), P1.2 (no per-case code: tables/data over `if`), P5. No commit inside a stage. Do not touch library 1.0.0, `wf_ams_inc_10_1`, `wf_ams_sr_15_1`, aegis, helm values.

## STAGES (DAG)
### Stage 1: contract (T-4)
- Files: `tools/mcp_mock/fixtures/ptt-notify.json`, `services/runtime/workforce_seed/packs/library-ptt-notify.json`, `docs/integrations/mcp-tool-contracts.html`, `docs/integrations/mcp-requirements.html`, `docs/specs/mcp-enabler.html` (ptt-notify rows only).
- Exit gate: library/contract tests (`test_dwf_library_defs.py`, `test_dwf_s1_library_defs.py`) + goldens of inc_10_1 / sr_15_1 green.
- Handoff: `docs/_handoff/ams-sr-13-1-stage-1-done.md`.

### Stage 2: workflow + golden (T-5, T-6)
- Reads stage-1 handoff. Files: W2 authoring overlay (+ fragment), regenerated W2 finished pack + draft if the generator changes it, W1 table `ams_assignee_by_pl` only if the VADS·PL2.3 row is missing, `services/tests/fixtures/workflow_golden/wf_ams_sr_13_1{,_broken}.jsonl`, one new test `services/tests/test_ams_2172_sr131_pack.py`, spec §Tasks/§Design (Autonomous Decisions).
- Exit gate: `test_s3_w2_golden.py -k sr_13_1`, the new test, `test_handoff_only_inputs.py`, plus the finish-equality test green.
- Handoff: `docs/_handoff/ams-sr-13-1-stage-2-done.md`.

### Final (later session): T-7 E2E on EKS after the key, G8 review, G9 scan, commit, MR.

## ORCHESTRATOR
Re-read spec each stage; verify exit gates by command; FAIL ⇒ G4.3 inside the stage.

## FINAL EXIT (this run)
T-4…T-6 ✅ with test evidence; nothing committed.
