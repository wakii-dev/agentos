//! An inbox larger than one answer may be (#3409): every page is read, each one
//! within the limit, and an approval on a later page still opens.

use std::sync::{Arc, Mutex};

use serde_json::json;
use tokio::io::{AsyncReadExt as _, AsyncWriteExt as _};

use super::*;

/// Two of these rows fit in one answer, three do not.
const ROW_TEXT: usize = 1_500_000;

fn row(id: &str, expiring_soon: bool) -> Value {
    json!({ "approval_id": id, "expiring_soon": expiring_soon, "text": "x".repeat(ROW_TEXT) })
}

/// A core on the loopback with the paging contract of `GET /approvals`: no
/// `limit` ⇒ the whole list as an array; `limit` ⇒ `per_page` rows after `cursor`.
/// Returns its port and the request lines it got.
async fn paging_core(rows: Vec<Value>, per_page: usize) -> (u16, Arc<Mutex<Vec<String>>>) {
    serve(move |target| {
        if !target.contains("limit=") {
            return Value::Array(rows.clone());
        }
        let start = target
            .split("cursor=c")
            .nth(1)
            .and_then(|rest| rest.split(['&', ' ']).next())
            .map_or(0, |at| at.parse::<usize>().unwrap());
        let end = (start + per_page).min(rows.len());
        let next = (end < rows.len()).then(|| format!("c{end}"));
        json!({ "items": rows[start..end], "next_cursor": next })
    })
    .await
}

async fn serve(answer: impl Fn(&str) -> Value + Send + 'static) -> (u16, Arc<Mutex<Vec<String>>>) {
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let port = listener.local_addr().unwrap().port();
    let seen = Arc::new(Mutex::new(Vec::new()));
    let log = seen.clone();
    tokio::spawn(async move {
        while let Ok((mut stream, _)) = listener.accept().await {
            let mut raw = Vec::new();
            let mut chunk = [0u8; 4096];
            while !raw.windows(4).any(|w| w == b"\r\n\r\n") {
                match stream.read(&mut chunk).await {
                    Ok(n) if n > 0 => raw.extend_from_slice(&chunk[..n]),
                    _ => break,
                }
            }
            let text = String::from_utf8_lossy(&raw);
            let line = text.lines().next().unwrap_or_default().to_string();
            let body = answer(&line).to_string();
            log.lock().unwrap().push(line);
            let head = format!(
                "HTTP/1.1 200 OK\r\ncontent-type: application/json\r\ncontent-length: {}\r\nconnection: close\r\n\r\n",
                body.len()
            );
            let _ = stream.write_all(head.as_bytes()).await;
            let _ = stream.write_all(body.as_bytes()).await;
        }
    });
    (port, seen)
}

fn core(port: u16) -> CoreClient {
    let config = crate::http::HostConfig::new(&format!("http://127.0.0.1:{port}/api")).unwrap();
    CoreClient::new(config).unwrap()
}

fn big_inbox() -> Vec<Value> {
    vec![
        row("appr_1", false),
        row("appr_2", false),
        row("appr_3", false),
        row("appr_4", true),
        row("appr_5", false),
    ]
}

#[tokio::test]
async fn an_approval_on_a_later_page_opens_when_the_whole_list_is_over_the_limit() {
    let (port, seen) = paging_core(big_inbox(), 2).await;
    // RED when the host goes back to one read of the whole list: response_too_large.
    let found = find_pending(&core(port), "b", "appr_3").await.unwrap();
    assert_eq!(found.unwrap()["approval_id"], "appr_3");
    let seen = seen.lock().unwrap();
    assert_eq!(seen.len(), 2, "stops at the page that has it: {seen:?}");
    assert!(
        seen.iter().all(|r| r.contains("status=pending")),
        "{seen:?}"
    );
}

#[tokio::test]
async fn an_approval_that_no_page_has_is_reported_as_not_pending() {
    let (port, seen) = paging_core(big_inbox(), 2).await;
    let found = find_pending(&core(port), "b", "appr_9").await.unwrap();
    assert!(found.is_none());
    // Three pages, then the first one again.
    assert_eq!(seen.lock().unwrap().len(), 4);
}

#[tokio::test]
async fn the_inbox_is_whole_and_shows_what_expires_soon_first() {
    let (port, _seen) = paging_core(big_inbox(), 2).await;
    let rows = read_all(&core(port), "b", Some("pending")).await.unwrap();
    let ids: Vec<_> = rows
        .as_array()
        .unwrap()
        .iter()
        .map(|r| r["approval_id"].as_str().unwrap())
        .collect();
    assert_eq!(ids, ["appr_4", "appr_1", "appr_2", "appr_3", "appr_5"]);
}

#[tokio::test]
async fn an_empty_inbox_is_an_empty_list() {
    let (port, _seen) = paging_core(Vec::new(), 2).await;
    assert_eq!(read_all(&core(port), "b", None).await.unwrap(), json!([]));
}

#[tokio::test]
async fn an_answer_that_is_not_a_page_is_an_error_not_an_empty_inbox() {
    for body in [json!({ "detail": "?" }), json!([]), json!("?"), Value::Null] {
        let (port, _seen) = serve(move |_| body.clone()).await;
        let core = core(port);
        for err in [
            read_all(&core, "b", Some("pending")).await.unwrap_err(),
            find_pending(&core, "b", "appr_1").await.unwrap_err(),
        ] {
            assert!(err.to_string().contains("approvals_page_shape"), "{err}");
        }
    }
}

/// The card at the cursor comes back to the top after page 1: the core resumes
/// after it, so page 2 gives page 1 again, and `appr_3` moved up unseen.
#[tokio::test]
async fn a_card_that_moves_during_the_read_is_shown_once_and_still_opens() {
    let page = |ids: &[&str], next: Option<&str>| {
        let items: Vec<_> = ids.iter().map(|id| json!({ "approval_id": id })).collect();
        json!({ "items": items, "next_cursor": next })
    };
    let (port, _seen) = serve(move |target| {
        if target.contains("cursor=c3") {
            page(&["appr_4"], None)
        } else if target.contains("cursor=c2") {
            page(&["appr_1", "appr_2"], Some("c3"))
        } else {
            page(&["appr_1", "appr_2"], Some("c2"))
        }
    })
    .await;
    let rows = read_all(&core(port), "b", Some("pending")).await.unwrap();
    assert_eq!(rows.as_array().unwrap().len(), 3, "{rows}");

    let first_reads = Mutex::new(0);
    let (port, _seen) = serve(move |target| {
        if target.contains("cursor=c2") {
            return page(&["appr_4"], None);
        }
        let mut reads = first_reads.lock().unwrap();
        *reads += 1;
        match *reads {
            1 => page(&["appr_1", "appr_2"], Some("c2")),
            _ => page(&["appr_3", "appr_1"], Some("c1")),
        }
    })
    .await;
    let found = find_pending(&core(port), "b", "appr_3").await.unwrap();
    assert!(found.is_some());
}

#[tokio::test]
async fn a_cursor_that_never_ends_is_an_error() {
    let (port, _seen) = serve(|_| json!({ "items": [], "next_cursor": "again" })).await;
    let core = core(port);
    assert!(read_all(&core, "b", Some("pending")).await.is_err());
    assert!(find_pending(&core, "b", "appr_1").await.is_err());
}
