//! The owed report of an upload whose sent mark survived a restart.

use super::*;

/// The wiring of `SentMarks::settle`: before the debts are sent, not after.
#[tokio::test]
async fn an_upload_marked_before_a_restart_is_reported_as_sent_on_attach() {
    let host = linked_host();
    let journal = journal("settle");
    let mut upload = job("ej_5555aaaa5555");
    upload.kind = crate::contracts::EdgeJobKind::FileUpload;
    let id = "ft_0123456789abcdef";
    upload.payload.insert("transfer_id".into(), id.into());
    journal.take_job(1, &upload).unwrap();
    let mark = crate::sent_marks::SentMark {
        name_sha256: "0".repeat(64),
        bytes: 1,
        modified_at: 1,
        sha256: "0".repeat(64),
    };
    let marks = host.device().sent_marks();
    marks.set_root(journal.root().join("marks"));
    marks.write(id, &mark).unwrap();

    let mut channel = Channel::new(journal, Duration::from_secs(60));
    let (mut socket, inbound, out) = wire();
    let driver = async move {
        let mut d = Driver::new(out);
        let report = d.until("the owed report", |f| f["t"] == "job").await;
        assert_eq!(report["job"]["status"], "succeeded");
        drop(inbound);
    };
    let (served, ()) = tokio::join!(channel.serve(&host, &mut socket), driver);
    assert_eq!(served.unwrap(), Stop::Closed);
}
