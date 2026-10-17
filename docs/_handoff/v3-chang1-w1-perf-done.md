# v3 · Chặng 1 · Wave 1 — agent `perf` (T-39 Granian + đường nóng, R-37 / ADR-0067) — DONE

> Repo `/Users/koi/Documents/workspaces/agentos` (origin `…/aix-bo/agentos.git`, nhánh `main`).
> Cluster `kind-agentos`, ns `agentos`, ingress `https://agentos.test:8443`.
> Spec `docs/specs/v3-digital-workforce.html` — R-37 (dòng 191), T-39 (dòng 481), gate (dòng 536).
> **KHÔNG commit, KHÔNG push.** Không chạm `services/api/**`, `docs/architecture/**`, repo/cluster v2.
> Owner: KhoiPD@fpt.com · đo trực tiếp 2026-10-16.

---

## 1. TL;DR

- **Granian đã thay uvicorn trong image API** và chạy thật trên kind: `grep -c uvicorn infra/docker/api.Dockerfile` = **0**, pod chạy `granian --interface asgi … services.api.app:app`, `healthz` 200 qua ingress, SSE `/kb/chat` + auth + RBAC còn nguyên. Số worker/pod cấu hình qua chart (`granian.workers` → `GRANIAN_WORKERS`), **không rebuild image**.
- **Đổi server một mình chỉ được +25% rps** (3,03 → 3,79 rps/pod). Flamegraph `py-spy` chỉ ra nguyên nhân thật: **~83% CPU mỗi lượt nằm trong forward pass của model embedding** (XLM-RoBERTa, `torch/nn/modules/linear.py:134`) — **không phải** tầng HTTP, **không phải** JSON. ⇒ msgspec/orjson sẽ không giúp gì (đúng như ADR-0067 §2.5 bắt profile trước).
- **Phát hiện lớn (P1, config):** torch chạy **15 intra-op thread** trong pod bị giới hạn **1,5 core** (không chỗ nào pin `OMP_NUM_THREADS`/`set_num_threads`). Hậu quả đo được: **87% chu kỳ scheduler bị throttle** (`nr_throttled 2835 / nr_periods 3248`), `system_usec` (261 s) > `user_usec` (187 s) — CPU đi vào context-switch chứ không vào tính toán. Chỉ cần `OMP_NUM_THREADS=1` + granian: **3,03 → 10,5 rps/pod (3,5×)**, TTFF p95 **0,48 s → 0,12 s**.
- **Mốc R-37 "≥ 15 rps/pod @ 1500m" KHÔNG đạt (10,5)** — và đã đo được *vì sao*: mỗi lượt tốn ~0,14–0,18 **core-giây**, nên 15 rps cần ~2,2–2,6 core > hạn mức 1,5. Nâng limit lên 3 core ⇒ **17,1 rps/pod, p95 0,25 s** (đo thật). Đây là quyết định của B (xem OQ-P1).
- **Cảnh báo kèm bằng chứng:** `granian.workers=3` ở 3 core bị **OOMKilled (exit 137)** vì mỗi worker giữ một bản torch + embedding model + spaCy → vượt `memory: 3Gi`. Default chart vì vậy giữ `workers: 1`.

---

## 2. §13.1 pre-work (vị trí · file · khuôn · canonical path · hợp đồng biên)

- **Thành phần harness (§0):** #7 Orchestration (lớp phục vụ HTTP của api) + #6 AgentOps (đo lường). Là tầng **hạ tầng phục vụ**, nên toàn bộ thay đổi nằm ở image + chart, **không một dòng** `services/api/**`.
- **Đã đọc trước khi viết:** `infra/docker/api.Dockerfile`, `infra/helm/agentos-api/{values,values-local,values-perf}.yaml` + `templates/{configmap,deployment,networkpolicy}.yaml`, `scripts/deploy-fast.sh` (đường helm), `services/runtime/ai/eval/kb_load_test.py` + `kb_golden_run.py` + `kb_golden_probes.py`, `perf/k6/lib/{config,kb}.js`, `services/api/routes_recording.py`, `services/api/config.py`, `services/runtime/recording_live_store.py`, `services/api/kb_serving_settings.py`, `services/runtime/ai/answer_cache.py`, handoff baseline `enterprise-scale-25k-stage-2-perf-done.md`.
- **Khuôn đã theo:** knob chart copy đúng khuôn `dbPool` — render **tường minh** trong `configmap.yaml`, **ngoài** vòng `range .Values.env`, vì comment sẵn có trên `dbPool` ghi rõ lý do: overlay thay cả map `env` sẽ âm thầm làm rơi knob.
- **Canonical path (không mở đường thứ hai):**
  - Đo bằng **driver canonical** `services/runtime/ai/eval/kb_load_test.py` — chính tool đã tạo baseline 5,3 rps/pod. `scripts/perf/kb_load_local.py` **không chứa logic đo**, chỉ vá phân giải tên host rồi `delegate` sang `kb_load_test.main()`.
  - Overlay perf dùng `values-perf.yaml` + restore (đúng cách baseline đã làm) thay vì rải `kubectl set env`.
  - Số worker qua **env var native của granian**, không thêm lớp config riêng.
- **Hợp đồng biên bị chạm:** `image CMD ↔ chart env` (granian đọc `GRANIAN_WORKERS` native) · `chart ConfigMap ↔ container envFrom` · `ingress /api(/|$) ↔ route không prefix` (không đổi). Không đổi API/DB/contract/schema nào — đã kiểm cả hai phía bằng `helm template` + `kubectl exec` đọc env thật trong pod.
- **Không bịa (đã grep/đọc xác nhận):**
  - `granian --help` (bản 2.8.4 cài trong `.venv`): `--workers INTEGER RANGE … [env var: GRANIAN_WORKERS; default: 1; x>=1]`; `--interface [asgi|asginl|rsgi|wsgi] … default: (rsgi)` ⇒ **`--interface asgi` là bắt buộc**, thiếu là nhà máy sinh 500.
  - `_active_recordings: dict[str, dict]` — `services/api/routes_recording.py:34` (module-level, per-process).
  - `self_pod_addr()` — `services/api/config.py:596`, được `services/runtime/recording_live_store.py:81` dùng để đóng dấu `owner_pod` = **pod IP**.
  - `AGENTOS_QUOTA_{ENABLED,USER_RPM,TENANT_RPM}` — `services/api/kb_serving_settings.py:58-60` (user default **20 rpm**).

---

## 3. Context7 / version — verify trên index thật (2026-10-16)

`.venv/bin/python -m pip index versions <pkg>`:

| Lib | Pin trong `services/requirements.txt` | Latest trên index | Kết luận |
|---|---|---|---|
| granian | `==2.8.4` | **2.8.4** | mới nhất; đã cài local nên kiểm được flag/env thật |
| msgspec | `==0.22.0` | **0.22.0** | mới nhất |
| orjson | `==3.13.0` | **3.13.0** | mới nhất |
| py-spy | `==0.4.2` | **0.4.2** | mới nhất |

⇒ Đóng 4 dòng `unverified` của **ADR-0067 §3** (phiên trước chỉ đọc được index cũ 2.5.7 / 0.20.0 / 3.11.5).
`uvicorn[standard]` **giữ lại** trong requirements (có chủ đích): `tools/llm_sim` chạy trên nó và `TestClient`/dev loop vẫn dùng. Gate R-37 là *entrypoint của image*, không phải "uninstall uvicorn".
**msgspec/orjson pin nhưng CỐ Ý CHƯA wire vào đường nóng** — flamegraph (§6) chứng minh JSON không nằm trên critical path; wire vào lúc này là tối ưu theo cảm tính, trái ADR-0067 §2.5.

---

## 4. Files changed (đúng FILES TO WRITE, không lệch)

| File | Thay đổi |
|---|---|
| `infra/docker/api.Dockerfile` | `CMD uvicorn …` → `CMD ["granian","--interface","asgi","--host","0.0.0.0","--port","8000","--loop","auto","services.api.app:app"]`. **Gộp khối CMD bị lặp 2 lần của phiên trước còn 1** (`grep -c '^CMD'` = 1). Không set `--workers` trong image (chart quyết). |
| `services/requirements.txt` | `granian==2.8.4`, `msgspec==0.22.0`, `orjson==3.13.0`, `py-spy==0.4.2` (diff phiên trước, giữ nguyên + đã verify version). |
| `infra/helm/agentos-api/templates/configmap.yaml` | render `GRANIAN_WORKERS: {{ .Values.granian.workers | quote }}` ngoài vòng `.Values.env`. |
| `infra/helm/agentos-api/values.yaml` | thêm `granian.workers: 1` + lý do default fail-safe; **sửa comment cũ sai sự thật** ("The API runs a SINGLE uvicorn worker…") trên khối `resources`; ghi chú workers>1 nhân sàn RAM. |
| `infra/helm/agentos-api/values-local.yaml` | `granian.workers: 1` + sửa comment "single uvicorn worker". |
| `infra/helm/agentos-api/values-perf.yaml` | pod **1500m/3Gi** (ngang baseline, ghi đè values-local 1 CPU), `granian.workers: 3`, `AGENTOS_QUOTA_ENABLED=0`, `networkPolicy.extraEgress` → `llm-sim:8000`. |
| `scripts/perf/kb_load_local.py` | shim phân giải host + cho phép cert tự ký của ingress kind, rồi delegate sang driver canonical. |
| `scripts/perf/api-perf-arm.sh` | chạy 1 "arm" của phép đo (warm-up → ramp → lấy CPU cgroup → in môi trường arm). |
| `scripts/perf/api-pyspy.sh` | flamegraph `py-spy` **trong lúc có tải** + tổng hợp top self-time. |
| `scripts/perf/kb-load-questions.jsonl` | 80 câu hỏi chính sách tiếng Việt × 2 tenant (mirror pool của `perf/k6/lib/config.js`, mở rộng cho traffic "varied"). |
| `docs/_handoff/v3-chang1-w1-perf-done.md` | file này. |

Kiểm `git diff --stat` cuối: **không có file nào ngoài danh sách trên** (các file khác trong working tree là của agent song song — `docs/architecture/**`, `services/bff/**`, `services/runtime/etl_v2/**` — tôi không chạm).

---

## 5. Perf — số trước/sau (đo thật, không mô phỏng)

### 5.1 Kịch bản (giống baseline tới mức dữ liệu v3 cho phép)

- **Driver canonical** `kb_load_test` (closed-loop: gửi 1 lượt → đọc hết SSE → gửi lượt tiếp), **qua ingress** `https://agentos.test:8443/api` (TLS + nginx rewrite `/api` + Keycloak auth + SSE thật) — **không** uvicorn/TestClient/port-forward (§5.8).
- Ramp `levels=1,2,4,8,12,16`, **45 s/level**, 80 câu hỏi varied, 2 tenant (`finance.lead`/fptshop, `admin.platform`/long_chau), warm-up 20 s @ c1 bị loại bỏ.
- **LLM = `llm-sim` trong cluster** (ns `agentos`, `infra/kind/llm-sim.yaml`) đúng như baseline — nền tảng là nút cổ chai, không phải GPU; đồng thời **không gọi API trả phí ngoài trong eval** (§7). Đã xác nhận NetworkPolicy chặn thật: từ pod api, `llm-sim:8000` CONNECTED còn `1.1.1.1:443` timeout.
- **1 pod api**, limit **1500m/3Gi** (ngang cấu hình baseline), `AGENTOS_QUOTA_ENABLED=0`.
- Mỗi lượt gọi **đúng 1 lần LLM** (`llm_sim_requests_total{kind="guard"}` = số lượt) ⇒ phần còn lại là CPU của api.

### 5.2 Bảng trước/sau (plateau = mức rps cao nhất trong ramp; **mọi arm err = 0,0%**, 0 restart)

| Arm | Server | workers | torch threads | CPU limit | **plateau rps/pod** | tại c | **TTFF p95** | total p95 |
|---|---|---|---|---|---|---|---|---|
| **before** | uvicorn | 1 | 15 (default) | 1500m | **3,025** | 2 | 0,480 s | 0,915 s |
| after-w1 | **granian** | 1 | 15 (default) | 1500m | **3,786** (+25%) | 2 | 0,307 s | 0,601 s |
| after-w3 | granian | 3 | 15 (default) | 1500m | 2,881 (−5%) | 2 | 0,955 s | 1,900 s |
| after-w1-omp1 | granian | 1 | **1** | 1500m | **10,448** (3,45×) | 2 | 0,117 s | 0,230 s |
| **after-w3-omp1** | granian | 3 | **1** | 1500m | **10,537** (3,48×) | 2 | **0,117 s** | 0,217 s |
| *exp-3cores* (ngoài R-37) | granian | 3 | 1 | **3000m** | **17,083** (5,65×) | 4 | 0,144 s | 0,252 s |

Chi tiết từng level (ví dụ 2 arm chính):

```
before          c1 1.178rps ttff95 0.489  c2 3.025 0.480  c4 1.875 1.690  c8 1.432 3.604  c12 1.318 8.196  c16 1.234 12.203
after-w3-omp1   c1 7.319rps ttff95 0.095  c2 10.537 0.117 c4 8.102 0.334  c8 5.199 1.093  c12 2.649 2.799  c16 2.403 4.401
```

Artifacts đầy đủ (report + html + turns.jsonl + arm.env + pod-cpu.txt): `/tmp/agentos-perf/{before,after-w1,after-w3,after-w1-omp1,after-w3-omp1,exp-3cores-w3-omp1}/`.

### 5.3 Đọc kết quả

1. **Granian một mình: +25% rps, TTFF p95 −36%** (0,480 → 0,307 s). Thật nhưng nhỏ — vì tầng HTTP không phải nút cổ chai (§6).
2. **granian + `workers=3` mà KHÔNG cap thread lại TỆ HƠN** (2,881 < 3,025): 3 process × 15 thread torch = 45 thread tranh 1,5 core.
3. **Cap thread là đòn bẩy thật: 3,5×** rps và TTFF p95 giảm 4×. Workers gần như không đóng góp thêm ở plateau (w1 10,448 vs w3 10,537) — chỉ đỡ hơn chút ở vùng quá tải c8 (5,199 vs 4,626).
4. **Throughput sụt sau plateau ở MỌI arm** (c4 → c16) — đặc trưng của CPU-quota throttling, không phải lỗi logic: `nr_throttled/nr_periods = 2835/3248 = 87%`.
5. **Trần là CPU quota, không phải server:** mỗi lượt ~0,14–0,18 core-giây ⇒ 1,5 core ≈ 8–10 rps; nâng lên 3 core cho **17,1 rps** (gần đúng tỉ lệ). Muốn ≥15 rps/pod ở nguyên 1500m thì phải **giảm CPU/lượt**, không phải đổi server.

### 5.4 Gate R-37 — trạng thái thật

| Tiêu chí R-37 | Kết quả |
|---|---|
| `grep -c uvicorn infra/docker/api.Dockerfile` = 0 | ✅ **0** |
| Granian là HTTP server của image, nhiều worker/pod cấu hình được | ✅ pod chạy granian; `GRANIAN_WORKERS=3` sinh 1 supervisor + 3 worker process (đã đếm `/proc`) |
| `curl /metrics` còn đủ metric | ✅ 160 dòng / **63 metric family**, có `agentos_admission_*`, … (ngoài ingress vẫn 403 theo thiết kế) |
| TTFF p95 ≤ 1,4 s (không tệ hơn baseline) | ✅ **0,117 s** tại plateau (before: 0,480 s) |
| py-spy flamegraph trước/sau | ✅ §6 |
| **≥ 15 rps/pod @ 1500m** (pill *Should*) | ❌ **10,5** — đã đo được nguyên nhân + đường đi (OQ-P1). Đạt **17,1** khi limit = 3 core. |

### 5.5 Caveat phải đọc cùng số (tránh so sai)

- **KB của v3 đang TRỐNG**: `kb_document = 0`, `kb_chunk = 0` (đếm trực tiếp trong PG của cluster). Mọi lượt vì thế `verdict=abstained`, `tier=T1_gate` — nhẹ hơn lượt baseline v2 (retrieval + composer đầy đủ). ⇒ **Số tuyệt đối v3 KHÔNG so trực tiếp được với 5,3 rps/pod của v2** (khác cluster, khác máy, khác dữ liệu). Bằng chứng hợp lệ cho R-37 là **delta before/after trên cùng v3, cùng điều kiện**.
- Answer-cache **không** làm méo số: `answer_cache.put` chỉ nhận `verdict=='answered'` nên 0 lượt được cache — mọi lượt làm đủ việc.
- Cluster kind 1 node trên laptop; driver tải chạy cùng máy. Mỗi arm chạy lại cùng script, cùng warm-up để triệt tiêu lệch.
- Arm `before` không có `pod-cpu.txt` (bản script đầu dùng `kubectl top`, mà cluster **không có metrics-server** → rỗng; đã chuyển sang đọc cgroup và ghi lại lý do trong script).

---

## 6. py-spy flamegraph trước/sau (chạy ĐƯỢC trong pod)

Chạy khi pod **đang có tải** (c4), `--nonblocking --rate 10 --subprocesses`.
*Vì sao flag đó:* ở chế độ blocking mặc định `--rate 100`, py-spy tụt **"122.20s behind in sampling"** trong cửa sổ 40 s và cho profile suy biến chỉ 2 stack idle. Với `--nonblocking --rate 10`: 592–1324 sample, 68+ stack phân biệt. (Arm `before` dùng binary py-spy `kubectl cp` vào `/tmp` vì image cũ chưa có; pod **không** ra được PyPI — NetworkPolicy, đã dán lỗi timeout thật.)

**BEFORE (uvicorn) — top self-time:**
```
 68.75%  forward (torch/nn/modules/linear.py:134)
  7.26%  layer_norm (torch/nn/functional.py:2994)
  3.21%  forward (transformers/activations.py:89)
  3.04%  sdpa_attention_forward (transformers/integrations/sdpa_attention.py:170)
  2.36%  run (asyncio/runners.py:118)
  2.03%  wait (psycopg/connection.py:495)
  1.01%  forward (thinc/layers/maxout.py:52)        ← spaCy (redactor PII)
  0.34%  send_packed_command (redis/connection.py:1349)
```
**AFTER (granian w3 + OMP=1) — top self-time:**
```
 83.91%  forward (torch/nn/modules/linear.py:134)
  1.96%  wait (psycopg/connection.py:495)
  1.36%  forward (transformers/activations.py:89)
  1.28%  _spawn_asgi_lifespan_worker (granian/server/mp.py:249)
  0.53%  forward (thinc/layers/maxout.py:52)
  0.38%  _send_query_prepared (psycopg/_cursor_base.py:602)
```

**Kết luận từ profile:** hình dạng đường nóng **không đổi** — ~83% CPU là **forward pass embedding query** (XLM-RoBERTa qua sentence-transformers) cho retrieval; spaCy (redact PII) ~1–1,5%; psycopg ~2%; event loop ~2%; JSON **không xuất hiện**. Cái thay đổi là *hiệu suất*: cùng 1,5 core nhưng CPU đi vào tính toán thay vì context-switch ⇒ 3,5× throughput.
⇒ **Không wire msgspec/orjson vào đường nóng** (đúng ADR-0067 §2.5: đo trước, đừng đoán). Đòn bẩy kế tiếp là **bỏ embedding khỏi đường request** (cache theo câu hỏi / tách service embedding / batch) — xem INTEGRATION REQUESTS.

Files: `/tmp/agentos-perf/before/flame-before.svg` · `/tmp/agentos-perf/after-w3-omp1/flame-after-w3-omp1.svg` (+ `.folded`, `.top.txt`).

---

## 7. Deploy thật + exit gate (lệnh & output)

```bash
# build + load + rollout (deploy-fast, target api)
./scripts/deploy-fast.sh api                     # build ok → kind load 97s → rollout
# overlay perf (chỉ cho lúc đo; restore sau)
helm --kube-context kind-agentos upgrade --install agentos-api infra/helm/agentos-api -n agentos \
  -f .../secret.yaml -f .../values-local.yaml -f .../values-perf.yaml --wait --timeout 300s
# restore về cấu hình thường
helm --kube-context kind-agentos upgrade --install agentos-api infra/helm/agentos-api -n agentos \
  -f .../secret.yaml -f .../values-local.yaml --wait --timeout 300s
kubectl --context kind-agentos -n agentos scale deploy/llm-sim --replicas=0
```

**Trạng thái cuối (đã kiểm sau khi restore):**

```
$ grep -c uvicorn infra/docker/api.Dockerfile
0
$ kubectl --context kind-agentos -n agentos get pods
agentos-api-778f4c6f7b-5f92b              1/1  Running  0  69s
agentos-bff-7d484fd998-5tb9b              1/1  Running  0  50m
agentos-edge-gateway-6f9cc54bc5-qf5mq     1/1  Running  0  18h
agentos-ui-v2-5756466d56-k8r9p            1/1  Running  0  49m
agentos-worker-669448df78-jhl8z           1/1  Running  0  18h
agentos-worker-browser-77f94fd9c4-7hk6r   1/1  Running  0  18h
$ curl -sk --resolve agentos.test:8443:127.0.0.1 https://agentos.test:8443/api/healthz
{"status":"ok"}   # HTTP 200
$ # pod đang chạy: granian --interface asgi --host 0.0.0.0 --port 8000 --loop auto services.api.app:app
$ #   WORKERS=1 · QUOTA=<unset ⇒ default ON> · OMP=<unset> · LLM=https://mkp-api.fptcloud.com/v1
$ #   limits {"cpu":"1","memory":"2Gi"}  ← đúng values-local, overlay perf đã rút
```

**E2E chức năng trên granian (model thật, không phải sim):**

| Kiểm | Kết quả |
|---|---|
| `POST /api/auth/login` (`finance.lead`/`demo`) | 200 + access_token |
| `POST /api/kb/chat` (SSE) | 200, nhận `event: tool_call` → `event: done`, `verdict=abstained` (KB trống) — **streaming hoạt động dưới granian** |
| `GET /api/auth/me` · `/api/departments` · `/api/kb/documents` | **200 / 200 / 200** |
| `GET /api/admin/workers` (ngoài quyền của user) | **403** — auth default DENY còn nguyên (403 ≠ 404 ⇒ route reachable) |
| `GET /api/metrics` qua ingress | **403** (đúng thiết kế) |
| log api | 0 dòng error/traceback thật (1 dòng khớp regex là INFO của agent khác: `workforce_permissions … (INTEGRATION REQUEST)`) |

**Scan bảo mật (§9) trên toàn bộ file tôi sửa:** `BLOCK=0 WARN=0 INFO=2 → CLEAN` (2 INFO là placeholder DSN có sẵn trong `values*.yaml`, không phải dòng tôi thêm).
**Guardrails (§6):** `scripts/lint-guardrails.sh` toàn repo — **0 finding nào trỏ vào file của tôi** (`grep -c 'scripts/perf|api.Dockerfile|agentos-api/values'` = 0). LOC: `kb_load_local.py` 114, `api-perf-arm.sh` 109, `api-pyspy.sh` 97 — dưới budget 500.

---

## 8. Thay đổi runtime đã làm **và đã hoàn nguyên**

| Thay đổi | Trạng thái |
|---|---|
| `llm-sim` deploy vào ns `agentos` (render từ `infra/kind/llm-sim.yaml`, sed `namespace: ho-agentops` → `agentos`) + `kind load docker-image llm-sim:dev --name agentos` | **scale 0** (manifest còn áp, giống baseline). Xoá hẳn: `kubectl --context kind-agentos -n agentos delete deploy/llm-sim svc/llm-sim` |
| api helm rev 7→12 với `values-perf.yaml` (sim, 1500m/3Gi, workers 3, quota off, egress sim) + `--set` thử nghiệm (`workers`, `OMP_NUM_THREADS`, `resources.limits.cpu=3`) | **rev 13 = restore** `values.yaml + secret.yaml + values-local.yaml` (đã verify env/limits trong pod) |
| py-spy binary `kubectl cp` vào `/tmp` của pod `before` | pod đó đã bị thay; image mới có py-spy sẵn trong requirements |

**Không** sửa `env.ci`, **không** chạm cluster/repo v2, **không** bật `AGENTOS_DEV_AUTH`.

---

## 9. INTEGRATION REQUESTS (stage integration / B quyết — tôi KHÔNG tự sửa)

1. **[P1 · config · ngoài FILES TO WRITE của tôi] Pin số thread của torch theo CPU limit.**
   Hiện **không chỗ nào** pin (`grep -rn "set_num_threads\|OMP_NUM_THREADS\|MKL_NUM_THREADS" services/ infra/` → rỗng) nên torch lấy 15 thread theo core của host trong pod 1,5 core.
   *Bằng chứng:* throttle 87% chu kỳ, `system_usec` > `user_usec`; cap về 1 ⇒ **3,5× rps, TTFF p95 /4**.
   *Đề xuất:* thêm vào `.Values.env` của **cả api và worker** chart:
   ```yaml
   OMP_NUM_THREADS: "1"     # 1 thread/worker-process; song song đến từ granian.workers
   MKL_NUM_THREADS: "1"
   ```
   Hoặc pin trong code tại chỗ khởi tạo embedding (`torch.set_num_threads(int(settings.torch_threads))`) — chọn 1 nguồn, đừng cả hai. Tôi **không** đặt vào `values.yaml`/`values-local.yaml` vì đổi hành vi runtime của mọi service là quyết định của B; chỉ đặt tạm bằng `--set` để đo.
2. **[P1 · code · `services/runtime/ai/**`] Bỏ embedding query khỏi đường request nóng.**
   83% CPU/lượt là forward pass embedding. Hướng: cache embedding theo (câu hỏi normalized, model revision) trong Redis; hoặc tách service embedding; hoặc batch. Đây là thứ duy nhất có thể kéo rps/pod lên mà không thêm CPU.
3. **[P2 · code · `services/runtime/ai/eval/kb_golden_run.py:59`] `_SELF_SIGNED_HOSTS` còn tên ingress v2.**
   `frozenset({"agentops.test","localhost","127.0.0.1"})` — thiếu `agentos.test` ⇒ mọi runner eval/golden/load trỏ ingress v3 chết `CERTIFICATE_VERIFY_FAILED`. Thêm `"agentos.test"`. (Tôi đang shim trong `scripts/perf/kb_load_local.py`, chỉ cho host phân giải về loopback — xoá shim khi source được sửa.)
4. **[P2 · infra · `infra/kind/llm-sim.yaml`] Manifest còn hardcode `namespace: ho-agentops`** (+ comment `kind load … --name ho-agentops`). Trên repo v3 phải là `agentos`; hiện phải sed mới apply được.
5. **[P2 · infra · `perf/k6/lib/config.js`] Default v2:** `BASE = 'https://agentops.test/api'` và `KB_USER_B = 'finance.staff'` (user này **không tồn tại** trong realm `agentos`; đúng là `admin.platform`). Lane k6 sẽ fail ngay ở `setup()` nếu không truyền env. Ghi chú: k6 chạy được trên host không cần `/etc/hosts` bằng `--config` chứa `{"hosts":{"agentos.test:8443":"127.0.0.1:8443"},"insecureSkipTLSVerify":true}` (đã kiểm: 3/3 check 200).
6. **[P3 · infra] Cluster `kind-agentos` không có metrics-server** ⇒ `kubectl top` vô dụng (`Metrics API not available`). Cần cho HPA theo CPU (`hpa.targetCPUUtilization` trong `values.yaml` sẽ không có tín hiệu) — cân nhắc cài khi bật HPA.

---

## 10. Nợ phát hiện (orchestrator ghi ledger §10)

| Sev | Mô tả | Bằng chứng | Fix đề xuất |
|---|---|---|---|
| P1 | torch 15 thread trong pod 1,5 core (không pin) — throttle 87%, mất ~3,5× throughput | `cpu.stat nr_throttled 2835/3248`; arm `before` vs `after-*-omp1` | INTEGRATION REQUEST #1 |
| P1 | Embedding query nằm trên đường request, chiếm ~83% CPU/lượt | flamegraph before + after | INTEGRATION REQUEST #2 |
| P1 | `granian.workers>1` **OOMKill** ở `memory: 3Gi` (mỗi worker 1 bản torch + embedding + spaCy) | pod `agentos-api-66c74b8555-5fqzj`: `lastState.terminated.reason=OOMKilled exit=137`, CrashLoopBackOff 3 restart khi workers=3 @ 3 core | Nâng `resources.limits.memory` cùng lúc nâng workers, hoặc dùng nhiều **pod** thay vì nhiều worker (ADR); đã ghi cảnh báo trong comment `values.yaml` |
| P2 | Recording registry per-process ⇒ `granian.workers>1` làm WS owner-routing rơi vào nhánh mất-state (4010/4012) thay vì proxy đúng owner | `routes_recording.py:34` + `recording_live_store.py:81` (`owner_pod = self_pod_addr()` = pod IP, mọi worker chung IP) | Đưa registry sang cross-process (PG/Redis) trước khi default workers>1; hiện default = 1 (fail-safe) |
| P2 | `_SELF_SIGNED_HOSTS` / `llm-sim.yaml` / `perf/k6/lib/config.js` còn tên v2 | §9 #3–#5 | sửa trong stage integration |
| P3 | KB v3 trống (0 doc/0 chunk) ⇒ chưa đo được đường composer thật; mốc rps chưa so được với v2 | `select count(*) from kb_document/kb_chunk` = 0/0 | đo lại sau khi ETL/T-41 nạp KB |

---

## 11. Open Question cho B

- **OQ-P1 — mốc R-37 "≥ 15 rps/pod".** Mốc này do M đề xuất từ baseline v2, B chưa chốt (spec dòng 439). Đo được: **10,5 rps/pod @ 1500m** (3,5× baseline hiện tại) và **17,1 rps/pod @ 3000m**, vì mỗi lượt tốn ~0,14–0,18 core-giây. Ba lựa chọn:
  (a) giữ mốc 15 ⇒ nâng `resources.limits.cpu` lên ~2,5–3 core (**và** nâng memory nếu workers>1, xem nợ P1 OOM);
  (b) hạ mốc về ~10 rps/pod @ 1500m rồi tăng số **pod** (HPA) thay vì CPU/pod — cần metrics-server (#6);
  (c) giữ 1500m và đầu tư vào INTEGRATION REQUEST #2 (bỏ embedding khỏi đường request) để hạ CPU/lượt.
  Tôi **không** tự chọn vì cả ba đều đổi capacity model/chi phí hạ tầng — ngoài scope T-39.
- **OQ-P2** — có bật `OMP_NUM_THREADS=1` làm default chart cho api + worker luôn không? (lợi 3,5×, rủi ro: job batch trong worker muốn nhiều thread cho 1 tác vụ sẽ chậm hơn).

---

## 12. Tự kiểm scope (§1 bước 6)

| Deliverable | Trạng thái |
|---|---|
| Image API chạy granian, `grep -c uvicorn` = 0 | ✅ đã deploy thật, pod chạy granian |
| Workers cấu hình qua chart | ✅ `granian.workers` → `GRANIAN_WORKERS`; đã đếm process trong pod ở cả workers=1 và 3 |
| Deploy thật `deploy-fast.sh api` (+ `--helm` khi đổi values) | ✅ |
| healthz 200 qua ingress | ✅ |
| Chạy lại kịch bản perf baseline, dán rps/p95 trước/sau | ✅ 6 arm, §5 (kèm caveat KB trống) |
| py-spy flamegraph trước/sau | ✅ §6 (chạy được trong pod; flag phải tune, đã ghi lý do + lỗi thật) |
| Context7 / `pip index versions` | ✅ §3 — 4/4 pin = latest, đóng `unverified` ADR-0067 §3 |
| Không sửa `services/api/**` | ✅ 0 file; mọi phát hiện hot-path → §9/§10 |
| Mốc ≥ 15 rps/pod (pill *Should*) | ❌ 10,5 — đã đo nguyên nhân + 3 đường đi, chờ B (OQ-P1) |
