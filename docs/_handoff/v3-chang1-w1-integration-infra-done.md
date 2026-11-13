# Stage C · agent `integ-infra` — áp INTEGRATION REQUESTS phần hạ tầng/công cụ

> Repo `/Users/koi/Documents/workspaces/agentos` (verified: `git remote get-url origin` →
> `https://git2.fptshop.com.vn/frt-public-projects/aix-bo/agentos.git`) · nhánh `main`
> Luật: `docs/_handoff/v3-chang1-wave1-brief.md` + `.kiro/steering/rules.md` §0 §3 §5 §6 §13 · spec `docs/specs/v3-digital-workforce.html`
> KHÔNG commit · KHÔNG push · KHÔNG deploy (stage E2E sau sẽ deploy) · KHÔNG chạm `frt-aix-bo`, `kind-ho-agentops`, `kind-frt-data`, `docs/architecture/**`

**Trạng thái: ✅ 7/7 nhóm trong PHẠM VI xong, exit gate xanh** — kèm **1 BLOCKER liên-agent** (§6) do migration của agent khác, không phải diff của tôi.

---

## 1. Kết quả theo phạm vi được giao

| # | IR | Việc | Status | Bằng chứng |
|---|----|------|--------|------------|
| 1 | perf IR-1 | pin `OMP_NUM_THREADS=1`/`MKL_NUM_THREADS=1` ở **chart env** `agentos-api` + `agentos-worker` | ✅ | `helm template … \| grep OMP_NUM_THREADS` → `"1"` ở **cả 2** ConfigMap (§3) |
| 2 | perf IR-3 | `agentos.test` vào `_SELF_SIGNED_HOSTS` + **xoá** shim trong `scripts/perf/kb_load_local.py` | ✅ | test mới xanh + chứng minh **RED-khi-gỡ** (§4); `grep _allow_self_signed_for` → 0 |
| 3 | perf IR-4 | `infra/kind/llm-sim.yaml` → namespace/cluster v3 | ✅ | 2 `namespace: ho-agentops` → `agentos`; `kubectl apply --dry-run=client` OK |
| 4 | perf IR-5 | `perf/k6/lib/config.js` default v3 + user có thật | ✅ | `node --check` OK; 2 user **verify bằng login thật qua ingress** (§2) |
| 5 | etl IR-2 | `get_s3_client_for(...)` + `etl_v2/objects.py` dùng nó (bỏ bản sao `Config`) | ✅ | 3 test mới xanh + RED-khi-gỡ (§4) |
| 6 | intent IR-13/IR-14 | tier `decision` + memory cho embedding, api pod (`values-local.yaml`) | ✅ | 6 key render đúng; limit `memory: 3Gi` trên container `api` (§3) |
| 7 | bff/metrics/etl IR thuộc helm/env | env ETL (mẫu, không secret thật) + bearer per-tier | ✅ | ETL key render = **0 dòng** (cố ý comment); `secret-scan.sh` CLEAN (§5) |

**KHÔNG sửa** (đúng ranh giới): `services/api/app.py`, `services/api/permissions.py`, `services/runtime/migrations/**`, `contracts/**`, `services/tests/test_rbac_*`, `services/tests/test_etl_v2_*.py`.

---

## 2. Files changed (chỉ của tôi)

| File | Thay đổi |
|---|---|
| `infra/helm/agentos-api/values.yaml` | **(a)** `OMP_NUM_THREADS`/`MKL_NUM_THREADS` = `"1"` trong `env` + comment lý do/bằng chứng; **(b)** block **comment** 5 khoá ETL không-secret (IR-4); **(c)** comment `LLM_API_KEY_DECISION` trong `secrets:` (placeholder, không giá trị) |
| `infra/helm/agentos-worker/values.yaml` | cùng 2 khoá thread + comment trade-off batch |
| `infra/helm/agentos-api/values-local.yaml` | **(a)** 6 khoá tier `decision`; **(b)** `limits.memory` 2Gi → **3Gi**; **(c)** sửa comment host-ollama đã sai sự thật |
| `infra/helm/agentos-worker/values-local.yaml` | 6 khoá tier `decision` (giữ **sync** với api — chính file này yêu cầu sync) + sửa comment host-ollama |
| `infra/helm/agentos-{api,worker}/secret.yaml.example` | **tracked**: mẫu `LLM_API_KEY_<TIER>` (gồm `DECISION`) + (api) credential ETL nguồn — **toàn bộ comment/placeholder** |
| `infra/kind/llm-sim.yaml` | `namespace: agentos` ×2; lệnh `kind load --name agentos`, `--context kind-agentos`, chart `agentos-api` |
| `perf/k6/lib/config.js` | `BASE` → `https://agentos.test:8443/api`; `KB_USER_B` → `admin.platform`; ghi cách chạy k6 bằng `--config` (hosts map + insecure) |
| `services/infra/s3_client.py` | **mới** `get_s3_client_for(endpoint, access_key, secret_key, region="us-east-1")`; `get_s3_client()` **delegate** sang nó; `_PORTABLE_CHECKSUMS` dùng chung cho cả 3 factory (bỏ 2 bản sao `Config`) |
| `services/runtime/etl_v2/objects.py` | `build_source_client` gọi `get_s3_client_for` (xoá boto3 + `Config` riêng); vẫn **không** dùng `get_s3_client()` (đó là client của v3) |
| `services/runtime/ai/eval/kb_golden_run.py` | `_SELF_SIGNED_HOSTS` += `"agentos.test"` + comment vì sao |
| `scripts/perf/kb_load_local.py` | **xoá** `_allow_self_signed_for` (shim mutate frozenset) + sửa docstring: TLS không còn shim ở đây |
| `services/tests/test_kb_golden.py` | +2 assert (`agentos.test`, `agentos.test:8443`) trong test `tls_verify_*` đã có |
| `services/tests/test_s3_client_metrics.py` | +3 test: factory dùng đúng toạ độ/region/checksum, và **ETL delegate qua gateway** |

**GITIGNORED (không vào git, không in giá trị):** `infra/helm/agentos-{api,worker}/secret.yaml` — thêm `LLM_API_KEY_DECISION`, **copy từ `LLM_API_KEY_STANDARD`** bằng script (cùng endpoint marketplace nên cùng bearer; code đọc `LLM_API_KEY_<TIER>` và **không** fallback giữa các tier).
Verify không in secret: `present=True equals_standard=True nonempty=True`; `git status --porcelain | grep secret.yaml$` → **rỗng** (vẫn bị `.gitignore:71` loại).

**User realm — đã kiểm THẬT, không suy từ doc** (`POST /api/auth/login` qua ingress `--resolve agentos.test:8443:127.0.0.1`):
`finance.lead`/`demo` → **200**, roles `finance.tax_lead,finance.operator`, realm `agentos`; `admin.platform`/`demo` → **200**, role `platform.admin`.
`admin.platform` là user seed **duy nhất** có `chain=long_chau` (`realm-export.json`) ⇒ đúng cho `TENANT_B`, nên S5 mới là fairness **giữa 2 tenant**.
⚠️ README nói realm `agentos` "chưa có user mẫu" — **sai so với cụm đang chạy** (ghi nợ §7, không sửa README: ngoài phạm vi).

---

## 3. Vì sao chọn CHART ENV làm nguồn duy nhất cho thread pin (IR-1 yêu cầu ghi lý do)

Hai lựa chọn trong IR: chart env **hoặc** `torch.set_num_threads()` trong code. Chọn **chart env**:

1. **Đúng tầng.** OpenMP/MKL đọc biến môi trường lúc **load thư viện**; một lời gọi Python phải chạy **trước** import đầu tiên mới chắc ăn, và chỉ che `torch` (numpy/BLAS giữ pool riêng). Env phủ **mọi** runtime BLAS trong tiến trình.
2. **Config-not-code** (rules §4.1/§5.1): pod được cấp nhiều CPU hơn thì nâng ở overlay của nó, không rebuild image, không sửa code.
3. **Một nguồn** cho cả api + worker (worker import đúng code AI đó) — không có chỗ thứ hai để lệch.

Đặt trong `.Values.env` (không phải key riêng + dòng ConfigMap tường minh như `granian.workers`/`dbPool`): IR yêu cầu đúng "chart env", và thêm cơ chế thứ hai là vẽ vời (§13.1-6). Helm merge map theo key nên overlay `env` của `values-local`/`values-perf` **không** làm rơi 2 khoá này — đã verify bằng render dưới.

**Render verify (không deploy):**
```
helm template agentos-api infra/helm/agentos-api -f values.yaml -f values-local.yaml → OMP_NUM_THREADS: "1"  MKL_NUM_THREADS: "1"
                                                                                      LLM_{PROVIDER,BASE_URL,MODEL,EXTRA_BODY}_DECISION + LLM_DECISION_{ENABLED,TOP_LOGPROBS}
                                                                                      container `api`: limits {cpu "1", memory 3Gi} · requests {150m, 384Mi}
                                                                                      AGENTOS_DEV_AUTH: "0"   (§5.14-6 giữ nguyên)
helm template agentos-worker … -f values-local.yaml                               → OMP/MKL = "1" + LLM_DECISION_ENABLED "true" + LLM_MODEL_DECISION
helm template agentos-api infra/helm/agentos-api (base)                           → grep -c AGENTOS_ETL_ = 0   (đúng: khoá ETL để comment)
```

**Trade-off đã ghi vào chart (worker):** một activity batch muốn trải 1 matmul ra N core giờ chạy 1 thread; throughput đến từ `AGENTOS_WORKER_MAX_CONCURRENT_ACTIVITIES`. Môi trường batch-heavy nâng cả 2 khoá **kèm** `limits.cpu`, nếu không chỉ throttle lại. (Đây là **OQ-P2** của perf agent; brief giao tôi áp cho cả 2 chart nên tôi áp + ghi trade-off tại chỗ, không tự mở rộng sang quyết định capacity OQ-P1.)

**Memory 3Gi (IR-14) — sửa một fact sai trong IR:** IR-14 viết api "hiện 512Mi". **Không đúng**: `kubectl get deploy agentos-api -o jsonpath='{…containers[0].resources}'` → `{"limits":{"cpu":"1","memory":"2Gi"},"requests":{...,"memory":"384Mi"}}`. 512Mi là limit của **initContainer `migrate-db`**. OOMKill vẫn thật, chỉ là xảy ra ở ngưỡng **2Gi**: api load e5 (`intfloat/multilingual-e5-base`, ~1,1GB) **in-process**, nên `kubectl exec` chạy golden = bản e5 **thứ hai** trong cùng cgroup. 3Gi = đúng default đã commit ở `values.yaml` (overlay local trước đây *hạ* xuống 2Gi). `requests` giữ 384Mi ⇒ **không** reserve thêm RAM của Docker VM.

---

## 4. Test — số thật + chứng minh RED-khi-gỡ

```
AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos_test (AGENTOS_DB_URL cùng giá trị)
pytest test_s3_client_metrics · test_kb_golden · test_etl_v2_migration · test_etl_v2_plan
       · test_kb_release_check · test_kb_load_test   -n 2
→ 10:58  166 passed, exit 0
→ 11:06  165 passed, 1 failed  ← test_etl_v2_migration::test_dry_run_validates_without_writing
          nguyên nhân = migration của agent khác landing lúc 11:00–11:02 (§6), KHÔNG phải diff của tôi
```

Test mới (5 assert / 3 test), **chứng minh RED khi gỡ bản sửa** (chạy thật, không suy đoán):
- IR-3: đặt lại frozenset về giá trị cũ ⇒ `tls_verify_for("https://agentos.test:8443/api")` = **True** ⇒ assert mới fail.
- IR-2: thay `build_source_client` bằng bản boto3 cũ ⇒ spy gateway nhận **0** lần gọi ⇒ test delegate fail.

Lệnh exit gate khác:
- `helm lint` **6 cấu hình**: api(base), api+local, api+local+perf, worker(base), worker+local, worker+perf → **0 chart(s) failed** cả 6.
- `node --check perf/k6/lib/config.js` → OK.
- `ruff check` 6 file python đã sửa → **All checks passed!**
- `kubectl --context kind-agentos apply --dry-run=client -f infra/kind/llm-sim.yaml` → `deployment.apps/llm-sim configured (dry run)` + `service/llm-sim unchanged (dry run)` (client-side, **không** mutate).
- `scripts/lint-guardrails.sh` (whole-repo): **6 BLOCK đều của agent khác** (`intent_golden_generate.py`, `intent/{labels,metrics,schema_ddl}.py`, `test_intent_plan.py` — legacy-name gate bắt chữ "agent"). File của tôi: **0 BLOCK**, 1 WARNING `except Exception` tại `s3_client.py:46` — **có sẵn** trong metering proxy (re-raise ngay sau khi đếm), `git diff | grep '^+.*except'` → **rỗng** (tôi không thêm except nào).
- `scripts/secret-scan.sh` trên 14 file tracked đã sửa → **BLOCK=0 WARN=0 INFO=8 CLEAN**.

**KHÔNG deploy** (đúng yêu cầu). ⚠️ **Cho stage E2E:** values/overlay chỉ có hiệu lực khi `./scripts/deploy-fast.sh --helm api worker` — đường **mặc định** của `deploy-fast.sh` **không** pick up `values*.yaml` (rules §5.4). Và theo bẫy bff agent ghi lại: `--helm` một mình có thể báo "upgrade in 0s" mà pod vẫn chạy image cũ ⇒ chạy thêm `./scripts/deploy-fast.sh api worker` để rollout.

---

## 5. Phân định credential (secrets-architecture §10 / rules §9)

| Khoá | Nơi ở | Lý do |
|---|---|---|
| `LLM_{PROVIDER,BASE_URL,MODEL,EXTRA_BODY}_DECISION`, `LLM_DECISION_{ENABLED,TOP_LOGPROBS}` | ConfigMap (`values-local.yaml`) | không phải secret; `base_url` **không có default trong code** cho tier này ⇒ để cạnh nhau, mis-deploy fail loud |
| `LLM_API_KEY_DECISION` | Secret (gitignored `secret.yaml`); tracked chỉ có **comment placeholder** | bearer ⇒ không bao giờ vào ConfigMap |
| `AGENTOS_ETL_SOURCE_S3_{ENDPOINT,BUCKET,REGION}`, `AGENTOS_ETL_{RUN_WINDOW_DAYS,REPORT_DIR}` | ConfigMap — **để comment** | ETL là job cutover, không phải tính năng steady-state; ETL coi endpoint non-empty là "đã cấu hình" ⇒ placeholder sẽ làm bước copy artifact **thử copy thật** thay vì báo `skipped` tường minh |
| `AGENTOS_ETL_SOURCE_DB_URL`, `AGENTOS_ETL_SOURCE_S3_{ACCESS,SECRET}_KEY` | Secret — comment trong `secret.yaml.example` | credential **của hệ v2**; chỉ bật trong cửa sổ migrate rồi bỏ ra |

Tên khoá lấy **đúng** từ `services/runtime/etl_v2/config.py::ENV_*` (grep xác nhận, không bịa). Decision-tier env lấy đúng từ `services/api/config_llm.py::get_decision_tier_config` + `get_llm_tier_config`.
Endpoint/model tier `decision` = `https://mkp-api.fptcloud.com/v1` + `gemma-4-26B-A4B-it` — chính endpoint intent agent **đã verify trả logprobs** (`token='C' bytes=[67]`, 20 ứng viên, handoff intent §4.4). `TOP_LOGPROBS=20` = trần code clamp (`_DECISION_TOP_LOGPROBS_MAX`).

---

## 6. ⛔ BLOCKER liên-agent (không phải của tôi — cần chủ sở hữu xử trước khi đóng Wave 1)

**`services/tests/test_etl_v2_migration.py::test_dry_run_validates_without_writing` ĐỎ.**

Chuỗi nhân quả (đã kiểm, không suy đoán):
1. `services/runtime/migrations/etl_bookkeeping.py` **mới xuất hiện 11:00**, đăng ký vào `migrations/__init__.py` **11:02** (`git status` → `??`/`M`) — đây là **ETL INTEGRATION REQUEST #1** được agent `integ-core`/`schema` áp.
2. Chạy **chỉ** `python -m services.runtime.migrate` trên một DB trắng (không ETL, không file nào của tôi): `etl_id_map=True`, `etl_watermark=True` → **migration tự tạo bảng**. (DB probe đã drop sau khi đo.)
3. Test đó assert `to_regclass('etl_id_map') IS NULL` sau dry-run ⇒ **không thể đúng nữa**, vì bảng có **trước** khi ETL chạy.
4. Mốc thời gian: 10:58 **166 passed** với toàn bộ diff python của tôi đã tại chỗ; 11:06 đỏ. Sau 10:58 tôi chỉ sửa helm/k6/comment (không có python).

**Fix đề xuất (giữ nguyên ý định test, KHÔNG nới):** đổi assert "bảng không tồn tại" thành "bảng **rỗng**":
```python
assert conn.execute("SELECT count(*) FROM etl_id_map").fetchone()[0] == 0
assert conn.execute("SELECT count(*) FROM etl_watermark").fetchone()[0] == 0
```
Đúng vì `job.py:101` (`ensure_tables`) và `job.py:124` (ghi id-map) đều nằm sau `if not dry_run:` ⇒ dry-run vẫn phải ghi **0 dòng**. Cách này test tiếp tục bắt được "dry-run lỡ ghi", thay vì chỉ bỏ assert.
**Chủ sở hữu:** agent `etl` (file test) hoặc `integ-core` (người áp migration). **Tôi KHÔNG sửa** — `services/tests/test_etl_v2_*.py` ngoài ranh giới file của tôi (brief §Ranh giới).

---

## 7. Nợ phát hiện (orchestrator ghi `docs/techdebt/TECHDEBT.md` §10)

| Sev | Area | Mô tả | Fix đề xuất |
|---|---|---|---|
| P2 | test | `test_etl_v2_migration::test_dry_run_validates_without_writing` đỏ sau khi migration `etl_bookkeeping` landing | §6 (assert 0 dòng thay vì bảng-không-tồn-tại) |
| P2 | infra | `infra/kind/host-ollama.yaml` **vẫn** `namespace: ho-agentops` (TD-0421) — ngoài phạm vi (IR-4 chỉ nêu `llm-sim.yaml`); hiện vô hại vì mọi tier trỏ FPT Cloud | đổi namespace khi nào cần ollama local; tôi đã sửa comment ở 2 overlay cho khỏi gây hiểu sai |
| P2 | test | `kb_golden_run.DEFAULT_BASE` **vẫn** `https://agentops.test/api` (tên v2). Chạy runner **không** `--base-url` trên máy có `/etc/hosts` v2 ⇒ bắn traffic eval vào **cụm v2** | đổi default sang `https://agentos.test:8443/api` + sửa `test_kb_release_check.LOCAL_BASE`; **không** làm ở đây vì ngoài IR-3 và chạm test của module khác |
| P3 | docs | README nói realm `agentos` "chưa có user mẫu"; thực tế `finance.lead`/`admin.platform` login 200 (đã kiểm) | sửa README khi có agent sở hữu docs |
| P3 | infra | `OMP_NUM_THREADS=1` cũng xuống pod `agentos-worker-browser` (dùng chung ConfigMap). Vô hại (Chromium/playwright không dùng OpenMP) nhưng là tác dụng phụ không chủ ý | nếu sau này pool cần khác, tách env riêng cho browser deployment |

---

## 8. IR NGOÀI phạm vi — cố ý KHÔNG áp (nêu rõ chủ sở hữu)

| IR | Vì sao không áp |
|---|---|
| bff **IR-6** (`infra/docker/ui-v2-nginx.conf` thêm `location /bff/`) | **không** phải helm/env: cần thêm placeholder upstream + sửa `infra/docker/ui-entrypoint.sh` + giá trị chart — mà `ui-entrypoint.sh` cũng là đích của bff **IR-1** (`bffBase`) ⇒ ghép chung một chủ sở hữu FE/E2E để tránh write-conflict. Không chặn production (ingress đã route `/bff`), chỉ chặn lane Playwright **port-forward** — và lane đó nên chuyển sang `PLAYWRIGHT_BASE_URL=https://agentos.test:8443` + `--host-resolver-rules` (chính bff agent khuyến nghị) |
| bff **IR-4/IR-5** (ingress Keycloak + redirect URI client `agentos-web`) | **là quyết định**, không phải việc cơ học: phải chọn host/path công khai cho Keycloak rồi đổi `AGENTOS_KEYCLOAK_ISSUER` — đổi sai = **401 mọi endpoint** (đã có tiền lệ TD-0426), và mở thêm một bề mặt network-exposed ⇒ cần B/Approver. Phạm vi của tôi tường minh là "không cần quyết định B" |
| metrics **IR#1** (`app.py` register collector), **IR#2** (DDL `intent_event`) | `integ-core` / `schema` |
| metrics **IR#3** (dòng "Done = số đo" trong §Tasks của spec) | spec do B/docs sở hữu |
| metrics **IR#4** (provisioning dashboard) | **đã thoả, không cần sửa gì**: `infra/grafana/dashboards/product-funnel.json` (uid `agentos-product-funnel`, 7 panel) đã nằm cạnh 6 dashboard cùng thư mục; file provisioning **duy nhất** liệt kê tường minh (`infra/observability/install-kube-prometheus-stack.sh`) trỏ vào **thư mục khác** (`infra/observability/dashboards/slo-overview.json`) ⇒ thêm vào đó sẽ là tự ý đổi hành vi installer |
| etl **IR-1** (migration bookkeeping) | `schema`/`integ-core` — **đã landing** (và kéo theo §6) |
| etl **IR-3** (archetype `governance` thiếu trong seed v3) | **cần B chốt** (seed thêm type vs duyệt mapping) — etl OQ#1 |
| perf **IR-2** (bỏ embedding khỏi đường request), **IR-6** (metrics-server cho HPA), **OQ-P1** (mốc 15 rps/pod) | thiết kế/capacity ⇒ B + agent AI; không phải việc hạ tầng cơ học |
| intent **IR-13** phần "mirror vào `env.ci`" | `env.ci` nằm ở **repo DevOps GitOps** `ci-configuration/bo/<service>.git`, không ở repo này (rules §5.10). Khoá cần mirror: `LLM_{PROVIDER,BASE_URL,MODEL,API_KEY}_DECISION`, `LLM_DECISION_ENABLED=true`, `LLM_DECISION_TOP_LOGPROBS=20`, `LLM_EXTRA_BODY_DECISION={"reasoning_effort":"none"}` cho **cả** `api` và `worker` |

---

## 9. Drift check (§13.4)

- `git diff --stat` trên 12 file tracked của tôi: **337 insert / 52 delete**, mọi hunk trace về đúng 1 IR trong bảng §1.
- `infra/helm/agentos-api/{templates/configmap.yaml, values-perf.yaml}` cũng đang `M` — **của perf agent (T-39 granian)**, đã dirty **trước** khi tôi bắt đầu (`git status` lúc mở phiên); tôi **không** sửa 2 file đó. Trong `values.yaml` hunk `@@ -201,10 +242,35 @@ recording:` (granian) và trong `values-local.yaml` block `granian: workers: 1` cũng là của perf agent — tôi không revert, không claim.
- `scripts/perf/` và `services/runtime/etl_v2/` là thư mục **untracked** của perf/etl agent; tôi sửa 1 file trong mỗi thư mục đúng theo IR của chính họ (`git diff` không hiện vì untracked).
- Không thêm cờ/tham số/endpoint/trang nào ngoài IR. Không sửa `app.py`/`permissions.py`/`migrations/**`/`contracts/**`.
- Không commit, không push, không deploy, không chạm cụm v2.
