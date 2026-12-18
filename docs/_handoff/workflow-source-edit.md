# workflow-source-edit — Execution Prompt
> Plan: docs/specs/workflow-source-edit.html (owner told to proceed 2026-12-11) · Stages: 2 · Deliverables: 7 (T-1..T-7)

## TASK
Edit the steps of a published pack workflow through the API: read its authoring source, send
the edited `definition` back, the server compiles it like a pack install and publishes the
next MINOR version. Skill `agentos-api` gets the two routes.

## WORKING DIR
Repo root, branch `feat/3078-workflow-source-edit` (cut from `ci`), main checkout (no worktree).

## CONTEXT
- Compile path to reuse: `workforce_seed/workflow_seed.py::_seed_workflow` and `loader.py`.
- Route shell to copy: `services/api/_workflows_text_edit.py`.
- PG tests run in a pod in ns `agentos-test` on EKS (ECR login blocked, #2982).
- First user: #3075 (SR 22.3 Long Châu), blocked on this.

## OWNER DECISIONS
- Own issue + spec (#3078), not inside `agentos-mcp` (AD-1).
- Pack relation: the higher version stays (owner, #3050 / #3053) (AD-3).

## CONSTRAINTS
Rules G0, G4, G5, P1.5, P3.2, P7. No second validator: only the loader's functions.

## STAGES (DAG)
### Stage 1: API + skill (one owner; files of §Design "File")
- Exit gate: `services/tests/test_workflow_source_edit_pg.py` green on EKS; skill tests green;
  `make contracts-gen` clean; `npm run check:i18n`; neighbouring tests add no new red vs `ci`.
- Handoff: docs/_handoff/workflow-source-edit-stage-1-done.md
### Final stage: review (G8) → scan (G9) → commit → MR → after deploy T-7 on CI through ingress

## FINAL EXIT
R/T ✅ · review 0 P0–P1 · scan CLEAN · CI call through the ingress works · #3075 session told.
