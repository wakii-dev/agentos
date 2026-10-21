//! Handshake: challenge, proof of possession, resume, `hello`.

use axum::extract::ws::{Message, WebSocket};
use futures_util::StreamExt;
use tracing::{debug, info, warn};

use crate::auth::{AuthError, mint_nonce, verify_device_signature};
use crate::contracts::EdgeFrame;
use crate::core::DeviceRecord;

use super::frames::*;
use super::*;

impl Channel {
    pub(super) async fn run(
        &self,
        socket: WebSocket,
        device: DeviceRecord,
    ) -> Result<(), ChannelError> {
        let (mut sink, mut stream) = socket.split();
        let device_id = device.device_id.clone();
        // The lease names this connection's hold on the machine. Random rather
        // than derived from the device id: it must differ per attempt so a
        // signature from an earlier attempt cannot be replayed on this one.
        let lease_id: String = format!("lease_{}", &mint_nonce()?[..16]);
        let nonce = mint_nonce()?;

        // ── Prove possession of the key ──────────────────────────────────────
        send(&mut sink, challenge_frame(&nonce, &lease_id)?).await?;
        let proof = match tokio::time::timeout(AUTH_TIMEOUT, read_auth(&mut stream)).await {
            Ok(result) => result?,
            Err(_) => {
                close(&mut sink, &ChannelError::Timeout).await;
                return Err(ChannelError::Timeout);
            }
        };
        let pubkey = device
            .pubkey_ed25519
            .as_deref()
            .ok_or(ChannelError::NotActive)?;
        if let Err(error) = verify_device_signature(pubkey, &proof.sig, &nonce, Some(&lease_id)) {
            close(&mut sink, &ChannelError::Auth(error)).await;
            return Err(ChannelError::Auth(AuthError::SignatureMismatch));
        }

        // ── Resume ───────────────────────────────────────────────────────────
        // Jobs leased on a socket that died are still the machine's: the core
        // moves them onto this lease and hands them back under the `seq` they
        // were first sent with, so the host either runs them or recognises a
        // duplicate it already holds (A2/A6/D-6). Without this answer `hello`
        // cannot say where to resume, so a core that cannot give it ends the
        // attempt; the host reconnects with backoff.
        let resumption = match self
            .core
            .resume(&device_id, &lease_id, proof.last_seq_in, proof.last_seq_out)
            .await
        {
            Ok(resumption) => resumption,
            Err(error) => {
                let error = ChannelError::Core(error);
                close(&mut sink, &error).await;
                return Err(error);
            }
        };

        // ── Accepted ─────────────────────────────────────────────────────────
        // The pack travels here, in `hello`, rather than being fetched by the
        // machine: it is the first thing the host needs and it is already in
        // hand from the authorisation read, so a separate round trip would only
        // add a window in which the machine is attached but unable to work.
        send(
            &mut sink,
            hello_frame(
                &lease_id,
                device.policy_pack.clone(),
                resumption.resume_from,
            )?,
        )
        .await?;
        for leased in resumption.jobs {
            let job_id = leased.job.job_id.to_string();
            send(&mut sink, job_frame(leased.seq, leased.job)?).await?;
            self.metrics.record_job_event("redelivered");
            info!(
                device_id,
                job_id,
                seq = leased.seq,
                "leased job re-delivered"
            );
        }
        if device.policy_pack.is_none() {
            // Not an error — the machine denies every job, which is the correct
            // fail-closed state — but it is operationally invisible otherwise,
            // and "everything is denied and nobody knows why" is the worst way
            // to find out.
            warn!(
                device_id,
                "attached with NO policy pack: the machine will deny every job"
            );
            self.metrics.record_job_event("policy_missing");
        }
        self.metrics.record_connection(outcome::ACCEPTED);
        self.metrics.attached(self.core.pod(), 1);
        info!(device_id, lease_id, "machine attached");

        let result = self.pump(&mut sink, &mut stream, &device, &lease_id).await;
        self.metrics.attached(self.core.pod(), -1);
        if let Err(error) = &result {
            let (_, label) = error.close();
            debug!(device_id, label, "channel teardown");
        }
        result
    }
}

/// Wait for the `auth` frame and return what it carries — the signature and the
/// host's sequence marks (A6), which the resume needs.
async fn read_auth(
    stream: &mut (impl StreamExt<Item = Result<Message, axum::Error>> + Unpin),
) -> Result<AuthProof, ChannelError> {
    while let Some(message) = stream.next().await {
        match message.map_err(|error| ChannelError::Protocol(error.to_string()))? {
            Message::Text(text) => {
                let frame: EdgeFrame = serde_json::from_str(&text)
                    .map_err(|error| ChannelError::Protocol(error.to_string()))?;
                return match frame {
                    EdgeFrame::Auth(auth) => Ok(AuthProof {
                        sig: auth.sig.to_string(),
                        last_seq_in: auth.last_seq_in.map(|seq| *seq),
                        last_seq_out: auth.last_seq_out.map(|seq| *seq),
                    }),
                    other => Err(ChannelError::Protocol(format!(
                        "expected `auth`, got `{}`",
                        frame_name(&other)
                    ))),
                };
            }
            Message::Close(_) => return Err(ChannelError::Auth(AuthError::TokenMissing)),
            _ => continue,
        }
    }
    Err(ChannelError::Timeout)
}
