# wf-readiness — Execution Prompt
> Plan: docs/specs/wf-readiness.html (B duyệt 2026-10-30) · Issue #1583 · Stages: 4 · Deliverables: T-1…T-8

## TASK
Tool deterministic `scripts/wf_readiness.py` báo khoảng cách từ WF (worker pack) đang mock tới E2E thật trên CI,
8 lớp gap theo chủ sở hữu; schema pack/fixture có chỗ ghi provenance; HR-12 là golden; skill cá nhân
`~/.claude/skills/wf-complete` dựng spec/handoff từ JSON.

## WORKING DIR
`/Users/hungnt49/Workplace/agentos`, nhánh `feat/hr-12-bhxh-decrease-resigned` (quyết định B: cùng nhánh HR-12).
Không commit trong stage. KHÔNG đụng file chưa commit của HR-12 ngoài danh sách T-5
(`services/runtime/report_delivery/*`, `docs/integrations/*`, `tools/mcp_mock/fixtures/inside.json`,
`docs/specs/_tools/dwf_catalog.py`, `library-inside.json`, `docs/devops-deployment/**`, `docs/specs/run-summary-tool-facts.html`,
`docs/_handoff/local-fresh-bootstrap-e2e-2026-10-19.md`).

## CONTEXT
- Python: `.venv/bin/python` (3.12, đã `uv pip install -r services/requirements.txt` 2026-10-30; có temporalio/jsonschema/pandas/psycopg/pytest).
- **Không có PG trên máy** (kind tắt, docker daemon tắt, `~/.kube/agentos-eks-dev.yaml` chưa có). Test offline chạy:
  `.venv/bin/python -m pytest --noconftest -p no:cacheprovider -o addopts="--import-mode=importlib" <file>` —
  baseline 2026-10-30: `test_dwf_pack_lint.py` + `test_mcp_mock_contract.py` = 206 pass, 1 fail
  (`test_schemas_are_byte_identical_between_mock_and_pack[lc-leave-request]`, xem handoff stage 1 có sẵn trên ci không),
  1 error (`test_installed_registry_rows_deep_equal_the_mock_descriptors` cần `pg_store`). Test cần `pg_store`/`pg_conn`
  ⇒ ghi "chưa chạy — cần PG" trong handoff, không mock.
- Khuôn: `scripts/pack_lint.py` + `_pack_lint_*.py`, `LintContext` (`_pack_lint_context.build_context`),
  `tools/mcp_mock/contract.validate_fixture`, `services/runtime/tools/mcp_endpoints.list_endpoints`,
  `scripts/import_mcp_endpoints.py` (`--render-gateway` là mẫu read-only), test `services/tests/test_dwf_pack_lint.py`.
- Step shape trong pack: `{"id","skill_ref":{"skill_id","version"},"params",...}`; compile qua `resolve_usages` +
  `loader.published_definition` ⇒ step có `activity`, `inputs.server/tool`.
- Context7 không có ⇒ `unverified` ở §Design (không dep mới).

## QUYẾT ĐỊNH B
Approve 2026-10-30. OQ-1: WF đã có spec ⇒ skill ghi MD gap, không sửa spec. OQ-2: bảng key env nhỏ trong
`_wf_readiness_sources.py` + test đối chiếu tên hằng `config_integrations.py`. OQ-3: chạy tay. OQ-4: issue riêng #1583.
AD-1..AD-4 trong spec §Design.

## CONSTRAINTS
G0 (Validation/Governance, không per-case, không tên nghiệp vụ trong tool), G4 (đọc module + caller + khuôn trước khi viết;
không symbol bịa; không gold-plating), G5 (≤500 LOC/file, không `os.getenv` ngoài config, không bare except), P2.3 (guardrails),
P7 (export KHÔNG chứa base_url/host/credential — chỉ boolean `base_url_set`), G9 (không PII trong fixture).
Owner tập đóng: `agentos | mcp_team | data_owner | business | devops | builder`. Status: `missing | unknown | ok`.

## STAGES (DAG)
### Stage 1 — song song
| Agent | T | FILES TO WRITE |
|---|---|---|
| A | T-1 schema + contract | `contracts/schemas/worker-pack.schema.json`, `contracts/generated/**` (sinh bằng `make contracts-gen`), `scripts/_pack_from_template_finish.py`, `tools/mcp_mock/contract.py`, `services/tests/test_mcp_mock_contract.py`, `services/tests/test_workforce_seed_pack.py`, `services/runtime/workforce_seed/pack_tables.py` (chỉ nếu cần bỏ qua key) |
| B | T-2 export | `scripts/import_mcp_endpoints.py`, `services/tests/test_env_importer.py` |
| C | T-3 tool | `scripts/wf_readiness.py`, `scripts/_wf_readiness_sources.py`, `scripts/_wf_readiness_layers.py`, `scripts/_wf_readiness_report.py` |
- Exit gate: offline pytest (lệnh trên) cho các test đã sửa xanh (trừ test cần PG — liệt kê); `make contracts-check`;
  `.venv/bin/python scripts/wf_readiness.py --workflow wf_hr_12 --json` ra JSON exit 1/2; `.venv/bin/ruff check` trên file mới;
  `bash scripts/lint-guardrails.sh` (whole-repo) không thêm vi phạm ở file mới.
- Handoff: `docs/_handoff/wf-readiness-stage-1-done.md`

### Stage 2 — song song — Reads: stage-1-done
| D | T-4 tests | `services/tests/test_wf_readiness.py`, `services/tests/fixtures/wf_readiness/**` |
| E | T-5 HR-12 authoring | `services/runtime/workforce_seed/packs/authoring/hr-h6-social-insurance.json`, `services/runtime/workforce_seed/packs/hr-h6-social-insurance.json` (sinh) |
- Exit gate: offline pytest `test_wf_readiness.py test_s1d_finish.py test_s2_h6_pack.py test_dwf_pack_lint.py` xanh;
  `wf_readiness.py --workflow wf_hr_12` liệt kê ≥5 gap stage-2 với owner đúng.
- Handoff: `docs/_handoff/wf-readiness-stage-2-done.md`

### Stage 3 — Reads: stage-2-done
| F | T-6 docs | `docs/integrations/README.md`, `CLAUDE.md` |
| G | T-7 skill | `~/.claude/skills/wf-complete/SKILL.md`, `~/.claude/skills/wf-complete/scripts/gen_spec.py`, `docs/_handoff/wf-hr-12-readiness-2026-10-30.md` |
- Exit gate: skill chạy ra MD; sinh thử spec vào scratchpad, `grep -c "<h2>"` = 9 đúng thứ tự.
- Handoff: `docs/_handoff/wf-readiness-stage-3-done.md`

### Stage 4: senior review (G8) → self-patch → scan (G9) → sync §Tasks + issue #1583 → B test → commit (chỉ khi B xác nhận; test PG chạy lại trước commit)

## ORCHESTRATOR
Đọc lại spec mỗi stage · chạy stage bằng sub-agent · verify exit gate bằng lệnh · FAIL ⇒ G4.3 · ghi handoff · stage kế.
## ERROR RECOVERY
Agent trả thiếu ⇒ chạy lại phần thiếu · PG không có ⇒ ghi "chưa chạy", KHÔNG mock, KHÔNG tạo cluster local (G13) ·
Context7 không có ⇒ `unverified`.
## FINAL EXIT
T-1…T-8 ✅ · test offline xanh + danh sách test chờ PG · review 0 P0–P1 · scan CLEAN · B test ⇒ commit.
