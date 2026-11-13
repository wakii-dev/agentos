//! Channel tests split out of `channel_tests.rs` (size budget §6.2).

use super::*;

#[tokio::test]
async fn a_job_frame_resent_after_it_was_taken_runs_once() {
    // TD-0564: the mark moves only once the frame is on disk. RED without it: runs twice.
    let host = linked_host();
    let mut channel = Channel::new(journal("td0564"), Duration::from_secs(60));
    let (mut socket, inbound, out) = wire();
    let started = host.started.clone();
    let driver = async move {
        let mut d = Driver::new(out);
        for _ in 0..2 {
            inbound.send(text(job_frame(1, "ej_0564aaaa0564"))).unwrap();
            d.until("the ack", |f| f["t"] == "ack" && f["seq"] == 1)
                .await;
        }
        eventually("the job started", || started.load(Ordering::SeqCst) >= 1).await;
        drop(inbound);
    };
    let (_, ()) = tokio::join!(channel.serve(&host, &mut socket), driver);
    let runs = host.started.load(Ordering::SeqCst);
    assert_eq!(
        (runs, host.device.seq().last_in),
        (1, 1),
        "a duplicate must not run"
    );
}
