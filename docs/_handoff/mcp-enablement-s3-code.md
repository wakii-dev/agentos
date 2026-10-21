# mcp-enablement — S3 code handoff (R-8 recorded form submit · T-8 lane `mcp_onboarding` · `mcp-admin` lane)

> Spec `docs/specs/mcp-enablement.html` · reads `-s1-a.md`, `-s2-a.md`, `-s2-b.md`, `-s2-c.md`, `-s2-integration.md`, ADR-0073 · Owner KhoiPD@fpt.com · 2026-10-21
> Worktree `tmp/wt-mcp`, branch `feat/v3-mcp-enablement`. Nothing committed, nothing deployed, no `git stash`, nothing run on kind (read-only at most). TECHDEBT, tracker and spec NOT edited (debt listed in §7).

## 0. Before coding (rules §13.1)

- **Harness components:** Orchestration (build seam → existing `edge_dispatch`), Governance (the ONE gate `tools/mcp_gate`), Validation (read-back checked deterministically, fail-closed), Context (Dạy việc proposes the step).
- **Template / canonical path:** the device-recording download path (tax-reconciliation-onboarding R-5: `ai/device_step.py`, `devices/replay_payload.py`, `activities/edge_dispatch.py`, `device_download.py`) and the MCP write compile (`ai/mcp_step.py`). No new activity, no new job kind, no new op kind: the recorded submit is `action`/`tool_call` (ADR-0073 already reserved it for R-8) compiled to `edge_dispatch`/`replay_web`.

## 1. Result

| Item | Status | Evidence |
|---|---|---|
| R-8 op shape: `tool_call` + `{source:"recording", access_method:"device_recording", recording_id, dynamic_params?, target_url?}` | ✅ | `operation_kinds.schema.json` `params_tool_call` = oneOf `_mcp` / `_recording`; `test_the_spec_validator_accepts_the_recording_shape_and_refuses_a_mix` |
| R-8 compile → `edge_dispatch` under the same id (level 3, `expect:"result"`, `result.json`, `device_for.op_kind="tool_call"`) | ✅ | `device_step.compile_device_action_step(s)`, wired in `spec_workflow` (size unchanged, 1051) |
| R-8 gate: a recorded submit needs an `approval` ancestor (build, activate, publish, loader, dispatch — the one `mcp_steps`) | ✅ | `mcp_gate._device_write_origin`; `test_a_submit_without_an_approval_does_not_build`, `…blocked_at_activation_too` |
| R-8 dispatch: `result_fields` from the recording's `read_text` steps; submit with no read-back → `recording_no_result`; download recording with `read_text` → `recording_invalid` | ✅ | `replay_payload.result_fields_of`; 3 PG tests |
| R-8 read-back: machine uploads JSON `{field: text}` to the minted key; server verifies + reads (≤64 KiB, exact field set, non-empty strings ≤2000) → outputs `result` + flattened fields | ✅ | new `activities/device_result.py`; `test_outcome_returns_the_read_back_flattened` (PG, lease → report → dispatch), 8 parse tests |
| R-8 Dạy việc: `system_actions[]` item `{access_method:"device_recording", name, description, target_url?, fixed_params?}` → `action` skill `act_<slug>` behind the approval; no catalog read needed | ✅ | `_mcp_compose`, `_device_source.build_device_action_skill` (via `op_to_skill`), analyzer schema; 2 tests |
| R-8 FE: the step shows in "Bước làm trên máy" with "Ghi trên Cowork" + form-submit copy | ✅ | `teachDeviceModel.isDeviceOp` (+`submitsForm`), card/panel copy, vitest; guides VN/EN updated |
| R-8 extension: new recorded action `read_text` (+`result_field`), replay reads it back; recorder Alt/Option+click records it | ✅ unit | `apps/cowork-extension/src/{steps,replay,record,record-report}.ts`; 162 tests |
| R-8 host: parse/validate `result`, `result_fields` equality, upload via the one `upload_json` | ✅ unit | `apps/cowork/src-tauri/src/jobs/form_result.rs` (new submodule), `jobs.rs`, `runtime.rs`; cargo 308+18+8 |
| T-8 lane `mcp_onboarding` (driver + Playwright) | ✅ written · ❌ not run | `scripts/e2e/mcp_onboarding_e2e.py`, `fixtures/mcp_onboarding/{analysis,recording,golden}.json`, `services/ui-v2/e2e/mcp-onboarding.spec.ts`; fixtures pinned offline by `test_the_onboarding_lane_double_compiles_to_the_golden_s_steps` |
| `mcp-admin` lane wired | ✅ written · ❌ not run | `e2e-local.sh` lane `mcp_admin`; `make e2e-mcp-admin` |
| Real browser replay of `read_text` (device2-style headed lane) | ❌ | not written; unit-level only |

## 2. Contracts (field by field)

- **Recorded step** (`skill_types/_schemas.py` ⇄ `steps.ts` ⇄ `jobs.rs`, drift-pinned): action `read_text` (12th, last), `result_field` `^[a-z][a-z0-9_]{0,63}$`, required with `selectors`.
- **Compiled step:** `{id:<node>, type:"activity", activity:"edge_dispatch", inputs:{kind:"replay_web", recording_id, step_id, level:3, expect:"result", filename:"result.json", content_type:"application/json", dynamic_params?}, retry_policy: DEVICE_RETRY_POLICY, outputs:[…], device_for:{step_id, op_id, skill_id, skill_type:"action", op_kind:"tool_call"}}`. `dynamic_params` values may be `${step.field}` refs (engine substitutes; must resolve to strings).
- **Job payload (server → machine):** today's `replay_web` payload + `level:3` + `result_fields:[…]` (+ `upload` signed for `application/json`). `expect` is a control key, never sent.
- **Machine outcome:** extension `{status:"success", result:{field:text}, steps_run, steps_skipped}`; host failures `result_invalid`, `result_and_download`, `result_fields_mismatch`; host uploads the result JSON and reports `result_ref`.
- **Step outputs:** `edge_dispatch` outputs + `result:{…}` + each field flattened (`${<step>.account_id}`). A bad read-back is non-retryable `ApplicationError(type="EdgeResultInvalid", "bad_result")`. Audit `edge.job.succeeded` carries field NAMES only.
- **Mock / catalog (lane agent):** `inside.new_hires` (read, L1) and `inside.onboarding_update` (write, L3, run_step) added to `tools/mcp_mock/fixtures/inside.json`; `test_mcp_mock_contract` rule changed deliberately to pack ⊆ mock (the catalog is written by the gateway refresh since S1-B); gateway `values-local.yaml` Inside rule now reads-only + a separate `onboarding_update` write rule; `golden2-leave.sh` b0 checks the 3 leave tools by name (not a count).

## 3. Files

- **New:** `services/runtime/activities/device_result.py`, `services/tests/test_device_action_step.py`, `apps/cowork/src-tauri/src/jobs/form_result.rs`, `apps/cowork-extension/src/record-report.ts`, `scripts/e2e/mcp_onboarding_e2e.py`, `scripts/e2e/fixtures/mcp_onboarding/*`, `services/ui-v2/e2e/mcp-onboarding.spec.ts`, this handoff.
- **Edited (R-8 server):** `skill_types/_schemas.py`, `specs/schemas/operation_kinds.schema.json`, `ai/device_step.py`, `ai/mcp_step.py` (`is_mcp_op` excludes `source="recording"`), `ai/spec_workflow.py` (import + one call, same LOC), `ai/_device_source.py`, `ai/_mcp_compose.py`, `ai/_job_analyzer_schema_parts.py`, `tools/mcp_gate.py`, `devices/replay_payload.py`, `activities/edge_dispatch.py` (446 LOC).
- **Edited (FE + docs):** `ui-v2/src/components/teach/{teachDeviceModel.ts, TeachDeviceStepCard.tsx, TeachDeviceStepsPanel.tsx, teachDeviceSteps.test.tsx, useTeachDeviceSteps.test.tsx}`, `docs/guide/{user-guide,agentops-user-guide}.html`.
- **Edited (machine):** `apps/cowork-extension/src/{steps,replay,record}.ts`, `tests/{steps,replay,record,record-session}.test.ts`, `apps/cowork/src-tauri/src/{jobs,runtime}.rs`.
- **Edited (lane):** `tools/mcp_mock/fixtures/inside.json`, `services/tests/{test_mcp_mock_contract,test_mcp_conformance_checker,test_mcp_gateway_kind}.py`, `infra/helm/agentos-mcp-gateway/values-local.yaml`, `scripts/golden2-leave.sh`, `scripts/e2e-local.sh`, `Makefile`, `services/ui-v2/playwright.config.ts`, `services/ui-v2/e2e/mcp-admin.spec.ts` (comment).

## 4. Verification (real output, local only)

- `test_device_action_step.py`: **25 passed** (PG 5434, `-n 0`). Red-when-reverted, each piece disabled in turn: spec_workflow compile 4 red · gate origin 2 · `is_mcp_op` 6 · `result_fields_of` 7 · `_record_outcome` read-back 1 · composer branch 2 · schema branch 1; restored green.
- Regression batch (144 modules: mcp/edge/de_/device/teach/op_family/activate/seed/spec_workflow/recording/skill_types/replay/fetch_sources/binding/intent/chat_confirm/analyzer/refiner/compose/v2_setup/contract_shapes/guard_surfaces/intake/validator): see §4a.
- FE: `npm run check:fe` exit 0 · `npm run test` 72 files / 648 passed (R-8 test red with `isDeviceOp` reverted).
- Extension: typecheck + lint clean, 162 passed. Cargo: lib 308, ipc_surface 18, native_bridge 8; clippy + fmt clean.
- Lane (agent): `py_compile`, ruff, `bash -n`, `e2e-local.sh --list` (11 lanes), `playwright test --list --project=mcp-onboarding --project=mcp-admin` (8 tests), mock/conformance/bind/catalog pytest 72 passed.
- `ruff` clean on every changed `.py` (one pre-existing F401 in `spec_workflow.py` exists on HEAD `e396bc6` too). `scripts/lint-guardrails.sh` exit 0.

### 4a. Regression batch (PG 5434, `-n 0`, 144 modules)

- First run: **1959 passed, 21 skipped, 9 failed.** One was mine: `test_recording_fetch::test_run_skill_spec_receives_binding_keys_under_inputs` — a module-level `from ..ai.device_step import …` in `edge_dispatch` pulled `ai/llm_service` (urllib) into the Temporal workflow sandbox. Fixed (lazy import, comment says why); file + R-8 + device-step tests re-run: 66 passed.
- Remaining 8, all red on clean HEAD `e396bc6` (detached worktree, since removed): TD-0639 ×2 (`test_spec_workflow` divergent-input, `test_v2_setup_recording_contracts`) and **6× `test_intake_fetch_columns.py::test_contract_*`** (`_fake_validate() got an unexpected keyword argument 'source_columns'`, `services/api/_teams_contract.py:347`) — pre-existing, not in any ledger row I know of → new debt candidate (§7). No net-new failure.

## 5. Exact commands S3 must run on kind (in this order, `--context kind-agentos` only)

```bash
cd /Users/koi/Documents/workspaces/agentos/tmp/wt-mcp
# 1. images: the mock gained two tools; api/worker/ui-v2/bff carry R-8 + S1/S2
docker build -f tools/mcp_mock/Dockerfile -t mcp-mock:dev . && kind load docker-image mcp-mock:dev --name agentos
kubectl --context kind-agentos -n agentos rollout restart deploy/mcp-mock-inside deploy/mcp-mock-ssc
./scripts/deploy-fast.sh api worker ui-v2
# 2. gateway RBAC changed (values-local.yaml) → helm upgrade (values change, so --helm path)
helm dependency build infra/helm/agentos-mcp-gateway
helm --kube-context kind-agentos upgrade --install agentos-mcp-gateway infra/helm/agentos-mcp-gateway -n agentos \
  -f infra/helm/agentos-mcp-gateway/values.yaml -f infra/helm/agentos-mcp-gateway/values-local.yaml
# 3. re-seed the leave pack (1.1.0) — writes mcp_servers/mcp_server_tools + IR-2 annotations
.venv/bin/python scripts/seed_worker_pack.py --pack services/runtime/workforce_seed/packs/hr-leave-request.json --tenant fptshop
# 4. top-down checks (rules §5.8)
kubectl --context kind-agentos get pods -n agentos
curl -sk --resolve agentos.test:8443:127.0.0.1 https://agentos.test:8443/api/healthz
# 5. lanes
make e2e-mcp-admin
make e2e-mcp-onboarding          # driver (A/T/N/R/G checks) then Playwright mcp-onboarding
bash scripts/e2e-local.sh --only golden2,device_recon,device1   # regression of the paths R-8 touched
```

Prerequisites the lane assumes: Keycloak users `e2e-api-peer` (teacher, no other linked machine — like device_recon), `finance.approver`, `admin.platform` (override with `E2E_ONB_USER/APPROVER/ADMIN`). The lane leaves the tenant allow-list widened with the two new tools (idempotent).

## 6. Open questions for B

- **OQ-R8-1 (blocks real machines, not the lane):** the device policy pack caps `max_level` at **L2** (`devices/policy_pack.DEFAULT_MAX_LEVEL`, "L3+ never auto-approved on a machine"). A recorded submit runs at **L3** (truthful: it is a write; its workflow approval is proven upstream). On a real Cowork host it is therefore denied `level_exceeded` (fail-loud, named) until B decides: (a) raise the pack ceiling to L3 per tenant/machine via an admin setting, or (b) carry a server-attested approval reference in the job that lets the host accept an approved L3 job. The lane passes because its simulated host does not enforce the pack.
- **OQ-R8-2:** spec §Design table orders the PPX step before the HR-lead approval; the R-5 gate requires an approval ancestor for every write, so the composer places it after the approval (approval → PPX submit → onboarding_update → notify). Confirm or reword the table.

## 7. Debt to ledger (orchestrator)

1. P2 — real-browser lane for `read_text` (device2-style headed extension replay) not written; R-8 machine side is unit-tested only.
2. P2 — result field names are auto `result_<n>` from the recorder; renaming them needs the recording editor (portal) — today a downstream `${act.result_1}` ref is the only handle.
3. P3 — `replay_web_material` rejects non-string substituted `dynamic_params` (`param_invalid`); a numeric upstream value must be stringified by the producer.
4. P3 — lane agent: mock write tools have no `idempotentHint` (conformance WARN accepted); lane leaves allow-list widened; tool-call ledger masks `employee_id`, so the golden proves the employee via the mock's per-employee answer.
5. P2 — pre-existing red on HEAD: 6× `test_intake_fetch_columns.py::test_contract_*` (test double lacks the `source_columns` kwarg `_teams_contract.py:347` now passes).
6. P3 — pre-existing F401 `_BUILD_HARD_CONTRACT_CODES` in `ai/spec_workflow.py` (on HEAD too).
