//! Boot, serve over a real socket, stop on a signal, bound the drain.
//!
//! These go through `tokio::net::TcpListener` and a hand-written HTTP request
//! on a raw socket rather than the in-process router, because what is under
//! test is the part a unit test cannot see: that the process actually accepts
//! on the port it says it does, that a signal ends it, and that it releases the
//! socket on the way out. The HTTP text is written by hand to keep the crate
//! free of an HTTP client dependency it would never use in production.

use std::net::SocketAddr;
use std::time::{Duration, Instant};

use axum::Router;
use axum::routing::get;
use edge_gateway::app::{AppState, router};
use edge_gateway::server;
use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::{TcpListener, TcpStream};
use tokio::sync::oneshot;

/// Long enough that a test waiting on it would clearly be waiting on a bug.
const TEST_TIMEOUT: Duration = Duration::from_secs(5);

async fn bind_loopback() -> (TcpListener, SocketAddr) {
    let listener = TcpListener::bind("127.0.0.1:0")
        .await
        .expect("the loopback interface must accept an ephemeral port");
    let addr = listener
        .local_addr()
        .expect("a bound socket has an address");
    (listener, addr)
}

/// One HTTP/1.1 request, connection closed by the server when it answers.
async fn raw_get(addr: SocketAddr, path: &str) -> String {
    let mut stream = TcpStream::connect(addr)
        .await
        .expect("the server must be accepting");
    let request =
        format!("GET {path} HTTP/1.1\r\nHost: edge-gateway.test\r\nConnection: close\r\n\r\n");
    stream
        .write_all(request.as_bytes())
        .await
        .expect("the request must be writable");

    let mut response = String::new();
    stream
        .read_to_string(&mut response)
        .await
        .expect("the response must be readable");
    response
}

#[tokio::test]
async fn it_serves_on_its_socket_and_stops_when_signalled() {
    let (listener, addr) = bind_loopback().await;
    let app = router(AppState::new().expect("the metric registry must build"));
    let (signal, wait_for_signal) = oneshot::channel::<()>();

    let serving = tokio::spawn(server::serve(
        listener,
        app,
        Duration::from_secs(5),
        async move {
            let _ = wait_for_signal.await;
        },
    ));

    let response = raw_get(addr, "/healthz").await;
    assert!(response.starts_with("HTTP/1.1 200 OK"), "{response}");
    assert!(response.contains("\"status\":\"ok\""), "{response}");

    signal.send(()).expect("the server must still be running");

    let outcome = tokio::time::timeout(TEST_TIMEOUT, serving)
        .await
        .expect("a signalled server must stop, not hang")
        .expect("the serving task must not panic");
    assert!(
        outcome.is_ok(),
        "a clean shutdown must not report an error: {outcome:?}",
    );

    // The socket is gone, not merely idle: a rolling update depends on the old
    // pod actually letting go.
    assert!(
        TcpStream::connect(addr).await.is_err(),
        "the port is still accepting after shutdown",
    );
}

/// The drain is **bounded**. Without the deadline this test would sit on the
/// 30-second handler and blow the timeout — which is precisely the production
/// failure it stands in for: one connection that never completes keeping the
/// pod alive until SIGKILL.
#[tokio::test]
async fn the_drain_window_bounds_a_request_that_never_finishes() {
    let (listener, addr) = bind_loopback().await;
    let slow = Router::new().route(
        "/slow",
        get(|| async {
            tokio::time::sleep(Duration::from_secs(30)).await;
            "too late"
        }),
    );
    let (signal, wait_for_signal) = oneshot::channel::<()>();

    let serving = tokio::spawn(server::serve(
        listener,
        slow,
        Duration::from_millis(200),
        async move {
            let _ = wait_for_signal.await;
        },
    ));

    let mut stream = TcpStream::connect(addr)
        .await
        .expect("the server must be accepting");
    stream
        .write_all(b"GET /slow HTTP/1.1\r\nHost: edge-gateway.test\r\n\r\n")
        .await
        .expect("the request must be writable");
    // Let the handler start; if it has not, the server simply stops sooner.
    tokio::time::sleep(Duration::from_millis(100)).await;

    let signalled = Instant::now();
    signal.send(()).expect("the server must still be running");

    let outcome = tokio::time::timeout(TEST_TIMEOUT, serving)
        .await
        .expect("the drain window must cap the wait")
        .expect("the serving task must not panic");

    assert!(outcome.is_ok(), "{outcome:?}");
    assert!(
        signalled.elapsed() < TEST_TIMEOUT,
        "shutdown took {:?}, which means it waited on the handler",
        signalled.elapsed(),
    );
}
