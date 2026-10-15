# v3-digital-workforce — CHẶNG 0 · senior review (§8.2–§8.5) — DONE

> Ngày **2026-10-15** · Repo `/Users/koi/Documents/workspaces/agentos` · nhánh `main` · base `a398a3f` · **chưa commit**
> Vai: senior architect (reviewer) · Vào: spec `docs/specs/v3-digital-workforce.html` (R-2b · R-31 · R-32 · R-38 · T-0 · T-20 · T-33 · T-34 · T-35) · 16 handoff chặng `0a/0b/0c/0d/0e` + ledger `TD-0369…TD-0426` · `git log/diff a398a3f..HEAD` (4 commit, 2158 file) + working tree
> **Phạm vi sửa đã tôn trọng:** KHÔNG chạm `infra/keycloak/**`, `infra/helm/bootstrap/install-all.sh`, `docs/architecture/**` (3 nơi có agent/B khác đang sửa song song).
> Đọc trước: **§1 verdict**, **§2 bảng finding**, **§4 số đo test thật** (có 1 lệch dụng cụ đo phải biết), **§6 việc còn mở cho B**.

---

## 1. VERDICT

**CHẶNG 0 — CHƯA XONG.** 0 finding P0; **5 P1 đã tự vá và verify xong**; **2 P1 còn mở cần B quyết** (một trong hai là scope task chặng 0); scope T-33/T-34 còn **❌ từng phần** so với chính chữ của §Tasks.

| | |
|---|---|
| P0 | **0** |
| P1 đã vá trong pass này | **5** (F-1 … F-5) |
| P1 còn mở (cần B) | **2** (F-6 `/api/*` unreachable · F-7 OTel xuyên tầng chưa có ⇒ T-34 chưa đủ) |
| P2 đã vá | **4** (F-8 · F-9 · F-10 · F-18) |
| P3 đã vá / ghi nhận | **1 vá** (F-11) · **6 ghi nhận** (F-12 … F-17) |
| Scope ✅ | **T-20 ✅** · **T-0 ✅(M)** chờ B ký ADR-0058 · **T-35 ✅** (còn 2 nợ P2 đã ledger) |
| Scope ❌ từng phần | **T-33** (partition/retention) · **T-34** (OTel xuyên 4 tầng) |

Lý do **CHƯA XONG** không phải chất lượng code: lõi chặng 0 (tên sạch, schema, hợp đồng, scaffold, deploy) đứng vững dưới kiểm tra độc lập. Hai chữ trong §Tasks chưa có hiện thực (OTel xuyên tầng của T-34; partition/retention của T-33) và một bề mặt API vẫn unreachable qua ingress. Ba việc đó phải đóng hoặc được B tường minh dời sang chặng sau **bằng chữ trong spec**, không để trống.

---

## 2. Bảng finding

| # | Sev | file:line | Mô tả | Đã vá? |
|---|---|---|---|---|
| **F-1** | **P1** | `services/tests/contract/test_phase4_postgres.py:53` (fixture `bootstrap_schema`) | **Lane contract PG vỡ cấu trúc + đang bị skip im lặng.** T-33 chuyển `workers`/`capabilities`/`worker_capabilities`/`worker_invocations`/`runs`/`run_steps` sang chủ DDL duy nhất `agentos_core`, nên `phase4/postgres.sql` **chỉ còn tham chiếu** chúng; fixture vẫn bootstrap **một mình** file SQL đó vào schema rỗng ⇒ `UndefinedTable: relation "workers" does not exist` tại `CREATE TRIGGER trg_workers_updated_at` ⇒ **18/18 test ERROR** ngay khi lane được bật. Ở baseline `a398a3f` file SQL đó **tự tạo** `agents`+3 bảng nên lane chạy được ⇒ đây là **net-new breakage** của chặng 0, bị che vì lane là opt-in | ✅ fixture áp **đúng chủ DDL** (`agentos_core.apply_postgres`) **trước** file phase4, không chép lại DDL (giữ luật một chủ B-P1-06). Bằng chứng: **18 errors → 18 passed** (`pytest services/tests/contract -q`, 13,2 s) |
| **F-2** | **P1** | `.gitlab-ci.yml:116,180,181,185,221` · `.github/workflows/nightly-portal.yml:29` | **6 biến CI đặt tên không ai đọc ⇒ 4 lane CI âm thầm vô hiệu.** Codemod đổi prefix env trong code (`AGENTOS_*`) nhưng CI vẫn set `AGENTOPS_*`: `TEST_DB_URL` (lane F-1 **không bao giờ chạy** — comment trong CI còn khẳng định sai "test reads AGENTOPS_TEST_DB_URL"), `TEMPORAL_HOST`/`TEMPORAL_NAMESPACE` (lane `temporal-cancel-e2e` trỏ vào mặc định, không phải service container), `DB_URL`, `PROOF_REQUIRE_TEMPORAL` (lane `runtime-proof` **mất fail-closed** — đúng cái invariant G-1 mà lane đó tồn tại để giữ: nó lại có thể xanh bằng cách skip engine thật), `AGENTOPS_BROWSER_LIVE` (nightly chạy mock). Cùng **đúng một lớp lỗi** mà handoff 0d-infra đã bắt ở 2 Dockerfile — nhưng ở CI thì chưa ai quét | ✅ đổi 6 tên sang `AGENTOS_*`; **giữ nguyên carve-out ADR-0069 §6** `AGENTOPS_TEST_PG_URL` (5 lần dùng). Bằng chứng: `grep AGENTOPS_ .gitlab-ci.yml` chỉ còn carve-out; YAML parse OK (25 top-level key) |
| **F-3** | **P1** | `infra/observability/**` (9 file) · `infra/grafana/dashboards/*.json` | **Toàn bộ lớp quan sát chết trên v3.** PodMonitor selector `app: agentops-api|agentops-worker` + `namespace: ho-agentops` (pod thật: `app=agentos-*`, ns `agentos`) ⇒ **không scrape gì**; mọi recording rule + burn-rate alert + dashboard query series `agentops_*`. Đo được: **17/17** series mà lớp này tham chiếu chỉ tồn tại dưới tên `agentos_*` trong code (0 dưới tên cũ); `/metrics` thật của api phát **38 series `agentos_*`, 0 series `agentops_*`** ⇒ SLO alert **không bao giờ bắn**. Ledger `TD-0380` giao việc này cho T-35, và T-35 đang được tuyên bố xong | ✅ rename toạ độ + series ở cả 11 file (`ho-agentops*`→`agentos*`, `agentops-*`→`agentos-*`, `agentops_`→`agentos_`), `git mv` 2 ServiceMonitor sang `agentos-{api,worker}.yaml`. Verify: 0 token `agentops` còn lại; 13 YAML/JSON parse OK; selector khớp label pod thật (`app=agentos-api`) |
| **F-4** | **P1** | `infra/helm/agentos-api/values.yaml:92` | **`AGENTOS_KEYCLOAK_ISSUER` lệch `iss` thật ⇒ 401 ở MỌI endpoint cần auth** (`invalid token: Invalid issuer`). Ba phía: chart api = `http://keycloak.test/realms/agentos` (chuỗi kế thừa v2, **không resolve** trên cluster v3) · chart worker + `KC_FRONTEND_URL` của bootstrap + realm thật = `http://keycloak.agentos-infra.svc.cluster.local/realms/agentos`. Chặng 0f đã **live-patch ConfigMap** cho chạy được nhưng **chưa mirror vào source** (ledger `TD-0426` ghi rõ "sẽ bị revert khi `deploy-fast.sh --helm api`") — đúng anti-pattern §5.10 | ✅ sửa 1 dòng trong chart (+ comment nêu vì sao `/healthz` 200 vẫn che được lỗi này). Bằng chứng **E2E qua ingress sau `deploy-fast.sh --helm api`** (tức đã chịu đúng cú revert): `/api/auth/me` **200**, `/api/runs` **200**, `/api/workers` **200** với token Keycloak của `finance.lead`; `helm lint` 6/6 chart pass |
| **F-5** | **P1→P2** | `services/tests/contract/test_phase4_postgres.py:109-113` | **3 assertion index trỏ tên không tồn tại trong v3** (hệ quả codemod trên chuỗi): `idx_workers_skill_type` (v3 **cố ý** không có cột skill_type trên `workers` ⇒ index này không thể tồn tại), `idx_contributions_worker_id`/`idx_contributions_run_id` (DDL thật: `idx_contributions_worker`/`idx_contributions_run`). Bị che sau F-1 | ✅ đổi sang **chính tên mà chủ DDL khai**, giữ **cùng ý nghĩa access-path** (archetype → `idx_workers_job_role`, vì v3 lấy loại kỹ năng từ `job_roles.default_skill_types`), ghi bảng map v2→v3 ngay tại chỗ kèm `naming-ignore` + lý do. **KHÔNG nới assert** — thêm 1 assert mới (F-8). 18/18 passed |
| **F-6** | **P1** | `services/api/routes_marketplace.py:16` · `routes_diagnostic.py:24` · `routes_builder_v3.py:30` | **13 route đăng ký kèm prefix `/api/` ⇒ unreachable qua ingress** (ingress rewrite `/api(/\|$)(.*)`→`/$2`). Chứng minh 2 phía qua ingress thật: `/api/marketplace/discovery` → **404 `{"detail":"Not Found"}`** (JSON của core, không phải SPA) · `/marketplace/discovery` → 200 **text/html** (SPA fallback, không phải API) · đối chứng `/api/runs` → **401** (route đúng). Chỉ test (TestClient, bỏ qua ingress) gọi chúng ⇒ "N test pass nhưng user không dùng được". **Đã chứng minh pre-existing tại `a398a3f`** (prefix y nguyên) ⇒ **không phải regression chặng 0** | ❌ **chưa vá — cần B quyết**: sửa là dịch 3 bề mặt API (3 router + ~6 file test) — đổi bề mặt công khai, ngoài phạm vi review patch (§10: nợ ngoài scope chỉ sửa khi P0). Fix đề xuất: bỏ `/api` khỏi `prefix=` + sửa URL trong test cùng MR |
| **F-7** | **P1** | `services/bff/src/**` · `services/edge-gateway/src/**` · `apps/cowork/src-tauri/src/**` | **T-34/R-38 "OTel xuyên BFF → core → worker → edge" chưa có hiện thực.** `grep -rln "opentelemetry\|traceparent\|otel"` trên 3 cây = **0 file**; 0 dependency OTel trong `services/bff/package.json` và `services/edge-gateway/Cargo.toml`. Acceptance của R-38 ("1 `trace_id` xuất hiện đủ 4 tầng") **không đo được**. Hai handoff đã ghi là O-4/O-5 "cố ý hoãn", nhưng chữ trong §Tasks T-34 vẫn tính nó là deliverable | ❌ **chưa vá — cần B quyết**: hoặc hiện thực trong chặng 0 (BFF `@opentelemetry/*` + propagate `traceparent`; edge `tracing-opentelemetry`), hoặc **dời chữ đó khỏi T-34 sang task chặng sau** trong spec. Không để trống: hiện trạng là scope ❌ |
| **F-8** | **P2** | `services/runtime/migrations/audit_core_fk.py:201` | **Index trùng trên `worker_invocations(worker_id)` + mang token v2 trong tên DB object.** `audit_core_fk` tạo `idx_worker_invocations_agent` trong khi chủ DDL (`_core_ddl_workforce.py:194`) đã khai `idx_worker_invocations_worker` **trên đúng cột đó** ⇒ 2 btree cùng cột (đo trên DB thật: đây là **cặp trùng duy nhất** của cả schema), ghi trả giá 2 lần, và tên `…_agent` **gate T-20 không thấy được** vì nó sống trong DB chứ không trong source (và `migrations*` nằm trong `exclude_paths`) | ✅ truyền **tên canonical** (`CREATE INDEX IF NOT EXISTS` thành no-op đúng như thiết kế) + 1 assert mới trong lane F-1 chốt rằng chỉ chủ DDL sở hữu index này. DB trắng sau fix có **1** index trên cột đó |
| **F-9** | **P2** | `services/tests/contract/test_phase4_postgres.py:416` | `INSERT INTO worker_capabilities (worker_id, **capability_name**, priority)` trong khi DDL là `capability` — **cùng file, dòng 399 đã dùng đúng** `capability` ⇒ sót codemod, bị che sau F-1. Bắt bằng scanner SQL↔DDL (xem §3) | ✅ đổi 1 token |
| **F-10** | **P2** | `.githooks/pre-commit` | **Cổng R-1 (copy jargon) tồn tại nhưng không ai chạy.** `scripts/lint-copy-jargon.mjs` viết từ chặng 0a, cố ý chưa gắn vì lúc đó còn 25 vi phạm. Hôm nay cây **đã sạch (0 vi phạm / 110 file)** ⇒ đúng lúc gắn, nếu không một chuỗi "agent"/"trợ lý" mới sẽ vào im lặng | ✅ thêm bước **B2** diff-scoped cho `services/ui-v2/src/**`. Negative test: chèn `"Quản lý agent của bạn"` → exit 1 + chỉ đúng dòng; gỡ → exit 0; `bash -n` OK |
| **F-18** | **P2** | `services/tests/test_helm_secret_placeholder_guard.py:26,93-96` | **Test cổng helm đỏ từ lúc T-35 rename chart, và đỏ *im lặng*.** (a) `CHARTS = ("agentops-api","agentops-worker")` trỏ thư mục **đã không còn** (T-35 `git mv` sang `agentos-*`) ⇒ mọi `helm template` trong file fail; (b) 2 assertion ghim **chuỗi hiện thực** của `install-all.sh` (`infra/helm/$1/secret.yaml`, `-f "$secret_file"`) mà T-35 đã viết lại script ⇒ fail dù bảo đảm không đổi. Cả file có `pytestmark skipif(helm missing)` ⇒ **CI (image không có helm) skip, không ai thấy**. Đỏ **tại `HEAD`** (worktree baseline: 9 failed) ⇒ do commit T-35, không do pass này. `TD-0380` đã nêu "bỏ `naming-ignore` ở test" nhưng chưa làm | ✅ (a) trỏ về thư mục thật `agentos-{api,worker}`; (b) đổi 2 assertion sang **mức hành vi** (regex `-f …/secret.yaml` + **thứ tự** phải đứng trước fallback `--set-string`) nên không ghim tên biến của script — **giữ nguyên 2 bảo đảm**, không nới. Bằng chứng: **9 failed → 9 passed**; `ruff` sạch; gate T-20 vẫn exit 0 (comment không chứa literal v2) |
| **F-11** | **P3** | `services/runtime/migrations/_apply_guard.py:52` · `audit_core_fk.py:41` | 2 logger còn tên thương hiệu v2 (`agentops.runtime.migrations.*`) — thấy ngay trên stdout của `python -m services.runtime.migrate`. Repo dùng `agentos.*` ở mọi nơi khác (hàng trăm chỗ, kể cả `agentos_core` cạnh bên); gate T-20 không bắt vì `migrations*` nằm trong `exclude_paths` | ✅ đổi 2 chuỗi. Không ai tham chiếu 2 tên này (grep toàn repo) ⇒ 0 đổi hành vi |
| **F-12** | P3 | `apps/cowork-extension/manifest.json:12` | `optional_host_permissions: ["https://*/*"]` — không phải `<all_urls>` lúc cài (đúng tinh thần R-33) nhưng một lần user đồng ý là mở toàn bộ https. Acceptance R-33 nói allowlist đến từ **policy pack** | ❌ ghi nhận cho **T-43**: xin quyền theo từng origin lúc chạy (`chrome.permissions.request`) từ allowlist policy pack, không xin dải rộng |
| **F-13** | P3 | `services/runtime/migrations/worker_token_budget.py` | Module migration **không được đăng ký** trong bất kỳ chuỗi apply nào ⇒ bảng `worker_token_budget` **không tồn tại** trên DB đã migrate, dù `_status_vocab.VOCAB` vẫn khai 2 vocabulary cho nó (2/39 entry không có CHECK thật) và `cost_optimization/token_budget.py:78` còn docstring "persists to `worker_token_budget` table". **Pre-existing** (baseline `a398a3f` cũng không đăng ký) | ❌ ghi nhận: hoặc đăng ký module, hoặc xoá module + 2 entry VOCAB. Không phải việc chặng 0 |
| **F-14** | P3 | `infra/grafana/dashboards/{cost-optimization,tenant-cost,casan-outcomes}.json` | 14 series `agentos_*` được dashboard query nhưng **code không phát** (`agentos_ai_cost_usd_total`, `agentos_business_outcome_total`, `agentos_prompt_cache_hits_total`, …). **Pre-existing**: đã mang tên `agentos_` ở `HEAD` (0 lần xuất hiện dưới tên `agentops_`) ⇒ không do F-3 | ❌ ghi nhận (panel rỗng, không phải lỗi mới) |
| **F-15** | P3 | `_status_vocab.py` | 9 CHECK dạng enum đang sống **không** do `_status_vocab` sở hữu (`chk_tasks_status`, `chk_workflow_drafts_status`, `chk_objectives_*`, `chk_policy_decisions_effect`, `chk_session_remediations_*`, `chk_sessions_name_source`) — bảng kế thừa v2, ngoài `agentos_core`. Docstring của module tự nhận "một từ vựng, một chủ" | ❌ ghi nhận: khi ETL/T-41 chạm các bảng đó thì kéo về `_status_vocab` |
| **F-16** | P3 | `.gitlab-ci.yml:95-100,186-190` | Service PG của CI còn dùng `POSTGRES_USER/DB = agentops/agentops_test` (thương hiệu v2 trong creds throwaway). Không phải lỗi chức năng (carve-out `AGENTOPS_TEST_PG_URL` trỏ đúng), nhưng là token v2 còn lại ở đường CI | ❌ ghi nhận: đổi cùng lần DevOps dọn `env.ci` |
| **F-17** | P3 | `docs/roadmap/decisions/0058-*.md:3` | ADR-0058 **Status = "Proposed — chờ B duyệt"**, Approver ⬜ chưa ký RAI. Acceptance R-0 đòi "B duyệt"; ADR là L3 ⇒ §11 bắt buộc A ký trước merge | ❌ **việc của B**, không phải của M |

---

## 3. Cách tôi tìm (dụng cụ generic, dùng lại được — `tmp/review0/`, không commit)

Bốn scanner viết cho pass này; cả bốn **chạy trên cây thật**, không phán đoán:

| Scanner | Làm gì | Kết quả |
|---|---|---|
| `scan_path_params.py` | AST mọi decorator route trong một cây; so `{placeholder}` với tham số hàm (có xử lý `Path(alias=)`) | **428 route / 1813 file · 0 mismatch** ⇒ xác nhận lại tuyên bố "fe-infra P0-1 đã đóng" của handoff 0c, bằng phép đo độc lập |
| `scan_sql_schema.py` | Trích `INSERT INTO t (…)` / `UPDATE t SET …` **bằng quét ngoặc cân** (không regex tham lam) rồi so với `information_schema.columns` của DB đã migrate; kiểm cả arity cột ↔ số placeholder | production **75 INSERT + 142 UPDATE · 0 lỗi**; test tree bắt **F-9** |
| `scan_env_boundary.py` | Gom mọi tên env `AGENTO(S\|PS)_*` **đọc** trong code vs **set** trong deploy/CI; báo `BRAND_SPLIT` (cùng hậu tố 2 thương hiệu) + `SET_NOT_READ` | bắt **F-2** (8 nhóm brand-split, 6 là lỗi thật) |
| truy vấn DB trực tiếp | `_status_vocab.VOCAB` ↔ `pg_get_constraintdef`; default cột ⊆ CHECK của chính nó; index trùng cột | **0 mismatch** trên 37/39 entry (2 còn lại = **F-13**) · **0** default ngoài CHECK · 1 cặp index trùng = **F-8** |

Đề nghị stage sau: `scan_env_boundary.py` nên thành gate thật (lớp lỗi "set mà không ai đọc" đã xuất hiện **3 lần** trong chặng này: 2 Dockerfile của 0d-infra + 6 biến CI của F-2).

---

## 4. Số đo test THẬT (chạy lại trong pass này)

| Bộ | Lệnh | Kết quả |
|---|---|---|
| **Lane contract PG** (F-1) | `pytest services/tests/contract -q` với `AGENTOS_TEST_DB_URL` | **trước: 18 errors** → **sau: 18 passed** (13,2 s) |
| **ui-v2** | `npx vitest run` + `npx tsc --noEmit` (Node 20.20.2) | **18 file / 125 test passed** · tsc **exit 0** |
| **BFF** | `npx vitest run` + `tsc --noEmit` | **3 file / 31 test passed** · tsc **exit 0** |
| **edge-gateway** | `cargo test` + `cargo clippy --all-targets -- -D warnings` | **25 passed / 0 failed** · clippy **exit 0** |
| **cowork (Tauri)** | `cargo test` + `cargo clippy --all-targets -- -D warnings` | **10 passed / 0 failed** · clippy **exit 0** |
| **contracts** | `make contracts-check` | **exit 0** — "contracts and generated clients are in sync" (5 schema → 41 type, 3 ngôn ngữ) |
| **migrate ×2 DB trắng** | `python -m services.runtime.migrate` ×2 trên `agentos_rev0` | exit 0 / exit 0 · **117 bảng** · **0** cột tên `%agent%`/`%archetype%` · `chk_edge_jobs_kind` = 5 kind, **không có `'op'`** |
| **gate T-20** | `scripts/legacy_name_gate.py` + `lint-guardrails.sh` | exit 0 · "PASS: No v2 identifiers in services/ + apps/; no SQL rename in migrations" |
| **T-20 negative** | chèn `agent_id` vào `routes_workers.py`; chèn `ALTER INDEX … RENAME TO` vào `index_hygiene.py` | **exit 1** cả hai, in đúng dòng; gỡ probe → exit 0 ⇒ gate **không vacuous** |
| **copy jargon (R-1)** | `lint-copy-jargon.mjs --selftest` + quét cây | selftest **20/20** · **110 file, 0 vi phạm** |
| **code-health** | `lint-guardrails.sh` (whole-repo) vs worktree `HEAD` | **60 warning / 0 error** hai bên ⇒ **0 net-new** |
| **ruff** | `ruff check services/ scripts/` vs worktree `HEAD` | **20 = 20** ⇒ **0 net-new** (F401 trong file tôi chạm đã chứng minh có sẵn ở `HEAD`) |
| **secret-scan** | `scripts/secret-scan.sh --all` | **BLOCK=0** · WARN=3 (2 doc cũ + `token_urlsafe(12)` — có sẵn) · INFO=335 |
| **ingress E2E** | `curl --resolve agentos.test:8443:127.0.0.1` | `/api/healthz` 200 · `/` 200 · `/bff/healthz` 200 · `/api/metrics` **403** · `/api/metrics/` **403** · `/bff/metrics` **403** · `/edge/healthz` 404 (cố ý) |
| **auth E2E** (F-4) | login `finance.lead` qua ingress **sau** `deploy-fast.sh --helm api` | token 1510 byte · `/api/auth/me` **200** · `/api/runs` **200** · `/api/workers` **200** |
| **helm** | `helm lint` 6 chart | **6/6 pass** |
| **/metrics mọi service** | trong cụm | api **38 series `agentos_*`, 0 `agentops_*`** · bff 200 · edge 200 · worker (9100) 200 |
| **ADR-0069 carve-out** | grep đọc env `AGENTOPS_*` trong `services/`+`apps/` | **20 lần, đúng 2 carve-out** (`AGENTOPS_TEST_PG_URL`, `AGENTOPS_VAULT_KEY`) — không có cái thứ ba |

### ⚠ Lệch dụng cụ đo của bộ pytest đầy đủ — phải biết trước khi tin một con số

Chạy toàn bộ `pytest services` qua **cổng publish của container `agentos-test-pg` (127.0.0.1:5434)** cho ra hàng nghìn **lỗi hạ tầng giả**, không phải lỗi code:

```
-n auto (15 worker) : 102 failed · 10275 passed ·  1100 errors
-n 6               : 103 failed ·  9229 passed ·  2150 errors      ← ít worker hơn mà NHIỀU lỗi hơn
```

**2255/2255 error cùng một thông điệp** `psycopg.OperationalError: connection failed … server closed the connection unexpectedly`, và **PostgreSQL không log một dòng FATAL nào tương ứng** (không "too many clients", không OOM — `OOMKilled=false`, mem 267 MiB/1 GiB, restart=0) ⇒ kết nối **chưa tới PostgreSQL**; nó bị cắt trên đường publish-port của Docker Desktop. Chứng minh ngược chiều: `test_session_probe.py` chạy **riêng** = **41 passed** (trong khi cùng file có 40 error trong lần chạy lớn), và 400 lần connect tuần tự qua đúng DSN đó = **0 lỗi**.

⇒ Con số đầy đủ của chặng 0 **phải đo bằng dụng cụ khác** (handoff 0c dùng `kubectl port-forward`, không dùng cổng publish — đó là lý do họ ra 96 failed / 11 447 passed / 4 errors). Lần chạy authoritative của pass này dùng `kubectl port-forward` tới PG của **chính cluster v3** (`agentos-infra/postgres-postgresql-0` → 127.0.0.1:5436, DB `agentos_rev_test`): **xem §4b**.

### 4b. Bộ pytest đầy đủ — lần chạy authoritative

Dụng cụ: `kubectl port-forward` tới PG của **chính cluster v3** (`agentos-infra/postgres-postgresql-0` → 127.0.0.1:5436), DB `agentos_rev_test`, `-n auto` (15 worker), `--timeout=900`.

```
105 failed · 11 360 passed · 69 skipped · 5 errors   (47:06)
```

**Trước đó một lần chạy nữa phải bỏ** vì sai dụng cụ, ghi lại để không ai lặp: lần đầu trên cùng port-forward cho **490 failed** — toàn bộ cụm KB (`test_kb_*`, `knowledge_layer`, `answer_cache`, `retrieval_eval`: 53+27+24+23+22+17+17+15… ca). Nguyên nhân **không phải code**: role `agentos` trên PG của cluster **không phải superuser** và `vector` **không trusted** ⇒ `CREATE EXTENSION vector` của migration fail ⇒ template test có **90 bảng, không có pgvector** (DB migrate đúng có **117**). Đã đo hai phía: `cluster(5436) as agentos: superuser=False · create_extension=FAIL InsufficientPrivilege · trusted=False` vs `container(5434) as agentos: superuser=True · create_extension=OK`. Sửa bằng cách **ít đặc quyền nhất**: cài `vector`+`pgcrypto` vào `template1` của **PG dev** (mọi DB tạo mới thừa hưởng) rồi drop 18 DB clone cũ — **không** cấp SUPERUSER cho role app. Verify: DB mới tạo có `['pgcrypto','plpgsql','vector']`.

**105 đỏ ⊆ đỏ sẵn — so với tập đã chứng minh ở handoff 0c (96 failed / 11 447 passed), không so bằng cảm giác:**

| Nhóm | Số ca lần này | Đã có trong tập pre-existing của 0c? |
|---|---|---|
| `test_helm_secret_placeholder_guard` | **9** | có (`TD-0380`) — và **đã vá trong pass này sau khi lần chạy bắt đầu** ⇒ lần chạy kế tiếp dự kiến **96 failed / 11 369 passed** |
| `test_worker_result_failure` · `test_worker_memory_activation` | 8 · 7 | có (`worker` không export `_finalize_*`/`_connect_memory` — chúng ở `worker_activities`) |
| `test_admin_users` | 7 | có (`TD-0364`) |
| `test_routes_intake` · `test_intake_fetch_columns` | 6 · 6 | có |
| `test_recording_fetch` · `test_marketing_personas` · `test_intake_sheet_pick_route` · `test_intake_builder` | 4 mỗi nhóm | có |
| `test_diagnosis_goals_api` | 3 | có |
| 9 nhóm 2 ca (`dataset_store_coverage`, `dynamic_formula_excel_export`, `jwks_cache`, `provision_ain_realm`, `platform_context`, `report_output_validation`, `run_corpus_gate`, `skill_types_registry`, `temporal_ai_generated`) | 2 mỗi nhóm | có |
| 25 file 1 ca | 25 | có — 0c ghi "+ ~20 file 1 ca" |

⇒ **0 nhóm đỏ mới.** Phân bố đỏ **khớp từng dòng** với tập 0c đã chứng minh tại `a398a3f`; khác biệt duy nhất là 9 ca `helm_secret_placeholder_guard` (F-18 — đỏ do commit T-35, nay đã vá) và dao động ±1 trong các nhóm flake đã ledger (`TD-0409`/`TD-0353`). 5 error đều là log `Unhandled API exception on /admin/users` của chính nhóm `test_admin_users` đỏ sẵn, không phải lỗi hạ tầng.

**Bộ nhỏ chạy lại sau mọi bản vá của pass này** (đo riêng, sau lần chạy lớn): lane contract **18 passed** · `test_helm_secret_placeholder_guard` **9 passed** · `test_session_probe` **41 passed**.


---

## 5. Kiểm hợp đồng ở biên (§8.5) — đọc CẢ HAI phía

| Biên | Phía A | Phía B | Kết quả |
|---|---|---|---|
| SQL ↔ DDL (`agentos_core` + `_status_vocab`) | 217 câu INSERT/UPDATE trong production | `information_schema.columns` của DB đã migrate | ✅ 0 lệch (test tree: 1 lệch = **F-9**) |
| `_status_vocab` ↔ CHECK thật | `VOCAB` 39 entry | `pg_get_constraintdef` | ✅ **0 mismatch** giá trị trên 37 entry · 2 entry không có CHECK = **F-13** · **0** default nằm ngoài CHECK của chính nó |
| FastAPI path param ↔ tham số hàm | AST 428 route | signature | ✅ 0 mismatch |
| API path ↔ ingress | 316 route của app thật | rewrite `/api(/\|$)(.*)` | ❌ **13 route unreachable** = **F-6** |
| API path ↔ typed client ui-v2 | **80** path literal ở call site của `lib/http.ts::call()` | 316 route của app thật | ✅ **80/80 khớp** sau khi bỏ BASE `/api` (2 ca "không khớp" là artifact template-literal `${qs(…)}`: `/kb/faq` và `/v2/runs` đều có trong route table) |
| claim JWT ↔ realm mapper | `auth.py:394` đọc `worker_id` | realm `agentos`: mapper `worker-id` → `claim.name: worker_id` trên **cả 3** client `agentos-runtime*`; `azp` khớp tiền tố | ✅ khớp (N-4 của handoff naming đã giao) |
| issuer: chart ↔ realm | `AGENTOS_KEYCLOAK_ISSUER` (api + worker) | `KC_FRONTEND_URL` của bootstrap → `iss` thật | ❌→✅ **F-4** |
| env ↔ config / helm / Dockerfile / CI | 137 tên đọc trong code | 79 tên set trong deploy+CI | ❌→✅ **F-2** (6 tên), còn `SET_NOT_READ` còn lại đều đọc qua module settings (đã soi mẫu) |
| metric ↔ ServiceMonitor / rule / dashboard | 123 series `agentos_*` trong code, 38 trên `/metrics` thật | query + selector của lớp quan sát | ❌→✅ **F-3**; còn 14 series dashboard chưa có producer = **F-14** (pre-existing) |
| `contracts/generated` ↔ BFF / edge / cowork | 5 schema → 41 type | `services/bff/src/contracts.ts` (`export type` re-export, 3 cấp) · `edge-gateway/src/lib.rs` (`#[path]`) | ✅ **không bản sao nào** (`find` tên file generated trong `services/`+`apps/` = rỗng); `make contracts-check` exit 0 |
| op → skill (một wrapper) | `_skill_factory.op_to_skill` | `team_compose` + `_intake_build_transforms` | ✅ một đường duy nhất; `generate_skill_specs` (LLM free-decompose) **chỉ** còn ở cached-spec heal `routes_teams_propose.py:103` — không mở đường thứ hai |

---

## 5b. R-31 / R-32 — đọc đúng phạm vi chặng 0 (đừng đọc thành "đã đạt")

| | Chặng 0 giao gì | Đo được gì | Phần **chưa** thuộc chặng 0 |
|---|---|---|---|
| **R-31** (BFF token-handler, ADR-0068) | **chỉ skeleton** (T-35); token-handler đầy đủ là **T-36**, chặng 1 | ✅ khung chạy: 31 test · `/healthz` + `/metrics` (91/91 dòng mang prefix `agentos_bff_`) · **0** hit `anthropic\|openai\|psycopg\|pg` trong `src` (BFF không có logic nghiệp vụ/DB/LLM) · `process.env` đọc **đúng một** chỗ (`config.ts`, eslint rule chặn chỗ khác) · không plugin CORS nào | Cookie `HttpOnly`, CSRF double-submit, OIDC/PKCE, relay SSE, và **gate "trình duyệt không giữ token"**: hôm nay ui-v2 **vẫn** giữ bearer trong `localStorage` (`authToken.ts:6` key `agentos-v2.token`) — đúng hiện trạng chặng 0, sẽ bị T-36 xoá. Không được đọc R-31 là đã đạt |
| **R-32** (Edge Gateway Rust, ADR-0067) | **chỉ skeleton** (T-35); WSS/outbox/EdDSA/revoke ≤ 5 s là **T-7**, chặng 2 | ✅ 25 test · `cargo clippy -D warnings` sạch · `/healthz` + `/metrics` (31 series `agentos_edge_*`) · drain có trần + mutation test chứng minh · test chốt `edge_jobs.kind` **không có `'op'`** ở mức **biên dịch** (match không có arm `_`) · contract dùng `#[path]`, không copy | outbox per-device, credential EdDSA, revoke ≤ 5 s, lease Redis, bench 2 000 WSS idle — chưa có, đúng kế hoạch |

## 6. Scope ✅/❌ theo đúng chữ §Tasks

| Task | Chữ trong §Tasks | Trạng thái | Bằng chứng / thiếu gì |
|---|---|---|---|
| **T-0** | ADR-0058 + glossary + lint copy jargon; run hiển thị = "Ca làm"/"Shift" | **✅ phần M · ⬜ chờ B** | ADR-0058 (13 KB) + `docs/conventions/digital-workforce-glossary.md` + `lint-copy-jargon.mjs` (selftest 20/20) tồn tại; cây copy **0 vi phạm/110 file**; cổng đã gắn pre-commit (**F-10**). Thiếu: **Status ADR = Proposed**, Approver ⬜ (**F-17**) — đây là hành động của B |
| **T-33** | schema mới theo D-4b, không `RENAME`, CHECK đúng tên + đủ trạng thái, **partition/retention cho bảng ghi nhiều** | **❌ từng phần** | ✅ 117 bảng tên sạch, 0 cột `%agent%`, migrate ×2 exit 0, `grep RENAME` = 0, VOCAB ≡ DDL 0 mismatch, `chk_edge_jobs_kind` không có `'op'`. ❌ **partition/retention chưa có**: 1 bảng partitioned duy nhất là `domain_period_dataset` (module v2), `services/runtime/housekeeping/` **không tồn tại**. `agentos_core` docstring nêu lý do kỹ thuật thật (PK/FK `invocation_id` + `uq_edge_jobs_run_step` chặn `PARTITION BY RANGE`) nhưng **không có dòng ledger nào** cho phần bị bỏ |
| **T-34** | hợp đồng + codegen 3 ngôn ngữ + `make contracts-check` + 3 job linter CI + pre-commit cả 3 + **OTel xuyên tầng** + `/metrics` mọi service | **❌ từng phần** | ✅ `make contracts-check` exit 0 (gate đã chứng minh đỏ-khi-lệch ở handoff 0a); 3 job linter CI tồn tại thật (`be-checks` ruff · `fe-checks`/`bff-checks` eslint · `rust-checks` clippy); pre-commit có bước cho cả 3 (A–G); `/metrics` **4/4** service. ❌ **OTel xuyên 4 tầng = 0 dòng code** (**F-7**) |
| **T-35** | scaffold `services/bff` · `services/edge-gateway` · `apps/cowork` · `apps/cowork-extension` · chart/image/ns `agentos-*` · ns `agentos`+`agentos-infra` trên kind · host `agentos.test` · env prefix `AGENTOS_*` | **✅** (còn 2 nợ P2 đã ledger) | 19 pod Running (6 app + 12 infra + ingress), ingress 8080/8443, 5 image `agentos-<svc>:dev`, 6 chart lint pass, `deploy-fast.sh` guard từ chối 3 vector `agentops`, `/metrics` chặn 403 ở ingress, NetworkPolicy default-DENY cho cả 5 chart. Nợ còn: `rust-checks` chưa phủ `apps/cowork/src-tauri` (`TD-0423`), extension không có eslint (`TD-0422`). Lưu ý F-3/F-4 **là** phần toạ độ triển khai của T-35 và chỉ vừa được đóng trong pass này |
| **T-20** | allowlist + gate grep định danh v2 = 0 + gate `RENAME` = 0 | **✅** | exit 0 trên cây sạch; **negative test 2/2 exit 1** rồi về 0; gate được gọi từ `lint-guardrails.sh` ở cả whole-repo và `--staged` ⇒ thật sự chặn commit |

---

## 7. Những tuyên bố của handoff trước mà tôi **xác nhận lại bằng phép đo độc lập**

Không nhận lời, chỉ nhận số: ✅ 0 route lệch path-param/signature (AST 428 route) · ✅ `make contracts-check` byte-identical, 0 bản sao schema trong service · ✅ 0 định danh v2 trong `services/`+`apps/` + gate không vacuous · ✅ migrate ×2 idempotent trên DB trắng · ✅ VOCAB ≡ DDL · ✅ `edge_jobs.kind` không có `'op'` (DB **và** 3 ngôn ngữ generated) · ✅ CSP Cowork nghiêm (`script-src 'self'`, `object-src 'none'`, `frame-ancestors 'none'`, `withGlobalTauri=false`, capability **per-window**, 2 command bị cấm không tồn tại) · ✅ carve-out ADR-0069 đúng 2 env + 0 series `agentops_*` trên `/metrics` · ✅ secret: `secret.yaml` gitignored (`git check-ignore` xác nhận), 0 bearer/`LLM_API_KEY` trong file tracked, BLOCK=0.

**Tech-freshness (§8.4) — verify resolve thật, không tin bảng trong spec:** `npm view` 11 package: `fastify 5.12.7` · `@platformatic/prom-client 1.0.0` · `eslint 10.12.0` · `typescript-eslint 8.71.2` · `openapi-typescript 7.13.0` · `json-schema-to-typescript 16.0.0` · `tsx 4.23.15` · `@tauri-apps/cli 2.12.3` · `vite 8.3.4` · `esbuild 0.28.2` — **tất cả == pin**, `deprecated` rỗng toàn bộ. `vitest`: pin **4.1.11** vs latest **5.0.4** — lệch **có lý do đã ghi** (engines của 5.x phá `node>=20`; 4.1.11 là bản đã vá advisory `@vitest/mocker`/`tinypool`). `typescript`: pin 5.9.3 vs latest 7.0.2 — peer của `typescript-eslint@8` là `<6.1.0` ⇒ đúng. `cargo search`: `axum 0.8.9` · `tokio 1.53.3` · `prometheus 0.14.0` · `thiserror 2.0.21` · `tower 0.5.3` — **tất cả == pin**. `package-lock.json` của BFF: **9/9 dep** spec == installed (pin exact thật, không range).

---

## 8. File tôi đã sửa trong pass này (drift check §13.4)

| File | Finding | Loại thay đổi |
|---|---|---|
| `services/tests/contract/test_phase4_postgres.py` | F-1, F-5, F-8, F-9 | fixture dùng chủ DDL canonical; 3 assertion index về tên thật + 1 assertion mới; 1 tên cột |
| `services/runtime/migrations/audit_core_fk.py` | F-8, F-11 | 1 đối số `index_name` + 1 chuỗi logger |
| `services/runtime/migrations/_apply_guard.py` | F-11 | 1 chuỗi logger |
| `.gitlab-ci.yml` | F-2 | 5 tên biến (giữ carve-out) |
| `.github/workflows/nightly-portal.yml` | F-2 | 1 tên biến |
| `infra/helm/agentos-api/values.yaml` | F-4 | 1 dòng issuer + comment |
| `infra/observability/**` (9 file, 2 trong đó là `git mv`) · `infra/grafana/dashboards/{casan-outcomes,workforce-observability}.json` | F-3 | toạ độ + prefix series |
| `.githooks/pre-commit` | F-10 | thêm bước B2 + 1 dòng header |
| `docs/specs/v3-digital-workforce{,.en}.html` | output pass | §Reviewer Log **Pass 4** (append-only) + 5 ô trạng thái §Tasks |
| `docs/techdebt/TECHDEBT.md` | F-6, F-7, F-12…F-16 | dòng ledger mới |
| handoff này | output pass | — |

**Không** thêm cờ cấu hình / tham số / endpoint / trang / thư viện nào. **Không** đổi hành vi ngoài phạm vi finding: 3 trường hợp đổi hành vi là **mục đích của bản vá** và được nêu rõ — (a) CI nay thực sự đọc biến (lane `runtime-proof` sẽ **fail-loud** thay vì skip; lane contract nay **chạy** 18 test); (b) alert/dashboard nay trỏ series thật; (c) api nay dùng issuer đúng (chính là thứ live-patch đang che). **Không nới** một assert nào; không `skip`/`xfail`; không hạ ngưỡng.

---

## 9. Lệnh kiểm lại (một lệnh mỗi dòng)

```bash
# lane contract PG (F-1, F-5, F-8, F-9)
export AGENTOS_TEST_DB_URL='postgresql://agentos:agentos@127.0.0.1:5434/agentos_rev0'
export AGENTOPS_TEST_PG_URL='postgresql://agentos:agentos@127.0.0.1:5434/agentos_test'
export AGENTOS_DB_URL="$AGENTOS_TEST_DB_URL"
.venv/bin/python -m pytest services/tests/contract -q            # 18 passed

# bộ đầy đủ — dùng port-forward, KHÔNG dùng cổng publish 5434 (xem §4)
kubectl --context kind-agentos port-forward -n agentos-infra pod/postgres-postgresql-0 5436:5432 &
AGENTOPS_TEST_PG_URL='postgresql://agentos:agentos@127.0.0.1:5436/agentos_rev_test' \
AGENTOS_DB_URL="$AGENTOPS_TEST_PG_URL" .venv/bin/python -m pytest services -q -ra -n auto --timeout=900

# cổng tĩnh
python3 scripts/legacy_name_gate.py && bash scripts/lint-guardrails.sh && make contracts-check
node scripts/lint-copy-jargon.mjs && bash scripts/secret-scan.sh --all
.venv/bin/python -m ruff check services/ scripts/                # 20 == baseline HEAD

# F-4 end-to-end (phải chịu đúng cú revert của --helm)
FAST_NO_BUILD=1 ./scripts/deploy-fast.sh --helm api
R="--resolve agentos.test:8443:127.0.0.1"
TOK=$(curl -sk $R -X POST https://agentos.test:8443/api/auth/login \
      -H 'content-type: application/json' -d '{"username":"finance.lead","password":"demo"}' \
      | .venv/bin/python -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')
curl -sk $R -o /dev/null -w '%{http_code}\n' -H "Authorization: Bearer $TOK" https://agentos.test:8443/api/auth/me

# F-6 (chứng minh còn mở)
curl -sk $R -o /dev/null -w '%{http_code}\n' https://agentos.test:8443/api/marketplace/discovery   # 404
curl -sk $R -o /dev/null -w '%{http_code}\n' https://agentos.test:8443/api/runs                     # 401

# F-3 (lớp quan sát)
grep -rn "agentops" infra/observability/ infra/grafana/     # rỗng
```

---

## 10. Việc cho B (quyết định, không phải code)

1. **F-6** — bỏ prefix `/api/` ở 3 router (dịch bề mặt API, phải sửa test cùng MR) hay giữ nguyên và ghi nợ có thời hạn? Hiện 13 endpoint **không dùng được qua ingress**.
2. **F-7** — OTel xuyên 4 tầng: làm trong chặng 0 (đóng T-34 đúng chữ) hay **dời chữ đó sang task chặng sau** trong spec? Hiện R-38 có một acceptance không đo được.
3. **T-33 partition/retention** — cùng câu hỏi: hiện thực `services/runtime/housekeeping/` hay dời khỏi T-33 bằng chữ trong spec (lý do kỹ thuật đã rõ, chỉ thiếu quyết định + ledger).
4. **F-17** — ký ADR-0058 (L3 ⇒ cần A + RAI checklist theo §11) để T-0 đóng được.
5. **TD-0425** (chặng 0f, P1) — đường **prod** `provision-keycloak.sh` vẫn drop attribute `chain`/`departments`; tôi **không** chạm `infra/keycloak/**` theo phạm vi, nên việc này vẫn mở.

**Không commit** (theo yêu cầu).
