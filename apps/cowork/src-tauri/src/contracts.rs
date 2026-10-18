//! The wire contract — the generated file at
//! `contracts/generated/rust/schemas.rs`, read **in place**.
//!
//! Declared with `#[path]` rather than copied, for the same reason
//! `services/edge-gateway/src/lib.rs` does it: `contracts/` is the single source
//! of truth for every shape that crosses a language boundary (ADR-0067 §2) — the
//! job handed to this machine, the frames on the device channel, the signed
//! policy pack. A second copy in this crate is exactly the drift that directory
//! exists to prevent. Regenerate with `make contracts-gen`; `make
//! contracts-check` regenerates and fails on any diff.
//!
//! `include!` does not work here: the generated file opens with inner attributes
//! (`#![allow(clippy::…)]`) and those are rejected inside a macro expansion,
//! while a module file may carry them.
//!
//! The generated code needs `serde`, `serde_json`, `chrono` and `regress`;
//! those are direct dependencies of this crate for that reason alone.
//!
//! Note that a newtype such as `EdgeJobId` validates its JSON Schema `pattern`
//! while deserialising, so a malformed id is refused at the boundary instead of
//! travelling inward as an ordinary string. That is why the host parses an
//! inbound frame into these types *before* acting on it.

#[path = "../../../../contracts/generated/rust/schemas.rs"]
pub mod schemas;

pub use schemas::{
    EdgeFrame, EdgeFrameAck, EdgeFrameApprovalRequest, EdgeFrameApprovalResult, EdgeFrameAuth,
    EdgeFrameChallenge, EdgeFrameEffect, EdgeFrameHeartbeat, EdgeFrameHello, EdgeFrameJob,
    EdgeFramePolicyPack, EdgeFrameRevoke, EdgeFrameSeq, EdgeJob, EdgeJobKind, EdgeJobResultRef,
    EdgeJobStatus, PolicyPack, PolicyPackGrant, PolicyPackGrantMode,
};

#[cfg(test)]
mod tests {
    //! The generated enums must admit every value the contract admits.
    //!
    //! Driven by the contract FILE rather than a list repeated here, so the
    //! failure mode this closes cannot come back: the server widened
    //! `runs.status` with `awaiting_login` (v3-teach-byot O-5) and the generated
    //! clients were not regenerated, which left `ChatCardPhase` without the
    //! variant — a `run_status` card about a parked shift would then fail to
    //! deserialise on this side instead of being shown to the person who has to
    //! sign in. A phase added to `contracts/schemas/chat-card.schema.json`
    //! without `make contracts-gen` is red here.
    use super::schemas::ChatCardPhase;
    use std::path::PathBuf;

    /// `run_status.phase` as the contract declares it.
    fn contract_phases() -> Vec<String> {
        let path = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("../../../contracts/schemas/chat-card.schema.json");
        let raw = std::fs::read_to_string(&path)
            .unwrap_or_else(|e| panic!("cannot read {}: {e}", path.display()));
        let doc: serde_json::Value = serde_json::from_str(&raw).expect("contract is JSON");
        let branches = doc["oneOf"].as_array().expect("the union is a oneOf");
        let card = branches
            .iter()
            .find(|b| b["properties"]["card"]["enum"][0] == "run_status")
            .expect("the union carries a run_status card");
        let phases = card["properties"]["phase"]["enum"]
            .as_array()
            .expect("phase is a bounded enum")
            .iter()
            .map(|v| v.as_str().expect("a phase is a string").to_string())
            .collect::<Vec<_>>();
        assert!(
            !phases.is_empty(),
            "the contract declares at least one phase"
        );
        phases
    }

    #[test]
    fn every_phase_in_the_contract_deserialises() {
        for phase in contract_phases() {
            let parsed: ChatCardPhase = serde_json::from_value(serde_json::json!(phase))
                .unwrap_or_else(|e| {
                    panic!("ChatCardPhase has no variant for {phase:?} ({e}) — run `make contracts-gen`")
                });
            // Round trip: the wire value survives both directions, so a renamed
            // variant cannot quietly change what goes back out.
            assert_eq!(parsed.to_string(), phase);
        }
    }

    #[test]
    fn a_parked_shift_waiting_for_a_login_is_one_of_them() {
        // The specific value F3 was about, named so the regression has a test of
        // its own and not only the loop above.
        let parsed: ChatCardPhase = serde_json::from_value(serde_json::json!("awaiting_login"))
            .expect("awaiting_login deserialises");
        assert_eq!(parsed, ChatCardPhase::AwaitingLogin);
        assert!(contract_phases().iter().any(|p| p == "awaiting_login"));
    }

    #[test]
    fn a_phase_outside_the_contract_is_refused() {
        // The union is closed on purpose (the schema says so) and `cargo typify`
        // emits no `#[serde(other)]` fallback: an unknown phase fails loudly at
        // the boundary rather than travelling inward as "something else".
        assert!(
            serde_json::from_value::<ChatCardPhase>(serde_json::json!("awaiting_coffee")).is_err()
        );
    }
}
