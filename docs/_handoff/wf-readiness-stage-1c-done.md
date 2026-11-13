# wf-readiness — Stage 1, agent C (T-3 tool) — done 2026-10-30

> Spec: `docs/specs/wf-readiness.html` (T-3, R-1..R-4, R-8) · Orchestrator: `docs/_handoff/wf-readiness.md`
> Không commit. Không test ở stage này (T-4 = stage 2); code viết dạng hàm thuần `(ctx, subject, sources)` để test được offline.

## Files + LOC (`wc -l`)

| File | LOC | Vai trò |
|---|---|---|
| `scripts/wf_readiness.py` | 161 | CLI, tìm WF qua loader discovery, compile (`resolve_usages` + `loader.published_definition`), chạy 8 layer, in JSON/MD, exit code |
| `scripts/_wf_readiness_sources.py` | 297 | `Sources` (export file / DB / none), env.ci diffs (PyYAML — đã có trong `services/requirements.txt`), fixture mock + `verified_against`, e2e texts, drafts, bảng key env theo transport |
| `scripts/_wf_readiness_layers.py` | 500 | `Subject` + 8 `check_<layer>` + `run_layers` (ngay mức budget 500, guardrail `-le` ⇒ pass) |
| `scripts/_wf_readiness_report.py` | 161 | `Gap` (vocab đóng, raise khi lệch), `report_json`, `report_markdown` (tiếng Việt, theo owner → layer), `exit_code`, `summary` |

`uvx ruff check` (0.17.3; `.venv` không có ruff) trên 4 file: **All checks passed**. `bash scripts/lint-guardrails.sh` whole-repo: không dòng nào nêu `wf_readiness` (326 warning sẵn có của repo, không thêm).

## Exit gate (đã chạy)

| Lệnh | Kết quả |
|---|---|
| `.venv/bin/python scripts/wf_readiness.py --workflow wf_hr_12 --json` | JSON, **exit 1** (1 missing `test/e2e_lane`, 7 unknown vì không có registry) |
| `… --workflow wf_hr_12 --endpoints <export inside/ci=planned>` | **exit 1**; gap `tool/mcp_team @s01_list_employee_changes mcp_endpoints[inside,ci]: status=planned` = missing (đúng yêu cầu gate) |
| `… --endpoints bad.json` (thiếu key) | fail loud: `cannot load sources: export: missing key(s) [...]`, exit 4 |
| `… --workflow nope` | `workflow 'nope' not found in the shipped packs`, **exit 3** |
| `… --workflow wf_hr_12 --db` (không PG) | fail loud `AGENTOS_DB_URL must be a postgresql:// URL`, exit 4 (đường DB qua `import_mcp_endpoints._open_store` + `export_registry` — chưa chạy được trên PG, ghi "chưa chạy — cần PG") |
| Loop mọi pack ship (`worker_packs(shipped_pack_paths())` → 66 workflow) | **0 traceback**, mọi exit = 1 (mỗi WF đều thiếu ít nhất `e2e_lane`; không WF nào được nhắc trong `scripts/e2e/`) |
| `--md <out>` | MD tiếng Việt nhóm theo owner → layer, bảng `Trạng thái · Bước · Đối tượng · Bằng chứng · Cách đóng` |

## JSON shape (đầu ra thật của `wf_hr_12` với export inside/ci=planned, mục `ok` cắt bớt)

```json
{
  "workflow": "wf_hr_12", "pack": "hr-h6-social-insurance", "pack_version": "1.0.0",
  "generated_at": "2026-10-30T09:32:21+00:00",
  "sources": {"endpoints": "file", "environment": "ci", "env_ci_diffs": true,
              "env_ci_files": ["agentos-api.env.ci.add.yaml", "agentos-worker.env.ci.add.yaml"],
              "e2e_files": 51},
  "gaps": [
    {"layer": "tool", "owner": "mcp_team", "status": "unknown", "step": "s01_list_employee_changes",
     "subject": "inside.list_employee_changes verified_against",
     "evidence": "fixture không có field verified_against",
     "fix_hint": "đối chiếu inside.list_employee_changes với hệ thống thật rồi ghi verified_against: YYYY-MM-DD trong tools/mcp_mock/fixtures/inside.json"},
    {"layer": "tool", "owner": "mcp_team", "status": "missing", "step": "s01_list_employee_changes",
     "subject": "mcp_endpoints[inside,ci]", "evidence": "status=planned, base_url_set=False",
     "fix_hint": "python scripts/import_mcp_endpoints.py <workbook> --apply --actor <user> (status=verified cho inside/ci)"},
    {"layer": "env", "owner": "devops", "status": "missing", "step": null,
     "subject": "mcp_credentials[fptshop,inside]", "evidence": "chưa có credential cho server",
     "fix_hint": "chủ kỹ năng gắn credential trên trang Kết nối hệ thống (mcp_credentials)"},
    {"layer": "test", "owner": "agentos", "status": "missing", "step": null,
     "subject": "e2e_lane", "evidence": "không lane nào trong scripts/e2e/ nhắc wf_hr_12",
     "fix_hint": "thêm workflow vào một lane scripts/e2e/*.py (scripts/e2e-local.sh LANES_ALL)"}
  ],
  "summary": {
    "by_layer": {"tool": {"missing": 1, "unknown": 1, "ok": 4}, "skill": {"missing": 0, "unknown": 0, "ok": 3},
                 "table": {"...": "…"}, "file": {}, "structure": {}, "env": {}, "test": {}, "governance": {}},
    "by_owner": {"agentos": {"missing": 1, "unknown": 0, "ok": 6}, "mcp_team": {}, "data_owner": {},
                 "business": {}, "devops": {}, "builder": {}},
    "by_status": {"missing": 3, "unknown": 1, "ok": 19}, "exit": 1
  }
}
```

Mọi `by_layer`/`by_owner` luôn có đủ 8 layer / 6 owner với 3 status (0 khi không có). Thứ tự `gaps`: layer (thứ tự báo cáo) → step → subject → status (deterministic; dedupe). `generated_at` là thời điểm chạy (test nên bỏ field này khi so snapshot). `--pack <file>` không `--workflow` ⇒ workflow đầu tiên của pack (như `loader.published_definition` mặc định).

## Bằng chứng thật từng lớp (file:function)

| layer | Bằng chứng đọc | Hàm |
|---|---|---|
| tool | `ctx.catalog_tool` (`dwf_catalog.tool_row`) · `_pack_lint_readiness.check_readiness` (**gọi với `status` ép = published** — câu hỏi "sẵn sàng chạy thật" đúng bằng câu hỏi "được publish chưa"; wrap Finding `planned_tool`) · `tools/mcp_mock/contract.validate_fixture` rồi tìm tool trong `fixtures/<server>.json` · `contract.tool_verified_against` (fallback đọc key thô nếu helper chưa có; **hiện helper đã có**, khớp chữ ký `(tool) -> str | None`) · `sources.endpoints[(server, env)].status == "verified"` · `sources.servers[(tenant, server)].enabled` cho mọi tenant của WF (`pack_v2.workflow_scope`) | `_wf_readiness_layers.check_tool`, `_fixture_gaps`, `_endpoint_gaps`, `_server_gaps` |
| skill | `_pack_lint_checks.resolve_usages` findings `skill_ref` · `_pack_lint_follow_up.check_follow_ups` · `workflows[].declared_gaps[kind=capability]` | `check_skill`, `_declared` |
| table | regex `\$\{table\.(\w+)\}` trên JSON của từng step (bao cả `inputs`/`params`, rộng hơn `check_rule_tables` chỉ bắt `checks_table`) → `tables[name].provenance/owner` · `declared_gaps[kind=data]` | `check_table`, `_referenced_tables`, `_provenance_gap` |
| file | `definition.inputs[].type ∈ {file, file[]}` (xác nhận trong schema `WorkerPackWorkflowInput` + pack `hr-h6` input `bhxh_template`) → `provenance/owner` · `declared_gaps[kind=file]`. `template_report_fill.params.template_input` chỉ trỏ lại input đó nên không đọc riêng | `check_file` |
| structure | `pack.built_by == "scripts/pack_from_template.py"` ⇒ `packs/drafts/<pack_id>.json` tồn tại (ok) / không (unknown, AD-1) · `declared_gaps[kind=structure|other]` | `check_structure` |
| env | server của mọi `mcp_call` → transport từ `sources.servers` (không registry ⇒ unknown cho key của aegis) → key cần = `ENV_KEYS_ALWAYS` + `ENV_KEYS_BY_TRANSPORT[transport]` → phải có trong **mọi** file `docs/devops-deployment/ci-factory-config-diffs/*.env.ci.add.yaml` (`yaml.safe_load`; thiếu file ⇒ unknown) · `sources.credentials ∋ (tenant, server)` | `check_env`, `_credential_gaps`, `_wf_readiness_sources.read_env_ci_diffs`, `env_keys_for` |
| test | `_pack_lint_workflow.check_golden` (+ pack v1 không khai `golden` ⇒ missing) · sibling `<stem>_broken.jsonl` · WF id xuất hiện trong text của `scripts/e2e/**/*.py` + `scripts/e2e/fixtures/**` (51 file) · `check_readiness` Finding `recording` (= `devices.recording_readiness.unbound_recording_steps`) | `check_test`, `read_e2e_texts`, `e2e_mentions` |
| governance | `workflow.status == "published"` · bước compiled `type == "approval"` có `approver_role` (cách định nghĩa duyệt theo `mcp_policy.assert_approval_ancestor`) · `_pack_lint_workflow.check_approvals` · `effective_level ≥ RAI_FLOOR` ⇒ `check_rai` (`ctx.rai_records`) | `check_governance` |

Registry: `--endpoints` đọc export qua `sources_from_export` (schema-check key `generated_at, environment, endpoints[server_key, environment, status], servers[tenant_id, server_key, transport, enabled], credentials[tenant_id, server_key]`); `--db` gọi `import_mcp_endpoints._open_store()` + `export_registry(conn)` rồi **cùng** `sources_from_export` (R-4 một đường).

## Symbol giả định từ agent song song (stage 2 kiểm lại)

| Symbol | Trạng thái lúc kết thúc stage |
|---|---|
| `contracts/schemas/worker-pack.schema.json`: `WorkerPackTable.provenance/owner`, `WorkerPackWorkflowInput.provenance/owner`, `WorkerPackDeclaredGap {kind, owner, text, ref}` tại `workflows[].declared_gaps[]` | **đã có trên working tree** (đọc được khi grep) — tool đọc đúng tên này |
| `tools.mcp_mock.contract.tool_verified_against(tool) -> str \| None`, `VERIFIED_AGAINST_KEY` | **đã có**; tool dùng helper, còn phân biệt "không có field" (unknown) bằng `"verified_against" in tool` (chưa dùng hằng `VERIFIED_AGAINST_KEY` — stage 2 có thể đổi sang hằng) |
| `scripts/import_mcp_endpoints.py`: `_open_store`, `export_registry(conn)`, `--export` với shape như spec | **đã có**; `cross_env_of` trong endpoint row là optional với tool |
| Giá trị `status` của endpoint: tool coi **chỉ `verified`** là ok (`_ENDPOINT_READY`); `planned`/`ready`/khác ⇒ missing | theo spec "endpoint ci ≠ verified ⇒ missing" |

## Lệch spec / quyết định tự chọn (ghi để review)

1. **`check_readiness` gọi với `status` ép `published`** — pack_lint chỉ bắt planned/recording cho WF published; readiness phải hỏi cho mọi WF. Không viết lại rule (đúng "KHÔNG viết lại"), chỉ đổi câu hỏi.
2. **`mcp_credentials` nằm ở lớp `env` (owner devops)** theo bảng spec §Design (prompt orchestrator xếp vào tool) — spec thắng.
3. **`declared_gaps.kind=other` → lớp `structure`**, owner lấy từ field `owner` của gap (tập đóng). Spec không nói `other` thuộc lớp nào.
4. **Definition loader từ chối compile** ⇒ không exit, phát 1 gap `skill/definition` missing và chạy các lớp còn lại trên steps thô (R-3: pack cũ không raise).
5. **Pack v1 không có `golden`** ⇒ gap `test/golden` missing (check_golden của pack_lint bỏ qua v1; readiness thật vẫn cần golden).
6. **Exit 4** cho lỗi gọi / file không đọc được (spec chỉ định nghĩa 0–3; pack_lint dùng 2 cho việc này nhưng 2 ở đây đã là "unknown").
7. **Key env phải có trong MỌI file `*.env.ci.add.yaml`** (api lẫn worker); thiếu ở file nào thì evidence nêu file đó (P3.5: sửa đúng service tiêu thụ).
8. `--pack` không kèm `--workflow` ⇒ workflow đầu tiên (prompt ghi `--workflow | --pack`; spec chỉ có `--workflow`).

## Chưa làm / chờ stage sau

- Test (T-4): fixture pack sạch + export giả; vỡ từng lớp; HR-12 golden (R-6) chờ T-5 ghi provenance/declared_gaps; snapshot MD (bỏ `generated_at`).
- `--db` chưa chạy trên PG thật (không có PG trên máy) — R-4 "cùng dữ liệu ⇒ cùng gap" kiểm ở test PG.
- Test OQ-2: so tên trong `ENV_KEYS_ALWAYS`/`ENV_KEYS_BY_TRANSPORT` với chuỗi trong `services/api/config_integrations.py` (`get_mcp_aegis_base_url`, `get_platform_environment`).
