# v3-digital-workforce — Chặng 0d / agent `edge` (T-35, phần Edge Gateway) — DONE

> Task: skeleton `services/edge-gateway/` bằng Rust (tokio + axum) — **chỉ khung + test**.
> WSS `/edge/connect`, outbox per-device, lease Redis, revoke ≤ 5 s = **T-7**, cố ý KHÔNG có ở đây.
> Ngày: 2026-10-15 · Đọc trước: ADR-0066, ADR-0067, `contracts/README.md`, handoff `…-stage-0a-contracts-done.md` (O-5)
> Stage sau (T-7, T-10, chart/image) đọc mục **§5 Hợp đồng ở biên** + **§7 Việc còn mở**.

## 1. Exit gate — đã chạy, dán output

```
$ cd services/edge-gateway && cargo fmt --check && cargo clippy --all-targets -- -D warnings && cargo test
    Finished `dev` profile [unoptimized + debuginfo] target(s) in 0.16s
     Running unittests src/lib.rs
test result: ok. 11 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out
     Running unittests src/main.rs
test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out
     Running tests/contracts_edge_job.rs
test result: ok. 7 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out
     Running tests/http_surface.rs
test result: ok. 5 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out
     Running tests/server_lifecycle.rs
test result: ok. 2 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out
GATE_EXIT=0
```

**25 test / 0 fail / 0 warning** (fmt sạch; clippy `-D warnings` sạch, kể cả khi biên dịch module
generated). Toolchain: `cargo 1.99.0` · `rustc 1.99.0`.

### Chạy thật bằng binary (không chỉ test)

```
$ AGENTOS_EDGE_BIND_ADDR=8080 ./target/debug/edge-gateway ; echo $?
edge-gateway: AGENTOS_EDGE_BIND_ADDR=`8080` is not a host:port pair such as `0.0.0.0:8080`
1

$ AGENTOS_EDGE_BIND_ADDR=127.0.0.1:18099 AGENTOS_EDGE_SHUTDOWN_GRACE_SECS=5 ./target/debug/edge-gateway &
$ curl -sS -i http://127.0.0.1:18099/healthz | head -3
HTTP/1.1 200 OK
content-type: application/json
{"status":"ok","service":"edge-gateway","version":"0.1.0"}

$ curl -sS http://127.0.0.1:18099/metrics | grep -E '^agentos_edge' | head -3
agentos_edge_build_info{version="0.1.0"} 1
agentos_edge_http_request_duration_seconds_bucket{route="/healthz",le="0.005"} 1
agentos_edge_http_requests_total{method="GET",route="/healthz",status="200"} 1

$ kill -TERM %1 ; wait ; echo $?
INFO edge-gateway is listening addr=127.0.0.1:18099 version="0.1.0" drain_secs=5
INFO shutdown signal received; draining in-flight requests
INFO drain complete; edge-gateway stopped
INFO edge-gateway exited cleanly
0
```

### Test chứng minh được là ĐỎ khi gỡ (không phải "xanh một lần")

| Thử | Tác động | Kết quả |
|---|---|---|
| Bỏ nhánh `deadline` trong `server::serve` (await thẳng server) | drain không còn trần | `the_drain_window_bounds_a_request_that_never_finishes` **FAILED** — *"the drain window must cap the wait: Elapsed(())"* sau **5,10 s** (file đã restore, `cargo fmt --check` lại sạch) |
| Regenerate contract thêm kind thứ 6 (vd `op` quay lại) | phải chặn ở biên dịch | `every_kind_has_exactly_one_wire_name` có `match` **không có arm `_`** ⇒ không compile, không thể lọt im lặng |
| Đăng ký route kèm `/api/` | ingress strip ⇒ unreachable | `the_api_prefix_belongs_to_the_ingress_not_to_the_routes` giữ 404 cho `/api/healthz` |

## 2. Version đã verify (2026-10-15, `cargo search` + đọc source crate)

| Crate | Pin | Latest stable kiểm được | Ghi chú verify |
|---|---|---|---|
| `axum` | **0.8.9** | 0.8.9 | `cargo search axum`. Context7 `/tokio-rs/axum`: `Router::new().route(path, get(h))` + `axum::serve(listener, app).with_graceful_shutdown(signal)` là API hiện hành. **Đọc source 0.8.9** (`src/serve/mod.rs:151`, `:332`) xác nhận `with_graceful_shutdown(F: Future<Output=()>)` và `IntoFuture::Output = io::Result<()>` ⇒ code dùng `.into_future()` tường minh thay vì tin vào ví dụ README |
| `tokio` | **1.53.3** | 1.53.3 | `cargo search`. Context7 `/tokio-rs/tokio`: `signal::ctrl_c()` + `signal::unix::{signal, SignalKind::terminate}` là API hiện hành |
| `prometheus` | **0.14.0** | 0.14.0 | `cargo search`. Context7**không có** crate Rust này (chỉ có Prometheus server/JS client) ⇒ verify bằng **source thật**: `src/lib.rs:199–220` cho thấy `TextEncoder`/`TEXT_FORMAT` **không** bị gate feature (chỉ `ProtobufEncoder`/`PROTOBUF_FORMAT` gate `protobuf`) ⇒ `default-features = false` an toàn; `encode_utf8(&[MetricFamily], &mut String)` có ở `src/encoder/text.rs:33`. Đánh dấu **freshness = verified-by-source**, không phải `unverified` |
| `serde` / `serde_json` / `chrono` / `regress` | **1.0.229 / 1.0.154 / 0.4.45 / 0.12.0** | khớp | Đúng 4 dep mà O-5 (stage 0a) đã chỉ ra cho module generated |
| `thiserror` | **2.0.21** | 2.0.21 | 2.x là dòng hiện hành (không dùng 1.x đã cũ) |
| `tracing` / `tracing-subscriber` | **0.1.44 / 0.3.23** | khớp | `fmt()` + `with_max_level` |
| `tower` (dev) | **0.5.3** | 0.5.3 | `ServiceExt::oneshot` để chạy router in-process |

Tất cả **resolve đúng số đã pin** trong `Cargo.lock` (đã đối chiếu `grep` từng crate trong lock).
`edition = "2024"`, `rust-version = "1.85"` (module generated dùng `std::sync::LazyLock`, cần ≥ 1.80).

## 3. Files đã viết (đúng danh sách được phép — `git status` chỉ có `?? services/edge-gateway/`)

```
services/edge-gateway/Cargo.toml                 45 dòng
services/edge-gateway/Cargo.lock                      (cargo sinh, commit theo bin crate)
services/edge-gateway/.gitignore                  4   (/target — root .gitignore chưa có mục Rust nào)
services/edge-gateway/README.md                 156
services/edge-gateway/src/lib.rs                 56   (module map + mod contracts theo #[path])
services/edge-gateway/src/main.rs                60   (entrypoint, ExitCode, init logging)
services/edge-gateway/src/config.rs             263   (CHỖ DUY NHẤT đọc env + 6 test)
services/edge-gateway/src/metrics.rs            161   (registry agentos_edge_* + 3 test)
services/edge-gateway/src/app.rs                156   (router /healthz /metrics + middleware + 2 test)
services/edge-gateway/src/server.rs             167   (bind, serve, signal, drain có trần)
services/edge-gateway/tests/contracts_edge_job.rs  164  (7 test biên hợp đồng)
services/edge-gateway/tests/http_surface.rs     130   (5 test)
services/edge-gateway/tests/server_lifecycle.rs 141   (2 test socket thật)
```

Không chạm `contracts/` (`git status --porcelain contracts/` = rỗng — kiểm cả sau khi `cargo fmt`,
rustfmt **không** đi vào file generated), không chạm file nào ngoài `services/edge-gateway/**`.
Mọi file ≤ 500 LOC (file lớn nhất `config.rs` 263; test ≤ 800).

**Scan bảo mật:** `bash scripts/secret-scan.sh <12 file>` → `BLOCK=0 WARN=0 INFO=0 CLEAN`.
Chưa commit (theo yêu cầu).

## 4. Deliverables

| # | Yêu cầu | Trạng thái | Bằng chứng |
|---|---|---|---|
| 1 | `Cargo.toml` + `Cargo.lock` | ✅ | §2 — version pin + lock khớp |
| 2 | `src/config.rs` đọc `AGENTOS_EDGE_*` **một chỗ**, **fail-loud** | ✅ | 3 biến (`BIND_ADDR`, `SHUTDOWN_GRACE_SECS`, `LOG_LEVEL`); `grep -rn 'env::var\|std::env' src/` chỉ ra **duy nhất** `config.rs`; giá trị sai ⇒ exit 1 + nêu tên biến (§1); 6 test gồm "empty ≠ default" và "non-UTF-8" |
| 3 | `src/main.rs` + `src/app.rs`: `GET /healthz`, `GET /metrics` với metric `agentos_edge_*` | ✅ | §1 curl thật; 3 series `agentos_edge_build_info` / `_http_requests_total` / `_http_request_duration_seconds`; test `every_exported_series_uses_the_agentos_edge_prefix` chặn metric đặt sai tên |
| 4 | module `contracts` dùng `include!`/path (**KHÔNG copy**) | ✅ | `#[path = "../../../contracts/generated/rust/schemas.rs"] pub mod contracts;` trong `lib.rs`. **`include!` đã thử và KHÔNG được** (xem §6.1) |
| 5 | 1 test deserialize một `EdgeJob` mẫu | ✅ | `a_dispatched_job_deserialises_field_for_field` + `a_finished_job_survives_a_round_trip_without_losing_a_field` (so `serde_json::Value` 2 chiều ⇒ không field nào bị drop/đổi tên) |
| 6 | test kind `'op'` bị từ chối | ✅ | `the_op_kind_is_refused_inside_a_job` (assert `unknown variant` + `op` + `replay_web`) và `the_op_kind_is_refused_on_its_own`; cộng thêm guard biên dịch (§1) |
| 7 | graceful shutdown | ✅ | SIGTERM + Ctrl-C; drain có **trần** `AGENTOS_EDGE_SHUTDOWN_GRACE_SECS`; 2 test socket thật + mutation test đỏ (§1) |
| 8 | README | ✅ | `services/edge-gateway/README.md` — T-35 có gì / T-7 có gì, config, routes, metrics, contracts, deps, shutdown |

**Thêm (không trong yêu cầu, lý do ngắn):** (a) `tests/http_surface.rs` kiểm `/api/healthz` = 404 — ghim
luật ingress strip `/api` (ADR-0069), vì đăng ký sai prefix là lỗi *unreachable* không test nào khác bắt;
(b) label `route`/`method` **bị chặn cận** (`unmatched`/`other`) — label lấy thẳng từ request là lỗ
cardinality do người ngoài kích hoạt được; (c) test id sai pattern + unknown field — chứng minh ràng buộc
của schema còn sống sau codegen, đúng lớp lỗi "silent-wrong ở biên".

## 5. Hợp đồng ở biên — stage sau đọc mục này

| Biên | Phía này | Phía kia | Trạng thái |
|---|---|---|---|
| `edge-job.schema.json` | `edge_gateway::contracts::EdgeJob` (generated, **không copy**) | Cowork host (Rust), worker Python, portal TS | ✅ có test 2 chiều ở phía Rust gateway |
| `/healthz` | `{"status","service","version"}` — `service` = `edge-gateway`, `version` = `CARGO_PKG_VERSION` | probe k8s trong chart `agentos-edge-gateway` | ⬜ chart chưa có (xem O-2) |
| `/metrics` | text format `text/plain; version=0.0.4`, **mọi series `agentos_edge_*`** | scrape Prometheus / dashboard | ⬜ ServiceMonitor chưa có |
| route không prefix `/api/` | `/healthz`, `/metrics` đăng ký **để trần** | ingress rewrite `/api(/|$)(.*)` → `/$2` | ✅ có test ghim |
| `/edge/connect` (WSS) | **chưa có** | host Tauri | T-7 |

**Chỗ T-7 phải cắm vào, không được mở đường thứ hai:**
`config.rs` (thêm `AGENTOS_EDGE_SIGNING_KEY`, Redis — **required, không default**, vì gateway không verify
được thiết bị thì không được start) · `metrics.rs` (thêm series kết nối/lease/job vào **cùng registry**) ·
`app.rs` (route WSS, **default-DENY**) · `server.rs` (drain đã có trần — đúng thứ WSS cần).

## 6. Quyết định tự chọn (ghi để §Design/SDD cập nhật — B có thể bác)

1. **`#[path]` thay cho `include!`** — không phải lựa chọn phong cách: `include!` **không biên dịch được**
   file generated. Lý do đo được: `contracts/generated/rust/schemas.rs` mở đầu bằng *inner attribute*
   (`#![allow(clippy::redundant_closure_call)]`…) và rustc báo `error: an inner attribute is not permitted
   in this context` (4 lỗi) — inner attribute không hợp lệ trong macro expansion, nhưng **hợp lệ trong file
   module**. Hệ quả tốt kèm theo: `cargo fmt --check` **không** đi vào file generated (đã kiểm: `git status
   contracts/` rỗng sau `cargo fmt`), nên gate fmt của crate không đụng tài sản của `make contracts-check`;
   còn `#![allow(clippy::…)]` trong file vẫn áp dụng ⇒ `clippy -D warnings` xanh mà không phải tắt lint ở
   crate này. Đường dẫn `../../../contracts/...` tính từ `src/` (3 cấp), tương đương `../../contracts/...`
   tính từ crate root như orchestrator ghi.
2. **Thư mục `services/edge-gateway` (kebab)** theo orchestrator + rules §13.1 (tên thư mục repo = kebab
   ASCII). **ADR-0066/0067 và SDD §11.3 viết `services/edge_gateway/` (snake)** ⇒ **ADR/SDD cần sửa theo
   kebab** (cùng lớp bất nhất mà stage 0a §6.4 đã gặp với tên file schema). Tên package `agentos-edge-gateway`,
   tên bin `edge-gateway`, lib `edge_gateway` (Rust bắt buộc snake cho crate name).
3. **`BIND_ADDR` có default `0.0.0.0:8080`, nhưng giá trị sai ⇒ chết ngay.** Thiếu biến có default an toàn
   rõ ràng; *sai* giá trị thì không được âm thầm thay bằng default (một pod nhìn healthy mà sai là lỗi tốn
   hơn một lần restart). `LOG_LEVEL` không đọc `RUST_LOG` — một cấp log đến từ **một** chỗ.
4. **Drain có trần (`SHUTDOWN_GRACE_SECS`, 1–300, default 25)** chứ không chỉ `with_graceful_shutdown`.
   Lý do: service này sẽ giữ **kết nối dài** (T-7) — không có trần thì một kết nối không bao giờ xong giữ
   pod sống tới SIGKILL, trông như treo và mất dòng log exit sạch. Đây là phần "làm graceful shutdown cho
   đúng", không phải tính năng thêm; nếu B thấy thừa thì xoá được trong một chỗ (`server::serve`).
5. **Metric của skeleton chỉ là thứ đo được thật** (`build_info` + 2 series HTTP). Series kết nối/lease/job
   latency/error của ADR-0066 §8 thuộc T-7 — không dựng gauge rỗng để "trông đủ".
6. **Registry là instance, không phải `default_registry()` toàn cục** — để test dựng server và scrape mà
   không đụng nhau; T-7 thêm series vào **cùng** registry đó.
7. **`/healthz` và `/metrics` KHÔNG auth** (probe không mang token được, scrape đến từ trong namespace).
   ⚠️ **Kéo theo một ràng buộc cho người viết chart: ingress KHÔNG được expose `/metrics` ra ngoài** —
   `/metrics` là bản kiểm kê service. Đã ghi vào README + doc module `app.rs`.
8. **README viết bằng tiếng Anh** cho khớp láng giềng gần nhất (`contracts/README.md`); handoff tiếng Việt.
9. **`prometheus` `default-features = false`** để bỏ encoder protobuf (không ai scrape protobuf nữa) —
   đã verify trong source là `TextEncoder` không bị gate (§2).

## 7. Việc còn mở (giao stage sau — toàn bộ nằm NGOÀI danh sách file của tôi)

| # | Việc | Bằng chứng / vì sao | Giao cho |
|---|---|---|---|
| O-1 | **Gate Rust chưa tồn tại ở tầng repo**: `grep -niE 'cargo\|clippy\|rust' .githooks/pre-commit` = **0 dòng**, `.gitlab-ci.yml` = **0 dòng**, `scripts/lint-guardrails.sh` **không xử lý `.rs`** | Crate này tự xanh, nhưng **không có gì chặn người sau** làm nó đỏ. Đây chính là O-3 của stage 0a (phần Rust) | chủ `.githooks/pre-commit` + `.gitlab-ci.yml` (T-20/chặng 0c) |
| O-2 | Thiếu `infra/docker/edge-gateway.Dockerfile` + chart `infra/helm/agentos-edge-gateway/` (≥ 2 replica, ingress `/edge` WSS timeout dài) + ns `agentos` | Phần deploy của T-35; `readOnlyRootFilesystem`/`runAsNonRoot` + **không** expose `/metrics` (xem §6.7) | agent chart/deploy của T-35 |
| O-3 | **`.dockerignore` chưa có `target/`**: `grep -niE 'target\|cargo' .dockerignore` = 0 dòng | `services/edge-gateway/target` (hàng trăm MB) sẽ lọt vào build context của mọi image ⇒ build chậm, `kind load` chậm. Cùng lớp lỗi với luật `.dockerignore` của repo v2 | chủ `.dockerignore` |
| O-4 | Ngân sách kích thước file cho `.rs` chưa được máy enforce | `lint-guardrails.sh` chỉ biết `.py/.ts/.tsx`. Tôi tự giữ ≤ 500 LOC/file (lớn nhất 263) | chủ `scripts/lint-guardrails.sh` |
| O-5 | OTel `trace_id` xuyên tầng (BFF → core → worker → **edge**) | ADR-0067 §2.4. Skeleton chỉ có `tracing` (log) + `/metrics`; chưa có exporter OTel, chưa nhận/propagate `traceparent` — **cố ý**, vì chuỗi chỉ kiểm được khi có ≥ 2 service chạy | task OTel xuyên tầng (cùng BFF T-36) |
| O-6 | Ledger `docs/techdebt/TECHDEBT.md`: 1 dòng P3 cho **bất nhất tên thư mục** `edge-gateway` (kebab, thực tế) vs `edge_gateway` (ADR-0066/0067, SDD §11.3) | Xem §6.2. Tôi không sửa ledger vì ngoài danh sách file | chủ ledger / stage tích hợp |
| O-7 | Khi T-7 thêm WSS: `axum` cần feature **`ws`** (hiện dùng default features, **không** gồm `ws`) | Kiểm được: `axum/Cargo.toml` để `ws` là feature optional | T-7 |

## 8. Lệnh cho stage sau

```bash
export PATH="$HOME/.cargo/bin:$PATH"
cd services/edge-gateway
cargo fmt --check && cargo clippy --all-targets -- -D warnings && cargo test   # gate của crate
cargo run                                                                       # 0.0.0.0:8080
AGENTOS_EDGE_BIND_ADDR=127.0.0.1:8099 cargo run
```

Luật khi đổi shape hợp đồng: **sửa `contracts/` trước → `make contracts-gen` → sửa cả hai phía của biên
trong CÙNG một MR.** Crate này không chứa bản sao nào của schema, nên gen lại là đủ; nếu `cargo test` đỏ
sau khi gen thì đó là **tín hiệu đúng** (ràng buộc đổi), không phải test cần nới.
