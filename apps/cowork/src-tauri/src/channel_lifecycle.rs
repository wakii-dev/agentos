//! How a registration ends on this machine: revoked by the gateway, or unlinked
//! here. Split from `channel.rs` to keep it under the size budget (§6.2).

use super::Channel;
use crate::edge;
use crate::runtime::DeviceRuntime;

impl Channel {
    /// Aborts the jobs running here and wipes the journal — what is left of a
    /// registration that ended (revoked by the gateway, or unlinked here).
    pub fn abandon(&self) {
        self.running.abort_all();
        if let Err(err) = self.journal.forget() {
            edge::observe("journal_wipe_failed", err.code());
        }
    }

    /// The gateway revoked this machine: stop every job, delete the journal
    /// (the core refuses reports from a revoked machine, so the entries can
    /// never be settled, and a revoked laptop keeps no record of its work —
    /// ADR-0066 §5), and forget the link, key and rules.
    pub fn revoke(&self, device: &DeviceRuntime) {
        self.abandon();
        device.revoke();
        edge::observe("revoked", "wiped");
    }
}
