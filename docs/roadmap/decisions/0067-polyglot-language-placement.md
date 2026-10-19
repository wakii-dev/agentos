# ADR-0067 — Đa ngôn ngữ có kỷ luật: Python cho lõi/AI/workflow · TypeScript cho UI + BFF + extension · Rust cho Edge Gateway + shell desktop/mobile; contract-first; tối đa 3 ngôn ngữ, ngôn ngữ thứ 4 cần ADR + số đo

**Status:** Proposed — chờ B duyệt cùng `approve spec v3-digital-workforce`
**Date:** 2026-10-14
**Decider:** KhoiPD (B — Builder, CTO)
**Author (M — Maker):** agent (Claude Code)
**Approver (A):** **KhoiPD (CTO)** — ⬜ chờ ký **Responsible AI Checklist** (`docs/governance/responsible-ai-checklist.md`) trước merge; miễn RAI phải ghi trong một ADR riêng (rules §11).
**BMAD Delegation Level:** **L3** (quyết định nền tảng: chạm mọi tầng, CI, guardrail, vận hành và năng lực đội dài hạn)
**Affected pillars / streams:** Pillar 03 (`services/ui-v2`, BFF) · Pillar 04 (core Python, Edge Gateway Rust) · Pillar 05 (CI/CD, image, chart) · Pillar 06 (guardrail, observability)
**Related plan(s):** SoT `docs/_handoff/v3-digital-workforce-decisions-2026-10-14.md` §3 · baseline `docs/_handoff/enterprise-scale-25k-stage-2-perf-done.md` · ADR-0059 (client), ADR-0066 (Edge Gateway), ADR-0068 (BFF), ADR-0069 (deployment mới)
**Reuse strategy:** ADOPT công cụ sẵn có của từng tầng (Granian cho ASGI, Fastify cho BFF, Tauri cho shell, tokio/axum cho WSS); **không** viết lại tầng nào chỉ vì ngôn ngữ.

---

## Context

v3 (AgentOS) là **deployment mới** (ADR-0069) nên lần đầu có cơ hội chọn ngôn ngữ **theo tầng** thay vì kéo theo quán tính. Hai nhóm sự thật buộc phải nói rõ ngôn ngữ nào ở đâu:

**(1) Số đo của tầng Python hiện tại** — `docs/_handoff/enterprise-scale-25k-stage-2-perf-done.md` (đo thật trên kind qua ingress, 2026-10-12):

| Hạng mục | Số đo | Nguyên nhân giới hạn |
|---|---|---|
| Thông lượng | **~5,3 rps/pod** (2 pod ⇒ 10,7 rps @ c8; TTFF p95 1,4 s) | **một event-loop uvicorn pegs một core** (limit 1500m) |
| Thêm pod | 4 pod ⇒ 15,6 rps (**sublinear**) | **mất cân bằng LB ingress** (keepalive ghim ~3/6 pod) — config, không phải ngôn ngữ |
| Knee ở 70 rps | pool DB 20/20, **195 acquire-timeout** | **waiter của singleflight giữ connection** (TD-0316) — thiết kế, không phải ngôn ngữ |
| Crash ở 24 rps | **1 × SIGSEGV** → pod restart, 2,27 % 5xx | **race trong `services/api/_kb_turn_conn.py::_ParkingConn._park`** (không concurrency-safe) — lỗi code, không phải ngôn ngữ |
| Dedup câu giống nhau | 3 395 lượt → 6 lần tính (566:1), **0 × 503** | harness hoạt động đúng |

⇒ **Nghẽn đo được là event-loop đơn tiến trình, pool DB, race và cấu hình LB — KHÔNG phải "Python chậm".** Phần lớn sửa được bằng **nhiều worker/pod** (Granian), sửa race, trả connection trước khi chờ singleflight. Đây là lý do **không** port lõi sang Rust.

**(2) Có những tầng Python không với tới được:** shell desktop **và mobile** (Tauri 2 — Rust, ADR-0059); extension trình duyệt MV3 (**bắt buộc** là JS/TS); lớp **same-origin cookie** cho web để token không nằm trong trình duyệt (ADR-0068 — sự thật đã verify: `services/ui-v2/src/lib/authToken.ts:6` lưu bearer ở `localStorage` key `agentops-v2.token`); fan-out **WSS nhiều kết nối dài** của Edge Gateway (ADR-0066).

Nguy cơ phải chặn ngay từ ADR này: **polyglot trôi** — mỗi lát việc một ngôn ngữ, mỗi ngôn ngữ một bộ guardrail khác nhau, hợp đồng giữa các tầng lệch âm thầm (đúng lớp lỗi "silent-wrong ở biên" mà rules §0/§8.5 cấm).

## Decision

### 1. Bảng tầng → ngôn ngữ (MUST)

| Tầng | Ngôn ngữ / runtime | Ghi chú |
|---|---|---|
| Web UI · WebView Cowork/mobile | **TypeScript + React** (`services/ui-v2`) | một cây FE duy nhất, build thêm target desktop/mobile |
| **BFF (token-handler + ghép dữ liệu theo màn hình + relay SSE)** | **TypeScript · Node · Fastify** | ADR-0068. **KHÔNG** logic nghiệp vụ, **KHÔNG** gọi LLM, **KHÔNG** tự kiểm quyền thay core |
| Domain API · AI harness · Temporal worker · op/replay server | **Python** | giữ nguyên: ecosystem AI/eval/pandas-polars, Temporal Python SDK đã chạy production |
| HTTP server của core | **Python + Granian** (nhiều worker/pod) thay uvicorn | msgspec/orjson ở đường nóng; polars ưu tiên; **profile `py-spy` trước khi tối ưu** |
| **Edge Gateway** (WSS outbound, lease, outbox per-device) | **Rust (tokio + axum)** | ADR-0066 |
| MCP gateway công ty | **agentgateway (Rust)** hoặc **ContextForge (Python)** | ADR-0061 — spike chọn; cả hai ngôn ngữ đều trong danh sách cho phép |
| Shell desktop/mobile (host) + desktop automation + file/grant | **Rust · Tauri 2** | ADR-0059; Windows qua crate `windows` (UIA/COM), macOS AX |
| Điều khiển trình duyệt | **TypeScript** — extension MV3 + native messaging | ADR-0059 |
| **Sidecar Python trên máy** | **KHÔNG CÓ** | bỏ hẳn (ADR-0059 A6): op xác định chạy ở **server** |

### 2. Luật polyglot (MUST)

1. **Đúng 3 ngôn ngữ ở backend/nền tảng: Python · TypeScript · Rust.** **Không thêm Go.** **Ngôn ngữ thứ 4 phải có ADR riêng kèm số đo** chứng minh ngôn ngữ hiện có không làm được (không phải "sẽ nhanh hơn").
2. **Contract-first** — hợp đồng giữa các tầng là **OpenAPI + JSON Schema đặt trong repo** và là **nguồn sự thật duy nhất**: sinh client TS bằng `openapi-typescript`, type Rust bằng `serde`, model Python bằng `pydantic`; **CI fail khi code lệch schema**. Mọi frame WSS/native-messaging/edge-job/policy-pack đều có schema (`edge_job.schema.json`, `desktop_policy.schema.json` — ADR-0066).
3. **Guardrail ngang nhau cho cả 3** — `ruff` (Python) · `eslint` (TS) · `clippy` (Rust); cùng ngân sách kích thước file; cùng luật **config tập trung** (không đọc env rải rác); **pre-commit chạy cho cả 3** (khuôn `.githooks/pre-commit` + `scripts/lint-guardrails.sh` hiện có, mở rộng thêm nhánh Rust).
4. **Observability xuyên tầng** — OTel trace **BFF → core → worker → edge** cùng một `trace_id`; **mọi service expose `/metrics`** từ ngày đầu; mỗi lời gọi ra ngoài có latency metric + error counter.
5. **Mỗi tầng một ngôn ngữ, không trộn trong một tầng** — không viết "một ít Rust" trong core Python để tối ưu cục bộ, không viết logic nghiệp vụ trong BFF TS. Tối ưu trong tầng Python đi theo thứ tự: **đo (`py-spy`) → nhiều worker → msgspec/orjson/polars → thuật toán**; chỉ khi cả 4 bước không đạt mới bàn đổi tầng.
6. **Granian thay uvicorn ở core** với cấu hình đã verify (Context7, 2026-10-14): `workers` = **tiến trình** có interpreter riêng (cách thoát khỏi trần một event-loop); **`blocking_threads > 1` KHÔNG được hỗ trợ trên ASGI/RSGI** (Granian raise `ConfigurationError`) ⇒ scale bằng **workers**, không bằng blocking threads; `runtime_threads` là thread Rust cho network I/O (hiếm khi là nghẽn); Granian **cảnh báo khi `workers > số core`**; nếu bật `workers_lifetime`/`workers_rss` trên Linux thì cần `sysctl net.ipv4.tcp_migrate_req=1` để không reset connection đang chờ khi worker respawn.
7. **Số pod/worker không che lỗi code**: ba finding của baseline (race `_park`, waiter singleflight giữ connection, LB ingress mất cân bằng) MUST được sửa/ghi nợ **trước** khi coi thông lượng là bài toán hạ tầng.

### 3. Phiên bản đã verify (và chưa verify)

| Thành phần | Phiên bản | Trạng thái verify (2026-10-14) |
|---|---|---|
| Fastify | **5.12.7** | ✅ `npm view fastify version` |
| `openid-client` | **6.8.8** | ✅ `npm view openid-client version` |
| `openapi-typescript` | **7.13.0** | ✅ `npm view openapi-typescript version` |
| `@tauri-apps/cli` | **2.12.2** | ✅ `npm view @tauri-apps/cli version` |
| Granian | 2.8.4 (theo SoT) | ⚠️ **unverified** — `pip index versions granian` trên máy dev trả **2.5.7**; pin lúc cài, verify lại trên index CI |
| msgspec | 0.22.0 (theo SoT) | ⚠️ **unverified** — `pip index versions msgspec` trả **0.20.0** |
| orjson | 3.13.0 (theo SoT) | ⚠️ **unverified** — `pip index versions orjson` trả **3.11.5** |
| Temporal Rust SDK | GA 2026-09-23 (theo SoT) | ⚠️ **unverified** trong lượt này |
| Playwright binding Rust chính thức | không có (theo SoT) | ⚠️ **unverified** trong lượt này |
| Tauri 2 (CSP, capabilities, `AppManifest::commands`, `fs scope.allow_directory`, dialog từ Rust) | — | ✅ Context7 `/tauri-apps/tauri-docs` |
| Granian (workers/threads, `blocking_threads` ASGI, respawn sysctl) | — | ✅ Context7 `/emmett-framework/granian` |
| `@fastify/cookie` (`httpOnly`, `secure:'auto'`, `signed`, `__Host-`) | — | ✅ Context7 `/fastify/fastify-cookie` |

Luật: **pin phiên bản trong lockfile/requirements lúc cài**, và mục nào còn `unverified` thì MR đầu tiên chạm nó phải verify lại và sửa bảng này.

## Consequences

### Positive
- Mỗi tầng dùng công cụ đúng việc: token không nằm trong trình duyệt (TS/BFF), WSS fan-out và automation máy trạm (Rust), AI/eval/workflow (Python) — không tầng nào phải "uốn" ngôn ngữ.
- Trần một event-loop được phá bằng **nhiều worker/pod** (Granian) chứ không bằng viết lại — rẻ hơn nhiều bậc so với port lõi.
- Contract-first + guardrail ngang nhau biến polyglot thành chi phí **có kiểm soát**, và chặn lớp lỗi lệch shape ở biên (rules §8.5).

### Negative
- **CI dài hơn, image nhiều hơn**: thêm toolchain Rust (clippy/test/build) và Node (BFF) vào pipeline; thời gian build + dung lượng registry tăng.
- **Năng lực đội**: cần người đọc/sửa được Rust khi Edge Gateway hoặc host Tauri lỗi; bus-factor theo tầng phải theo dõi.
- Codegen trở thành đường tới hạn: schema đổi ⇒ phải sinh lại 3 phía trong cùng MR; CI lệch schema sẽ **chặn** merge (đúng ý đồ, nhưng làm chậm MR cẩu thả).
- Một lát logic đặt sai tầng (ví dụ nghiệp vụ lọt vào BFF) khó phát hiện hơn so với kiến trúc một ngôn ngữ ⇒ review MR phải kiểm "đúng tầng" như một tiêu chí.

### Neutral
- MCP gateway công ty có thể là Rust hoặc Python (ADR-0061) mà không vi phạm ADR này.
- v2 (`services/ui` React + core Python) không bị ảnh hưởng: nó chạy tới khi tắt (ADR-0069).

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | **Port toàn bộ lõi sang Rust** | Nghẽn đo được **không** do ngôn ngữ (event-loop đơn tiến trình, pool DB, race `_park`, LB ingress — xem Context); mất ecosystem AI/eval/pandas-polars; Temporal Rust SDK mới GA (theo SoT, `unverified`) so với Python SDK đang chạy production; Playwright **không** có binding Rust chính thức (theo SoT) — mà record/replay là lõi sản phẩm. Chi phí viết lại lớn, lợi ích chưa đo được ở tầng đang nghẽn. |
| A2 | **Thêm Go** cho Edge Gateway/BFF | Ngôn ngữ **thứ 4** (ngoài Python/TS/Rust) chỉ để làm việc mà Rust đã làm (và Rust đã bắt buộc có vì Tauri) ⇒ thêm toolchain, thêm guardrail, thêm bus-factor, **không** thêm năng lực. |
| A3 | **Everything-Python** (kể cả shell, extension, edge) | Không khả thi về mặt kỹ thuật: extension MV3 **phải** là JS/TS; Tauri host là Rust; lớp cookie same-origin cho web cần một tầng cạnh trình duyệt (ADR-0068); fan-out WSS trên event-loop Python chạm đúng trần 5,3 rps/pod đã đo. |
| A4 | **Giữ uvicorn một worker, chỉ thêm pod** | Baseline cho thấy thêm pod **sublinear** (2→10,7; 4→15,6 rps) vì LB ingress ghim keepalive, và pod thứ 3 trở đi còn kích hoạt race `_park` ⇒ scale ngang mà không có nhiều worker/pod là mua pod để trả tiền cho CPU rỗi. |
| A5 | **Polyglot tự do** (mỗi lát dùng ngôn ngữ thuận tay) | Không có hợp đồng chung ⇒ lệch shape ở biên; guardrail không đều ⇒ chất lượng theo tâm trạng; đây chính là thứ ADR này tồn tại để chặn. |

## Implementation Tasks

### Nền tảng hợp đồng (contract-first)
- `contracts/` (**mới**, hoặc thư mục tương đương chốt ở MR đầu): OpenAPI của core + `edge_job.schema.json` + `desktop_policy.schema.json` + schema native-messaging; script sinh TS (`openapi-typescript`) / Rust (serde) / Python (pydantic); **CI gate**: sinh lại ⇒ `git diff` phải rỗng.

### Core Python
- Đổi entrypoint sang **Granian** (chart/Deployment của `agentos-api`, ADR-0069): `workers = f(CPU limit)`, `blocking_threads = 1` (ASGI), `runtime_threads` mặc định; đo lại capacity bằng `services/runtime/ai/eval/kb_load_test.py` (hiện có) và so với baseline ~5,3 rps/pod.
- Sửa 3 finding baseline trước khi chốt số: race `services/api/_kb_turn_conn.py::_ParkingConn._park`; trả connection trước khi chờ singleflight (TD-0316); cấu hình LB ingress (`load-balance: ewma` / giảm upstream keepalive).
- msgspec/orjson ở đường nóng, polars cho biến đổi bảng; `py-spy` profile **trước** mọi tối ưu.

### BFF TypeScript
- ADR-0068 (Fastify 5.12.7 + `openid-client` 6.8.8).

### Rust
- `services/edge_gateway/` (ADR-0066), `apps/cowork/` host + automation (ADR-0059).

### CI / guardrail
- `.gitlab-ci.yml` (hiện có): thêm job `clippy` + `cargo test` + build TS BFF; `scripts/lint-guardrails.sh` (hiện có) mở rộng cho Rust/TS BFF; `.githooks/pre-commit` (hiện có) chạy lint theo ngôn ngữ của file staged.
- `/metrics` cho BFF và Edge Gateway; OTel propagation xuyên 4 chặng (test contract một `trace_id` đi hết chuỗi).

### Documentation
- `docs/conventions/polyglot-architecture.md` (**mới**): bảng tầng→ngôn ngữ, luật contract-first, thứ tự tối ưu, điều kiện để xin ngôn ngữ thứ 4.

## References

- SoT quyết định: `docs/_handoff/v3-digital-workforce-decisions-2026-10-14.md` §3
- Baseline hiệu năng (đo thật): `docs/_handoff/enterprise-scale-25k-stage-2-perf-done.md`
- Context7 (2026-10-14): `/emmett-framework/granian` (workers/threads, `blocking_threads` trên ASGI, respawn + `tcp_migrate_req`), `/tauri-apps/tauri-docs` (CSP, capabilities, fs scope, dialog), `/fastify/fastify-cookie` (cookie an toàn)
- `npm view` (2026-10-14): fastify 5.12.7 · openid-client 6.8.8 · openapi-typescript 7.13.0 · @tauri-apps/cli 2.12.2 · `pip index versions` (máy dev): granian 2.5.7 · msgspec 0.20.0 · orjson 3.11.5
- Related ADRs: **0059** (client), **0066** (Edge Gateway), **0068** (BFF), **0069** (deployment mới), 0061 (MCP gateway), 0057 (self-host model)
