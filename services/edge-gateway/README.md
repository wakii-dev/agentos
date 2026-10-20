# services/edge-gateway — the device channel, server side

A user workstation dials **out** to this service and is handed work from a
per-device outbox; the server never opens a connection into a workstation
(ADR-0066). Rust + tokio + axum, because this layer is fan-out over many
long-lived connections (ADR-0066 §"Cập nhật quyết định" 1, ADR-0067 §1).

**Trạng thái (2026-10-19): triển khai T-7, có test.** `cargo test --offline` → **74 passed / 0 failed**
(52 lib + 7 `contracts_edge_job` + 8 `edge_connect` + 5 `http_surface` + 2 `server_lifecycle`).
Bề mặt đã có:

| Đã có (T-7, test xanh) | Ghi chú |
|---|---|
| process, config, logging; `GET /healthz`, `GET /metrics` | `app.rs`, `metrics.rs` |
| WSS `GET /edge/connect` + authorize trước upgrade | `app.rs:95`, `app.rs:168` |
| Ed25519 challenge → `hello` → policy pack ký → outbox pull → job report | `channel.rs`, `auth.rs` |
| revocation ≤5 s; frame bounded (1 MiB/512 KiB/2 MiB, compile-time assert) | `channel.rs:1-60` |
| `seq` server→máy do core cấp (theo máy, D-6); `resume` khi nối lại (gửi lại job `leased` theo seq gốc, `hello.resume_from` từ core); `ack` hai chiều; lỗi core khi report ⇒ giữ socket (M8); đẩy `policy_pack` khi version đổi (A3); 403 + `X-Edge-Refusal: revoked\|not_owner\|unknown` trước upgrade (A5) | `core.rs`, `channel.rs`, `app.rs::refusal_response`; hợp đồng `docs/_handoff/device-real-machine-mac.md` §4 |
| generated contract types + boundary tests; graceful shutdown | `tests/*.rs` |

Còn lại (ngoài crate này): E2E chặng native-messaging với Chrome thật (DE-1, kiểm tay).

## Run

```bash
export PATH="$HOME/.cargo/bin:$PATH"
cd services/edge-gateway

cargo run                                   # 0.0.0.0:8080
AGENTOS_EDGE_BIND_ADDR=127.0.0.1:8099 cargo run

curl -s http://127.0.0.1:8099/healthz       # {"status":"ok",...}
curl -s http://127.0.0.1:8099/metrics        # agentos_edge_*
```

## Check (the gate this crate must pass)

```bash
cargo fmt --check
cargo clippy --all-targets -- -D warnings
cargo test
```

## Configuration

Every environment read lives in `src/config.rs` and nowhere else, so this table
is the complete list of knobs.

| Variable | Default | Accepted |
|---|---|---|
| `AGENTOS_EDGE_BIND_ADDR` | `0.0.0.0:8080` | `host:port` |
| `AGENTOS_EDGE_SHUTDOWN_GRACE_SECS` | `25` | whole seconds, 1–300 |
| `AGENTOS_EDGE_LOG_LEVEL` | `info` | `off` `error` `warn` `info` `debug` `trace` |

Reading is fail-loud. A variable that is **absent** takes its default; a
variable that is **present and unusable** — malformed, out of range, or empty —
aborts startup with the variable name and the offending value:

```
$ AGENTOS_EDGE_BIND_ADDR=8080 cargo run
edge-gateway: AGENTOS_EDGE_BIND_ADDR=`8080` is not a host:port pair such as `0.0.0.0:8080`
$ echo $?
1
```

The alternative — quietly falling back to `0.0.0.0:8080` — produces a pod that
looks healthy and is wrong, which is the failure mode worth paying a restart to
avoid. `RUST_LOG` is deliberately ignored: a level comes from one place.

T-7 adds `AGENTOS_EDGE_SIGNING_KEY` (the EdDSA key for device credentials) and
the Redis address here, as **required** values with no default — a gateway that
cannot verify a device must not start.

## HTTP surface

| Route | Returns |
|---|---|
| `GET /healthz` | `200 {"status":"ok","service":"edge-gateway","version":"…"}` |
| `GET /metrics` | `200` Prometheus text format, `text/plain; version=0.0.4` |

Paths are registered **bare**. The ingress rewrites `/api(/|$)(.*)` to `/$2`,
so `/healthz` is reached at `/api/healthz` from outside; registering
`/api/healthz` here would make it unreachable, and a test pins that down.

**Neither route is authenticated.** That is deliberate and bounded — a probe
cannot carry a token and a scrape comes from inside the namespace — with one
consequence for whoever writes the chart: **the ingress must not expose
`/metrics` publicly.** `/healthz` is harmless; `/metrics` is an inventory of the
service. The device channel in T-7 is the opposite: default-DENY.

## Metrics

Every series is named `agentos_edge_*` (ADR-0066 §8, ADR-0069 §6) and lives in
one registry owned by the application state — not the crate-global default one,
so tests can scrape a server without colliding.

| Metric | Type | Labels |
|---|---|---|
| `agentos_edge_build_info` | gauge, always 1 | `version` |
| `agentos_edge_http_requests_total` | counter | `route`, `method`, `status` |
| `agentos_edge_http_request_duration_seconds` | histogram | `route` |

Label values are a bounded set on purpose. `route` is the *matched* route, so a
request to `/wp-login.php` is counted as `route="unmatched"` rather than minting
a series per path somebody probes, and an invented HTTP verb is folded onto
`method="other"`. Unbounded labels are a memory exhaustion bug an outsider gets
to trigger.

## Contracts

`src/lib.rs` declares the generated types with `#[path]`:

```rust
#[path = "../../../contracts/generated/rust/schemas.rs"]
pub mod contracts;
```

The file is read **in place, never copied** — `contracts/` is the single source
of truth for every shape that crosses a language boundary (ADR-0067 §2), and a
second copy is the drift that directory exists to prevent. Regenerate with
`make contracts-gen` from the repository root; `make contracts-check`
regenerates and fails on any diff.

`include!` does not work for this file: it opens with inner attributes
(`#![allow(clippy::…)]`) and those are rejected inside a macro expansion, while
a module file may carry them.

`tests/contracts_edge_job.rs` asserts the constraints survived code generation —
the kind enum with **no `op`** (ADR-0066 §7: no interpreter is installed on a
user machine, so deterministic operations run on the cluster), the `ej_…` /
`dev_…` id patterns, the closed object, and a round trip that loses no field.
One of those tests has no `_` match arm, so regenerating with a sixth job kind
stops it compiling instead of letting the new kind through unnoticed.

## Dependencies

Versions were resolved with `cargo search` on 2026-10-15, pinned in
`Cargo.toml` and locked in `Cargo.lock`.

| Crate | Version | Why |
|---|---|---|
| `axum` | 0.8.9 | HTTP surface; `serve().with_graceful_shutdown()` |
| `tokio` | 1.53.3 | runtime, `TcpListener`, SIGTERM |
| `prometheus` | 0.14.0 | registry + text exposition (`default-features = false` drops the protobuf encoder) |
| `serde`, `serde_json`, `chrono`, `regress` | 1.0.229, 1.0.154, 0.4.45, 0.12.0 | required by the generated contract module |
| `thiserror` | 2.0.21 | typed startup errors |
| `tracing`, `tracing-subscriber` | 0.1.44, 0.3.23 | logging |

## Shutdown

SIGTERM or Ctrl-C stops the listener and lets in-flight requests finish, then
the drain is **capped** by `AGENTOS_EDGE_SHUTDOWN_GRACE_SECS`. The cap matters
for a service that will hold long-lived connections: without it one connection
that never completes keeps the pod alive until SIGKILL, which reads as a hang
and loses the clean-exit log line. `tests/server_lifecycle.rs` holds a 30-second
request open and asserts shutdown does not wait for it.
