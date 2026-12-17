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

#[tokio::test]
async fn another_person_stops_the_jobs_here_and_in_the_browser_and_keeps_the_journal() {
    // #3346. RED when only the host task is aborted: the extension goes on clicking.
    let host = linked_host();
    let bridge = host.device.bridge();
    let (tx, mut browser) = tokio::sync::mpsc::channel::<serde_json::Value>(8);
    bridge.attach(tx);
    let extension = tokio::spawn(async move {
        let asked = browser.recv().await.expect("an instruction");
        bridge.deliver(crate::native::ExtensionFrame {
            id: asked["id"].as_str().unwrap().to_string(),
            kind: "replay.done".into(),
            body: serde_json::Map::new(),
        });
        asked
    });
    let turn = job("ej_3346aaaa3346");
    let slot = crate::profiles::ProfileSlot::Default;
    let _turn = host.device.queue().acquire(&turn, &slot).await.unwrap();

    let journal = journal("i3346");
    let mut channel = Channel::new(journal.clone(), Duration::from_secs(60));
    let (mut socket, inbound, out) = wire();
    inbound.send(text(job_frame(1, "ej_3346aaaa3346"))).unwrap();
    let started = host.started.clone();
    let mut d = Driver::new(out);
    tokio::select! {
        _ = channel.serve(&host, &mut socket) => panic!("still connected"),
        () = async {
            d.until("the job's ack", |f| f["t"] == "ack").await;
            eventually("the job started", || started.load(Ordering::SeqCst) == 1).await;
        } => {}
    }
    channel.pause(&host.device).await;

    let asked = extension.await.unwrap();
    assert_eq!(asked["type"], "replay.cancel");
    assert_eq!(asked["job_id"], "ej_3346aaaa3346");
    assert!(channel.running().is_empty(), "the job was aborted");
    assert!(journal.entry("ej_3346aaaa3346").is_some(), "owed a report");
    assert!(host.device.link().is_some(), "the link is only held");

    // The owner is back: the job is reported as cut off, not as still running.
    let (mut socket, _inbound, out) = wire();
    let mut d = Driver::new(out);
    tokio::select! {
        _ = channel.serve(&host, &mut socket) => panic!("still connected"),
        report = d.until("the report", |f| f["t"] == "job") => {
            assert_eq!(report["job"]["job_id"], "ej_3346aaaa3346");
            assert_ne!(report["job"]["status"], "succeeded");
        }
    }
}
