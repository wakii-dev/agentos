# v3 · Chặng 1 · Wave 1 — agent `metrics` (T-40) — DONE

> **T-40 Số đo sản phẩm (R-29, đóng B-P0-6)** · repo `/Users/koi/Documents/workspaces/agentos`
> (`origin` = …`aix-bo/agentos.git`, đã verify) · HEAD lúc làm `35e4362` · **KHÔNG commit, KHÔNG push**.
> Spec: `docs/specs/v3-digital-workforce.html` R-29 / T-40 · SDD §10.3 (P-1…P-8) · ADR-0069 §6 (namespace `agentos_`).

---

## 1. Kết quả — scope 100 % ✅

| Deliverable R-29 / T-40 | Trạng thái | Bằng chứng |
|---|---|---|
| 6 metric `agentos_*` | ✅ | `EXPORTED_SERIES` + test render đủ 6 tên trên registry sạch |
| `scripts/measure-product-funnel.py` | ✅ | chạy trên DB test, in 6 số + 3 mục baseline, xuất JSON |
| Baseline *upload tay/tuần* (P-6) | ✅ | đo từ `v2_upload_objects`, chuẩn hoá 7 ngày |
| Baseline *recording bị OTP chặn* (P-7) | ✅ | `human_tasks` task_type ∈ (otp_input, captcha_solve), status='expired' |
| Baseline *time-to-first-workflow* (P-2) | ✅ (proxy) | histogram; proxy tới khi T-15 tạo `intent_event` |
| Dashboard | ✅ | `infra/grafana/dashboards/product-funnel.json`, 7 panel, ngưỡng = số trong spec |
| Dòng "Done = số đo" mỗi chặng | ⚠️ **INTEGRATION REQUEST #3** | §Tasks của spec không thuộc FILES TO WRITE của agent này |

**6 series (đúng tên spec R-29 pin):**

```
agentos_edge_devices_active_weekly        (P-1, gauge, count)
agentos_time_to_first_workflow_seconds    (P-2, HISTOGRAM)
agentos_issues_per_100_runs               (P-3, gauge)
agentos_runs_with_device_step_ratio       (P-4a, gauge)
agentos_edge_steps_degraded_ratio         (P-4b, gauge)
agentos_intent_clarify_ratio              (P-5, gauge)
```
\+ 2 series sức khoẻ phép đo: `agentos_product_funnel_scrape_errors_total`, `agentos_product_funnel_cache_age_seconds`.

---

## 2. Files changed (đúng FILES TO WRITE, không lệch)

Tất cả **mới** (`git status` = `??`), **0 file ngoài phạm vi bị sửa**:

| File | LOC | Vai trò |
|---|---|---|
| `services/runtime/metrics/product_funnel.py` | 316 | identity: `ProductMetricId` (P-1…P-7), `PRODUCT_FUNNEL_CATALOG` (series·unit·target·milestone·source), `MetricSample`, `EXPORTED_SERIES`, `FUNNEL_BASELINE_IDS`, buckets P-2 |
| `services/runtime/metrics/product_funnel_sql.py` | 136 | plumbing chung: `table_exists` (`to_regclass`), `ratio_sample`, `median`, `run_count`, `active_tenants`, `RUN_TENANT` |
| `services/runtime/metrics/product_funnel_queries.py` | 351 | reader P-1…P-5 + `READERS` + `measure_all` |
| `services/runtime/metrics/product_funnel_baseline.py` | 124 | reader P-6, P-7 (*funnel hôm nay*) |
| `services/runtime/metrics/product_funnel_exporter.py` | 266 | `ProductFunnelCollector` (+`describe()`), `install_product_funnel_collector` |
| `scripts/measure-product-funnel.py` | 210 | CLI báo cáo + artifact baseline JSON + cổng `--require-baseline` |
| `infra/grafana/dashboards/product-funnel.json` | 240 | dashboard 7 panel |
| `services/tests/test_product_funnel_queries.py` | 409 | 19 test PG |
| `services/tests/test_product_funnel_exporter.py` | 354 | 14 test (render / cache / degrade / PG smoke) |
| `services/tests/test_product_funnel_report.py` | 220 | 17 test (dashboard ↔ series, CLI, CLI E2E trên PG) |

Mọi file **trong budget §6.2** (module ≤ 500, test ≤ 800). Module queries ban đầu 531 LOC ⇒ **đã tách** theo đúng cách nhóm của R-29 ("5 số đo" vs "funnel hôm nay") + plumbing dùng chung, không tách cơ học.

---

## 3. API / contract shape

**Không thêm route HTTP.** Bề mặt là Python + Prometheus.

```python
# identity
EXPORTED_SERIES: tuple[str, ...]                     # 6 tên series, đúng thứ tự spec
PRODUCT_FUNNEL_CATALOG: dict[ProductMetricId, ProductMetricMeta]
FUNNEL_BASELINE_IDS: tuple[ProductMetricId, ...]     # (P-6, P-7, P-2)

@dataclass(frozen=True)
class MetricSample:
    metric_id: ProductMetricId
    value: float | None          # None ⇔ available=False — KHÔNG BAO GIỜ 0 thay cho "không đo được"
    available: bool
    source: SampleSource         # db | proxy | unavailable
    note: str                    # lý do proxy / lý do không đo được (luôn in ra)
    sample_size: int             # mẫu số
    values: tuple[float, ...]    # chỉ P-2: observation thô cho histogram
    def as_dict(self) -> dict    # shape của artifact baseline JSON

# measurement (read-only, tenant-scoped, parameterized)
measure_all(store, *, tenant_id: str, window) -> dict[ProductMetricId, MetricSample]
active_tenants(store, *, window, limit=20) -> list[str]

# export
install_product_funnel_collector(store_factory, *, registry=None,
                                 window_days=7, ttl_seconds=300) -> ProductFunnelCollector | None
```

**Shape artifact baseline JSON** (`--json`): `{generated_at, window{start,end,days}, exported_series[], cohort_size, tenants{<tenant>:{<P-n>: as_dict()}}}`.

---

## 4. Nguồn dữ liệu — đã grep xác nhận trên schema v3 THẬT (2026-10-16)

| P-n | Nguồn | Có thật? |
|---|---|---|
| P-1 | `edge_devices` (`status='active'`, `last_seen_at`) | ✅ `_core_ddl_edge.py:25` |
| P-2 | **thật:** `intent_event.created_at` → `workflow_versions.published_at`; **proxy:** `workflows.created_at` (`visibility='personal'`) | ⚠️ `intent_event` CHƯA CÓ → proxy, gắn nhãn `source="proxy"` |
| P-3 | `issues` ÷ `runs` | ✅ `_core_ddl_lifecycle.py:223` / `:165` |
| P-4a | `run_steps.device_id IS NOT NULL` (EXISTS, mỗi run 1 lần) | ✅ cột typed `_core_ddl_lifecycle.py:201` |
| P-4b | `run_steps.status='degraded'` trong các bước có `device_id` | ✅ `_status_vocab.py` đã có `degraded` |
| P-5 | **thật:** `intent_event.decision='clarify'`; **proxy:** `kb_message.verdict ∈ ASK_BACK_VERDICTS` | ⚠️ proxy (import hằng canonical `ai/kb_clarify.py:49`, không khai lại) |
| P-6 | `v2_upload_objects` (writer thật: `services/api/_v2_upload_access.py:22`) | ✅ |
| P-7 | `human_tasks` task_type ∈ `('otp_input','captcha_solve')`, `status='expired'` | ✅ (vocab chủ: `human_inbox.TASK_TYPES`, import) |

**KHÔNG dùng** `runs.inputs_json->>'source'` mà SDD §10.3 phác cho P-6: **chưa có writer nào** đặt khoá đó (grep 2026-10-16) ⇒ đọc sẽ ra 0 upload cho tenant upload hằng ngày. Dùng `v2_upload_objects` (có writer thật), ghi rõ trong docstring.

**Tenant của run:** `COALESCE(NULLIF(r.tenant_id,''), r.inputs_json->>'chain')` — `runs.tenant_id` là `NOT NULL DEFAULT ''` nên `COALESCE` trần **không bao giờ** tới được fallback; có test đỏ-khi-gỡ.

---

## 5. Quyết định thiết kế (harness-first, §0)

1. **Không đo được ≠ 0.** Mọi mẫu số rỗng / bảng thiếu ⇒ `available=False` + lý do; collector **không phát sample** nào. Dashboard hiện "No data" thay vì 0 % đẹp giả (§0 invariant 4). 5 test chốt riêng việc này.
2. **Custom collector, không Gauge module-level.** Số đo dẫn xuất từ DB; Gauge sẽ cần một writer thứ hai có thể âm thầm chết. Collector dùng **cùng `READERS`** với script ⇒ dashboard và báo cáo không thể lệch nhau. Khuôn: `db_pool._PoolStatsCollector`.
3. **`describe()` bắt buộc.** `REGISTRY` toàn tiến trình có `auto_describe=True`: thiếu `describe()` thì `register()` gọi `collect()` ⇒ **8 query gộp chạy lúc app boot**. Phát hiện khi test duplicate-install đỏ; sửa ở tầng exporter, có test với store factory tự nổ.
4. **Cache TTL 300 s + `cache_age_seconds` exported.** Scrape 15 s không được chạy 8 query mỗi lần; tuổi cache được phát ra nên stale **thấy được** chứ không im lặng.
5. **Lỗi đo ⇒ degrade, không 500.** Đếm `scrape_errors_total`, phục vụ lại số tốt gần nhất. `/metrics` sống là điều kiện để người vận hành **thấy** hỏng.
6. **P-1 là COUNT, không phải ratio.** Cohort pilot là đầu vào người vận hành (OQ-25) ⇒ chia ở report (`--cohort-size`) / dashboard (biến `$cohort_size`). Exporter không cần đoán cohort; đổi cohort không phải đo lại.
7. **Proxy có nhãn, không ẩn.** `source="proxy"` + `note` in ra mọi nơi, nên số baseline không bị đọc nhầm thành series thật của R-29(b)/(e).

---

## 6. Test — số liệu THẬT

```
AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos_test \
AGENTOS_DB_URL=$AGENTOPS_TEST_PG_URL \
  .venv/bin/python -m pytest services/tests/test_product_funnel_*.py -n 4 -q
→ 50 passed in 18.80s
```
(19 queries + 14 exporter + 17 report; PG thật qua fixture `pg_store`, không SQLite, không mock DB.)

**Script trên DB test** — đã seed dữ liệu mẫu vào một DB dùng-một-lần `agentos_funnel_demo` (migrate bằng `services.runtime.migrate`, **đã DROP sau khi đo**, không chạm `agentos_test`):

```
P-1   agentos_edge_devices_active_weekly      2                 [db]    n=2
P-2   agentos_time_to_first_workflow_seconds  30.0 phút (p50)   [PROXY] n=2
P-3   agentos_issues_per_100_runs             12.50 / 100 run   [db]    n=8
P-4a  agentos_runs_with_device_step_ratio     37.5 %            [db]    n=8
P-4b  agentos_edge_steps_degraded_ratio       33.3 %            [db]    n=3
P-5   agentos_intent_clarify_ratio            20.0 %            [PROXY] n=5
P-6   upload tay                               6.0 / tuần       [db]    n=6
P-7   recording bị OTP chặn                   25.0 %            [db]    n=4
```
exit 0; `--json` ghi artifact. Trên DB rỗng: in `n/a` + lý do cho từng mục (không in 0).

**Gate khác:**
- `scripts/secret-scan.sh` trên 10 file: `BLOCK=0 WARN=0 INFO=0 · CLEAN`.
- `scripts/legacy_name_gate.py`: **0 finding** cho file của agent này (2 chỗ nhắc prefix v2 là cố ý, dùng escape hatch `naming-ignore` kèm lý do đúng convention).
- Size budget §6.2: file lớn nhất là test 409 LOC (budget 800); module lớn nhất 351 (budget 500).

---

## 7. INTEGRATION REQUESTS (stage integration áp — agent này KHÔNG sửa `app.py`)

### #1 — Đăng ký collector vào `/metrics` (BẮT BUỘC để đóng gate R-29)

**Trạng thái đã kiểm (không phải suy đoán):** `/metrics` trong pod hiện có **90 series `agentos_*`**, nhưng **0/6 series funnel** — cần đúng 1 chỗ wiring. (Container port là **8000**; ingress trả **403** cho `/api/metrics` theo thiết kế nên phải đo trong pod.)

Thêm vào `services/api/app.py`, **sau** khi store singleton đã được tạo (cần `get_store`):

```python
# Product funnel R-29 / T-40 — 6 series agentos_* trên /metrics.
# Collector có describe() nên register KHÔNG query DB lúc boot.
from services.runtime.metrics.product_funnel_exporter import install_product_funnel_collector
install_product_funnel_collector(get_store)
```

Verify sau khi áp (chạy TRONG pod, vì ingress trả 403 cho `/api/metrics` theo thiết kế):

```bash
kubectl --context kind-agentos exec -n agentos deploy/agentos-api -- sh -c \
  "python -c \"import urllib.request;print(urllib.request.urlopen('http://127.0.0.1:8000/metrics').read().decode())\"" \
  | grep -c agentos_          # ≥ 6 (R-29)
# và 6 tên cụ thể:
... | grep -E "agentos_(edge_devices_active_weekly|time_to_first_workflow_seconds|issues_per_100_runs|runs_with_device_step_ratio|edge_steps_degraded_ratio|intent_clarify_ratio)"
```

Không cần permission/RBAC mới, không cần migration, không cần contract.

### #2 — DDL `intent_event` (cho agent `intent` / T-15, stage B)

P-2 và P-5 tự động **chuyển từ proxy sang định nghĩa thật** khi bảng xuất hiện (probe `to_regclass`, không cần sửa code của agent này) — **miễn là** DDL giữ đúng các cột SDD ch.3.3 đang được đọc:

```sql
intent_event(tenant_id TEXT NOT NULL, principal_sub TEXT NOT NULL,
             decision TEXT CHECK (decision IN ('route','clarify','fallback','blocked','missing')),
             created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), …)
```
Đổi tên `decision` → khác, hoặc `principal_sub` → khác ⇒ **phải sửa** `product_funnel_queries._TTFW_REAL` + `intent_clarify_ratio` cùng lúc. Test `test_p2_proxy_…` / `test_p5_proxy_…` đang chốt nhánh proxy; cần thêm nhánh `db` khi bảng có.

### #3 — Dòng "Done = số đo" mỗi chặng trong §Tasks của spec

`docs/specs/v3-digital-workforce.html` không thuộc FILES TO WRITE của agent này. Đề nghị câu chèn vào §Tasks từng chặng (số/ngưỡng lấy từ R-29 + SDD §10.3):

- **M0** — Done = số đo: `scripts/measure-product-funnel.py --require-baseline` exit 0 (P-6, P-7, P-2 đã đo), artifact JSON tồn tại **trước** stage đầu chặng 2.
- **M1** — Done = số đo: `agentos_time_to_first_workflow_seconds` p50 ≤ 1800 s; `agentos_intent_clarify_ratio` ≤ 0.15; `agentos_issues_per_100_runs` có chuỗi 2 tuần giảm.
- **M2** — Done = số đo: `agentos_edge_devices_active_weekly` ÷ cohort ≥ 0.60; `agentos_runs_with_device_step_ratio` ≥ 0.30; `agentos_edge_steps_degraded_ratio` < 0.10; P-6 giảm ≥ 50 %; P-7 giảm ≥ 70 %.
- **M3** — Done = số đo: P-3 tiếp tục giảm; CASAN ≥ 3,5 mọi trục.

### #4 — Dashboard provisioning
`infra/grafana/dashboards/product-funnel.json` (uid `agentos-product-funnel`) đặt cùng thư mục với dashboard hiện có, datasource uid `mimir` theo convention. Nếu provisioning có danh sách tường minh thì thêm file này vào.

---

## 8. Nợ phát hiện (ledger §10 — orchestrator ghi `docs/techdebt/TECHDEBT.md`)

| Sev | Area | Mô tả | Fix đề xuất |
|---|---|---|---|
| **P2** | runtime | `replay_engine.py:452` tạo human task `task_type='manual_data_entry'` cho **mọi** bước `wait_manual`, kể cả khi bước đó thực chất là cổng OTP ⇒ P-7 không thấy ca OTP thật. `human_inbox.TASK_TYPES` đã khai `otp_input`/`captcha_solve` nhưng **không writer nào dùng**. | Phân loại bước `wait_manual` theo ý định (OTP/captcha vs nhập tay) lúc record, ghi đúng `task_type`. Reader P-7 đã in cảnh báo này trong `note` thay vì trả 0 im lặng. |
| **P2** | runtime | `runs.inputs_json` không có khoá `source` (`manual`/`device`) mà SDD §10.3 phác cho P-6 ⇒ chưa đo được tỉ lệ manual-vs-device, chỉ đo được số tuyệt đối upload tay. | Chặng 2 khi có nguồn `device`: ghi `source` lúc tạo run, rồi mở rộng P-6 thành tỉ lệ. |
| **P3** | test | 4 finding legacy-name gate **có sẵn** (không phải của agent này, file không nằm trong FILES TO WRITE): `services/api/_workforce_permissions.py:9`, `services/runtime/skills/__init__.py:3`, `services/runtime/workers/org_seed.py:16`, `services/tests/test_workforce_workers_api.py:361`. | Chủ của các file đó (agent `workforce-be` / `skills`) xử lý. |

**Không có red test có sẵn** liên quan tới file của agent này (10 file đều mới, `git status` = `??`).

---

## 9. Điều CHƯA làm / chưa verify (nói rõ, không claim)

- **6 series chưa lên `/metrics` thật** — đã kiểm: pod hiện có 90 series `agentos_*`, **0** series funnel. Cần INTEGRATION REQUEST #1 (1 import + 1 lệnh gọi). Hợp đồng collector thì **đã** verify bằng test: cả 6 tên render trên registry sạch, kể cả khi DB rỗng hoặc store factory nổ.
- **P-2 / P-5 đang là proxy** (gắn nhãn) vì `intent_event` chưa tồn tại. Sẽ tự chuyển sang `db` khi T-15 land, không cần sửa code — xem #2.
- **Chưa chạy `deploy-fast.sh`, chưa E2E qua ingress** cho phần này: wiring `/metrics` thuộc stage integration, deploy trước khi wiring sẽ không chứng minh được gì.
- **Chưa Context7**: không thêm dependency mới nào (`prometheus_client`, `psycopg` đều đã có trong repo).
- **KHÔNG commit, KHÔNG push** (đúng yêu cầu). Không chạm `frt-aix-bo`, `kind-ho-agentops`, `kind-frt-data`, `docs/architecture/**`.
