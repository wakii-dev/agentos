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

    /// Somebody else signed in (#3346): every job stops, here and in the browser. The
    /// journal stays — these jobs are reported as cut off when the owner is back.
    pub async fn pause(&self, device: &DeviceRuntime) {
        let mut running = device.queue().running();
        self.running.abort_all();
        // One may have got its turn in between.
        running.extend(device.queue().running());
        running.sort_by(|a, b| a.0.cmp(&b.0));
        running.dedup_by(|a, b| a.0 == b.0);
        device.halt(running).await;
        edge::observe("channel_paused", "another_person");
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
