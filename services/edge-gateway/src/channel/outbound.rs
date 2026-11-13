//! Steady state, server → machine: outbox leases, decided approvals, presence,
//! policy pushes.

use std::time::Instant;

use axum::extract::ws::Message;
use futures_util::{SinkExt, StreamExt};
use tracing::{debug, info, warn};

use crate::core::{DeviceRecord, Presence};

use super::frames::*;
use super::*;

/// The verdict on an attached machine that has been quiet for `quiet`: past
/// [`HEARTBEAT_TIMEOUT`] it is gone, and it is closed as **silent**
/// (`heartbeat_timeout`) — never as `auth_timeout`, which names a handshake that
/// did not finish (#1567: a silent simulated host was triaged as an auth fault).
fn silence(quiet: std::time::Duration) -> Option<ChannelError> {
    (quiet > HEARTBEAT_TIMEOUT).then_some(ChannelError::Silent)
}

impl Channel {
    /// The steady state: deliver work, forward reports, keep presence fresh.
    pub(super) async fn pump(
        &self,
        sink: &mut (impl SinkExt<Message, Error = axum::Error> + Unpin),
        stream: &mut (impl StreamExt<Item = Result<Message, axum::Error>> + Unpin),
        device: &DeviceRecord,
        lease_id: &str,
    ) -> Result<(), ChannelError> {
        let mut outbox = tokio::time::interval(self.config.outbox_poll);
        let mut presence = tokio::time::interval(self.config.presence_interval);
        let mut last_heard = Instant::now();
        // The pack version this socket last delivered (in `hello` or a push).
        let mut pushed_policy: Option<u64> = device
            .policy_pack
            .as_ref()
            .map(|pack| pack.policy_version.get());

        loop {
            tokio::select! {
                // A frame from the machine.
                incoming = stream.next() => {
                    let Some(message) = incoming else {
                        return Ok(()); // the machine hung up
                    };
                    last_heard = Instant::now();
                    match message {
                        Ok(Message::Text(text)) => {
                            if let Some(reply) = self.handle_frame(&text, device).await? {
                                send(sink, reply).await?;
                            }
                        }
                        Ok(Message::Close(_)) => return Ok(()),
                        // Ping/Pong are handled by the transport; binary frames
                        // are not part of this protocol (every frame is JSON).
                        Ok(Message::Binary(_)) => {
                            return Err(ChannelError::Protocol(
                                "binary frames are not part of this protocol".to_owned(),
                            ));
                        }
                        Ok(_) => {}
                        Err(error) => {
                            return Err(ChannelError::Protocol(error.to_string()));
                        }
                    }
                }

                // Is there work for this machine?
                _ = outbox.tick() => {
                    // A failed outbox read means "no job this tick", not "this
                    // machine goes away": the core API restarting for a second
                    // would otherwise drop EVERY attached machine at once, and
                    // they would all reconnect together. Counted (and timed) by
                    // `observe_core_call`, so a wedged core is visible as
                    // `agentos_edge_core_requests_total{op="lease",outcome!="ok"}`
                    // rather than as a log line per connection per second.
                    //
                    // The presence branch below deliberately does NOT do this:
                    // revocation travels in its reply, so an unanswered
                    // heartbeat must close the socket (fail-closed).
                    match self.core.lease(&device.device_id, lease_id).await {
                        Ok(Some(leased)) => {
                            let seq = leased.seq;
                            let job_id = leased.job.job_id.to_string();
                            send(sink, job_frame(seq, leased.job)?).await?;
                            self.metrics.record_job_event("delivered");
                            info!(device_id = %device.device_id, job_id, seq,
                                  "job delivered");
                        }
                        Ok(None) => {}
                        Err(error) => {
                            self.metrics.record_job_event("lease_error");
                            debug!(device_id = %device.device_id, %error,
                                   "outbox read failed; keeping the channel");
                        }
                    }
                    self.deliver_approval_result(sink, &device.device_id, lease_id)
                        .await?;
                }

                // Still alive, still allowed?
                _ = presence.tick() => {
                    let reply = self.core.presence(&device.device_id).await?;
                    if !reply.active {
                        // Revoked (or expired) — say so, then go. The machine
                        // wipes its sealed secrets on this frame (ADR-0066 §5),
                        // keyed on the CREDENTIAL's kid: the pubkey fingerprint
                        // identifies the machine's key, not the credential that
                        // was issued against it, and wiping by the wrong name
                        // wipes nothing.
                        let kid = device.credential_kid.clone().unwrap_or_default();
                        if let Ok(frame) = revoke_frame(&device.device_id, &kid) {
                            let _ = send(sink, frame).await;
                        }
                        close(sink, &ChannelError::NotActive).await;
                        info!(device_id = %device.device_id, "channel closed: machine revoked");
                        return Err(ChannelError::NotActive);
                    }
                    if let Some(error) = silence(last_heard.elapsed()) {
                        close(sink, &error).await;
                        return Err(error);
                    }
                    self.refresh_policy(sink, &device.device_id, reply, &mut pushed_policy)
                        .await?;
                }
            }
        }
    }

    /// Push the pack in force when its version differs from the one this socket
    /// last delivered (A3/B-1/B-5) — so a new grant, a withdrawn one or a pack
    /// about to expire reaches the machine without waiting for a reconnect.
    ///
    /// A failed core read here is NOT fatal: presence already answered, so
    /// revocation is unaffected, and the push is retried on the next beat
    /// because `pushed` is left unchanged. Only a failed socket write ends the
    /// channel.
    async fn refresh_policy(
        &self,
        sink: &mut (impl SinkExt<Message, Error = axum::Error> + Unpin),
        device_id: &str,
        presence: Presence,
        pushed: &mut Option<u64>,
    ) -> Result<(), ChannelError> {
        if presence.policy_version == *pushed {
            return Ok(());
        }
        let Some(version) = presence.policy_version else {
            // The pack was withdrawn. There is no frame for "no pack" outside
            // `hello`, so nothing is pushed; the host keeps enforcing the last
            // one until it expires or the channel re-attaches (hello null ⇒ the
            // host forgets it). Said once per change, not once per beat.
            warn!(
                device_id,
                "the policy pack was withdrawn; nothing to push until re-attach"
            );
            self.metrics.record_job_event("policy_missing");
            *pushed = None;
            return Ok(());
        };
        let record = match self.core.device(device_id).await {
            Ok(record) => record,
            Err(error) => {
                self.metrics.record_job_event("policy_push_error");
                warn!(device_id, %error, "could not read the new policy pack; retrying next beat");
                return Ok(());
            }
        };
        let Some(pack) = record.policy_pack else {
            warn!(
                device_id,
                version, "presence names a policy version but the core returned no pack"
            );
            self.metrics.record_job_event("policy_missing");
            *pushed = Some(version);
            return Ok(());
        };
        let seq = match self.core.next_seq(device_id).await {
            Ok(Some(seq)) => seq,
            Ok(None) => {
                // The core will not number a frame for this machine (it is no
                // longer active). Not retried every beat: presence closes the
                // socket of a revoked machine, and a re-attach starts over.
                // Said once per version, like a withdrawn pack.
                warn!(
                    device_id,
                    version, "the core refused a seq for the policy push; not pushed"
                );
                self.metrics.record_job_event("policy_seq_refused");
                *pushed = Some(version);
                return Ok(());
            }
            Err(error) => {
                self.metrics.record_job_event("policy_push_error");
                warn!(device_id, %error, "could not number the policy push; retrying next beat");
                return Ok(());
            }
        };
        let delivered = pack.policy_version.get();
        send(sink, policy_pack_frame(seq, pack)?).await?;
        *pushed = Some(delivered);
        self.metrics.record_job_event("policy_pushed");
        info!(
            device_id,
            seq,
            policy_version = delivered,
            "policy pack pushed"
        );
        Ok(())
    }

    /// Spec mcp-enablement R-13: push ONE approval the core has decided since
    /// the machine asked (a person pressed Xác nhận / Huỷ, or it expired).
    ///
    /// Same rule as the job lease above: a failed read is "nothing this tick",
    /// counted (`op="approval_results"` plus `approval_results_error`), never a
    /// reason to drop the socket. The core numbered the result and marked it
    /// delivered, so only a failed socket write ends the channel.
    async fn deliver_approval_result(
        &self,
        sink: &mut (impl SinkExt<Message, Error = axum::Error> + Unpin),
        device_id: &str,
        lease_id: &str,
    ) -> Result<(), ChannelError> {
        match self.core.approval_result(device_id, lease_id).await {
            Ok(Some(result)) => {
                let job_id = result.decision.job_id.to_string();
                let event = super::inbound::approval_event(result.decision.decision);
                send(sink, approval_result_frame(result.seq, result.decision)?).await?;
                self.metrics.record_job_event("approval_result_delivered");
                self.metrics.record_job_event(event);
                info!(
                    device_id,
                    job_id,
                    seq = result.seq,
                    "approval result delivered"
                );
            }
            Ok(None) => {}
            Err(error) => {
                self.metrics.record_job_event("approval_results_error");
                debug!(device_id, %error, "approval-result read failed; keeping the channel");
            }
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A machine silent past the heartbeat window is closed as silent, with the
    /// `heartbeat_timeout` reason — not the handshake's `auth_timeout`.
    #[test]
    fn a_silent_attached_machine_is_closed_as_heartbeat_timeout_not_auth_timeout() {
        assert!(
            silence(HEARTBEAT_TIMEOUT).is_none(),
            "at the window it is still alive"
        );
        let error = silence(HEARTBEAT_TIMEOUT + std::time::Duration::from_millis(1))
            .expect("past the window the machine is gone");
        assert_eq!(
            error.close(),
            (close_code::AUTH_TIMEOUT_CODE, outcome::HEARTBEAT_TIMEOUT)
        );
        assert_ne!(error.close().1, outcome::AUTH_TIMEOUT);
    }
}
