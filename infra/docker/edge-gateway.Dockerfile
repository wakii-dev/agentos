# AgentOS Edge Gateway (device WSS fan-out, Rust/axum — ADR-0066).
#
# Build context is the REPO ROOT (scripts/deploy-fast.sh and install-all.sh both
# pass "$REPO_ROOT"), so every COPY path below is repo-relative.
#
# IMPORTANT layout constraint: services/edge-gateway/src/lib.rs pulls the
# generated contract in with
#   #[path = "../../../contracts/generated/rust/schemas.rs"] pub mod contracts;
# which resolves relative to src/, i.e. the REPO ROOT. The crate therefore only
# compiles when the repo's directory shape is preserved inside the image — hence
# the /build/services/edge-gateway + /build/contracts layout rather than a flat
# copy. (The crate deliberately keeps no copy of the schema; see
# docs/_handoff/…-stage-0d-edge-done.md §6.1.)

FROM rust:1-alpine AS build
# musl-dev: the C toolchain the `ring`/`cc`-style build scripts need. The
# resulting binary is statically linked against musl, so the runtime stage needs
# no libc at all.
RUN apk add --no-cache musl-dev
WORKDIR /build

# Dependency layer first: with only the manifests present, `cargo fetch` warms
# the registry cache so a source-only edit does not re-download the crate index.
COPY services/edge-gateway/Cargo.toml services/edge-gateway/Cargo.lock ./services/edge-gateway/
WORKDIR /build/services/edge-gateway
RUN cargo fetch --locked

# Sources + the generated contract (see the layout note above).
WORKDIR /build
COPY contracts/generated/rust ./contracts/generated/rust
COPY services/edge-gateway/src ./services/edge-gateway/src
WORKDIR /build/services/edge-gateway
# --locked: build exactly the pinned Cargo.lock; a drifted lockfile fails the
# build instead of silently resolving different crate versions.
# --bin edge-gateway: the crate also builds a lib; only the binary ships.
RUN cargo build --release --locked --bin edge-gateway \
    && test -x target/release/edge-gateway

FROM alpine:3.23 AS runtime
ENV TZ=Asia/Ho_Chi_Minh \
    # Mirrors the defaults in services/edge-gateway/src/config.rs so the image
    # runs standalone; the chart sets them explicitly as well.
    AGENTOS_EDGE_BIND_ADDR=0.0.0.0:8080 \
    AGENTOS_EDGE_LOG_LEVEL=info
# alpine ships no uid-1000 account; create one so HOME/$USER resolve and the
# chart's runAsUser: 1000 maps to a real passwd entry.
# `apk upgrade`: take Alpine's patched OS packages (zlib, musl, openssl) at build time
# (spec prod-devops-alignment R-7, #2267).
RUN apk upgrade --no-cache \
    && addgroup -g 1000 -S edge && adduser -u 1000 -S -G edge -H -s /sbin/nologin edge
COPY --from=build /build/services/edge-gateway/target/release/edge-gateway /usr/local/bin/edge-gateway

# Statically linked binary + no runtime writes anywhere (logs go to stdout), so
# the chart mounts the whole root filesystem read-only with no tmpfs at all.
USER 1000:1000

EXPOSE 8080
# Exec form so SIGTERM reaches the process and the bounded graceful drain in
# services/edge-gateway/src/server.rs runs.
CMD ["edge-gateway"]
