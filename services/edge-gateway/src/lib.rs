//! AgentOS Edge Gateway — the server end of the outbound device channel.
//!
//! A user workstation dials **out** to this service over WSS and is handed work
//! from a per-device outbox; the server never opens a connection into a
//! workstation (ADR-0066). This crate is the T-35 skeleton of that service: the
//! process, its configuration, its health and metric surface, and the generated
//! contract types. The channel itself — WSS, Keycloak + EdDSA device
//! authentication, the Redis lease, the per-device outbox and revocation
//! within 5 s — is T-7 and is deliberately absent here.
//!
//! Layout:
//!
//! | Module | Owns |
//! |---|---|
//! | [`config`] | every read of the environment, once |
//! | [`metrics`] | the `agentos_edge_*` registry |
//! | [`app`] | the HTTP routes |
//! | [`server`] | bind, serve, graceful shutdown |
//! | [`contracts`] | generated wire types, included from `contracts/` |

pub mod app;
pub mod config;
pub mod metrics;
pub mod server;

/// The wire contract — the generated file at
/// `contracts/generated/rust/schemas.rs`, read **in place**.
///
/// It is declared with `#[path]` rather than copied: `contracts/` is the single
/// source of truth for every shape that crosses a language boundary
/// (ADR-0067 §2) — the job handed to a workstation, the frames on the device
/// channel, the signed policy pack — and a second copy is exactly the drift
/// that directory exists to prevent. Regenerate with `make contracts-gen`;
/// `make contracts-check` regenerates and fails on any diff.
///
/// `include!` does not work here: the generated file opens with inner
/// attributes (`#![allow(clippy::…)]`) and those are rejected inside a macro
/// expansion, while a module file may carry them.
///
/// The generated code needs `serde`, `serde_json`, `chrono` and `regress`
/// (handoff `v3-digital-workforce-stage-0a-contracts-done.md`, O-5); those are
/// direct dependencies of this crate for that reason alone.
///
/// Note that a newtype such as `EdgeJobId` validates its JSON Schema `pattern`
/// while deserialising, so a malformed id is refused at the boundary instead of
/// travelling inward as an ordinary string.
#[path = "../../../contracts/generated/rust/schemas.rs"]
pub mod contracts;

/// Name reported by `/healthz` and used in logs. Matches the Helm release and
/// the directory name (`agentos-edge-gateway` / `services/edge-gateway`).
pub const SERVICE_NAME: &str = "edge-gateway";

/// Package version, substituted by Cargo at compile time. This is build
/// metadata, not runtime configuration — see the note in [`config`].
pub const VERSION: &str = env!("CARGO_PKG_VERSION");
