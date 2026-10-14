# v3-docs-r3 — Stage 1 · ADR (0058…0066 sửa + 0067/0068/0069 mới) — DONE

> Agent: ADR-stage-1. Repo `/Users/koi/Documents/workspaces/agentos`, nhánh hiện tại (chưa commit — commit ở stage cuối theo rules §1 bước 9).
> SoT: `docs/_handoff/v3-digital-workforce-decisions-2026-10-14.md` · Board review §8 (danh sách sửa sự thật) · Baseline `docs/_handoff/enterprise-scale-25k-stage-2-perf-done.md`.
> Owner: KhoiPD@fpt.com (B = Builder/CTO, cũng là A = Approver cho mọi L3+).

## §13.1 pre-work (vị trí · file đã chạm · khuôn)

- **Chỉ sửa/tạo file trong `docs/roadmap/decisions/`.** Không chạm code, spec, kiến trúc, SDD (ngoài phạm vi stage này).
- Khuôn: `docs/roadmap/decisions/0001-adr-template.md` + cấu trúc đang dùng của 0058–0066 (Status/Date/Decider/Author/Approver/Delegation/Affected/Related/Reuse → Context → Decision → Consequences → Alternatives → Implementation Tasks → References). Hai ADR viết lại (0058, 0059) thêm mục **Changelog** để giữ lịch sử thay vì chồng mâu thuẫn.
- **Hạn chế đã gặp:** phiên này **không có tool spawn sub-agent** ⇒ 12 deliverable chạy tuần tự bởi một agent thay vì DAG song song (rules §2). Không có xung đột file vì chỉ một owner.

## Files changed (13)

| File | Loại | Nội dung chính |
|---|---|---|
| `0058-agent-is-digital-worker-skill-is-node.md` | **viết lại** | Giữ hierarchy (worker/skill/workflow/org chart). Rename → **schema mới sạch trong deployment mới** (trỏ 0069), bỏ `RENAME`/compat-view/facade `/v3/*`. Bỏ cột `archetype` (→ `job_roles.default_skill_types`). Run = **"Ca làm"** (EN "Shift"). `org_units` thay `departments.parent_slug`. Changelog 3 vòng (board §8 dòng 37). |
| `0059-rai-cowork-client-shell-runtime-reuse.md` | **viết lại** | Tauri 2 (CLI 2.12.2) + **desktop automation Rust** (crate `windows` UIA/COM; macOS AX) + **extension TS MV3** (`chrome.debugger`/`chrome.downloads`/`DOM.setFileInputFiles`) + native messaging. **BỎ sidecar Python/PyInstaller** (A6 rejected: B-P0-7 + EDR). **Không clone profile** → **A+B login** (A7 rejected: Chrome 136 CDP, App-Bound Encryption, EDR). Win+mac trước, Linux sau (chỉ browser+file). Mobile Tauri trong v3. B-P0-5: overlay native, CSP, `withGlobalTauri=false`, token không `localStorage`. |
| `0060-mcp-server-edge-official-sdk-v2.md` | sửa | Path `/mcp` (bỏ `/v1/`), well-known RFC 9728 ở **gốc origin** (§8 dòng 28), **`plan_hash` ràng buộc đối số** (B-P0-4), nhánh OSS cho gateway, Kong OSS không kiểm token, SSO công ty broker vào Keycloak. |
| `0061-mcp-integration-gateway-company-systems.md` | sửa | Nhánh **OSS**: agentgateway (Rust) ⟷ ContextForge (Python) **ngang hàng** (ADR-0067 công nhận Rust ⇒ mất lợi thế "cùng stack Python"), spike 1 tuần. **Kong OSS `jwt` không JWKS/`aud`, OIDC là Enterprise** (§8 dòng 26). SSO công ty **broker** vào Keycloak; `token_strategy: user` = `unverified` + tiêu chí spike (§8 dòng 27). `plan_hash` cho `mcp.call`. |
| `0062-a2a-adopt-sdk-signed-cards-task-is-run.md` | sửa | **Tenant HO chỉ đọc, admin = KhoiPD**, gộp `frt`→`ho`; đọc chéo live **chỉ sau khi RLS enforce thật** (verified: 0 `FORCE ROW LEVEL SECURITY`, `knowledge/rls.py` never raises — §8 dòng 31). Task state từ **`set_run_status`** bền (dòng 29); activity chỉ policy/chain/budget + `create_run`, **workflow** start child, budget = `execution_timeout` (dòng 30); `initiator`/`ai_invocations` (dòng 32); `push_config` TEXT+`kid`, `created_at` (dòng 39); partition tháng (dòng 40). |
| `0063-decision-tier-jev-class-readout-on-self-hosted-base.md` | sửa | **Không Jev API**. **Nhãn 1 token A/B/C** + assert tokenizer (vLLM `/tokenize`) + position-bias + test đỏ-khi-gỡ (**B-P0-3**, evidence `llm_decision.py:237-266`, `:261 startswith`). Calibration: fit **raw mass**, T1 toàn golden, **ECE gate held-out + CI** (dòng 12). **"CI/vLLM only"** vì `top_logprobs` ollama unverified (dòng 13). **GPU 80 GB có** ⇒ Quyet-Large bf16 khả thi; **chưa có endpoint vLLM ⇒ T1 OFF, clarify-only**; gate cứng `wrong_route=0` + `rbac_leak=0` + ECE-CI. |
| `0064-intent-gateway-build-on-pgvector-learn-hitl-patterns.md` | sửa | **4 chế độ làm việc** (Hỏi trước · Lập kế hoạch · Tự chạy an toàn · Autonomous) × L0–L1/L2/L3+, `hiệu lực = min(user, trần admin)`, **Undo 30 s** cho L3+ khi admin mở trần; mọi L3+ audit; chế độ là dữ liệu, fail-closed. **`JobPlan.kind` bỏ `agentic`** (dòng 14). Confirm owner-scoped → thăng tenant-wide bằng job re-eval. Golden ≥300 synthetic do sub-agent độc lập. `intent_event` partition (dòng 40). |
| `0065-personal-brain-markdown-local-first-server-sot.md` | sửa | **S3 = FPT Cloud hoặc AWS đều được** (B vòng 3; nêu rõ board §8 dòng 38 đề xuất khác và đã xử lý theo quyết định B), **khoá tenant** trong v3. Client sync = **Rust trong Tauri** (không sidecar). **Redaction phải fail-closed** (verified fail-open ở `redactor.py` ~352-354, dòng 24). `brain_access_log` partition. `/brain/*` không tiền tố version. |
| `0066-device-link-edge-gateway-pairing-clean-room.md` | sửa | **Edge Gateway viết Rust (tokio + axum)** (A6 rejected Python kèm số đo 5,3 rps/pod). `devices.manage` **chỉ IT**; `screen`/`desktop_action` **user tự duyệt**. `edge_jobs.kind` **bỏ `'op'`**, một schema `edge_job.schema.json` (dòng 19). Credential **EdDSA** `AGENTOS_EDGE_SIGNING_KEY`, không HMAC kiểu `_ws_ticket.py` (dòng 21). **Outbox per-device** thay consumer group (dòng 22). Revoke + **offline session Keycloak** + client xoá secret (dòng 23). `seq_last` BIGINT (dòng 39), partition (dòng 40), một schema policy pack (dòng 20). Chart `agentos-edge-gateway`. |
| `0067-polyglot-language-placement.md` | **mới** | Bảng tầng→ngôn ngữ (SoT §3). Lý do **đo được**: ~5,3 rps/pod do **một event-loop**, nghẽn thật = DB pool (TD-0316) / race `_kb_turn_conn.py::_ParkingConn._park` (SIGSEGV) / LB ingress — **không phải ngôn ngữ**. Granian multi-worker (Context7: `blocking_threads > 1` **không** hỗ trợ trên ASGI; cảnh báo `workers > cpus`; respawn cần `tcp_migrate_req=1`). Luật: **contract-first** (OpenAPI+JSON Schema = SoT, codegen 3 phía, CI fail khi lệch), guardrail ngang nhau (ruff/eslint/clippy), OTel xuyên tầng, **3 ngôn ngữ**, **ngôn ngữ thứ 4 cần ADR + số đo**. Alternatives: all-Rust / Go / everything-Python / uvicorn-1-worker / polyglot tự do — đều loại kèm lý do. |
| `0068-bff-token-handler-fastify.md` | **mới** | Bối cảnh **đã kiểm**: `services/ui-v2/src/lib/authToken.ts:6-20` lưu bearer `localStorage` key `agentops-v2.token` (B-P0-5). Quyết định: **Fastify 5.12.7 + `openid-client` 6.8.8**, PKCE ở server, token **chỉ ở server** (Redis session), cookie `__Host-` + HttpOnly + Secure(`'auto'`) + SameSite + `signed`; **CSRF double-submit + Origin/Sec-Fetch-Site**; ranh giới: **không nghiệp vụ / không LLM / không tự kiểm quyền**, chỉ ghép màn hình + relay SSE; **Cowork/mobile PKCE + keychain → bearer** cùng endpoint. |
| `0069-agentos-new-deployment-etl-from-v2.md` | **mới** | Deployment mới **song song v2**: ns `agentos` + `agentos-infra` trên **kind chung `ho-agentops`**, host `agentos.test`; schema sạch ⇒ **xoá B-P0-1 + OQ-23** (evidence replay-DDL: `store.py:187-188` → `migrations/__init__.py::apply`/`_apply_all`). **ETL idempotent + đối soát** (số dòng + checksum, fail-loud; `etl_id_map`, watermark, dry-run) cho workflow+version · recording · KB(doc+chunk+FAQ) · user/role/tenant · **run 90 ngày**; run cũ hơn ở v2 chỉ-đọc. Chuyển **theo bộ phận**, **tắt v2 +30 ngày**. **API không tiền tố version**. **Env prefix `AGENTOS_*`** + đánh đổi đo được (**667** tên `AGENTOPS_*`, 90 file đọc env / 10 file config) + fail-loud khi thấy prefix cũ + grep gate. **Delegation L3**. |
| `docs/_handoff/v3-docs-r3-stage-1-adr-done.md` | **mới** | File này. |

## Hợp đồng / quyết định xuyên ADR (stage sau phải tôn trọng)

1. **API không tiền tố version** (0069 §3) ⇒ 0058 `/workers`, 0060 `/mcp`, 0065 `/brain`, 0066 `/devices`; well-known ở **gốc origin** (0060, 0062).
2. **Env prefix `AGENTOS_*`** (0069 §6) ⇒ 0066 dùng `AGENTOS_EDGE_SIGNING_KEY`, 0069 dùng `AGENTOS_ETL_SOURCE_*`.
3. **Op xác định chạy ở server** (0067) ⇒ 0059 không sidecar Python, 0066 `edge_jobs.kind` không `'op'`.
4. **Một schema cho mỗi hợp đồng biên** (0067 contract-first) ⇒ `edge_job.schema.json`, `desktop_policy.schema.json`, `persona_bundle.schema.json` (đều đánh dấu **mới**).
5. **`plan_hash` cho mọi bản xác nhận** (0060 + 0061, B-P0-4).
6. **T1 OFF ⇒ clarify-only** tới khi có endpoint vLLM (0063 ⇄ 0064).
7. **A = KhoiPD (CTO)** cho mọi L3+ · delegation: 0058/0059/0060/0061/0062/0064/0065/0066/0067/0068/0069 = **L3**, 0063 = **L2**.

## Context7 / version (rules §2, §8.4)

| Thành phần | Kết quả | Cách verify |
|---|---|---|
| Fastify | **5.12.7** ✅ | `npm view fastify version` |
| `openid-client` | **6.8.8** ✅ | `npm view openid-client version` |
| `openapi-typescript` | **7.13.0** ✅ | `npm view openapi-typescript version` |
| `@tauri-apps/cli` | **2.12.2** ✅ | `npm view @tauri-apps/cli version` |
| Granian 2.8.4 · msgspec 0.22.0 · orjson 3.13.0 | ⚠️ **unverified** | `pip index versions` trên máy dev trả **2.5.7 / 0.20.0 / 3.11.5** ⇒ ghi `unverified` trong 0067, pin lúc cài, verify lại trên index CI |
| Temporal Rust SDK GA 2026-09-23 · "Playwright không có binding Rust chính thức" | ⚠️ **unverified** | theo SoT §3, chưa verify lại trong lượt này |
| Granian (workers/threads; `blocking_threads>1` không hỗ trợ ASGI; respawn `tcp_migrate_req`) | ✅ | Context7 `/emmett-framework/granian` |
| Tauri 2 (CSP, capabilities `AppManifest::commands`, `fs scope.allow_directory`, dialog Rust) | ✅ | Context7 `/tauri-apps/tauri-docs` |
| `@fastify/cookie` (`httpOnly`, `secure:'auto'`, `signed`, `__Host-`) | ✅ | Context7 `/fastify/fastify-cookie` |
| crate `windows` (UIA/COM), binding macOS AX | ⚠️ **unverified** | ghi rõ "chốt version lúc code kèm freshness check" trong 0059 |

## Sự thật code đã verify trong stage này (dùng làm bằng chứng trong ADR)

- `services/ui-v2/src/lib/authToken.ts:6-20` — bearer ở `localStorage`, key `agentops-v2.token` (0068).
- `services/runtime/store.py:187-188` → `services/runtime/migrations/__init__.py::apply` / `_apply_all` (dòng 271+) — **replay toàn bộ DDL mỗi boot** (0069, B-P0-1).
- `services/runtime/migrations/sot_closeout.py:73-84` — `departments.slug TEXT PRIMARY KEY` (global, không tenant) ⇒ `org_units` (0058).
- `services/tests/test_org_chart.py:54-56` — `assert len(archetypes) == 14` (0058; con số 17 là của board review, chỉ trích dẫn).
- `services/runtime/migrations/base_schema.py:44` — cột `initiator` (0058, 0062).
- `services/runtime/ai/llm_decision.py:237-266`, `:261` `startswith` — hoà phiếu theo token đầu (0063, B-P0-3).
- `services/runtime/ai/redactor.py` ~352-354 — `except (Exception, SystemExit)` ⇒ `_presidio_disabled = True` (**fail-open**) (0065).
- `services/runtime/knowledge/rls.py::set_tenant_scope` — "Never raises"; `grep -r "FORCE ROW LEVEL SECURITY" services` = **0** (0062).
- `services/api/_ws_ticket.py` — HMAC-SHA256 dẫn xuất từ khoá vault (tiền lệ đối xứng cần tránh) (0066).
- Đếm env: **667** tên `AGENTOPS_*` trong `services/**/*.py`; **90** file đọc `os.environ|os.getenv`, **10** là file config (0069 §6).
- `services/api/sse_bus_redis.py` tồn tại (mẫu fan-out cho 0066); `apps/`, `services/edge_worker/`, `services/edge_gateway/`, `services/runtime/brain/`, `services/runtime/ai/intent/` **chưa tồn tại** ⇒ đánh dấu "(mới)".

## Exit gate — đã chạy

```
$ ls docs/roadmap/decisions/006[7-9]-*.md
0067-polyglot-language-placement.md
0068-bff-token-handler-fastify.md
0069-agentos-new-deployment-etl-from-v2.md          # 3/3 ✅

$ grep -L 'KhoiPD' docs/roadmap/decisions/00{58..69}-*.md
(rỗng)                                              # ✅ mọi ADR có KhoiPD

$ bash scripts/secret-scan.sh docs/roadmap/decisions/00{58,...,69}-*.md
BLOCK=0  WARN=0  INFO=0  → CLEAN (exit 0)           # ✅
```

Kiểm thêm (tự soi): 12/12 file giữ `Status: Proposed — chờ B duyệt cùng approve spec v3-digital-workforce`; 12/12 có `Approver (A): KhoiPD (CTO)`; 0 dấu vết `/v3/` hay `routes_v3_*` ngoài changelog/alternatives; 0 `agentops-edge-gateway`; cấu trúc heading đủ mục cho cả 12 file.

## Việc cho stage sau

1. **Áp các dòng còn lại của board review §8 vào SDD/spec/kiến trúc** (dòng 1–6, 7–10 phần SDD, 15, 33–36) — **ngoài phạm vi** stage này (chỉ ADR).
2. **Spec `docs/specs/v3-digital-workforce.html`**: §Changelog + §Reviewer Log "Pass 3 — board review vòng 3"; §Requirements thêm R-29 product metrics (B-P0-6); §Tasks chia theo release train; xoá OQ-23, B-P0-1.
3. **Kiến trúc/SDD**: cập nhật §3 polyglot, BFF, Edge Gateway Rust, bỏ sidecar Python, A+B login, 4 chế độ + Undo 30 s.
4. **OQ còn mở cần B/ngoài**: cert Windows Authenticode + Apple Developer ID; endpoint vLLM GPU; metadata SSO công ty + danh sách endpoint MCP/REST Inside/SSC; máy Windows có OpenSSH (chặng 2).
5. **Nợ nên ghi `docs/techdebt/TECHDEBT.md`** khi spec duyệt (chưa ghi trong stage này vì chỉ được sửa file ADR): fail-open redaction (`redactor.py`), RLS không enforce (`FORCE RLS` = 0), race `_ParkingConn._park`, version Python `unverified`.
6. **Senior review (§8) → scan (§9) → commit** ở stage cuối. Stage này **không commit**.
