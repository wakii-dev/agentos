# digital-worker-factory (+ mcp-enabler) — Execution Prompt (OUTLINE)

> Plan: `docs/specs/digital-worker-factory.html` + `docs/specs/mcp-enabler.html` + `docs/specs/capability-registry-orchestrator.html` (B approved 2026-10-24, sau review Pass 1) · Stages: 0–4 + cuối mỗi batch · Deliverables: factory T-0a..T-42, enabler T-1..T-10
> Spec liên quan: `docs/specs/capability-registry-orchestrator.html` (registry + router 2 giai đoạn + planner). Registry T-1 (`set_published` + hook intent) và T-2 (= factory T-1) do A-lib sở hữu vì cùng chạm `workflow_versions/` + loader; registry Stage 2–4 xem §Registry dưới.
> Bản outline viết trước khi duyệt; orchestrator viết lại chi tiết (file list từng agent) ngay sau khi B duyệt.

## TASK
Dựng xưởng nhân viên số: thư viện skill dùng chung + pack v2 + toolchain (sinh/lint/golden) + MCP mock cho mọi hệ thống nội bộ + credential `skill_owner_secret` theo lượt dùng skill; rồi giao worker AMS/HR theo ưu tiên.

## WORKING DIR
`/Users/koi/Documents/workspaces/agentos`, nhánh `feat/digital-worker-factory` tách từ `origin/ci` (worktree mới). Cluster `kind-agentos`, ingress `https://agentos.test:8443`. Luôn `--context kind-agentos`.

## CONTEXT
- Pack seed có sẵn (`workforce_seed/loader.py`, 1 workflow/pack, skill nhúng inline); `intent_labels` của pack không được đọc.
- Thư viện skill có sẵn (`skills`, `skill_versions`, `skills/versioning.py`, `skills/dependents.py`) nhưng bước workflow chưa tham chiếu `skill_id@version`, `skill_refs` không được ghi lúc publish.
- MCP: gateway agentgateway v1.6.0, catalog sync, client hub (`user`, `client_credentials`), gate, mock `tools/mcp_mock` (inside, ssc), khuôn server thật `connectors/agentos-mcps-template`.
- AIN AI Context Engine (read-only, `/Users/koi/Documents/workspaces/AIN/ai-context-engine` @5b8f1c86): nguồn **port/copy** code Jira/JQL, Confluence, mẫu BYOT/consent sang server MCP riêng `jira-confluence` của AgentOS (`connectors/agentos-mcps-template/servers/jira-confluence/`). **Không gọi AI Context Engine lúc chạy** (B 2026-10-24).
- Test: PG-only, `AGENTOPS_TEST_PG_URL` qua port-forward (CLAUDE.md §Key commands). E2E: `scripts/e2e-local.sh`.

## QUYẾT ĐỊNH B (2026-10-24)
- Phạm vi toàn bộ AMS + HR, làm dần theo ưu tiên. Không giao qua "Dạy việc".
- Hệ thống nội bộ = MCP; ngoài = Cowork extension; mock hết trước.
- Jira/Confluence = server `jira-confluence` của AgentOS, code port/copy từ AI Context Engine; không phụ thuộc runtime vào nó.
- Credential = PAT của owner worker, gắn theo **lượt dùng skill** (`skill_owner_secret`); chạy chat/lịch/ticket theo quyền owner; audit requester + acting_as.
- Tái dùng là trọng tâm: định nghĩa skill làm một lần trong thư viện; workflow tham chiếu `skill_id@version` + params.
- Owner worker, người duyệt, maintainer thư viện, approver, driver, owner team từng server: **tài khoản của B** (pilot), gán lại sau; pilot dùng PAT của B.
- AMS: FADS → fptshop; TADS/VADS/LADS/ADS247 → long_chau. HR = HO dùng chung, 1 pack → instance ở cả 2 tenant.

## CONSTRAINTS
rules §0 (harness), §3.2 (không per-case: tên use case chỉ trong pack/fixture), §4 (redact, guard), §5 (PG-only, migration idempotent, E2E qua kind), §6 (budget file, config tập trung), §9 (scan), §11 (L3+ cần RAI), §13 (đọc trước khi viết, canonical path, không bịa). Không commit trong stage. Không đọc `.env.ci`/credential. Không ghi vào repo AIN; không gọi AI Context Engine lúc chạy (chỉ port/copy). Không mở đường thứ hai: gửi FPT Chat qua `notify_send`, vault qua `api_credentials`, gate qua `mcp_gate`.

## STAGES (DAG)

### Stage 0A — Thư viện + nền MCP (song song)
| Agent | Deliverables | FILES TO WRITE (chốt lại sau duyệt) | Khuôn / canonical path |
|---|---|---|---|
| A-lib | factory T-0a, T-0b, T-1 (loader); registry T-1, T-2 | `workforce_seed/loader.py`, `workflow_versions/publish.py` (truyền `skill_refs`), `workflow_versions/set_published` (mới) + các chỗ đang `SET status='published'`, `intent/schema_ddl.py` (mở `EXAMPLE_ORIGINS`), `skills/*` (review publish, deprecate), test cạnh test hiện có | `skills/dependents.py`, `versioning.py` |
| A-schema | factory T-1 (chỉ schema) | `contracts/schemas/worker-pack.schema.json`, `contracts/generated/*` | `contracts/schemas/skill-spec.schema.json` |
| A-mock | enabler T-1, T-2 | `tools/mcp_mock/*`, `tools/mcp_mock/fixtures/*.json`, `infra/kind/mcp-mocks.yaml`, `infra/helm/agentos-mcp-gateway/values-local.yaml` | `tools/mcp_mock`, `connectors/agentos-mcps-template` |
| A-port | enabler T-3, T-8 | `connectors/agentos-mcps-template/servers/jira-confluence/*` (port/copy từ AI Context Engine), `tools/mcp_mock/fixtures/jira-confluence.json` (= `catalog.json`), test | `servers/example-hr`, bảng §Port/copy của mcp-enabler |
| A-cred | enabler T-4, T-5 (gồm R-12 SSRF + secret) | `tools/mcp_schema_ddl.py` + migration, `tools/mcp_client_hub.py`, `tools/mcp_credentials*.py` (mới), audit | `mcp_user_token.py`, `service_grants.py`, `api_credentials.py` |
- Xung đột cần tách: A-lib và A-schema cùng chạm loader → A-schema chỉ viết schema, A-lib sở hữu loader. A-mock và A-port cùng `fixtures/` nhưng khác file; A-mock không tạo `jira-confluence.json`. A-lib (loader + `workflow_versions/`) là owner duy nhất của các file đó trong 0A.
- Exit gate: `pytest services/tests/test_workforce_seed_pack.py test_mcp_mock_contract.py test_mcp_conformance_checker.py` + test mới xanh; `python -m pytest connectors/agentos-mcps-template/servers/jira-confluence`; `make contracts-check`; migration chạy 2 lần; `grep -rn "ai-context-engine" infra/ services/` không có URL/target.
- Handoff: `docs/_handoff/digital-worker-factory-stage-0a-done.md`.

### Stage 0B — Định nghĩa top + toolchain + cổng (đọc 0A)
| Agent | Deliverables | FILES | Khuôn |
|---|---|---|---|
| B-defs | factory T-0c (25 định nghĩa top + test hợp đồng) | `workforce_seed/packs/library-*.json`, test | bảng Design §Thư viện |
| B-gen | factory T-2 | `scripts/pack_from_template.py` + test | `docs/specs/_tools/gen-dwf-inventory.py` (SYSTEM_MAP, `definition_keys`) |
| B-lint | factory T-3 | `scripts/pack_lint.py` + test | loader + `mcp_gate` + `specs/guard.py` |
| B-gate | enabler T-6, factory T-7 | `services/runtime/tools/mcp_credential_gate.py` (mới), chỗ gọi trong `set_published` (của A-lib, 0A) + `dispatch.start_run` + `workflow.create_scheduled_run` | `mcp_gate.assert_mcp_gate` |
| B-golden | factory T-4 | `ai/eval/workflow_golden_run.py`, `_score.py`, `_report.py` | `ai/eval/kb_golden_*` |
- Exit gate: sinh 15 khung pack (290 step) + báo cáo ánh xạ; lint đỏ/xanh đúng từng kiểm; golden `wf_leave_request` qua ingress pass.
- Handoff: `...-stage-0b-done.md`.

### Stage 0C — Trigger, handoff, UI, lane (đọc 0B)
- factory T-5 (ticket_poll + `trigger_cursor`), T-6 (ADR + step `handoff`), T-8 (lane `factory`); enabler T-7 (Portal "Kết nối", user guide VN/EN).
- Exit gate: `bash scripts/e2e-local.sh --only factory,golden2` xanh; `cd services/ui-v2 && npm run check:fe && npm run test`.

### Stage 1 — AMS pilot (T-10..T-14) · Stage 2 — HR quick wins (T-20..T-22, cần factory OQ-7 + DPIA) · Stage 3 — AMS còn lại (T-30..T-33) · Stage 4 — HR còn lại (T-40..T-42)
- Mỗi worker = 1 agent (pack khác file ⇒ song song được). Gate: lint xanh, golden đạt R-8, lane factory xanh.

### Stage cuối mỗi batch
E2E kind (Cowork chat → `/chat` → run; lịch; ticket mock) + golden → Senior review (§8.8) → scan (§9) → B test → commit → MR vào `ci`. Nạp CI (T-14/T-22) chỉ khi B duyệt.

### Registry (capability-registry-orchestrator) — chạy sau factory 0A
- Stage R1 (T-3 backfill, T-4/T-4b registry + card, T-5 baseline): đọc 0A (`set_published` đã có). Exit gate: SQL workflow published 0 ví dụ = 0 trên kind; `curl -sk https://agentos.test:8443/api/capabilities` 200.
- Stage R2 (T-10..T-13 router + golden): sau R1. Exit gate: `intent_golden_score` exit 0.
- Stage R3 (T-19..T-22 bake-off → chỉ bật khi qua Cổng chọn): sau R2. Stage R4 (planner T-30..T-32): sau R2 + thư viện skill (factory 0B).
- Handoff: `docs/_handoff/capability-registry-orchestrator-stage-rN-done.md`.

## ORCHESTRATOR
Đọc lại 2 spec mỗi stage · chạy stage bằng sub-agent · tự verify exit gate bằng lệnh · FAIL ⇒ §13.3, luật 2 lần · ghi handoff · stage kế. Chạy lại `docs/specs/_tools/gen-dwf-inventory.py` khi xlsx đổi.

## ERROR RECOVERY
Agent trả thiếu ⇒ chạy lại phần thiếu scope hẹp · kind chết ⇒ khởi động lại, không mock hạ tầng · việc lâu ⇒ chạy nền · Context7 không có ⇒ ghi `unverified`.

## FINAL EXIT
R/T 100% ✅ · golden đạt ngưỡng · review 0 P0–P1 · scan CLEAN · commit sau khi B test.
