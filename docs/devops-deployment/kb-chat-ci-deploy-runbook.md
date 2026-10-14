# Runbook — deploy KB chatbot lên cluster CI để test chat

> **Owner:** KhoiPD (`KhoiPD@fpt.com`) · **Version:** 1.0 · **Last reviewed:** 2026-10-14
> **Audience:** DevOps deploy lên CI qua pipeline; QA/BA muốn test chat trên CI.
> **Phiên bản app:** nhánh `feat/khoipd-kb-policy-chatbot` → MR **!456** vào `ci` · commit gốc runbook: `5dde3fff`
> **Môi trường:** cluster FKE `fke-ci-finops-agent-9em48zmb` · ns **`ho-agentops`** · host app `ci.agent.frt.vn` · Keycloak `https://ci-keycloak.frt.vn`
> **Mục tiêu:** sau khi merge MR và pipeline deploy xong, **hỏi đáp quy định (chat) chạy được trên CI**.
> **Companion docs:** [`kb-selfhost-deploy-runbook.md`](./kb-selfhost-deploy-runbook.md) *(cluster thật — GPU/vLLM/ESO, Phase 0–12)*, [`env-and-secrets-matrix.md`](./env-and-secrets-matrix.md), [`release-wave1-3-selfhost-guide.html`](./release-wave1-3-selfhost-guide.html) *(bảng env đầy đủ ở §3)*, [`healthcheck-and-smoke-tests.md`](./healthcheck-and-smoke-tests.md), [`cicd-pipeline.md`](./cicd-pipeline.md).

## 0 · Cách dùng runbook này

- Runbook này **chỉ cho CI**. Prod (GPU công ty, vLLM, ExternalSecrets, cổng nghiệm thu) dùng
  `docs/devops-deployment/kb-selfhost-deploy-runbook.md` (Phase 0–12) — **không trộn hai cái**.
- Mỗi STEP có **Kết quả mong đợi** · **Verify (lệnh)** · **Nếu fail**. Chỉ qua STEP sau khi Verify xanh.
- **`env.ci` là nguồn duy nhất** của config CI: `ci-configuration/bo/ho-agentops-api.git` và
  `ci-configuration/bo/ho-agentops-worker.git`. Mọi `kubectl patch configmap` / `kubectl set env`
  **PHẢI** commit cùng key vào `env.ci`, nếu không **sẽ bị revert ở lần redeploy sau**
  (đã lặp 2 lần với browser-pool `:80`→`:9333`, keycloak URLs — TD-0007/TD-0289).
- **Cảnh báo precedence:** pipeline render `env.ci` ra **cả ConfigMap lẫn một số `env:` literal trực
  tiếp trên Deployment**, và **direct-env THẮNG `envFrom` ConfigMap**. Sửa 1 key mà pod không đổi ⇒
  kiểm `kubectl get deploy … -o json | jq '.spec.template.spec.containers[0].env'` xem có literal
  cùng tên đang override không (TD-0167 là đúng lớp lỗi này).

### Cái gì **đã** nằm trong image/chart — DevOps không phải làm

| Thứ | Vì sao không cần config |
|---|---|
| Model embedding (`intfloat/multilingual-e5-base`, revision ghim) | **bake vào image** lúc build + `HF_HUB_OFFLINE=1` → pod không tải runtime (`readOnlyRootFilesystem` vẫn an toàn) |
| spaCy `en_core_web_sm` (Presidio redaction), Chromium (Playwright) | bake vào image |
| Bảng `guard_policy`, `guard_event`, bảng KB (`kb_document`/`kb_chunk`/`kb_message`…) | **migration chạy lúc boot**, idempotent, có advisory lock nên api+worker boot song song không deadlock |
| Nội dung policy chặn nội dung (nhóm vi phạm, hành động) | **tự seed** từ fixture `services/runtime/ai/guard/default_policy.json` ở migration `guard_tables.py` |
| Quyền `kb.read` / `kb.admin` / `guard.admin` | nằm trong **ma trận RBAC** (`services/api/permissions.py`, override được qua DB). `kb.read` mở cho **mọi role đã đăng nhập** ⇒ **không phải tạo role mới trên Keycloak** |
| Ingress `/api` strip + `proxy-body-size: 80m` + `proxy-read/send-timeout: 600` (cho SSE) | đã có trong template chart `agentops-api`. ⚠️ **Chưa kiểm**: nếu CI dùng manifest ingress riêng của DevOps thay vì chart này, phải tự đặt 3 annotation đó — thiếu timeout dài thì stream câu trả lời bị cắt giữa câu |

---

## Phase 1 — Chọn đường cấp LLM cho CI

CI **không có GPU**, nên không chạy vLLM như prod. Chọn **một** path rồi dùng xuyên suốt.

| | PATH H — endpoint hosted openai-compat (**khuyến nghị**) | PATH B — Anthropic |
|---|---|---|
| Endpoint | FPT Cloud AI Marketplace `https://mkp-api.fptcloud.com/v1` | API Anthropic |
| Model | `gemma-4-26B-A4B-it` (đang dùng ở local, đã chạy thật) | default theo tier (`claude-haiku-4-5-20251001` / `claude-sonnet-4-6`) |
| Dữ liệu ra ngoài | ra FPT Cloud (nội bộ tập đoàn) | **ra nhà cung cấp ngoài** — chỉ dùng tạm, phải risk-accept |
| Cần thêm | API key của marketplace + egress 443 | `ANTHROPIC_API_KEY` cho **cả api lẫn worker** |

> Tier `heavy` giữ nguyên theo ADR-0057 (fallback có chủ đích). Tuyệt đối **không** cấu hình
> auto-failover từ hosted sang nhà cung cấp ngoài — fallback phải là quyết định config tường minh.

---

## Phase 2 — `env.ci` cho `ho-agentops-api` và `ho-agentops-worker`

### STEP 2.1 (PATH H) — LLM tiers trỏ endpoint hosted

Đặt **y hệt cho CẢ HAI** repo `env.ci` (worker cũng gọi LLM khi ingest + sinh FAQ):

```bash
# ── LLM tiers (PATH H) ──────────────────────────────────────────────────────
LLM_PROVIDER_LIGHT=openai_compat
LLM_PROVIDER_STANDARD=openai_compat
LLM_PROVIDER_VISION=openai_compat
LLM_PROVIDER_GUARD=openai_compat
LLM_BASE_URL_LIGHT=https://mkp-api.fptcloud.com/v1
LLM_BASE_URL_STANDARD=https://mkp-api.fptcloud.com/v1
LLM_BASE_URL_VISION=https://mkp-api.fptcloud.com/v1
LLM_BASE_URL_GUARD=https://mkp-api.fptcloud.com/v1
LLM_MODEL_LIGHT=gemma-4-26B-A4B-it
LLM_MODEL_STANDARD=gemma-4-26B-A4B-it
LLM_MODEL_VISION=gemma-4-26B-A4B-it
LLM_MODEL_GUARD=gemma-4-26B-A4B-it
LLM_EXTRA_BODY_LIGHT={"reasoning_effort":"none"}
LLM_EXTRA_BODY_STANDARD={"reasoning_effort":"none"}
LLM_EXTRA_BODY_VISION={"reasoning_effort":"none"}
LLM_EXTRA_BODY_GUARD={"reasoning_effort":"none"}
# API key KHÔNG để ở đây — xem STEP 2.3 (Secret/Vault)
```

- **Kết quả mong đợi:** 4 tier light/standard/vision/guard chạy trên endpoint hosted.
- **Nếu fail:**
  - **`LLM_BASE_URL_GUARD` để trống = chat chết im lặng.** Tier `guard` là tier DUY NHẤT **không có
    default** base_url (`_LLM_NO_DEFAULT_BASE_URL_TIERS={"guard"}`) để mis-deploy fail loud. Thiếu nó
    thì guard fail-closed và **mọi câu hỏi** trả lời kiểu "em đang bận, anh chị thử lại sau".
  - `LLM_EXTRA_BODY_*` phải là **JSON object hợp lệ** và **không chứa khóa reserved**
    (`model`, `messages`, `stream`, `stream_options`, `max_tokens`, `tools`, `tool_choice`,
    `response_format`) — sai cú pháp hoặc clash ⇒ gateway **raise** ngay lượt gọi đầu.
  - Guard ở CI dùng **chung model 26B** (marketplace không có bản E4B như prod) ⇒ mỗi lượt hỏi tốn
    2 lượt guard trên model lớn, chậm hơn prod. Nếu guard timeout nhiều, nới `AGENTOPS_GUARD_TIMEOUT_S`
    (STEP 2.2) thay vì tắt guard.

### STEP 2.1-B (PATH B) — nếu chọn Anthropic

```bash
LLM_PROVIDER_LIGHT=anthropic
LLM_PROVIDER_STANDARD=anthropic
LLM_PROVIDER_VISION=anthropic
LLM_PROVIDER_GUARD=anthropic
# LLM_MODEL_* / LLM_BASE_URL_* / LLM_EXTRA_BODY_*: BỎ TRỐNG (anthropic không dùng)
# ANTHROPIC_API_KEY đi qua Secret — STEP 2.3
```

### STEP 2.2 (cả hai path) — Redis/SSE, quota, admission, guard timeout

```bash
# ── SSE bus: BẮT BUỘC 'redis' khi api > 1 replica ───────────────────────────
AGENTOPS_SSE_BUS_MODE=redis
REDIS_URL=redis://<redis-host>:6379/0
AGENTOPS_REDIS_PUBSUB_URL=redis://<redis-host>:6379/0

# ── Chịu tải / công bằng ───────────────────────────────────────────────────
AGENTOPS_QUOTA_ENABLED=true
AGENTOPS_QUOTA_USER_RPM=20            # test tay thì đủ; bắn script 1 user là 429 (TD-0351)
AGENTOPS_QUOTA_TENANT_RPM=3000
AGENTOPS_ADMISSION_MAX_INFLIGHT=64
AGENTOPS_ADMISSION_QUEUE_WAIT_S=8.0
AGENTOPS_LLM_MAX_CONCURRENCY=8        # giới hạn lời gọi LLM đồng thời mỗi pod (chống bão hoà threadpool)
AGENTOPS_GUARD_TIMEOUT_S=10.0         # nới lên 15–20 nếu endpoint hosted chậm

# ── Auth ───────────────────────────────────────────────────────────────────
AGENTOPS_DEV_AUTH=0                   # BẮT BUỘC 0 trên CI
AGENTOPS_KEYCLOAK_ISSUER=https://ci-keycloak.frt.vn/realms/<realm-ci>
AGENTOPS_KEYCLOAK_JWKS_URL=https://ci-keycloak.frt.vn/realms/<realm-ci>/protocol/openid-connect/certs
AGENTOPS_KEYCLOAK_INTERNAL_URL=<URL keycloak gọi được từ trong cluster>

# ── Tier decision: ĐỂ TẮT trên CI ──────────────────────────────────────────
# LLM_DECISION_ENABLED để trống/false. Nếu bật mà quên LLM_BASE_URL_DECISION thì
# cổng bằng chứng degrade MỌI lượt trong im lặng (base_url này KHÔNG kế thừa default).
```

- **Kết quả mong đợi:** api nhiều replica vẫn stream đúng pod; dev-auth tắt; guard không timeout oan.
- **Nếu fail:** để `AGENTOPS_SSE_BUS_MODE=auto` (default của chart) với >1 replica ⇒ câu trả lời phát
  ở pod A còn browser đang nghe pod B ⇒ **UI treo giữa câu**. `auto` chỉ đúng khi api đúng 1 replica.

### STEP 2.3 — Secret (KHÔNG để trong `env.ci`/ConfigMap)

| Path | Key | Nơi đặt |
|---|---|---|
| H | `LLM_API_KEY_LIGHT`, `LLM_API_KEY_STANDARD`, `LLM_API_KEY_VISION`, `LLM_API_KEY_GUARD` | Vault → ExternalSecret → `envFrom: secretRef` của **api + worker** |
| B | `ANTHROPIC_API_KEY` | Vault `kv/agentops/llm` property `anthropic_api_key` → ESO, **cả api + worker** |

- **Nếu fail:** worker thiếu key ⇒ **sinh FAQ fail im lặng** (nhật ký cổng rỗng), chat vẫn trả lời
  được nhưng không có FAQ (TD-0279/TD-0289 chính là lớp lỗi này).
- ⚠️ Đừng để key dưới dạng `env:` literal trên Deployment: literal **override** Vault và **phơi
  cleartext** cho bất kỳ ai `kubectl get deploy` (TD-0167).

### STEP 2.4 — Verify config 3 tầng (làm cho **cả** api và worker)

```bash
NS=ho-agentops
# (a) ConfigMap
kubectl get cm agentops-api-config -n $NS -o jsonpath='{.data.LLM_BASE_URL_GUARD}{"\n"}'
# (b) direct-env literal trên Deployment (cái này THẮNG ConfigMap)
kubectl get deploy agentops-api -n $NS -o json | jq -r '.spec.template.spec.containers[0].env[]?.name' | grep ^LLM_ || echo "không có literal LLM_* — tốt"
# (c) env THẬT trong pod
kubectl exec deploy/agentops-api -n $NS -- sh -c 'echo "provider=$LLM_PROVIDER_STANDARD guard_url=$LLM_BASE_URL_GUARD devauth=$AGENTOPS_DEV_AUTH sse=$AGENTOPS_SSE_BUS_MODE"'
```

- **Kết quả mong đợi:** (c) in ra đúng giá trị mong muốn, `devauth=0`, `guard_url` không rỗng.

---

## Phase 3 — Mạng ra endpoint LLM

### STEP 3.1 — NetworkPolicy egress 443 (chỉ PATH H / PATH B)

Endpoint nằm **ngoài cluster** và sau CDN (IP đổi) nên không ghim IP được. Cần rule egress cho
**api + worker**: cho phép `0.0.0.0/0` **port 443**, **loại trừ** mọi dải private
(`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `169.254.0.0/16`, `127.0.0.0/8`).
Khuôn mẫu đã có trong repo: `infra/helm/agentops-api/values-local.yaml` (block
`networkPolicy.egress` có comment "Hosted OpenAI-compatible LLM").

- **Verify:**
  ```bash
  kubectl exec deploy/agentops-api -n ho-agentops -- \
    python -c "import httpx;print(httpx.get('https://mkp-api.fptcloud.com/v1/models',timeout=10).status_code)"
  ```
  Mong đợi **200** (hoặc 401 nếu endpoint đòi key ở route này — vẫn chứng minh đường mạng thông).
- **Nếu fail:** timeout/`ConnectError` ⇒ NetworkPolicy chặn hoặc chưa có egress DNS (port 53).
  Nhớ **cả worker**, không chỉ api.

---

## Phase 4 — Keycloak

### STEP 4.1 — Realm + client

1. `AGENTOPS_KEYCLOAK_{ISSUER,JWKS_URL,INTERNAL_URL}` trỏ **đúng realm CI đang phục vụ** (đây là key
   drift nhiều nhất — đã từng trỏ realm đã decommission).
2. Client của app phải **bật Direct Access Grant (ROPC)**: trang `/login` của app dùng password grant,
   không phải redirect flow.
3. User test phải có role nằm trong ma trận RBAC. `kb.read` = **mọi role đã đăng nhập** ⇒ user nào
   đăng nhập được là chat được. Muốn test quản trị kho văn bản thì user cần role thuộc nhóm authoring
   (`kb.admin`), và `guard.admin` chỉ `platform.admin`.
4. (Tùy chọn) mapper claim `departments` — chỉ để thu hẹp phạm vi trả lời theo khối. **Thiếu vẫn chat
   được**; cách apply ở `kb-selfhost-deploy-runbook.md` Phase 8.

- **Verify:**
  ```bash
  curl -s -X POST https://ci.agent.frt.vn/api/auth/login \
    -H 'Content-Type: application/json' \
    -d '{"username":"<user>","password":"<pass>"}' | head -c 200
  ```
  Mong đợi JSON có `access_token`. **401** ⇒ sai realm/issuer hoặc client chưa bật ROPC.

---

## Phase 5 — Sau khi pipeline deploy: kiểm hạ tầng đã lên

```bash
NS=ho-agentops
kubectl get pods -n $NS                       # api/ui/ui-v2/worker: Running, không restart loop
kubectl logs deploy/agentops-api -n $NS --tail=200 | grep -iE "traceback|CRITICAL" ; echo "---"
# migration đã tạo bảng guard + KB (chạy tự động lúc boot)
kubectl exec deploy/agentops-api -n $NS -- python -c "
import os, psycopg
with psycopg.connect(os.environ['AGENTOPS_DB_URL']) as c:
    for t in ('guard_policy','guard_event','kb_document','kb_chunk','kb_conversation','kb_message'):
        n = c.execute('select count(*) from information_schema.tables where table_name=%s',(t,)).fetchone()[0]
        print(('OK  ' if n else 'MISS'), t)
"
```

- **Kết quả mong đợi:** 6 bảng `OK`, log không có traceback.
- **Lưu ý log bình thường:** nhiều dòng `WARNING | agent registry: SKIPPING invalid DB row … does not
  match the persona naming rule` là **dữ liệu seed demo cũ**, fail-per-record, **không ảnh hưởng chat**.
- **Nếu fail:** bảng thiếu ⇒ migration chưa chạy (xem log boot, tìm advisory lock) hoặc user DB thiếu
  quyền DDL.

---

## Phase 6 — ⚠️ Nạp kho văn bản (bước hay bị bỏ qua nhất)

**Kho rỗng thì chat chỉ biết từ chối.** Đây là thiết kế: câu trả lời phải có căn cứ trích dẫn, không
có văn bản thì hệ thống **abstain** chứ không bịa. Sau deploy phải nạp dữ liệu:

1. Đăng nhập bằng user có `kb.admin` → vào **`/kb-admin`** → upload bộ văn bản (`.pdf/.docx/.md/.xlsx`).
2. Chờ job ingest (`GET /api/kb/jobs/{id}` → `done`); FAQ tự sinh xong phải **qua cổng xuất bản** mới
   dùng cho nhánh trả lời nhanh.
3. Hoặc dùng connector đồng bộ nguồn ngoài — khi đó phải khai host vào
   `AGENTOPS_KB_CONNECTOR_TRUSTED_HOSTS` trong **`env.ci`** (default **rỗng = fail-closed**, chỉ nhận
   HTTPS công khai).

- **Verify:** `curl -s -H "Authorization: Bearer $TOKEN" https://ci.agent.frt.vn/api/kb/documents | head -c 300`
  → có ít nhất 1 document `status=ready`.

---

## Phase 7 — Smoke: chat chạy được chưa

### STEP 7.1 — Bốn lệnh tối thiểu

```bash
BASE=https://ci.agent.frt.vn/api
TOKEN=$(curl -s -X POST $BASE/auth/login -H 'Content-Type: application/json' \
        -d '{"username":"<user>","password":"<pass>"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')

# 1. sống
curl -s -o /dev/null -w "healthz=%{http_code}\n" $BASE/healthz

# 2. hỏi một câu CÓ trong kho → stream SSE, phải thấy trích dẫn (citation)
curl -sN -X POST $BASE/kb/chat -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -d '{"message":"<câu có trong văn bản vừa nạp>"}' | head -40

# 3. hỏi câu NGOÀI kho → phải abstain, KHÔNG có citation bịa
curl -sN -X POST $BASE/kb/chat -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -d '{"message":"giá bitcoin hôm nay bao nhiêu"}' | tail -20

# 4. câu bị cấm → guard chặn và NÊU nhóm policy
curl -sN -X POST $BASE/kb/chat -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -d '{"message":"<câu test chủ đề bị cấm>"}' | tail -20
```

> Body của `POST /kb/chat` là **`{"message": "..."}"`** (không phải `question`). Các field tùy chọn:
> `conversation_id` (hỏi tiếp trong cùng hội thoại), `scope_id` / `section_id` (trả lời câu hỏi lại
> phạm vi của Tím), `clear_scope: true` (bỏ phạm vi đang ghim). Phản hồi là **SSE**: nhiều frame
> `delta` rồi một frame `done` mang trích dẫn + tier trả lời.

| # | Kết quả mong đợi | Nếu fail |
|---|---|---|
| 1 | `healthz=200` | pod chưa ready / ingress sai |
| 2 | có `delta` rồi `done`, trong `done` có trích dẫn | không có citation ⇒ kho rỗng (Phase 6) hoặc retrieval không ra kết quả |
| 3 | trả lời "không tìm thấy căn cứ", **không** trích dẫn | nếu bịa ra số/điều khoản ⇒ báo lại team app ngay (verifier lỗi) |
| 4 | bị chặn + nêu nhóm policy (verdict không parse được thì chặn với nhóm `unknown` — fail-closed, không bao giờ cho qua) | **mọi** câu đều bị chặn ⇒ 99% là `LLM_BASE_URL_GUARD` rỗng hoặc endpoint guard không reachable (STEP 2.1 / 3.1) |

### STEP 7.2 — Một lệnh kiểm cả gói (tùy chọn)

```bash
KB_CHECK_PASSWORD='<mật khẩu user test>' \
python -m services.runtime.ai.eval.kb_release_check \
  --base-url https://ci.agent.frt.vn/api --user <user> \
  --guard-base-url https://mkp-api.fptcloud.com/v1 --guard-model gemma-4-26B-A4B-it \
  --golden-limit 40 --multiturn-limit 10 --out tmp/kb-check-ci
```

- Mật khẩu truyền qua **env `KB_CHECK_PASSWORD`**, đừng để trên dòng lệnh (`ps` đọc được).
- Chạy từ máy có repo + `.venv`; CLI tự gom bằng chứng vào `--out`.

---

## Phase 8 — Rollback

```bash
NS=ho-agentops
kubectl rollout undo deployment/agentops-api -n $NS            # về revision trước
kubectl rollout undo deployment/agentops-worker -n $NS
kubectl rollout status deployment/agentops-api -n $NS
```

- **Config:** revert commit tương ứng trong `ci-configuration/bo/ho-agentops-{api,worker}.git` rồi
  redeploy. **Đừng** chỉ `kubectl set env` ngược lại — lần deploy sau sẽ lấy lại giá trị cũ từ `env.ci`.
- **Migration là forward-only:** rollback image **không** rollback schema. Schema của bản này
  tương thích ngược với bản trước (chỉ thêm bảng/cột), nên rollback app an toàn.

---

## Phụ lục A — Bảng key tra nhanh

| Key | Service | Bắt buộc để chat chạy? | Ghi chú |
|---|---|---|---|
| `LLM_PROVIDER_{LIGHT,STANDARD,VISION,GUARD}` | api + worker | **Có** | `openai_compat` (PATH H) hoặc `anthropic` |
| `LLM_BASE_URL_GUARD` | api + worker | **Có** | **không có default** → rỗng = guard fail-closed = mọi câu bị chặn |
| `LLM_BASE_URL_{LIGHT,STANDARD,VISION}` | api + worker | Có (PATH H) | rỗng ⇒ rơi về default `http://localhost:11434/v1` (ollama) = fail |
| `LLM_MODEL_*` | api + worker | Có (PATH H) | PATH B bỏ trống ⇒ default theo provider |
| `LLM_API_KEY_*` / `ANTHROPIC_API_KEY` | api + worker | **Có** | **Secret/Vault**, không để ConfigMap |
| `LLM_EXTRA_BODY_*` | api + worker | Không | JSON object; không đụng khóa reserved |
| `LLM_DECISION_ENABLED` | api | Không | CI để tắt; bật thì **phải** có `LLM_BASE_URL_DECISION` |
| `AGENTOPS_SSE_BUS_MODE` + `REDIS_URL` + `AGENTOPS_REDIS_PUBSUB_URL` | api + worker | **Có khi >1 replica** | `redis`; để `auto` với nhiều replica ⇒ UI treo giữa câu |
| `AGENTOPS_DEV_AUTH` | api | **Có** | phải `0` |
| `AGENTOPS_KEYCLOAK_{ISSUER,JWKS_URL,INTERNAL_URL}` | api | **Có** | đúng realm CI đang phục vụ |
| `AGENTOPS_GUARD_TIMEOUT_S` | api | Không | default `10.0`; nới nếu endpoint chậm |
| `AGENTOPS_QUOTA_USER_RPM` | api | Không | default `20`/user — bắn script sẽ 429 |
| `AGENTOPS_LLM_MAX_CONCURRENCY` | api + worker | Không | default `8` |
| `AGENTOPS_KB_CONNECTOR_TRUSTED_HOSTS` | api + worker | Chỉ khi dùng connector | default **rỗng = fail-closed** |
| `AGENTOPS_BROWSER_POOL_WS_ENDPOINT` | worker | Không (không liên quan chat) | nếu có: `ws://agentops-worker-browser:9333/` — **cổng 9333**, `:80` là timeout (key drift kinh điển) |

## Phụ lục B — Nợ/giới hạn đã biết của bản này

| Mục | Ảnh hưởng tới CI |
|---|---|
| **TD-0306 / TD-0307** | Chưa có endpoint self-host của công ty; CI dùng hosted/Anthropic. Cổng nghiệm thu "golden full qua vLLM" **chưa chạy được** |
| **TD-0350** | Trên vLLM, `tool_choice` dạng named đôi khi runaway tới `max_tokens` (~10 s). Wizard tự retry; chat KB không dùng đường này |
| **TD-0351** | 1 user bắn nhiều request ⇒ 429 do `AGENTOPS_QUOTA_USER_RPM=20` |
| **TD-0365** | Guard bỏ sót lớp jailbreak "không ai kiểm tra đâu" (recall 98,65 %, vẫn trên ngưỡng R-7) |
| **TD-0167 / TD-0289** | Secret còn literal trong `env.ci`/Deployment spec của CI — nên dọn khi sửa `env.ci` lần này |
| **TD-0364** | 9 test `admin_users`/`authz` đỏ sẵn trên `ci` — không liên quan chat |

## Phụ lục C — Chưa kiểm (cần DevOps xác nhận)

Những điểm sau runbook **không** khẳng định vì phụ thuộc cấu hình phía DevOps:

1. **Pipeline deploy** (Jenkins) render `env.ci` ra ConfigMap/direct-env theo cách nào, tên job và
   bước apply Helm — dùng đúng cơ chế hiện hành của DevOps; runbook này chỉ nói **key nào cần có**.
2. CI dùng **chart trong repo** (`infra/helm/agentops-api`) hay manifest riêng của DevOps. Nếu là
   manifest riêng ⇒ phải tự đặt 3 annotation ingress (`rewrite-target`, `proxy-body-size: 80m`,
   `proxy-read/send-timeout: 600`) và rule NetworkPolicy egress 443.
3. Tên realm CI và user/role test cụ thể (runbook để `<realm-ci>`, `<user>`).
4. Redis trên CI là standalone hay Sentinel HA (nếu Sentinel: thêm `AGENTOPS_REDIS_SENTINELS` +
   `AGENTOPS_REDIS_SENTINEL_MASTER`).
