# v3-digital-workforce — Chặng 0b / agent `api` (T-33 codemod) — DONE

> Phạm vi: `services/api` · `services/marketplace` · `services/sdk` · `services/domain` · `services/infra` · `scripts/**`
> (trừ `scripts/codemod/**`, `scripts/contracts/**`, `scripts/lint-copy-jargon.mjs`) · Ngày **2026-10-15** · Owner `KhoiPD@fpt.com`
> SoT tên: `contracts/naming-map.json` · Engine: **`scripts/codemod/apply_naming_map.py`** (canonical, KHÔNG viết engine thứ hai)
> Đọc trước khi dùng: **§3 Quyết định tự chọn** (chỗ engine generic không tới được) và **§6 Việc cho chặng 0c**.

## 1. Kết quả + exit gate (output thật)

```
$ python3.12 -m compileall -q services/api services/marketplace services/sdk services/domain services/infra
exit=0                                   # EXIT GATE 1 ✅

$ grep tên cũ trong phạm vi  →  65 lần / 15 token, 100% là keep có chủ ý (§4)   # EXIT GATE 2 ✅

$ python3.12 scripts/codemod/apply_naming_map.py --selftest
[codemod] SELFTEST OK — 42/42 ca đạt

$ bash scripts/secret-scan.sh <245 file đã đổi>
BLOCK=0  WARN=1  INFO=33                 # WARN có sẵn ở HEAD (chứng minh §5)

$ bash scripts/secret-scan.sh --selftest        → 30 passed, 0 failed
$ python3.12 scripts/error_contract_inventory.py --check-baseline docs/reports/error-contract-inventory.json
Error-contract baseline guard passed: no new raw UI render risks.
```

| Hạng mục | Số đo |
|---|---|
| File đã đổi | **244** (api 165 · marketplace 22 · scripts 52 · sdk 3 · domain 1 · infra 1; gồm 5 rename) |
| Dòng | **3301 +/−** (đối xứng tuyệt đối ⇒ chỉ đổi tên, không thêm/bớt logic) |
| Phép thay của engine canonical | 4277 (lượt 1, 243 file) + 1378 (lượt node-scope, 62 file) |
| Rename file (git mv) | **5** |
| Route | **375 → 375** (0 thêm, 0 mất, 0 trùng) · **99 path đổi tên** (§2) |
| Permission | 5/5 · OTel/SSE event 3/3 · JWT claim 1/1 |
| env `AGENTOPS_*` | 0 còn lại ngoài 2 carve-out (`AGENTOPS_VAULT_KEY` ×10, `AGENTOPS_TEST_PG_URL` ×1) |
| metric `agentops_*` | 0 còn lại trong phạm vi |

### Rename file

| Cũ | Mới | Nguồn |
|---|---|---|
| `services/api/routes_agents.py` | `services/api/routes_workers.py` | `python_modules` |
| `services/api/routes_agents_admin.py` | `services/api/routes_workers_admin.py` | `python_modules` |
| `services/api/routes_agent_type_proposals.py` | `services/api/routes_skill_type_proposals.py` | `python_modules` |
| `services/api/role_archetypes.py` | `services/api/role_skill_types.py` | `python_modules` |
| `scripts/check-marketplace-agent.mjs` | `scripts/check-marketplace-worker.mjs` | `file_renames` |

Đăng ký router trong `app.py`: `routes_workers` · `routes_workers_admin` · `routes_skill_type_proposals` (import + `include_router`),
`role_skill_types` (dùng bởi `authz_evaluator.py`, `legacy_role_map.py`). `include_router` **62 → 62** (không mất router nào).

## 2. Bảng path cũ → mới (99 route)

|---|---|---|---|
| GET | `/admin/agents` | `/admin/workers` | `routes_workers_admin.py` |
| POST | `/admin/agents` | `/admin/workers` | `routes_workers_admin.py` |
| PUT | `/admin/agents/{agent_id}` | `/admin/workers/{worker_id}` | `routes_workers_admin.py` |
| GET | `/admin/archetypes` | `/admin/skill-types` | `routes_registry_admin.py` |
| PUT | `/admin/archetypes/{type_id}` | `/admin/skill-types/{type_id}` | `routes_registry_admin.py` |
| GET | `/agent-type-proposals` | `/skill-type-proposals` | `routes_skill_type_proposals.py` |
| POST | `/agent-type-proposals` | `/skill-type-proposals` | `routes_skill_type_proposals.py` |
| GET | `/agent-type-proposals/{proposal_id}` | `/skill-type-proposals/{proposal_id}` | `routes_skill_type_proposals.py` |
| PATCH | `/agent-type-proposals/{proposal_id}` | `/skill-type-proposals/{proposal_id}` | `routes_skill_type_proposals.py` |
| POST | `/agent-type-proposals/{proposal_id}/approve` | `/skill-type-proposals/{proposal_id}/approve` | `routes_skill_type_proposals.py` |
| POST | `/agent-type-proposals/{proposal_id}/reject` | `/skill-type-proposals/{proposal_id}/reject` | `routes_skill_type_proposals.py` |
| POST | `/agent-type-proposals/{proposal_id}/withdraw` | `/skill-type-proposals/{proposal_id}/withdraw` | `routes_skill_type_proposals.py` |
| GET | `/agents` | `/workers` | `routes_workers.py` |
| POST | `/agents` | `/workers` | `routes_workers.py` |
| GET | `/agents/{agent_id}` | `/workers/{worker_id}` | `routes_workers.py` |
| PUT | `/agents/{agent_id}` | `/workers/{worker_id}` | `routes_workers.py` |
| DELETE | `/agents/{agent_id}` | `/workers/{worker_id}` | `routes_workers.py` |
| PUT | `/agents/{agent_id}/config` | `/workers/{worker_id}/config` | `routes_workers.py` |
| GET | `/archetypes` | `/skill-types` | `routes_workers.py` |
| GET | `/archetypes/{type_id}/config-schema` | `/skill-types/{type_id}/config-schema` | `routes_workers.py` |
| POST | `/internal/agent-invocations/{invocation_id}/finish` | `/internal/worker-invocations/{invocation_id}/finish` | `routes_internal.py` |
| POST | `/internal/agent-invocations/{invocation_id}/progress` | `/internal/worker-invocations/{invocation_id}/progress` | `routes_internal.py` |
| GET | `/org-chart` | `/workforce/org-chart` | `routes_org_chart.py` |
| GET | `/runs/{run_id}/agent-work` | `/runs/{run_id}/skill-work` | `routes_runs_reports.py` |
| POST | `/runs/{run_id}/agents/{agent_id}/rerun` | `/runs/{run_id}/skills/{skill_id}/rerun` | `routes_runs.py` |
| POST | `/sessions/{session_id}/bind-agent` | `/sessions/{session_id}/bind-worker` | `routes_sessions_bindings.py` |
| GET | `/v1/agents/{agent_id}/recordings` | `/skills/{skill_id}/recordings` | `routes_recording_library.py` |
| POST | `/v1/agents/{agent_id}/recordings/start` | `/skills/{skill_id}/recordings/start` | `routes_recording.py` |
| GET | `/v1/agents/{agent_id}/recordings/{recording_id}` | `/skills/{skill_id}/recordings/{recording_id}` | `routes_recording_library.py` |
| PUT | `/v1/agents/{agent_id}/recordings/{recording_id}` | `/skills/{skill_id}/recordings/{recording_id}` | `routes_recording_versions.py` |
| POST | `/v1/agents/{agent_id}/recordings/{recording_id}/detect` | `/skills/{skill_id}/recordings/{recording_id}/detect` | `routes_recording_versions.py` |
| GET | `/v1/agents/{agent_id}/recordings/{recording_id}/diff` | `/skills/{skill_id}/recordings/{recording_id}/diff` | `routes_recording_versions.py` |
| POST | `/v1/agents/{agent_id}/recordings/{recording_id}/discard` | `/skills/{skill_id}/recordings/{recording_id}/discard` | `routes_recording_discard.py` |
| POST | `/v1/agents/{agent_id}/recordings/{recording_id}/rerecord` | `/skills/{skill_id}/recordings/{recording_id}/rerecord` | `routes_recording_versions.py` |
| POST | `/v1/agents/{agent_id}/recordings/{recording_id}/rollback` | `/skills/{skill_id}/recordings/{recording_id}/rollback` | `routes_recording_versions.py` |
| POST | `/v1/agents/{agent_id}/recordings/{recording_id}/stop` | `/skills/{skill_id}/recordings/{recording_id}/stop` | `routes_recording.py` |
| WEBSOCKET | `/v1/agents/{agent_id}/recordings/{recording_id}/stream` | `/skills/{skill_id}/recordings/{recording_id}/stream` | `routes_recording.py` |
| POST | `/v1/agents/{agent_id}/recordings/{recording_id}/stream-ticket` | `/skills/{skill_id}/recordings/{recording_id}/stream-ticket` | `routes_ws_tickets.py` |
| POST | `/v1/agents/{agent_id}/recordings/{recording_id}/test-run` | `/skills/{skill_id}/recordings/{recording_id}/test-run` | `routes_recording_library.py` |
| GET | `/v1/agents/{agent_id}/recordings/{recording_id}/test-run/file` | `/skills/{skill_id}/recordings/{recording_id}/test-run/file` | `routes_recording_library.py` |
| GET | `/v1/agents/{agent_id}/recordings/{recording_id}/test-run/status` | `/skills/{skill_id}/recordings/{recording_id}/test-run/status` | `routes_recording_library.py` |
| GET | `/v1/agents/{agent_id}/recordings/{recording_id}/versions` | `/skills/{skill_id}/recordings/{recording_id}/versions` | `routes_recording_versions.py` |
| GET | `/v1/datasets/catalog` | `/datasets/catalog` | `routes_dataset.py` |
| POST | `/v1/datasets/validate-sample` | `/datasets/validate-sample` | `routes_dataset.py` |
| POST | `/v1/mcp` | `/mcp` | `routes_mcp.py` |
| GET | `/v1/setup/teams/{sid}/recordings/{rid}/params` | `/setup/teams/{sid}/recordings/{rid}/params` | `routes_recording_params.py` |
| POST | `/v1/setup/teams/{sid}/recordings/{rid}/params` | `/setup/teams/{sid}/recordings/{rid}/params` | `routes_recording_params.py` |
| GET | `/v1/tasks/pending` | `/tasks/pending` | `routes_tasks.py` |
| GET | `/v1/tasks/{task_id}` | `/tasks/{task_id}` | `routes_tasks.py` |
| POST | `/v1/tasks/{task_id}/complete` | `/tasks/{task_id}/complete` | `routes_tasks.py` |
| GET | `/v1/teams` | `/teams` | `routes_teams_drafts.py` |
| GET | `/v1/teams/fetch/live-capabilities` | `/teams/fetch/live-capabilities` | `routes_teams_specs.py` |
| POST | `/v1/teams/from-requirement` | `/teams/from-requirement` | `routes_teams.py` |
| GET | `/v1/teams/report/formats` | `/teams/report/formats` | `routes_teams_specs.py` |
| GET | `/v1/teams/reuse/agents` | `/teams/reuse/skills` | `routes_teams_specs.py` |
| DELETE | `/v1/teams/{session_id}` | `/teams/{session_id}` | `routes_teams_draft_delete.py` |
| GET | `/v1/teams/{session_id}` | `/teams/{session_id}` | `routes_teams_drafts.py` |
| PATCH | `/v1/teams/{session_id}` | `/teams/{session_id}` | `routes_teams_drafts.py` |
| POST | `/v1/teams/{session_id}/activate` | `/teams/{session_id}/activate` | `routes_teams_activate.py` |
| PATCH | `/v1/teams/{session_id}/activities/{agent_id}/config` | `/teams/{session_id}/activities/{skill_id}/config` | `routes_teams_activity_config.py` |
| POST | `/v1/teams/{session_id}/agents/{agent_id}/operations/{op_id}/fetch-secret` | `/teams/{session_id}/skills/{skill_id}/operations/{op_id}/fetch-secret` | `routes_teams_specs.py` |
| PATCH | `/v1/teams/{session_id}/agents/{agent_id}/operations/{op_id}/fetch-source` | `/teams/{session_id}/skills/{skill_id}/operations/{op_id}/fetch-source` | `routes_teams_specs.py` |
| GET | `/v1/teams/{session_id}/agents/{agent_id}/spec` | `/teams/{session_id}/skills/{skill_id}/spec` | `routes_teams_specs.py` |
| PATCH | `/v1/teams/{session_id}/agents/{agent_id}/spec` | `/teams/{session_id}/skills/{skill_id}/spec` | `routes_teams_specs.py` |
| POST | `/v1/teams/{session_id}/chat` | `/teams/{session_id}/chat` | `routes_teams_chat.py` |
| POST | `/v1/teams/{session_id}/chat/undo` | `/teams/{session_id}/chat/undo` | `routes_teams_chat.py` |
| POST | `/v1/teams/{session_id}/directive` | `/teams/{session_id}/directive` | `routes_teams_directives.py` |
| POST | `/v1/teams/{session_id}/directive/approve` | `/teams/{session_id}/directive/approve` | `routes_teams_directives.py` |
| POST | `/v1/teams/{session_id}/directive/undo` | `/teams/{session_id}/directive/undo` | `routes_teams_directives.py` |
| POST | `/v1/teams/{session_id}/graph/operations` | `/teams/{session_id}/graph/operations` | `routes_teams_graph_operations.py` |
| GET | `/v1/teams/{session_id}/intake` | `/teams/{session_id}/intake` | `_intake_routes_read.py` |
| POST | `/v1/teams/{session_id}/intake` | `/teams/{session_id}/intake` | `routes_intake.py` |
| POST | `/v1/teams/{session_id}/intake/confirm` | `/teams/{session_id}/intake/confirm` | `routes_intake.py` |
| POST | `/v1/teams/{session_id}/intake/dry-run` | `/teams/{session_id}/intake/dry-run` | `_intake_routes_dry_run.py` |
| POST | `/v1/teams/{session_id}/intake/infer-join` | `/teams/{session_id}/intake/infer-join` | `_intake_routes_read.py` |
| POST | `/v1/teams/{session_id}/intake/sample-columns` | `/teams/{session_id}/intake/sample-columns` | `_intake_routes_read.py` |
| DELETE | `/v1/teams/{session_id}/intake/sample-columns` | `/teams/{session_id}/intake/sample-columns` | `_intake_routes_read.py` |
| POST | `/v1/teams/{session_id}/intake/sample-columns/sheet` | `/teams/{session_id}/intake/sample-columns/sheet` | `_intake_routes_read.py` |
| PUT | `/v1/teams/{session_id}/intake/test-input` | `/teams/{session_id}/intake/test-input` | `_intake_test_inputs.py` |
| POST | `/v1/teams/{session_id}/propose` | `/teams/{session_id}/propose` | `routes_teams_propose.py` |
| POST | `/v1/teams/{session_id}/recordings/{recording_id}/columns` | `/teams/{session_id}/recordings/{recording_id}/columns` | `routes_recording_columns.py` |
| POST | `/v1/teams/{session_id}/refine` | `/teams/{session_id}/refine` | `routes_teams.py` |
| GET | `/v1/teams/{session_id}/stream` | `/teams/{session_id}/stream` | `routes_teams.py` |
| POST | `/v1/teams/{session_id}/telemetry` | `/teams/{session_id}/telemetry` | `routes_teams_chat.py` |
| POST | `/v1/teams/{session_id}/trial` | `/teams/{session_id}/trial` | `routes_teams_trial.py` |
| POST | `/v1/teams/{session_id}/validate` | `/teams/{session_id}/validate` | `routes_teams_activate.py` |
| GET | `/v1/tools` | `/tools` | `routes_mcp.py` |
| POST | `/v2/sessions/{session_id}/bind-agent` | `/v2/sessions/{session_id}/bind-worker` | `routes_v2_sessions_actions.py` |
| POST | `/v2/setup/agents/{agent_id}/recordings/start` | `/v2/setup/skills/{skill_id}/recordings/start` | `routes_v2_setup.py` |
| GET | `/v2/setup/agents/{agent_id}/recordings/{recording_id}` | `/v2/setup/skills/{skill_id}/recordings/{recording_id}` | `routes_v2_recording.py` |
| PUT | `/v2/setup/agents/{agent_id}/recordings/{recording_id}` | `/v2/setup/skills/{skill_id}/recordings/{recording_id}` | `routes_v2_setup.py` |
| POST | `/v2/setup/agents/{agent_id}/recordings/{recording_id}/detect` | `/v2/setup/skills/{skill_id}/recordings/{recording_id}/detect` | `routes_v2_setup.py` |
| POST | `/v2/setup/agents/{agent_id}/recordings/{recording_id}/discard` | `/v2/setup/skills/{skill_id}/recordings/{recording_id}/discard` | `routes_v2_setup.py` |
| POST | `/v2/setup/agents/{agent_id}/recordings/{recording_id}/stop` | `/v2/setup/skills/{skill_id}/recordings/{recording_id}/stop` | `routes_v2_setup.py` |
| WEBSOCKET | `/v2/setup/agents/{agent_id}/recordings/{recording_id}/stream` | `/v2/setup/skills/{skill_id}/recordings/{recording_id}/stream` | `routes_v2_recording.py` |
| POST | `/v2/setup/agents/{agent_id}/recordings/{recording_id}/stream-ticket` | `/v2/setup/skills/{skill_id}/recordings/{recording_id}/stream-ticket` | `routes_v2_recording.py` |
| POST | `/v2/setup/agents/{agent_id}/recordings/{recording_id}/test-run` | `/v2/setup/skills/{skill_id}/recordings/{recording_id}/test-run` | `routes_v2_recording.py` |
| GET | `/v2/setup/agents/{agent_id}/recordings/{recording_id}/test-run/file` | `/v2/setup/skills/{skill_id}/recordings/{recording_id}/test-run/file` | `routes_v2_recording.py` |
| GET | `/v2/setup/agents/{agent_id}/recordings/{recording_id}/test-run/status` | `/v2/setup/skills/{skill_id}/recordings/{recording_id}/test-run/status` | `routes_v2_recording.py` |

**Không đổi tiền tố version cho `/v2*`** (`/v2`, `/v2/setup`): KHÔNG có trong `api_paths`, và bỏ `/v2` sẽ **trùng route** —
vd `/v2/sessions/{id}/bind-worker` ↔ `/sessions/{id}/bind-worker` (routes_sessions_bindings), `/v2/setup/skills/{sid}/recordings/{rid}`
↔ `/skills/{sid}/recordings/{rid}` (routes_recording_library). Cần B/T-37 quyết số phận portal-v2 route (OQ-0b-1).

## 3. Quyết định tự chọn — chỗ engine generic KHÔNG tới được (kèm bằng chứng)

| # | Quyết định | Vì sao (bằng chứng đã verify) |
|---|---|---|
| D1 | **Mở rộng node-scope cho 62 file `services/api`** (intake · teams draft/spec · recording · errors · rerun · e2e) ngoài `identifiers[].paths` của map (chỉ có `routes_teams*`, `routes_builder*`) | Hợp đồng + code thật đã là *skill*: `contracts/schemas/skill-spec.schema.json` dùng `skill_id`; runtime đã đổi `canonical_skill_id`, `slug_skill_id`, `skill_input_columns`, `op_to_skill(skill_id=…)`; DDL mới `skill_recordings.skill_id`, `human_tasks.skill_id`, `recording_sessions_live.skill_id`. Nếu để roster ⇒ `spec.get("worker_id")` trên skill_spec + import vỡ. Chạy bằng **chính rule canonical** (import `apply_naming_map`, chỉ mở rộng tập path) — không có luật tên riêng |
| D2 | **SQL theo `columns` + DDL mới, không theo scope của file** | `columns` là "thẩm quyền cao nhất cho DB"; engine một-lượt không giải được theo từng câu lệnh. 15 phép sửa có đếm kỳ vọng (fail-loud): `workflow_session_bindings.worker_id`, `workers`(không phải `skills`) cho hàng sổ auto-create, `skill_recordings.skill_id`, `worker_capabilities.capability` |
| D3 | **Tên symbol xuyên biên lấy theo NƠI ĐỊNH NGHĨA (đã grep code thật), không suy từ map** | `slug_skill_id(…, "skill")` (ids.py đã đổi, default fallback `"skill"` — để `"worker"` sẽ slug sai ⇒ mất binding, đúng lớp lỗi module docstring cảnh báo) · `USECASE6_FETCH_SKILL_ID` · `vault.bind_worker/unbind_worker/bound_workers` · `caller_worker_id` · `try_admit(worker_id=)` · `BrowserRecorder(worker_id=)` · `bind_draft_session(worker_id=)` · `put_api_secret(worker_id=)` |
| D4 | `ff_rerun_agent_*` → **`ff_rerun_skill_*`**, env `FF_RERUN_SKILL`, khoá cờ tenant `ff.rerun_skill` | Một tên xuyên `config_flags.py` → `config.py` → `routes_runs.py`; endpoint rerun **một kỹ năng** (`/runs/{run_id}/skills/{skill_id}/rerun`). Để roster ⇒ import vỡ (`config.py` không export `ff_rerun_skill_enabled`) |
| D5 | SSE/OTel event = **`worker.reran` · `worker.transitioned`** | `otel_attributes` là SoT. Engine xếp `identifiers` TRƯỚC `otel_attributes` ⇒ file node ra `skill.transitioned`, file roster ra `worker.transitioned` = **hai tên cho một event** (FE mất refresh). Đã ép về 1 tên, khớp `routes_internal.py` |
| D6 | `secret-scan.sh` whitelist dev-cred giữ **cả** `agentos:agentos` **và** `agentops:agentops` | `agentops:agentops` vẫn còn ở `infra/helm/bootstrap/install-all.sh`, `.gitlab-ci.yml` (ngoài phạm vi tôi). Thu hẹp whitelist của cổng bảo mật ⇒ BLOCK giả ⇒ dụ người dùng `--no-verify`. `--selftest` 30/30 sau sửa |
| D7 | `scripts/.code-health-size-baseline.tsv`: cập nhật **5 path** đã rename (2 api, 2 runtime, 1 test) | Ratchet khoá theo path; path cũ mất ⇒ file legacy thành "file mới quá budget" ⇒ chặn commit. LOC không đổi (409/477/623/600 = đúng ceiling) |
| D8 | Sửa mạo từ tiếng Anh: `an worker|an skill` → `a worker|a skill` (**34** chỗ) | Hệ quả văn phong của phép thay token; không đổi hành vi |
| D9 | `capability_name` → `capability` (5 chỗ, cả SQL lẫn đọc row) | `columns["agent_capabilities.capability_name"]="capability"`; DDL `worker_capabilities(capability)` |
| D10 | GIỮ `agentops.test` trong default/host (10 chỗ) | `keep` literal của map (host v2). ⚠️ Hệ quả: default của code v3 (`s3_external_url`, `--base-url` của e2e) vẫn trỏ host v2 ⇒ **T-35 quyết** có đổi sang `agentos.test` không (OQ-0b-2) |

## 4. Tên cũ còn lại = 65 lần / 15 token — TẤT CẢ là keep có chủ ý (exit gate 2)

| Token | n | Lý do keep |
|---|---|---|
| `agentops.test` (trong `agentops`) | 17 | `keep` literal — host v2 (config default, e2e `--base-url`, k6, set_minio_cors, render-helm grep) + 2 lần `agentops:agentops` ở `secret-scan.sh` (D6) |
| `user_agent` / `USER_AGENT` / `User-Agent` | 20 | `keep` — chuẩn HTTP (`price_crawler_user_agent`, `AGENTOS_*_USER_AGENT`) |
| `AGENTOPS_VAULT_KEY` | 10 | carve-out ADR-0069 §6 |
| `agentic` / `Agentic` | 6 | `keep` — op kind `agentic_enrich` + OWASP Agentic Top 10 |
| `AgentIOFlow`, `AgentProfilePanel`, `AgentSpecForm`, `AgentSpecRows`, `AgentCatalog`, `AgentTypeProposals` | 8 | path/tên component **`services/ui/**` legacy** nằm trong `.code-health-size-baseline.tsv` + `.fe-checks-allowlist.json`; `services/ui/**` thuộc `exclude_paths` (OQ-38) ⇒ entry phải giữ tên cũ, file vẫn tồn tại trên đĩa |
| `AgentKind` | 2 | `keep` — chỉ còn trong comment lịch sử v2 |
| `AGENTOPS_TEST_PG_URL` | 1 | carve-out ADR-0069 §6 |
| `agentos.frt.vn` (brand đã đổi) | — | ⚠️ UA bot + URL liên hệ đổi theo `brand_tokens`: `AgentOSPriceBot/1.0 (+https://agentos.frt.vn/bot)`, `agentos@frt.vn`. **Chưa verify DNS/mailbox tồn tại** (OQ-0b-3) |

## 5. Hợp đồng ở biên — đã đọc CẢ HAI PHÍA (§8.5)

| Hợp đồng | Phía tôi (services/api) | Phía kia | Trạng thái |
|---|---|---|---|
| JWT claim | `Principal.worker_id` ← `claims.get("worker_id")`; fallback `azp == "agentos-runtime"` / `agentos-runtime-*` **giữ** (B-P1-05) | `infra/keycloak/agentos-realm.template.json` có `clientId: agentos-runtime` (đã verify) | ✅ khớp |
| ws-ticket | payload key `worker_id` ↔ `verify_ws_ticket` dựng lại `Principal(worker_id=…)` | nội bộ file, round-trip 2 chiều | ✅ khớp |
| SessionVault | `bind_worker` · `unbind_worker` · `bound_workers` · `mark_service_eligible(…, worker_id)` · `get(…, caller_worker_id=)` | `services/runtime/session_vault*.py` (đã verify chữ ký) | ✅ khớp |
| recording engine / live store | `BrowserRecorder(worker_id=)`, `try_admit(worker_id=)`, `bind_draft_session(worker_id=)` | runtime khai `worker_id` | ✅ khớp code **nay** — xem ⚠️ F1 |
| spec/ids · ai | `slug_skill_id(x,"skill")`, `validate_skill_spec`, `canonical_skill_id`, `is_non_op_skill_type`, `op_to_skill`, `list_reusable_skills(skill_type=)`, `skill_input_columns`, `resolve_persona(skill_type=)`, `generate_skill_specs`, `_NON_OP_SKILL_TYPES`, `USECASE6_FETCH_SKILL_ID` | `services/runtime/{specs,ai}/**` | ✅ khớp (grep từng symbol) |
| registry | `worker_registry`, `Worker`, `WorkerRegistry`, `WorkerRouter`, `WorkerUnavailableError`, `register_finance_workers`, `_FINANCE_WORKERS`, `_HUMAN_WORKER`, `skill_type_for_worker`, `spec.worker_id`/`spec.skill_type` | `services/runtime/workers/**` | ✅ khớp |
| skill_types | `list_skill_types`, `get_skill_type`, `get_skill_type_label`, `skill_type_store`, `SkillTypeNotFoundError`, `SkillTypeValidationError` | `services/runtime/skill_types/**` | ✅ khớp |
| **FE ui-v2** | `/v2/setup/skills/{skill_id}/recordings/*`, `/v2/sessions/{session_id}/bind-worker` (body `worker_id`), `/teams/{sid}/skills/{skill_id}/spec`, `/teams/{sid}/activities/{skill_id}/config`, `/skill-type-proposals`, `/workers`, `/skill-types`, `/workforce/org-chart`, `/runs/{run_id}/skill-work`, `/runs/{run_id}/skills/{skill_id}/rerun`, event SSE `worker.transitioned`/`worker.reran` | `services/ui-v2/src/lib/api.ts` — **agent FE phải khớp**; chú ý `bind-worker` nhận `worker_id` (không phải `skill_id`, đúng `disambiguation.known_exceptions_in_node_scope`) | ⚠️ cần agent FE đối chiếu |
| **FE ui legacy** | path/field đã đổi | `services/ui/**` trong `exclude_paths`, vẫn gọi `/agents`, `/agent-work`, `agent.transitioned` | ⚠️ sẽ vỡ — đã biết trước (OQ-38 / N-2) |

### Kiểm biên bằng lệnh (không phán đoán)
`MODULE` (module import tồn tại) · `SYMBOL` (module đích export tên đó) · `ATTR` (`module.symbol` tồn tại) · `KWARG` (keyword khớp chữ ký) trên **toàn bộ .py của phạm vi**:
**2 vấn đề, cả hai KHÔNG do chặng này** (§6 F3–F4). Bộ kiểm đã test âm: cố tình đổi `record_skill_rerun` → `record_skill_rerun_TYPO` ⇒ báo `ATTR … không có 'record_skill_rerun_TYPO'` ⇒ "0 vấn đề" là bằng chứng thật, không phải checker im lặng.
Bảng route dựng từ prefix-chain + decorator, so HEAD ↔ nay: **PARAM 0 · DUP 0 · MAP 0** (mọi path mới == `api_paths(path HEAD)`).

## 6. Việc cho chặng 0c / agent khác (KHÔNG tự sửa — ngoài phạm vi file)

| # | Sev | Việc | Bằng chứng |
|---|---|---|---|
| **F1** | **P0** | `services/runtime/recording_live_store.py` ghi `recording_sessions_live(… worker_id …)` nhưng **DDL mới là `skill_id`** (`migrations/recording_sessions_live.py:32`) ⇒ chạy là lỗi "column does not exist". Cùng lớp lỗi: runtime để recording lane theo roster, DDL theo `columns` | đọc cả 2 phía: `recording_live_store.py:22,46,97` vs DDL `skill_id TEXT NOT NULL` |
| **F2** | **P1** | `workers` **không có cột `skill_type`** (bỏ `agents.archetype` theo `columns_dropped`/OQ-22) nhưng 8 câu SQL trong phạm vi tôi vẫn đọc/ghi `skill_type`: `routes_workers.py:199,214,316` · `routes_workers_admin.py:142,164` · `routes_recording.py:183` · `_provisional_recording_binding.py:123` · `scripts/seed_db.py:87,98` · `scripts/seed_browser_download_demo.py:63`. **Không tự sửa**: suy loại kỹ năng từ `job_roles.default_skill_types` là thiết kế của T-33/T-41 (ADR-0058 §6), vá tay = bịa | `ddl_check` đối chiếu `services/runtime/migrations/**`: `workers` = [worker_id, display_name, description, job_role_id, org_unit_id, owner_sub, manager_sub, visibility, workplace, delegation_level, status, config_json, retry_policy, risk_level, owner_role, version, tenant_id, …] |
| **F3** | **P1** | Bảng `tasks` **không được CREATE** trong migrations mới (chỉ `ALTER TABLE tasks ADD COLUMN tenant_id` có guard tồn tại), và `contributions` mới thiếu `task_id`/`payload` mà `repos/tasks.py` đang SELECT/INSERT | `grep -rn 'CREATE TABLE.*tasks' services/runtime` → chỉ `human_tasks`; `migrations_run.py:15` docstring nhắc `tasks.assigned_worker_id REFERENCES workers(worker_id)` |
| **F4** | **P2** | **Lỗi có sẵn ở HEAD**: `routes_v2_setup.py:130` `from .routes_teams_drafts import delete_draft` — `routes_teams_drafts` chỉ import `delete_router`, không export `delete_draft` ⇒ ImportError khi gọi `DELETE /teams/{sid}` (lazy import). KHÔNG do chặng này | `git show HEAD:services/api/routes_teams_drafts.py \| grep delete_draft` → rỗng |
| **F5** | **P3** | `scripts/seed_db.py:136` import `services.runtime.migrations.workers_rename_kind_to_skill_type` — module nguồn (`agents_rename_kind_to_archetype.py`) **đã bị T-33 xoá** khi thay migrations. Nằm trong `try/except` nên không crash, nhưng là code chết + in NOTE mỗi lần seed | `git ls-tree HEAD services/runtime/migrations/ \| grep archetype` → có ở HEAD; nay không còn |
| **F6** | **P3** | `scripts/contracts/.venv/**` bị `scripts/lint-guardrails.sh` (chế độ whole-repo) quét ⇒ ~150 BLOCK size-budget giả. Hook chạy diff-scoped nên không chặn commit, nhưng CI whole-repo sẽ đỏ | `lint-guardrails.sh` whole-repo: 195 error, **0 trong phạm vi T-33** (HEAD cũng 0) |
| **F7** | **P3** | `services/marketplace/seed/*.json` (23 file): display name `"… Agent"` → `"… Worker"`. Đúng brand nhưng từ vựng hiển thị chuẩn là **"Nhân viên số"/"Digital worker"** (`i18n_terms`) ⇒ cần review copy cùng T-3/T-4/T-37 | `git diff services/marketplace/seed/tax_reconciliation.json` |

## 7. Open Question cần B/orchestrator

- **OQ-0b-1** — `/v2*` (portal-v2) giữ tiền tố version (bỏ sẽ trùng route, chứng minh ở §2). Giữ vĩnh viễn, hay T-37 chuyển portal-v2 sang path không version + xoá route v1 tương ứng?
- **OQ-0b-2** — default code v3 vẫn trỏ `agentops.test` (`keep` của map): `config.py:42` `s3_external_url`, `config_fallback.py:30`, `scripts/e2e/*` `--base-url`, `scripts/load-test/k6-ci-gate.js`, `scripts/set_minio_cors.py`. T-35 (ns `agentos`, host `agentos.test`) có đổi default không?
- **OQ-0b-3** — UA bot + liên hệ đã brand-rename: `AgentOSPriceBot/1.0 (+https://agentos.frt.vn/bot)`, `AgentOSSocialBot/…`, `agentos@frt.vn` (`scripts/generate-tech-doc.py:79`). Chưa verify DNS/mailbox tồn tại — robots.txt của đối tác đánh giá theo UA này.
- **OQ-0b-4** — `recording_sessions_live` / recording lane: chốt **một** phía cho toàn hệ (DDL đang `skill_id`; runtime code đang `worker_id`) — tôi đã theo DDL trong `services/api`. Cần F1 sửa runtime để khỏi lệch.

## 8. Việc KHÔNG làm (đúng phạm vi)

- Không chạm `services/runtime/**`, `services/tests/**`, `services/ui*/**`, `contracts/**`, `infra/**`, `docs/**` (agent khác). Báo cáo engine: **243 file đổi, 0 file ngoài phạm vi**.
- Không chạm `scripts/codemod/**`, `scripts/contracts/**`, `scripts/lint-copy-jargon.mjs` (`git status` xác nhận untouched).
- Không sửa DDL/migration (F1–F3 là việc T-33/T-41), không tự suy `job_role` để vá F2.
- Không chạy pytest: harness PG-only cần `AGENTOPS_TEST_PG_URL` + `services/tests/**` đang do agent khác codemod ⇒ **chặng 0c chạy full pytest** (theo kế hoạch orchestrator). Bù lại chặng này verify bằng compileall + 4 lớp kiểm biên AST + bảng route HEAD↔nay (§5).
- Không commit (luật chặng).

## 9. Context7

Không thêm/đổi dependency nào (0 thay đổi trong `services/requirements.txt`, `pyproject.toml`, `package.json`). Codemod chỉ dùng stdlib (`re`, `ast`, `json`, `tokenize`) qua engine canonical ⇒ **không có mục Context7 cần verify** cho chặng này.
