# Handoff — `/teams/new` "Phân tích" lỗi "Lỗi máy chủ" trên `ci.agent.frt.vn`

**Ngày:** 2026-06-30 · **Người trace:** KhoiPD · **Môi trường:** `ci.agent.frt.vn` (cluster FKE `fke-ci-finops-agent-9em48zmb`, ns `ho-agentops`)
**Mức độ:** P1 — chặn người dùng tạo team từ BRD phức tạp.

## TL;DR

Endpoint phân tích BRD (`POST /api/v1/teams/from-requirement`) gọi LLM mất **~54 giây** khi BRD lớn (output kịch trần 4096 token). **Load balancer ngoài (FKE) đứng trước ingress có timeout ~50 giây** → cắt kết nối → trình duyệt nhận lỗi → FE hiển thị generic "Lỗi máy chủ. Vui lòng thử lại sau ít phút".

**KHÔNG phải lỗi file, KHÔNG phải lỗi code.** Code trên `origin/ci` xử lý đúng file này (tái hiện được `200 OK`). Đây là **race giữa độ trễ LLM (~54s) và timeout LB (~50s)**.

## Bằng chứng

### 1. Ingress access log — mọi lần fail là `499` tại đúng ~50.00s

```
"POST /api/v1/teams/from-requirement HTTP/1.1" 499 0 ... 50.003 [ho-agentops-agentops-ui-80] ... 50.002 -
"POST /api/v1/teams/from-requirement HTTP/1.1" 499 0 ... 50.002 ...
"POST /api/v1/teams/from-requirement HTTP/1.1" 200 2823 ... 47.921   ← lần thành công: 42–48s
```

- `499` = client (LB) đóng kết nối trước khi nhận response.
- Thời gian cắt **luôn ~50.00s** trên nhiều client/OS khác nhau → timeout cố định ở tầng hạ tầng, không phải lỗi ngẫu nhiên.

### 2. LLM latency log (API pod) — analyze ~54s khi output kịch trần

```
llm.call feature=analyze_requirement model=claude-sonnet-4-6 latency_ms=54076 tokens_out=4096
llm.call feature=analyze_requirement model=claude-sonnet-4-6 latency_ms=53687 tokens_out=4096
llm.call feature=analyze_requirement model=claude-sonnet-4-6 latency_ms=54642 tokens_out=4096
```

`tokens_out=4096` = chạm trần `max_tokens`. BRD càng phức tạp → analysis càng dài → càng dễ chạm trần → ~54s → vượt 50s.

### 3. Loại trừ các tầng khác

| Tầng | Cấu hình | Kết luận |
|---|---|---|
| ingress-nginx (annotations) | `proxy-read-timeout: 600`, `proxy-send-timeout: 600` | KHÔNG phải thủ phạm |
| ui-nginx (pod, `location /api/`) | `proxy_read_timeout 300s` | KHÔNG phải thủ phạm |
| FE `lib/api.ts` `call()` | không có AbortController/fetch timeout | KHÔNG phải thủ phạm |
| **LB ngoài (FKE)** trước `ingress-nginx-controller` (`type=LoadBalancer`, EXTERNAL-IP pending) | **timeout mặc định ~50s** | **THỦ PHẠM** |

Anthropic client read-timeout trong app là 90s (`llm_service.py`), nên app sẵn sàng chờ tới 90s — nút thắt là LB 50s.

## Hành động cho DevOps — nâng timeout LB (gỡ ngay)

LB do FKE cấp phát, **không cấu hình được từ trong repo/cluster bằng nginx**. Cần nâng **request/idle timeout của LB ngoài từ 50s → ≥120s**. Hai cách:

1. **Annotation trên Service `ingress-nginx-controller` (ns `ingress-nginx`)** — annotation cụ thể tuỳ cloud-provider của FKE. Hỏi đội hạ tầng FKE key đúng (ví dụ các nền tảng thường dùng dạng `service.beta.kubernetes.io/<provider>-loadbalancer-...-timeout`). Hiện Service **chưa có** annotation timeout nào.
2. **Cấu hình trực tiếp trên LB/gateway** ở console FKE (backend service timeout / idle timeout).

### Verify sau khi đổi

```bash
export KUBECONFIG=<ci-kubeconfig>
# 1. Bắn lại request thật, đo thời gian — phải KHÔNG bị cắt ở 50s nữa
kubectl logs -n ingress-nginx deployment/ingress-nginx-controller | grep from-requirement | tail
#    → mong đợi: không còn dòng "499 ... 50.00x"; thấy "200 ... 5x.x"
# 2. Hoặc người dùng upload lại BRD_DoisoatTTOL.docx → "Phân tích" chạy ~54s rồi ra kết quả (không lỗi)
```

## Lưu ý: đây chỉ là gỡ tạm

Nâng timeout LB giúp BRD ~54s qua được, nhưng nếu BRD còn lớn hơn (analysis dài hơn, hoặc LLM chậm hơn) vẫn có thể vượt ngưỡng mới. **Fix bền vững phía app: chuyển phân tích sang bất đồng bộ (trả session ngay, đẩy kết quả qua SSE)** — đang được lập spec riêng. Khi fix app xong, request blocking dài sẽ biến mất hoàn toàn và timeout LB không còn là ràng buộc.

## Tham chiếu

- Endpoint: `services/api/routes_teams.py::create_from_requirement` (POST `/v1/teams/from-requirement`).
- LLM: `services/runtime/ai/job_analyzer.py` (model `claude-sonnet-4-6`, `max_tokens=4096`, tool_use, retry-once-on-empty).
- SSE đã có sẵn: `GET /v1/teams/{session_id}/stream` + `_emit_sse(..., "phase_complete", ...)`.
