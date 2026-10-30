# wf-readiness — brainstorm report (2026-10-30)

> Mode: markdown only (no `--html`, no `--wiki`). Branch: `feat/hr-12-bhxh-decrease-resigned` (B decision: build the tool on this branch).
> Status: design approved in brainstorm; **no spec yet, no code**. Next: `/ck:plan` → `docs/specs/wf-readiness.html` → `approve spec wf-readiness`.

## 1. Problem

Many worker-pack workflows run on `tools/mcp_mock`. Getting one of them to a **real E2E on CI** (real MCP via aegis, real data, real file templates, run through the CI ingress, real approval) requires finding what is missing across several owners. Today that search is manual and wrong-prone: HR-12 stage 2 lost a stage before learning the pack cannot be hand-edited (`docs/_handoff/hr-12-bhxh-decrease-resigned-stage-2-done.md`).

Underlying problem (problem-first): the repo has **no single, deterministic answer** to "how far is WF X from running for real on CI, and who owns each gap". Readiness knowledge is split across `pack_lint` readiness (2 checks only), `dwf_catalog.PLANNED`, `mcp_endpoints` (DB only), `docs/integrations/*` generators (per system, not per WF), fixtures, golden sets, e2e lanes, handoffs.

## 2. Requirements (as answered by B)

| # | Requirement |
|---|---|
| R-1 | "E2E on CI" = real MCP via aegis + real data on the CI cluster. Mock counts as a gap. |
| R-2 | Deterministic **script in the repo** + a **thin personal skill** (`~/.claude/skills/wf-complete/`). No prompt-only agent. |
| R-3 | Generic for every pack; HR-12 (`wf_hr_12`) is the golden test case, then the tool is applied to unblock HR-12. |
| R-4 | Skill output = gap report + a G1 spec (`docs/specs/<wf>-complete.html` from `_template.html`) + orchestrator handoff; stops at `approve spec`. No autonomous run to E2E. |
| R-5 | Pack tables and mock fixtures gain explicit provenance fields (fail-soft: missing ⇒ `unknown`). |
| R-6 | Build on the current branch `feat/hr-12-bhxh-decrease-resigned`. |

Out of scope this round: auto-deploy/auto-E2E runner; HTML report; changes to `mcp_policy` / hub; UI.

## 3. Scout facts (verified 2026-10-30)

- `scripts/pack_lint.py` + `_pack_lint_readiness.py`: readiness = `planned_tool` (server ∈ `dwf_catalog.PLANNED`) and `recording` (via `services.runtime.devices.recording_readiness.unbound_recording_steps`). Findings only when `status == published`.
- `scripts/_pack_lint_context.py`: loaders for catalog (`dwf_catalog.py`), library index (`library-*.json`), worker workflows, table owners, workflow inputs, known tenants.
- `services/runtime/tools/mcp_endpoints_ddl.py`: `ENVIRONMENTS = ci|uat|prod`, `STATUSES = planned|ready|verified`; DB-only, no repo copy. `scripts/import_mcp_endpoints.py` has `workbook/--apply/--actor/--render-gateway`, **no export**.
- `tools/mcp_mock/fixtures/<server>.json` tool keys: `name, description, effects, delegation_level, idempotency, annotations, input_schema, output_schema, fixtures, fixture_by_argument, fixture_overrides` — no "verified against real" marker. Validator: `tools/mcp_mock/contract.py::validate_fixture`.
- `contracts/schemas/worker-pack.schema.json` has `tables` (line ~1199); pack `tables[]` has no provenance/owner flag.
- `docs/specs/_tools/dwf-tool-bindings.json` (`rows`), `dwf_catalog.PLANNED / PROVIDERS / EXTERNAL / tool_row / bind`.
- Golden: `services/tests/fixtures/workflow_golden/wf_hr_12.jsonl` + `_broken`. E2E lanes: `scripts/e2e/factory_e2e.py`, `mcp_onboarding_e2e.py`, `e2e-local.sh` (`LANES_ALL`).
- env.ci asks live in `docs/devops-deployment/ci-factory-config-diffs/agentos-{api,worker}.env.ci.add.yaml` (`AGENTOS_PLATFORM_ENVIRONMENT`, `AGENTOS_MCP_AEGIS_BASE_URL`).
- Existing related tests: `test_dwf_pack_lint.py`, `test_mcp_mock_contract.py`, `test_mcp_run_readiness.py` (run-time readiness — read before planning, may be reusable), `test_workforce_seed_pack.py`.
- Pack finished/draft/authoring contract: `scripts/pack_from_template.py --finish`; draft regenerated from B's xlsx (not in repo); `test_s1d_finish.py` pins it.
- Known HR-12 gaps (stage 2): tool `inside.list_resigned_employees` not on aegis (`docs/integrations/inside-hr-api-requests.md`); 2 tables synthetic (BO, MA_VUNG), 1 real (job titles); D02-LT marked template synthetic; xlsx stale vs needed 9-step structure; no skill to join `row_rule_check` exceptions back into `ghi_chu`.

## 4. Approaches evaluated

| | A. extend `pack_lint` offline | B. live CI reader | **C. hybrid (chosen)** |
|---|---|---|---|
| Sources | repo only | DB + `/bff/api` on CI | repo by default; `--endpoints <json>` / `--db` optional |
| Pros | smallest, pre-commit-able | truth at run time | deterministic + testable; not blind to CI when asked |
| Cons | blind to endpoint/credential state on CI | needs port-forward/login each run; untestable offline; second SoT | needs provenance fields added to pack/fixture schema |

Rejected: prompt-only agent (non-deterministic, repeats the stage-2 mistake); auto-run-to-E2E (most gaps are owned by other teams).

## 5. Final design

### 5.1 `scripts/wf_readiness.py` (+ `_wf_readiness_*.py` per the `_pack_lint_*` template)
- Harness component: **Validation** (deterministic gap detection) + **Governance** (owner, status gate).
- CLI: `--workflow <wf_id>` | `--pack <path>`; `--endpoints <export.json>`; `--db` (reads `mcp_endpoints`, `mcp_servers`, credentials presence via `AGENTOS_DB_URL`); `--json`; `--md <out>`.
- Exit codes: `0` ready for real E2E · `1` gaps · `2` unknown (missing evidence source) · `3` WF not found.
- Output schema (fixed): `{workflow, pack, generated_at, gaps: [{layer, owner, step, evidence, fix_hint, status: missing|unknown|ok}], summary: {by_layer, by_owner}}`.
- Reuse (canonical paths): `_pack_lint_context`, `dwf_catalog`, `tools/mcp_mock/contract.validate_fixture`, `recording_readiness.unbound_recording_steps`, `mcp_endpoints.list_endpoints` (for `--db`), `mcp_run_readiness` (check during plan).
- New: `scripts/import_mcp_endpoints.py --export <json>` (read-only dump of `mcp_endpoints` for offline use).

### 5.2 Eight gap layers (one evidence each — no heuristics)

| Layer | Evidence | Owner |
|---|---|---|
| tool/MCP | step → server/tool in bindings + catalog; not `PLANNED`; mock fixture has the tool; endpoint `ci` status `verified` (export/DB, else unknown); open request in `inside-hr-api-requests.md`-style docs | MCP team / aegis |
| skill/library | skill@version exists in `library-*.json`; `follow_up` provenance; **declared** missing capability (`declared_gaps` in pack authoring — manual input, not inferred) | AgentOS |
| data tables | `tables[].provenance` ≠ `real` (new field) | data owner |
| file templates | file inputs / `template_report_fill` marker file `provenance` (new field) | HR / business |
| pack structure | draft carries source-xlsx hash; missing or mismatch ⇒ unknown/stale | B |
| env/credential | env.ci keys the transport needs present in `ci-factory-config-diffs`; credential row for the server (DB) | DevOps |
| test/E2E | golden `wf_<id>.jsonl` + `_broken`; an `scripts/e2e/*` lane references the WF; recordings bound | AgentOS |
| governance | `status` tested/published; approver role set; RAI record for L3+ | B / A |

### 5.3 Schema additions (fail-soft)
- `contracts/schemas/worker-pack.schema.json`: `tables[].provenance: "synthetic"|"real"`, `tables[].owner: string`; file-type inputs same two fields; optional `workflows[].declared_gaps[]`.
- `tools/mcp_mock/contract.py`: tool-level `verified_against: date|null`.
- Missing field ⇒ `unknown` (no existing pack turns red). HR-12 authoring sets real values. Generator (`_pack_from_template_*`) must pass the fields through.

### 5.4 Skill `~/.claude/skills/wf-complete/` (personal)
- `SKILL.md` + `scripts/`: run `wf_readiness.py` → parse JSON → write `docs/specs/<wf>-complete.html` from `docs/specs/_template.html` (§Context = gap table; §Tasks = one task per gap with owner + command exit gate; §Open Questions = every `unknown`) + `docs/_handoff/<wf>-complete.md` orchestrator (G2 template) → stop at `approve spec <wf>-complete`.
- Never writes code, never deploys. Reads `~/.claude/skills/agentos` only if B later asks to verify on the CI UI.

### 5.5 Tests
- `services/tests/test_wf_readiness.py`: HR-12 golden must report ≥ the 5 known stage-2 gaps with the right layer/owner; a fully-provenanced synthetic pack with a fake `--endpoints` export marked `verified` ⇒ exit 0; missing sources ⇒ `unknown` + exit 2, never a guess.
- Schema tests extended for the new fields; `test_mcp_mock_contract.py` for `verified_against`.

## 6. Risks / honest notes
- "Missing capability" (e.g. joining exceptions into `ghi_chu`) is not detectable from a pack — it is declared by a human (`declared_gaps`). The tool reports it; it does not invent it.
- First run with `--db` on CI will likely be mostly `unknown` (endpoint registry sparse). That is the correct answer.
- Building on the HR-12 branch couples two deliverables in one MR; keep the tool in its own commits and its own spec so review stays scoped.
- Size budgets (G5): split into `_wf_readiness_{layers,sources,report}.py` from the start.

## 7. Success metrics
- HR-12: tool output lists every stage-2 gap with owner, zero false "ok".
- Time to a complete gap list for a new WF: one command (< 1 min) instead of a stage.
- Every gap maps to a spec task with an owner and a command exit gate.

## 8. Next steps
1. `/ck:plan` with this file → spec `docs/specs/wf-readiness.html` (Changelog · Context · Requirements · Design · Tasks · Verification · Open Questions · References · Reviewer Log; freshness check: none external — stdlib + existing deps).
2. Open GitLab issue `kind::feature area::tooling` (milestone = spec slug), claim it.
3. `approve spec wf-readiness` → DAG: stage 1 (schema + export flag ‖ layers + CLI) → stage 2 (tests + HR-12 golden) → stage 3 (skill + run on HR-12 → `<wf_hr_12>-complete` spec) → review → scan.
